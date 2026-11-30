import math
import re

import pandas as pd

from app.cleaners.base import BaseCleaner, CleanOutcome
from app.cleaners.text_analytics import EMPTY_VALUES_MAX
from app.domain.enums import StepType
from app.utils.dataframe import to_numeric_safe
from app.utils.dtypes import is_text_series
from app.utils.text import texts_of

DERIVED_STEP_TYPES = {
    StepType.split_column,
    StepType.date_parts,
    StepType.extract_part,
    StepType.bin_numeric,
    StepType.combine_columns,
    StepType.calc_column,
    StepType.map_values,
}

DATE_PARTS = ["year", "month", "month_name", "day", "weekday", "quarter", "is_weekend"]
DEFAULT_DATE_PARTS = ["year", "month", "weekday"]
EXTRACT_PATTERNS = {
    "email_domain": r"@([A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+)",
    "email_user": r"([A-Za-z0-9._%+\-]+)@",
    "url_domain": r"(?:https?://(?:www\.)?|www\.)([A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)+)",
    "first_number": r"(-?\d[\d,]*(?:\.\d+)?)",
    "first_word": r"^\s*(\S+)",
    "last_word": r"(\S+)\s*$",
}
EXTRACT_KINDS = list(EXTRACT_PATTERNS)
CALC_OPS = ["add", "subtract", "multiply", "divide"]
MAX_SPLIT_PARTS = 6
MAX_SPLIT_EMPTY_VALUES = 30
MAX_COMBINE = 6
MAX_MAPPING = 200


# ---------------------------------------------------------------- small helpers
def _names(value) -> list[str] | None:
    """A list of non-empty, unique texts, or None when the value is not usable."""
    if not isinstance(value, list) or not value:
        return None
    names = [v.strip() for v in value if isinstance(v, str) and v.strip()]
    if len(names) != len(value) or len(set(names)) != len(names):
        return None
    return names


def _name(value, default: str) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else default


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def parse_edges(value) -> list[float] | None:
    """At least two numbers in strictly increasing order, or None."""
    if not isinstance(value, list) or len(value) < 2 or not all(_is_number(v) for v in value):
        return None
    edges = [float(v) for v in value]
    return edges if all(a < b for a, b in zip(edges, edges[1:])) else None


def _choices(value, allowed: list[str], default: list[str]) -> list[str]:
    if value is None:
        return list(default)
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(v for v in value if v in allowed))


def _fmt(number: float) -> str:
    return f"{number:g}"


def _numeric(series: pd.Series) -> pd.Series:
    return pd.to_numeric(to_numeric_safe(series), errors="coerce").astype("float64")


def _cell_text(value) -> str | None:
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    text = str(value).strip()
    return text or None


def _texts_any(series: pd.Series) -> list[str | None]:
    if is_text_series(series):
        return [t.strip() if t is not None else None for t in texts_of(series)]
    return [_cell_text(v) for v in series.tolist()]


def _put(df: pd.DataFrame, sources: list[str], columns: dict[str, pd.Series]) -> pd.DataFrame:
    """Insert new columns right after the last source column. An existing column of the same name is replaced."""
    out = df.copy()
    position = max(int(out.columns.get_loc(s)) for s in sources) + 1
    for name, series in columns.items():
        if name in out.columns:
            out[name] = series
        else:
            out.insert(position, name, series)
            position += 1
    return out


def _series(values: list, index, dtype=object) -> pd.Series:
    return pd.Series(values, index=index, dtype=dtype)


# ------------------------------------------------- names of columns each step adds
def derived_output_columns(kind: StepType, params: dict) -> list[str]:
    """Names of the columns a derived step adds. The plan validator uses this to know them in advance."""
    column = params.get("column")
    if kind == StepType.split_column:
        return _names(params.get("into")) or []
    if kind == StepType.date_parts:
        if not isinstance(column, str):
            return []
        return [f"{column}_{p}" for p in _choices(params.get("parts"), DATE_PARTS, DEFAULT_DATE_PARTS)]
    if kind == StepType.extract_part:
        if isinstance(column, str) and params.get("kind") in EXTRACT_KINDS:
            return [_name(params.get("output"), f"{column}_{params['kind']}")]
        return []
    if kind == StepType.bin_numeric:
        return [_name(params.get("output"), f"{column}_group")] if isinstance(column, str) else []
    if kind in (StepType.combine_columns, StepType.calc_column, StepType.map_values):
        output = params.get("output")
        return [output.strip()] if isinstance(output, str) and output.strip() else []
    return []


def derived_source_columns(kind: StepType, params: dict) -> list[str]:
    """Columns a derived step reads. New columns are placed after the last one of these."""
    if kind == StepType.combine_columns:
        cols = params.get("columns")
        return [c for c in cols if isinstance(c, str)] if isinstance(cols, list) else []
    if kind == StepType.calc_column:
        found = [params.get("left"), params.get("right_column")]
        return [c for c in found if isinstance(c, str)]
    column = params.get("column")
    return [column] if isinstance(column, str) else []


# ------------------------------------------------------------- parameter checks
def _output_required(p: dict) -> str | None:
    output = p.get("output")
    if not isinstance(output, str) or not output.strip():
        return "'output' (the new column name) is required"
    return None


def _bin_error(p: dict) -> str | None:
    edges, quantiles = p.get("edges"), p.get("quantiles")
    if (edges is None) == (quantiles is None):
        return "give either 'edges' or 'quantiles', not both"
    output = p.get("output")
    if output is not None and (not isinstance(output, str) or not output.strip()):
        return "'output' must be a column name"
    if quantiles is not None:
        if isinstance(quantiles, bool) or not isinstance(quantiles, int) or not 2 <= quantiles <= 10:
            return "'quantiles' must be a whole number from 2 to 10"
        if p.get("labels") is not None:
            return "'labels' only works together with 'edges'"
        return None
    cleaned = parse_edges(edges)
    if cleaned is None:
        return "'edges' must be at least 2 numbers in increasing order"
    labels = p.get("labels")
    if labels is not None:
        names = _names(labels)
        if names is None or len(names) != len(cleaned) - 1:
            return f"'labels' needs {len(cleaned) - 1} unique texts, one per range"
    return None


def check_derived(kind: StepType, params: dict, existing: set[str]) -> str | None:
    """Return a problem description, or None when the step is fine for a frame that has these columns."""
    p = params

    def need(key: str) -> str | None:
        value = p.get(key)
        if not isinstance(value, str) or value not in existing:
            return f"column '{value}' does not exist at this point in the plan"
        return None

    replace_existing = p.get("replace_existing", False)
    if "replace_existing" in p and not isinstance(replace_existing, bool):
        return "'replace_existing' must be true or false"
    if replace_existing and kind not in {
        StepType.split_column, StepType.extract_part, StepType.map_values,
    }:
        return "'replace_existing' is not supported for this step"

    error: str | None = None
    if kind == StepType.split_column:
        error = need("column")
        if not error:
            names = _names(p.get("into"))
            separator = p.get("separator")
            if names is None or not 2 <= len(names) <= MAX_SPLIT_PARTS:
                error = f"'into' needs 2 to {MAX_SPLIT_PARTS} unique column names"
            elif p["column"] in names:
                error = "'into' cannot include the source column"
            elif separator is not None and (not isinstance(separator, str) or separator == ""):
                error = "'separator' must be text"
            elif "strip_chars" in p and not isinstance(p["strip_chars"], str):
                error = "'strip_chars' must be text"
            elif "ignore_empty" in p and not isinstance(p["ignore_empty"], bool):
                error = "'ignore_empty' must be true or false"
            elif "empty_values" in p and (
                not isinstance(p["empty_values"], list)
                or not 1 <= len(p["empty_values"]) <= MAX_SPLIT_EMPTY_VALUES
                or not all(isinstance(value, str) and value.strip() for value in p["empty_values"])
            ):
                error = f"'empty_values' must contain 1 to {MAX_SPLIT_EMPTY_VALUES} non-empty texts"
            elif "replace_existing" in p and not isinstance(p["replace_existing"], bool):
                error = "'replace_existing' must be true or false"

    elif kind == StepType.date_parts:
        error = need("column")
        parts = p.get("parts")
        if not error and parts is not None:
            if not isinstance(parts, list) or not parts:
                error = "'parts' must be a non-empty list"
            else:
                bad = [str(x) for x in parts if x not in DATE_PARTS]
                if bad:
                    error = f"unknown parts: {', '.join(bad)}. Allowed: {', '.join(DATE_PARTS)}"

    elif kind == StepType.extract_part:
        error = need("column")
        output = p.get("output")
        if not error and p.get("kind") not in EXTRACT_KINDS:
            error = "'kind' must be one of: " + ", ".join(EXTRACT_KINDS)
        elif not error and output is not None and (not isinstance(output, str) or not output.strip()):
            error = "'output' must be a column name"
        elif not error and "empty_values" in p:
            values = p["empty_values"]
            if (
                not isinstance(values, list)
                or not 1 <= len(values) <= EMPTY_VALUES_MAX
                or not all(isinstance(value, str) and value.strip() for value in values)
            ):
                error = f"'empty_values' must contain 1 to {EMPTY_VALUES_MAX} non-empty texts"

    elif kind == StepType.bin_numeric:
        error = need("column") or _bin_error(p)

    elif kind == StepType.combine_columns:
        names = _names(p.get("columns"))
        if names is None or not 2 <= len(names) <= MAX_COMBINE:
            error = f"'columns' needs 2 to {MAX_COMBINE} unique column names"
        else:
            missing = [n for n in names if n not in existing]
            separator = p.get("separator")
            if missing:
                error = f"column(s) not found at this point in the plan: {', '.join(missing)}"
            elif separator is not None and not isinstance(separator, str):
                error = "'separator' must be text"
            else:
                error = _output_required(p)

    elif kind == StepType.calc_column:
        error = need("left")
        if not error and p.get("op") not in CALC_OPS:
            error = "'op' must be one of: " + ", ".join(CALC_OPS)
        if not error:
            right_column, right_value = p.get("right_column"), p.get("right_value")
            if (right_column is None) == (right_value is None):
                error = "give either 'right_column' or 'right_value'"
            elif right_column is not None and (not isinstance(right_column, str) or right_column not in existing):
                error = f"column '{right_column}' does not exist at this point in the plan"
            elif right_value is not None and not _is_number(right_value):
                error = "'right_value' must be a number"
            elif p.get("op") == "divide" and right_value is not None and float(right_value) == 0:
                error = "cannot divide by zero"
        if not error:
            error = _output_required(p)

    elif kind == StepType.map_values:
        error = need("column")
        mapping, default = p.get("mapping"), p.get("default")
        if not error:
            if not isinstance(mapping, dict) or not 1 <= len(mapping) <= MAX_MAPPING:
                error = f"'mapping' must be an object with 1 to {MAX_MAPPING} entries"
            elif not all(isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip()
                         for k, v in mapping.items()):
                error = "every mapping key and value must be non-empty text"
            elif default is not None and not isinstance(default, str):
                error = "'default' must be text or null"
            else:
                error = _output_required(p)

    if error:
        return error
    clash = [
        n for n in derived_output_columns(kind, p)
        if n in existing and not (replace_existing and n != p.get("column"))
    ]
    if clash:
        return f"column(s) already exist: {', '.join(clash)}"
    return None


# ----------------------------------------------------------------------- cleaners
class SplitColumn(BaseCleaner):
    step_type = StepType.split_column

    def apply(self, df, params):
        error = check_derived(self.step_type, params, set(df.columns))
        if error:
            return self.skip(df, error)
        column = params["column"]
        if not is_text_series(df[column]):
            return self.skip(df, f"Column '{column}' is not text")
        names = _names(params["into"])
        separator = params.get("separator") or " "
        whitespace = separator.strip() == ""
        strip_chars = params.get("strip_chars", "")
        ignore_empty = params.get("ignore_empty", False)
        empty_values = {
            " ".join(value.split()).casefold()
            for value in params.get("empty_values", [])
        }

        rows: list[list[str | None]] = []
        for text in texts_of(df[column]):
            if text is None or " ".join(text.split()).casefold() in empty_values:
                rows.append([None] * len(names))
                continue
            if ignore_empty:
                parts = text.split() if whitespace else text.split(separator)
            else:
                limit = len(names) - 1
                parts = text.split(None, limit) if whitespace else text.split(separator, limit)
            cleaned = [p.strip().strip(strip_chars).strip() or None for p in parts]
            if ignore_empty:
                cleaned = [part for part in cleaned if part is not None]
            if len(cleaned) > len(names):
                tail = separator.join(cleaned[len(names) - 1:]) if not whitespace else " ".join(
                    cleaned[len(names) - 1:]
                )
                cleaned = cleaned[:len(names) - 1] + [tail]
            rows.append(cleaned + [None] * (len(names) - len(cleaned)))
        new = {name: _series([row[i] for row in rows], df.index) for i, name in enumerate(names)}
        shown = "whitespace" if whitespace else f"'{separator}'"
        return CleanOutcome(_put(df, [column], new),
                            f"Split '{column}' on {shown} into {', '.join(names)}")


class DateParts(BaseCleaner):
    step_type = StepType.date_parts

    def apply(self, df, params):
        error = check_derived(self.step_type, params, set(df.columns))
        if error:
            return self.skip(df, error)
        column = params["column"]
        series = df[column]
        if not pd.api.types.is_datetime64_any_dtype(series):
            return self.skip(df, f"Column '{column}' is not a date. Add a cast_type step to date for it first.")
        parts = _choices(params.get("parts"), DATE_PARTS, DEFAULT_DATE_PARTS)
        dt, present = series.dt, series.notna()

        def integers(values) -> pd.Series:
            return pd.Series(values, index=series.index).astype("Int64")

        def words(values) -> pd.Series:
            return pd.Series(values, index=series.index).astype(object).where(present, None)

        builders = {
            "year": lambda: integers(dt.year),
            "month": lambda: integers(dt.month),
            "day": lambda: integers(dt.day),
            "quarter": lambda: integers(dt.quarter),
            "month_name": lambda: words(dt.month_name()),
            "weekday": lambda: words(dt.day_name()),
            "is_weekend": lambda: (dt.day_of_week >= 5).astype("boolean").where(present, pd.NA),
        }
        new = {f"{column}_{part}": builders[part]() for part in parts}
        return CleanOutcome(_put(df, [column], new), f"Added {', '.join(new)} from the dates in '{column}'")


class ExtractPart(BaseCleaner):
    step_type = StepType.extract_part

    def apply(self, df, params):
        error = check_derived(self.step_type, params, set(df.columns))
        if error:
            return self.skip(df, error)
        column, kind = params["column"], params["kind"]
        if not is_text_series(df[column]):
            return self.skip(df, f"Column '{column}' is not text")
        pattern = re.compile(EXTRACT_PATTERNS[kind])
        found: list[str | None] = []
        empty_values = {
            " ".join(value.split()).casefold() for value in params.get("empty_values", [])
        }
        for text in texts_of(df[column]):
            normalized = " ".join(text.split()).casefold() if text is not None else ""
            match = pattern.search(text) if text is not None and normalized not in empty_values else None
            found.append(match.group(1) if match else None)

        if kind == "first_number":
            numbers = [float(v.replace(",", "")) if v and v.replace(",", "") not in ("", "-") else None
                       for v in found]
            result = _series(numbers, df.index, dtype="float64")
        else:
            result = _series([v.lower() if (v and kind == "email_domain") else v for v in found], df.index)
        name = _name(params.get("output"), f"{column}_{kind}")
        hits = sum(1 for v in found if v is not None)
        was_existing = name in df.columns
        return CleanOutcome(_put(df, [column], {name: result}),
                            f"{'Updated' if was_existing else 'Added'} '{name}' "
                            f"({kind.replace('_', ' ')}): found a value in {hits} row(s)")


class BinNumeric(BaseCleaner):
    step_type = StepType.bin_numeric

    def apply(self, df, params):
        error = check_derived(self.step_type, params, set(df.columns))
        if error:
            return self.skip(df, error)
        column = params["column"]
        numbers = _numeric(df[column])
        if numbers.notna().sum() == 0:
            return self.skip(df, f"Column '{column}' has no numeric values")
        name = _name(params.get("output"), f"{column}_group")

        if params.get("edges") is not None:
            edges = parse_edges(params["edges"])
            labels = _names(params.get("labels")) or [f"{_fmt(a)}-{_fmt(b)}" for a, b in zip(edges, edges[1:])]
            grouped = pd.cut(numbers, bins=edges, labels=labels, include_lowest=True)
            outside = int((numbers.notna() & grouped.isna()).sum())
            how = f"{len(labels)} range(s)"
        else:
            try:
                grouped = pd.qcut(numbers, params["quantiles"], duplicates="drop")
            except ValueError:
                return self.skip(df, f"Column '{column}' does not have enough different values for "
                                     f"{params['quantiles']} groups")
            if len(grouped.cat.categories) < 2:
                return self.skip(df, f"Column '{column}' does not have enough different values for "
                                     f"{params['quantiles']} groups")
            grouped = grouped.cat.rename_categories([f"Q{i + 1}" for i in range(len(grouped.cat.categories))])
            outside = 0
            how = f"{len(grouped.cat.categories)} equal-sized group(s)"

        result = grouped.astype(object).where(grouped.notna(), None)
        note = f"Added '{name}' with {how}"
        if outside:
            note += f"; {outside} value(s) fall outside the ranges and stay empty"
        return CleanOutcome(_put(df, [column], {name: result}), note)


class CombineColumns(BaseCleaner):
    step_type = StepType.combine_columns

    def apply(self, df, params):
        error = check_derived(self.step_type, params, set(df.columns))
        if error:
            return self.skip(df, error)
        names = _names(params["columns"])
        separator = params.get("separator", " ")
        output = params["output"].strip()
        parts = [_texts_any(df[c]) for c in names]
        values = []
        for row in zip(*parts):
            present = [p for p in row if p is not None]
            values.append(separator.join(present) if present else None)
        return CleanOutcome(_put(df, names, {output: _series(values, df.index)}),
                            f"Added '{output}' by joining {', '.join(names)}")


class CalcColumn(BaseCleaner):
    step_type = StepType.calc_column

    def apply(self, df, params):
        error = check_derived(self.step_type, params, set(df.columns))
        if error:
            return self.skip(df, error)
        left = _numeric(df[params["left"]])
        if params.get("right_column") is not None:
            right = _numeric(df[params["right_column"]])
            sources = [params["left"], params["right_column"]]
            right_label = params["right_column"]
        else:
            right = float(params["right_value"])
            sources = [params["left"]]
            right_label = f"{params['right_value']:g}" if _is_number(params["right_value"]) else str(params["right_value"])
        if left.notna().sum() == 0:
            return self.skip(df, f"Column '{params['left']}' has no numeric values")

        op = params["op"]
        if op == "add":
            result = left + right
        elif op == "subtract":
            result = left - right
        elif op == "multiply":
            result = left * right
        else:
            result = left / (right.where(right != 0) if isinstance(right, pd.Series) else right)
        result = result.replace([float("inf"), float("-inf")], float("nan")).round(6)
        output = params["output"].strip()
        symbol = {"add": "+", "subtract": "-", "multiply": "x", "divide": "/"}[op]
        return CleanOutcome(_put(df, sources, {output: result}),
                            f"Added '{output}' = {params['left']} {symbol} {right_label}")


class MapValues(BaseCleaner):
    step_type = StepType.map_values

    def apply(self, df, params):
        error = check_derived(self.step_type, params, set(df.columns))
        if error:
            return self.skip(df, error)
        column = params["column"]
        case_sensitive = bool(params.get("case_sensitive", False))

        def key(text: str) -> str:
            text = " ".join(text.split())
            return text if case_sensitive else text.lower()

        mapping = {key(k): v.strip() for k, v in params["mapping"].items()}
        default = params.get("default")
        values, matched, unmatched = [], 0, 0
        for text in texts_of(df[column]):
            if text is None:
                values.append(None)
            elif key(text) in mapping:
                values.append(mapping[key(text)])
                matched += 1
            else:
                values.append(default)
                unmatched += 1
        output = params["output"].strip()
        note = f"Added '{output}': {matched} cell(s) mapped"
        if unmatched:
            note += f", {unmatched} had no match" + (f" and got '{default}'" if default else " and stay empty")
        if output in df.columns:
            note = f"Updated existing '{output}': {matched} cell(s) mapped"
            if unmatched:
                note += f", {unmatched} had no match" + (
                    f" and got '{default}'" if default else " and stay empty"
                )
        return CleanOutcome(_put(df, [column], {output: _series(values, df.index)}), note)