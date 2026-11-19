"""Decision #15: presigned file access is restricted and size bounded."""

import asyncio
from collections.abc import AsyncIterator

import httpx
import pytest

from ingestion.adapters.real.http_files import HttpFilePort
from ingestion.ports.errors import FileTooLargeError, FileUnreadableError


class Body(httpx.AsyncByteStream):
    def __init__(self, chunks: list[bytes]) -> None:
        self.chunks = chunks
        self.read = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        self.read = True
        for chunk in self.chunks:
            yield chunk


def test_file_url_restrictions() -> None:
    """Decision #15: only explicitly allowed hosts and schemes can be read."""

    async def run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, content=b"ok"))
        ) as client:
            cases = [
                ("https://host/file", ["host"], False, True),
                ("https://other/file", ["host"], False, False),
                ("https://host/file", [], False, False),
                ("http://host/file", ["host"], False, False),
                ("http://host/file", ["host"], True, True),
                ("https://user:pw@host/file", ["host"], False, False),
            ]
            for url, hosts, allow_http, succeeds in cases:
                port = HttpFilePort(hosts, allow_http=allow_http, client=client)
                if succeeds:
                    assert await port.read(url, 10) == b"ok"
                else:
                    with pytest.raises(FileUnreadableError):
                        await port.read(url, 10)

    asyncio.run(run())


def test_redirect_and_failures() -> None:
    """Decision #15: redirects and failures cannot disclose URL secrets."""

    async def run() -> None:
        requests: list[str] = []

        def respond(request: httpx.Request) -> httpx.Response:
            requests.append(request.url.host)
            if request.url.path == "/redirect":
                return httpx.Response(302, headers={"Location": "https://other/secret"})
            if request.url.path == "/network":
                raise httpx.ConnectError("secret abc", request=request)
            return httpx.Response(404)

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(respond), follow_redirects=True
        ) as client:
            port = HttpFilePort(["host"], client=client)
            for path in ("redirect", "missing", "network"):
                with pytest.raises(FileUnreadableError) as error:
                    await port.read(f"https://host/{path}?X-Amz-Signature=abc", 10)
                assert "abc" not in str(error.value)
            assert requests == ["host", "host", "host"]

    asyncio.run(run())


def test_file_size_limits() -> None:
    """Decision #15: both declared and streamed sizes enforce the limit."""

    async def run() -> None:
        declared = Body([b"too large"])
        streamed = Body([b"123", b"456"])

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/declared":
                return httpx.Response(200, headers={"Content-Length": "9"}, stream=declared)
            return httpx.Response(200, stream=streamed)

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            port = HttpFilePort(["host"], client=client)
            for path in ("declared", "streamed"):
                with pytest.raises(FileTooLargeError):
                    await port.read(f"https://host/{path}", 5)
            assert not declared.read
            assert streamed.read

    asyncio.run(run())
