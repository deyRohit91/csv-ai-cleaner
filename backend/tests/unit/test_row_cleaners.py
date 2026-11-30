from pathlib import Path

import pandas as pd

from app.cleaners.rows import DropRowsWhere, ReplaceValues, SortRows
from app.schemas.plan import Step
from app.domain.enums import StepType
from app.services.plan_validator import PlanValidator
from app.services.planning_service import PlanningService
from app.services.profiling_service import ProfilingService

FIXTURE = Path(__file__).parents[1] / "fixtures" / "messy_sales.csv"


def make(**columns) -> pd.DataFrame:
    return pd.DataFrame(columns).astype(object)

def values(series) -> list:
    """Turn nan and None into None so tests can compare missing values."""
    return [None if pd.isna(v) else v for v in series.tolist()]


def test_drop_rows_where_missing():
    df = make(a=["1", "2", "3"], b=["x", "", None])
    out = DropRowsWhere().apply(df, {"column": "b", "op": "is_missing"}).df
    assert out["a"].tolist() == ["1"]


def test_drop_rows_where_equals_ignores_case_and_spaces():
    df = make(status=["Cancelled", "delivered", "cancelled "], n=["1", "2", "3"])
    out = DropRowsWhere().apply(df, {"column": "status", "op": "equals", "value": "CANCELLED"}).df
    assert out["n"].tolist() == ["2"]


def test_contains_and_not_contains_never_match_empty_cells():
    df = make(t=["good job", "bad", None, "ok"])
    out = DropRowsWhere().apply(df, {"column": "t", "op": "contains", "value": "bad"}).df
    assert values(out["t"]) == ["good job", None, "ok"]
    out2 = DropRowsWhere().apply(df, {"column": "t", "op": "not_contains", "value": "good"}).df
    assert values(out2["t"]) == ["good job", None]


def test_drop_rows_where_numeric_compare():
    df = make(amt=["1,200", "50", "abc", None])
    out = DropRowsWhere().apply(df, {"column": "amt", "op": "greater_than", "value": 100}).df
    assert values(out["amt"]) == ["50", "abc", None]


def test_drop_rows_where_bad_params_are_skipped():
    df = make(a=["1"])
    assert DropRowsWhere().apply(df, {"column": "zzz", "op": "is_missing"}).skipped
    assert DropRowsWhere().apply(df, {"column": "a", "op": "equals"}).skipped
    assert DropRowsWhere().apply(df, {"column": "a", "op": "wat"}).skipped


def test_replace_values_exact():
    df = make(c=["Bombay", "bombay ", "Delhi"])
    out = ReplaceValues().apply(df, {"column": "c", "find": "bombay", "replace_with": "Mumbai"}).df
    assert out["c"].tolist() == ["Mumbai", "Mumbai", "Delhi"]


def test_replace_values_contains():
    df = make(c=["Rs. 5", "rs. 7"])
    out = ReplaceValues().apply(
        df, {"column": "c", "find": "Rs. ", "replace_with": "", "match": "contains"}).df
    assert out["c"].tolist() == ["5", "7"]


def test_replace_values_can_normalize_regex_matches():
    df = make(tags=["A, ,B,,C", "clean"])
    out = ReplaceValues().apply(
        df,
        {
            "column": "tags",
            "find": r",(?:\s*,)+\s*",
            "replace_with": ", ",
            "match": "contains",
            "regex": True,
        },
    ).df
    assert out["tags"].tolist() == ["A, B, C", "clean"]


def test_replace_values_regex_fullmatch_can_set_junk_to_null():
    df = make(citation=["91", "1001", "real text", None])

    out = ReplaceValues().apply(
        df,
        {
            "column": "citation",
            "find": r"\d+",
            "replace_with": None,
            "match": "regex",
            "regex": True,
        },
    ).df

    assert values(out["citation"]) == [None, None, "real text", None]


def test_replace_values_skips_non_text_columns():
    df = pd.DataFrame({"n": pd.array([1, 2], dtype="Int64")})
    assert ReplaceValues().apply(df, {"column": "n", "find": "1", "replace_with": "2"}).skipped


def test_sort_rows_sorts_numeric_text_columns_and_is_stable():
    df = make(
        receiver=["10", "2", "2", "2"],
        nominator=["1", "3", "2", "2"],
        row=["last", "third", "first", "second"],
    )
    out = SortRows().apply(
        df,
        {"columns": ["receiver", "nominator"], "numeric": True},
    ).df
    assert out["row"].tolist() == ["first", "second", "third", "last"]


def test_sort_rows_skips_invalid_sort_options():
    df = make(id=["2", "1"])
    assert SortRows().apply(df, {"columns": ["id"], "ascending": [True, False]}).skipped
    assert SortRows().apply(df, {"columns": ["id"], "numeric": "yes"}).skipped


def _validator():
    df = pd.read_csv(FIXTURE, dtype=str, keep_default_na=False)
    profile = ProfilingService().profile(df)
    plan = PlanningService().build_plan(df, profile)
    validator = PlanValidator(profile)
    return validator, validator.columns_before(plan.steps, len(plan.steps))


def test_validator_accepts_the_new_steps():
    validator, columns = _validator()
    drop = Step(id="a", type="drop_rows_where", params={"column": "city", "op": "equals", "value": "pune"})
    replace = Step(id="b", type="replace_values",
                   params={"column": "status", "find": "Delivered", "replace_with": "Done"})
    assert validator.check_step(drop, columns) is None
    assert validator.check_step(replace, columns) is None
    decode = Step(id="c", type=StepType.decode_escaped_text, params={"column": "status"})
    sort = Step(id="d", type=StepType.sort_rows, params={"columns": ["city", "status"]})
    assert validator.check_step(decode, columns) is None
    assert validator.check_step(sort, columns) is None


def test_validator_rejects_bad_new_steps():
    validator, columns = _validator()
    bad = [
        Step(id="a", type="drop_rows_where", params={"column": "city", "op": "equals"}),
        Step(id="a", type="drop_rows_where", params={"column": "amount_rs", "op": "greater_than", "value": "lots"}),
        Step(id="a", type="drop_rows_where", params={"column": "ghost", "op": "is_missing"}),
        Step(id="b", type="replace_values", params={"column": "status", "find": "x"}),
        Step(id="c", type=StepType.sort_rows, params={"columns": ["city"], "ascending": [True, False]}),
        Step(id="d", type=StepType.decode_escaped_text, params={"columns": "status"}),
        Step(id="d2", type=StepType.decode_escaped_text,
             params={"column": "status", "remove_emoji_codes": "yes"}),
        Step(id="e", type="replace_values", params={
            "column": "status", "find": ".*", "replace_with": "x", "match": "contains", "regex": True,
        }),
        Step(id="f", type="replace_values", params={
            "column": "status", "find": r"\d+", "replace_with": None, "match": "contains",
        }),
        Step(id="g", type="replace_values", params={
            "column": "status", "find": r"\d+", "replace_with": None,
            "match": "exact", "regex": True,
        }),
    ]
    for step in bad:
        assert validator.check_step(step, columns), step


def test_validator_accepts_nulling_full_cell_regex_matches():
    validator, columns = _validator()
    step = Step(
        id="digits",
        type="replace_values",
        params={
            "column": "status",
            "find": r"\d+",
            "replace_with": None,
            "match": "regex",
            "regex": True,
        },
    )

    assert validator.check_step(step, columns) is None