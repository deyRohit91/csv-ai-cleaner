from app.domain.enums import StepType
from app.schemas.dataset import ColumnProfile, DatasetProfile
from app.services.finding_service import FindingService


def test_findings_report_data_issues_and_only_suggest_safe_actions():
    profile = DatasetProfile(
        rows=10,
        columns=4,
        duplicate_rows=2,
        duplicate_columns=[["name", "name_copy"]],
        column_profiles=[
            ColumnProfile(
                name="age", inferred_type="integer", type_confidence=1.0,
                null_count=2, null_pct=20, unique_count=4, sample_values=["18", "25", "34"],
            ),
            ColumnProfile(
                name="account_number", inferred_type="integer", type_confidence=1.0,
                null_count=0, null_pct=0, unique_count=10, sample_values=["001", "002"],
            ),
            ColumnProfile(
                name="comment", inferred_type="text", type_confidence=1.0,
                null_count=6, null_pct=60, unique_count=3, sample_values=["ok", "good"],
            ),
        ],
    )

    findings = FindingService.detect(profile)
    by_code_and_column = {(finding.code, finding.column): finding for finding in findings}

    duplicates = by_code_and_column[("duplicate_rows", None)]
    assert duplicates.affected_rows == 2
    assert duplicates.suggested_step is None
    assert "stable key or timestamp" in duplicates.description
    assert by_code_and_column[("duplicate_columns", None)].affected_columns == ["name", "name_copy"]
    missing = by_code_and_column[("missing_values", "comment")]
    assert missing.severity == "high"
    assert missing.suggested_step is None
    age_cast = by_code_and_column[("type_cast", "age")].suggested_step
    assert age_cast is not None
    assert age_cast.type == StepType.cast_type
    assert age_cast.params == {"column": "age", "to": "integer"}
    assert ("type_cast", "account_number") not in by_code_and_column
