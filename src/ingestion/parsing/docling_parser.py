"""Optional Docling-backed PDF and DOCX parser."""

from pathlib import Path
from tempfile import TemporaryDirectory

from ingestion.contracts.envelope import ErrorCode
from ingestion.operations.failure import OperationFailure
from ingestion.parsing.chunking import Block, chunk_blocks
from ingestion.parsing.language import detect_language
from ingestion.parsing.passages import Locator, ParsedDocument, ParseLimits


class DoclingParser:
    """Convert documents to bounded passages in reading order."""

    def supports(self, mime_type: str) -> bool:
        return mime_type in {
            "application/pdf",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        }

    def parse(self, data: bytes, limits: ParseLimits) -> ParsedDocument:
        try:
            from docling.datamodel.base_models import InputFormat
            from docling.document_converter import DocumentConverter, NativePdfFormatOption
            from docling_core.types.doc import (
                DocItemLabel,
                SectionHeaderItem,
                TableItem,
                TextItem,
            )
        except ImportError:
            raise OperationFailure(ErrorCode.INTERNAL, "docling is not installed") from None

        suffix = ".pdf" if data.startswith(b"%PDF-") else ".docx"
        try:
            with TemporaryDirectory() as directory:
                path = Path(directory) / f"document{suffix}"
                path.write_bytes(data)
                # Native PDF text only: OCR would hide scanned-page gaps and run models.
                converter = DocumentConverter(
                    format_options={InputFormat.PDF: NativePdfFormatOption()}
                )
                document = converter.convert(path).document
        except Exception:
            raise OperationFailure(
                ErrorCode.FILE_UNREADABLE, "Document could not be read"
            ) from None

        page_count = len(document.pages) or None
        if page_count is not None and page_count > limits.max_pages:
            raise OperationFailure(ErrorCode.LIMIT_EXCEEDED, "Too many pages")

        blocks: list[Block] = []
        headings: list[tuple[int, str]] = []
        paragraph = 0
        table = 0
        text_pages: set[int] = set()
        for item, _ in document.iterate_items():
            if isinstance(item, TableItem):
                text = item.export_to_markdown(doc=document)
            elif isinstance(item, TextItem):
                text = item.text
            else:
                continue
            if text.strip():
                text_pages.update(prov.page_no for prov in item.prov)
            if isinstance(item, SectionHeaderItem):
                headings = [(level, text) for level, text in headings if level < item.level]
                headings.append((item.level, item.text))
                continue
            if not isinstance(item, (TextItem, TableItem)):
                continue
            page = item.prov[0].page_no if item.prov else None
            heading_path = [text for _, text in headings]
            if isinstance(item, TableItem):
                table += 1
                blocks.append(
                    Block(
                        text,
                        Locator(page=page, heading_path=heading_path, table=table),
                    )
                )
            elif isinstance(item, TextItem) and item.label not in {
                DocItemLabel.PAGE_HEADER,
                DocItemLabel.PAGE_FOOTER,
            }:
                paragraph += 1
                blocks.append(
                    Block(
                        item.text,
                        Locator(page=page, heading_path=heading_path, paragraph=paragraph),
                    )
                )

        passages = chunk_blocks(blocks, limits)
        if not passages:
            raise OperationFailure(ErrorCode.NO_TEXT_LAYER, "No readable text")
        return ParsedDocument(
            passages=passages,
            language=detect_language(" ".join(p.text for p in passages)),
            parser="parser.docling@1.1.0",
            page_count=page_count,
            text_coverage=(
                len(text_pages.intersection(document.pages)) / page_count
                if suffix == ".pdf" and page_count is not None
                else 1.0
            ),
        )
