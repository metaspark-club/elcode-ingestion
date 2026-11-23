"""Protect decision #9: Docling parsing and bounded, safe failure."""

from io import BytesIO

import pytest

from ingestion.contracts.envelope import ErrorCode
from ingestion.operations.failure import OperationFailure
from ingestion.parsing.docling_parser import DoclingParser
from ingestion.parsing.passages import ParseLimits


@pytest.mark.parametrize(
    ("mime_type", "expected"),
    [
        ("application/pdf", True),
        ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", True),
        ("text/plain", False),
        ("application/zip", False),
    ],
)
def test_supports(mime_type: str, expected: bool) -> None:
    """Decision #9 restricts this adapter to PDF and DOCX."""
    assert DoclingParser().supports(mime_type) is expected


def test_headings() -> None:
    """Decision #9 preserves heading hierarchy and parser provenance."""
    pytest.importorskip("docling")
    from docx import Document

    doc = Document()
    doc.add_heading("Services", level=1)
    doc.add_paragraph("First service paragraph.")
    doc.add_paragraph("Second service paragraph.")
    doc.add_heading("Pricing", level=2)
    doc.add_paragraph("A pricing paragraph.")
    data = BytesIO()
    doc.save(data)
    result = DoclingParser().parse(data.getvalue(), ParseLimits())
    assert [p.locator.heading_path for p in result.passages] == [
        ["Services"],
        ["Services"],
        ["Services", "Pricing"],
    ]
    assert result.parser == "parser.docling@1.1.0"


def test_table() -> None:
    """Decision #9 preserves table text and its locator."""
    pytest.importorskip("docling")
    from docx import Document

    doc = Document()
    table = doc.add_table(rows=2, cols=2)
    cells = [cell for row in table.rows for cell in row.cells]
    for cell, text in zip(cells, ["Alpha", "Beta", "Gamma", "Delta"], strict=True):
        cell.text = text
    data = BytesIO()
    doc.save(data)
    result = DoclingParser().parse(data.getvalue(), ParseLimits())
    assert len(result.passages) == 1
    assert all(text in result.passages[0].text for text in ["Alpha", "Beta", "Gamma", "Delta"])
    assert result.passages[0].locator.table == 1


def test_empty() -> None:
    """The empty-document guard returns NO_TEXT_LAYER."""
    pytest.importorskip("docling")
    from docx import Document

    data = BytesIO()
    Document().save(data)
    with pytest.raises(OperationFailure) as exc:
        DoclingParser().parse(data.getvalue(), ParseLimits())
    assert exc.value.code == ErrorCode.NO_TEXT_LAYER


def test_unreadable() -> None:
    """The conversion failure guard does not expose internal paths or tracebacks."""
    pytest.importorskip("docling")
    with pytest.raises(OperationFailure) as exc:
        DoclingParser().parse(b"not a document", ParseLimits())
    assert exc.value.code == ErrorCode.FILE_UNREADABLE
    assert "Traceback" not in exc.value.message
    assert "/" not in exc.value.message and "\\" not in exc.value.message


def test_page_limit() -> None:
    """Decision #9 enforces the page limit when DOCX page counts are available."""
    pytest.importorskip("docling")
    from docx import Document

    doc = Document()
    doc.add_paragraph("A page of text.")
    data = BytesIO()
    doc.save(data)
    parser = DoclingParser()
    if not parser.parse(data.getvalue(), ParseLimits()).page_count:
        pytest.skip("Docling does not report a page count for DOCX")
    limits = ParseLimits()
    object.__setattr__(limits, "max_pages", 0)
    with pytest.raises(OperationFailure) as exc:
        parser.parse(data.getvalue(), limits)
    assert exc.value.code == ErrorCode.FILE_TOO_LARGE
