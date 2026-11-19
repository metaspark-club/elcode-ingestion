"""Provisional contract for describe_photo (A3, doc 12 Part A)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ingestion.contracts.understanding import OPERATION_MODELS


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DescribePhotoInput(_Strict):
    file_ref: str = Field(min_length=1, description="Opaque reference the FilePort can read.")
    media_type: Literal["image/jpeg", "image/png", "image/webp"]
    file_name: str | None = None
    caption: str | None = None
    mood_words: list[str] = Field(default_factory=list, description="Brand vocabulary only.")
    pillar_names: list[str] = Field(default_factory=list, description="Brand vocabulary only.")


class People(_Strict):
    count: int = Field(ge=0)
    faces_visible: bool
    minors_possible: bool


class PhotoQuality(_Strict):
    sharp: bool
    resolution_ok: bool
    issues: list[str]


class SuggestedUse(_Strict):
    pillar: str
    use: Literal["background", "cutout", "proof", "gallery"]
    reason: str


class PhotoDescription(_Strict):
    description: str = Field(min_length=1)
    subjects: list[str]
    setting: str
    mood: list[str]
    occasions: list[str]
    dominant_colours: list[str]
    text_in_image: str | None
    people: People
    quality: PhotoQuality
    suggested_uses: list[SuggestedUse]
    tags: list[str]
    brand_fit_notes: str = Field(max_length=200)
    review_flags: list[str]


OPERATION_MODELS["describe_photo_input"] = DescribePhotoInput
OPERATION_MODELS["describe_photo_output"] = PhotoDescription
