"""Write the JSON Schemas in contracts/ from the Pydantic contract models.

Usage: uv run python scripts/export_schemas.py
"""

import json
from pathlib import Path

from ingestion.contracts.envelope import CONTRACT_MODELS

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "contracts" / "schemas"


def render(name: str) -> str:
    schema = CONTRACT_MODELS[name].model_json_schema()
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name in CONTRACT_MODELS:
        (OUT / f"{name}.schema.json").write_text(render(name), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
