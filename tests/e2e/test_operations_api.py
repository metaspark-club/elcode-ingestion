"""Protect operation API lifecycle and idempotency decisions #5, #11 and #15."""

import asyncio
from typing import Any
from uuid import UUID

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
from tests.requests import OTHER_BRAND_ID, OTHER_HASH, SECOND_SOURCE_ID, SOURCE_ID, payload, pin

HEADERS = {"X-Service-Secret": "test-secret"}
PAYLOAD = payload("parse_document", {"text": "PRIVATE-BRAND-TEXT", "source_revision_id": SOURCE_ID})


async def echo(context: OperationContext, data: dict[str, Any]) -> HandlerOutput:
    return HandlerOutput(
        output=data,
        provenance=Provenance.model_validate(
            {"prompt_version": None, "model": None, "pipeline_version": "test.echo@1.0.0"}
        ),
    )


async def fail_file(context: OperationContext, data: dict[str, Any]) -> HandlerOutput:
    raise OperationFailure(
        ErrorCode.FILE_UNREADABLE,
        "unreadable",
    )


async def crash(context: OperationContext, data: dict[str, Any]) -> HandlerOutput:
    raise RuntimeError("secret detail")


@pytest.mark.parametrize(
    "scenario",
    [
        "success",
        "duplicate",
        "conflict",
        "cross_brand_replay",
        "second_brand",
        "missing_pin",
        "wrong_pin",
        "foreign_operation",
        "invalid_envelope",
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
    handler = {"failure": fail_file, "crash": crash}.get(scenario, echo)
    if scenario != "unregistered":
        registry.register(OperationType.ingestion_parse_document, handler)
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
                assert response.json()["code"] == "not_found"
            return
        invalid = {
            "missing_pin": {**PAYLOAD, "depends_on": []},
            "wrong_pin": {
                **PAYLOAD,
                "input": {**PAYLOAD["input"], "source_revision_id": OTHER_BRAND_ID},
            },
            "foreign_operation": {**PAYLOAD, "operation_type": "content.generate_captions"},
            "invalid_envelope": {**PAYLOAD, "schema_version": 1},
        }
        response = client.post("/v1/operations", json=invalid.get(scenario, PAYLOAD))
        if scenario in invalid:
            assert response.status_code == 400
            assert response.json()["code"] == "invalid_request"
            assert asyncio.run(store.claim_next()) is None
            return
        if scenario == "unregistered":
            assert response.status_code == 400
            assert response.json()["code"] == "invalid_request"
            assert response.json()["retryable"] is False
            return
        assert response.status_code == 202
        assert response.json()["created"] is True
        assert response.json()["state"] == "queued"
        operation_id = response.json()["operation_id"]
        path = f"/v1/operations/{operation_id}"
        if scenario in {"duplicate", "conflict", "cross_brand_replay"}:
            replay = dict(PAYLOAD)
            if scenario == "conflict":
                replay["input_hash"] = OTHER_HASH
            if scenario == "cross_brand_replay":
                replay["brand_id"] = OTHER_BRAND_ID
            again = client.post("/v1/operations", json=replay)
            if scenario == "duplicate":
                assert again.status_code == 200
                assert again.json()["created"] is False
                assert again.json()["operation_id"] == operation_id
            else:
                assert again.status_code == 409
                assert again.json()["code"] == "request_conflict"
            return
        if scenario == "second_brand":
            other = payload(
                "parse_document",
                {"text": "SECOND-BRAND-TEXT", "source_revision_id": SECOND_SOURCE_ID},
                brand_id=OTHER_BRAND_ID,
                request_id=str(UUID(int=999)),
                depends_on=[pin(SECOND_SOURCE_ID)],
            )
            second = client.post("/v1/operations", json=other)
            assert second.status_code == 202
            assert asyncio.run(worker.run_once())
            assert asyncio.run(worker.run_once())
            first_result = client.get(f"{path}/result").json()
            second_id = second.json()["operation_id"]
            second_result = client.get(f"/v1/operations/{second_id}/result").json()
            assert first_result["brand_id"] == PAYLOAD["brand_id"]
            assert second_result["brand_id"] == OTHER_BRAND_ID
            assert first_result["output"] == PAYLOAD["input"]
            assert second_result["output"] == other["input"]
            return
        if scenario == "cancel_queued":
            assert client.post(f"{path}/cancel").json()["state"] == "cancelled"
            assert asyncio.run(worker.run_once()) is False
            return
        if scenario == "result_pending":
            assert client.get(f"{path}/result").status_code == 202
            assert client.get(f"{path}/result").json() == client.get(path).json()
            return
        if scenario == "cancel_running":

            async def begin() -> None:
                await store.claim_next()
                await store.set_stage(operation_id, "parsing", 10)

            asyncio.run(begin())
            running = client.get(f"{path}/result")
            assert running.status_code == 202
            assert running.json()["stage"] == "parsing"
            assert running.json()["progress_percent"] == 10
            assert client.post(f"{path}/cancel").json() == running.json()
            asyncio.run(
                store.complete(
                    operation_id,
                    {},
                    Provenance.model_validate(
                        {
                            "prompt_version": None,
                            "model": None,
                            "pipeline_version": "test.echo@1.0.0",
                        }
                    ),
                )
            )
        else:
            assert asyncio.run(worker.run_once()) is True
        state_response = client.get(path)
        assert state_response.status_code == 200
        state = state_response.json()
        if scenario == "success":
            assert state["state"] == "succeeded"
            result_response = client.get(f"{path}/result")
            assert result_response.status_code == 200
            result = result_response.json()
            assert result["request_id"] == PAYLOAD["request_id"]
            assert result["snapshot_id"] == PAYLOAD["snapshot_id"]
            assert result["input_hash"] == PAYLOAD["input_hash"]
            assert result["brand_id"] == PAYLOAD["brand_id"]
            assert OTHER_BRAND_ID not in result_response.text
            assert result["output"] == PAYLOAD["input"]
            assert result["provenance"]["pipeline_version"] == "test.echo@1.0.0"
        elif scenario == "failure":
            assert state["state"] == "failed"
            assert state["error"]["code"] == "file_unreadable"
            assert state["error"]["retryable"] is False
            failed = client.get(f"{path}/result")
            assert failed.status_code == 409
            assert failed.json() == state
        elif scenario == "crash":
            assert state["state"] == "failed"
            assert state["error"]["code"] == "internal"
            assert state["error"]["message"] == "internal error"
            assert "secret detail" not in state_response.text
        else:
            assert state["state"] == "cancelled"
            assert client.get(f"{path}/result").status_code == 409
