"""Exercise the v2 transport against the shared 0.3.0 ingestion contracts."""

import asyncio
import json
from pathlib import Path

import pytest
from elcode_contracts import models
from fastapi.testclient import TestClient
from pydantic import BaseModel, SecretStr

import ingestion.prompts
from ingestion.adapters.fakes.embedding import FakeEmbedding
from ingestion.adapters.fakes.files import InMemoryFiles
from ingestion.adapters.fakes.model import ScriptedModel, ScriptedVisionModel
from ingestion.main import create_app
from ingestion.operations.memory_store import InMemoryOperationStore
from ingestion.operations.worker import OperationWorker
from ingestion.prompts.registry import PromptRegistry
from ingestion.settings import Settings
from ingestion.wiring import build_registry
from tests.requests import BRAND_ID, OTHER_BRAND_ID, SECOND_SOURCE_ID, SOURCE_ID, payload, pin

FIXTURES = json.loads(
    Path(__file__).with_name("ingestion_fixtures.json").read_text(encoding="utf-8")
)
OUTPUTS: dict[str, type[BaseModel]] = {
    "analyse-answers": models.IngestionAnalyseAnswersOutput,
    "classify-source": models.IngestionClassifySourceOutput,
    "describe-photo": models.IngestionDescribePhotoOutput,
    "detect-conflicts": models.IngestionDetectConflictsOutput,
    "embed-texts": models.IngestionEmbedTextsOutput,
    "extract-evidence": models.IngestionExtractEvidenceOutput,
    "generate-questions": models.IngestionGenerateQuestionsOutput,
    "parse-document": models.IngestionParseDocumentOutput,
    "screen-passages": models.IngestionScreenPassagesOutput,
    "suggest-answers": models.IngestionSuggestAnswersOutput,
}


def make_client(
    model: ScriptedModel, vision: ScriptedVisionModel, files: InMemoryFiles
) -> tuple[TestClient, OperationWorker]:
    settings = Settings(service_secret=SecretStr("test-secret"))
    store = InMemoryOperationStore()
    assert ingestion.prompts.__file__ is not None
    registry = build_registry(
        model=model,
        vision=vision,
        files=files,
        embedder=FakeEmbedding(),
        prompts=PromptRegistry(Path(ingestion.prompts.__file__).parent),
        settings=settings,
    )
    app = create_app(settings, store=store, registry=registry, start_worker=False)
    return TestClient(app, headers={"X-Service-Secret": "test-secret"}), OperationWorker(
        store, registry
    )


@pytest.mark.parametrize("operation", sorted(OUTPUTS))
def test_real_operation_result_matches_shared_contract(operation: str) -> None:
    """Protect the app boundary by validating a real response from every operation."""
    case = FIXTURES["happy"][operation]
    data, reply = case["input"], case["output"]
    pins = [pin()]
    files = InMemoryFiles({})
    if operation in {"parse-document", "describe-photo"}:
        # The request's revision pin carries a UUID, unlike the standalone input samples.
        data = {**data, "source_revision_id": SOURCE_ID}
    if operation == "describe-photo":
        files = InMemoryFiles({data["file_url"]: b"fixture image"})
        reply = {**reply, "dominant_colours": ["#9575cd", "#36454f"]}
    if operation == "detect-conflicts":
        pins.append(pin(SECOND_SOURCE_ID))
        reply = {key: value for key, value in reply["results"][0].items() if key != "cluster_id"}
    if operation == "analyse-answers":
        pins = [pin(answer["answer_id"], "answer_revision") for answer in data["answers"]]
        reply = {key: value for key, value in reply.items() if key != "dropped_items"}
    if operation == "extract-evidence":
        reply = {"items": reply["items"][:1]}
    if operation == "suggest-answers":
        reply = {key: value for key, value in reply.items() if key != "dropped_suggestions"}
    if operation in {"generate-questions", "embed-texts"}:
        pins = []
    client, worker = make_client(
        ScriptedModel([json.dumps(reply)]), ScriptedVisionModel([json.dumps(reply)]), files
    )
    with client:
        response = client.post(
            "/v1/operations",
            json=payload(operation.replace("-", "_"), data, depends_on=pins),
        )
        assert response.status_code == 202, response.text
        submission = models.OperationSubmission.model_validate(response.json())
        base = f"/v1/operations/{submission.operation_id.root}"
        assert asyncio.run(worker.run_once())
        status = models.OperationStatus.model_validate(client.get(base).json())
        assert status.root.state == "succeeded", status.model_dump()
        response = client.get(f"{base}/result")
        assert response.status_code == 200
        result = models.OperationResult.model_validate(response.json())
        OUTPUTS[operation].model_validate(result.output)
        assert result.brand_id.root == BRAND_ID
        assert OTHER_BRAND_ID not in response.text
        assert result.operation_type.value == "ingestion." + operation.replace("-", "_")
        assert result.provenance.calls is not None
        assert len(result.provenance.calls) == (0 if operation == "parse-document" else 1)


@pytest.fixture(scope="module")
def invalid_client() -> TestClient:
    client, _ = make_client(ScriptedModel([]), ScriptedVisionModel([]), InMemoryFiles({}))
    return client


@pytest.mark.parametrize(
    ("operation", "fixture"),
    [
        pytest.param(operation, fixture, id=f"{operation}/{fixture}")
        for operation, cases in FIXTURES["invalid"].items()
        for fixture in cases
    ],
)
def test_shared_invalid_input_is_rejected_before_queue(
    invalid_client: TestClient, operation: str, fixture: str
) -> None:
    """Protect input validation against the shared invalid inputs and input components."""
    response = invalid_client.post(
        "/v1/operations",
        json=payload(operation.replace("-", "_"), FIXTURES["invalid"][operation][fixture]),
    )
    assert response.status_code == 400
    error = models.ErrorInfo.model_validate(response.json())
    assert error.code == "invalid_request"
    # Verify that the input failed validation before any revision-pin checks.
    assert error.message == "operation input does not match the contract"
