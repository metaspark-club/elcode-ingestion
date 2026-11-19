"""Protect idempotency (architecture §7) and cancellation (decision #11)."""

import asyncio
from collections.abc import Callable, Coroutine
from datetime import timedelta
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


@pytest.mark.parametrize("name", ["retry", "exhausted", "fresh", "cancel", "other"])
def test_recovery(name: str) -> None:
    """Protect #58 bounded recovery and cancellation."""

    async def run() -> None:
        store = InMemoryOperationStore()
        first, _ = await store.create(request())
        if name == "other":
            await store.claim_next()
            await store.complete(first.operation_id, {}, provenance())
            failed, _ = await store.create(request("failed"))
            await store.claim_next()
            await store.fail(
                failed.operation_id,
                OperationError(code=ErrorCode.INTERNAL, retryable=False, message="failed"),
            )
            queued, _ = await store.create(request("queued"))
            assert await store.requeue_stale(0, 3) == 0
            for record, status in (
                (queued, OperationStatus.QUEUED),
                (failed, OperationStatus.FAILED),
                (first, OperationStatus.SUCCEEDED),
            ):
                current = await store.get(record.operation_id)
                assert current is not None and current.status == status
            return
        claimed = await store.claim_next()
        assert claimed is not None and claimed.claimed_at is not None
        now = claimed.claimed_at + timedelta(seconds=100)
        if name == "exhausted":
            for _ in range(2):
                assert await store.requeue_stale(10, 3, now) == 1
                claimed = await store.claim_next()
                assert claimed is not None and claimed.claimed_at is not None
                now = claimed.claimed_at + timedelta(seconds=100)
        if name == "cancel":
            await store.request_cancel(first.operation_id)
        assert await store.requeue_stale(1000 if name == "fresh" else 10, 3, now) == (
            0 if name == "fresh" else 1
        )
        result = await store.get(first.operation_id)
        assert result is not None
        if name == "retry":
            assert result.status == OperationStatus.QUEUED and result.claimed_at is None
            claimed = await store.claim_next()
            assert claimed is not None and claimed.attempts == 2
        elif name == "exhausted":
            assert result.status == OperationStatus.FAILED
            assert result.error == OperationError(
                code=ErrorCode.TIMEOUT, retryable=True, message="worker lost"
            )
        elif name == "cancel":
            assert result.status == OperationStatus.CANCELLED and result.result is None
        else:
            assert result.status == OperationStatus.RUNNING

    asyncio.run(run())
