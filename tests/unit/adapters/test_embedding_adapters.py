"""Protect embedding adapter ordering, error handling and dimensions (decisions #7 and #8)."""

import asyncio

import httpx
import pytest

from ingestion.adapters.real.embedding_http import HttpEmbedding
from ingestion.adapters.real.embedding_inprocess import InProcessEmbedding
from ingestion.ports.errors import ModelError


@pytest.mark.parametrize("scenario", ["happy", "retry", "bad_request", "length", "count", "key"])
def test_http_embedding(scenario: str) -> None:
    """Protect ordered vectors, retries, dimension guards, and secret-safe errors (#7, #8)."""
    calls = 0
    sleeps: list[float] = []

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if scenario == "retry" and calls == 1:
            return httpx.Response(503)
        if scenario in ("bad_request", "key"):
            return httpx.Response(400, text="secret-key")
        data = [
            {"index": 1, "embedding": [3.0, 4.0]},
            {"index": 0, "embedding": [1.0, 2.0]},
        ]
        if scenario == "length":
            data[0]["embedding"] = [3.0]
        if scenario == "count":
            data.pop()
        return httpx.Response(200, json={"data": data})

    async def sleep(delay: float) -> None:
        sleeps.append(delay)

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            adapter = HttpEmbedding(
                "https://example.test/v1",
                "model",
                2,
                api_key="secret-key",
                client=client,
                sleep=sleep,
            )
            if scenario in ("happy", "retry"):
                assert await adapter.embed(["a", "b"]) == [[1.0, 2.0], [3.0, 4.0]]
                assert calls == (2 if scenario == "retry" else 1)
                if scenario == "retry":
                    assert sleeps == [0.5]
            else:
                with pytest.raises(ModelError) as exc:
                    await adapter.embed(["a", "b"])
                assert not exc.value.retryable
                assert "secret-key" not in str(exc.value)
                assert calls == 1

    asyncio.run(run())


def test_inprocess_embedding() -> None:
    """Protect local adapter vectors and dimension guard (decision #7)."""

    async def run() -> None:
        adapter = InProcessEmbedding("model", 2, encoder=lambda texts: [[1.0, 2.0] for _ in texts])
        assert await adapter.embed(["a"]) == [[1.0, 2.0]]
        wrong = InProcessEmbedding("model", 3, encoder=lambda texts: [[1.0, 2.0] for _ in texts])
        with pytest.raises(ModelError) as exc:
            await wrong.embed(["a"])
        assert not exc.value.retryable

    asyncio.run(run())
