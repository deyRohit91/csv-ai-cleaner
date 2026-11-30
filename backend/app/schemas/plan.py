from typing import Any

from pydantic import BaseModel, Field

from app.domain.enums import StepType


class Step(BaseModel):
    id: str
    type: StepType
    params: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True
    reason: str | None = None


class CleaningPlan(BaseModel):
    version: int = 1
    steps: list[Step] = Field(default_factory=list)


class PlanVersionInfo(BaseModel):
    version: int
    created_at: str
    note: str = ""
    step_count: int