"""Protect decision #11 durability and architecture §7 idempotency."""

import asyncio
import os
from collections.abc import Iterator

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from ingestion.contracts.envelope import (
    ErrorCode,
    OperationError,
    OperationRequest,
    OperationStatus,
    OperationType,
    Provenance,
)
from ingestion.operations.db import create_schema, metadata
from ingestion.operations.postgres_store import PostgresOperationStore
from ingestion.operations.store import RequestIdConflictError

URL = os.environ.get("INGESTION_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="INGESTION_TEST_DATABASE_URL is not set")


def request(request_id: str = "request-1", input_hash: str = "hash-1") -> OperationRequest:
    return OperationRequest(
        request_id=request_id,
        operation_type=OperationType.PARSE_DOCUMENT,
        brand_id="brand-1",
        snapshot_id="snapshot-1",
        input_hash=input_hash,
        input={"text": "example"},
    )


def provenance() -> Provenance:
    return Provenance(
        operation_type=OperationType.PARSE_DOCUMENT,
        implementation="parser.text@1.0.0",
        schema_version="1.0.0",
        input_hash="hash-1",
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
    first, created = await store.create(request())
    assert created
    if name == "same":
        second, again = await store.create(request())
        assert not again and first.operation_id == second.operation_id
    elif name == "conflict":
        with pytest.raises(RequestIdConflictError):
            await store.create(request(input_hash="different"))
    elif name in ("fifo", "concurrent"):
        second, _ = await store.create(request("request-2"))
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
        assert all(r is not None and r.status == OperationStatus.RUNNING for r in claimed)
        assert await store.claim_next() is None
    elif name == "cancel_queued":
        cancelled = await store.request_cancel(first.operation_id)
        assert cancelled is not None and cancelled.status == OperationStatus.CANCELLED
        assert await store.claim_next() is None
    elif name == "cancel_running":
        await store.claim_next()
        pending = await store.request_cancel(first.operation_id)
        assert pending is not None and pending.cancel_requested
        cancelled = await store.complete(first.operation_id, {"text": "result"}, provenance())
        assert cancelled.status == OperationStatus.CANCELLED and cancelled.result is None
    elif name == "complete_fail":
        await store.claim_next()
        completed = await store.complete(first.operation_id, {"text": "result"}, provenance())
        assert completed.status == OperationStatus.SUCCEEDED and completed.result is not None
        assert completed.result.operation_id == first.operation_id
        assert completed.result.request_id == "request-1"
        assert completed.result.snapshot_id == "snapshot-1"
        assert completed.result.input_hash == "hash-1"
        assert completed.result.output == {"text": "result"}
        assert completed.result.provenance == provenance()
        second, _ = await store.create(request("request-2"))
        await store.claim_next()
        error = OperationError(code=ErrorCode.INTERNAL, retryable=False, message="failed")
        failed = await store.fail(second.operation_id, error)
        assert failed.status == OperationStatus.FAILED and failed.error == error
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
