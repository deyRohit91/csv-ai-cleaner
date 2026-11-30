import warnings

import pandas as pd

from app.utils.dataframe import to_numeric_safe

BOOL_TOKENS = ["true", "false", "yes", "no", "y", "n"]


def infer_type(values: pd.Series, sample_size: int = 300) -> tuple[str, float]:
    """Return (type, confidence). Types: empty, boolean, integer, float, date, text."""
    s = values.dropna().astype("string").str.strip()
    s = s[s != ""]
    if s.empty:
        return "empty", 1.0
    if len(s) > sample_size:
        s = s.sample(sample_size, random_state=42)
    total = len(s)

    if s.str.lower().isin(BOOL_TOKENS).sum() / total >= 0.95:
        return "boolean", 1.0

    numbers = to_numeric_safe(s)
    ratio = float(numbers.notna().sum()) / total
    if ratio >= 0.9:
        valid = numbers.dropna()
        kind = "integer" if (valid == valid.round()).all() else "float"
        return kind, round(ratio, 3)

    if s.str.contains(r"\d", regex=True).mean() >= 0.9:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            dates = pd.to_datetime(s.astype(object), errors="coerce", format="mixed")
        ratio = float(dates.notna().sum()) / total
        if ratio >= 0.9:
            return "date", round(ratio, 3)

    return "text", 1.0