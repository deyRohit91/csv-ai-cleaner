import warnings

import pandas as pd

from app.schemas.dataset import QualityScore
from app.utils.dataframe import duplicate_column_groups, to_numeric_safe, to_object_nullable
from app.utils.dtypes import is_text_series
from app.utils.identifiers import is_identifier_name
from app.utils.naming import to_snake_case
from app.utils.nulls import null_mask

SAMPLE = 2000
WEIGHTS = {"completeness": 25, "uniqueness": 20, "validity": 25, "consistency": 20, "usability": 10}


class QualityService:
    def score(self, df: pd.DataFrame) -> QualityScore:
        rows, cols = df.shape
        if rows == 0 or cols == 0:
            return QualityScore(score=0, completeness=0, uniqueness=0, validity=0, consistency=0, usability=0)

        null_cells = 0
        validity, consistency, typed, headers = [], [], [], []
        for col in df.columns:
            s = df[col]
            mask = null_mask(s)
            null_cells += int(mask.sum())
            headers.append(to_snake_case(col) == str(col))
            if is_text_series(s):
                v, c, looks_typed = self._analyze_text_column(s, mask)
                validity.append(v)
                consistency.append(c)
                typed.append((not looks_typed) or is_identifier_name(col))
            else:
                validity.append(1.0)
                consistency.append(1.0)
                typed.append(True)

        completeness = 1 - null_cells / (rows * cols)
        row_unique = 1 - int(df.duplicated().sum()) / rows
        extra_cols = sum(len(g) - 1 for g in duplicate_column_groups(df))
        col_unique = 1 - extra_cols / cols
        uniqueness = 0.7 * row_unique + 0.3 * col_unique
        usability = 0.5 * (sum(headers) / cols) + 0.5 * (sum(typed) / cols)

        parts = {
            "completeness": completeness,
            "uniqueness": uniqueness,
            "validity": sum(validity) / cols,
            "consistency": sum(consistency) / cols,
            "usability": usability,
        }
        total = sum(WEIGHTS[name] * value for name, value in parts.items())
        return QualityScore(
            score=round(total, 1),
            **{name: round(100 * value, 1) for name, value in parts.items()},
        )

    @staticmethod
    def _analyze_text_column(s: pd.Series, mask: pd.Series) -> tuple[float, float, bool]:
        """Return (validity, consistency, looks_like_number_or_date) for a text column."""
        present = s[~mask]
        if present.empty:
            return 1.0, 1.0, False
        if len(present) > SAMPLE:
            present = present.sample(SAMPLE, random_state=42)

        text = present.astype("string")
        stripped = text.str.strip().str.replace(r"\s+", " ", regex=True)

        # consistency: stray spaces and spelling-case variants (mumbai / Mumbai / MUMBAI)
        ws_share = float((text != stripped).mean())
        variant_share = 0.0
        if stripped.nunique() <= 500:
            norm = stripped.str.lower()
            variant_share = float((stripped.groupby(norm).transform("nunique") > 1).mean())
        consistency = max(0.0, 1.0 - ws_share - variant_share)

        # validity: how much of the column parses as the number/date type it looks like
        best = float(to_numeric_safe(stripped).notna().mean())
        is_date = False
        if float(stripped.str.contains(r"\d", regex=True).mean()) >= 0.5:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                parsed = pd.to_datetime(to_object_nullable(stripped), errors="coerce", format="mixed")
            date_ratio = float(parsed.notna().mean())
            if date_ratio > best:
                best, is_date = date_ratio, date_ratio >= 0.8
        if is_date:  # mixed date formats hurt consistency
            share = float(stripped.str.replace(r"\d", "9", regex=True).value_counts(normalize=True).iloc[0])
            consistency = min(consistency, share)

        validity = best if best >= 0.5 else 1.0
        return validity, consistency, best >= 0.9