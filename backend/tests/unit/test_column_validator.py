from app.domain.enums import StepType
from app.schemas.dataset import ColumnProfile, DatasetProfile
from app.schemas.plan import Step
from app.services.plan_validator import PlanValidator, new_columns_of


def profile(*names: str) -> DatasetProfile:
    cols = [ColumnProfile(name=n, inferred_type="text", type_confidence=1.0, null_count=0,
                          null_pct=0.0, unique_count=3, sample_values=[]) for n in names]
    return DatasetProfile(rows=5, columns=len(cols), duplicate_rows=0, duplicate_columns=[], column_profiles=cols)


def step(step_type: str, /, **params) -> Step:
    return Step(id="x", type=step_type, params=params)


def validator() -> PlanValidator:
    return PlanValidator(profile("id", "full_name", "email", "order_date", "amount", "city"))


def names_after(plan):
    v = validator()
    return v.columns_before(plan, len(plan))


def test_new_columns_appear_after_their_source():
    plan = [
        step("split_column", column="full_name", into=["first_name", "last_name"]),
        step("extract_part", column="email", kind="email_domain"),
        step("date_parts", column="order_date", parts=["year"]),
        step("bin_numeric", column="amount", edges=[0, 10, 20]),
    ]
    assert names_after(plan) == [
        "id", "full_name", "first_name", "last_name", "email", "email_email_domain",
        "order_date", "order_date_year", "amount", "amount_group", "city",
    ]


def test_combine_and_calc_go_after_their_last_source():
    plan = [
        step("combine_columns", columns=["id", "full_name"], output="label"),
        step("calc_column", left="amount", op="multiply", right_value=2, output="double"),
    ]
    assert names_after(plan)[:4] == ["id", "full_name", "label", "email"]
    assert names_after(plan)[-3:] == ["amount", "double", "city"]


def test_later_steps_can_use_new_columns():
    v = validator()
    plan = [step("map_values", column="city", mapping={"a": "A"}, output="region")]
    names = names_after(plan)
    follow = step("drop_rows_where", column="region", op="equals", value="A")
    assert v.check_step(follow, names) is None
    assert v.check_step(follow, ["id", "city"]) is not None


def test_disabled_steps_add_no_columns():
    off = Step(id="x", type="split_column", params={"column": "full_name", "into": ["a", "b"]}, enabled=False)
    assert "a" not in names_after([off])


def test_valid_derived_steps_pass():
    v = validator()
    names = names_after([])
    good = [
        step("split_column", column="full_name", into=["first", "last"], separator=" "),
        step("date_parts", column="order_date"),
        step("extract_part", column="email", kind="email_user", output="user"),
        step("bin_numeric", column="amount", quantiles=4),
        step("combine_columns", columns=["id", "city"], output="key", separator="-"),
        step("calc_column", left="amount", op="divide", right_column="id", output="ratio"),
        step("map_values", column="city", mapping={"Mumbai": "West"}, default="Other", output="region"),
    ]
    for s in good:
        assert v.check_step(s, names) is None, (s.type, v.check_step(s, names))


def test_derived_steps_can_refresh_only_explicit_existing_outputs():
    v = PlanValidator(profile("citation", "citation_first_word", "has_citation"))
    names = ["citation", "citation_first_word", "has_citation"]
    extract = step(
        "extract_part", column="citation", kind="first_word",
        output="citation_first_word", empty_values=["No Citation"],
    )
    mapped = step(
        "map_values", column="citation", mapping={"No Citation": "No"},
        default="Yes", output="has_citation",
    )

    assert v.check_step(extract, names)
    assert v.check_step(mapped, names)
    extract.params["replace_existing"] = True
    mapped.params["replace_existing"] = True
    assert v.check_step(extract, names) is None
    assert v.check_step(mapped, names) is None


def test_invalid_derived_steps_are_rejected_with_a_reason():
    v = validator()
    names = names_after([])
    bad = [
        step("split_column", column="ghost", into=["a", "b"]),
        step("split_column", column="full_name", into=["only"]),
        step("split_column", column="full_name", into=["city", "b"]),  # city exists
        step("date_parts", column="order_date", parts=["decade"]),
        step("extract_part", column="email", kind="phone_number"),
        step("bin_numeric", column="amount"),
        step("bin_numeric", column="amount", edges=[5, 1]),
        step("bin_numeric", column="amount", edges=[0, 5, 10], labels=["a"]),
        step("bin_numeric", column="amount", quantiles=4, output=""),
        step("combine_columns", columns=["id"], output="k"),
        step("combine_columns", columns=["id", "city"]),
        step("calc_column", left="amount", op="pow", right_value=2, output="x"),
        step("calc_column", left="amount", op="divide", right_value=0, output="x"),
        step("calc_column", left="amount", op="add", output="x"),
        step("map_values", column="city", mapping={}, output="r"),
        step("map_values", column="city", mapping={"a": "A"}),
        step("map_values", column="city", mapping={"a": "A"}, output="city"),
    ]
    for s in bad:
        assert v.check_step(s, names), (s.type, s.params)


def test_filter_valid_keeps_order_and_reports_skipped_steps():
    v = validator()
    steps, warnings = v.filter_valid([
        {"type": "split_column", "params": {"column": "full_name", "into": ["first", "last"]}},
        {"type": "map_values", "params": {"column": "first", "mapping": {"a": "b"}, "output": "initial"}},
        {"type": "date_parts", "params": {"column": "nope"}},
        {"type": "no_such_step", "params": {}},
    ])
    assert [s.type.value for s in steps] == ["split_column", "map_values"]
    assert [s.id for s in steps] == ["s1", "s2"]
    assert len(warnings) == 2


def test_new_columns_of_covers_text_and_derived_steps():
    assert new_columns_of(StepType.sentiment, {"column": "t", "outputs": ["label"]}) == ["t_sentiment_label"]
    assert new_columns_of(StepType.date_parts, {"column": "d", "parts": ["year"]}) == ["d_year"]
    assert new_columns_of(StepType.change_case, {"column": "d", "mode": "lower"}) == []