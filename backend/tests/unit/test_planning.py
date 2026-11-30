from pathlib import Path

import pandas as pd

from app.domain.enums import StepType
from app.services.planning_service import PlanningService
from app.services.profiling_service import ProfilingService

FIXTURE = Path(__file__).parents[1] / "fixtures" / "messy_sales.csv"


def test_planner_on_messy_file():
    df = pd.read_csv(FIXTURE, dtype=str, keep_default_na=False)
    profile = ProfilingService().profile(df)
    plan = PlanningService().build_plan(df, profile)

    types = [step.type for step in plan.steps]
    assert StepType.snake_case_headers in types
    assert StepType.drop_duplicate_columns in types
    assert StepType.drop_blank_columns in types
    assert StepType.drop_duplicate_rows not in types

    casts = {s.params["column"]: s.params["to"] for s in plan.steps if s.type == StepType.cast_type}
    assert casts.get("order_date") == "date"
    assert casts.get("amount_rs") == "integer"
    assert "phone" not in casts and "order_id" not in casts  # identifiers stay text


def test_planner_does_not_guess_ambiguous_date_order():
    df = pd.DataFrame({"start_date": ["05/06/2024", "07/08/2024"]})
    profile = ProfilingService().profile(df)

    plan = PlanningService().build_plan(df, profile)

    assert not any(
        step.type == StepType.cast_type and step.params["column"] == "start_date"
        for step in plan.steps
    )