"""Command-line entry point for the evaluation harness."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

import ingestion.prompts
from ingestion.adapters.real.openai_compat import OpenAICompatModel
from ingestion.evals.datasets import load_cases
from ingestion.evals.gates import check_gates
from ingestion.evals.report import markdown, write_report
from ingestion.evals.suites import run_suite
from ingestion.ports.model import ModelPort
from ingestion.prompts.registry import PromptRegistry
from ingestion.settings import Settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run ingestion evaluation suites")
    parser.add_argument(
        "--suite", required=True, choices=["injection", "classify", "extract", "all"]
    )
    parser.add_argument("--model", required=True, choices=["fake", "openai"])
    parser.add_argument("--dataset-dir", type=Path, default=Path("evals/datasets"))
    parser.add_argument("--out", type=Path, default=Path("evals/reports"))
    parser.add_argument("--enforce", action="store_true")
    args = parser.parse_args(argv)
    try:
        model: ModelPort | None = None
        if args.model == "openai":
            settings = Settings()
            if not settings.model_base_url:
                raise ValueError("openai model requires INGESTION_MODEL_BASE_URL")
            model = OpenAICompatModel(
                settings.model_base_url,
                settings.model_name,
                settings.model_version,
                settings.model_api_key.get_secret_value() if settings.model_api_key else None,
                settings.model_timeout_seconds,
                json_mode=settings.model_json_mode,
            )
        gates = json.loads(Path("evals/gates.json").read_text(encoding="utf-8"))
        prompts = PromptRegistry(Path(ingestion.prompts.__file__).parent)
        names = ["injection", "classify", "extract"] if args.suite == "all" else [args.suite]
        checks = []
        results = []
        failures = False
        for name in names:
            path = args.dataset_dir / f"{name}.jsonl"
            if not path.is_file() and args.suite == "all":
                print(f"Skipping missing dataset: {path}")
                continue
            if not path.is_file():
                raise ValueError(f"missing dataset: {path}")
            cases = load_cases(path)
            if args.model == "fake" and any(c.fake_output is None for c in cases):
                raise ValueError(f"{path}: every fake case needs fake_output")
            result = asyncio.run(run_suite(name, cases, model, prompts))
            results.append(result)
            suite_checks = check_gates([result], gates)
            checks.extend(suite_checks)
            failures = failures or bool(result.errors)
            print(f"Report: {write_report(result, suite_checks, args.out)}")
            for error in result.errors:
                print(f"Case {error['id']}: {error['code']}")
        print(markdown(checks, results))
        return int(
            args.enforce and (not results or failures or any(not gate.passed for gate in checks))
        )
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
