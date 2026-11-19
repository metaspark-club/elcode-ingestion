from fastapi import FastAPI

from ingestion.api.health import router as health_router
from ingestion.api.v1 import router as v1_router
from ingestion.settings import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI()
    app.state.settings = settings if settings is not None else get_settings()
    app.include_router(health_router)
    app.include_router(v1_router)
    return app


app = create_app()
