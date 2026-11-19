"""Restricted streaming access to presigned file URLs."""

from collections.abc import Sequence
from urllib.parse import urlsplit

import httpx

from ingestion.ports.errors import FileTooLargeError, FileUnreadableError


class HttpFilePort:
    def __init__(
        self,
        allowed_hosts: Sequence[str],
        allow_http: bool = False,
        timeout: float = 60.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._allowed_hosts = frozenset(allowed_hosts)
        self._allow_http = allow_http
        self._timeout = timeout
        self._client = client

    async def read(self, file_ref: str, max_bytes: int) -> bytes:
        try:
            url = urlsplit(file_ref)
            if (
                url.scheme not in ({"https", "http"} if self._allow_http else {"https"})
                or "@" in url.netloc
                or url.hostname not in self._allowed_hosts
            ):
                raise FileUnreadableError("File URL is not allowed")
            # Validate the port even when the HTTP client has not yet parsed the URL.
            _ = url.port
        except ValueError:
            raise FileUnreadableError("File URL is not allowed") from None

        try:
            if self._client is not None:
                return await self._read(self._client, file_ref, max_bytes)
            async with httpx.AsyncClient() as client:
                return await self._read(client, file_ref, max_bytes)
        except (httpx.HTTPError, httpx.InvalidURL):
            raise FileUnreadableError("File request failed") from None

    async def _read(self, client: httpx.AsyncClient, url: str, max_bytes: int) -> bytes:
        async with client.stream(
            "GET", url, follow_redirects=False, timeout=self._timeout
        ) as response:
            if not response.is_success:
                raise FileUnreadableError("File request failed")
            length = response.headers.get("Content-Length")
            if length is not None:
                try:
                    if int(length) > max_bytes:
                        raise FileTooLargeError("File exceeds size limit")
                except ValueError:
                    raise FileUnreadableError("Invalid file size") from None
            content = bytearray()
            async for chunk in response.aiter_bytes():
                content.extend(chunk)
                if len(content) > max_bytes:
                    raise FileTooLargeError("File exceeds size limit")
            return bytes(content)
