"""Provisional contract for parse_document (doc 12 / decision #9). The output is
`ingestion.parsing.passages.ParsedDocument`."""

from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ingestion.contracts.understanding import OPERATION_MODELS
from ingestion.parsing.passages import ParsedDocument


class ParseDocumentInput(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "oneOf": [
                {
                    "required": ["file_ref", "mime_type"],
                    "properties": {
                        "file_ref": {"type": "string"},
                        "mime_type": {"type": "string"},
                        "text": {"type": "null"},
                    },
                },
                {
                    "required": ["text"],
                    "properties": {"file_ref": {"type": "null"}, "text": {"type": "string"}},
                },
            ]
        },
    )

    file_ref: str | None = Field(
        default=None, min_length=1, description="Opaque reference the FilePort can read."
    )
    mime_type: str | None = Field(default=None, min_length=1)
    text: str | None = Field(default=None, min_length=1)
    file_name: str | None = None

    @model_validator(mode="after")
    def exactly_one_source(self) -> Self:
        if (self.file_ref is None) == (self.text is None):
            raise ValueError("Provide exactly one of file_ref or text")
        if self.file_ref is not None and self.mime_type is None:
            raise ValueError("mime_type is required with file_ref")
        return self


OPERATION_MODELS["parse_document_input"] = ParseDocumentInput
OPERATION_MODELS["parse_document_output"] = ParsedDocument
