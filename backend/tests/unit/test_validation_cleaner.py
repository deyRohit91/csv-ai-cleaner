import pandas as pd

from app.cleaners.validation import ValidateRows


def test_validate_rows_keeps_passing_rows_and_records_all_reasons():
    df = pd.DataFrame({
        "email": ["a@example.com", "bad", "c@example.org", None],
        "phone": ["+14155550123", "123", "(415) 555-0123", None],
        "amount": ["10", "120", "50", "unknown"],
        "status": ["ok", "bad", "OK", "ok"],
        "name": ["A", "B", "C", "D"],
    }).astype(object)

    outcome = ValidateRows().apply(df, {"rules": [
        {"column": "email", "kind": "email"},
        {"column": "phone", "kind": "phone"},
        {"column": "amount", "kind": "number_range", "min": 0, "max": 100},
        {"column": "status", "kind": "allowed_values", "values": ["OK"]},
        {"column": "name", "kind": "not_null"},
    ]})

    assert outcome.df["name"].tolist() == ["A", "C"]
    assert outcome.rejected_rows["name"].tolist() == ["B", "D"]
    assert "email: is not a valid email format" in outcome.rejected_rows.iloc[0]["_rejection_reasons"]
    assert "amount: is outside the allowed numeric range" in outcome.rejected_rows.iloc[0]["_rejection_reasons"]


def test_validate_rows_returns_empty_rejections_when_every_row_passes():
    df = pd.DataFrame({"email": ["a@example.com"]}).astype(object)

    outcome = ValidateRows().apply(df, {"rules": [{"column": "email", "kind": "email"}]})

    assert len(outcome.df) == 1
    assert outcome.rejected_rows.empty
    assert "_rejection_reasons" in outcome.rejected_rows.columns


def test_allowed_values_can_be_case_sensitive():
    df = pd.DataFrame({"status": ["A", "a"]}).astype(object)

    outcome = ValidateRows().apply(df, {
        "rules": [{
            "column": "status",
            "kind": "allowed_values",
            "values": ["A", "a"],
            "case_sensitive": True,
        }],
    })

    assert outcome.df["status"].tolist() == ["A", "a"]
