"""Deterministic, normalized fake embeddings."""

import hashlib
import math
from collections.abc import Sequence


class FakeEmbedding:
    model = "fake-embedding"
    model_version = "1"

    def __init__(self, dimensions: int = 1024) -> None:
        if dimensions <= 0:
            raise ValueError("dimensions must be positive")
        self.dimensions = dimensions
        self.calls: list[list[str]] = []

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        vectors: list[list[float]] = []
        for text in texts:
            # SHAKE produces an arbitrary number of stable bytes for each text.
            digest = hashlib.shake_256(text.encode("utf-8")).digest(self.dimensions * 2)
            values = [
                float(int.from_bytes(digest[i : i + 2], "big") + 1)
                for i in range(0, len(digest), 2)
            ]
            norm = math.sqrt(sum(value * value for value in values))
            vector = [value / norm for value in values]
            if len(vector) != self.dimensions:
                raise AssertionError("embedding dimensions mismatch")
            vectors.append(vector)
        return vectors
