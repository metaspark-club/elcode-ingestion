"""Write the JSON Schemas in contracts/ from the Pydantic contract models.

Usage: uv run python scripts/export_schemas.py
"""

import json
from pathlib import Path

from pydantic import BaseModel

import ingestion.contracts.brandwide  # noqa: F401
import ingestion.contracts.embedding  # noqa: F401
import ingestion.contracts.parsing  # noqa: F401  (registers the parse_document models)
import ingestion.contracts.photos  # noqa: F401
from ingestion.contracts.envelope import CONTRACT_MODELS
from ingestion.contracts.understanding import OPERATION_MODELS

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "contracts" / "schemas"
ALL_MODELS: dict[str, type[BaseModel]] = {**CONTRACT_MODELS, **OPERATION_MODELS}


def render(name: str) -> str:
    return json.dumps(ALL_MODELS[name].model_json_schema(), indent=2, sort_keys=True) + "\n"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name in ALL_MODELS:
        (OUT / f"{name}.schema.json").write_text(render(name), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
