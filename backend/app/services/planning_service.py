import pandas as pd

from app.domain.enums import StepType
from app.schemas.dataset import DatasetProfile
from app.schemas.plan import CleaningPlan, Step
from app.utils.dates import guess_dayfirst
from app.utils.identifiers import is_identifier_name
from app.utils.naming import normalize_headers
from app.utils.nulls import null_mask

EMAIL_TOKENS = {"email", "mail"}
TITLE_TOKENS = {"name", "nm", "city", "town", "state", "country", "district", "status", "category", "region"}
TYPED = {"integer", "float", "date", "boolean"}


def _clean_text(series: pd.Series) -> pd.Series:
    present = series[~null_mask(series)].astype("string")
    return present.str.strip().str.replace(r"\s+", " ", regex=True)


def _has_case_variants(series: pd.Series) -> bool:
    present = _clean_text(series)
    if present.empty or present.nunique() > 200:
        return False
    return bool((present.groupby(present.str.lower()).nunique() > 1).any())


def _identifier_like_values(series: pd.Series) -> bool:
    """Leading zeros (09876...) or very long numbers must stay text."""
    present = _clean_text(series)
    if present.empty:
        return False
    leading_zero = present.str.match(r"^0\d+").any()
    too_long = (present.str.replace(r"\D", "", regex=True).str.len() > 15).any()
    return bool(leading_zero or too_long)


class PlanningService:
    """Rule-based planner. In Phase 2 the Groq planner builds on top of this."""

    def build_plan(self, df: pd.DataFrame, profile: DatasetProfile) -> CleaningPlan:
        steps: list[Step] = []

        def add(step_type: StepType, params: dict | None = None, reason: str = "") -> None:
            steps.append(Step(id=f"s{len(steps) + 1}", type=step_type, params=params or {}, reason=reason))

        old_names = list(df.columns)
        new_names = normalize_headers(old_names)
        rename = dict(zip(old_names, new_names))

        blank_cols = [c.name for c in profile.column_profiles if c.null_pct >= 100]
        skip = set(blank_cols)
        for group in profile.duplicate_columns:
            skip.update(group[1:])

        if new_names != old_names:
            add(StepType.snake_case_headers, reason="Headers contain spaces, capitals or symbols")
        add(StepType.normalize_nulls, reason="Turn N/A, -, null, ? and blanks into real nulls")
        add(StepType.trim_whitespace, reason="Remove extra spaces inside and around text")
        add(StepType.drop_blank_rows, reason="Remove rows with no data at all")
        if blank_cols:
            add(StepType.drop_blank_columns, reason=f"Empty column(s): {', '.join(blank_cols)}")
        if profile.duplicate_columns:
            groups = ["/".join(g) for g in profile.duplicate_columns]
            add(StepType.drop_duplicate_columns, reason=f"Identical columns: {', '.join(groups)}")

        for col in profile.column_profiles:
            if col.name in skip or col.inferred_type != "text":
                continue
            name = rename[col.name]
            tokens = set(name.split("_"))
            if tokens & EMAIL_TOKENS:
                add(StepType.change_case, {"column": name, "mode": "lower"}, "Emails are case-insensitive")
            elif is_identifier_name(name):
                continue
            elif tokens & TITLE_TOKENS or _has_case_variants(df[col.name]):
                add(StepType.change_case, {"column": name, "mode": "title"}, "Same value written in different cases")

        for col in profile.column_profiles:
            if col.name in skip or col.inferred_type not in TYPED or col.type_confidence < 0.9:
                continue
            name = rename[col.name]
            if col.inferred_type in {"integer", "float"}:
                if is_identifier_name(name) or _identifier_like_values(df[col.name]):
                    continue  # IDs and phone numbers stay text
            if col.inferred_type == "date":
                _, ambiguous = guess_dayfirst(df[col.name])
                if ambiguous:
                    continue
            add(StepType.cast_type, {"column": name, "to": col.inferred_type},
                f"{int(col.type_confidence * 100)}% of values look like {col.inferred_type}")

        return CleaningPlan(version=1, steps=steps)