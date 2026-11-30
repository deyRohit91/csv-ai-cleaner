from typing import Any, Literal

from pydantic import BaseModel, Field

from app.domain.enums import StepType


class FindingAction(BaseModel):
    type: StepType
    params: dict[str, Any] = Field(default_factory=dict)
    reason: str


class Finding(BaseModel):
    id: str
    code: str
    title: str
    severity: Literal["high", "medium", "low"]
    description: str
    column: str | None = None
    affected_rows: int = 0
    affected_columns: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)
    suggested_step: FindingAction | None = None
    in_plan: bool = False


class FindingsResponse(BaseModel):
    total: int
    findings: list[Finding] = Field(default_factory=list)
