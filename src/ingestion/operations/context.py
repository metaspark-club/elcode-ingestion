"""Context and result supplied to operation handlers."""

from dataclasses import dataclass
from typing import Any

from ingestion.contracts.envelope import Provenance
from ingestion.operations.store import OperationStore, UnknownOperationError


class OperationCancelledError(Exception):
    """Cooperative cancellation was requested."""


@dataclass(frozen=True)
class OperationContext:
    operation_id: str
    request_id: str
    brand_id: str
    snapshot_id: str
    input_hash: str
    store: OperationStore

    async def raise_if_cancelled(self) -> None:
        record = await self.store.get(self.operation_id)
        if record is None:
            raise UnknownOperationError(self.operation_id)
        if record.cancel_requested:
            raise OperationCancelledError()


@dataclass(frozen=True)
class HandlerOutput:
    output: dict[str, Any]
    provenance: Provenance
