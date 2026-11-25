import json
from pathlib import Path

import pytest

from scripts.app_compat_check import CheckError, Mismatch, Schemas, build_request

DRAFT = "https://json-schema.org/draft/2020-12/schema"


def test_build_request_matches_worker_envelope_and_hash() -> None:
    source_id = "7a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
    data = {
        "source_revision_id": source_id,
        "text": "Nile Soap Co. accepts returns within 30 days.",
    }
    request = build_request(
        "ingestion.parse_document",
        data,
        request_id="request",
        brand_id="brand",
        snapshot_id="snapshot",
    )
    # Digest from the worker's canonicalJson/hashInput algorithm for this fixture and pin.
    assert request == {
        "schema_version": 2,
        "request_id": "request",
        "brand_id": "brand",
        "operation_type": "ingestion.parse_document",
        "snapshot_id": "snapshot",
        "input_hash": "sha256:0b1168a9d3ab79191b9d3a7f0283c5182bd53492343b5f55a029fc14982f5ed7",
        "depends_on": [{"record_type": "source_revision", "record_id": source_id, "revision": 1}],
        "input": data,
    }


def test_build_request_pins_each_answer_in_input_order() -> None:
    data = {"answers": [{"answer_id": "answer-2"}, {"answer_id": "answer-1"}]}
    request = build_request(
        "ingestion.analyse_answers",
        data,
        request_id="request",
        brand_id="brand",
        snapshot_id="snapshot",
    )
    assert request["depends_on"] == [
        {"record_type": "answer_revision", "record_id": "answer-2", "revision": 1},
        {"record_type": "answer_revision", "record_id": "answer-1", "revision": 1},
    ]


def test_schema_loading_resolves_a_sibling_file(tmp_path: Path) -> None:
    schemas_dir = tmp_path / "schemas"
    schemas_dir.mkdir()
    envelope = {
        "$schema": DRAFT,
        "$id": "envelope.json",
        "type": "object",
        "properties": {"schema_version": {"$ref": "version.json"}},
    }
    (schemas_dir / "envelope.json").write_text(json.dumps(envelope), encoding="utf-8")
    (schemas_dir / "version.json").write_text(
        json.dumps({"$schema": DRAFT, "$id": "version.json", "const": 2}), encoding="utf-8"
    )

    schemas = Schemas(tmp_path)
    assert schemas.load("envelope.json") == envelope
    schemas.validate("envelope.json", {"schema_version": 2}, "submit")
    with pytest.raises(Mismatch, match=r'submit\.schema_version expected 2, got "2"'):
        schemas.validate("envelope.json", {"schema_version": "2"}, "submit")


def test_schema_loading_rejects_unsupported_nested_keywords(tmp_path: Path) -> None:
    schemas_dir = tmp_path / "schemas"
    schemas_dir.mkdir()
    (schemas_dir / "output.json").write_text(
        json.dumps({"$schema": DRAFT, "$id": "output.json", "items": {"uniqueItems": True}}),
        encoding="utf-8",
    )
    with pytest.raises(CheckError, match="unsupported schema keyword 'uniqueItems'"):
        Schemas(tmp_path).load("output.json")
