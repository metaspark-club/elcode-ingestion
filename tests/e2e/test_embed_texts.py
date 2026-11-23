"""Protect embedding templates, batching, limits and provenance (decisions #7 and #13)."""

import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ingestion.adapters.fakes.embedding import FakeEmbedding
from ingestion.agents.embedding_text import build_embedding_text
from ingestion.contracts.embedding import EmbedItem
from ingestion.contracts.envelope import OperationType
from ingestion.main import create_app
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.embed_texts import make_embed_texts_handler
from ingestion.operations.memory_store import InMemoryOperationStore
from ingestion.operations.registry import OperationRegistry
from ingestion.operations.worker import OperationWorker
from ingestion.settings import Settings
from tests.requests import payload


@pytest.mark.parametrize(
    "scenario", ["happy", "batch", "missing", "duplicate", "limit", "dimensions", "cancel"]
)
def test_embed_texts_scenarios(scenario: str) -> None:
    """Protect operation results and guards from decisions #7 and #13."""
    items: list[dict[str, Any]] = [
        {"item_id": "one", "type": "passage", "fields": {"text": "A passage"}},
        {"item_id": "two", "type": "photo_description", "fields": {"description": "A photo"}},
    ]
    if scenario in ("batch", "limit"):
        items = [
            {"item_id": str(i), "type": "passage", "fields": {"text": f"Text {i}"}}
            for i in range(40 if scenario == "batch" else 65)
        ]
    if scenario == "missing":
        items[1]["fields"] = {}
    if scenario == "duplicate":
        items[1]["item_id"] = "one"
    embedder = FakeEmbedding(dimensions=8 if scenario == "dimensions" else 1024)
    store = InMemoryOperationStore()
    registry = OperationRegistry()
    handler = make_embed_texts_handler(embedder)

    async def cancel_before_run(ctx: OperationContext, data: dict[str, Any]) -> HandlerOutput:
        await ctx.store.request_cancel(ctx.operation_id)
        return await handler(ctx, data)

    registry.register(
        OperationType.ingestion_embed_texts, cancel_before_run if scenario == "cancel" else handler
    )
    app = create_app(
        Settings(service_secret=SecretStr("test-secret")),
        store=store,
        registry=registry,
        start_worker=False,
    )
    body = payload("embed_texts", {"items": items}, depends_on=[])
    with TestClient(app, headers={"X-Service-Secret": "test-secret"}) as client:
        response = client.post("/v1/operations", json=body)
        if scenario == "limit":
            assert response.status_code == 400
            assert response.json()["code"] == "invalid_request"
            assert asyncio.run(store.claim_next()) is None
            return
        assert response.status_code == 202
        path = f"/v1/operations/{response.json()['operation_id']}"
        assert asyncio.run(OperationWorker(store, registry).run_once())
        state = client.get(path).json()
        if scenario in ("missing", "duplicate", "dimensions"):
            assert state["state"] == "failed"
            assert state["error"]["code"] == (
                "internal" if scenario == "dimensions" else "invalid_request"
            )
            if scenario == "dimensions":
                assert state["error"]["message"] == "embedding dimension mismatch"
            if scenario == "missing":
                assert not embedder.calls
        elif scenario == "cancel":
            assert state["state"] == "cancelled"
            assert not embedder.calls
        else:
            assert state["state"] == "succeeded"
            result = client.get(f"{path}/result").json()
            assert [entry["item_id"] for entry in result["output"]["results"]] == [
                item["item_id"] for item in items
            ]
            if scenario == "happy":
                assert [entry["text"] for entry in result["output"]["results"]] == [
                    build_embedding_text(EmbedItem.model_validate(item)) for item in items
                ]
                assert all(len(entry["vector"]) == 1024 for entry in result["output"]["results"])
                assert all(
                    isinstance(value, float)
                    for entry in result["output"]["results"]
                    for value in entry["vector"]
                )
                assert result["provenance"]["model"] == "fake-embedding@1"
                assert result["provenance"]["calls"][0]["prompt"] is None
            else:
                assert len(result["provenance"]["calls"]) == 2
                assert [len(batch) for batch in embedder.calls] == [32, 8]
