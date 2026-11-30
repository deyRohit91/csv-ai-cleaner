import pandas as pd

from app.utils.dtypes import is_text_series


def requested_columns(params: dict) -> list[str] | None:
    column = params.get("column")
    if column:
        return [column]
    columns = params.get("columns")
    if columns:
        return list(columns)
    return None


def resolve_columns(df: pd.DataFrame, params: dict) -> tuple[list[str], list[str]]:
    """Explicit columns only. Returns (present, missing)."""
    requested = requested_columns(params) or []
    present = [c for c in requested if c in df.columns]
    missing = [c for c in requested if c not in df.columns]
    return present, missing


def resolve_text_columns(df: pd.DataFrame, params: dict) -> tuple[list[str], list[str]]:
    """Given columns, or all text columns when none are given."""
    requested = requested_columns(params)
    if requested is None:
        return [c for c in df.columns if is_text_series(df[c])], []
    present = [c for c in requested if c in df.columns and is_text_series(df[c])]
    missing = [c for c in requested if c not in df.columns]
    return present, missing