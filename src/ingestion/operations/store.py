"""Port for operation records and their lifecycle."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from elcode_contracts.models import OperationId

from ingestion.contracts.envelope import (
    SCHEMA_VERSION,
    OperationError,
    OperationRequest,
    OperationResult,
    OperationState,
    Provenance,
)


@dataclass
class OperationRecord:
    """The state and eventual outcome of one operation."""

    operation_id: str
    request: OperationRequest
    status: OperationState
    cancel_requested: bool = False
    result: OperationResult | None = None
    error: OperationError | None = None
    claimed_at: datetime | None = None
    attempts: int = 0
    stage: str | None = None
    progress_percent: int | None = None

    def make_result(self, output: dict[str, Any], provenance: Provenance) -> OperationResult:
        return OperationResult(
            schema_version=SCHEMA_VERSION,
            operation_id=OperationId(self.operation_id),
            request_id=self.request.request_id,
            brand_id=self.request.brand_id,
            operation_type=self.request.operation_type,
            snapshot_id=self.request.snapshot_id,
            input_hash=self.request.input_hash,
            output=output,
            provenance=provenance,
        )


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

    async def heartbeat(self, operation_id: str) -> None:
        """Refresh the claim time of a running operation so it is not taken for abandoned."""
        ...

    async def set_stage(
        self, operation_id: str, stage: str, progress_percent: int | None
    ) -> None: ...

    async def complete(
        self, operation_id: str, output: dict[str, Any], provenance: Provenance
    ) -> OperationRecord: ...

    async def fail(self, operation_id: str, error: OperationError) -> OperationRecord: ...

    async def request_cancel(self, operation_id: str) -> OperationRecord | None: ...
