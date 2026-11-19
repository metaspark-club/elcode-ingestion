"""OpenAI-compatible language and vision model adapter."""

import asyncio
import base64
import json
from collections.abc import Awaitable, Callable
from typing import Literal

import httpx

from ingestion.ports.errors import ModelError
from ingestion.ports.model import ModelRequest, ModelResponse, VisionRequest


class OpenAICompatModel:
    """Call a configured OpenAI-compatible chat completions endpoint."""

    def __init__(
        self,
        base_url: str,
        model: str,
        model_version: str = "unspecified",
        api_key: str | None = None,
        timeout: float = 120.0,
        client: httpx.AsyncClient | None = None,
        max_attempts: int = 3,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        json_mode: Literal["json_schema", "json_object"] = "json_schema",
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        self._model = model
        self._model_version = model_version
        self._api_key = api_key
        self._timeout = timeout
        self._client = client
        self._max_attempts = max_attempts
        self._sleep = sleep
        self._json_mode = json_mode

    async def complete(self, request: ModelRequest) -> ModelResponse:
        body = self._body(request.system, request.user, request.temperature, request.json_schema)
        if request.max_tokens is not None:
            body["max_tokens"] = request.max_tokens
        return await self._send(body)

    async def describe(self, request: VisionRequest) -> ModelResponse:
        image = base64.b64encode(request.image).decode("ascii")
        content = [
            {"type": "text", "text": request.user},
            {
                "type": "image_url",
                "image_url": {"url": f"data:{request.media_type};base64,{image}"},
            },
        ]
        return await self._send(self._body(request.system, content, 0.0, request.json_schema))

    def _body(
        self,
        system: str,
        user: object,
        temperature: float,
        schema: dict[str, object] | None,
    ) -> dict[str, object]:
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        body: dict[str, object] = {
            "model": self._model,
            "messages": messages,
            "temperature": temperature,
        }
        if schema is not None and self._json_mode == "json_schema":
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "output", "schema": schema, "strict": True},
            }
        elif schema is not None:
            # Providers without strict schema support: ask for a JSON object and put the schema
            # in the system prompt. The runner still validates and repairs the output.
            hint = "Reply with one JSON object that matches this JSON Schema:\n" + json.dumps(
                schema
            )
            messages[0] = {"role": "system", "content": f"{system}\n\n{hint}"}
            body["response_format"] = {"type": "json_object"}
        return body

    async def _send(self, body: dict[str, object]) -> ModelResponse:
        if self._client is not None:
            return await self._send_with_client(self._client, body)
        async with httpx.AsyncClient() as client:
            return await self._send_with_client(client, body)

    async def _send_with_client(
        self, client: httpx.AsyncClient, body: dict[str, object]
    ) -> ModelResponse:
        headers = {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}
        for attempt in range(self._max_attempts):
            try:
                response = await client.post(
                    self._url, json=body, headers=headers, timeout=self._timeout
                )
            except (httpx.TimeoutException, httpx.NetworkError):
                error = ModelError("Model connection or timeout error", retryable=True)
            else:
                if response.is_success:
                    return self._parse_response(response)
                retryable = response.status_code == 429 or 500 <= response.status_code < 600
                error = ModelError(
                    f"Model server returned HTTP {response.status_code}", retryable=retryable
                )
            if not error.retryable or attempt == self._max_attempts - 1:
                raise error from None
            await self._sleep(0.5 * (2**attempt))
        raise ModelError("Model request failed", retryable=True)

    def _parse_response(self, response: httpx.Response) -> ModelResponse:
        try:
            data = response.json()
            text = data["choices"][0]["message"]["content"]
            model = data.get("model", self._model)
            if not isinstance(text, str) or not text.strip() or not isinstance(model, str):
                raise ValueError
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise ModelError("Invalid model response", retryable=False) from None
        return ModelResponse(text=text, model=model, model_version=self._model_version)
