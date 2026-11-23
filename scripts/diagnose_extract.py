"""Print, per extract eval case, the expected facts next to what the real model returned."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import ingestion.prompts
from ingestion.adapters.real.openai_compat import OpenAICompatModel
from ingestion.agents.a2_extract.agent import make_extract_handler
from ingestion.contracts.envelope import OperationType
from ingestion.evals.suites import eval_context
from ingestion.operations.memory_store import InMemoryOperationStore
from ingestion.prompts.registry import PromptRegistry
from ingestion.settings import Settings


async def main(limit: int) -> None:
    s = Settings()
    assert s.model_base_url
    model = OpenAICompatModel(
        s.model_base_url,
        s.model_name,
        s.model_version,
        s.model_api_key.get_secret_value() if s.model_api_key else None,
        s.model_timeout_seconds,
        json_mode=s.model_json_mode,
    )
    prompts = PromptRegistry(Path(ingestion.prompts.__file__).parent)
    lines = Path("evals/datasets/extract.jsonl").read_text(encoding="utf-8").splitlines()
    for line in lines[:limit]:
        case = json.loads(line)
        store = InMemoryOperationStore()
        ctx = await eval_context(
            store, OperationType.ingestion_extract_evidence, case["id"], case["input"]
        )
        out = await make_extract_handler(model, prompts)(ctx, case["input"])
        print("\n##", case["id"])
        print("TEXT    :", " | ".join(p["text"] for p in case["input"]["passages"])[:300])
        print("EXPECTED:", case["expected"]["facts"])
        print("RETURNED:", [i["text"] for i in out.output["items"]])


asyncio.run(main(int(sys.argv[1])))
