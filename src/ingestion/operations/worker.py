"""Claim and execute queued operations."""

import asyncio
import logging
from contextlib import suppress
from time import perf_counter

from ingestion.contracts.envelope import ErrorCode, OperationState, operation_error
from ingestion.observability.logs import log_event, log_failure
from ingestion.observability.metrics import Metrics
from ingestion.operations.context import OperationCancelledError, OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.registry import OperationRegistry
from ingestion.operations.store import OperationStore
from ingestion.ports.errors import ModelError

logger = logging.getLogger("ingestion.worker")


class OperationWorker:
    def __init__(
        self,
        store: OperationStore,
        registry: OperationRegistry,
        metrics: Metrics | None = None,
        heartbeat_seconds: float | None = None,
    ) -> None:
        self.store = store
        self.registry = registry
        self.metrics = metrics
        # While a handler runs, refresh the claim this often. It must be well below the stale
        # limit, or a long operation looks abandoned and a second worker takes it.
        self.heartbeat_seconds = heartbeat_seconds
        self._operation_id: str | None = None

    async def _heartbeat(self, operation_id: str) -> None:
        assert self.heartbeat_seconds is not None
        while True:
            await asyncio.sleep(self.heartbeat_seconds)
            try:
                await self.store.heartbeat(operation_id)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log_failure(logger, "heartbeat_failed", exc, operation_id=operation_id)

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
            request_id=request.request_id.root,
            brand_id=request.brand_id.root,
            operation_type=request.operation_type,
            attempt=record.attempts,
        )
        context = OperationContext(
            operation_id=record.operation_id,
            request_id=request.request_id.root,
            brand_id=request.brand_id.root,
            snapshot_id=request.snapshot_id.root,
            input_hash=request.input_hash.root,
            store=self.store,
        )
        heartbeat = (
            asyncio.create_task(self._heartbeat(record.operation_id))
            if self.heartbeat_seconds is not None
            else None
        )
        try:
            handler = self.registry.get(request.operation_type)
            if handler is None:
                raise OperationFailure(ErrorCode.INVALID_REQUEST, "unknown operation")
            result = await handler(context, request.input)
            record = await self.store.complete(
                record.operation_id, result.output, result.provenance
            )
        except OperationFailure as exc:
            record = await self.store.fail(record.operation_id, exc.to_error())
        except ModelError:
            record = await self.store.fail(
                record.operation_id,
                operation_error(ErrorCode.UNAVAILABLE, "model unavailable"),
            )
        except OperationCancelledError:
            record = await self.store.fail(
                record.operation_id,
                operation_error(ErrorCode.INTERNAL, "cancellation state lost"),
            )
        except Exception as exc:
            # The stored error stays generic; the log says what failed and where.
            log_failure(
                logger,
                "operation_failed_unexpectedly",
                exc,
                operation_id=record.operation_id,
                operation_type=request.operation_type,
            )
            record = await self.store.fail(
                record.operation_id,
                operation_error(ErrorCode.INTERNAL, "internal error"),
            )
        finally:
            if heartbeat is not None:
                heartbeat.cancel()
                with suppress(asyncio.CancelledError):
                    await heartbeat
        duration_ms = (perf_counter() - started) * 1000
        error_code = (
            record.error.code if record.status == OperationState.failed and record.error else None
        )
        log_event(
            logger,
            "operation_finished",
            operation_id=record.operation_id,
            request_id=request.request_id.root,
            brand_id=request.brand_id.root,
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
            except Exception as exc:
                log_failure(logger, "worker_error", exc, operation_id=self._operation_id)
                await asyncio.sleep(poll_interval)
