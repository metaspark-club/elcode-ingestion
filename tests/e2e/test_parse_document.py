"""Protect parse_document routing, limits, provenance, and cancellation (decisions #3 and #9)."""

import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from ingestion.adapters.fakes.files import InMemoryFiles
from ingestion.contracts.envelope import OperationType
from ingestion.main import create_app
from ingestion.operations.context import HandlerOutput, OperationContext
from ingestion.operations.memory_store import InMemoryOperationStore
from ingestion.operations.parse_document import make_parse_document_handler
from ingestion.operations.registry import OperationRegistry
from ingestion.operations.worker import OperationWorker
from ingestion.parsing.docling_parser import DoclingParser
from ingestion.parsing.passages import ParseLimits
from ingestion.parsing.text_parser import TextParser
from ingestion.ports.parser import DocumentParser
from ingestion.settings import Settings
from tests.requests import FILE_URL, MISSING_FILE_URL, SOURCE_ID, payload


class TrackingFiles(InMemoryFiles):
    def __init__(self, files: dict[str, bytes]) -> None:
        super().__init__(files)
        self.read_called = False

    async def read(self, file_ref: str, max_bytes: int) -> bytes:
        self.read_called = True
        return await super().read(file_ref, max_bytes)


def partial_text_pdf() -> bytes:
    """Architecture §7 fixture: one text page followed by one empty page."""
    stream = b"BT /F1 12 Tf 72 720 Td (First paragraph. Second paragraph.) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 6 0 R >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << >> >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream",
    ]
    content = b"%PDF-1.4\n"
    offsets = [0]
    for number, obj in enumerate(objects, 1):
        offsets.append(len(content))
        content += f"{number} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(content)
    content += f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode()
    content += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:])
    content += (
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return content


@pytest.mark.parametrize(
    ("scenario", "error"),
    [
        ("happy", None),
        ("unsupported", "unsupported_file_type"),
        ("missing", "file_unreadable"),
        ("too_large", "file_too_large"),
        ("empty", "no_text_layer"),
        ("passage_limit", "file_too_large"),
        ("invalid", "invalid_request"),
        ("text", None),
        ("both", "invalid_request"),
        ("neither", "invalid_request"),
        ("partial_pdf", None),
        ("cancel", None),
    ],
)
def test_parse_document_scenarios(scenario: str, error: str | None) -> None:
    """Protect parser errors, limit guards, cancellation, and provenance (#9, rule 6)."""
    content = b"# Heading\n\nFirst paragraph.\n\nSecond paragraph."
    parsers: list[DocumentParser] = [TextParser()]
    if scenario == "partial_pdf":
        pytest.importorskip("docling")
        content = partial_text_pdf()
        parsers.append(DoclingParser())
    files = TrackingFiles({FILE_URL: b"" if scenario == "empty" else content})
    store = InMemoryOperationStore()
    registry = OperationRegistry()
    handler = make_parse_document_handler(
        files,
        parsers,
        limits=ParseLimits(max_passages=1) if scenario == "passage_limit" else ParseLimits(),
        max_file_bytes=10 if scenario == "too_large" else 20_000_000,
    )

    async def cancel_before_read(ctx: OperationContext, data: dict[str, Any]) -> HandlerOutput:
        await ctx.store.request_cancel(ctx.operation_id)
        return await handler(ctx, data)

    registry.register(
        OperationType.ingestion_parse_document,
        cancel_before_read if scenario == "cancel" else handler,
    )
    body = payload(
        "parse_document",
        {
            "source_revision_id": SOURCE_ID,
            "file_url": MISSING_FILE_URL if scenario == "missing" else FILE_URL,
            "mime_type": "application/zip" if scenario == "unsupported" else "text/markdown",
        },
    )
    if scenario == "invalid":
        del body["input"]["file_url"]
    elif scenario == "text":
        body["input"] = {"text": content.decode(), "source_revision_id": SOURCE_ID}
    elif scenario == "both":
        body["input"]["text"] = content.decode()
    elif scenario == "neither":
        body["input"] = {}
    elif scenario == "partial_pdf":
        body["input"]["mime_type"] = "application/pdf"
    app = create_app(
        Settings(service_secret=SecretStr("test-secret")),
        store=store,
        registry=registry,
        start_worker=False,
    )
    with TestClient(app, headers={"X-Service-Secret": "test-secret"}) as client:
        response = client.post("/v1/operations", json=body)
        if scenario in {"invalid", "both", "neither"}:
            assert response.status_code == 400
            assert response.json()["code"] == "invalid_request"
            assert asyncio.run(store.claim_next()) is None
            return
        assert response.status_code == 202
        path = f"/v1/operations/{response.json()['operation_id']}"
        assert asyncio.run(OperationWorker(store, registry).run_once()) is True
        state = client.get(path).json()
        if error is not None:
            assert state["state"] == "failed"
            assert state["error"]["code"] == error
        elif scenario == "cancel":
            assert state["state"] == "cancelled"
            assert not files.read_called
            assert client.get(f"{path}/result").status_code == 409
        else:
            assert state["state"] == "succeeded"
            response = client.get(f"{path}/result")
            assert response.status_code == 200
            result = response.json()
            if scenario == "partial_pdf":
                assert result["output"]["page_count"] == 2
                assert result["output"]["text_coverage"] == 0.5
                assert "First paragraph." in result["output"]["passages"][0]["text"]
                return
            passages = result["output"]["passages"]
            assert len(passages) == 2
            assert [p["locator"]["heading_path"] for p in passages] == [["Heading"], ["Heading"]]
            assert result["provenance"]["pipeline_version"] == "parser.text@1.1.0"
            assert result["input_hash"] == body["input_hash"]
            assert result["provenance"]["calls"] == []
            assert result["output"]["text_coverage"] == 1.0
            if scenario == "text":
                # Architecture §6: replacement text uses TXT chunking without reading a file.
                assert not files.read_called
                assert result["output"]["page_count"] == 1
                assert [p["text"] for p in passages] == ["First paragraph.", "Second paragraph."]
