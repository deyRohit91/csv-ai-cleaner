import pandas as pd

from app.cleaners.duplicates import DropDuplicateColumns, DropDuplicateRows
from app.cleaners.nulls import FillNulls, NormalizeNulls
from app.cleaners.structure import DropBlankColumns, DropBlankRows, SnakeCaseHeaders
from app.cleaners.text import ChangeCase, DecodeEscapedText, TrimWhitespace
from app.cleaners.types import CastType


def make(**columns) -> pd.DataFrame:
    return pd.DataFrame(columns).astype(object)


def test_snake_case_headers():
    out = SnakeCaseHeaders().apply(make(**{"Cust Nm": ["a"], "Email ID": ["b"]}), {}).df
    assert list(out.columns) == ["cust_nm", "email_id"]


def test_normalize_nulls():
    out = NormalizeNulls().apply(make(a=["x", "N/A", "-", "", " null "]), {}).df
    assert out["a"].isna().sum() == 4


def test_trim_whitespace():
    out = TrimWhitespace().apply(make(a=["  a   b ", "c"]), {}).df
    assert out["a"].tolist() == ["a b", "c"]


def test_decode_escaped_text_handles_double_backslashes_and_surrogate_pairs():
    df = make(citation=[r"  Winner\\u2019s\\nawarded   \\uD83C\\uDFC6 \\u2014  ", None])
    out = DecodeEscapedText().apply(df, {"column": "citation"}).df
    assert out["citation"].tolist() == ["Winner's awarded 🏆 —", None]


def test_decode_escaped_text_can_remove_surrogates_and_normalize_nonbreaking_spaces():
    df = make(citation=[r"Winner\\u2019s\\u00A0award\\nemoji \\uD83D\\uDE0A"])

    out = DecodeEscapedText().apply(
        df, {"column": "citation", "remove_emoji_codes": True}
    ).df

    assert out["citation"].tolist() == ["Winner's award emoji"]


def test_decode_escaped_text_rejects_non_boolean_emoji_option():
    result = DecodeEscapedText().apply(
        make(citation=[r"\\uD83D\\uDE0A"]),
        {"column": "citation", "remove_emoji_codes": "yes"},
    )

    assert result.skipped
    assert "'remove_emoji_codes' must be true or false" in result.note


def test_change_case():
    out = ChangeCase().apply(make(a=["rohit mehta", "ROHIT"]), {"column": "a", "mode": "title"}).df
    assert out["a"].tolist() == ["Rohit Mehta", "Rohit"]


def test_drop_blank_rows_and_columns():
    rows = DropBlankRows().apply(make(a=["1", "", ""], b=["x", "", ""]), {}).df
    assert len(rows) == 1
    cols = DropBlankColumns().apply(make(a=["1", "2"], b=["", ""]), {}).df
    assert list(cols.columns) == ["a"]


def test_drop_duplicate_columns():
    out = DropDuplicateColumns().apply(make(a=["1", "2"], b=["1", "2"], c=["3", "4"]), {}).df
    assert list(out.columns) == ["a", "c"]


def test_drop_duplicate_rows():
    out = DropDuplicateRows().apply(make(a=["1", "1", "2"], b=["x", "x", "y"]), {}).df
    assert len(out) == 2


def test_cast_integer_with_commas():
    result = CastType().apply(make(a=["1,200", "850", None, "abc"]), {"column": "a", "to": "integer"})
    assert str(result.df["a"].dtype) == "Int64"
    assert result.df["a"].iloc[0] == 1200
    assert "1 value" in result.note


def test_cast_date_to_yyyymmdd_integer():
    result = CastType().apply(
        make(dob=["07-07-2020", "13-06-2020", None, "not-a-date"]),
        {
            "column": "dob",
            "to": "integer",
            "integer_format": "yyyymmdd",
            "date_format": "%d-%m-%Y",
        },
    )

    assert str(result.df["dob"].dtype) == "Int64"
    assert result.df["dob"].iloc[:2].tolist() == [20200707, 20200613]
    assert pd.isna(result.df["dob"].iloc[2])
    assert pd.isna(result.df["dob"].iloc[3])
    assert "1 value" in result.note


def test_cast_text_uses_pandas_string_dtype():
    result = CastType().apply(make(dob=["1990-01-02", None]), {"column": "dob", "to": "text"})

    assert str(result.df["dob"].dtype) == "string"
    assert result.df["dob"].iloc[0] == "1990-01-02"
    assert pd.isna(result.df["dob"].iloc[1])


def test_cast_object_uses_pandas_object_dtype():
    source = pd.DataFrame({"city": pd.Series(["Mumbai", "Delhi"], dtype="string")})
    result = CastType().apply(source, {"column": "city", "to": "object"})

    assert str(result.df["city"].dtype) == "object"
    assert result.df["city"].tolist() == ["Mumbai", "Delhi"]


def test_cast_date_to_formatted_text_preserves_requested_display():
    result = CastType().apply(
        make(dob=["07-07-2020", "13-06-2020", None, "not-a-date"]),
        {
            "column": "dob",
            "to": "text",
            "date_format": "%d-%m-%Y",
            "output_format": "%d/%m/%Y",
        },
    )

    assert str(result.df["dob"].dtype) == "string"
    assert result.df["dob"].iloc[:2].tolist() == ["07/07/2020", "13/06/2020"]
    assert pd.isna(result.df["dob"].iloc[2])
    assert pd.isna(result.df["dob"].iloc[3])
    assert "1 value" in result.note


def test_cast_float_uses_explicit_european_separators():
    result = CastType().apply(
        make(amount=["1.234,56", "20,50", "not a number"]),
        {
            "column": "amount",
            "to": "float",
            "decimal_separator": ",",
            "thousands_separator": ".",
        },
    )

    assert result.df["amount"].iloc[:2].tolist() == [1234.56, 20.5]
    assert pd.isna(result.df["amount"].iloc[2])
    assert "1 value" in result.note


def test_cast_float_rejects_malformed_grouping_with_explicit_locale():
    result = CastType().apply(
        make(amount=["12.34.56,78"]),
        {
            "column": "amount",
            "to": "float",
            "decimal_separator": ",",
            "thousands_separator": ".",
        },
    )

    assert result.skipped
    assert "no numeric values found" in result.note


def test_cast_date_detects_dayfirst():
    result = CastType().apply(make(d=["15/01/2024", "05/02/2024", "2024-03-09"]), {"column": "d", "to": "date"})
    assert result.df["d"].dt.strftime("%Y-%m-%d").tolist() == ["2024-01-15", "2024-02-05", "2024-03-09"]


def test_cast_date_supports_explicit_format():
    result = CastType().apply(
        make(d=["31.12.2024", "01.01.2025"]),
        {"column": "d", "to": "date", "date_format": "%d.%m.%Y"},
    )

    assert result.df["d"].dt.strftime("%Y-%m-%d").tolist() == ["2024-12-31", "2025-01-01"]
    assert "used format %d.%m.%Y" in result.note


def test_cast_date_requires_explicit_order_when_dates_are_ambiguous():
    df = make(d=["05/06/2024", "07/08/2024"])

    implicit = CastType().apply(df, {"column": "d", "to": "date"})
    explicit = CastType().apply(df, {"column": "d", "to": "date", "dayfirst": False})

    assert implicit.skipped
    assert "date order is ambiguous" in implicit.note
    assert explicit.df["d"].dt.strftime("%Y-%m-%d").tolist() == ["2024-05-06", "2024-07-08"]


def test_cast_date_rejects_non_boolean_order_setting():
    result = CastType().apply(make(d=["05/06/2024"]), {"column": "d", "to": "date", "dayfirst": "yes"})

    assert result.skipped
    assert "'dayfirst' must be true or false" in result.note


def test_cast_date_skips_conflicting_date_order_evidence():
    df = make(d=["15/01/2024", "01/15/2024"])

    result = CastType().apply(df, {"column": "d", "to": "date"})

    assert result.skipped
    assert "date order is ambiguous" in result.note


def test_cast_skips_missing_column():
    assert CastType().apply(make(a=["1"]), {"column": "zzz", "to": "integer"}).skipped


def test_fill_nulls_constant():
    out = FillNulls().apply(make(a=["x", None, ""]), {"column": "a", "strategy": "constant", "value": "unknown"}).df
    assert out["a"].tolist() == ["x", "unknown", "unknown"]


def test_fill_nulls_current_date_requires_and_uses_materialized_date():
    df = make(start_date=["2024-01-01", None])
    cleaner = FillNulls()

    missing_as_of = cleaner.apply(df, {"column": "start_date", "strategy": "current_date"})
    filled = cleaner.apply(
        df,
        {"column": "start_date", "strategy": "current_date", "as_of": "2025-02-03"},
    )

    assert missing_as_of.skipped
    assert filled.df["start_date"].tolist() == ["2024-01-01", "2025-02-03"]
    assert "2025-02-03" in filled.note


def test_fill_nulls_current_date_rejects_numeric_columns():
    df = pd.DataFrame({"amount": pd.Series([1, None], dtype="Int64")})

    result = FillNulls().apply(
        df,
        {"column": "amount", "strategy": "current_date", "as_of": "2025-02-03"},
    )

    assert result.skipped
    assert "only supports date/time or text columns" in result.note