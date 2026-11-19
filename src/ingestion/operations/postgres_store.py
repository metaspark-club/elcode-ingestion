"""Postgres operation store and transactional FIFO job queue."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import RowMapping
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from ingestion.contracts.envelope import (
    ErrorCode,
    OperationError,
    OperationRequest,
    OperationResult,
    OperationStatus,
    Provenance,
)
from ingestion.operations.db import operations
from ingestion.operations.store import (
    OperationRecord,
    RequestIdConflictError,
    UnknownOperationError,
)


def _record(row: RowMapping) -> OperationRecord:
    return OperationRecord(
        operation_id=row["operation_id"],
        request=OperationRequest.model_validate(row["request"]),
        status=OperationStatus(row["status"]),
        cancel_requested=row["cancel_requested"],
        result=OperationResult.model_validate(row["result"]) if row["result"] is not None else None,
        error=OperationError.model_validate(row["error"]) if row["error"] is not None else None,
        claimed_at=row["claimed_at"],
        attempts=row["attempts"],
    )


class PostgresOperationStore:
    """Persist snapshots and serialize conflicting transitions with row locks."""

    def __init__(self, engine: AsyncEngine, id_factory: Callable[[], str] | None = None) -> None:
        self._engine = engine
        self._id_factory = id_factory or (lambda: f"op-{uuid4().hex}")

    async def create(self, request: OperationRequest) -> tuple[OperationRecord, bool]:
        async with self._engine.begin() as conn:
            # Check existing requests first, preserving memory-store ID factory behavior.
            existing = await conn.execute(
                select(operations).where(operations.c.request_id == request.request_id)
            )
            row = existing.mappings().first()
            if row is not None:
                if row["input_hash"] != request.input_hash:
                    raise RequestIdConflictError(request.request_id)
                return _record(row), False
            statement = (
                insert(operations)
                .values(
                    operation_id=self._id_factory(),
                    request_id=request.request_id,
                    input_hash=request.input_hash,
                    status=OperationStatus.QUEUED.value,
                    cancel_requested=False,
                    request=request.model_dump(mode="json"),
                )
                .on_conflict_do_nothing(index_elements=[operations.c.request_id])
                .returning(operations)
            )
            try:
                inserted = (await conn.execute(statement)).mappings().first()
            except IntegrityError as exc:
                raise ValueError("operation id already exists") from exc
            if inserted is not None:
                return _record(inserted), True
            row = (
                (
                    await conn.execute(
                        select(operations).where(operations.c.request_id == request.request_id)
                    )
                )
                .mappings()
                .one()
            )
            if row["input_hash"] != request.input_hash:
                raise RequestIdConflictError(request.request_id)
            return _record(row), False

    async def get(self, operation_id: str) -> OperationRecord | None:
        async with self._engine.connect() as conn:
            row = (
                (
                    await conn.execute(
                        select(operations).where(operations.c.operation_id == operation_id)
                    )
                )
                .mappings()
                .first()
            )
            return _record(row) if row is not None else None

    async def claim_next(self) -> OperationRecord | None:
        async with self._engine.begin() as conn:
            row = (
                (
                    await conn.execute(
                        select(operations)
                        .where(operations.c.status == OperationStatus.QUEUED.value)
                        .order_by(operations.c.seq)
                        .limit(1)
                        .with_for_update(skip_locked=True)
                    )
                )
                .mappings()
                .first()
            )
            if row is None:
                return None
            return await self._update(
                conn,
                row["operation_id"],
                status=OperationStatus.RUNNING.value,
                claimed_at=datetime.now(UTC),
                attempts=row["attempts"] + 1,
            )

    async def requeue_stale(
        self, max_age_seconds: float, max_attempts: int, now: datetime | None = None
    ) -> int:
        cutoff = (now or datetime.now(UTC)) - timedelta(seconds=max_age_seconds)
        async with self._engine.begin() as conn:
            rows = (
                (
                    await conn.execute(
                        select(operations)
                        .where(
                            operations.c.status == OperationStatus.RUNNING.value,
                            operations.c.claimed_at < cutoff,
                        )
                        .with_for_update(skip_locked=True)
                    )
                )
                .mappings()
                .all()
            )
            for row in rows:
                if row["cancel_requested"]:
                    values: dict[str, Any] = {
                        "status": OperationStatus.CANCELLED.value,
                        "result": None,
                    }
                elif row["attempts"] < max_attempts:
                    values = {"status": OperationStatus.QUEUED.value}
                else:
                    values = {
                        "status": OperationStatus.FAILED.value,
                        "error": OperationError(
                            code=ErrorCode.TIMEOUT, retryable=True, message="worker lost"
                        ).model_dump(mode="json"),
                    }
                await conn.execute(
                    update(operations)
                    .where(
                        operations.c.operation_id == row["operation_id"],
                        operations.c.status == OperationStatus.RUNNING.value,
                        operations.c.claimed_at < cutoff,
                    )
                    .values(claimed_at=None, **values)
                )
            return len(rows)

    async def _locked(self, conn: AsyncConnection, operation_id: str) -> OperationRecord | None:
        row = (
            (
                await conn.execute(
                    select(operations)
                    .where(operations.c.operation_id == operation_id)
                    .with_for_update()
                )
            )
            .mappings()
            .first()
        )
        return _record(row) if row is not None else None

    async def _update(
        self, conn: AsyncConnection, operation_id: str, **values: Any
    ) -> OperationRecord:
        row = (
            (
                await conn.execute(
                    update(operations)
                    .where(operations.c.operation_id == operation_id)
                    .values(**values)
                    .returning(operations)
                )
            )
            .mappings()
            .one()
        )
        return _record(row)

    async def complete(
        self, operation_id: str, output: dict[str, Any], provenance: Provenance
    ) -> OperationRecord:
        async with self._engine.begin() as conn:
            record = await self._running(conn, operation_id)
            if record.cancel_requested:
                return await self._update(
                    conn, operation_id, status=OperationStatus.CANCELLED.value
                )
            result = OperationResult(
                operation_id=operation_id,
                request_id=record.request.request_id,
                snapshot_id=record.request.snapshot_id,
                input_hash=record.request.input_hash,
                output=output,
                provenance=provenance,
            )
            return await self._update(
                conn,
                operation_id,
                status=OperationStatus.SUCCEEDED.value,
                result=result.model_dump(mode="json"),
            )

    async def fail(self, operation_id: str, error: OperationError) -> OperationRecord:
        async with self._engine.begin() as conn:
            record = await self._running(conn, operation_id)
            if record.cancel_requested:
                return await self._update(
                    conn, operation_id, status=OperationStatus.CANCELLED.value
                )
            return await self._update(
                conn,
                operation_id,
                status=OperationStatus.FAILED.value,
                error=error.model_dump(mode="json"),
            )

    async def _running(self, conn: AsyncConnection, operation_id: str) -> OperationRecord:
        record = await self._locked(conn, operation_id)
        if record is None:
            raise UnknownOperationError(operation_id)
        if record.status != OperationStatus.RUNNING:
            raise ValueError("operation is not running")
        return record

    async def request_cancel(self, operation_id: str) -> OperationRecord | None:
        async with self._engine.begin() as conn:
            record = await self._locked(conn, operation_id)
            if record is None:
                return None
            if record.status == OperationStatus.QUEUED:
                return await self._update(
                    conn, operation_id, status=OperationStatus.CANCELLED.value
                )
            if record.status == OperationStatus.RUNNING:
                return await self._update(conn, operation_id, cancel_requested=True)
            return record
