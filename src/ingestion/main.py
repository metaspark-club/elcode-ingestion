import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from ingestion.api.errors import http_error, internal_error, invalid_request
from ingestion.api.health import router as health_router
from ingestion.api.limits import RequestSizeLimit
from ingestion.api.v1 import router as v1_router
from ingestion.contracts.envelope import INGESTION_OPERATION_TYPES
from ingestion.observability.logs import configure_logging
from ingestion.observability.metrics import Metrics
from ingestion.operations.db import build_engine, create_schema
from ingestion.operations.memory_store import InMemoryOperationStore
from ingestion.operations.postgres_store import PostgresOperationStore
from ingestion.operations.registry import OperationRegistry
from ingestion.operations.store import OperationStore
from ingestion.operations.worker import OperationWorker
from ingestion.settings import Settings, get_settings
from ingestion.wiring import build_default_registry


def create_app(
    settings: Settings | None = None,
    store: OperationStore | None = None,
    registry: OperationRegistry | None = None,
    start_worker: bool = True,
) -> FastAPI:
    app_settings = settings if settings is not None else get_settings()
    configure_logging(app_settings.log_level)
    metrics = Metrics()
    engine = None
    operation_store: OperationStore
    if store is not None:
        operation_store = store
    elif app_settings.store_backend == "postgres":
        engine = build_engine(app_settings)
        operation_store = PostgresOperationStore(engine)
    else:
        operation_store = InMemoryOperationStore()
    operation_registry = (
        registry
        if registry is not None
        else build_default_registry(app_settings) or OperationRegistry()
    )

    missing = INGESTION_OPERATION_TYPES - operation_registry.types()
    if missing:
        logging.getLogger("ingestion").warning(
            "operations not available (model or embedding endpoint not configured): %s",
            ", ".join(sorted(m.value for m in missing)),
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            if engine is not None:
                await create_schema(engine)
            if not start_worker:
                yield
                return
            task = asyncio.create_task(
                OperationWorker(
                    operation_store,
                    operation_registry,
                    metrics,
                    heartbeat_seconds=app_settings.operation_stale_seconds / 3,
                ).run_forever(
                    stale_seconds=app_settings.operation_stale_seconds,
                    max_attempts=app_settings.operation_max_attempts,
                    recovery_interval=app_settings.worker_recovery_interval_seconds,
                )
            )
            try:
                yield
            finally:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
        finally:
            if engine is not None:
                await engine.dispose()

    app = FastAPI(lifespan=lifespan)
    app.add_exception_handler(RequestValidationError, invalid_request)
    app.add_exception_handler(HTTPException, http_error)
    app.add_exception_handler(Exception, internal_error)
    app.add_middleware(RequestSizeLimit, max_request_bytes=app_settings.max_request_bytes)
    app.state.settings = app_settings
    app.state.metrics = metrics
    app.state.store = operation_store
    app.state.registry = operation_registry
    app.include_router(health_router)
    app.include_router(v1_router)
    return app


app = create_app()
