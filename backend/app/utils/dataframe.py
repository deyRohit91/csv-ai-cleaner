import math
import re

import pandas as pd

CURRENCY_NOISE = r"[\u20b9$\u20ac\u00a3]"


def to_object_nullable(series: pd.Series) -> pd.Series:
    text = series.astype("string")
    return text.astype(object).where(text.notna(), None)


def to_numeric_safe(
    series: pd.Series,
    decimal_separator: str = ".",
    thousands_separator: str | None = ",",
) -> pd.Series:
    if pd.api.types.is_numeric_dtype(series):
        return series
    if decimal_separator == thousands_separator:
        raise ValueError("Decimal and thousands separators must differ")
    if not isinstance(decimal_separator, str) or decimal_separator not in {".", ","}:
        raise ValueError("Decimal separator must be '.' or ','")
    if thousands_separator is not None and (
        not isinstance(thousands_separator, str)
        or thousands_separator not in {".", ",", " ", "'", "\u00a0"}
    ):
        raise ValueError("Unsupported thousands separator")

    text = series.astype("string").str.replace(CURRENCY_NOISE, "", regex=True).str.strip()
    if thousands_separator == " ":
        text = text.str.replace(r"\s+", " ", regex=True)
    integer_group = (
        rf"(?:\d+|\d{{1,3}}(?:{re.escape(thousands_separator)}\d{{3}})+)"
        if thousands_separator
        else r"\d+"
    )
    decimal_part = rf"(?:{re.escape(decimal_separator)}\d+)?"
    valid = text.str.fullmatch(rf"^[+-]?{integer_group}{decimal_part}$", na=False)
    cleaned = text.where(valid)
    if thousands_separator:
        cleaned = cleaned.str.replace(thousands_separator, "", regex=False)
    if decimal_separator != ".":
        cleaned = cleaned.str.replace(decimal_separator, ".", regex=False)
    cleaned = cleaned.astype(object).where(cleaned.notna(), None)
    return pd.to_numeric(cleaned, errors="coerce")


def duplicate_column_groups(df: pd.DataFrame) -> list[list[str]]:
    buckets: dict[int, list[list[int]]] = {}
    for i in range(df.shape[1]):
        col = df.iloc[:, i].astype("string")
        key = int(pd.util.hash_pandas_object(col, index=False).sum())
        placed = False
        for group in buckets.get(key, []):
            if col.equals(df.iloc[:, group[0]].astype("string")):
                group.append(i)
                placed = True
                break
        if not placed:
            buckets.setdefault(key, []).append([i])
    names = list(df.columns)
    return [
        [names[i] for i in group]
        for groups in buckets.values()
        for group in groups
        if len(group) > 1
    ]


def count_changed_cells(before: pd.DataFrame, after: pd.DataFrame) -> int:
    if before.shape != after.shape or list(before.columns) != list(after.columns):
        return 0
    changed = 0
    for i in range(before.shape[1]):
        b = before.iloc[:, i].astype("string").reset_index(drop=True)
        a = after.iloc[:, i].astype("string").reset_index(drop=True)
        same = ((b == a) | (b.isna() & a.isna())).fillna(False)
        changed += int((~same).sum())
    return changed


def df_to_records(df: pd.DataFrame, limit: int) -> list[dict]:
    head = df.head(limit).copy()
    for col in head.columns:
        if pd.api.types.is_datetime64_any_dtype(head[col]):
            head[col] = head[col].dt.strftime("%Y-%m-%d")

    def _missing(value) -> bool:
        if value is None or value is pd.NA or value is pd.NaT:
            return True
        return isinstance(value, float) and math.isnan(value)

    records = head.astype(object).to_dict(orient="records")
    return [{key: (None if _missing(value) else value) for key, value in row.items()} for row in records]