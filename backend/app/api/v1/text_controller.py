from typing import Literal

from fastapi import APIRouter, Depends, Query

from app.core.dependencies import get_text_service
from app.schemas.text import TextColumnInfo, TextSummary
from app.services.text_analytics_service import TextAnalyticsService

router = APIRouter(prefix="/datasets/{dataset_id}/text", tags=["text"])


@router.get("/columns", response_model=list[TextColumnInfo])
def text_columns(
    dataset_id: str,
    source: Literal["raw", "after"] = "after",
    service: TextAnalyticsService = Depends(get_text_service),
):
    return service.columns(dataset_id, source)


@router.get("/summary", response_model=TextSummary)
def text_summary(
    dataset_id: str,
    column: str = Query(..., max_length=200),
    source: Literal["raw", "after"] = "after",
    service: TextAnalyticsService = Depends(get_text_service),
):
    return service.summary(dataset_id, column, source)