"""Protect decision #11 durability and architecture §7 idempotency."""

import asyncio
import os
from collections.abc import Iterator
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from ingestion.contracts.envelope import (
    ErrorCode,
    OperationError,
    OperationState,
    Provenance,
)
from ingestion.operations.db import create_schema, metadata, operations
from ingestion.operations.postgres_store import PostgresOperationStore
from ingestion.operations.store import RequestIdConflictError
from tests.requests import OTHER_HASH, stored_request

URL = os.environ.get("INGESTION_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="INGESTION_TEST_DATABASE_URL is not set")


def provenance() -> Provenance:
    return Provenance.model_validate(
        {"prompt_version": None, "model": None, "pipeline_version": "parser.text@1.0.0"}
    )


async def setup() -> AsyncEngine:
    assert URL is not None
    engine = create_async_engine(URL)
    async with engine.begin() as conn:
        await conn.run_sync(metadata.drop_all)
    await create_schema(engine)
    return engine


@pytest.fixture
def database() -> Iterator[tuple[asyncio.AbstractEventLoop, AsyncEngine]]:
    loop = asyncio.SelectorEventLoop()
    engine = loop.run_until_complete(setup())
    try:
        yield loop, engine
    finally:
        loop.run_until_complete(engine.dispose())
        loop.close()


async def scenarios(engine: AsyncEngine, name: str) -> None:
    store = PostgresOperationStore(engine)
    first, created = await store.create(stored_request())
    assert created
    if name == "same":
        second, again = await store.create(stored_request())
        assert not again and first.operation_id == second.operation_id
    elif name == "conflict":
        with pytest.raises(RequestIdConflictError):
            await store.create(stored_request(input_hash=OTHER_HASH))
    elif name in ("fifo", "concurrent"):
        second, _ = await store.create(stored_request("request-2"))
        if name == "fifo":
            claimed = [await store.claim_next(), await store.claim_next()]
            assert [r.operation_id for r in claimed if r] == [
                first.operation_id,
                second.operation_id,
            ]
        else:
            claimed = list(await asyncio.gather(store.claim_next(), store.claim_next()))
            assert {r.operation_id for r in claimed if r} == {
                first.operation_id,
                second.operation_id,
            }
        assert all(r is not None and r.status == OperationState.running for r in claimed)
        assert await store.claim_next() is None
    elif name == "skip_locked":
        # Another worker is busy with the oldest job: its row is locked, not yet claimed.
        # The next claim must skip it and take the next job instead of waiting or returning None.
        second, _ = await store.create(stored_request("request-2"))
        async with engine.begin() as holder:
            await holder.execute(
                select(operations)
                .where(operations.c.operation_id == first.operation_id)
                .with_for_update()
            )
            claimed_one = await asyncio.wait_for(store.claim_next(), timeout=5)
        assert claimed_one is not None and claimed_one.operation_id == second.operation_id
    elif name == "heartbeat":
        claimed_first = await store.claim_next()
        assert claimed_first is not None and claimed_first.claimed_at is not None
        await asyncio.sleep(0.05)
        await store.heartbeat(first.operation_id)
        refreshed = await store.get(first.operation_id)
        assert refreshed is not None and refreshed.claimed_at is not None
        assert refreshed.claimed_at > claimed_first.claimed_at
        # A finished operation has no claim to refresh.
        done = await store.complete(first.operation_id, {"text": "result"}, provenance())
        await store.heartbeat(first.operation_id)
        assert await store.get(first.operation_id) == done
    elif name == "cancel_queued":
        cancelled = await store.request_cancel(first.operation_id)
        assert cancelled is not None and cancelled.status == OperationState.cancelled
        assert await store.claim_next() is None
    elif name == "cancel_running":
        await store.claim_next()
        pending = await store.request_cancel(first.operation_id)
        assert pending is not None and pending.cancel_requested
        cancelled = await store.complete(first.operation_id, {"text": "result"}, provenance())
        assert cancelled.status == OperationState.cancelled and cancelled.result is None
    elif name == "complete_fail":
        await store.claim_next()
        completed = await store.complete(first.operation_id, {"text": "result"}, provenance())
        assert completed.status == OperationState.succeeded and completed.result is not None
        assert completed.result.operation_id.root == first.operation_id
        assert completed.result.request_id == stored_request().request_id
        assert completed.result.snapshot_id == stored_request().snapshot_id
        assert completed.result.input_hash == stored_request().input_hash
        assert completed.result.output == {"text": "result"}
        assert completed.result.provenance == provenance()
        second, _ = await store.create(stored_request("request-2"))
        await store.claim_next()
        error = OperationError(code=ErrorCode.INTERNAL, retryable=False, message="failed")
        failed = await store.fail(second.operation_id, error)
        assert failed.status == OperationState.failed and failed.error == error
    elif name == "restart":
        assert await PostgresOperationStore(engine).get(first.operation_id) == first
    else:
        raise AssertionError(name)


@pytest.mark.parametrize(
    "name",
    [
        "same",
        "conflict",
        "fifo",
        "concurrent",
        "skip_locked",
        "heartbeat",
        "cancel_queued",
        "cancel_running",
        "complete_fail",
        "restart",
    ],
)
def test_postgres_scenarios(
    name: str, database: tuple[asyncio.AbstractEventLoop, AsyncEngine]
) -> None:
    """Protect idempotency, FIFO claims, cancellation and durability."""
    loop, engine = database
    loop.run_until_complete(scenarios(engine, name))


@pytest.mark.parametrize("name", ["retry", "exhausted", "fresh", "cancel", "other"])
def test_recovery(name: str, database: tuple[asyncio.AbstractEventLoop, AsyncEngine]) -> None:
    """Protect #58 bounded durable recovery and cancellation."""
    loop, engine = database

    async def run() -> None:
        store = PostgresOperationStore(engine)
        first, _ = await store.create(stored_request())
        if name == "other":
            await store.claim_next()
            await store.complete(first.operation_id, {}, provenance())
            failed, _ = await store.create(stored_request("failed"))
            await store.claim_next()
            await store.fail(
                failed.operation_id,
                OperationError(code=ErrorCode.INTERNAL, retryable=False, message="failed"),
            )
            queued, _ = await store.create(stored_request("queued"))
            assert await store.requeue_stale(0, 3) == 0
            for record, status in (
                (queued, OperationState.queued),
                (failed, OperationState.failed),
                (first, OperationState.succeeded),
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
            assert result.status == OperationState.queued and result.claimed_at is None
            claimed = await store.claim_next()
            assert claimed is not None and claimed.attempts == 2
        elif name == "exhausted":
            assert result.status == OperationState.failed
            assert result.error == OperationError(
                code=ErrorCode.TIMEOUT, retryable=False, message="worker lost"
            )
        elif name == "cancel":
            assert result.status == OperationState.cancelled and result.result is None
        else:
            assert result.status == OperationState.running

    loop.run_until_complete(run())
