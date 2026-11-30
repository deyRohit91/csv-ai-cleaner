import re

import pandas as pd

from app.cleaners.base import BaseCleaner, CleanOutcome
from app.cleaners.helpers import resolve_columns
from app.domain.enums import StepType
from app.utils.dataframe import to_numeric_safe, to_object_nullable
from app.utils.dtypes import is_text_series
from app.utils.nulls import null_mask

NO_VALUE_OPS = {"is_missing", "not_missing"}
NUMERIC_OPS = {"greater_than", "less_than"}
ROW_OPS = NO_VALUE_OPS | NUMERIC_OPS | {"equals", "not_equals", "contains", "not_contains"}


def parse_number(value) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).replace(",", "").strip())
    except ValueError:
        return None


def _label(op: str, value) -> str:
    return {
        "is_missing": "is empty",
        "not_missing": "is not empty",
        "equals": f"is '{value}'",
        "not_equals": f"is not '{value}'",
        "contains": f"contains '{value}'",
        "not_contains": f"does not contain '{value}'",
        "greater_than": f"is above {value}",
        "less_than": f"is below {value}",
    }[op]


class DropRowsWhere(BaseCleaner):
    """Deletes every row that matches one condition. Empty cells never match not_equals or not_contains."""

    step_type = StepType.drop_rows_where

    def apply(self, df, params):
        column, op = params.get("column"), params.get("op")
        if column not in df.columns:
            return self.skip(df, f"Column '{column}' not found")
        if op not in ROW_OPS:
            return self.skip(df, "op must be one of: " + ", ".join(sorted(ROW_OPS)))
        value = params.get("value")
        if op not in NO_VALUE_OPS and (value is None or str(value) == ""):
            return self.skip(df, f"op '{op}' needs a 'value'")

        s = df[column]
        missing = null_mask(s)
        if op == "is_missing":
            mask = missing
        elif op == "not_missing":
            mask = ~missing
        elif op in NUMERIC_OPS:
            number = parse_number(value)
            if number is None:
                return self.skip(df, f"'{value}' is not a number")
            numbers = to_numeric_safe(s)
            mask = (numbers > number) if op == "greater_than" else (numbers < number)
        else:
            mask = self._text_mask(s, op, str(value), bool(params.get("case_sensitive", False)), missing)

        mask = pd.Series(mask, index=df.index).fillna(False).astype(bool)
        removed = int(mask.sum())
        label = f"{column} {_label(op, value)}"
        if removed == 0:
            return CleanOutcome(df, f"No rows where {label}, nothing removed")
        return CleanOutcome(df.loc[~mask].reset_index(drop=True), f"Removed {removed} row(s) where {label}")

    @staticmethod
    def _text_mask(s: pd.Series, op: str, value: str, case_sensitive: bool, missing: pd.Series) -> pd.Series:
        text = s.astype("string")
        present = ~missing
        if op in ("equals", "not_equals"):
            left, right = text.str.strip(), value.strip()
            if not case_sensitive:
                left, right = left.str.lower(), right.lower()
            equal = (left == right).fillna(False).astype(bool)
            return (equal & present) if op == "equals" else (~equal & present)
        has = text.str.contains(value, case=case_sensitive, regex=False, na=False).astype(bool)
        return (has & present) if op == "contains" else (~has & present)


class ReplaceValues(BaseCleaner):
    """Replaces whole cells by exact or regex match, or replaces matching text fragments."""

    step_type = StepType.replace_values

    def apply(self, df, params):
        columns, _ = resolve_columns(df, params)
        find = params.get("find")
        if not columns:
            return self.skip(df, "No matching column")
        if not isinstance(find, str) or find == "":
            return self.skip(df, "'find' must be a non-empty text")
        if "replace_with" not in params:
            return self.skip(df, "'replace_with' is required (use null to blank the cells)")
        replacement = params["replace_with"]
        if replacement is not None and not isinstance(replacement, str):
            return self.skip(df, "'replace_with' must be text or null")
        match = str(params.get("match", "exact")).lower()
        if match not in ("exact", "contains", "regex"):
            return self.skip(df, "match must be exact, contains or regex")
        regex = params.get("regex", False)
        if not isinstance(regex, bool):
            return self.skip(df, "'regex' must be true or false")
        if regex and match not in ("contains", "regex"):
            return self.skip(df, "'regex' is only supported with match 'contains' or 'regex'")
        if replacement is None and match not in ("exact", "regex"):
            return self.skip(df, "A null replacement needs match 'exact' or 'regex'")
        case_sensitive = bool(params.get("case_sensitive", False))
        flags = 0 if case_sensitive else re.IGNORECASE
        if match == "regex" or regex:
            try:
                pattern = re.compile(find, flags)
            except re.error as exc:
                return self.skip(df, f"Invalid replacement pattern: {exc}")
            empty_match = (
                pattern.fullmatch("") is not None
                if match == "regex"
                else pattern.search("") is not None
            )
            if empty_match:
                return self.skip(df, "A regex replacement pattern must not match empty text")

        out = df.copy()
        total, done, ignored = 0, [], []
        for col in columns:
            s = out[col]
            if not is_text_series(s):
                ignored.append(col)
                continue
            text = s.astype("string")
            if match == "regex":
                mask = text.str.fullmatch(find, case=case_sensitive, na=False).astype(bool)
                if mask.any():
                    values = s.astype(object).copy()
                    values.loc[mask] = replacement
                    out[col] = values
            elif match == "exact":
                left, target = text.str.strip(), find.strip()
                if not case_sensitive:
                    left, target = left.str.lower(), target.lower()
                mask = (left == target).fillna(False).astype(bool)
                if mask.any():
                    values = s.astype(object).copy()
                    values.loc[mask] = replacement
                    out[col] = values
            else:
                mask = text.str.contains(
                    find, case=case_sensitive, regex=regex, na=False,
                ).astype(bool)
                if mask.any():
                    if regex:
                        replaced = text.str.replace(
                            find, lambda _: replacement or "", regex=True, flags=flags,
                        )
                    else:
                        safe = (replacement or "").replace("\\", "\\\\")
                        replaced = text.str.replace(
                            re.escape(find), safe, regex=True, flags=flags,
                        )
                    out[col] = to_object_nullable(replaced)
            total += int(mask.sum())
            done.append(col)

        if not done:
            return self.skip(df, "replace_values works on text columns. Use it before a cast to numbers or dates.")
        note = f"Replaced {total} cell(s) in {', '.join(done)}"
        if ignored:
            note += f" (skipped non-text columns: {', '.join(ignored)})"
        return CleanOutcome(out, note)


class SortRows(BaseCleaner):
    step_type = StepType.sort_rows

    def apply(self, df, params):
        columns = params.get("columns")
        if (not isinstance(columns, list) or not 1 <= len(columns) <= 10
                or not all(isinstance(column, str) and column for column in columns)
                or len(set(columns)) != len(columns)):
            return self.skip(df, "'columns' must contain 1 to 10 unique column names")
        missing = [column for column in columns if column not in df.columns]
        if missing:
            return self.skip(df, f"Columns not found: {', '.join(missing)}")
        ascending = params.get("ascending", True)
        numeric = params.get("numeric", False)
        if not isinstance(ascending, bool) and (
            not isinstance(ascending, list)
            or len(ascending) != len(columns)
            or not all(isinstance(value, bool) for value in ascending)
        ):
            return self.skip(df, "'ascending' must be a boolean or one boolean per sort column")
        if not isinstance(numeric, bool):
            return self.skip(df, "'numeric' must be true or false")

        def sort_key(series: pd.Series) -> pd.Series:
            if numeric:
                return pd.to_numeric(to_numeric_safe(series), errors="coerce")
            return series.astype("string").str.casefold()

        out = df.sort_values(
            by=columns,
            ascending=ascending,
            kind="stable",
            na_position="last",
            key=sort_key,
        ).reset_index(drop=True)
        return CleanOutcome(out, f"Sorted rows by {', '.join(columns)}")