"""In-memory implementation of the operation record store."""

import asyncio
from collections import deque
from collections.abc import Callable
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from ingestion.contracts.envelope import (
    ErrorCode,
    OperationError,
    OperationRequest,
    OperationState,
    Provenance,
)
from ingestion.operations.store import (
    OperationRecord,
    RequestIdConflictError,
    UnknownOperationError,
)


class InMemoryOperationStore:
    """Store isolated record snapshots and serialize all transitions."""

    def __init__(self, id_factory: Callable[[], str] | None = None) -> None:
        self._id_factory = id_factory or (lambda: f"op-{uuid4().hex}")
        self._lock = asyncio.Lock()
        self._records: dict[str, OperationRecord] = {}
        self._request_ids: dict[str, str] = {}
        self._queue: deque[str] = deque()

    async def create(self, request: OperationRequest) -> tuple[OperationRecord, bool]:
        async with self._lock:
            existing_id = self._request_ids.get(request.request_id.root)
            if existing_id is not None:
                existing = self._records[existing_id]
                if (
                    existing.request.input_hash != request.input_hash
                    or existing.request.brand_id != request.brand_id
                ):
                    raise RequestIdConflictError(request.request_id.root)
                return deepcopy(existing), False
            operation_id = self._id_factory()
            if operation_id in self._records:
                raise ValueError("operation id already exists")
            record = OperationRecord(
                operation_id, request.model_copy(deep=True), OperationState.queued
            )
            self._records[operation_id] = record
            self._request_ids[record.request.request_id.root] = operation_id
            self._queue.append(operation_id)
            return deepcopy(record), True

    async def get(self, operation_id: str) -> OperationRecord | None:
        async with self._lock:
            return deepcopy(self._records.get(operation_id))

    async def claim_next(self) -> OperationRecord | None:
        async with self._lock:
            while self._queue:
                record = self._records[self._queue.popleft()]
                if record.status == OperationState.queued:
                    record.status = OperationState.running
                    record.claimed_at = datetime.now(UTC)
                    record.attempts += 1
                    return deepcopy(record)
            return None

    async def requeue_stale(
        self, max_age_seconds: float, max_attempts: int, now: datetime | None = None
    ) -> int:
        cutoff = (now or datetime.now(UTC)) - timedelta(seconds=max_age_seconds)
        touched = 0
        async with self._lock:
            for record in self._records.values():
                if (
                    record.status != OperationState.running
                    or record.claimed_at is None
                    or record.claimed_at >= cutoff
                ):
                    continue
                touched += 1
                record.claimed_at = None
                if record.cancel_requested:
                    record.status = OperationState.cancelled
                    record.result = None
                elif record.attempts < max_attempts:
                    record.stage = None
                    record.progress_percent = None
                    record.status = OperationState.queued
                    self._queue.append(record.operation_id)
                else:
                    record.status = OperationState.failed
                    record.error = OperationError(
                        code=ErrorCode.TIMEOUT, retryable=False, message="worker lost"
                    )
        return touched

    def _running(self, operation_id: str) -> OperationRecord:
        record = self._records.get(operation_id)
        if record is None:
            raise UnknownOperationError(operation_id)
        if record.status != OperationState.running:
            raise ValueError("operation is not running")
        return record

    async def heartbeat(self, operation_id: str) -> None:
        async with self._lock:
            record = self._records.get(operation_id)
            if record is not None and record.status == OperationState.running:
                record.claimed_at = datetime.now(UTC)

    async def set_stage(self, operation_id: str, stage: str, progress_percent: int | None) -> None:
        async with self._lock:
            record = self._running(operation_id)
            record.stage = stage
            record.progress_percent = progress_percent

    async def complete(
        self, operation_id: str, output: dict[str, Any], provenance: Provenance
    ) -> OperationRecord:
        async with self._lock:
            record = self._running(operation_id)
            if record.cancel_requested:
                record.status = OperationState.cancelled
            else:
                record.result = record.make_result(
                    deepcopy(output), provenance.model_copy(deep=True)
                )
                record.status = OperationState.succeeded
            return deepcopy(record)

    async def fail(self, operation_id: str, error: OperationError) -> OperationRecord:
        async with self._lock:
            record = self._running(operation_id)
            if record.cancel_requested:
                record.status = OperationState.cancelled
            else:
                record.error = error.model_copy(deep=True)
                record.status = OperationState.failed
            return deepcopy(record)

    async def request_cancel(self, operation_id: str) -> OperationRecord | None:
        async with self._lock:
            record = self._records.get(operation_id)
            if record is None:
                return None
            if record.status == OperationState.queued:
                record.status = OperationState.cancelled
            elif record.status == OperationState.running:
                record.cancel_requested = True
            return deepcopy(record)
