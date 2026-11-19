"""Reject oversized declared HTTP requests before receiving their bodies."""

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


class RequestSizeLimit:
    def __init__(self, app: ASGIApp, max_request_bytes: int) -> None:
        self.app = app
        self.max_request_bytes = max_request_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"] != "/healthz":
            for name, value in scope["headers"]:
                if (
                    name.lower() == b"content-length"
                    and value.isdigit()
                    and int(value) > self.max_request_bytes
                ):
                    response = JSONResponse(
                        status_code=413,
                        content={
                            "error": {
                                "code": "invalid_input",
                                "retryable": False,
                                "message": "request too large",
                            },
                        },
                    )
                    await response(scope, receive, send)
                    return
        await self.app(scope, receive, send)
