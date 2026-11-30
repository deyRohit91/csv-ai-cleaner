import pandas as pd

NULL_TOKENS = {
    "", "na", "n/a", "nan", "null", "none", "nil", "-", "--", "?",
    "unknown", "missing", "#n/a", "not available",
}
_NULL_LIST = list(NULL_TOKENS)


def null_mask(series: pd.Series) -> pd.Series:
    if pd.api.types.is_numeric_dtype(series) or pd.api.types.is_datetime64_any_dtype(series):
        return series.isna()
    text = series.astype("string").str.strip().str.lower()
    mask = text.isna() | text.isin(_NULL_LIST)
    return mask.fillna(False).astype(bool)