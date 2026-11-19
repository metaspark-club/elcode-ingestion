"""Embedding model interface."""

from collections.abc import Sequence
from typing import Protocol


class EmbeddingPort(Protocol):
    model: str
    model_version: str
    dimensions: int

    async def embed(self, texts: Sequence[str]) -> list[list[float]]: ...
