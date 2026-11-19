"""Decision #14: structured output is validated with at most one repair."""

import asyncio

import pytest
from pydantic import BaseModel

from ingestion.adapters.fakes.model import ScriptedModel
from ingestion.agents.runner import run_structured
from ingestion.contracts.envelope import ErrorCode
from ingestion.operations.failure import OperationFailure
from ingestion.ports.errors import ModelError
from ingestion.ports.model import ModelRequest


class Answer(BaseModel):
    label: str
    score: float


@pytest.mark.parametrize(
    ("scenario", "outputs", "expected_calls", "repaired"),
    [
        ("valid", ['{"label":"ok","score":1}'], 1, False),
        ("invalid_json", ["not json", '{"label":"ok","score":1}'], 2, True),
        ("schema_invalid", ['{"label":"bad"}', '{"score":1}'], 2, False),
        (
            "semantic_invalid",
            ['{"label":"bad","score":1}', '{"label":"ok","score":1}'],
            2,
            True,
        ),
        ("fenced", ['```json\n{"label":"ok","score":1}\n```'], 1, False),
        ("model_error", [ModelError("unavailable")], 1, False),
    ],
)
def test_structured_runner(
    scenario: str, outputs: list[str | ModelError], expected_calls: int, repaired: bool
) -> None:
    """Protect schema and semantic validation, bounded repair, and port errors (#14)."""
    model = ScriptedModel(outputs)
    request = ModelRequest(
        system="system",
        user="original",
        json_schema={"type": "object"},
        temperature=0.5,
        max_tokens=123,
    )

    def check(answer: Answer) -> list[str]:
        return ["label must be ok"] if answer.label != "ok" else []

    if scenario == "schema_invalid":
        with pytest.raises(OperationFailure) as exc_info:
            asyncio.run(run_structured(model, request, Answer))
        assert exc_info.value.code == ErrorCode.INVALID_OUTPUT
        assert not exc_info.value.retryable
    elif scenario == "model_error":
        with pytest.raises(ModelError) as model_exc:
            asyncio.run(run_structured(model, request, Answer))
        assert model_exc.value is outputs[0]
    else:
        result = asyncio.run(run_structured(model, request, Answer, check=check))
        assert result.value == Answer(label="ok", score=1)
        assert result.repaired is repaired
        assert (result.model, result.model_version) == ("fake-model", "1")

    assert len(model.calls) == expected_calls
    if scenario == "invalid_json":
        repair = model.calls[1]
        assert "Your previous answer was invalid." in repair.user
        assert "Invalid JSON" in repair.user
        assert "not json" in repair.user
        assert repair.user.startswith(request.user + "\n")
        assert (repair.system, repair.temperature, repair.max_tokens, repair.json_schema) == (
            request.system,
            request.temperature,
            request.max_tokens,
            request.json_schema,
        )
    if scenario == "semantic_invalid":
        assert "label must be ok" in model.calls[1].user
