from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


class GoldBuildResult(BaseModel):
    dataset_id: str
    generation: int
    source_silver_version: int
    row_count: int
    column_count: int
    columns: list[str]
    built_at: datetime
    stale: bool = False


class GoldAggregateRequest(BaseModel):
    group_by: str | None = None
    column: str | None = None
    aggregation: Literal["count", "count_distinct", "sum", "avg"] = "count"
    limit: int = Field(default=100, ge=1, le=500)

    @model_validator(mode="after")
    def require_column_for_measure(self) -> "GoldAggregateRequest":
        if self.aggregation != "count" and self.column is None:
            raise ValueError(f"'{self.aggregation}' requires a column")
        return self


class GoldAggregateResult(BaseModel):
    dataset_id: str
    generation: int
    source_silver_version: int
    group_by: str | None
    column: str | None
    aggregation: str
    rows: list[dict[str, Any]]
