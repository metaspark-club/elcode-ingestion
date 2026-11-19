from fastapi import APIRouter, Depends

from ingestion.api.auth import require_service_secret
from ingestion.api.operations import router as operations_router

router = APIRouter(prefix="/v1", dependencies=[Depends(require_service_secret)])
router.include_router(operations_router)
