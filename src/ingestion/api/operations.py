"""Operation submission, status, result and cancellation endpoints."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from ingestion.contracts.envelope import (
    ErrorCode,
    OperationError,
    OperationRequest,
    OperationResult,
    OperationState,
    OperationStatus,
    SubmitResponse,
)
from ingestion.operations.registry import OperationRegistry
from ingestion.operations.store import OperationRecord, OperationStore, RequestIdConflictError

router = APIRouter()


def _error(status_code: int, code: ErrorCode, message: str) -> JSONResponse:
    error = OperationError(code=code, retryable=False, message=message)
    return JSONResponse(status_code=status_code, content={"error": error.model_dump(mode="json")})


def _state(record: OperationRecord) -> OperationState:
    return OperationState(
        operation_id=record.operation_id,
        request_id=record.request.request_id,
        operation_type=record.request.operation_type,
        snapshot_id=record.request.snapshot_id,
        input_hash=record.request.input_hash,
        status=record.status,
        cancel_requested=record.cancel_requested,
        error=record.error,
    )


@router.post("/operations", response_model=SubmitResponse, status_code=202)
async def submit_operation(body: OperationRequest, request: Request) -> JSONResponse:
    registry: OperationRegistry = request.app.state.registry
    store: OperationStore = request.app.state.store
    if registry.get(body.operation_type) is None:
        return _error(400, ErrorCode.UNKNOWN_OPERATION, "unknown operation")
    try:
        record, created = await store.create(body)
    except RequestIdConflictError:
        return _error(409, ErrorCode.REQUEST_ID_CONFLICT, "request id conflict")
    response = SubmitResponse(operation_id=record.operation_id, status=record.status)
    return JSONResponse(
        status_code=202 if created else 200, content=response.model_dump(mode="json")
    )


@router.get("/operations/{operation_id}", response_model=OperationState)
async def get_operation(operation_id: str, request: Request) -> OperationState | JSONResponse:
    store: OperationStore = request.app.state.store
    record = await store.get(operation_id)
    if record is None:
        return _error(404, ErrorCode.INVALID_INPUT, "unknown operation id")
    return _state(record)


@router.get("/operations/{operation_id}/result", response_model=OperationResult)
async def get_result(operation_id: str, request: Request) -> OperationResult | JSONResponse:
    store: OperationStore = request.app.state.store
    record = await store.get(operation_id)
    if record is None:
        return _error(404, ErrorCode.INVALID_INPUT, "unknown operation id")
    if record.status != OperationStatus.SUCCEEDED or record.result is None:
        return _error(409, ErrorCode.INVALID_INPUT, "result not ready")
    return record.result


@router.post("/operations/{operation_id}/cancel", response_model=OperationState)
async def cancel_operation(operation_id: str, request: Request) -> OperationState | JSONResponse:
    store: OperationStore = request.app.state.store
    record = await store.request_cancel(operation_id)
    if record is None:
        return _error(404, ErrorCode.INVALID_INPUT, "unknown operation id")
    return _state(record)
