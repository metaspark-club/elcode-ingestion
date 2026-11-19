"""Load evaluation cases from JSON Lines."""

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError


class EvalCase(BaseModel):
    id: str
    input: dict[str, Any]
    expected: dict[str, Any]
    fake_output: str | None = None


def load_cases(path: Path) -> list[EvalCase]:
    cases: list[EvalCase] = []
    seen: set[str] = set()
    with path.open(encoding="utf-8") as source:
        for number, line in enumerate(source, 1):
            try:
                case = EvalCase.model_validate(json.loads(line))
            except (ValueError, ValidationError) as exc:
                raise ValueError(f"{path}:{number}: invalid case: {exc}") from exc
            if case.id in seen:
                raise ValueError(f"{path}:{number}: duplicate id {case.id!r}")
            seen.add(case.id)
            cases.append(case)
    return cases
