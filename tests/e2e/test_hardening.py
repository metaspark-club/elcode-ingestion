"""Protect pilot content isolation, request limits and authentication (#15, doc 12 §12.3)."""

import asyncio
import logging
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ingestion.contracts.envelope import OperationType, Provenance
from ingestion.main import create_app
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.memory_store import InMemoryOperationStore
from ingestion.operations.registry import OperationRegistry
from ingestion.operations.worker import OperationWorker
from ingestion.settings import Settings
from tests.requests import SOURCE_ID, payload

HEADERS = {"X-Service-Secret": "test-secret"}
PAYLOAD = payload("parse_document", {"text": "PRIVATE-BRAND-TEXT", "source_revision_id": SOURCE_ID})


async def success(context: OperationContext, data: dict[str, Any]) -> HandlerOutput:
    return HandlerOutput(
        output=data,
        provenance=Provenance.model_validate(
            {"prompt_version": None, "model": None, "pipeline_version": "test.echo@1.0.0"}
        ),
    )


async def crash(context: OperationContext, data: dict[str, Any]) -> HandlerOutput:
    raise RuntimeError("PRIVATE-BRAND-TEXT")


@pytest.mark.parametrize(
    "scenario", ["private", "metrics", "unauthorized", "limit", "streamed", "health"]
)
def test_hardening(
    scenario: str, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    """Protect logs, aggregate metrics, shared-secret access and pre-read size rejection."""
    store = InMemoryOperationStore()
    registry = OperationRegistry()
    registry.register(
        OperationType.ingestion_parse_document, crash if scenario == "private" else success
    )
    settings = Settings(
        service_secret=SecretStr("test-secret"),
        max_request_bytes=100 if scenario in {"limit", "streamed", "health"} else 5_000_000,
    )
    app = create_app(settings, store=store, registry=registry, start_worker=False)
    worker = OperationWorker(store, registry, app.state.metrics)
    caplog.set_level(logging.INFO)
    with TestClient(app) as client:
        if scenario == "unauthorized":
            assert client.get("/v1/metrics").status_code == 401
        elif scenario == "health":
            assert client.get("/healthz", headers={"Content-Length": "101"}).status_code == 200
        elif scenario == "limit":
            response = client.post(
                "/v1/operations", headers={**HEADERS, "Content-Length": "101"}, content=b""
            )
            assert response.status_code == 413
            assert response.json() == {
                "code": "file_too_large",
                "retryable": False,
                "message": "request too large",
            }
            assert asyncio.run(store.claim_next()) is None
        elif scenario == "streamed":
            # No Content-Length header: the body is counted as it arrives.
            response = client.post(
                "/v1/operations", headers=HEADERS, content=iter([b"x" * 60, b"y" * 60])
            )
            assert response.status_code == 413
            assert asyncio.run(store.claim_next()) is None
        else:
            assert client.post("/v1/operations", json=PAYLOAD, headers=HEADERS).status_code == 202
            assert asyncio.run(worker.run_once())
            if scenario == "metrics":
                response = client.get("/v1/metrics", headers=HEADERS)
                assert response.status_code == 200
                assert response.json()["operations_total"] == [
                    {
                        "operation_type": "ingestion.parse_document",
                        "status": "succeeded",
                        "count": 1,
                    }
                ]
            else:
                assert "PRIVATE-BRAND-TEXT" not in caplog.text
                assert "PRIVATE-BRAND-TEXT" not in capsys.readouterr().err
