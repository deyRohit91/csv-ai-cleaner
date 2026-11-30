from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.domain.enums import StepType


class AssessmentIssue(BaseModel):
    code: str
    severity: Literal["minor", "major"]
    title: str
    description: str
    affected_rows: int = 0
    affected_columns: list[str] = Field(default_factory=list)
    convertible_rows: int | None = None
    unconvertible_rows: int | None = None
    unconvertible_examples: list[str] = Field(default_factory=list)


class DatasetAssessment(BaseModel):
    verdict: Literal["clean", "minor", "needs_cleaning"]
    summary: str
    issues: list[AssessmentIssue]


class ColumnProfile(BaseModel):
    name: str
    inferred_type: str
    type_confidence: float
    null_count: int
    null_pct: float
    unique_count: int
    sample_values: list[str]


class DatasetProfile(BaseModel):
    rows: int
    columns: int
    duplicate_rows: int
    duplicate_columns: list[list[str]]
    column_profiles: list[ColumnProfile]


class QualityScore(BaseModel):
    score: float
    completeness: float
    uniqueness: float
    validity: float
    consistency: float
    usability: float


class DatasetOut(BaseModel):
    id: str
    filename: str
    encoding: str
    delimiter: str
    row_count: int
    col_count: int
    status: str
    quality_before: QualityScore | None = None
    quality_after: QualityScore | None = None
    assessment: DatasetAssessment | None = None
    row_count_clean: int | None = None
    col_count_clean: int | None = None
    bronze_table_version: int | None = None
    silver_table_version: int | None = None
    created_at: str
    updated_at: str


class DatasetDetail(DatasetOut):
    profile: DatasetProfile


class DataPage(BaseModel):
    columns: list[str]
    rows: list[dict[str, Any]]
    total_rows: int
    source: str


class DataInspectionRequest(BaseModel):
    expression: str = Field(min_length=1, max_length=500)
    source: Literal["raw", "after"] = "after"

    @field_validator("expression")
    @classmethod
    def strip_expression(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Expression must not be blank")
        return value


class DataInspectionResult(BaseModel):
    output: str
    truncated: bool


class ManualEditRequest(BaseModel):
    expression: str = Field(min_length=1, max_length=1500)

    @field_validator("expression")
    @classmethod
    def strip_expression(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Expression must not be blank")
        return value


class ManualEditStep(BaseModel):
    type: StepType
    params: dict[str, Any]
    reason: str


class ManualEditResponse(BaseModel):
    steps: list[ManualEditStep]