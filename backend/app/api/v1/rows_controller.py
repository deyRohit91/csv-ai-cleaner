from typing import Literal

from fastapi import APIRouter, Depends, Query

from app.core.dependencies import get_row_view_service
from app.schemas.rows import RowsPage
from app.services.row_view_service import RowViewService

router = APIRouter(prefix="/datasets/{dataset_id}", tags=["rows"])


@router.get("/rows", response_model=RowsPage)
def get_rows(
    dataset_id: str,
    source: Literal["raw", "after"] = "after",
    row_filter: Literal["all", "issues", "missing", "duplicates", "spaces"] = Query("all", alias="filter"),
    column: str | None = None,
    search: str | None = Query(default=None, max_length=200),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=500),
    service: RowViewService = Depends(get_row_view_service),
):
    return service.page(dataset_id, source, offset, limit, row_filter, column, search)