"""Protect idempotency (architecture §7) and cancellation (decision #11)."""

import asyncio
from collections.abc import Callable, Coroutine
from typing import Any

import pytest

from ingestion.contracts.envelope import (
    ErrorCode,
    OperationError,
    OperationRequest,
    OperationStatus,
    OperationType,
    Provenance,
)
from ingestion.operations.memory_store import InMemoryOperationStore
from ingestion.operations.store import RequestIdConflictError


def request(request_id: str = "request-1", input_hash: str = "hash-1") -> OperationRequest:
    return OperationRequest(
        request_id=request_id,
        operation_type=OperationType.PARSE_DOCUMENT,
        brand_id="brand-1",
        snapshot_id="snapshot-1",
        input_hash=input_hash,
        input={"text": "example"},
    )


async def same_request() -> None:
    store = InMemoryOperationStore()
    first, created = await store.create(request())
    second, created_again = await store.create(request())
    assert created and not created_again
    assert first.operation_id == second.operation_id


async def conflicting_request() -> None:
    store = InMemoryOperationStore()
    await store.create(request())
    with pytest.raises(RequestIdConflictError):
        await store.create(request(input_hash="different"))


async def claim_fifo() -> None:
    store = InMemoryOperationStore()
    first, _ = await store.create(request())
    second, _ = await store.create(request("request-2"))
    for expected in (first.operation_id, second.operation_id):
        claimed = await store.claim_next()
        assert claimed is not None
        assert claimed.operation_id == expected
        assert claimed.status == OperationStatus.RUNNING
    assert await store.claim_next() is None


async def cancel_queued() -> None:
    store = InMemoryOperationStore()
    record, _ = await store.create(request())
    cancelled = await store.request_cancel(record.operation_id)
    assert cancelled is not None
    assert cancelled.status == OperationStatus.CANCELLED
    assert await store.claim_next() is None


def provenance() -> Provenance:
    return Provenance(
        operation_type=OperationType.PARSE_DOCUMENT,
        implementation="parser.text@1.0.0",
        schema_version="1.0.0",
        input_hash="hash-1",
    )


async def cancel_running_then_complete() -> None:
    store = InMemoryOperationStore()
    record, _ = await store.create(request())
    await store.claim_next()
    pending = await store.request_cancel(record.operation_id)
    assert pending is not None
    assert pending.status == OperationStatus.RUNNING and pending.cancel_requested
    cancelled = await store.complete(record.operation_id, {"text": "result"}, provenance())
    assert cancelled.status == OperationStatus.CANCELLED
    assert cancelled.result is None


async def complete_running() -> None:
    store = InMemoryOperationStore()
    record, _ = await store.create(request())
    await store.claim_next()
    completed = await store.complete(record.operation_id, {"text": "result"}, provenance())
    assert completed.status == OperationStatus.SUCCEEDED
    assert completed.result is not None
    assert completed.result.operation_id == record.operation_id
    assert completed.result.request_id == "request-1"
    assert completed.result.snapshot_id == "snapshot-1"
    assert completed.result.input_hash == "hash-1"
    assert completed.result.output == {"text": "result"}
    assert completed.result.provenance == provenance()


async def fail_running() -> None:
    store = InMemoryOperationStore()
    record, _ = await store.create(request())
    await store.claim_next()
    error = OperationError(code=ErrorCode.INTERNAL, retryable=False, message="failed")
    failed = await store.fail(record.operation_id, error)
    assert failed.status == OperationStatus.FAILED
    assert failed.error == error


async def complete_queued() -> None:
    store = InMemoryOperationStore()
    record, _ = await store.create(request())
    with pytest.raises(ValueError, match="operation is not running"):
        await store.complete(record.operation_id, {}, provenance())


async def cancel_unknown() -> None:
    assert await InMemoryOperationStore().request_cancel("unknown") is None


@pytest.mark.parametrize(
    "scenario",
    [
        same_request,
        conflicting_request,
        claim_fifo,
        cancel_queued,
        cancel_running_then_complete,
        complete_running,
        fail_running,
        complete_queued,
        cancel_unknown,
    ],
)
def test_operation_store_scenarios(scenario: Callable[[], Coroutine[Any, Any, None]]) -> None:
    """Protect architecture §7 idempotency, FIFO, and cancellation rules."""
    asyncio.run(scenario())
