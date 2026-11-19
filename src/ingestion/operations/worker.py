"""Claim and execute queued operations."""

import asyncio
import logging
from time import perf_counter

from ingestion.contracts.envelope import ErrorCode, OperationError, OperationStatus
from ingestion.observability.logs import log_event
from ingestion.observability.metrics import Metrics
from ingestion.operations.context import OperationCancelledError, OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.registry import OperationRegistry
from ingestion.operations.store import OperationStore
from ingestion.ports.errors import ModelError

logger = logging.getLogger("ingestion.worker")


class OperationWorker:
    def __init__(
        self, store: OperationStore, registry: OperationRegistry, metrics: Metrics | None = None
    ) -> None:
        self.store = store
        self.registry = registry
        self.metrics = metrics
        self._operation_id: str | None = None

    async def run_once(self) -> bool:
        record = await self.store.claim_next()
        if record is None:
            return False
        self._operation_id = record.operation_id
        request = record.request
        started = perf_counter()
        log_event(
            logger,
            "operation_started",
            operation_id=record.operation_id,
            request_id=request.request_id,
            brand_id=request.brand_id,
            operation_type=request.operation_type,
            attempt=record.attempts,
        )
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
            record = await self.store.complete(
                record.operation_id, result.output, result.provenance
            )
        except OperationFailure as exc:
            record = await self.store.fail(record.operation_id, exc.to_error())
        except ModelError as exc:
            record = await self.store.fail(
                record.operation_id,
                OperationError(
                    code=ErrorCode.MODEL_UNAVAILABLE, retryable=exc.retryable, message=str(exc)
                ),
            )
        except OperationCancelledError:
            record = await self.store.fail(
                record.operation_id,
                OperationError(code=ErrorCode.CANCELLED, retryable=False, message="cancelled"),
            )
        except Exception:
            record = await self.store.fail(
                record.operation_id,
                OperationError(code=ErrorCode.INTERNAL, retryable=False, message="internal error"),
            )
        duration_ms = (perf_counter() - started) * 1000
        error_code = (
            record.error.code if record.status == OperationStatus.FAILED and record.error else None
        )
        log_event(
            logger,
            "operation_finished",
            operation_id=record.operation_id,
            request_id=request.request_id,
            brand_id=request.brand_id,
            operation_type=request.operation_type,
            status=record.status,
            duration_ms=duration_ms,
            error_code=error_code,
            attempt=record.attempts,
        )
        if self.metrics is not None:
            self.metrics.record_operation(
                request.operation_type, record.status, duration_ms, error_code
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
            except Exception:
                logger.error(
                    "worker_error", extra={"event_fields": {"operation_id": self._operation_id}}
                )
                await asyncio.sleep(poll_interval)
