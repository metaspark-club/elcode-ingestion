"""Lazy in-process embedding adapter."""

import asyncio
from collections.abc import Callable, Sequence

from ingestion.ports.errors import ModelError


class InProcessEmbedding:
    def __init__(
        self,
        model_name: str,
        dimensions: int,
        model_version: str = "unspecified",
        encoder: Callable[[list[str]], list[list[float]]] | None = None,
    ) -> None:
        self.model = model_name
        self.model_version = model_version
        self.dimensions = dimensions
        self._encoder = encoder

    def _encode(self, texts: list[str]) -> list[list[float]]:
        if self._encoder is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError:
                raise ModelError(
                    "sentence-transformers is not installed", retryable=False
                ) from None
            model = SentenceTransformer(self.model)

            def encode(items: list[str]) -> list[list[float]]:
                return [[float(value) for value in vector] for vector in model.encode(items)]

            self._encoder = encode
        return self._encoder(texts)

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors = await asyncio.to_thread(self._encode, list(texts))
        if len(vectors) != len(texts) or any(len(vector) != self.dimensions for vector in vectors):
            raise ModelError("Invalid model response", retryable=False)
        return vectors
