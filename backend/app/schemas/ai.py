from pydantic import BaseModel, Field

from app.schemas.plan import CleaningPlan


class AIStatus(BaseModel):
    enabled: bool
    model: str
    samples_enabled: bool


class AIPlanResult(BaseModel):
    plan: CleaningPlan
    summary: str
    warnings: list[str] = Field(default_factory=list)