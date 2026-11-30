from datetime import date

import pandas as pd

from app.cleaners.base import BaseCleaner, CleanOutcome
from app.cleaners.helpers import resolve_text_columns
from app.domain.enums import StepType
from app.utils.nulls import null_mask


class NormalizeNulls(BaseCleaner):
    step_type = StepType.normalize_nulls

    def apply(self, df, params):
        columns, _ = resolve_text_columns(df, params)
        out = df.copy()
        changed = 0
        for col in columns:
            s = out[col]
            mask = null_mask(s)
            newly = mask & ~s.isna()
            if newly.any():
                out[col] = s.mask(mask)
                changed += int(newly.sum())
        return CleanOutcome(out, f"Converted {changed} placeholder value(s) (N/A, -, null, blank...) to real nulls")


class FillNulls(BaseCleaner):
    step_type = StepType.fill_nulls

    def apply(self, df, params):
        column = params.get("column")
        strategy = str(params.get("strategy", "constant")).lower()
        if column not in df.columns:
            return self.skip(df, f"Column '{column}' not found")
        s = df[column]
        missing = null_mask(s)
        count = int(missing.sum())
        if count == 0:
            return self.skip(df, "No missing values to fill")

        if strategy == "constant":
            if "value" not in params:
                return self.skip(df, "A 'value' is required for strategy 'constant'")
            fill = params["value"]
        elif strategy == "current_date":
            if not (
                pd.api.types.is_datetime64_any_dtype(s)
                or pd.api.types.is_object_dtype(s)
                or pd.api.types.is_string_dtype(s)
            ):
                return self.skip(df, "'current_date' only supports date/time or text columns")
            as_of = params.get("as_of")
            try:
                fill = date.fromisoformat(as_of)
            except (TypeError, ValueError):
                return self.skip(df, "'current_date' must be materialized as an ISO date before execution")
            if pd.api.types.is_datetime64_any_dtype(s):
                fill = pd.Timestamp(fill)
            else:
                fill = fill.isoformat()
        elif strategy in ("mean", "median"):
            if not pd.api.types.is_numeric_dtype(s):
                return self.skip(df, "mean/median need a numeric column, cast it first")
            fill = s.mean() if strategy == "mean" else s.median()
            if pd.isna(fill):
                return self.skip(df, "No numeric values to compute a fill value")
            if pd.api.types.is_integer_dtype(s):
                fill = int(round(float(fill)))
        elif strategy == "mode":
            modes = s[~missing].mode()
            if modes.empty:
                return self.skip(df, "No values to compute a mode")
            fill = modes.iloc[0]
        else:
            return self.skip(df, f"Unknown strategy '{strategy}'")

        out = df.copy()
        out[column] = s.mask(missing, fill)
        detail = f"using {strategy}"
        if strategy == "current_date":
            resolved_date = fill.date() if isinstance(fill, pd.Timestamp) else fill
            detail += f" ({resolved_date.isoformat() if not isinstance(resolved_date, str) else resolved_date})"
        return CleanOutcome(out, f"Filled {count} missing value(s) in '{column}' {detail}")