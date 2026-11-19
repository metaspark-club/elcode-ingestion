"""OpenAI-compatible HTTP embedding adapter."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

import httpx

from ingestion.ports.errors import ModelError


class HttpEmbedding:
    def __init__(
        self,
        base_url: str,
        model: str,
        dimensions: int,
        model_version: str = "unspecified",
        api_key: str | None = None,
        timeout: float = 60.0,
        client: httpx.AsyncClient | None = None,
        max_attempts: int = 3,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self.model = model
        self.model_version = model_version
        self.dimensions = dimensions
        self._url = f"{base_url.rstrip('/')}/embeddings"
        self._api_key = api_key
        self._timeout = timeout
        self._client = client
        self._max_attempts = max_attempts
        self._sleep = sleep

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if self._client is not None:
            return await self._send(self._client, texts)
        async with httpx.AsyncClient() as client:
            return await self._send(client, texts)

    async def _send(self, client: httpx.AsyncClient, texts: Sequence[str]) -> list[list[float]]:
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}
        for attempt in range(self._max_attempts):
            try:
                response = await client.post(
                    self._url,
                    json={"model": self.model, "input": list(texts)},
                    headers=headers,
                    timeout=self._timeout,
                )
            except (httpx.TimeoutException, httpx.NetworkError):
                error = ModelError("Model connection or timeout error", retryable=True)
            else:
                if response.is_success:
                    return self._parse_response(response, len(texts))
                retryable = response.status_code == 429 or 500 <= response.status_code < 600
                error = ModelError(
                    f"Model server returned HTTP {response.status_code}", retryable=retryable
                )
            if not error.retryable or attempt == self._max_attempts - 1:
                raise error from None
            await self._sleep(0.5 * (2**attempt))
        raise ModelError("Model request failed", retryable=True)

    def _parse_response(self, response: httpx.Response, count: int) -> list[list[float]]:
        try:
            data: Any = response.json()["data"]
            if not isinstance(data, list) or len(data) != count:
                raise ValueError
            indexed: dict[int, list[float]] = {}
            for item in data:
                index = item["index"]
                vector = item["embedding"]
                if (
                    type(index) is not int
                    or index < 0
                    or index >= count
                    or index in indexed
                    or not isinstance(vector, list)
                    or len(vector) != self.dimensions
                    or any(type(value) not in (int, float) for value in vector)
                ):
                    raise ValueError
                indexed[index] = [float(value) for value in vector]
            return [indexed[index] for index in range(count)]
        except (ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError):
            raise ModelError("Invalid model response", retryable=False) from None
