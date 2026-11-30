import re
from datetime import date

from pydantic import ValidationError

from app.cleaners.derived import (
    DERIVED_STEP_TYPES, check_derived, derived_output_columns, derived_source_columns,
)
from app.cleaners.rows import NO_VALUE_OPS, NUMERIC_OPS, ROW_OPS, parse_number
from app.cleaners.text_analytics import (
    EMPTY_VALUES_MAX, KEYWORD_MAX, SENTIMENT_OUTPUTS, TEXT_METRICS, TEXT_STEP_TYPES,
    WORD_COUNT_MODES, output_columns, parse_keyword_stop_words,
)
from app.cleaners.validation import validate_rules
from app.domain.enums import StepType
from app.schemas.dataset import DatasetProfile
from app.schemas.plan import Step
from app.exceptions.domain_errors import InvalidPlan
from app.utils.naming import normalize_headers

CASE_MODES = {"lower", "upper", "title"}
FILL_STRATEGIES = {"constant", "mean", "median", "mode", "current_date"}
CAST_TARGETS = {"integer", "int", "float", "date", "boolean", "text", "object"}
MAX_PLAN_STEPS = 40
MAX_SORT_COLUMNS = 10


def describe_step(step: Step) -> str:
    name = step.type.value.replace("_", " ")
    if not step.params:
        return name
    details = ", ".join(f"{key}={value}" for key, value in step.params.items())
    return f"{name} ({details})"


def new_columns_of(kind: StepType, params: dict) -> list[str]:
    """Names of the columns a text or derived step adds (empty for every other step)."""
    if kind in TEXT_STEP_TYPES:
        return output_columns(kind, params)
    if kind in DERIVED_STEP_TYPES:
        return derived_output_columns(kind, params)
    return []


def _requested(params: dict) -> list:
    value = params.get("column")
    if value is not None:
        return [value]
    values = params.get("columns")
    return list(values) if isinstance(values, list) else []


def _check_choices(value, allowed: list[str], label: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, list) or not value:
        return f"'{label}' must be a non-empty list"
    bad = [str(v) for v in value if v not in allowed]
    if bad:
        return f"unknown {label}: {', '.join(bad)}. Allowed: {', '.join(allowed)}"
    return None


def _check_empty_values(params: dict) -> str | None:
    values = params.get("empty_values")
    if values is None:
        return None
    if (not isinstance(values, list) or not 1 <= len(values) <= EMPTY_VALUES_MAX
            or not all(isinstance(value, str) and value.strip() for value in values)):
        return f"'empty_values' must contain 1 to {EMPTY_VALUES_MAX} non-empty texts"
    return None


class _Tracker:
    """Follows which columns exist as steps rename, drop and add them."""

    def __init__(self, profile: DatasetProfile) -> None:
        self.cols: list[tuple[str, str]] = [(c.name, c.name) for c in profile.column_profiles]  # (raw, current)
        self.null_pct = {c.name: c.null_pct for c in profile.column_profiles}
        self.duplicates = {name for group in profile.duplicate_columns for name in group[1:]}

    @property
    def names(self) -> list[str]:
        return [current for _, current in self.cols]

    def apply(self, step: Step) -> None:
        if not step.enabled:
            return
        kind, params = step.type, step.params
        if kind == StepType.snake_case_headers:
            renamed = normalize_headers(self.names)
            self.cols = [(raw, new) for (raw, _), new in zip(self.cols, renamed)]
        elif kind == StepType.rename_column:
            old, new = params.get("from"), params.get("to")
            self.cols = [(raw, new if cur == old else cur) for raw, cur in self.cols]
        elif kind == StepType.drop_column:
            gone = set(_requested(params))
            self.cols = [(raw, cur) for raw, cur in self.cols if cur not in gone]
        elif kind == StepType.drop_blank_columns:
            limit = params.get("min_null_pct", 100)
            limit = float(limit) if isinstance(limit, (int, float)) and not isinstance(limit, bool) else 100.0
            self.cols = [(raw, cur) for raw, cur in self.cols if self.null_pct.get(raw, 0) < limit]
        elif kind == StepType.drop_duplicate_columns:
            self.cols = [(raw, cur) for raw, cur in self.cols if raw not in self.duplicates]
        elif kind in TEXT_STEP_TYPES:
            self._insert(output_columns(kind, params), [params.get("column")])
        elif kind in DERIVED_STEP_TYPES:
            self._insert(derived_output_columns(kind, params), derived_source_columns(kind, params))

    def _insert(self, outputs: list[str], sources: list) -> None:
        """New columns go right after the last source column that exists."""
        present = [s for s in sources if isinstance(s, str) and s in self.names]
        fresh = [name for name in outputs if name not in self.names]
        if present and fresh:
            position = max(self.names.index(s) for s in present) + 1
            self.cols[position:position] = [("", name) for name in fresh]


class PlanValidator:
    def __init__(self, profile: DatasetProfile) -> None:
        self.profile = profile

    def columns_before(self, steps: list[Step], index: int) -> list[str]:
        tracker = _Tracker(self.profile)
        for step in steps[:index]:
            tracker.apply(step)
        return tracker.names

    def validate_plan(self, steps: list[Step]) -> None:
        if len(steps) > MAX_PLAN_STEPS:
            raise InvalidPlan(
                f"A plan cannot contain more than {MAX_PLAN_STEPS} steps",
                {"max_steps": MAX_PLAN_STEPS},
            )
        tracker = _Tracker(self.profile)
        for step in steps:
            error = self.check_step(step, tracker.names)
            if error:
                raise InvalidPlan(
                    f"Step '{step.id}' is invalid: {error}",
                    {"step_id": step.id, "reason": error},
                )
            tracker.apply(step)

    def check_step(self, step: Step, names: list[str]) -> str | None:
        """Return a problem description, or None when the step is fine at this point of the plan."""
        existing = set(names)
        p, kind = step.params, step.type

        def missing(cols: list) -> list[str]:
            return [str(c) for c in cols if not isinstance(c, str) or c not in existing]

        if kind == StepType.rename_column:
            old, new = p.get("from"), p.get("to")
            if not isinstance(old, str) or old not in existing:
                return f"column '{old}' does not exist at this point in the plan"
            if not isinstance(new, str) or not new.strip():
                return "'to' must be a non-empty name"
            if new in existing and new != old:
                return f"a column named '{new}' already exists"

        elif kind in (StepType.fill_nulls, StepType.cast_type):
            column = p.get("column")
            if not isinstance(column, str) or column not in existing:
                return f"column '{column}' does not exist at this point in the plan"
            if kind == StepType.fill_nulls:
                strategy = p.get("strategy", "constant")
                if strategy not in FILL_STRATEGIES:
                    return "strategy must be constant, mean, median, mode or current_date"
                if strategy == "constant" and "value" not in p:
                    return "strategy 'constant' needs a 'value'"
                if strategy == "current_date" and "value" in p:
                    return "strategy 'current_date' does not accept a fixed 'value'"
                if strategy == "current_date" and "as_of" in p:
                    try:
                        date.fromisoformat(p["as_of"])
                    except (TypeError, ValueError):
                        return "'as_of' must be an ISO date"
            elif p.get("to") not in CAST_TARGETS:
                return "'to' must be integer, float, date, boolean, text or object"
            elif kind == StepType.cast_type and "integer_format" in p and (
                p.get("to") not in {"integer", "int"} or p.get("integer_format") != "yyyymmdd"
            ):
                return "'integer_format' is only supported as 'yyyymmdd' for integer casts"
            elif kind == StepType.cast_type and p.get("integer_format") == "yyyymmdd" and not p.get("date_format"):
                return "'date_format' is required when converting a date to YYYYMMDD integer"
            elif kind == StepType.cast_type and "output_format" in p and p.get("to") != "text":
                return "'output_format' is only supported for text casts"
            elif kind == StepType.cast_type and p.get("to") == "text" and (
                ("date_format" in p) != ("output_format" in p)
            ):
                return "'date_format' and 'output_format' must be provided together for formatted text casts"
            elif kind == StepType.cast_type and "dayfirst" in p and not isinstance(p["dayfirst"], bool):
                return "'dayfirst' must be true or false"
            elif kind == StepType.cast_type and "date_format" in p and (
                not isinstance(p["date_format"], str)
                or not p["date_format"].strip()
                or len(p["date_format"]) > 64
            ):
                return "'date_format' must be a non-empty format string of at most 64 characters"
            elif kind == StepType.cast_type and "output_format" in p and (
                not isinstance(p["output_format"], str)
                or not p["output_format"].strip()
                or len(p["output_format"]) > 64
            ):
                return "'output_format' must be a non-empty format string of at most 64 characters"
            elif kind == StepType.cast_type and p.get("to") in {"integer", "int", "float"}:
                decimal_separator = p.get("decimal_separator", ".")
                thousands_separator = p.get("thousands_separator", ",")
                if not isinstance(decimal_separator, str) or decimal_separator not in {".", ","}:
                    return "'decimal_separator' must be '.' or ','"
                if thousands_separator is not None and (
                    not isinstance(thousands_separator, str)
                    or thousands_separator not in {".", ",", " ", "'", "\u00a0"}
                ):
                    return "'thousands_separator' must be '.', ',', space, apostrophe, or null"
                if decimal_separator == thousands_separator:
                    return "decimal and thousands separators must differ"

        elif kind in (StepType.drop_column, StepType.change_case):
            cols = _requested(p)
            if not cols:
                return "a 'column' is required"
            bad = missing(cols)
            if bad:
                return f"column(s) not found at this point in the plan: {', '.join(bad)}"
            if kind == StepType.change_case and p.get("mode") not in CASE_MODES:
                return "mode must be lower, upper or title"

        elif kind in (StepType.normalize_nulls, StepType.trim_whitespace):
            bad = missing(_requested(p))
            if bad:
                return f"column(s) not found at this point in the plan: {', '.join(bad)}"

        elif kind == StepType.drop_duplicate_rows:
            subset = p.get("subset")
            if subset:
                if not isinstance(subset, list):
                    return "'subset' must be a list of column names"
                bad = missing(subset)
                if bad:
                    return f"column(s) not found at this point in the plan: {', '.join(bad)}"

        elif kind == StepType.drop_blank_columns:
            limit = p.get("min_null_pct")
            if limit is not None and (isinstance(limit, bool) or not isinstance(limit, (int, float))
                                      or not 0 <= limit <= 100):
                return "'min_null_pct' must be a number from 0 to 100"

        elif kind == StepType.drop_rows_where:
            column = p.get("column")
            if not isinstance(column, str) or column not in existing:
                return f"column '{column}' does not exist at this point in the plan"
            op = p.get("op")
            if op not in ROW_OPS:
                return "op must be one of: " + ", ".join(sorted(ROW_OPS))
            if op not in NO_VALUE_OPS:
                value = p.get("value")
                if value is None or str(value) == "":
                    return f"op '{op}' needs a 'value'"
                if op in NUMERIC_OPS and parse_number(value) is None:
                    return f"op '{op}' needs a numeric value"

        elif kind == StepType.replace_values:
            cols = _requested(p)
            if not cols:
                return "a 'column' is required"
            bad = missing(cols)
            if bad:
                return f"column(s) not found at this point in the plan: {', '.join(bad)}"
            find = p.get("find")
            if not isinstance(find, str) or find == "":
                return "'find' must be a non-empty text"
            if "replace_with" not in p:
                return "'replace_with' is required"
            replacement = p["replace_with"]
            if replacement is not None and not isinstance(replacement, str):
                return "'replace_with' must be text or null"
            match = p.get("match", "exact")
            if match not in ("exact", "contains", "regex"):
                return "match must be exact, contains or regex"
            regex = p.get("regex", False)
            if not isinstance(regex, bool):
                return "'regex' must be true or false"
            if regex and match not in ("contains", "regex"):
                return "'regex' is only supported with match 'contains' or 'regex'"
            if regex or match == "regex":
                try:
                    pattern = re.compile(find)
                except re.error as exc:
                    return f"invalid replacement pattern: {exc}"
                empty_match = (
                    pattern.fullmatch("") is not None
                    if match == "regex"
                    else pattern.search("") is not None
                )
                if empty_match:
                    return "a regex replacement pattern must not match empty text"
            if replacement is None and match not in ("exact", "regex"):
                return "a null replacement needs match 'exact' or 'regex'"

        elif kind == StepType.sort_rows:
            columns = p.get("columns")
            if (not isinstance(columns, list) or not 1 <= len(columns) <= MAX_SORT_COLUMNS
                    or not all(isinstance(column, str) and column for column in columns)
                    or len(set(columns)) != len(columns)):
                return f"'columns' must contain 1 to {MAX_SORT_COLUMNS} unique column names"
            bad = missing(columns)
            if bad:
                return f"column(s) not found at this point in the plan: {', '.join(bad)}"
            ascending = p.get("ascending", True)
            if not isinstance(ascending, bool) and (
                not isinstance(ascending, list)
                or len(ascending) != len(columns)
                or not all(isinstance(value, bool) for value in ascending)
            ):
                return "'ascending' must be a boolean or one boolean per sort column"
            if not isinstance(p.get("numeric", False), bool):
                return "'numeric' must be true or false"

        elif kind == StepType.validate_rows:
            return validate_rules(p.get("rules"), existing)

        elif kind in DERIVED_STEP_TYPES:
            return check_derived(kind, p, existing)

        elif kind == StepType.decode_escaped_text:
            column, columns = p.get("column"), p.get("columns")
            if ("remove_emoji_codes" in p
                    and not isinstance(p["remove_emoji_codes"], bool)):
                return "'remove_emoji_codes' must be true or false"
            if column is not None and (not isinstance(column, str) or not column.strip()):
                return "'column' must be a non-empty column name"
            if columns is not None and (
                not isinstance(columns, list)
                or not columns
                or not all(isinstance(value, str) and value.strip() for value in columns)
                or len(set(columns)) != len(columns)
            ):
                return "'columns' must be a non-empty list of unique column names"
            bad = missing(_requested(p))
            if bad:
                return f"column(s) not found at this point in the plan: {', '.join(bad)}"

        elif kind in TEXT_STEP_TYPES:
            column = p.get("column")
            if not isinstance(column, str) or column not in existing:
                return f"column '{column}' does not exist at this point in the plan"
            replace_existing = p.get("replace_existing", False)
            if not isinstance(replace_existing, bool):
                return "'replace_existing' must be true or false"
            if kind == StepType.text_stats:
                error = (
                    _check_choices(p.get("metrics"), TEXT_METRICS, "metrics")
                    or _check_empty_values(p)
                )
                if error:
                    return error
                word_count_mode = p.get("word_count_mode", "tokens")
                if not isinstance(word_count_mode, str) or word_count_mode not in WORD_COUNT_MODES:
                    return "'word_count_mode' must be 'tokens' or 'whitespace'"
                if "null_as_empty" in p and not isinstance(p["null_as_empty"], bool):
                    return "'null_as_empty' must be true or false"
            elif kind == StepType.sentiment:
                error = _check_choices(p.get("outputs"), SENTIMENT_OUTPUTS, "outputs")
                if error:
                    return error
            elif kind == StepType.keywords:
                top_n = p.get("top_n")
                if top_n is not None and (isinstance(top_n, bool) or not isinstance(top_n, int)
                                          or not 1 <= top_n <= KEYWORD_MAX):
                    return f"'top_n' must be a whole number from 1 to {KEYWORD_MAX}"
                if parse_keyword_stop_words(p.get("stop_words")) is None:
                    return "'stop_words' must contain up to 100 single words"
            elif kind == StepType.count_items:
                error = _check_empty_values(p)
                if error:
                    return error
                if "null_as_empty" in p and not isinstance(p["null_as_empty"], bool):
                    return "'null_as_empty' must be true or false"
                separator = p.get("separator")
                if separator is not None and (not isinstance(separator, str) or separator == ""):
                    return 'separator must be text made of separator characters, for example ",;/|"'
                output = p.get("output")
                if output is not None and (not isinstance(output, str) or not output.strip()):
                    return "'output' must be a column name"
            if not replace_existing:
                clashes = [name for name in output_columns(kind, p) if name in existing]
                if clashes:
                    return (
                        f"column(s) already exist: {', '.join(clashes)}; "
                        "set 'replace_existing' to true to refresh them"
                    )
            elif column in output_columns(kind, p):
                return "an output column cannot overwrite its source column"
        return None

    def filter_valid(self, raw_steps: list) -> tuple[list[Step], list[str]]:
        """Turn raw AI steps into valid Steps. Returns (steps, warnings about skipped ones)."""
        tracker = _Tracker(self.profile)
        steps: list[Step] = []
        warnings: list[str] = []
        for item in raw_steps[:MAX_PLAN_STEPS]:
            try:
                step = Step(
                    id=f"s{len(steps) + 1}",
                    type=item["type"],
                    params=item.get("params") or {},
                    reason=str(item.get("reason") or "")[:200] or None,
                )
            except (KeyError, TypeError, AttributeError, ValidationError):
                warnings.append("Ignored a step with an unknown type or a bad format")
                continue
            error = self.check_step(step, tracker.names)
            if error:
                warnings.append(f"Skipped {step.type.value.replace('_', ' ')}: {error}")
                continue
            steps.append(step)
            tracker.apply(step)
        return steps, warnings