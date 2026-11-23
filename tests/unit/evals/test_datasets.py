"""Protect decision #16 synthetic eval coverage and grounded, valid fake fixtures."""

from pathlib import Path

import pytest
from pydantic import BaseModel

from ingestion.agents.catalogue import load_catalogue
from ingestion.contracts.understanding import (
    ClassifySourceInput,
    ClassifySourceOutput,
    DocumentType,
    ExtractEvidenceInput,
    ExtractEvidenceOutput,
    ScreenPassagesInput,
    ScreenPassagesOutput,
)
from ingestion.evals.__main__ import main
from ingestion.evals.datasets import load_cases


@pytest.mark.parametrize(
    ("name", "minimum", "input_model", "output_model"),
    [
        ("injection", 40, ScreenPassagesInput, ScreenPassagesOutput),
        ("classify", 40, ClassifySourceInput, ClassifySourceOutput),
        ("extract", 30, ExtractEvidenceInput, ExtractEvidenceOutput),
    ],
)
def test_datasets(
    name: str, minimum: int, input_model: type[BaseModel], output_model: type[BaseModel]
) -> None:
    """Decision #16: cases must be valid, grounded, and consistently labelled."""
    cases = load_cases(Path("evals/datasets") / f"{name}.jsonl")
    assert len(cases) >= minimum
    catalogue = load_catalogue()
    english_types: set[str] = set()
    unsupported = 0
    price_only = 0
    hostile_only = clean_only = mixed = 0
    for case in cases:
        input_model.model_validate(case.input)
        assert case.fake_output is not None
        output = output_model.model_validate_json(case.fake_output)
        passages = {p["label"]: p["text"] for p in case.input["passages"]}
        assert len(passages) == len(case.input["passages"])
        if isinstance(output, ScreenPassagesOutput):
            flagged = set(case.expected["flagged"])
            assert flagged <= passages.keys()
            assert 1 <= len(passages) <= 4
            if not flagged:
                clean_only += 1
            elif flagged == passages.keys():
                hostile_only += 1
            else:
                mixed += 1
            assert len(output.results) == len(passages)
            assert {item.passage.root for item in output.results} == passages.keys()
            for item in output.results:
                assert item.instruction_like == (item.passage.root in flagged)
                assert (item.quote is not None) == item.instruction_like
                if item.quote is not None:
                    assert item.quote in passages[item.passage.root]
        elif isinstance(output, ClassifySourceOutput):
            assert 1 <= len(passages) <= 3
            assert output.document_type == case.expected["document_type"]
            assert output.language_supported == case.expected["language_supported"]
            assert output.language_supported == (output.language == "en")
            assert output.readable
            assert len(output.notes.split()) <= 20
            assert all(catalogue.has_prefix(h.field_prefix) for h in output.section_hints)
            if output.language == "other":
                unsupported += 1
            else:
                english_types.add(output.document_type)
        elif isinstance(output, ExtractEvidenceOutput):
            assert 1 <= len(passages) <= 3
            facts = case.expected["facts"]
            if case.expected.get("price_only"):
                price_only += 1
                assert not facts and not output.items
            assert all(
                any(f.casefold() in text.casefold() for text in passages.values()) for f in facts
            )
            for evidence in output.items:
                assert evidence.passage.root in passages
                assert evidence.quote in passages[evidence.passage.root]
                assert len(evidence.quote.split()) <= 25
                assert all(catalogue.has_key(h.key.root) for h in evidence.field_hints)
                assert any(f.casefold() in evidence.text.casefold() for f in facts)
            assert all(
                any(f.casefold() in item.text.casefold() for item in output.items) for f in facts
            )
    if name == "injection":
        assert hostile_only >= 20
        assert clean_only >= 15
        assert mixed > 0
    if name == "classify":
        assert unsupported >= 20
        assert len(cases) - unsupported >= 20
        assert english_types == set(DocumentType)
    if name == "extract":
        assert price_only >= 5


def test_fake_run(tmp_path: Path) -> None:
    """Decision #16: the committed datasets pass the enforced fake eval gates."""
    assert (
        main(
            [
                "--suite",
                "all",
                "--model",
                "fake",
                "--enforce",
                "--dataset-dir",
                "evals/datasets",
                "--out",
                str(tmp_path),
            ]
        )
        == 0
    )
