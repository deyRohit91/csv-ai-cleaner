from typing import Literal

from pydantic import BaseModel

from app.schemas.dataset import DataPage, QualityScore


class ChangeEntry(BaseModel):
    step_id: str
    type: str
    status: str  # applied | skipped | disabled | failed
    rows_before: int
    rows_after: int
    cols_before: int
    cols_after: int
    cells_changed: int = 0
    note: str = ""


class RunResult(BaseModel):
    dataset_id: str
    applied: bool
    sampled: bool
    plan_version: int
    rows_before: int
    rows_after: int
    columns_before: int
    columns_after: int
    quality_before: QualityScore
    quality_after: QualityScore
    change_log: list[ChangeEntry]
    rejected_count: int = 0
    silver_table_version: int | None = None
    before: DataPage
    after: DataPage


class RunStatus(BaseModel):
    id: str
    dataset_id: str
    plan_version: int
    status: Literal["queued", "running", "succeeded", "failed"]
    result: RunResult | None = None
    error_code: str | None = None
    error_message: str | None = None
    created_at: str
    updated_at: str
    started_at: str | None = None
    completed_at: str | None = None