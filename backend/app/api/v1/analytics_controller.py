from fastapi import APIRouter, Depends

from app.core.dependencies import get_gold_analytics_service
from app.schemas.analytics import GoldAggregateRequest, GoldAggregateResult, GoldBuildResult
from app.services.gold_analytics_service import GoldAnalyticsService

router = APIRouter(prefix="/datasets/{dataset_id}/analytics", tags=["analytics"])


@router.get("", response_model=GoldBuildResult | None)
def gold_status(
    dataset_id: str, service: GoldAnalyticsService = Depends(get_gold_analytics_service)
):
    return service.status(dataset_id)


@router.post("/build", response_model=GoldBuildResult)
def build_gold(
    dataset_id: str, service: GoldAnalyticsService = Depends(get_gold_analytics_service)
):
    return service.build(dataset_id)


@router.post("/query", response_model=GoldAggregateResult)
def query_gold(
    dataset_id: str,
    request: GoldAggregateRequest,
    service: GoldAnalyticsService = Depends(get_gold_analytics_service),
):
    return service.aggregate(dataset_id, request)
