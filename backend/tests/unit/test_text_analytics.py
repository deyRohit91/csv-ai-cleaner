from pathlib import Path

import pandas as pd

from app.cleaners.text_analytics import CountItems, ExtractKeywords, SentimentScores, TextStats
from app.schemas.plan import Step
from app.services.plan_validator import PlanValidator
from app.services.planning_service import PlanningService
from app.services.profiling_service import ProfilingService

FIXTURE = Path(__file__).parents[1] / "fixtures" / "messy_sales.csv"


def make(**columns) -> pd.DataFrame:
    return pd.DataFrame(columns).astype(object)


def values(series) -> list:
    return [None if pd.isna(v) else v for v in series.tolist()]


def test_text_stats_adds_columns_next_to_the_source():
    df = make(id=["1", "2", "3"], fb=["Great phone, fast delivery!", "Late and damaged.", None])
    out = TextStats().apply(df, {"column": "fb", "metrics": ["word_count", "char_count", "exclaim_count"]}).df
    assert list(out.columns) == ["id", "fb", "fb_word_count", "fb_char_count", "fb_exclaim_count"]
    assert values(out["fb_word_count"]) == [4, 3, None]
    assert values(out["fb_exclaim_count"]) == [1, 0, None]
    assert values(out["fb_char_count"])[1] == len("Late and damaged.")


def test_text_stats_default_metrics():
    out = TextStats().apply(make(fb=["hello world"]), {"column": "fb"}).df
    assert list(out.columns) == ["fb", "fb_word_count", "fb_char_count"]


def test_text_stats_treats_configured_sentinels_as_empty():
    out = TextStats().apply(
        make(citation=["No Citation", "A real citation"]),
        {"column": "citation", "metrics": ["char_count"], "empty_values": ["No Citation"]},
    ).df
    assert values(out["citation_char_count"]) == [0, len("A real citation")]


def test_text_stats_can_count_null_text_as_zero():
    out = TextStats().apply(
        make(citation=[None, "A real citation"]),
        {
            "column": "citation",
            "metrics": ["word_count", "char_count", "sentence_count"],
            "word_count_mode": "whitespace",
            "null_as_empty": True,
        },
    ).df

    assert values(out["citation_word_count"]) == [0, 3]
    assert values(out["citation_char_count"]) == [0, len("A real citation")]
    assert values(out["citation_sentence_count"]) == [0, 1]


def test_text_stats_can_recalculate_existing_columns_with_whitespace_word_counts():
    df = make(
        citation=["A citation with 91. 1001", "No Citation"],
        citation_word_count=[0, 0],
        citation_char_count=[0, 0],
        citation_sentence_count=[0, 0],
    )
    out = TextStats().apply(
        df,
        {
            "column": "citation",
            "metrics": ["word_count", "char_count", "sentence_count"],
            "word_count_mode": "whitespace",
            "empty_values": ["No Citation"],
            "replace_existing": True,
        },
    ).df

    assert list(out.columns) == list(df.columns)
    assert values(out["citation_word_count"]) == [5, 0]
    assert values(out["citation_char_count"]) == [len("A citation with 91. 1001"), 0]
    assert values(out["citation_sentence_count"]) == [2, 0]


def test_text_stats_caps_ratio_and_average_word_length():
    out = TextStats().apply(
        make(t=["AB cd"]), {"column": "t", "metrics": ["caps_ratio", "avg_word_length"]}).df
    assert values(out["t_caps_ratio"]) == [0.5]
    assert values(out["t_avg_word_length"]) == [2.0]


def test_sentiment_scores_labels_and_word_counts():
    df = make(t=["I love this, it is great!", "This is terrible and awful", "Received on Monday", None])
    out = SentimentScores().apply(df, {"column": "t"}).df
    assert list(out.columns) == [
        "t", "t_sentiment_score", "t_sentiment_label", "t_positive_words", "t_negative_words",
    ]
    assert values(out["t_sentiment_label"]) == ["positive", "negative", "neutral", None]
    scores = values(out["t_sentiment_score"])
    assert scores[0] > 0.5 and scores[1] < -0.5 and scores[3] is None
    assert values(out["t_positive_words"]) == [2, 0, 0, None]
    assert values(out["t_negative_words"]) == [0, 2, 0, None]


def test_sentiment_outputs_can_be_limited():
    out = SentimentScores().apply(make(t=["great"]), {"column": "t", "outputs": ["label"]}).df
    assert list(out.columns) == ["t", "t_sentiment_label"]


def test_keywords_pick_the_distinctive_words():
    df = make(t=["the delivery was late late", "great phone", "great screen"])
    out = ExtractKeywords().apply(df, {"column": "t", "top_n": 1}).df
    assert values(out["t_keywords"]) == ["late", "phone", "screen"]


def test_keywords_support_custom_stop_words():
    out = ExtractKeywords().apply(
        make(t=["every brief thoughtful and clear"]),
        {"column": "t", "top_n": 2, "stop_words": ["every", "brief"]},
    ).df

    assert values(out["t_keywords"]) == ["clear, thoughtful"]


def test_count_items_for_hashtag_cells():
    df = make(tags=["Resultdriven/,Teamwork/,Ownership", "Ownership", "", None])
    out = CountItems().apply(df, {"column": "tags"}).df
    assert list(out.columns) == ["tags", "tags_count"]
    assert values(out["tags_count"]) == [3, 1, None, None]


def test_count_items_custom_separator_and_output_name():
    out = CountItems().apply(make(t=["a-b-c"]), {"column": "t", "separator": "-", "output": "n"}).df
    assert values(out["n"]) == [3]


def test_count_items_treats_configured_sentinel_as_zero():
    out = CountItems().apply(
        make(tags=["No Tag", "A, B"]),
        {"column": "tags", "empty_values": ["No Tag"]},
    ).df
    assert values(out["tags_count"]) == [0, 2]


def test_count_items_can_count_null_lists_as_zero():
    out = CountItems().apply(
        make(tags=[None, "A, B"]),
        {"column": "tags", "null_as_empty": True},
    ).df

    assert values(out["tags_count"]) == [0, 2]


def test_count_items_refreshes_existing_output_column():
    out = CountItems().apply(
        make(tags=["No Tag", "A, B"], tags_count=[None, 99]),
        {"column": "tags", "empty_values": ["No Tag"], "replace_existing": True},
    )

    assert list(out.df.columns) == ["tags", "tags_count"]
    assert values(out.df["tags_count"]) == [0, 2]
    assert "Updated" in out.note


def test_text_steps_skip_bad_input():
    assert TextStats().apply(make(a=["x"]), {"column": "zzz"}).skipped
    numeric = pd.DataFrame({"n": pd.array([1, 2], dtype="Int64")})
    assert SentimentScores().apply(numeric, {"column": "n"}).skipped
    assert ExtractKeywords().apply(make(t=["hello there"]), {"column": "t", "top_n": 99}).skipped


def test_running_a_text_step_twice_replaces_instead_of_duplicating():
    first = TextStats().apply(make(t=["hello world"]), {"column": "t"}).df
    second = TextStats().apply(first, {"column": "t"}).df
    assert list(second.columns) == list(first.columns)


def _validator():
    df = pd.read_csv(FIXTURE, dtype=str, keep_default_na=False)
    profile = ProfilingService().profile(df)
    plan = PlanningService().build_plan(df, profile)
    return PlanValidator(profile), plan.steps


def test_validator_knows_the_new_text_columns():
    validator, steps = _validator()
    sentiment = Step(id="t1", type="sentiment", params={"column": "status"})
    assert validator.check_step(sentiment, validator.columns_before(steps, len(steps))) is None

    plan = [*steps, sentiment]
    names = validator.columns_before(plan, len(plan))
    assert names[names.index("status") + 1] == "status_sentiment_score"
    follow = Step(id="t2", type="drop_rows_where",
                  params={"column": "status_sentiment_label", "op": "equals", "value": "negative"})
    assert validator.check_step(follow, names) is None


def test_validator_rejects_bad_text_steps():
    validator, steps = _validator()
    columns = validator.columns_before(steps, len(steps))
    bad = [
        Step(id="a", type="text_stats", params={"column": "status", "metrics": ["nope"]}),
        Step(id="a", type="text_stats", params={"column": "status", "word_count_mode": "unknown"}),
        Step(id="a", type="text_stats", params={"column": "status", "null_as_empty": "yes"}),
        Step(id="a", type="sentiment", params={"column": "ghost"}),
        Step(id="a", type="keywords", params={"column": "status", "top_n": 99}),
        Step(id="a", type="keywords", params={"column": "status", "stop_words": ["two words"]}),
        Step(id="a", type="count_items", params={"column": "status", "output": "city"}),
        Step(id="a", type="count_items", params={"column": "status", "null_as_empty": "yes"}),
    ]
    for step in bad:
        assert validator.check_step(step, columns), step


def test_validator_requires_explicit_refresh_for_existing_text_outputs():
    v = PlanValidator(ProfilingService().profile(make(
        citation=["No Citation"],
        citation_word_count=[0],
        citation_char_count=[0],
        citation_sentence_count=[0],
        citation_first_word=[""],
        has_citation=["No"],
        hash_tags=["No Tag"],
        hash_tags_count=[None],
    )))
    names = list(v.profile.column_profiles[i].name for i in range(v.profile.columns))

    refresh_stats = Step(
        id="stats",
        type="text_stats",
        params={
            "column": "citation",
            "metrics": ["word_count", "char_count", "sentence_count"],
            "word_count_mode": "whitespace",
        },
    )
    assert v.check_step(refresh_stats, names)
    refresh_stats.params["replace_existing"] = True
    assert v.check_step(refresh_stats, names) is None

    count = Step(
        id="count", type="count_items",
        params={
            "column": "hash_tags", "output": "hash_tags_count",
            "empty_values": ["No Tag"], "replace_existing": True,
        },
    )
    assert v.check_step(count, names) is None