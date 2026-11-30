from fastapi import APIRouter, Depends

from app.core.dependencies import get_ai_planner_service, get_plan_service
from app.schemas.ai import AIPlanResult
from app.schemas.plan import CleaningPlan, PlanVersionInfo
from app.services.ai_planner_service import AIPlannerService
from app.services.plan_service import PlanService
from fastapi import APIRouter, Depends, Query

router = APIRouter(prefix="/datasets/{dataset_id}/plan", tags=["plan"])


@router.get("", response_model=CleaningPlan)
def get_plan(dataset_id: str, service: PlanService = Depends(get_plan_service)):
    return service.get(dataset_id)


@router.put("", response_model=CleaningPlan)
def update_plan(
    dataset_id: str,
    plan: CleaningPlan,
    note: str = Query("Manual edit", max_length=120),
    service: PlanService = Depends(get_plan_service),
):
    return service.save(dataset_id, plan, note=note.strip() or "Manual edit")


@router.post("/regenerate", response_model=CleaningPlan)
def regenerate_plan(dataset_id: str, service: PlanService = Depends(get_plan_service)):
    return service.regenerate(dataset_id)


@router.post("/ai", response_model=AIPlanResult)
def build_ai_plan(dataset_id: str, service: AIPlannerService = Depends(get_ai_planner_service)):
    return service.build(dataset_id)


@router.get("/versions", response_model=list[PlanVersionInfo])
def plan_versions(dataset_id: str, service: PlanService = Depends(get_plan_service)):
    return service.versions(dataset_id)


@router.get("/versions/{version}", response_model=CleaningPlan)
def get_plan_version(dataset_id: str, version: int, service: PlanService = Depends(get_plan_service)):
    return service.get_version(dataset_id, version)


@router.post("/restore/{version}", response_model=CleaningPlan)
def restore_plan_version(dataset_id: str, version: int, service: PlanService = Depends(get_plan_service)):
    return service.restore(dataset_id, version)