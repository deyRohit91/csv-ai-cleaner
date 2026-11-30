import pandas as pd

from app.core.config import settings
from app.engines.base import BaseEngine
from app.exceptions.domain_errors import (
    ActiveRunExists, CleaningStepFailed, DatasetNotFound, PlanNotFound,
)
from app.repositories.contracts import DatasetFileStorage
from app.repositories.contracts import DatasetTableStorage
from app.repositories.metadata_repository import MetadataRepository
from app.schemas.dataset import DataPage, DatasetProfile, QualityScore
from app.schemas.plan import CleaningPlan
from app.schemas.report import ChangeEntry, RunResult
from app.services.plan_validator import PlanValidator
from app.services.quality_service import QualityService
from app.utils.dataframe import df_to_records


class CleaningService:
    def __init__(self, files: DatasetFileStorage[pd.DataFrame], meta: MetadataRepository,
                 engine: BaseEngine[pd.DataFrame],
                 quality: QualityService, tables: DatasetTableStorage[pd.DataFrame]) -> None:
        self.files = files
        self.meta = meta
        self.engine = engine
        self.quality = quality
        self.tables = tables

    def _record(self, dataset_id: str) -> dict:
        record = self.meta.get_dataset(dataset_id)
        if record is None:
            raise DatasetNotFound()
        return record

    def _plan(self, dataset_id: str) -> CleaningPlan:
        record = self._record(dataset_id)
        stored = self.meta.get_plan(dataset_id)
        if stored is None:
            raise PlanNotFound()
        plan = CleaningPlan.model_validate(stored)
        PlanValidator(DatasetProfile.model_validate(record["profile"])).validate_plan(plan.steps)
        return plan

    def preview(self, dataset_id: str) -> RunResult:
        """Run the plan on a sample. Nothing is saved."""
        record = self._record(dataset_id)
        plan = self._plan(dataset_id)
        raw = self.files.read_csv(dataset_id, record["encoding"], record["delimiter"],
                                  nrows=settings.preview_sample_rows)
        run = self.engine.run(raw, plan)
        cleaned, log = run.df, run.change_log
        return self._result(
            record, plan, raw, cleaned, log, applied=False, sampled=record["row_count"] > len(raw),
            q_before=self.quality.score(raw), q_after=self.quality.score(cleaned),
            rejected_count=len(run.rejected_rows),
        )

    def apply(self, dataset_id: str, plan_snapshot: CleaningPlan | None = None,
              run_id: str | None = None) -> RunResult:
        """Run the plan on the full file and save the cleaned result."""
        record = self._record(dataset_id)
        if self.meta.has_active_run(dataset_id, exclude_run_id=run_id):
            raise ActiveRunExists()
        plan = plan_snapshot or self._plan(dataset_id)
        PlanValidator(DatasetProfile.model_validate(record["profile"])).validate_plan(plan.steps)
        raw = self.files.read_csv(dataset_id, record["encoding"], record["delimiter"])
        run = self.engine.run(raw, plan)
        cleaned, log = run.df, run.change_log
        failed = [entry for entry in log if entry.status == "failed"]
        if failed:
            raise CleaningStepFailed(
                details={
                    "steps": [
                        {"step_id": entry.step_id, "type": entry.type, "note": entry.note}
                        for entry in failed
                    ]
                }
            )
        silver_table_version = self.tables.write_silver(dataset_id, cleaned)
        self.files.save_clean(dataset_id, cleaned)
        if run.rejected_rows.empty:
            self.files.delete_rejected(dataset_id)
        else:
            self.files.save_rejected(dataset_id, run.rejected_rows)

        q_after = self.quality.score(cleaned)
        q_before = (QualityScore.model_validate(record["quality_before"])
                    if record.get("quality_before") else self.quality.score(raw))
        self.meta.update_dataset(
            dataset_id, status="cleaned", quality_after=q_after.model_dump(),
            row_count_clean=int(cleaned.shape[0]), col_count_clean=int(cleaned.shape[1]),
            silver_table_version=silver_table_version,
        )
        return self._result(record, plan, raw, cleaned, log, applied=True, sampled=False,
                            q_before=q_before, q_after=q_after,
                            rejected_count=len(run.rejected_rows),
                            silver_table_version=silver_table_version)

    @staticmethod
    def _result(record: dict, plan: CleaningPlan, raw: pd.DataFrame, cleaned: pd.DataFrame,
                log: list[ChangeEntry], applied: bool, sampled: bool,
                q_before: QualityScore, q_after: QualityScore, rejected_count: int = 0,
                silver_table_version: int | None = None) -> RunResult:
        limit = settings.preview_rows
        return RunResult(
            dataset_id=record["id"], applied=applied, sampled=sampled, plan_version=plan.version,
            rows_before=int(raw.shape[0]), rows_after=int(cleaned.shape[0]),
            columns_before=int(raw.shape[1]), columns_after=int(cleaned.shape[1]),
            quality_before=q_before, quality_after=q_after, change_log=log,
            rejected_count=rejected_count,
            silver_table_version=silver_table_version,
            before=DataPage(columns=[str(c) for c in raw.columns], rows=df_to_records(raw, limit),
                            total_rows=record["row_count"], source="raw"),
            after=DataPage(columns=[str(c) for c in cleaned.columns], rows=df_to_records(cleaned, limit),
                           total_rows=int(cleaned.shape[0]), source="clean" if applied else "preview"),
        )