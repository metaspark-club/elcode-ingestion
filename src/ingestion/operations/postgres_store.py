"""Postgres operation store and transactional FIFO job queue."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import uuid4

from sqlalchemy import ColumnElement, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import RowMapping
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from ingestion.contracts.envelope import (
    SCHEMA_VERSION,
    ErrorCode,
    OperationError,
    OperationRequest,
    OperationResult,
    OperationState,
    Provenance,
)
from ingestion.operations.db import operations
from ingestion.operations.store import (
    OperationRecord,
    RequestIdConflictError,
    UnknownOperationError,
)


def _shared_request() -> ColumnElement[bool]:
    # Provisional envelopes cannot be replayed or executed as version 2.
    return cast(
        "ColumnElement[bool]", operations.c.request["schema_version"].astext == str(SCHEMA_VERSION)
    )


def _record(row: RowMapping) -> OperationRecord:
    return OperationRecord(
        operation_id=row["operation_id"],
        request=OperationRequest.model_validate(row["request"]),
        status=OperationState(row["status"]),
        cancel_requested=row["cancel_requested"],
        result=OperationResult.model_validate(row["result"]) if row["result"] is not None else None,
        error=OperationError.model_validate(row["error"]) if row["error"] is not None else None,
        claimed_at=row["claimed_at"],
        attempts=row["attempts"],
        stage=row["stage"],
        progress_percent=row["progress_percent"],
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
                select(operations).where(operations.c.request_id == request.request_id.root)
            )
            row = existing.mappings().first()
            if row is not None:
                if (
                    row["input_hash"] != request.input_hash.root
                    or row["request"].get("brand_id") != request.brand_id.root
                    or row["request"].get("schema_version") != SCHEMA_VERSION
                ):
                    raise RequestIdConflictError(request.request_id.root)
                return _record(row), False
            statement = (
                insert(operations)
                .values(
                    operation_id=self._id_factory(),
                    request_id=request.request_id.root,
                    input_hash=request.input_hash.root,
                    status=OperationState.queued.value,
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
                        select(operations).where(operations.c.request_id == request.request_id.root)
                    )
                )
                .mappings()
                .one()
            )
            if (
                row["input_hash"] != request.input_hash.root
                or row["request"].get("brand_id") != request.brand_id.root
                or row["request"].get("schema_version") != SCHEMA_VERSION
            ):
                raise RequestIdConflictError(request.request_id.root)
            return _record(row), False

    async def get(self, operation_id: str) -> OperationRecord | None:
        async with self._engine.connect() as conn:
            row = (
                (
                    await conn.execute(
                        select(operations).where(
                            operations.c.operation_id == operation_id, _shared_request()
                        )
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
                        .where(
                            operations.c.status == OperationState.queued.value, _shared_request()
                        )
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
                status=OperationState.running.value,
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
                            operations.c.status == OperationState.running.value,
                            operations.c.claimed_at < cutoff,
                            _shared_request(),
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
                        "status": OperationState.cancelled.value,
                        "result": None,
                    }
                elif row["attempts"] < max_attempts:
                    values = {
                        "status": OperationState.queued.value,
                        "stage": None,
                        "progress_percent": None,
                    }
                else:
                    values = {
                        "status": OperationState.failed.value,
                        "error": OperationError(
                            code=ErrorCode.TIMEOUT, retryable=False, message="worker lost"
                        ).model_dump(mode="json"),
                    }
                await conn.execute(
                    update(operations)
                    .where(
                        operations.c.operation_id == row["operation_id"],
                        operations.c.status == OperationState.running.value,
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
                    .where(operations.c.operation_id == operation_id, _shared_request())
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
                    .where(operations.c.operation_id == operation_id, _shared_request())
                    .values(**values)
                    .returning(operations)
                )
            )
            .mappings()
            .one()
        )
        return _record(row)

    async def heartbeat(self, operation_id: str) -> None:
        # Only a running operation has a claim to refresh; finished ones are left untouched.
        async with self._engine.begin() as conn:
            await conn.execute(
                update(operations)
                .where(
                    operations.c.operation_id == operation_id,
                    operations.c.status == OperationState.running.value,
                    _shared_request(),
                )
                .values(claimed_at=datetime.now(UTC))
            )

    async def set_stage(self, operation_id: str, stage: str, progress_percent: int | None) -> None:
        async with self._engine.begin() as conn:
            await self._running(conn, operation_id)
            await self._update(conn, operation_id, stage=stage, progress_percent=progress_percent)

    async def complete(
        self, operation_id: str, output: dict[str, Any], provenance: Provenance
    ) -> OperationRecord:
        async with self._engine.begin() as conn:
            record = await self._running(conn, operation_id)
            if record.cancel_requested:
                return await self._update(conn, operation_id, status=OperationState.cancelled.value)
            result = record.make_result(output, provenance)
            return await self._update(
                conn,
                operation_id,
                status=OperationState.succeeded.value,
                result=result.model_dump(mode="json", exclude_unset=True),
            )

    async def fail(self, operation_id: str, error: OperationError) -> OperationRecord:
        async with self._engine.begin() as conn:
            record = await self._running(conn, operation_id)
            if record.cancel_requested:
                return await self._update(conn, operation_id, status=OperationState.cancelled.value)
            return await self._update(
                conn,
                operation_id,
                status=OperationState.failed.value,
                error=error.model_dump(mode="json"),
            )

    async def _running(self, conn: AsyncConnection, operation_id: str) -> OperationRecord:
        record = await self._locked(conn, operation_id)
        if record is None:
            raise UnknownOperationError(operation_id)
        if record.status != OperationState.running:
            raise ValueError("operation is not running")
        return record

    async def request_cancel(self, operation_id: str) -> OperationRecord | None:
        async with self._engine.begin() as conn:
            record = await self._locked(conn, operation_id)
            if record is None:
                return None
            if record.status == OperationState.queued:
                return await self._update(conn, operation_id, status=OperationState.cancelled.value)
            if record.status == OperationState.running:
                return await self._update(conn, operation_id, cancel_requested=True)
            return record
