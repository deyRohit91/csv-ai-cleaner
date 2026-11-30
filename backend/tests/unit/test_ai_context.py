import pandas as pd

from app.ai.context import column_summaries, distinct_values, sample_records, sample_rows
from app.core.config import Settings
from app.schemas.dataset import ColumnProfile, DatasetProfile

REDACTED = "[REDACTED]"


def test_ai_sample_sharing_is_disabled_by_default():
    assert Settings.model_fields["ai_send_samples"].default is False


def test_sample_rows_redact_sensitive_columns_and_common_pii():
    df = pd.DataFrame({
        "customer_name": ["Ada Lovelace"],
        "notes": ["Email ada@example.com or call +1 (415) 555-0199; born 1980-01-01"],
    })

    sample = sample_rows(df, 1)[0]

    assert sample["customer_name"] == REDACTED
    assert sample["notes"] == f"Email {REDACTED} or call {REDACTED}; born 1980-01-01"


def test_all_ai_context_sample_helpers_mask_sensitive_values():
    profile = DatasetProfile(
        rows=1,
        columns=1,
        duplicate_rows=0,
        duplicate_columns=[],
        column_profiles=[
            ColumnProfile(
                name="email",
                inferred_type="text",
                type_confidence=1,
                null_count=0,
                null_pct=0,
                unique_count=1,
                sample_values=["ada@example.com"],
            )
        ],
    )
    df = pd.DataFrame({"email": ["ada@example.com"]})

    assert column_summaries(profile, include_samples=True)[0]["samples"] == [REDACTED]
    assert sample_records(df, 1)[0]["email"] == REDACTED
    assert "email" not in distinct_values(df)
