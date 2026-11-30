from datetime import date

from loguru import logger

from app.exceptions.base import AppException
from app.exceptions.domain_errors import DatasetNotFound
from app.repositories.metadata_repository import MetadataRepository
from app.schemas.plan import CleaningPlan
from app.schemas.report import RunResult, RunStatus
from app.services.cleaning_service import CleaningService


class RunService:
    def __init__(self, meta: MetadataRepository, cleaning: CleaningService) -> None:
        self.meta = meta
        self.cleaning = cleaning

    def submit(self, dataset_id: str) -> RunStatus:
        if self.meta.get_dataset(dataset_id) is None:
            raise DatasetNotFound()
        plan = self.cleaning._plan(dataset_id)
        snapshot = plan.model_dump(mode="json")
        as_of = date.today().isoformat()
        for step in snapshot["steps"]:
            params = step.get("params", {})
            if step.get("type") == "fill_nulls" and params.get("strategy") == "current_date":
                params["as_of"] = as_of
        record = self.meta.create_run(dataset_id, snapshot)
        return RunStatus.model_validate(record)

    def execute(self, dataset_id: str, run_id: str, *, raise_errors: bool = False) -> None:
        record = self.meta.get_run(dataset_id, run_id)
        self.meta.update_run(run_id, "running")
        try:
            result = self.cleaning.apply(
                dataset_id,
                plan_snapshot=CleaningPlan.model_validate(record["plan"]),
                run_id=run_id,
            )
        except AppException as exc:
            self.meta.update_run(
                run_id, "failed", error_code=exc.code, error_message=exc.message,
            )
            logger.warning(f"Cleaning run {run_id} failed: {exc.code}: {exc.message}")
            if raise_errors:
                raise
            return
        except Exception:
            logger.exception(f"Cleaning run {run_id} failed unexpectedly")
            self.meta.update_run(
                run_id,
                "failed",
                error_code="CLEANING_RUN_FAILED",
                error_message="The cleaning run failed. Check the backend logs for details.",
            )
            if raise_errors:
                raise
            return

        self.meta.update_run(run_id, "succeeded", result=result.model_dump(mode="json"))

    def apply_sync(self, dataset_id: str) -> RunResult:
        run = self.submit(dataset_id)
        self.execute(dataset_id, run.id, raise_errors=True)
        record = self.meta.get_run(dataset_id, run.id)
        if record["status"] != "succeeded" or record["result"] is None:
            raise RuntimeError("Synchronous cleaning run finished without a result")
        return RunResult.model_validate(record["result"])

    def status(self, dataset_id: str, run_id: str) -> RunStatus:
        return RunStatus.model_validate(self.meta.get_run(dataset_id, run_id))

    def active(self, dataset_id: str) -> RunStatus | None:
        if self.meta.get_dataset(dataset_id) is None:
            raise DatasetNotFound()
        record = self.meta.get_active_run(dataset_id)
        return RunStatus.model_validate(record) if record else None
