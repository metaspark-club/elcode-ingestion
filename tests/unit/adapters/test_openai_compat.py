"""Decision #8: OpenAI-compatible text and vision adapters remain swappable."""

import asyncio
import json
from collections.abc import Callable

import httpx
import pytest

from ingestion.adapters.real.openai_compat import OpenAICompatModel
from ingestion.ports.errors import ModelError
from ingestion.ports.model import ModelRequest, VisionRequest


def test_happy_complete() -> None:
    """Decision #8: send a compatible request and return model provenance."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/chat/completions"
        body = json.loads(request.content)
        assert body["model"] == "configured"
        assert body["messages"] == [
            {"role": "system", "content": "system"},
            {"role": "user", "content": "user"},
        ]
        assert body["temperature"] == 0.3
        assert body["max_tokens"] == 12
        return httpx.Response(
            200, json={"model": "served", "choices": [{"message": {"content": "answer"}}]}
        )

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter = OpenAICompatModel("http://model", "configured", "v1", client=client)
            result = await adapter.complete(
                ModelRequest("system", "user", temperature=0.3, max_tokens=12)
            )
            assert (result.text, result.model, result.model_version) == ("answer", "served", "v1")

    asyncio.run(run())


def test_json_schema() -> None:
    """Decision #8: request guided JSON when a schema is provided."""
    schema: dict[str, object] = {"type": "object"}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["response_format"] == {
            "type": "json_schema",
            "json_schema": {"name": "output", "schema": schema, "strict": True},
        }
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await OpenAICompatModel("http://model", "configured", client=client).complete(
                ModelRequest("system", "user", json_schema=schema)
            )
            assert result.model == "configured"

    asyncio.run(run())


@pytest.mark.parametrize("key", [None, "secret"])
def test_authorization(key: str | None) -> None:
    """Decision #8: credentials are sent only when configured."""

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("authorization") == (f"Bearer {key}" if key else None)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await OpenAICompatModel(
                "http://model", "configured", api_key=key, client=client
            ).complete(ModelRequest("system", "user"))

    asyncio.run(run())


def test_describe() -> None:
    """Decision #8: vision inputs use OpenAI-compatible image data URLs."""

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        parts = body["messages"][1]["content"]
        assert parts[0] == {"type": "text", "text": "describe"}
        assert parts[1]["type"] == "image_url"
        assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,")
        return httpx.Response(200, json={"choices": [{"message": {"content": "photo"}}]})

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await OpenAICompatModel("http://model", "configured", client=client).describe(
                VisionRequest("system", "describe", b"image", "image/png")
            )
            assert result.text == "photo"

    asyncio.run(run())


def test_retry_429_then_success() -> None:
    """Decision #8: transient rate limits are retried with backoff."""
    calls = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429)
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}]})

    async def sleep(delay: float) -> None:
        sleeps.append(delay)

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await OpenAICompatModel(
                "http://model", "configured", client=client, sleep=sleep
            ).complete(ModelRequest("system", "user"))
            assert result.text == "ok"

    asyncio.run(run())
    assert calls == 2
    assert sleeps == [0.5]


@pytest.mark.parametrize(
    ("status", "expected_calls", "retryable"),
    [(500, 3, True), (400, 1, False)],
)
def test_http_errors(status: int, expected_calls: int, retryable: bool) -> None:
    """Decision #8: retry transient server errors but not bad requests."""
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(status)

    async def sleep(delay: float) -> None:
        pass

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(ModelError) as error:
                await OpenAICompatModel(
                    "http://model", "configured", client=client, sleep=sleep
                ).complete(ModelRequest("system", "user"))
            assert error.value.retryable is retryable

    asyncio.run(run())
    assert calls == expected_calls


def test_timeout() -> None:
    """Decision #8: timeouts exhaust bounded retries and remain retryable."""
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("timeout", request=request)

    async def sleep(delay: float) -> None:
        pass

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(ModelError) as error:
                await OpenAICompatModel(
                    "http://model", "configured", client=client, sleep=sleep
                ).complete(ModelRequest("system", "user"))
            assert error.value.retryable

    asyncio.run(run())
    assert calls == 3


@pytest.mark.parametrize(
    "response_factory",
    [
        lambda: httpx.Response(200, text="not json"),
        lambda: httpx.Response(200, json={}),
        lambda: httpx.Response(200, json={"choices": [{"message": {"content": ""}}]}),
    ],
)
def test_invalid_response(response_factory: Callable[[], httpx.Response]) -> None:
    """Decision #8: malformed model responses fail without retrying."""
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return response_factory()

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(ModelError) as error:
                await OpenAICompatModel("http://model", "configured", client=client).complete(
                    ModelRequest("system", "user")
                )
            assert not error.value.retryable

    asyncio.run(run())
    assert calls == 1


def test_error_does_not_expose_key() -> None:
    """Decision #8: failures never disclose model credentials."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text="secret")

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            with pytest.raises(ModelError) as error:
                await OpenAICompatModel(
                    "http://model", "configured", api_key="secret", client=client
                ).complete(ModelRequest("system", "user"))
            assert "secret" not in str(error.value)

    asyncio.run(run())
