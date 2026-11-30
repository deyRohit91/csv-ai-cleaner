from app.cleaners.base import BaseCleaner, CleanOutcome
from app.domain.enums import StepType
from app.utils.dataframe import duplicate_column_groups


class DropDuplicateColumns(BaseCleaner):
    step_type = StepType.drop_duplicate_columns

    def apply(self, df, params):
        groups = duplicate_column_groups(df)
        if not groups:
            return CleanOutcome(df, "No duplicate columns found")
        to_drop = [name for group in groups for name in group[1:]]
        kept = [group[0] for group in groups]
        note = f"Dropped {len(to_drop)} duplicate column(s): {', '.join(map(str, to_drop))} (kept {', '.join(map(str, kept))})"
        return CleanOutcome(df.drop(columns=to_drop), note)


class DropDuplicateRows(BaseCleaner):
    step_type = StepType.drop_duplicate_rows

    def apply(self, df, params):
        subset = params.get("subset") or None
        if subset:
            missing = [c for c in subset if c not in df.columns]
            if missing:
                return self.skip(df, f"Columns not found: {', '.join(missing)}")
        before = len(df)
        out = df.drop_duplicates(subset=subset, keep="first").reset_index(drop=True)
        return CleanOutcome(out, f"Removed {before - len(out)} duplicate row(s)")