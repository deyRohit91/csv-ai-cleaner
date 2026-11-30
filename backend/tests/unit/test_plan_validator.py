from pathlib import Path

import pandas as pd

from app.schemas.plan import Step
from app.services.plan_validator import PlanValidator
from app.services.planning_service import PlanningService
from app.services.profiling_service import ProfilingService

FIXTURE = Path(__file__).parents[1] / "fixtures" / "messy_sales.csv"


def build():
    df = pd.read_csv(FIXTURE, dtype=str, keep_default_na=False)
    profile = ProfilingService().profile(df)
    plan = PlanningService().build_plan(df, profile)
    return PlanValidator(profile), plan.steps


def test_tracks_columns_through_the_plan():
    validator, steps = build()
    assert validator.columns_before(steps, 0)[:2] == ["Order ID", "Cust Nm"]
    assert validator.columns_before(steps, len(steps)) == [
        "order_id", "cust_nm", "email_id", "order_date", "amount_rs", "city", "phone", "status",
    ]


def test_rejects_unknown_column():
    validator, steps = build()
    step = Step(id="x", type="change_case", params={"column": "nope", "mode": "title"})
    error = validator.check_step(step, validator.columns_before(steps, len(steps)))
    assert error and "nope" in error


def test_rejects_old_name_after_snake_case():
    validator, steps = build()
    step = Step(id="x", type="change_case", params={"column": "Cust Nm", "mode": "title"})
    assert validator.check_step(step, validator.columns_before(steps, len(steps))) is not None


def test_accepts_valid_fill_nulls():
    validator, steps = build()
    step = Step(id="x", type="fill_nulls", params={"column": "amount_rs", "strategy": "median"})
    assert validator.check_step(step, validator.columns_before(steps, len(steps))) is None


def test_accepts_current_date_fill_and_rejects_invalid_materialized_date():
    validator, steps = build()
    names = validator.columns_before(steps, len(steps))
    valid = Step(
        id="today",
        type="fill_nulls",
        params={"column": "order_date", "strategy": "current_date", "as_of": "2025-02-03"},
    )
    invalid = Step(
        id="today",
        type="fill_nulls",
        params={"column": "order_date", "strategy": "current_date", "as_of": "not-a-date"},
    )

    assert validator.check_step(valid, names) is None
    assert validator.check_step(invalid, names) == "'as_of' must be an ISO date"


def test_rejects_same_numeric_decimal_and_thousands_separator():
    validator, steps = build()
    step = Step(
        id="locale",
        type="cast_type",
        params={
            "column": "amount_rs",
            "to": "float",
            "decimal_separator": ",",
            "thousands_separator": ",",
        },
    )

    assert validator.check_step(step, validator.columns_before(steps, len(steps))) == (
        "decimal and thousands separators must differ"
    )


def test_rejects_bad_cast_target():
    validator, steps = build()
    step = Step(id="x", type="cast_type", params={"column": "amount_rs", "to": "banana"})
    assert validator.check_step(step, validator.columns_before(steps, len(steps))) is not None


def test_accepts_object_cast_target():
    validator, steps = build()
    step = Step(id="x", type="cast_type", params={"column": "city", "to": "object"})
    assert validator.check_step(step, validator.columns_before(steps, len(steps))) is None


def test_validates_date_to_integer_representation():
    validator, steps = build()
    names = validator.columns_before(steps, len(steps))
    valid = Step(
        id="date-integer",
        type="cast_type",
        params={
            "column": "order_date",
            "to": "integer",
            "integer_format": "yyyymmdd",
            "date_format": "%d/%m/%Y",
        },
    )
    missing_format = Step(
        id="date-integer",
        type="cast_type",
        params={"column": "order_date", "to": "integer", "integer_format": "yyyymmdd"},
    )

    assert validator.check_step(valid, names) is None
    assert "date_format' is required" in validator.check_step(missing_format, names)


def test_validates_date_to_formatted_text():
    validator, steps = build()
    names = validator.columns_before(steps, len(steps))
    valid = Step(
        id="date-text",
        type="cast_type",
        params={
            "column": "order_date",
            "to": "text",
            "date_format": "%d/%m/%Y",
            "output_format": "%Y-%m-%d",
        },
    )
    missing_output = Step(
        id="date-text",
        type="cast_type",
        params={"column": "order_date", "to": "text", "date_format": "%d/%m/%Y"},
    )

    assert validator.check_step(valid, names) is None
    assert "must be provided together" in validator.check_step(missing_output, names)


def test_rejects_non_boolean_date_order():
    validator, steps = build()
    step = Step(
        id="x",
        type="cast_type",
        params={"column": "order_date", "to": "date", "dayfirst": "yes"},
    )
    error = validator.check_step(step, validator.columns_before(steps, len(steps)))

    assert error == "'dayfirst' must be true or false"


def test_rejects_rename_collision():
    validator, steps = build()
    step = Step(id="x", type="rename_column", params={"from": "city", "to": "status"})
    assert "already exists" in validator.check_step(step, validator.columns_before(steps, len(steps)))


def test_validates_validation_rules_against_current_columns():
    validator, steps = build()
    step = Step(id="x", type="validate_rows", params={
        "rules": [{"column": "email_id", "kind": "email"}],
    })
    assert validator.check_step(step, validator.columns_before(steps, len(steps))) is None

    invalid = Step(id="x", type="validate_rows", params={
        "rules": [{"column": "missing", "kind": "email"}],
    })
    error = validator.check_step(invalid, validator.columns_before(steps, len(steps)))
    assert error and "missing" in error