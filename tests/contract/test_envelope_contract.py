"""Contract tests for the provisional operation envelope (decision #12)."""

from pathlib import Path

import pytest
from pydantic import ValidationError

import ingestion.contracts.brandwide  # noqa: F401
import ingestion.contracts.embedding  # noqa: F401
import ingestion.contracts.parsing  # noqa: F401  (registers the parse_document models)
import ingestion.contracts.photos  # noqa: F401
from ingestion.contracts.envelope import CONTRACT_MODELS, OperationRequest
from ingestion.contracts.understanding import OPERATION_MODELS

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = sorted((ROOT / "contracts" / "fixtures" / "envelope").glob("*.json"))


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.name)
def test_every_fixture_validates_against_its_model(path: Path) -> None:
    # Protects: the app's mock and this service agree on the contract shapes.
    model = CONTRACT_MODELS[path.name.split(".")[0]]
    model.model_validate_json(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("name", sorted({**CONTRACT_MODELS, **OPERATION_MODELS}))
def test_committed_schema_matches_models(name: str) -> None:
    # Protects: contracts/schemas never drifts from the models (run scripts/export_schemas.py).
    import json

    committed = (ROOT / "contracts" / "schemas" / f"{name}.schema.json").read_text(encoding="utf-8")
    expected = (
        json.dumps(
            {**CONTRACT_MODELS, **OPERATION_MODELS}[name].model_json_schema(),
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
    assert committed == expected


def test_request_rejects_unknown_fields_and_operations() -> None:
    # Protects: strict contract; a typo or new field is never silently accepted.
    base = (FIXTURES[0]).read_text(encoding="utf-8")
    assert "operation_request" in FIXTURES[0].name
    OperationRequest.model_validate_json(base)
    with pytest.raises(ValidationError):
        OperationRequest.model_validate_json(base.replace('"input": {', '"extra": 1, "input": {'))
    with pytest.raises(ValidationError):
        OperationRequest.model_validate_json(base.replace("parse_document", "make_coffee"))
