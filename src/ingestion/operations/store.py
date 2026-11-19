"""Port for operation records and their lifecycle."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from ingestion.contracts.envelope import (
    OperationError,
    OperationRequest,
    OperationResult,
    OperationStatus,
    Provenance,
)


@dataclass
class OperationRecord:
    """The state and eventual outcome of one operation."""

    operation_id: str
    request: OperationRequest
    status: OperationStatus
    cancel_requested: bool = False
    result: OperationResult | None = None
    error: OperationError | None = None
    claimed_at: datetime | None = None
    attempts: int = 0


class RequestIdConflictError(Exception):
    """A request ID was reused with a different input hash."""


class UnknownOperationError(Exception):
    """No operation exists for the supplied ID."""


class OperationStore(Protocol):
    """Atomic access to operation records."""

    async def create(self, request: OperationRequest) -> tuple[OperationRecord, bool]: ...

    async def get(self, operation_id: str) -> OperationRecord | None: ...

    async def claim_next(self) -> OperationRecord | None: ...

    async def requeue_stale(
        self, max_age_seconds: float, max_attempts: int, now: datetime | None = None
    ) -> int: ...

    async def complete(
        self, operation_id: str, output: dict[str, Any], provenance: Provenance
    ) -> OperationRecord: ...

    async def fail(self, operation_id: str, error: OperationError) -> OperationRecord: ...

    async def request_cancel(self, operation_id: str) -> OperationRecord | None: ...
