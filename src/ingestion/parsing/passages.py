"""Shared passage models and parsing limits."""

from dataclasses import dataclass

from pydantic import BaseModel, Field


class Locator(BaseModel):
    page: int | None = None
    page_end: int | None = None
    heading_path: list[str] = Field(default_factory=list)
    paragraph: int | None = None
    table: int | None = None


class Passage(BaseModel):
    ordinal: int = Field(ge=1)
    text: str = Field(min_length=1)
    language: str
    locator: Locator


class ParsedDocument(BaseModel):
    passages: list[Passage]
    language: str
    parser: str
    page_count: int | None
    text_coverage: float = Field(ge=0, le=1)


@dataclass(frozen=True)
class ParseLimits:
    max_pages: int = 200
    max_passages: int = 2000
    max_passage_words: int = 600

    def __post_init__(self) -> None:
        if self.max_pages < 1 or self.max_passages < 1 or self.max_passage_words < 1:
            raise ValueError("Parsing limits must be positive")
