"""Play the app's part: send shared-format requests for all ten operations to this service.

Uses the real model (and embedding endpoint) from the INGESTION_MODEL_* and INGESTION_EMBEDDING_*
variables, runs the service in-process, and checks every result against the shared
elcode-contracts models. Synthetic data only. Development tool; it is not part of the test suite.

    uv run python scripts/simulate_app.py              # all operations
    uv run python scripts/simulate_app.py --only extract_evidence detect_conflicts
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import struct
import sys
import time
import zlib
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

import httpx
from elcode_contracts import models
from pydantic import BaseModel, SecretStr

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import ingestion.prompts  # noqa: E402
from ingestion.adapters.fakes.files import InMemoryFiles  # noqa: E402
from ingestion.adapters.real.embedding_http import HttpEmbedding  # noqa: E402
from ingestion.adapters.real.openai_compat import OpenAICompatModel  # noqa: E402
from ingestion.main import create_app  # noqa: E402
from ingestion.operations.memory_store import InMemoryOperationStore  # noqa: E402
from ingestion.operations.worker import OperationWorker  # noqa: E402
from ingestion.prompts.registry import PromptRegistry  # noqa: E402
from ingestion.settings import Settings  # noqa: E402
from ingestion.wiring import build_registry  # noqa: E402
from tests.requests import SECOND_SOURCE_ID, SOURCE_ID, payload, pin  # noqa: E402

SECRET = "simulate-app-secret"
FIXTURES = json.loads(
    (ROOT / "tests" / "contract" / "ingestion_fixtures.json").read_text(encoding="utf-8")
)["happy"]
OUTPUTS: dict[str, type[BaseModel]] = {
    "analyse-answers": models.IngestionAnalyseAnswersOutput,
    "classify-source": models.IngestionClassifySourceOutput,
    "describe-photo": models.IngestionDescribePhotoOutput,
    "detect-conflicts": models.IngestionDetectConflictsOutput,
    "embed-texts": models.IngestionEmbedTextsOutput,
    "extract-evidence": models.IngestionExtractEvidenceOutput,
    "generate-questions": models.IngestionGenerateQuestionsOutput,
    "parse-document": models.IngestionParseDocumentOutput,
    "screen-passages": models.IngestionScreenPassagesOutput,
    "suggest-answers": models.IngestionSuggestAnswersOutput,
}
TEXT_FILE_URL = "https://files.example.test/nile-soap/brand-guide.txt?expires=300&signature=x"
PHOTO_URL = "https://files.example.test/nile-soap/photo.png?expires=300&signature=x"
BRAND_TEXT = (
    "Nile Soap Co. makes handmade olive oil soap in Cairo since 2019.\n\n"
    "We never use palm oil. Our tone is warm and honest.\n\n"
    "Unopened bars can be returned within 30 days."
)


def tiny_png(
    width: int = 64, height: int = 64, rgb: tuple[int, int, int] = (150, 117, 205)
) -> bytes:
    """A small solid-colour PNG, built without any imaging library."""
    raw = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def build_case(operation: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The input and revision pins an app would send for one operation."""
    data = json.loads(json.dumps(FIXTURES[operation]["input"]))
    pins = [pin()]
    if operation == "parse-document":
        data = {
            "source_revision_id": SOURCE_ID,
            "file_url": TEXT_FILE_URL,
            "mime_type": "text/plain",
        }
    elif operation == "describe-photo":
        data = {
            **data,
            "source_revision_id": SOURCE_ID,
            "file_url": PHOTO_URL,
            "media_type": "image/png",
        }
    elif operation == "detect-conflicts":
        pins.append(pin(SECOND_SOURCE_ID))
    elif operation == "analyse-answers":
        pins = [pin(a["answer_id"], "answer_revision") for a in data["answers"]]
    elif operation in {"generate-questions", "embed-texts"}:
        pins = []
    return data, pins


async def main(only: set[str]) -> int:
    settings = Settings(service_secret=SecretStr(SECRET), log_level="WARNING")
    if not settings.model_base_url:
        print("Set INGESTION_MODEL_BASE_URL, INGESTION_MODEL_NAME and INGESTION_MODEL_API_KEY.")
        return 2
    model = OpenAICompatModel(
        base_url=settings.model_base_url,
        model=settings.model_name,
        model_version=settings.model_version,
        api_key=settings.model_api_key.get_secret_value() if settings.model_api_key else None,
        timeout=settings.model_timeout_seconds,
        json_mode=settings.model_json_mode,
    )
    embedder = (
        HttpEmbedding(
            base_url=settings.embedding_base_url,
            model=settings.embedding_model,
            dimensions=settings.embedding_dimensions,
            model_version=settings.embedding_model_version,
            api_key=settings.embedding_api_key.get_secret_value()
            if settings.embedding_api_key
            else None,
        )
        if settings.embedding_base_url
        else None
    )
    assert ingestion.prompts.__file__ is not None
    registry = build_registry(
        model=model,
        vision=model,
        embedder=embedder,
        files=InMemoryFiles({TEXT_FILE_URL: BRAND_TEXT.encode(), PHOTO_URL: tiny_png()}),
        prompts=PromptRegistry(Path(ingestion.prompts.__file__).parent),
        settings=settings,
    )
    store = InMemoryOperationStore()
    service = create_app(settings, store=store, registry=registry, start_worker=False)
    worker = OperationWorker(store, registry)
    rows: list[tuple[str, str, str]] = []
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=service),
        base_url="http://service",
        headers={"X-Service-Secret": SECRET},
        timeout=600,
    ) as client:
        # Transport rules the app depends on.
        body = payload("extract_evidence", {"passages": [{"label": "P1", "text": "x"}]})
        no_secret = await client.post(
            "/v1/operations", json=body, headers={"X-Service-Secret": "no"}
        )
        rows.append(
            ("wrong secret is refused", "PASS" if no_secret.status_code == 401 else "FAIL", "")
        )
        unknown = await client.post(
            "/v1/operations", json={**body, "operation_type": "content.generate_captions"}
        )
        rows.append(
            (
                "other operation name is refused",
                "PASS" if unknown.status_code == 400 else "FAIL",
                "",
            )
        )
        missing_pin = await client.post("/v1/operations", json={**body, "depends_on": []})
        rows.append(
            (
                "missing revision pin is refused",
                "PASS" if missing_pin.status_code == 400 else "FAIL",
                "",
            )
        )

        for operation in sorted(OUTPUTS):
            name = operation.replace("-", "_")
            if only and name not in only:
                continue
            data, pins = build_case(operation)
            digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
            request = payload(
                name,
                data,
                depends_on=pins,
                request_id=str(uuid5(NAMESPACE_URL, name)),
                input_hash=f"sha256:{digest}",
            )
            started = time.time()
            created = await client.post("/v1/operations", json=request)
            if created.status_code != 202:
                rows.append((name, "FAIL", f"submit {created.status_code}: {created.text[:120]}"))
                continue
            submission = models.OperationSubmission.model_validate(created.json())
            replay = await client.post("/v1/operations", json=request)
            replay_ok = replay.status_code == 200 and replay.json().get("created") is False
            base = f"/v1/operations/{submission.operation_id.root}"
            pending = await client.get(f"{base}/result")
            await worker.run_once()
            status = models.OperationStatus.model_validate((await client.get(base)).json())
            seconds = round(time.time() - started, 1)
            if status.root.state != "succeeded":
                error = getattr(status.root, "error", None)
                rows.append((name, "FAIL", f"{status.root.state} {error}"))
                continue
            response = await client.get(f"{base}/result")
            result = models.OperationResult.model_validate(response.json())
            OUTPUTS[operation].model_validate(result.output)
            notes = f"{seconds}s, {result.provenance.model or 'no model'}"
            ok = replay_ok and pending.status_code == 202 and result.brand_id.root is not None
            rows.append(
                (
                    name,
                    "PASS" if ok else "FAIL",
                    notes + ("" if ok else " (transport check failed)"),
                )
            )
    width = max(len(r[0]) for r in rows)
    for name, verdict, notes in rows:
        print(f"{verdict:4}  {name:<{width}}  {notes}")
    return 0 if all(r[1] == "PASS" for r in rows) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--only", nargs="*", default=[], help="operation names, e.g. extract_evidence"
    )
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main(set(args.only))))
