"""Protect #58 worker survival, recovery, and log privacy."""

import asyncio
import logging
from contextlib import suppress
from typing import Any

import pytest

from ingestion.contracts.envelope import (
    OperationRequest,
    OperationState,
    OperationType,
    Provenance,
)
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.memory_store import InMemoryOperationStore
from ingestion.operations.registry import OperationRegistry
from ingestion.operations.store import OperationRecord
from ingestion.operations.worker import OperationWorker
from tests.requests import stored_request


@pytest.mark.parametrize("scenario", ["store", "handler", "secret", "recovery"])
def test_worker_resilience(scenario: str, caplog: pytest.LogCaptureFixture) -> None:
    """Protect #58 recovery, exception isolation and request-data secrecy."""

    async def run() -> None:
        class Store(InMemoryOperationStore):
            first = True

            async def claim_next(self) -> OperationRecord | None:
                if self.first and scenario in ("store", "secret"):
                    self.first = False
                    raise ValueError("secret-request-content")
                return await super().claim_next()

        store = Store()
        registry = OperationRegistry()
        finished = asyncio.Event()

        async def handler(context: OperationContext, data: dict[str, Any]) -> HandlerOutput:
            if data["fail"]:
                raise ValueError("secret-request-content")
            finished.set()
            return HandlerOutput(
                output={},
                provenance=Provenance.model_validate(
                    {
                        "prompt_version": None,
                        "model": None,
                        "pipeline_version": "test@1.0.0",
                    }
                ),
            )

        registry.register(OperationType.ingestion_parse_document, handler)

        def request(key: str, fail: bool = False) -> OperationRequest:
            return stored_request(key, input={"fail": fail})

        if scenario == "handler":
            failed, _ = await store.create(request("failed", True))
        record, _ = await store.create(request("ok"))
        if scenario == "recovery":
            await store.claim_next()
        task = asyncio.create_task(
            OperationWorker(store, registry).run_forever(
                poll_interval=0.001, stale_seconds=-1 if scenario == "recovery" else 900
            )
        )
        try:
            await asyncio.wait_for(finished.wait(), timeout=2)
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        current = await store.get(record.operation_id)
        assert current is not None and current.status == OperationState.succeeded
        if scenario == "handler":
            current = await store.get(failed.operation_id)
            assert current is not None and current.status == OperationState.failed

    with caplog.at_level(logging.ERROR, logger="ingestion.worker"):
        asyncio.run(run())
    if scenario in ("secret", "handler"):
        # Unexpected errors are traceable (what and where) without exposing request content.
        fields = [getattr(r, "event_fields", {}) for r in caplog.records]
        assert any(f.get("error_type") == "ValueError" and f.get("error_location") for f in fields)
        assert "secret-request-content" not in caplog.text
        assert "secret-request-content" not in str(fields)


def test_heartbeat_keeps_a_long_operation_from_looking_abandoned() -> None:
    """Protect #58 recovery: a live long operation is not requeued as stale (two workers)."""

    async def run(heartbeat_seconds: float | None) -> tuple[int, OperationRecord | None]:
        store = InMemoryOperationStore()
        registry = OperationRegistry()
        release = asyncio.Event()

        async def handler(context: OperationContext, data: dict[str, Any]) -> HandlerOutput:
            await release.wait()
            return HandlerOutput(
                output={},
                provenance=Provenance.model_validate(
                    {"prompt_version": None, "model": None, "pipeline_version": "test@1.0.0"}
                ),
            )

        registry.register(OperationType.ingestion_parse_document, handler)
        record, _ = await store.create(stored_request("slow", input={}))
        worker = OperationWorker(store, registry, heartbeat_seconds=heartbeat_seconds)
        task = asyncio.create_task(worker.run_once())
        await asyncio.sleep(0.6)  # the operation has now been running longer than the limit
        requeued = await store.requeue_stale(0.3, 3)  # what a second worker would do
        release.set()
        # In the control run the claim was lost, so finishing raises "operation is not running".
        with suppress(ValueError):
            await task
        return requeued, await store.get(record.operation_id)

    requeued, current = asyncio.run(run(heartbeat_seconds=0.02))
    assert requeued == 0
    assert current is not None and current.status == OperationState.succeeded
    assert current.attempts == 1
    # Control: without a heartbeat the same operation is wrongly taken for abandoned.
    assert asyncio.run(run(heartbeat_seconds=None))[0] == 1
