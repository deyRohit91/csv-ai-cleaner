import warnings

import pandas as pd

from app.utils.dataframe import to_object_nullable

_SLASH_DATE = r"^\s*(\d{1,2})[/.\-](\d{1,2})[/.\-]\d{2,4}"
_ISO_DATE = r"^\s*\d{4}[-/.]\d{1,2}[-/.]\d{1,2}"


def guess_dayfirst(series: pd.Series) -> tuple[bool, bool]:
    """Return (dayfirst, ambiguous), flagging conflicting or insufficient evidence."""
    text = series.dropna().astype("string")
    parts = text.str.extract(_SLASH_DATE)
    if parts.empty:
        return True, False
    first = pd.to_numeric(parts[0], errors="coerce")
    second = pd.to_numeric(parts[1], errors="coerce")
    day_first_evidence = bool((first > 12).any())
    month_first_evidence = bool((second > 12).any())
    if day_first_evidence and month_first_evidence:
        return True, True
    if day_first_evidence:
        return True, False
    if month_first_evidence:
        return False, False
    if first.notna().any():
        return True, True
    return True, False


def parse_dates(
    series: pd.Series, dayfirst: bool | None = None, date_format: str | None = None
):
    """Return (parsed datetime Series, dayfirst used, ambiguous)."""
    text = to_object_nullable(series.astype("string").str.strip())
    if date_format is not None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            parsed = pd.to_datetime(text, errors="coerce", format=date_format)
        return parsed, bool(dayfirst), False
    ambiguous = False
    if dayfirst is None:
        dayfirst, ambiguous = guess_dayfirst(series)
    iso = text.astype("string").str.match(_ISO_DATE).fillna(False).astype(bool)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        iso_part = pd.to_datetime(text.where(iso), errors="coerce", format="mixed", dayfirst=False)
        other_part = pd.to_datetime(text.where(~iso), errors="coerce", format="mixed", dayfirst=dayfirst)
    return iso_part.combine_first(other_part), dayfirst, ambiguous