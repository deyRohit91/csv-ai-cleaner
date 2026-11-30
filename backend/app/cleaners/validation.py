import math
import re

import pandas as pd

from app.cleaners.base import BaseCleaner, CleanOutcome
from app.domain.enums import StepType
from app.utils.dataframe import to_numeric_safe
from app.utils.nulls import null_mask
from app.utils.text import texts_of

VALIDATION_KINDS = {"not_null", "email", "phone", "number_range", "allowed_values"}
MAX_VALIDATION_RULES = 30
MAX_ALLOWED_VALUES = 200
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_PATTERN = re.compile(r"^\+?\d{7,15}$")


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate_rules(rules, existing: set[str]) -> str | None:
    if not isinstance(rules, list) or not 1 <= len(rules) <= MAX_VALIDATION_RULES:
        return f"'rules' must contain 1 to {MAX_VALIDATION_RULES} validation rules"

    for index, rule in enumerate(rules, start=1):
        if not isinstance(rule, dict):
            return f"rule {index} must be an object"
        column, kind = rule.get("column"), rule.get("kind")
        if not isinstance(column, str) or column not in existing:
            return f"rule {index}: column '{column}' does not exist at this point in the plan"
        if not isinstance(kind, str) or kind not in VALIDATION_KINDS:
            return f"rule {index}: 'kind' must be one of {', '.join(sorted(VALIDATION_KINDS))}"

        allowed_keys = {
            "not_null": {"column", "kind"},
            "email": {"column", "kind"},
            "phone": {"column", "kind"},
            "number_range": {"column", "kind", "min", "max"},
            "allowed_values": {"column", "kind", "values", "case_sensitive"},
        }[kind]
        unknown = set(rule) - allowed_keys
        if unknown:
            return f"rule {index}: unsupported field(s): {', '.join(sorted(unknown))}"

        if kind == "number_range":
            lower, upper = rule.get("min"), rule.get("max")
            if lower is None and upper is None:
                return f"rule {index}: number_range needs 'min' or 'max'"
            if lower is not None and not _is_number(lower):
                return f"rule {index}: 'min' must be a finite number"
            if upper is not None and not _is_number(upper):
                return f"rule {index}: 'max' must be a finite number"
            if lower is not None and upper is not None and lower > upper:
                return f"rule {index}: 'min' cannot exceed 'max'"
        elif kind == "allowed_values":
            values = rule.get("values")
            if (not isinstance(values, list) or not 1 <= len(values) <= MAX_ALLOWED_VALUES
                    or not all(isinstance(value, str) and value.strip() for value in values)):
                return f"rule {index}: 'values' must contain 1 to {MAX_ALLOWED_VALUES} non-empty texts"
            if "case_sensitive" in rule and not isinstance(rule["case_sensitive"], bool):
                return f"rule {index}: 'case_sensitive' must be true or false"
            normalize = (lambda value: value.strip()) if rule.get("case_sensitive", False) else (
                lambda value: value.strip().casefold()
            )
            if len({normalize(value) for value in values}) != len(values):
                return f"rule {index}: 'values' must be unique after normalization"

    return None


def _failed_values(series: pd.Series, rule: dict) -> list[bool]:
    kind = rule["kind"]
    if kind == "not_null":
        return null_mask(series).tolist()

    if kind == "number_range":
        values = to_numeric_safe(series).tolist()
        lower, upper = rule.get("min"), rule.get("max")
        return [
            not _is_number(value)
            or (lower is not None and value < lower)
            or (upper is not None and value > upper)
            for value in values
        ]

    texts = texts_of(series)
    if kind == "email":
        return [text is None or EMAIL_PATTERN.fullmatch(text.strip()) is None for text in texts]
    if kind == "phone":
        return [
            text is None
            or PHONE_PATTERN.fullmatch(re.sub(r"[\s().-]", "", text.strip())) is None
            for text in texts
        ]

    case_sensitive = rule.get("case_sensitive", False)

    def key(value: str) -> str:
        value = value.strip()
        return value if case_sensitive else value.casefold()

    accepted = {key(value) for value in rule["values"]}
    return [text is None or key(text) not in accepted for text in texts]


class ValidateRows(BaseCleaner):
    step_type = StepType.validate_rows

    def apply(self, df, params):
        error = validate_rules(params.get("rules"), set(df.columns))
        if error:
            return self.skip(df, error)

        reasons: list[list[str]] = [[] for _ in range(len(df))]
        for rule in params["rules"]:
            failures = _failed_values(df[rule["column"]], rule)
            message = {
                "not_null": "is required",
                "email": "is not a valid email format",
                "phone": "is not a valid phone format (7 to 15 digits)",
                "number_range": "is outside the allowed numeric range",
                "allowed_values": "is not an allowed value",
            }[rule["kind"]]
            for position, failed in enumerate(failures):
                if failed:
                    reasons[position].append(f"{rule['column']}: {message}")

        rejected_positions = [position for position, row_reasons in enumerate(reasons) if row_reasons]
        reason_column = "_rejection_reasons"
        while reason_column in df.columns:
            reason_column = f"_{reason_column}"
        rejected = df.iloc[rejected_positions].copy()
        rejected[reason_column] = ["; ".join(reasons[position]) for position in rejected_positions]

        if not rejected_positions:
            return CleanOutcome(
                df,
                f"Validated {len(df)} row(s); none rejected",
                rejected_rows=rejected,
            )

        valid_positions = [position for position, row_reasons in enumerate(reasons) if not row_reasons]
        valid = df.iloc[valid_positions].reset_index(drop=True)
        rejected = rejected.reset_index(drop=True)
        return CleanOutcome(
            valid,
            f"Validated {len(df)} row(s); rejected {len(rejected)} row(s) with reasons",
            rejected_rows=rejected,
        )
