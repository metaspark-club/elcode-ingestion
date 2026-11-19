"""Provisional contract for parse_document (doc 12 / decision #9). The output is
`ingestion.parsing.passages.ParsedDocument`."""

from pydantic import BaseModel, ConfigDict, Field

from ingestion.contracts.understanding import OPERATION_MODELS
from ingestion.parsing.passages import ParsedDocument


class ParseDocumentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_ref: str = Field(min_length=1, description="Opaque reference the FilePort can read.")
    mime_type: str = Field(min_length=1)
    file_name: str | None = None


OPERATION_MODELS["parse_document_input"] = ParseDocumentInput
OPERATION_MODELS["parse_document_output"] = ParsedDocument
