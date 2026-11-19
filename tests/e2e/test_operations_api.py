"""Protect operation API lifecycle and idempotency decisions #5, #11 and #15."""

import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ingestion.contracts.envelope import ErrorCode, OperationType, Provenance
from ingestion.main import create_app
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.failure import OperationFailure
from ingestion.operations.memory_store import InMemoryOperationStore
from ingestion.operations.registry import OperationRegistry
from ingestion.operations.worker import OperationWorker
from ingestion.settings import Settings

HEADERS = {"X-Service-Secret": "test-secret"}
PAYLOAD = {
    "request_id": "request-1",
    "operation_type": "parse_document",
    "brand_id": "brand-1",
    "snapshot_id": "snapshot-1",
    "input_hash": "hash-1",
    "input": {"text": "hello"},
}


async def echo(context: OperationContext, data: dict[str, Any]) -> HandlerOutput:
    return HandlerOutput(
        output=data,
        provenance=Provenance(
            operation_type=OperationType.PARSE_DOCUMENT,
            implementation="test.echo@1.0.0",
            schema_version="1.0.0",
            input_hash=context.input_hash,
        ),
    )


async def fail_file(context: OperationContext, data: dict[str, Any]) -> HandlerOutput:
    raise OperationFailure(ErrorCode.FILE_UNREADABLE, "unreadable", retryable=True)


async def crash(context: OperationContext, data: dict[str, Any]) -> HandlerOutput:
    raise RuntimeError("secret detail")


async def cancel_self(context: OperationContext, data: dict[str, Any]) -> HandlerOutput:
    await context.store.request_cancel(context.operation_id)
    await context.raise_if_cancelled()
    return await echo(context, data)


@pytest.mark.parametrize(
    "scenario",
    [
        "success",
        "duplicate",
        "conflict",
        "unregistered",
        "failure",
        "crash",
        "cancel_queued",
        "cancel_running",
        "result_pending",
        "unauthorized",
        "unknown_id",
    ],
)
def test_operation_scenarios(scenario: str) -> None:
    """Protect lifecycle, result visibility, safe failures and authentication (#5, #11, #15)."""
    store = InMemoryOperationStore()
    registry = OperationRegistry()
    handler = {"failure": fail_file, "crash": crash, "cancel_running": cancel_self}.get(
        scenario, echo
    )
    if scenario != "unregistered":
        registry.register(OperationType.PARSE_DOCUMENT, handler)
    app = create_app(
        Settings(service_secret=SecretStr("test-secret")),
        store=store,
        registry=registry,
        start_worker=False,
    )
    worker = OperationWorker(store, registry)
    with TestClient(app, headers=HEADERS) as client:
        if scenario == "unauthorized":
            response = client.post("/v1/operations", json=PAYLOAD, headers={"X-Service-Secret": ""})
            assert response.status_code == 401
            return
        if scenario == "unknown_id":
            for method, path in [
                ("GET", "/v1/operations/missing"),
                ("GET", "/v1/operations/missing/result"),
                ("POST", "/v1/operations/missing/cancel"),
            ]:
                response = client.request(method, path)
                assert response.status_code == 404
                assert response.json()["error"]["code"] == "invalid_input"
            return
        response = client.post("/v1/operations", json=PAYLOAD)
        if scenario == "unregistered":
            assert response.status_code == 400
            assert response.json()["error"]["code"] == "unknown_operation"
            assert response.json()["error"]["retryable"] is False
            return
        assert response.status_code == 202
        assert response.json()["status"] == "queued"
        operation_id = response.json()["operation_id"]
        path = f"/v1/operations/{operation_id}"
        if scenario in {"duplicate", "conflict"}:
            payload = dict(PAYLOAD)
            if scenario == "conflict":
                payload["input_hash"] = "hash-2"
            again = client.post("/v1/operations", json=payload)
            if scenario == "duplicate":
                assert again.status_code == 200
                assert again.json()["operation_id"] == operation_id
            else:
                assert again.status_code == 409
                assert again.json()["error"]["code"] == "request_id_conflict"
            return
        if scenario == "cancel_queued":
            assert client.post(f"{path}/cancel").json()["status"] == "cancelled"
            assert asyncio.run(worker.run_once()) is False
            return
        if scenario == "result_pending":
            assert client.get(f"{path}/result").status_code == 409
            return
        assert asyncio.run(worker.run_once()) is True
        state_response = client.get(path)
        assert state_response.status_code == 200
        state = state_response.json()
        if scenario == "success":
            assert state["status"] == "succeeded"
            result_response = client.get(f"{path}/result")
            assert result_response.status_code == 200
            result = result_response.json()
            assert result["request_id"] == "request-1"
            assert result["snapshot_id"] == "snapshot-1"
            assert result["input_hash"] == "hash-1"
            assert result["output"] == PAYLOAD["input"]
            assert result["provenance"]["implementation"] == "test.echo@1.0.0"
        elif scenario == "failure":
            assert state["status"] == "failed"
            assert state["error"]["code"] == "file_unreadable"
            assert state["error"]["retryable"] is True
        elif scenario == "crash":
            assert state["status"] == "failed"
            assert state["error"]["code"] == "internal"
            assert state["error"]["message"] == "internal error"
            assert "secret detail" not in state_response.text
        else:
            assert state["status"] == "cancelled"
            assert client.get(f"{path}/result").status_code == 409
