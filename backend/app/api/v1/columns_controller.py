from fastapi import APIRouter, Depends

from app.core.dependencies import get_column_service
from app.schemas.columns import AppendRequest, ColumnSuggestions
from app.schemas.plan import CleaningPlan
from app.services.column_service import ColumnService

router = APIRouter(prefix="/datasets/{dataset_id}/columns", tags=["columns"])


@router.post("/suggest", response_model=ColumnSuggestions)
def suggest_columns(dataset_id: str, service: ColumnService = Depends(get_column_service)):
    return service.suggest(dataset_id)


@router.post("/add", response_model=CleaningPlan)
def add_columns(dataset_id: str, body: AppendRequest, service: ColumnService = Depends(get_column_service)):
    return service.append(dataset_id, body)