"""Shared error bodies for the operation HTTP surface."""

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from ingestion.contracts.envelope import ErrorCode, operation_error


def error_response(status: int, code: ErrorCode, message: str) -> JSONResponse:
    error = operation_error(code, message)
    return JSONResponse(
        status_code=status, content=error.model_dump(mode="json", exclude_none=True)
    )


async def invalid_request(request: Request, exc: Exception) -> JSONResponse:
    return error_response(400, ErrorCode.INVALID_REQUEST, "request does not match the contract")


async def http_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HTTPException)
    code = {
        401: ErrorCode.UNAUTHORIZED,
        404: ErrorCode.NOT_FOUND,
        500: ErrorCode.INTERNAL,
        503: ErrorCode.UNAVAILABLE,
    }.get(exc.status_code, ErrorCode.INVALID_REQUEST)
    response = error_response(exc.status_code, code, code.value.replace("_", " "))
    if exc.headers:
        response.headers.update(exc.headers)
    return response


async def internal_error(request: Request, exc: Exception) -> JSONResponse:
    return error_response(500, ErrorCode.INTERNAL, "internal error")
