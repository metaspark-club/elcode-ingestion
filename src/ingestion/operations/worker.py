"""Claim and execute queued operations."""

import asyncio
import logging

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
        self._operation_id: str | None = None

    async def run_once(self) -> bool:
        record = await self.store.claim_next()
        if record is None:
            return False
        self._operation_id = record.operation_id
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
        except Exception as exc:
            logging.getLogger("ingestion.worker").exception(
                "worker error %s operation_id=%s",
                type(exc).__name__,
                record.operation_id,
                exc_info=False,
            )
            await self.store.fail(
                record.operation_id,
                OperationError(code=ErrorCode.INTERNAL, retryable=False, message="internal error"),
            )
        return True

    async def run_forever(
        self,
        poll_interval: float = 0.2,
        recovery_interval: float = 30.0,
        stale_seconds: float = 900,
        max_attempts: int = 3,
    ) -> None:
        loop = asyncio.get_running_loop()
        next_recovery = 0.0
        while True:
            self._operation_id = None
            try:
                if loop.time() >= next_recovery:
                    await self.store.requeue_stale(stale_seconds, max_attempts)
                    next_recovery = loop.time() + recovery_interval
                if not await self.run_once():
                    await asyncio.sleep(poll_interval)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logging.getLogger("ingestion.worker").exception(
                    "worker error %s operation_id=%s",
                    type(exc).__name__,
                    self._operation_id,
                    exc_info=False,
                )
                await asyncio.sleep(poll_interval)
