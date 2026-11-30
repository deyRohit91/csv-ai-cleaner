import pandas as pd

from app.core.config import settings
from app.exceptions.domain_errors import DatasetNotFound, InvalidPlan, PlanNotFound
from app.repositories.contracts import DatasetFileStorage
from app.repositories.metadata_repository import MetadataRepository
from app.schemas.dataset import DatasetProfile
from app.schemas.plan import CleaningPlan
from app.services.plan_validator import PlanValidator
from app.services.planning_service import PlanningService


class PlanService:
    def __init__(self, files: DatasetFileStorage[pd.DataFrame], meta: MetadataRepository,
                 planner: PlanningService) -> None:
        self.files = files
        self.meta = meta
        self.planner = planner

    def _record(self, dataset_id: str) -> dict:
        record = self.meta.get_dataset(dataset_id)
        if record is None:
            raise DatasetNotFound()
        return record

    def get(self, dataset_id: str) -> CleaningPlan:
        self._record(dataset_id)
        stored = self.meta.get_plan(dataset_id)
        if stored is None:
            raise PlanNotFound()
        return CleaningPlan.model_validate(stored)

    def versions(self, dataset_id: str) -> list[dict]:
        self._record(dataset_id)
        return self.meta.list_plan_versions(dataset_id)

    def get_version(self, dataset_id: str, version: int) -> CleaningPlan:
        self._record(dataset_id)
        stored = self.meta.get_plan(dataset_id, version)
        if stored is None:
            raise PlanNotFound(f"Plan version {version} does not exist")
        return CleaningPlan.model_validate(stored)

    def save(self, dataset_id: str, plan: CleaningPlan, note: str = "") -> CleaningPlan:
        record = self._record(dataset_id)
        ids = [step.id for step in plan.steps]
        if len(ids) != len(set(ids)) or any(not i for i in ids):
            raise InvalidPlan("Every step needs a unique, non-empty id")
        profile = DatasetProfile.model_validate(record["profile"])
        PlanValidator(profile).validate_plan(plan.steps)
        stored = self.meta.save_plan(dataset_id, plan.model_dump(mode="json"), note=note)
        return CleaningPlan.model_validate(stored)

    def restore(self, dataset_id: str, version: int) -> CleaningPlan:
        """Undo and redo: copy an old version as a new one. History is never rewritten."""
        old = self.get_version(dataset_id, version)
        return self.save(dataset_id, old, note=f"Restored version {version}")

    def regenerate(self, dataset_id: str) -> CleaningPlan:
        record = self._record(dataset_id)
        df = self.files.read_csv(dataset_id, record["encoding"], record["delimiter"],
                                 nrows=settings.preview_sample_rows)
        profile = DatasetProfile.model_validate(record["profile"])
        return self.save(dataset_id, self.planner.build_plan(df, profile), note="Rule-based plan")