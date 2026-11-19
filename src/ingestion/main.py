import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI

from ingestion.api.health import router as health_router
from ingestion.api.v1 import router as v1_router
from ingestion.operations.memory_store import InMemoryOperationStore
from ingestion.operations.registry import OperationRegistry
from ingestion.operations.store import OperationStore
from ingestion.operations.worker import OperationWorker
from ingestion.settings import Settings, get_settings


def create_app(
    settings: Settings | None = None,
    store: OperationStore | None = None,
    registry: OperationRegistry | None = None,
    start_worker: bool = True,
) -> FastAPI:
    operation_store = store if store is not None else InMemoryOperationStore()
    operation_registry = registry if registry is not None else OperationRegistry()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if not start_worker:
            yield
            return
        task = asyncio.create_task(
            OperationWorker(operation_store, operation_registry).run_forever()
        )
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    app = FastAPI(lifespan=lifespan)
    app.state.settings = settings if settings is not None else get_settings()
    app.state.store = operation_store
    app.state.registry = operation_registry
    app.include_router(health_router)
    app.include_router(v1_router)
    return app


app = create_app()
