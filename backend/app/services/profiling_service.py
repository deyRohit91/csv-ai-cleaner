import pandas as pd

from app.schemas.dataset import ColumnProfile, DatasetProfile
from app.utils.dataframe import duplicate_column_groups
from app.utils.nulls import null_mask
from app.utils.typeinfer import infer_type


class ProfilingService:
    def profile(self, df: pd.DataFrame) -> DatasetProfile:
        rows = len(df)
        columns: list[ColumnProfile] = []
        for col in df.columns:
            s = df[col]
            mask = null_mask(s)
            present = s[~mask]
            kind, confidence = infer_type(present)
            null_count = int(mask.sum())
            columns.append(ColumnProfile(
                name=str(col),
                inferred_type=kind,
                type_confidence=float(confidence),
                null_count=null_count,
                null_pct=round(100 * null_count / rows, 2) if rows else 0.0,
                unique_count=int(present.nunique()),
                sample_values=[str(v) for v in present.drop_duplicates().head(5).tolist()],
            ))
        return DatasetProfile(
            rows=rows,
            columns=df.shape[1],
            duplicate_rows=int(df.duplicated().sum()),
            duplicate_columns=duplicate_column_groups(df),
            column_profiles=columns,
        )