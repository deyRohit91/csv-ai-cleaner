import pandas as pd

from app.cleaners.derived import (
    BinNumeric, CalcColumn, CombineColumns, DateParts, ExtractPart, MapValues, SplitColumn,
    derived_output_columns, derived_source_columns,
)
from app.domain.enums import StepType


def make(**columns) -> pd.DataFrame:
    return pd.DataFrame(columns).astype(object)


def values(series) -> list:
    return [None if pd.isna(v) else v for v in series.tolist()]


# ---------------------------------------------------------------- split_column
def test_split_name_into_first_and_last():
    df = make(id=["1", "2", "3", "4"], name=["Rahul Sharma", "Amit Kumar Patel", "Meera", None])
    out = SplitColumn().apply(df, {"column": "name", "into": ["first_name", "last_name"]}).df
    assert list(out.columns) == ["id", "name", "first_name", "last_name"]
    assert values(out["first_name"]) == ["Rahul", "Amit", "Meera", None]
    assert values(out["last_name"]) == ["Sharma", "Kumar Patel", None, None]


def test_split_on_a_custom_separator_and_whitespace():
    out = SplitColumn().apply(make(t=["a-b-c", "x"]), {"column": "t", "into": ["p", "q", "r"], "separator": "-"}).df
    assert values(out["p"]) == ["a", "x"] and values(out["r"]) == ["c", None]
    spaced = SplitColumn().apply(make(t=["a   b"]), {"column": "t", "into": ["p", "q"]}).df
    assert values(spaced["q"]) == ["b"]


def test_split_trims_stray_separators_and_keeps_sentinel_unmapped():
    df = make(tags=[",Ownership", "Teamwork, ,Ownership", "No Tag"])
    out = SplitColumn().apply(
        df,
        {
            "column": "tags",
            "into": ["tag_1", "tag_2", "tag_3"],
            "separator": ",",
            "strip_chars": ", ",
            "ignore_empty": True,
            "empty_values": ["No Tag"],
        },
    ).df

    assert values(out["tag_1"]) == ["Ownership", "Teamwork", None]
    assert values(out["tag_2"]) == [None, "Ownership", None]
    assert values(out["tag_3"]) == [None, None, None]


def test_split_overwrites_existing_named_output_columns():
    df = make(
        tags=["A, B"],
        tag_1=["old"],
        tag_2=["old"],
    )
    out = SplitColumn().apply(
        df,
        {
            "column": "tags", "into": ["tag_1", "tag_2"], "separator": ",",
            "replace_existing": True,
        },
    ).df

    assert values(out["tag_1"]) == ["A"]
    assert values(out["tag_2"]) == ["B"]


def test_split_skips_bad_input():
    df = make(t=["a b"])
    assert SplitColumn().apply(df, {"column": "t", "into": ["only_one"]}).skipped
    assert SplitColumn().apply(df, {"column": "t", "into": ["a", "a"]}).skipped
    assert SplitColumn().apply(df, {"column": "ghost", "into": ["a", "b"]}).skipped
    assert SplitColumn().apply(df, {"column": "t", "into": ["t", "b"]}).skipped  # t already exists
    assert SplitColumn().apply(df, {
        "column": "t", "into": ["a", "b"], "empty_values": [""],
    }).skipped


# ----------------------------------------------------------------- date_parts
def test_date_parts():
    df = pd.DataFrame({"d": pd.to_datetime(["2024-01-05", "2024-04-07", None])})
    out = DateParts().apply(df, {"column": "d", "parts": ["year", "month", "month_name", "weekday", "quarter", "is_weekend", "day"]}).df
    assert list(out.columns) == ["d", "d_year", "d_month", "d_month_name", "d_weekday", "d_quarter", "d_is_weekend", "d_day"]
    assert values(out["d_year"]) == [2024, 2024, None]
    assert values(out["d_month_name"]) == ["January", "April", None]
    assert values(out["d_weekday"]) == ["Friday", "Sunday", None]
    assert values(out["d_is_weekend"]) == [False, True, None]
    assert values(out["d_quarter"]) == [1, 2, None]
    assert values(out["d_day"]) == [5, 7, None]


def test_date_parts_defaults_and_text_column_skipped():
    df = pd.DataFrame({"d": pd.to_datetime(["2024-01-05"])})
    assert list(DateParts().apply(df, {"column": "d"}).df.columns) == ["d", "d_year", "d_month", "d_weekday"]
    skipped = DateParts().apply(make(d=["05/01/2024"]), {"column": "d"})
    assert skipped.skipped and "cast_type" in skipped.note


# --------------------------------------------------------------- extract_part
def test_extract_email_parts_and_numbers():
    df = make(e=["rahul@Gmail.com", "Contact: priya.v@company.in now", "no email", None])
    out = ExtractPart().apply(df, {"column": "e", "kind": "email_domain"}).df
    assert values(out["e_email_domain"]) == ["gmail.com", "company.in", None, None]
    user = ExtractPart().apply(df, {"column": "e", "kind": "email_user", "output": "who"}).df
    assert values(user["who"]) == ["rahul", "priya.v", None, None]

    amounts = ExtractPart().apply(make(t=["Rs. 1,200.50 paid", "paid -30", "nothing"]),
                                  {"column": "t", "kind": "first_number"}).df
    assert values(amounts["t_first_number"]) == [1200.5, -30.0, None]


def test_extract_url_and_words():
    df = make(t=["see https://www.example.co.uk/page", "visit www.test.org today", "plain text"])
    assert values(ExtractPart().apply(df, {"column": "t", "kind": "url_domain"}).df["t_url_domain"]) == [
        "example.co.uk", "test.org", None]
    words = ExtractPart().apply(make(t=["  Hello big world "]), {"column": "t", "kind": "first_word"}).df
    last = ExtractPart().apply(make(t=["  Hello big world "]), {"column": "t", "kind": "last_word"}).df
    assert values(words["t_first_word"]) == ["Hello"] and values(last["t_last_word"]) == ["world"]
    assert ExtractPart().apply(df, {"column": "t", "kind": "nope"}).skipped


# ----------------------------------------------------------------- bin_numeric
def test_bin_with_edges_and_default_labels():
    df = make(age=["5", "18", "30", "70", "130", None, "abc"])
    out = BinNumeric().apply(df, {"column": "age", "edges": [0, 18, 35, 65, 120]})
    assert values(out.df["age_group"]) == ["0-18", "0-18", "18-35", "65-120", None, None, None]
    assert "1 value(s) fall outside" in out.note


def test_bin_with_labels_and_output_name():
    df = make(amt=["50", "1,500", "9000"])
    out = BinNumeric().apply(df, {"column": "amt", "edges": [0, 1000, 5000, 10000],
                                  "labels": ["low", "mid", "high"], "output": "band"}).df
    assert values(out["band"]) == ["low", "mid", "high"]


def test_bin_by_quantiles():
    df = pd.DataFrame({"n": [1, 2, 3, 4, 5, 6, 7, 8]}).astype(object)
    out = BinNumeric().apply(df, {"column": "n", "quantiles": 4}).df
    assert values(out["n_group"]) == ["Q1", "Q1", "Q2", "Q2", "Q3", "Q3", "Q4", "Q4"]


def test_bin_by_quantiles_validates_and_uses_optional_output_name():
    df = pd.DataFrame({"n": [1, 2, 3, 4, 5, 6, 7, 8]}).astype(object)
    for output in ("", "  ", 123):
        assert BinNumeric().apply(
            df, {"column": "n", "quantiles": 4, "output": output},
        ).skipped

    out = BinNumeric().apply(
        df, {"column": "n", "quantiles": 4, "output": "quartile"},
    ).df
    assert values(out["quartile"]) == ["Q1", "Q1", "Q2", "Q2", "Q3", "Q3", "Q4", "Q4"]


def test_bin_skips_bad_input():
    df = make(a=["1", "2"])
    assert BinNumeric().apply(df, {"column": "a"}).skipped
    assert BinNumeric().apply(df, {"column": "a", "edges": [0, 5], "quantiles": 2}).skipped
    assert BinNumeric().apply(df, {"column": "a", "edges": [5, 0]}).skipped
    assert BinNumeric().apply(df, {"column": "a", "edges": [0, 5], "labels": ["x", "y"]}).skipped
    assert BinNumeric().apply(make(a=["x", "y"]), {"column": "a", "quantiles": 2}).skipped
    assert BinNumeric().apply(make(a=["3", "3", "3"]), {"column": "a", "quantiles": 3}).skipped


# ------------------------------------------------------------ combine_columns
def test_combine_columns_skips_empty_parts():
    df = make(a=["Rahul", "Priya", None], b=["Sharma", None, None], c=["x", "y", "z"])
    out = CombineColumns().apply(df, {"columns": ["a", "b"], "output": "full", "separator": " "}).df
    assert list(out.columns) == ["a", "b", "full", "c"]
    assert values(out["full"]) == ["Rahul Sharma", "Priya", None]


def test_combine_numbers_and_dates():
    df = pd.DataFrame({"id": pd.array([1, 2], dtype="Int64"), "d": pd.to_datetime(["2024-01-05", "2024-02-06"])})
    out = CombineColumns().apply(df, {"columns": ["id", "d"], "output": "key", "separator": "|"}).df
    assert values(out["key"]) == ["1|2024-01-05", "2|2024-02-06"]


# ----------------------------------------------------------------- calc_column
def test_calc_between_columns_and_with_a_number():
    df = make(price=["10", "2,500", "x"], qty=["3", "2", "1"])
    out = CalcColumn().apply(df, {"left": "price", "op": "multiply", "right_column": "qty", "output": "total"}).df
    assert list(out.columns) == ["price", "qty", "total"]
    assert values(out["total"]) == [30.0, 5000.0, None]
    tax = CalcColumn().apply(df, {"left": "price", "op": "multiply", "right_value": 1.18, "output": "gross"}).df
    assert values(tax["gross"])[:2] == [11.8, 2950.0]


def test_calc_divide_by_zero_gives_empty():
    df = make(a=["10", "5"], b=["2", "0"])
    out = CalcColumn().apply(df, {"left": "a", "op": "divide", "right_column": "b", "output": "ratio"}).df
    assert values(out["ratio"]) == [5.0, None]
    assert CalcColumn().apply(df, {"left": "a", "op": "divide", "right_value": 0, "output": "r"}).skipped


def test_calc_skips_bad_input():
    df = make(a=["1"], b=["2"])
    assert CalcColumn().apply(df, {"left": "a", "op": "pow", "right_value": 2, "output": "x"}).skipped
    assert CalcColumn().apply(df, {"left": "a", "op": "add", "output": "x"}).skipped
    assert CalcColumn().apply(df, {"left": "a", "op": "add", "right_value": 2, "right_column": "b", "output": "x"}).skipped
    assert CalcColumn().apply(df, {"left": "a", "op": "add", "right_value": 2}).skipped
    assert CalcColumn().apply(df, {"left": "a", "op": "add", "right_value": 2, "output": "a"}).skipped


# ------------------------------------------------------------------ map_values
def test_map_values_ignores_case_and_spaces_and_uses_default():
    df = make(city=["Mumbai", " delhi ", "PUNE", "Paris", None])
    params = {"column": "city", "mapping": {"Mumbai": "West", "Pune": "West", "Delhi": "North"},
              "default": "Other", "output": "region"}
    result = MapValues().apply(df, params)
    assert values(result.df["region"]) == ["West", "North", "West", "Other", None]
    assert "1 had no match" in result.note and list(result.df.columns) == ["city", "region"]


def test_map_values_unmatched_stay_empty_without_default():
    out = MapValues().apply(make(c=["a", "b"]), {"column": "c", "mapping": {"a": "A"}, "output": "o"}).df
    assert values(out["o"]) == ["A", None]


def test_map_values_can_refresh_an_existing_output():
    out = MapValues().apply(
        make(c=["No Citation", "Thanks"]),
        {
            "column": "c", "mapping": {"No Citation": "No"}, "default": "Yes",
            "output": "has_citation", "replace_existing": True,
        },
    )
    assert values(out.df["has_citation"]) == ["No", "Yes"]


def test_map_values_supports_numeric_categories():
    df = pd.DataFrame({"nominator_user_id": pd.array([0, 719, None], dtype="Int64")})
    out = MapValues().apply(
        df,
        {
            "column": "nominator_user_id", "mapping": {"0": "System"},
            "default": "Employee", "output": "nominator_type",
        },
    )
    assert values(out.df["nominator_type"]) == ["System", "Employee", None]


def test_extract_part_keeps_configured_sentinel_empty_when_refreshing():
    out = ExtractPart().apply(
        make(citation=["No Citation", "A long citation"]),
        {
            "column": "citation", "kind": "first_word", "output": "citation_first_word",
            "empty_values": ["No Citation"], "replace_existing": True,
        },
    )
    assert values(out.df["citation_first_word"]) == [None, "A"]


def test_map_values_skips_bad_input():
    df = make(c=["a"])
    assert MapValues().apply(df, {"column": "c", "mapping": {}, "output": "o"}).skipped
    assert MapValues().apply(df, {"column": "c", "mapping": {"a": 1}, "output": "o"}).skipped
    assert MapValues().apply(df, {"column": "c", "mapping": {"a": "A"}}).skipped
    assert MapValues().apply(df, {"column": "c", "mapping": {"a": "A"}, "output": "c"}).skipped


# ------------------------------------------------------------- name bookkeeping
def test_output_and_source_columns_match_what_the_cleaners_add():
    cases = [
        (StepType.split_column, {"column": "n", "into": ["a", "b"]}),
        (StepType.date_parts, {"column": "d", "parts": ["year", "quarter"]}),
        (StepType.extract_part, {"column": "e", "kind": "email_domain"}),
        (StepType.bin_numeric, {"column": "x", "edges": [0, 1, 2]}),
        (StepType.combine_columns, {"columns": ["a", "b"], "output": "ab"}),
        (StepType.calc_column, {"left": "a", "op": "add", "right_value": 1, "output": "c"}),
        (StepType.map_values, {"column": "k", "mapping": {"a": "A"}, "output": "m"}),
    ]
    expected = {
        StepType.split_column: ["a", "b"], StepType.date_parts: ["d_year", "d_quarter"],
        StepType.extract_part: ["e_email_domain"], StepType.bin_numeric: ["x_group"],
        StepType.combine_columns: ["ab"], StepType.calc_column: ["c"], StepType.map_values: ["m"],
    }
    for kind, params in cases:
        assert derived_output_columns(kind, params) == expected[kind]
    assert derived_source_columns(StepType.combine_columns, cases[4][1]) == ["a", "b"]
    assert derived_source_columns(StepType.calc_column, {"left": "a", "right_column": "b"}) == ["a", "b"]
    assert derived_source_columns(StepType.split_column, cases[0][1]) == ["n"]


def test_new_column_goes_after_the_last_source_column():
    df = make(a=["x"], b=["y"], c=["z"])
    out = CombineColumns().apply(df, {"columns": ["a", "b"], "output": "ab"}).df
    assert list(out.columns) == ["a", "b", "ab", "c"]