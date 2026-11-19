"""Protect parse_document routing, limits, provenance, and cancellation (decisions #3 and #9)."""

import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ingestion.adapters.fakes.files import InMemoryFiles
from ingestion.contracts.envelope import OperationType
from ingestion.main import create_app
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.memory_store import InMemoryOperationStore
from ingestion.operations.parse_document import make_parse_document_handler
from ingestion.operations.registry import OperationRegistry
from ingestion.operations.worker import OperationWorker
from ingestion.parsing.passages import ParseLimits
from ingestion.parsing.text_parser import TextParser
from ingestion.settings import Settings


class TrackingFiles(InMemoryFiles):
    def __init__(self, files: dict[str, bytes]) -> None:
        super().__init__(files)
        self.read_called = False

    async def read(self, file_ref: str, max_bytes: int) -> bytes:
        self.read_called = True
        return await super().read(file_ref, max_bytes)


@pytest.mark.parametrize(
    ("scenario", "error"),
    [
        ("happy", None),
        ("unsupported", "unsupported_file_type"),
        ("missing", "file_unreadable"),
        ("too_large", "file_too_large"),
        ("empty", "no_text_layer"),
        ("passage_limit", "limit_exceeded"),
        ("invalid", "invalid_input"),
        ("cancel", None),
    ],
)
def test_parse_document_scenarios(scenario: str, error: str | None) -> None:
    """Protect parser errors, limit guards, cancellation, and provenance (#9, rule 6)."""
    content = b"# Heading\n\nFirst paragraph.\n\nSecond paragraph."
    files = TrackingFiles({"file-1": b"" if scenario == "empty" else content})
    store = InMemoryOperationStore()
    registry = OperationRegistry()
    handler = make_parse_document_handler(
        files,
        [TextParser()],
        limits=ParseLimits(max_passages=1) if scenario == "passage_limit" else ParseLimits(),
        max_file_bytes=10 if scenario == "too_large" else 20_000_000,
    )

    async def cancel_before_read(ctx: OperationContext, data: dict[str, Any]) -> HandlerOutput:
        await ctx.store.request_cancel(ctx.operation_id)
        return await handler(ctx, data)

    registry.register(
        OperationType.PARSE_DOCUMENT, cancel_before_read if scenario == "cancel" else handler
    )
    payload: dict[str, Any] = {
        "request_id": "request-1",
        "operation_type": "parse_document",
        "brand_id": "brand-1",
        "snapshot_id": "snapshot-1",
        "input_hash": "hash-1",
        "input": {
            "file_ref": "missing" if scenario == "missing" else "file-1",
            "mime_type": "application/zip" if scenario == "unsupported" else "text/markdown",
        },
    }
    if scenario == "invalid":
        del payload["input"]["file_ref"]
    app = create_app(
        Settings(service_secret=SecretStr("test-secret")),
        store=store,
        registry=registry,
        start_worker=False,
    )
    with TestClient(app, headers={"X-Service-Secret": "test-secret"}) as client:
        response = client.post("/v1/operations", json=payload)
        assert response.status_code == 202
        path = f"/v1/operations/{response.json()['operation_id']}"
        assert asyncio.run(OperationWorker(store, registry).run_once()) is True
        state = client.get(path).json()
        if error is not None:
            assert state["status"] == "failed"
            assert state["error"]["code"] == error
        elif scenario == "cancel":
            assert state["status"] == "cancelled"
            assert not files.read_called
            assert client.get(f"{path}/result").status_code == 409
        else:
            assert state["status"] == "succeeded"
            response = client.get(f"{path}/result")
            assert response.status_code == 200
            result = response.json()
            passages = result["output"]["passages"]
            assert len(passages) == 2
            assert [p["locator"]["heading_path"] for p in passages] == [["Heading"], ["Heading"]]
            assert result["provenance"]["implementation"] == "parser.text@1.0.0"
            assert result["provenance"]["input_hash"] == payload["input_hash"]
