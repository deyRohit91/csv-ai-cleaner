import pandas as pd

from app.schemas.dataset import AssessmentIssue, DatasetAssessment, DatasetProfile
from app.utils.dataframe import to_numeric_safe
from app.utils.dates import guess_dayfirst
from app.utils.identifiers import is_identifier_name
from app.utils.naming import normalize_headers, to_snake_case
from app.utils.nulls import null_mask

EMAIL_TOKENS = {"email", "mail"}
TITLE_TOKENS = {"name", "nm", "city", "town", "state", "country", "district", "status", "category", "region"}
TYPED = {"integer", "float", "date", "boolean"}
TRUE_TOKENS = {"true", "yes", "y", "1", "t"}
FALSE_TOKENS = {"false", "no", "n", "0", "f"}
MAJOR_IMPACT_THRESHOLD = 0.05


class AssessmentService:
    def assess(self, df: pd.DataFrame, profile: DatasetProfile) -> DatasetAssessment:
        rows = len(df)
        issues: list[AssessmentIssue] = []

        def add(
            code: str,
            title: str,
            description: str,
            affected_rows: int = 0,
            affected_columns: list[str] | None = None,
            structural: bool = False,
            convertible_rows: int | None = None,
            unconvertible_rows: int | None = None,
            unconvertible_examples: list[str] | None = None,
        ) -> None:
            impact = affected_rows / rows if rows else 0
            severity = "major" if structural or impact >= MAJOR_IMPACT_THRESHOLD else "minor"
            issues.append(AssessmentIssue(
                code=code,
                severity=severity,
                title=title,
                description=description,
                affected_rows=affected_rows,
                affected_columns=affected_columns or [],
                convertible_rows=convertible_rows,
                unconvertible_rows=unconvertible_rows,
                unconvertible_examples=unconvertible_examples or [],
            ))

        for column in profile.column_profiles:
            if column.null_pct == 100:
                add(
                    "empty_column",
                    "Entirely empty column",
                    f"Column '{column.name}' has no usable values.",
                    rows,
                    [column.name],
                    structural=True,
                )
            elif column.null_count:
                add(
                    "missing_values",
                    "Missing or placeholder values",
                    f"Column '{column.name}' has {column.null_count} missing or placeholder value(s).",
                    column.null_count,
                    [column.name],
                )

        if profile.duplicate_rows:
            add(
                "duplicate_rows",
                "Duplicate rows",
                f"{profile.duplicate_rows} exact duplicate row(s) were found. They may be valid repeat events; "
                "review a stable key or timestamp before removing them. Rows are preserved by default.",
                profile.duplicate_rows,
            )

        for group in profile.duplicate_columns:
            add(
                "duplicate_columns",
                "Identical columns",
                f"These columns contain identical values: {', '.join(group)}.",
                0,
                group,
                structural=True,
            )

        normalized_headers = normalize_headers([str(column) for column in df.columns])
        changed_headers = [
            str(old) for old, new in zip(df.columns, normalized_headers) if str(old) != new
        ]
        if changed_headers:
            add(
                "header_format",
                "Non-standard column names",
                f"{len(changed_headers)} column name(s) can be normalized for easier use.",
                0,
                changed_headers,
            )

        null_rows = pd.concat(
            [null_mask(df[column]).rename(str(column)) for column in df.columns],
            axis=1,
        )
        blank_rows = int(null_rows.all(axis=1).sum())
        if blank_rows:
            add(
                "blank_rows",
                "Entirely empty rows",
                f"{blank_rows} row(s) contain no usable values.",
                blank_rows,
            )

        profiles = {column.name: column for column in profile.column_profiles}
        for raw_name in df.columns:
            name = str(raw_name)
            series = df[raw_name]
            missing = null_mask(series)
            present = series[~missing].astype("string")
            if present.empty:
                continue

            cleaned = present.str.strip().str.replace(r"\s+", " ", regex=True)
            whitespace_rows = int((present != cleaned).sum())
            if whitespace_rows:
                add(
                    "whitespace",
                    "Inconsistent whitespace",
                    f"Column '{name}' has {whitespace_rows} value(s) with extra whitespace.",
                    whitespace_rows,
                    [name],
                )

            column_profile = profiles[name]
            if column_profile.inferred_type == "text":
                normalized_name = to_snake_case(name)
                tokens = set(normalized_name.split("_"))
                if tokens & EMAIL_TOKENS:
                    case_normalized = cleaned.str.lower()
                elif tokens & TITLE_TOKENS or self._has_case_variants(cleaned):
                    case_normalized = cleaned.str.title()
                else:
                    case_normalized = cleaned
                case_rows = int((cleaned != case_normalized).sum())
                if case_rows:
                    add(
                        "case_variants",
                        "Inconsistent text casing",
                        f"Column '{name}' has {case_rows} value(s) with inconsistent casing.",
                        case_rows,
                        [name],
                    )

            if column_profile.inferred_type == "date":
                _, ambiguous = guess_dayfirst(series)
                if ambiguous:
                    add(
                        "ambiguous_date_format",
                        "Date format needs confirmation",
                        f"Values in '{name}' can be read as day-first or month-first. "
                        "Confirm the intended order before converting this column.",
                        0,
                        [name],
                    )

            if (
                column_profile.inferred_type in TYPED
                and column_profile.type_confidence >= 0.9
                and not is_identifier_name(name)
                and not self._looks_like_identifier(present)
            ):
                convertible = self._convertible_mask(present, column_profile.inferred_type)
                invalid_examples = (
                    present[~convertible].drop_duplicates().head(3).astype(str).tolist()
                )
                add(
                    "type_conversion",
                    "Values have a consistent data type",
                    f"'{name}' looks like {column_profile.inferred_type}: "
                    f"{int(convertible.sum())} value(s) can be converted and "
                    f"{int((~convertible).sum())} need review.",
                    len(present),
                    [name],
                    convertible_rows=int(convertible.sum()),
                    unconvertible_rows=int((~convertible).sum()),
                    unconvertible_examples=invalid_examples,
                )

        major_count = sum(issue.severity == "major" for issue in issues)
        if not issues:
            verdict = "clean"
            summary = "No actionable cleaning issues were detected."
        elif major_count:
            verdict = "needs_cleaning"
            summary = f"{len(issues)} issue(s) found, including {major_count} major issue(s)."
        else:
            verdict = "minor"
            summary = f"{len(issues)} minor issue(s) found; review them before cleaning."
        return DatasetAssessment(verdict=verdict, summary=summary, issues=issues)

    @staticmethod
    def _has_case_variants(values: pd.Series) -> bool:
        if values.empty or values.nunique() > 200:
            return False
        return bool((values.groupby(values.str.lower()).nunique() > 1).any())

    @staticmethod
    def _looks_like_identifier(values: pd.Series) -> bool:
        if values.str.match(r"^0\d+").any():
            return True
        digits = values.str.replace(r"\D", "", regex=True)
        return bool((digits.str.len() > 15).any())

    @staticmethod
    def _convertible_mask(values: pd.Series, target: str) -> pd.Series:
        if target in {"integer", "float"}:
            numeric = to_numeric_safe(values)
            convertible = numeric.notna()
            if target == "integer":
                convertible &= numeric.eq(numeric.round())
            return convertible
        if target == "boolean":
            normalized = values.astype("string").str.strip().str.lower()
            return normalized.isin(TRUE_TOKENS | FALSE_TOKENS)
        if target == "date":
            from app.utils.dates import parse_dates

            parsed, _, _ = parse_dates(values)
            return parsed.notna()
        return pd.Series(True, index=values.index, dtype=bool)
