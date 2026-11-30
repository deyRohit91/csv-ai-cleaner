import re
from typing import Any

import pandas as pd

from app.schemas.dataset import DatasetProfile
from app.utils.dataframe import df_to_records
from app.utils.dtypes import is_text_series
from app.utils.nulls import null_mask

MAX_CELL_CHARS = 60
REDACTED = "[REDACTED]"
SENSITIVE_COLUMN_TOKENS = {
    "aadhaar", "address", "card", "cvv", "dob", "email", "fax", "iban", "mail", "name",
    "pan", "passport", "phone", "mobile", "postal", "postcode", "ssn", "street", "tel",
    "telephone", "zip",
}
SENSITIVE_COLUMN_GROUPS = {
    frozenset({"account", "number"}),
    frozenset({"bank", "account"}),
    frozenset({"birth", "date"}),
    frozenset({"credit", "card"}),
    frozenset({"customer", "id"}),
    frozenset({"date", "birth"}),
    frozenset({"employee", "id"}),
    frozenset({"national", "id"}),
    frozenset({"patient", "id"}),
    frozenset({"social", "security"}),
    frozenset({"tax", "id"}),
    frozenset({"user", "id"}),
}
EMAIL_PATTERN = re.compile(r"(?<![\w.+-])[\w.!#$%&'*+/=?^`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
IPV4_PATTERN = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")
DATE_PATTERN = re.compile(r"(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})")
PHONE_PATTERN = re.compile(r"(?<!\w)\+?[\d(][\d\s().-]{5,}\d(?!\w)")


def _is_sensitive_column(column: str) -> bool:
    normalized = re.sub(r"[^a-z0-9]+", "_", column.casefold()).strip("_")
    tokens = set(normalized.split("_"))
    return bool(tokens & SENSITIVE_COLUMN_TOKENS) or any(group <= tokens for group in SENSITIVE_COLUMN_GROUPS)


def mask_prompt_value(column: str, value: Any) -> Any:
    if value is None:
        return None
    if _is_sensitive_column(column):
        return REDACTED
    if not isinstance(value, str):
        return value

    text = EMAIL_PATTERN.sub(REDACTED, value)
    text = IPV4_PATTERN.sub(REDACTED, text)

    def mask_phone(match: re.Match[str]) -> str:
        candidate = match.group()
        if DATE_PATTERN.fullmatch(candidate.strip()):
            return candidate
        digits = sum(char.isdigit() for char in candidate)
        return REDACTED if 7 <= digits <= 19 else candidate

    return PHONE_PATTERN.sub(mask_phone, text)


def _mask_row(row: dict) -> dict:
    masked = {}
    for column, value in row.items():
        value = mask_prompt_value(column, value)
        masked[column] = value[:MAX_CELL_CHARS] if isinstance(value, str) else value
    return masked


def column_summaries(profile: DatasetProfile, include_samples: bool) -> list[dict]:
    out = []
    for c in profile.column_profiles:
        item = {
            "name": c.name,
            "type": c.inferred_type,
            "missing_pct": c.null_pct,
            "unique_values": c.unique_count,
        }
        if include_samples:
            item["samples"] = [
                str(mask_prompt_value(c.name, v))[:MAX_CELL_CHARS] for v in c.sample_values
            ]
        out.append(item)
    return out


def sample_rows(df: pd.DataFrame, n: int) -> list[dict]:
    """Rows of the raw file, as text."""
    rows = df.head(n).to_dict(orient="records")
    return [_mask_row(row) for row in rows]


def sample_records(df: pd.DataFrame, n: int) -> list[dict]:
    """Rows of a cleaned frame (numbers, dates and empty cells included), safe to turn into JSON."""
    return [_mask_row(row) for row in df_to_records(df, n)]


def column_types(df: pd.DataFrame) -> dict[str, str]:
    """text, integer, float, boolean or date for every column of a cleaned frame."""
    types: dict[str, str] = {}
    for name in df.columns:
        series = df[name]
        if pd.api.types.is_datetime64_any_dtype(series):
            types[str(name)] = "date"
        elif pd.api.types.is_bool_dtype(series):
            types[str(name)] = "boolean"
        elif pd.api.types.is_integer_dtype(series):
            types[str(name)] = "integer"
        elif pd.api.types.is_float_dtype(series):
            types[str(name)] = "float"
        else:
            types[str(name)] = "text"
    return types


def pandas_dtypes(df: pd.DataFrame) -> dict[str, str]:
    """Exact pandas dtype names for every column of a cleaned frame."""
    return {str(name): str(dtype) for name, dtype in df.dtypes.items()}


def distinct_values(df: pd.DataFrame, max_unique: int = 15, max_columns: int = 8,
                    max_chars: int = 30) -> dict[str, list[str]]:
    """The different values of text columns that have only a few of them, most common first."""
    found: dict[str, list[str]] = {}
    for name in df.columns:
        if len(found) >= max_columns:
            break
        if _is_sensitive_column(str(name)):
            continue
        series = df[name]
        if not is_text_series(series):
            continue
        present = series[~null_mask(series)].astype("string").str.strip()
        counts = present.value_counts()
        if 0 < len(counts) <= max_unique:
            found[str(name)] = list(dict.fromkeys(
                str(mask_prompt_value(str(name), str(v)))[:max_chars] for v in counts.index
            ))
    return found