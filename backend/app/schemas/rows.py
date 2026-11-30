from typing import Any

from pydantic import BaseModel, Field


class RowOut(BaseModel):
    n: int  # 1-based row number; the header line is not counted
    cells: dict[str, Any]
    missing: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class ColumnIssue(BaseModel):
    column: str
    missing: int
    missing_pct: float
    spaced: int


class RowsSummary(BaseModel):
    total_rows: int
    rows_with_issues: int
    rows_with_missing: int
    missing_cells: int
    duplicate_rows: int
    rows_with_spaces: int
    columns: list[ColumnIssue]


class RowsPage(BaseModel):
    source: str
    columns: list[str]
    rows: list[RowOut]
    total: int  # rows matching the current filter
    offset: int
    truncated: bool
    source_total_rows: int
    summary: RowsSummary