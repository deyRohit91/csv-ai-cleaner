import uuid
from pathlib import Path
from typing import BinaryIO

import pandas as pd

from app.core.config import settings
from app.domain.enums import DatasetStatus
from app.engines.base import BaseEngine
from app.exceptions.data_errors import EmptyFileError, EncodingError, InvalidFileType
from app.exceptions.domain_errors import (
    ActiveRunExists,
    CleaningStepFailed,
    DatasetNotCleaned,
    DatasetNotFound,
    InvalidManualEdit,
    InvalidPlan,
)
from app.repositories.contracts import DatasetFileStorage
from app.repositories.metadata_repository import MetadataRepository
from app.repositories.contracts import DatasetTableStorage
from app.schemas.dataset import (
    DataInspectionResult,
    DataPage,
    DatasetDetail,
    DatasetOut,
    DatasetProfile,
    ManualEditResponse,
)
from app.schemas.plan import CleaningPlan, Step
from app.services.assessment_service import AssessmentService
from app.services.plan_validator import PlanValidator
from app.services.planning_service import PlanningService
from app.services.profiling_service import ProfilingService
from app.services.quality_service import QualityService
from app.utils.dataframe import df_to_records
from app.utils.data_inspection import inspect_dataframe
from app.utils.manual_edits import compile_manual_edit
from app.utils.encoding import detect_delimiter, detect_encoding_file

ALLOWED_EXTENSIONS = {".csv", ".tsv", ".txt"}


class DatasetService:
    def __init__(self, files: DatasetFileStorage[pd.DataFrame], meta: MetadataRepository,
                 profiling: ProfilingService,
                 quality: QualityService, assessment: AssessmentService, planner: PlanningService,
                 tables: DatasetTableStorage[pd.DataFrame],
                 engine: BaseEngine[pd.DataFrame]) -> None:
        self.files = files
        self.meta = meta
        self.profiling = profiling
        self.quality = quality
        self.assessment = assessment
        self.planner = planner
        self.tables = tables
        self.engine = engine

    def _require(self, dataset_id: str) -> dict:
        record = self.meta.get_dataset(dataset_id)
        if record is None:
            raise DatasetNotFound()
        return record

    def upload(self, filename: str, fileobj: BinaryIO) -> DatasetDetail:
        if Path(filename).suffix.lower() not in ALLOWED_EXTENSIONS:
            raise InvalidFileType()
        dataset_id = uuid.uuid4().hex[:12]
        try:
            self.files.save_raw(dataset_id, fileobj, settings.max_upload_mb * 1024 * 1024)
            head = self.files.read_head(dataset_id)
            if not head.strip():
                raise EmptyFileError()
            encoding = detect_encoding_file(self.files.raw_path(dataset_id))
            try:
                delimiter = detect_delimiter(head.decode(encoding, errors="replace"))
            except LookupError as exc:
                raise EncodingError(str(exc)) from exc
            df = self.files.read_csv(dataset_id, encoding, delimiter)
            if df.shape[0] == 0 or df.shape[1] == 0:
                raise EmptyFileError()

            profile = self.profiling.profile(df)
            quality = self.quality.score(df)
            assessment = self.assessment.assess(df, profile)
            plan = (
                self.planner.build_plan(df, profile)
                if assessment.verdict != "clean"
                else CleaningPlan()
            )
            PlanValidator(profile).validate_plan(plan.steps)
            bronze_table_version = self.tables.write_bronze(dataset_id, df)

            self.meta.create_dataset({
                "id": dataset_id,
                "filename": filename,
                "encoding": encoding,
                "delimiter": delimiter,
                "row_count": int(df.shape[0]),
                "col_count": int(df.shape[1]),
                "status": DatasetStatus.uploaded.value,
                "profile": profile.model_dump(),
                "quality_before": quality.model_dump(),
                "assessment": assessment.model_dump(mode="json"),
                "bronze_table_version": bronze_table_version,
            })
            self.meta.save_plan(dataset_id, plan.model_dump(mode="json"))
        except Exception:
            self.files.delete_dataset(dataset_id)
            self.meta.delete_dataset(dataset_id)
            raise
        return self.get_detail(dataset_id)

    def list(self) -> list[DatasetOut]:
        return [DatasetOut.model_validate(r) for r in self.meta.list_datasets()]

    def get_detail(self, dataset_id: str) -> DatasetDetail:
        record = self._require(dataset_id)
        if record.get("assessment") is None:
            raw = self.files.read_csv(dataset_id, record["encoding"], record["delimiter"])
            profile = DatasetProfile.model_validate(record["profile"])
            assessment = self.assessment.assess(raw, profile)
            assessment_data = assessment.model_dump(mode="json")
            self.meta.update_dataset(dataset_id, assessment=assessment_data)
            record["assessment"] = assessment_data
        return DatasetDetail.model_validate(record)

    def delete(self, dataset_id: str) -> None:
        self._require(dataset_id)
        if self.meta.has_active_run(dataset_id):
            raise ActiveRunExists()
        self.files.delete_dataset(dataset_id)
        self.meta.delete_dataset(dataset_id)

    def get_data(self, dataset_id: str, source: str, offset: int, limit: int) -> DataPage:
        record = self._require(dataset_id)
        offset, limit = max(0, offset), max(1, min(limit, 500))
        if source == "clean":
            df = self.files.read_clean(dataset_id, nrows=offset + limit)
            total = record.get("row_count_clean") or 0
        else:
            df = self.files.read_csv(dataset_id, record["encoding"], record["delimiter"], nrows=offset + limit)
            total = record["row_count"]
        page = df.iloc[offset: offset + limit]
        return DataPage(columns=[str(c) for c in page.columns], rows=df_to_records(page, limit),
                        total_rows=total, source=source)

    def inspect(
        self, dataset_id: str, expression: str, source: str = "after"
    ) -> DataInspectionResult:
        record = self._require(dataset_id)
        dataframe = self.files.read_csv(dataset_id, record["encoding"], record["delimiter"])
        if source == "after":
            stored = self.meta.get_plan(dataset_id)
            if stored is not None:
                plan = CleaningPlan.model_validate(stored)
                PlanValidator(DatasetProfile.model_validate(record["profile"])).validate_plan(plan.steps)
                result = self.engine.run(dataframe, plan)
                failed = [entry for entry in result.change_log if entry.status == "failed"]
                if failed:
                    raise CleaningStepFailed(
                        details={
                            "steps": [
                                {"step_id": entry.step_id, "type": entry.type, "note": entry.note}
                                for entry in failed
                            ]
                        }
                    )
                dataframe = result.df
        output, truncated = inspect_dataframe(dataframe, expression)
        return DataInspectionResult(output=output, truncated=truncated)

    def manual_edit(self, dataset_id: str, expression: str) -> ManualEditResponse:
        record = self._require(dataset_id)
        edits = compile_manual_edit(expression)
        stored_plan = self.meta.get_plan(dataset_id)
        plan = CleaningPlan.model_validate(stored_plan or {})
        validation_steps = [
            Step(
                id=f"manual-{uuid.uuid4().hex}",
                type=edit.type,
                params=edit.params,
                reason=edit.reason,
            )
            for edit in edits
        ]
        try:
            PlanValidator(DatasetProfile.model_validate(record["profile"])).validate_plan(
                [*plan.steps, *validation_steps]
            )
        except InvalidPlan as exc:
            raise InvalidManualEdit(f"This edit cannot be added to the current plan: {exc.message}") from exc
        return ManualEditResponse(steps=edits)

    def download_info(self, dataset_id: str) -> tuple[Path, str]:
        record = self._require(dataset_id)
        path = self.files.clean_path(dataset_id)
        if not path.exists():
            raise DatasetNotCleaned()
        return path, f"{Path(record['filename']).stem}_clean.csv"

    def rejected_download_info(self, dataset_id: str) -> tuple[Path, str]:
        record = self._require(dataset_id)
        path = self.files.rejected_path(dataset_id)
        if not path.exists():
            raise DatasetNotCleaned("No rejected rows are available for this dataset.")
        return path, f"{Path(record['filename']).stem}_rejected.csv"