"""Protect #58 worker survival, recovery, and log privacy."""

import asyncio
import logging
from typing import Any

import pytest

from ingestion.contracts.envelope import (
    OperationRequest,
    OperationStatus,
    OperationType,
    Provenance,
)
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.memory_store import InMemoryOperationStore
from ingestion.operations.registry import OperationRegistry
from ingestion.operations.store import OperationRecord
from ingestion.operations.worker import OperationWorker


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
                provenance=Provenance(
                    operation_type=OperationType.PARSE_DOCUMENT,
                    implementation="test@1.0.0",
                    schema_version="1.0.0",
                    input_hash="hash",
                ),
            )

        registry.register(OperationType.PARSE_DOCUMENT, handler)

        def request(key: str, fail: bool = False) -> OperationRequest:
            return OperationRequest(
                request_id=key,
                operation_type=OperationType.PARSE_DOCUMENT,
                brand_id="brand",
                snapshot_id="snapshot",
                input_hash="hash",
                input={"fail": fail},
            )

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
        assert current is not None and current.status == OperationStatus.SUCCEEDED
        if scenario == "handler":
            current = await store.get(failed.operation_id)
            assert current is not None and current.status == OperationStatus.FAILED

    with caplog.at_level(logging.ERROR, logger="ingestion.worker"):
        asyncio.run(run())
    if scenario == "secret":
        assert caplog.records
        assert "secret-request-content" not in caplog.text
