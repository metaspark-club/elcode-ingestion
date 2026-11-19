"""Authenticated process-local metrics."""

from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/metrics")
def get_metrics(request: Request) -> dict[str, object]:
    return dict(request.app.state.metrics.snapshot())
