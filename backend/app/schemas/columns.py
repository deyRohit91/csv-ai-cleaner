from typing import Any

from pydantic import BaseModel, Field

from app.domain.enums import StepType


class ColumnSuggestion(BaseModel):
    key: str
    type: StepType
    params: dict[str, Any]
    reason: str
    new_columns: list[str]


class ColumnSuggestions(BaseModel):
    summary: str
    suggestions: list[ColumnSuggestion] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class AppendStep(BaseModel):
    type: StepType
    params: dict[str, Any] = Field(default_factory=dict)
    reason: str | None = None


class AppendRequest(BaseModel):
    steps: list[AppendStep] = Field(min_length=1, max_length=12)
    note: str | None = Field(default=None, max_length=120)