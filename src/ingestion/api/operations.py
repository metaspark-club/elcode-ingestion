"""Operation submission, status, result and cancellation endpoints."""

from typing import Any

from elcode_contracts.models import OperationId, OperationStatus, OperationSubmission
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from ingestion.api.errors import error_response
from ingestion.contracts.envelope import (
    SCHEMA_VERSION,
    ErrorCode,
    OperationError,
    OperationRequest,
    OperationResult,
    OperationState,
)
from ingestion.operations.guards import validate_pins
from ingestion.operations.registry import OperationRegistry
from ingestion.operations.store import OperationRecord, OperationStore, RequestIdConflictError

router = APIRouter()
_AUTH_ERROR = {"model": OperationError}
_LOOKUP_ERRORS: dict[int | str, dict[str, Any]] = {
    401: _AUTH_ERROR,
    404: {"model": OperationError},
    "4XX": {"model": OperationError},
}


def _status(record: OperationRecord) -> OperationStatus:
    body: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "operation_id": record.operation_id,
        "request_id": record.request.request_id.root,
        "state": record.status,
    }
    if record.status == OperationState.failed:
        body["error"] = record.error
        body["stage"] = record.stage
    elif record.status == OperationState.running:
        body["stage"] = record.stage
        body["progress_percent"] = record.progress_percent
    return OperationStatus.model_validate(body)


@router.post(
    "/operations",
    response_model=OperationSubmission,
    status_code=202,
    responses={
        200: {"model": OperationSubmission},
        400: {"model": OperationError},
        401: _AUTH_ERROR,
        409: {"model": OperationError},
        413: {"model": OperationError},
        "4XX": {"model": OperationError},
    },
)
async def submit_operation(body: OperationRequest, request: Request) -> JSONResponse:
    registry: OperationRegistry = request.app.state.registry
    store: OperationStore = request.app.state.store
    if registry.get(body.operation_type) is None:
        return error_response(400, ErrorCode.INVALID_REQUEST, "unknown or unavailable operation")
    problem = registry.input_error(body)
    if problem is None:
        problem = validate_pins(body)
    if problem is not None:
        return error_response(400, ErrorCode.INVALID_REQUEST, problem)
    try:
        record, created = await store.create(body)
    except RequestIdConflictError:
        return error_response(409, ErrorCode.REQUEST_CONFLICT, "request id conflict")
    response = OperationSubmission(
        schema_version=SCHEMA_VERSION,
        operation_id=OperationId(record.operation_id),
        request_id=record.request.request_id,
        state=record.status,
        created=created,
    )
    return JSONResponse(
        status_code=202 if created else 200, content=response.model_dump(mode="json")
    )


@router.get(
    "/operations/{operation_id}",
    response_model=OperationStatus,
    response_model_exclude_none=True,
    responses=_LOOKUP_ERRORS,
)
async def get_operation(operation_id: str, request: Request) -> OperationStatus | JSONResponse:
    store: OperationStore = request.app.state.store
    record = await store.get(operation_id)
    if record is None:
        return error_response(404, ErrorCode.NOT_FOUND, "unknown operation id")
    return _status(record)


@router.get(
    "/operations/{operation_id}/result",
    response_model=OperationResult,
    responses={**_LOOKUP_ERRORS, 202: {"model": OperationStatus}, 409: {"model": OperationStatus}},
)
async def get_result(operation_id: str, request: Request) -> OperationResult | JSONResponse:
    store: OperationStore = request.app.state.store
    record = await store.get(operation_id)
    if record is None:
        return error_response(404, ErrorCode.NOT_FOUND, "unknown operation id")
    if record.status == OperationState.succeeded and record.result is not None:
        return JSONResponse(content=record.result.model_dump(mode="json", exclude_unset=True))
    return JSONResponse(
        status_code=202
        if record.status in {OperationState.queued, OperationState.running}
        else 409,
        content=_status(record).model_dump(mode="json", exclude_none=True),
    )


@router.post(
    "/operations/{operation_id}/cancel",
    response_model=OperationStatus,
    response_model_exclude_none=True,
    responses=_LOOKUP_ERRORS,
)
async def cancel_operation(operation_id: str, request: Request) -> OperationStatus | JSONResponse:
    store: OperationStore = request.app.state.store
    record = await store.request_cancel(operation_id)
    if record is None:
        return error_response(404, ErrorCode.NOT_FOUND, "unknown operation id")
    return _status(record)
