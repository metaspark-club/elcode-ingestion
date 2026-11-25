"""Generate blinded A2 outputs with a hard cap on provider requests."""

import argparse
import asyncio
import json
import random
from collections import Counter
from pathlib import Path
from typing import Any

import httpx

import ingestion.prompts
from ingestion.adapters.real.openai_compat import OpenAICompatModel
from ingestion.agents.a2_extract.agent import PROMPT_REF, extract
from ingestion.agents.a2_extract.checks import filter_redundant_evidence, verify_quotes
from ingestion.agents.catalogue import load_catalogue
from ingestion.contracts.understanding import EvidenceItem, ExtractEvidenceInput
from ingestion.evals.datasets import load_cases
from ingestion.operations.failure import OperationFailure
from ingestion.ports.errors import ModelError
from ingestion.prompts.registry import PromptRegistry
from ingestion.settings import Settings

BASELINE = "ingest.doc_extractor@1.2.0"
CALL_LIMIT = 30
DATASETS = Path("evals/datasets")
SPLITS = {
    "labelled": DATASETS / "atlas-extract.jsonl",
    "holdout": DATASETS / "atlas-extract-holdout.jsonl",
}


async def compare(out: Path, retry_errors: bool) -> int:
    settings = Settings()
    if not settings.model_base_url or settings.model_name == "fake":
        raise SystemExit("Configure INGESTION_MODEL_BASE_URL and INGESTION_MODEL_NAME first.")
    catalogue = load_catalogue()
    prompts = PromptRegistry(Path(ingestion.prompts.__file__).parent)
    cases = [case for path in SPLITS.values() for case in load_cases(path)]
    attempts = 0
    usage: list[dict[str, int] | None] = []
    results: dict[str, Any] = {}
    key: dict[str, dict[str, str]] = {}
    if retry_errors:
        previous = json.loads((out / "outputs.json").read_text(encoding="utf-8"))
        if previous["model"] != settings.model_name:
            raise SystemExit("Use the original model when retrying a comparison.")
        attempts = previous["attempts"]
        results = previous["cases"]
        key = json.loads((out / "version-key.json").read_text(encoding="utf-8"))
    rng = random.SystemRandom()

    async def count_request(request: httpx.Request) -> None:
        nonlocal attempts
        if attempts >= CALL_LIMIT:
            raise ModelError("Evaluation request limit reached", retryable=False)
        attempts += 1
        usage.append(None)

    async def record_usage(response: httpx.Response) -> None:
        if response.is_success:
            await response.aread()
            try:
                reported = response.json().get("usage")
            except ValueError:
                return
            if isinstance(reported, dict):
                usage[-1] = {
                    name: reported[name]
                    for name in ("prompt_tokens", "completion_tokens", "total_tokens")
                    if type(reported.get(name)) is int
                }

    out.mkdir(parents=True, exist_ok=True)

    def save() -> None:
        payload = {"model": settings.model_name, "attempts": attempts, "cases": results}
        (out / "outputs.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
        (out / "version-key.json").write_text(json.dumps(key, indent=2), encoding="utf-8")

    async with httpx.AsyncClient(
        event_hooks={"request": [count_request], "response": [record_usage]}
    ) as client:
        model = OpenAICompatModel(
            settings.model_base_url,
            settings.model_name,
            settings.model_version,
            settings.model_api_key.get_secret_value() if settings.model_api_key else None,
            settings.model_timeout_seconds,
            client=client,
            max_attempts=1,
            json_mode=settings.model_json_mode,
        )
        for case in cases:
            if not case.input["passages"]:
                results[case.id] = {"parser_error": case.expected["parser_error"]}
                continue
            inputs = ExtractEvidenceInput.model_validate(case.input)
            if case.id not in key:
                refs = [BASELINE, PROMPT_REF]
                rng.shuffle(refs)
                key[case.id] = dict(zip(("A", "B"), refs, strict=True))
            arms = results.setdefault(case.id, {})
            for arm, ref in key[case.id].items():
                previous_arm = arms.get(arm)
                if previous_arm is not None and "error" not in previous_arm:
                    continue
                previous_usage = previous_arm["usage"] if previous_arm is not None else []
                start = len(usage)
                output: dict[str, Any]
                try:
                    result = await extract(inputs, model, prompts.get(ref), catalogue)
                except OperationFailure as exc:
                    output = {"error": exc.code.name}
                except ModelError as exc:
                    output = {"error": str(exc)}
                else:
                    verified, quote_drops = verify_quotes(inputs.passages, result.value)
                    output = {
                        "items": [
                            item.model_dump(mode="json", exclude_none=True) for item in verified
                        ],
                        "quote_drops": quote_drops,
                        "price_drops": result.value.dropped_prices,
                    }
                output["usage"] = previous_usage + usage[start:]
                arms[arm] = output
                print(
                    f"{case.id} {arm}: {output.get('error', 'ok')} ({attempts} calls)", flush=True
                )
                save()
    save()
    return int(
        any(
            "error" in arm
            for case in results.values()
            for arm in case.values()
            if isinstance(arm, dict)
        )
    )


def score(out: Path, judgments: Path) -> None:
    """Score the blinded item labels after revealing the prompt assignments."""
    report = json.loads((out / "outputs.json").read_text(encoding="utf-8"))
    key = json.loads((out / "version-key.json").read_text(encoding="utf-8"))
    labels = json.loads(judgments.read_text(encoding="utf-8"))
    scores: dict[str, dict[str, Counter[str]]] = {}
    for split, path in SPLITS.items():
        modes: dict[str, Counter[str]] = {
            BASELINE: Counter(),
            PROMPT_REF: Counter(),
            "service": Counter(),
        }
        for case in load_cases(path):
            if case.id not in key:
                continue
            expected = case.expected["facts"]
            for arm, ref in key[case.id].items():
                entry = report["cases"][case.id][arm]
                attempts = entry["usage"]
                modes[ref]["requests"] += len(attempts)
                for usage in attempts:
                    if usage is None:
                        modes[ref]["requests_missing_usage"] += 1
                    else:
                        modes[ref].update(usage)
                items = entry.get("items", [])
                modes[ref]["errors"] += "error" in entry
                modes[ref]["quote_drops"] += entry.get("quote_drops", 0)
                checks = labels[case.id][arm]
                removed: set[int] = set()
                if ref == PROMPT_REF:
                    verified = [EvidenceItem.model_validate(item) for item in items]
                    filtered, metadata, duplicates = filter_redundant_evidence(verified)
                    kept = {id(item) for item in filtered}
                    removed = {i for i, item in enumerate(verified, 1) if id(item) not in kept}
                    modes["service"]["document_metadata_drops"] += metadata
                    modes["service"]["exact_duplicate_merges"] += duplicates
                for mode in (ref, "service") if ref == PROMPT_REF else (ref,):
                    counts = modes[mode]
                    counts["expected_facts"] += len(expected)
                    recalled: set[int] = set()
                    for i, item in enumerate(items, 1):
                        if mode == "service" and i in removed:
                            continue
                        counts["items"] += 1
                        counts[item["support_level"]] += 1
                        counts["metadata"] += i in checks["metadata"]
                        counts["duplicates"] += i in checks["duplicates"]
                        fact_ids = checks["facts"].get(str(i), [])
                        if fact_ids:
                            recalled.update(fact_ids)
                            counts["typed_items"] += 1
                            counts["correct_types"] += all(
                                expected[fact_id - 1]["type"] == item["type"]
                                for fact_id in fact_ids
                            )
                    counts["recalled_facts"] += len(recalled)
        scores[split] = modes
    (out / "scores.json").write_text(json.dumps(scores, indent=2), encoding="utf-8")
    print(json.dumps(scores, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("evals/reports/atlas-extract"))
    parser.add_argument("--judgments", type=Path, help="Score saved outputs without model calls")
    parser.add_argument(
        "--retry-errors", action="store_true", help="Resume within the original cap"
    )
    args = parser.parse_args()
    if args.judgments is None:
        raise SystemExit(asyncio.run(compare(args.out, args.retry_errors)))
    score(args.out, args.judgments)
