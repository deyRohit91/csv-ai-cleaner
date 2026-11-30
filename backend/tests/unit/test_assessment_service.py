import pandas as pd

from app.services.assessment_service import AssessmentService
from app.services.profiling_service import ProfilingService


def assess(frame: pd.DataFrame):
    profile = ProfilingService().profile(frame)
    return AssessmentService().assess(frame, profile)


def test_clean_data_has_no_automatic_cleaning_plan_finding():
    result = assess(pd.DataFrame({
        "customer_id": ["001", "002", "003"],
        "name": ["Alice", "Bob", "Carol"],
    }))

    assert result.verdict == "clean"
    assert result.issues == []


def test_small_header_issue_is_minor():
    result = assess(pd.DataFrame({"Customer Name": ["Alice", "Bob"]}))

    assert result.verdict == "minor"
    assert [issue.code for issue in result.issues] == ["header_format"]


def test_material_duplicate_rate_requires_cleaning():
    result = assess(pd.DataFrame({"name": ["Alice"] * 10}))

    assert result.verdict == "needs_cleaning"
    assert any(issue.code == "duplicate_rows" and issue.severity == "major" for issue in result.issues)


def test_ambiguous_date_format_is_reported_for_confirmation():
    result = assess(pd.DataFrame({"start_date": ["05/06/2024", "07/08/2024"]}))

    issue = next(issue for issue in result.issues if issue.code == "ambiguous_date_format")
    assert issue.affected_columns == ["start_date"]
    assert "Confirm the intended order" in issue.description


def test_type_suggestion_reports_unconvertible_values():
    result = assess(pd.DataFrame({
        "amount": [str(value) for value in range(19)] + ["oops"],
    }))

    issue = next(issue for issue in result.issues if issue.code == "type_conversion")
    assert issue.convertible_rows == 19
    assert issue.unconvertible_rows == 1
    assert issue.unconvertible_examples == ["oops"]
