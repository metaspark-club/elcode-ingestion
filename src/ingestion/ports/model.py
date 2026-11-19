"""Text and vision model interfaces."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class ModelRequest:
    system: str
    user: str
    json_schema: dict[str, object] | None = None
    temperature: float = 0.0
    max_tokens: int | None = None


@dataclass(frozen=True)
class VisionRequest:
    system: str
    user: str
    image: bytes
    media_type: str
    json_schema: dict[str, object] | None = None


@dataclass(frozen=True)
class ModelResponse:
    text: str
    model: str
    model_version: str


class ModelPort(Protocol):
    async def complete(self, request: ModelRequest) -> ModelResponse: ...


class VisionModelPort(Protocol):
    async def describe(self, request: VisionRequest) -> ModelResponse: ...
