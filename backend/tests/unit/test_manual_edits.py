import pytest

from app.domain.enums import StepType
from app.exceptions.domain_errors import InvalidManualEdit
from app.utils.manual_edits import compile_manual_edit


def test_compiles_whitespace_cleanup_assignment():
    edits = compile_manual_edit(
        r'''df["citation"] = df["citation"].str.replace(r"\s+", " ", regex=True).str.strip()'''
    )

    assert len(edits) == 1
    assert edits[0].type == StepType.trim_whitespace
    assert edits[0].params == {"column": "citation"}


def test_compiles_escaped_text_decode_assignment():
    edits = compile_manual_edit(
        'df["citation"] = decode_escaped_text(df["citation"])'
    )

    assert edits[0].type == StepType.decode_escaped_text
    assert edits[0].params == {"column": "citation", "remove_emoji_codes": False}


def test_compiles_multiple_assignments_in_order():
    edits = compile_manual_edit(
        'df["citation"] = decode_escaped_text(df["citation"])\n'
        'df["citation"] = df["citation"].str.strip()\n'
        'df["amount"] = df["amount"].fillna(0)'
    )

    assert [edit.type for edit in edits] == [
        StepType.decode_escaped_text,
        StepType.trim_whitespace,
        StepType.fill_nulls,
    ]
    assert edits[-1].params == {"column": "amount", "strategy": "constant", "value": 0}


@pytest.mark.parametrize(
    ("expression", "kind", "params"),
    [
        (
            'df["citation"] = df["citation"].str.replace("old", "new", regex=False)',
            StepType.replace_values,
            {
                "column": "citation",
                "find": "old",
                "replace_with": "new",
                "match": "contains",
                "regex": False,
                "case_sensitive": True,
            },
        ),
        (
            'df["amount"] = df["amount"].fillna(df["amount"].median())',
            StepType.fill_nulls,
            {"column": "amount", "strategy": "median"},
        ),
        (
            'df = df[df["email"].notna()]',
            StepType.drop_rows_where,
            {"column": "email", "op": "is_missing"},
        ),
        (
            'df["age"] = df["age"].astype("int")',
            StepType.cast_type,
            {"column": "age", "to": "integer"},
        ),
    ],
)
def test_compiles_supported_edit_assignments(expression, kind, params):
    edits = compile_manual_edit(expression)

    assert len(edits) == 1
    assert edits[0].type == kind
    assert edits[0].params == params


def test_dropna_subset_compiles_one_step_per_column():
    edits = compile_manual_edit('df = df.dropna(subset=["email", "name"])')

    assert [edit.params for edit in edits] == [
        {"column": "email", "op": "is_missing"},
        {"column": "name", "op": "is_missing"},
    ]


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os').system('echo unsafe')",
        'df["citation"] = df["citation"].str.replace("x", "y", regex=True)',
        'df["citation"] = df["other"].str.strip()',
        'df["citation"] = df["citation"].to_csv("/tmp/out.csv")',
        'df["a"] = df["a"].str.strip()\nimport os',
    ],
)
def test_rejects_unsupported_or_arbitrary_edit_statements(expression):
    with pytest.raises(InvalidManualEdit):
        compile_manual_edit(expression)
