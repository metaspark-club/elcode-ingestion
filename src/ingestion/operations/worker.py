"""Claim and execute queued operations."""

import asyncio

from ingestion.contracts.envelope import ErrorCode, OperationError
from ingestion.operations.context import OperationCancelledError, OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.registry import OperationRegistry
from ingestion.operations.store import OperationStore
from ingestion.ports.errors import ModelError


class OperationWorker:
    def __init__(self, store: OperationStore, registry: OperationRegistry) -> None:
        self.store = store
        self.registry = registry

    async def run_once(self) -> bool:
        record = await self.store.claim_next()
        if record is None:
            return False
        request = record.request
        context = OperationContext(
            operation_id=record.operation_id,
            request_id=request.request_id,
            brand_id=request.brand_id,
            snapshot_id=request.snapshot_id,
            input_hash=request.input_hash,
            store=self.store,
        )
        try:
            handler = self.registry.get(request.operation_type)
            if handler is None:
                raise OperationFailure(ErrorCode.UNKNOWN_OPERATION, "unknown operation")
            result = await handler(context, request.input)
            await self.store.complete(record.operation_id, result.output, result.provenance)
        except OperationFailure as exc:
            await self.store.fail(record.operation_id, exc.to_error())
        except ModelError as exc:
            await self.store.fail(
                record.operation_id,
                OperationError(
                    code=ErrorCode.MODEL_UNAVAILABLE, retryable=exc.retryable, message=str(exc)
                ),
            )
        except OperationCancelledError:
            await self.store.fail(
                record.operation_id,
                OperationError(code=ErrorCode.CANCELLED, retryable=False, message="cancelled"),
            )
        except Exception:
            await self.store.fail(
                record.operation_id,
                OperationError(code=ErrorCode.INTERNAL, retryable=False, message="internal error"),
            )
        return True

    async def run_forever(self, poll_interval: float = 0.2) -> None:
        while True:
            if not await self.run_once():
                await asyncio.sleep(poll_interval)
