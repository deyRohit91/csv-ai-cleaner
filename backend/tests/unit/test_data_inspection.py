import pandas as pd
import pytest

from app.exceptions.domain_errors import InvalidInspectionQuery
from app.utils.data_inspection import inspect_dataframe


def test_inspector_returns_dataframe_info_and_missing_counts():
    df = pd.DataFrame({"name": ["Ada", None], "score": [10, 20]})

    info, truncated = inspect_dataframe(df, "df.info()")
    missing, _ = inspect_dataframe(df, "df.isna().sum()")

    assert "name" in info and "score" in info and "2 columns" in info
    assert missing.splitlines()[0].split() == ["name", "1"]
    assert truncated is False


def test_inspector_supports_filtered_read_only_pandas_expressions():
    df = pd.DataFrame({"name": ["Ada", "Lin", None], "score": [10, 20, 30]})

    output, _ = inspect_dataframe(df, "df[df['score'] >= 20].head(10)")

    assert "Lin" in output
    assert "None" in output
    assert "Ada" not in output


def test_inspector_caps_large_result_output():
    output, truncated = inspect_dataframe(pd.DataFrame({"value": range(150)}), "df")

    assert truncated
    assert output.endswith("... output truncated")


@pytest.mark.parametrize(
    "expression",
    [
        "__import__('os').system('echo unsafe')",
        "df.__class__",
        "df['name'].to_csv('/tmp/out.csv')",
        "df['missing'].unique()",
        "df.head(1000)",
    ],
)
def test_inspector_rejects_unsupported_or_unsafe_expressions(expression):
    with pytest.raises(InvalidInspectionQuery):
        inspect_dataframe(pd.DataFrame({"name": ["Ada"]}), expression)
