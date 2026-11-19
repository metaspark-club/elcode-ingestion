"""Provisional contract for embed_texts (decision #13): the service builds the embedding text and
the vector; the app stores and searches them."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from ingestion.contracts.understanding import OPERATION_MODELS


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EmbedItemType(StrEnum):
    PASSAGE = "passage"
    EVIDENCE = "evidence"
    PHOTO_DESCRIPTION = "photo_description"
    ASSET_RECORD = "asset_record"
    ANSWER = "answer"
    FACT = "fact"


class EmbedItem(_Strict):
    item_id: str = Field(min_length=1)
    type: EmbedItemType
    fields: dict[str, str | list[str]]


class EmbedTextsInput(_Strict):
    items: list[EmbedItem] = Field(min_length=1, max_length=64)


class EmbeddedItem(_Strict):
    item_id: str
    text: str = Field(description="The exact text that was embedded.")
    vector: list[float]


class EmbedTextsOutput(_Strict):
    dimensions: int = Field(ge=1)
    results: list[EmbeddedItem]


OPERATION_MODELS["embed_texts_input"] = EmbedTextsInput
OPERATION_MODELS["embed_texts_output"] = EmbedTextsOutput
