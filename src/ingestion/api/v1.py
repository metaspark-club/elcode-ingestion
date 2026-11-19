from fastapi import APIRouter, Depends

from ingestion.api.auth import require_service_secret

router = APIRouter(prefix="/v1", dependencies=[Depends(require_service_secret)])
