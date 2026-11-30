import json
from dataclasses import dataclass

import pandas as pd
import pytest

from app.ai.llm import LLMClient
from app.cleaners.derived import (
    BinNumeric, CalcColumn, CombineColumns, DateParts, ExtractPart, MapValues, SplitColumn,
)
from app.cleaners.text_analytics import CountItems, ExtractKeywords, SentimentScores, TextStats
from app.exceptions.ai_errors import AIInvalidResponse
from app.exceptions.domain_errors import InvalidPlan
from app.schemas.columns import AppendRequest
from app.schemas.dataset import ColumnProfile, DatasetProfile
from app.schemas.plan import CleaningPlan
from app.services.chat_service import ChatService
from app.services.column_service import ColumnService

CLEANERS = {c.step_type: c for c in (
    SplitColumn(), DateParts(), ExtractPart(), BinNumeric(), CombineColumns(), CalcColumn(), MapValues(),
    TextStats(), SentimentScores(), ExtractKeywords(), CountItems(),
)}
NAMES = ["id", "full_name", "email", "order_date", "amount", "city"]


def after_frame() -> pd.DataFrame:
    return pd.DataFrame({
        "id": ["1", "2", "3", "4", "5"],
        "full_name": ["Rahul Sharma", "Priya Verma", "Amit Kumar Patel", "Sneha Iyer", "Karan Singh"],
        "email": ["rahul@gmail.com", "priya@company.in", "amit@gmail.com", "sneha@yahoo.com", "karan@company.in"],
        "order_date": pd.to_datetime(["2024-01-05", "2024-01-07", "2024-01-12", "2024-01-15", "2024-01-20"]),
        "amount": pd.array([1200, 850, 2300, 1500, 3100], dtype="Int64"),
        "city": ["Mumbai", "Delhi", "Mumbai", "Chennai", "Delhi"],
    })


@dataclass
class FakeFrame:
    df: pd.DataFrame

    @property
    def columns(self):
        return [str(c) for c in self.df.columns]

    @property
    def n(self):
        return len(self.df)


class FakeRows:
    def __init__(self, df=None, fail=False):
        self.df, self.fail, self.calls = df if df is not None else after_frame(), fail, 0

    def frame_for(self, dataset_id, source):
        self.calls += 1
        if self.fail:
            raise RuntimeError("boom")
        return FakeFrame(self.df)


class FakeMeta:
    def __init__(self):
        cols = [ColumnProfile(name=n, inferred_type="text", type_confidence=1.0, null_count=0, null_pct=0.0,
                              unique_count=3, sample_values=["x"]) for n in NAMES]
        profile = DatasetProfile(rows=5, columns=6, duplicate_rows=0, duplicate_columns=[], column_profiles=cols)
        self.record = {"id": "d1", "profile": profile.model_dump()}
        self.messages = []

    def get_dataset(self, dataset_id):
        return self.record if dataset_id == "d1" else None

    def list_chat_messages(self, dataset_id, limit=200):
        return self.messages[-limit:]

    def add_chat_message(self, dataset_id, role, content, plan_version=None, token_usage=None):
        self.messages.append({"role": role, "content": content, "token_usage": token_usage})


class FakePlans:
    def __init__(self):
        self.versions = [CleaningPlan(version=1, steps=[])]
        self.notes = [""]

    def get(self, dataset_id):
        return self.versions[-1]

    def save(self, dataset_id, plan, note=""):
        saved = CleaningPlan(version=len(self.versions) + 1, steps=plan.steps)
        self.versions.append(saved)
        self.notes.append(note)
        return saved


class FakeLLM(LLMClient):
    model = "fake"

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def chat_json(self, system, user):
        self.calls.append((system, json.loads(user)))
        return self.answers.pop(0)


def run_plan(df: pd.DataFrame, steps) -> pd.DataFrame:
    for step in steps:
        outcome = CLEANERS[step.type].apply(df, step.params)
        assert not outcome.skipped, (step.type, outcome.note)
        df = outcome.df
    return df


SUGGESTIONS = {
    "summary": "Split names, parse dates and group cities.",
    "suggestions": [
        {"type": "split_column", "params": {"column": "full_name", "into": ["first_name", "last_name"]},
         "reason": "Separate first and last names"},
        {"type": "extract_part", "params": {"column": "email", "kind": "email_domain"}, "reason": "Email provider"},
        {"type": "date_parts", "params": {"column": "order_date", "parts": ["year", "weekday"]}, "reason": "Trends"},
        {"type": "bin_numeric", "params": {"column": "amount", "edges": [0, 1000, 2000, 5000]},
         "reason": "Order size bands"},
        {"type": "map_values", "params": {"column": "city", "output": "region",
                                          "mapping": {"Mumbai": "West", "Delhi": "North", "Chennai": "South"}},
         "reason": "Group cities into regions"},
        {"type": "date_parts", "params": {"column": "ghost"}, "reason": "bad column"},
        {"type": "magic_column", "params": {}, "reason": "unknown type"},
        {"type": "drop_column", "params": {"column": "city"}, "reason": "not a column-adding step"},
        {"type": "split_column", "params": {"column": "full_name", "into": ["first_name", "x"]},
         "reason": "name already taken by the first suggestion"},
    ],
}


def column_service(llm):
    return ColumnService(FakeMeta(), llm, FakePlans(), FakeRows())


def test_suggest_validates_every_suggestion_and_explains_skips():
    llm = FakeLLM(SUGGESTIONS)
    result = column_service(llm).suggest("d1")
    assert [s.type.value for s in result.suggestions] == [
        "split_column", "extract_part", "date_parts", "bin_numeric", "map_values"]
    assert [s.key for s in result.suggestions] == ["g1", "g2", "g3", "g4", "g5"]
    assert result.suggestions[0].new_columns == ["first_name", "last_name"]
    assert result.suggestions[2].new_columns == ["order_date_year", "order_date_weekday"]
    assert len(result.warnings) == 4
    assert any("does not add a column" in w for w in result.warnings)
    assert any("already exist" in w for w in result.warnings)
    assert result.summary.startswith("Split names")


def test_suggest_sends_types_and_distinct_values_to_the_ai():
    llm = FakeLLM(SUGGESTIONS)
    column_service(llm).suggest("d1")
    prompt = llm.calls[0][1]
    assert prompt["column_types"]["order_date"] == "date"
    assert prompt["column_types"]["amount"] == "integer"
    assert prompt["column_types"]["city"] == "text"
    assert sorted(prompt["distinct_values"]["city"]) == ["Chennai", "Delhi", "Mumbai"]
    assert prompt["sample_rows"][0]["order_date"] == "2024-01-05"
    assert prompt["sample_rows"][0]["amount"] == 1200
    assert prompt["columns_after_current_plan"] == NAMES


def test_suggest_handles_an_empty_answer_and_a_broken_one():
    result = column_service(FakeLLM({"summary": "", "suggestions": []})).suggest("d1")
    assert result.suggestions == [] and "no new columns" in result.summary
    with pytest.raises(AIInvalidResponse):
        column_service(FakeLLM({"summary": "x"})).suggest("d1")


def test_accepted_suggestions_really_create_the_promised_columns():
    llm = FakeLLM(SUGGESTIONS)
    service = column_service(llm)
    result = service.suggest("d1")
    saved = service.append("d1", AppendRequest(
        steps=[{"type": s.type, "params": s.params, "reason": s.reason} for s in result.suggestions],
        note="Added AI columns"))
    assert saved.version == 2 and len(saved.steps) == 5
    assert len({s.id for s in saved.steps}) == 5
    assert service.plans.notes[-1] == "Added AI columns"

    out = run_plan(after_frame(), saved.steps)
    promised = [c for s in result.suggestions for c in s.new_columns]
    assert all(c in out.columns for c in promised)
    assert list(out.columns) == [
        "id", "full_name", "first_name", "last_name", "email", "email_email_domain", "order_date",
        "order_date_year", "order_date_weekday", "amount", "amount_group", "city", "region"]
    assert out["first_name"].tolist() == ["Rahul", "Priya", "Amit", "Sneha", "Karan"]
    assert out["last_name"].tolist()[2] == "Kumar Patel"
    assert out["email_email_domain"].tolist() == ["gmail.com", "company.in", "gmail.com", "yahoo.com", "company.in"]
    assert out["order_date_weekday"].tolist() == ["Friday", "Sunday", "Friday", "Monday", "Saturday"]
    assert out["amount_group"].tolist() == ["1000-2000", "0-1000", "2000-5000", "1000-2000", "2000-5000"]
    assert out["region"].tolist() == ["West", "North", "West", "South", "North"]


def test_append_rejects_everything_when_one_step_is_bad():
    service = column_service(FakeLLM())
    request = AppendRequest(steps=[
        {"type": "split_column", "params": {"column": "full_name", "into": ["a", "b"]}},
        {"type": "date_parts", "params": {"column": "ghost"}},
        {"type": "drop_column", "params": {"column": "city"}},
    ])
    with pytest.raises(InvalidPlan) as info:
        service.append("d1", request)
    assert len(info.value.details["problems"]) == 2
    assert len(service.plans.versions) == 1  # nothing was saved


def test_append_lets_a_later_step_use_a_column_from_an_earlier_one():
    service = column_service(FakeLLM())
    saved = service.append("d1", AppendRequest(steps=[
        {"type": "split_column", "params": {"column": "full_name", "into": ["first_name", "last_name"]}},
        {"type": "extract_part", "params": {"column": "first_name", "kind": "first_word", "output": "initial_word"}},
    ]))
    assert len(saved.steps) == 2


# ----------------------------------------------------------------------- chat
def chat_service(llm, rows=None):
    return ChatService(FakeMeta(), llm, FakePlans(), rows if rows is not None else FakeRows())


def test_chat_adds_new_column_steps_and_sees_types_and_values():
    llm = FakeLLM({"reply": "Done.", "operations": [
        {"op": "add", "step": {"type": "date_parts", "params": {"column": "order_date", "parts": ["month_name"]}}},
        {"op": "add", "step": {"type": "map_values", "params": {
            "column": "city", "output": "region", "mapping": {"Mumbai": "West"}, "default": "Other"}}},
        {"op": "add", "step": {"type": "drop_rows_where", "params": {
            "column": "region", "op": "equals", "value": "Other"}}},
    ]})
    service = chat_service(llm)
    result = service.chat("d1", "group cities by region and add the month name")
    assert result.changed and len(result.applied) == 3 and result.rejected == []
    prompt = llm.calls[0][1]
    assert prompt["column_types"]["order_date"] == "date"
    assert "Mumbai" in prompt["distinct_values"]["city"]


def test_chat_rejects_new_column_steps_that_clash_or_miss_columns():
    llm = FakeLLM({"reply": "ok", "operations": [
        {"op": "add", "step": {"type": "split_column", "params": {"column": "full_name", "into": ["city", "x"]}}},
        {"op": "add", "step": {"type": "calc_column", "params": {
            "left": "amount", "op": "multiply", "right_column": "quantity", "output": "total"}}},
        {"op": "add", "step": {"type": "bin_numeric", "params": {"column": "amount"}}},
    ]})
    result = chat_service(llm).chat("d1", "do some things")
    assert not result.changed and len(result.rejected) == 3
    assert "already exist" in result.rejected[0]
    assert "quantity" in result.rejected[1]


def test_chat_still_works_when_the_data_cannot_be_loaded():
    llm = FakeLLM({"reply": "Fine.", "operations": []})
    result = chat_service(llm, rows=FakeRows(fail=True)).chat("d1", "hello")
    assert result.reply == "Fine." and "column_types" not in llm.calls[0][1]


def test_chat_update_can_change_a_new_columns_step():
    llm = FakeLLM(
        {"reply": "a", "operations": [{"op": "add", "step": {
            "type": "bin_numeric", "params": {"column": "amount", "edges": [0, 1000, 5000]}}}]},
        {"reply": "b", "operations": []},
    )
    service = chat_service(llm)
    first = service.chat("d1", "band the amounts")
    step_id = first.plan.steps[0].id
    llm.answers.insert(0, {"reply": "c", "operations": [
        {"op": "update", "id": step_id, "params": {"edges": [0, 500, 1000, 5000], "output": "size"}}]})
    second = service.chat("d1", "use more bands and call it size")
    assert second.changed and second.plan.steps[0].params["output"] == "size"


def test_suggestions_that_do_not_fit_the_column_type_are_skipped_with_a_reason():
    llm = FakeLLM({"summary": "x", "suggestions": [
        {"type": "date_parts", "params": {"column": "city"}, "reason": "wrong"},
        {"type": "sentiment", "params": {"column": "amount"}, "reason": "wrong"},
        {"type": "split_column", "params": {"column": "order_date", "into": ["a", "b"]}, "reason": "wrong"},
        {"type": "date_parts", "params": {"column": "order_date", "parts": ["year"]}, "reason": "right"},
    ]})
    result = column_service(llm).suggest("d1")
    assert [s.type.value for s in result.suggestions] == ["date_parts"]
    assert len(result.warnings) == 3
    assert any("not a date" in w for w in result.warnings)
    assert any("needs text" in w for w in result.warnings)


def test_append_also_checks_column_types():
    service = column_service(FakeLLM())
    with pytest.raises(InvalidPlan):
        service.append("d1", AppendRequest(steps=[{"type": "date_parts", "params": {"column": "city"}}]))


def test_type_check_ignores_columns_created_earlier_in_the_batch():
    service = column_service(FakeLLM())
    saved = service.append("d1", AppendRequest(steps=[
        {"type": "split_column", "params": {"column": "full_name", "into": ["first_name", "last_name"]}},
        {"type": "sentiment", "params": {"column": "first_name"}},
    ]))
    assert len(saved.steps) == 2