"""Snapshot shared ingestion input fixtures for offline API tests."""

import argparse
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

# Locations of invalid component fixtures within a complete request.
COMPONENTS: dict[str, dict[tuple[str | int, ...], str]] = {
    "analyse-answers": {
        ("answers", 0): "analyse-answers-answer",
        ("answers", 0, "field_key"): "field-key",
    },
    "classify-source": {
        ("passages", 0): "labelled-passage",
        ("passages", 0, "label"): "passage-label",
    },
    "describe-photo": {("file_url",): "file-url"},
    "detect-conflicts": {
        ("clusters", 0): "detect-conflicts-cluster",
        ("clusters", 0, "statements", 0): "detect-conflicts-statement",
    },
    "embed-texts": {
        ("items", 0): "embed-texts-item",
        ("items", 0, "fields"): "embed-texts-fields",
    },
    "extract-evidence": {
        ("passages", 0): "extract-evidence-passage",
        ("passages", 0, "label"): "passage-label",
    },
    "generate-questions": {
        ("conflicts", 0): "generate-questions-conflict",
        ("gaps", 0): "generate-questions-gap",
        ("gaps", 0, "field_key"): "field-key",
    },
    "parse-document": {("file_url",): "file-url"},
    "screen-passages": {
        ("passages", 0): "labelled-passage",
        ("passages", 0, "label"): "passage-label",
    },
    "suggest-answers": {
        ("evidence", 0): "suggest-answers-evidence",
        ("questions", 0): "suggest-answers-question",
        ("questions", 0, "field_key"): "field-key",
        ("known_gaps", 0): "field-key",
    },
}


def read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def invalid_fixtures(root: Path, name: str) -> list[Path]:
    return sorted((root / f"ingestion-{name}" / "invalid").glob("*.json"))


def snapshot(root: Path) -> dict[str, Any]:
    happy = {}
    invalid = {}
    for operation, components in COMPONENTS.items():
        input_dir = root / f"ingestion-{operation}-input" / "valid"
        input_name = "replacement-text.json" if operation == "parse-document" else "happy-path.json"
        data = read(input_dir / input_name)
        reply = None
        if operation not in {"parse-document", "embed-texts"}:
            reply = read(root / f"ingestion-{operation}-output" / "valid/happy-path.json")
        happy[operation] = {"input": data, "output": reply}
        variants = [operation + "-input"]
        if operation == "parse-document":
            variants.extend(("parse-document-file", "parse-document-text"))
        invalid[operation] = {
            f"{name}/{path.name}": read(path)
            for name in variants
            for path in invalid_fixtures(root, name)
        }
        for location, component in components.items():
            for path in invalid_fixtures(root, component):
                baseline = (
                    read(input_dir / "signed-file.json") if operation == "parse-document" else data
                )
                payload = deepcopy(baseline)
                target = payload
                for key in location[:-1]:
                    target = target[key]
                target[location[-1]] = read(path)
                label = ".".join(str(key) for key in location)
                invalid[operation][f"{component}/{path.name}@{label}"] = payload
    return {"happy": happy, "invalid": invalid}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    args = parser.parse_args()
    target = ROOT / "tests/contract/ingestion_fixtures.json"
    target.write_text(
        json.dumps(snapshot(args.checkout / "fixtures"), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
