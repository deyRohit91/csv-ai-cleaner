from fastapi import APIRouter, BackgroundTasks, Depends

from app.core.dependencies import get_cleaning_service
from app.core.dependencies import get_run_service
from app.schemas.report import RunResult, RunStatus
from app.services.cleaning_service import CleaningService
from app.services.run_service import RunService

router = APIRouter(prefix="/datasets/{dataset_id}", tags=["runs"])


@router.get("/preview", response_model=RunResult)
def preview(dataset_id: str, service: CleaningService = Depends(get_cleaning_service)):
    return service.preview(dataset_id)


@router.post("/apply", response_model=RunResult)
def apply_plan(dataset_id: str, service: RunService = Depends(get_run_service)):
    return service.apply_sync(dataset_id)


@router.post("/runs", response_model=RunStatus, status_code=202)
def submit_run(
    dataset_id: str,
    background_tasks: BackgroundTasks,
    service: RunService = Depends(get_run_service),
):
    run = service.submit(dataset_id)
    background_tasks.add_task(service.execute, dataset_id, run.id)
    return run


@router.get("/runs/active", response_model=RunStatus | None)
def active_run(dataset_id: str, service: RunService = Depends(get_run_service)):
    return service.active(dataset_id)


@router.get("/runs/{run_id}", response_model=RunStatus)
def run_status(dataset_id: str, run_id: str, service: RunService = Depends(get_run_service)):
    return service.status(dataset_id, run_id)