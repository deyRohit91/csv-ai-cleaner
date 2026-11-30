import pandas as pd

from app.cleaners.base import BaseCleaner, CleanOutcome
from app.cleaners.helpers import resolve_columns
from app.domain.enums import StepType
from app.utils.naming import normalize_headers
from app.utils.nulls import null_mask


class SnakeCaseHeaders(BaseCleaner):
    step_type = StepType.snake_case_headers

    def apply(self, df, params):
        new_names = normalize_headers(df.columns)
        renamed = sum(1 for old, new in zip(df.columns, new_names) if old != new)
        out = df.copy()
        out.columns = new_names
        return CleanOutcome(out, f"Renamed {renamed} column(s) to snake_case")


class RenameColumn(BaseCleaner):
    step_type = StepType.rename_column

    def apply(self, df, params):
        old, new = params.get("from"), params.get("to")
        if not old or not new:
            return self.skip(df, "Both 'from' and 'to' are required")
        if old not in df.columns:
            return self.skip(df, f"Column '{old}' not found")
        if new in df.columns and new != old:
            return self.skip(df, f"Column '{new}' already exists")
        return CleanOutcome(df.rename(columns={old: new}), f"Renamed '{old}' to '{new}'")


class DropColumn(BaseCleaner):
    step_type = StepType.drop_column

    def apply(self, df, params):
        present, missing = resolve_columns(df, params)
        if not present:
            return self.skip(df, "No matching column to drop")
        note = f"Dropped {len(present)} column(s): {', '.join(present)}"
        if missing:
            note += f" (not found: {', '.join(missing)})"
        return CleanOutcome(df.drop(columns=present), note)


class DropBlankRows(BaseCleaner):
    step_type = StepType.drop_blank_rows

    def apply(self, df, params):
        if df.shape[0] == 0 or df.shape[1] == 0:
            return self.skip(df, "Nothing to check")
        blank = pd.concat([null_mask(df[c]) for c in df.columns], axis=1).all(axis=1)
        removed = int(blank.sum())
        if removed == 0:
            return CleanOutcome(df, "No blank rows found")
        return CleanOutcome(df.loc[~blank].reset_index(drop=True), f"Removed {removed} blank row(s)")


class DropBlankColumns(BaseCleaner):
    step_type = StepType.drop_blank_columns

    def apply(self, df, params):
        if df.shape[0] == 0:
            return self.skip(df, "Nothing to check")
        threshold = float(params.get("min_null_pct", 100)) / 100
        drop = [c for c in df.columns if float(null_mask(df[c]).mean()) >= threshold]
        if not drop:
            return CleanOutcome(df, "No blank columns found")
        return CleanOutcome(df.drop(columns=drop), f"Dropped blank column(s): {', '.join(map(str, drop))}")