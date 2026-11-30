from fastapi import APIRouter, Depends

from app.core.dependencies import get_finding_service
from app.schemas.findings import FindingsResponse
from app.services.finding_service import FindingService

router = APIRouter(prefix="/datasets/{dataset_id}", tags=["findings"])


@router.get("/findings", response_model=FindingsResponse)
def list_findings(dataset_id: str, service: FindingService = Depends(get_finding_service)):
    return service.list(dataset_id)
