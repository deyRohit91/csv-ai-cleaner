import pandas as pd

from app.cleaners.base import BaseCleaner, CleanOutcome
from app.domain.enums import StepType
from app.utils.dataframe import to_numeric_safe
from app.utils.dates import parse_dates
from app.utils.dtypes import is_text_series
from app.utils.nulls import null_mask

TRUE_TOKENS = {"true", "yes", "y", "1", "t"}
FALSE_TOKENS = {"false", "no", "n", "0", "f"}


class _Skip(Exception):
    pass


def _note(target: str, lost: int) -> str:
    note = f"Cast to {target}"
    if lost:
        note += f"; {lost} value(s) could not be parsed and became null"
    return note


class CastType(BaseCleaner):
    step_type = StepType.cast_type

    def apply(self, df, params):
        column = params.get("column")
        target = str(params.get("to", "")).lower()
        if column not in df.columns:
            return self.skip(df, f"Column '{column}' not found")
        handlers = {
            "integer": self._integer, "int": self._integer, "float": self._float,
            "date": self._date, "boolean": self._boolean, "text": self._text,
            "object": self._object,
        }
        handler = handlers.get(target)
        if handler is None:
            return self.skip(df, f"Unknown target type '{target}'")
        try:
            series, note = handler(df[column], params)
        except _Skip as reason:
            return self.skip(df, f"{column}: {reason}")
        out = df.copy()
        out[column] = series
        return CleanOutcome(out, f"{column}: {note}")

    @staticmethod
    def _integer(s, params):
        if pd.api.types.is_integer_dtype(s):
            raise _Skip("already integer")
        if params.get("integer_format") == "yyyymmdd":
            date_format = params.get("date_format")
            if not isinstance(date_format, str) or not date_format.strip():
                raise _Skip("date-to-integer needs an explicit date_format")
            parsed, _, _ = parse_dates(s, date_format=date_format)
            if parsed.notna().sum() == 0:
                raise _Skip(f"no dates matched format {date_format}")
            numbers = pd.to_numeric(parsed.dt.strftime("%Y%m%d"), errors="coerce")
            result = numbers.astype("Int64")
            lost = int(((~null_mask(s)) & result.isna()).sum())
            return result, _note("integer (YYYYMMDD)", lost)
        num = CastType._numeric(s, params)
        lost = int(((~null_mask(s)) & num.isna()).sum())
        valid = num.dropna()
        if valid.empty:
            raise _Skip("no numeric values found")
        if not (valid == valid.round()).all():
            raise _Skip("contains decimals, cast to float instead")
        if valid.abs().max() > 9e15:
            raise _Skip("numbers too large to cast safely")
        return num.round().astype("Int64"), _note("integer", lost)

    @staticmethod
    def _float(s, params):
        if pd.api.types.is_float_dtype(s):
            raise _Skip("already float")
        num = CastType._numeric(s, params)
        if num.notna().sum() == 0:
            raise _Skip("no numeric values found")
        lost = int(((~null_mask(s)) & num.isna()).sum())
        return num.astype("float64"), _note("float", lost)

    @staticmethod
    def _date(s, params):
        if pd.api.types.is_datetime64_any_dtype(s):
            raise _Skip("already a date")
        if not is_text_series(s):
            raise _Skip("only text columns can be cast to dates")
        requested_dayfirst = params.get("dayfirst")
        if requested_dayfirst is not None and not isinstance(requested_dayfirst, bool):
            raise _Skip("'dayfirst' must be true or false")
        date_format = params.get("date_format")
        if date_format is not None and (
            not isinstance(date_format, str) or not date_format.strip() or len(date_format) > 64
        ):
            raise _Skip("'date_format' must be a non-empty format string of at most 64 characters")
        parsed, dayfirst, ambiguous = parse_dates(s, requested_dayfirst, date_format)
        if ambiguous and requested_dayfirst is None:
            raise _Skip("date order is ambiguous; set 'dayfirst' explicitly")
        if parsed.notna().sum() == 0:
            raise _Skip("no valid dates found")
        lost = int(((~null_mask(s)) & parsed.isna()).sum())
        note = _note("date", lost)
        if date_format:
            note += f"; used format {date_format}"
        else:
            note += "; read as day-first" if dayfirst else "; read as month-first"
        if ambiguous:
            note += " (all slash dates were ambiguous, assumed day-first)"
        return parsed, note

    @staticmethod
    def _numeric(s, params):
        decimal_separator = params.get("decimal_separator", ".")
        thousands_separator = params.get("thousands_separator", ",")
        if not isinstance(decimal_separator, str) or len(decimal_separator) != 1:
            raise _Skip("'decimal_separator' must be '.' or ','")
        if decimal_separator not in {".", ","}:
            raise _Skip("'decimal_separator' must be '.' or ','")
        if thousands_separator is not None and (
            not isinstance(thousands_separator, str)
            or thousands_separator not in {".", ",", " ", "'", "\u00a0"}
        ):
            raise _Skip("'thousands_separator' must be '.', ',', space, apostrophe, or null")
        if decimal_separator == thousands_separator:
            raise _Skip("decimal and thousands separators must differ")
        try:
            return to_numeric_safe(s, decimal_separator, thousands_separator)
        except ValueError as exc:
            raise _Skip(str(exc)) from exc

    @staticmethod
    def _boolean(s, params):
        text = s.astype("string").str.strip().str.lower()

        def convert(value):
            if value in TRUE_TOKENS:
                return True
            if value in FALSE_TOKENS:
                return False
            return None

        mapped = text.map(convert, na_action="ignore")
        result = pd.Series(mapped, index=s.index).astype("boolean")
        if result.notna().sum() == 0:
            raise _Skip("no yes/no or true/false values found")
        lost = int(((~null_mask(s)) & result.isna()).sum())
        return result, _note("boolean", lost)

    @staticmethod
    def _text(s, params):
        date_format = params.get("date_format")
        output_format = params.get("output_format")
        if date_format is not None or output_format is not None:
            if not isinstance(date_format, str) or not date_format.strip():
                raise _Skip("date formatting needs an explicit date_format")
            if not isinstance(output_format, str) or not output_format.strip():
                raise _Skip("date formatting needs an explicit output_format")
            if pd.api.types.is_datetime64_any_dtype(s):
                parsed = s
            else:
                parsed, _, _ = parse_dates(s, date_format=date_format)
            if parsed.notna().sum() == 0:
                raise _Skip(f"no dates matched format {date_format}")
            formatted = parsed.dt.strftime(output_format).astype("string")
            lost = int(((~null_mask(s)) & formatted.isna()).sum())
            note = _note(f"text ({output_format})", lost)
            note += f"; parsed with format {date_format}"
            return formatted, note
        return s.astype("string"), "Cast to string"

    @staticmethod
    def _object(s, params):
        if pd.api.types.is_object_dtype(s.dtype):
            raise _Skip("already object")
        return s.astype(object), "Cast to object"