import pandas as pd
import pytest

from app.exceptions.domain_errors import ColumnNotFound, GoldTableNotBuilt, GoldTableStale
from app.repositories.duckdb_repository import DuckDBGoldRepository


def _write_silver(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {"team": ["Sales", "Sales", "Support"], "score": ["10", "20", "invalid"]}
    ).to_csv(path, index=False)


def test_builds_persisted_gold_table_and_aggregates(tmp_path):
    repository = DuckDBGoldRepository(tmp_path)
    silver_path = tmp_path / "silver" / "dataset" / "clean.csv"
    _write_silver(silver_path)

    built = repository.build("dataset", silver_path, silver_version=3)

    assert built["generation"] == 1
    assert built["source_silver_version"] == 3
    assert built["row_count"] == 3
    assert built["column_count"] == 2
    assert built["columns"] == ["team", "score"]
    assert repository.database_path("dataset").is_file()
    assert repository.status("dataset", 3)["stale"] is False
    assert repository.status("dataset", 4)["stale"] is True

    result = repository.aggregate(
        "dataset", 3, group_by="team", column="score", aggregation="sum", limit=10
    )

    assert result["generation"] == 1
    assert result["rows"] == [
        {"group_value": "Sales", "rows": 2, "values": 2, "value": 30.0},
        {"group_value": "Support", "rows": 1, "values": 0, "value": None},
    ]


def test_rejects_stale_and_unknown_columns(tmp_path):
    repository = DuckDBGoldRepository(tmp_path)
    silver_path = tmp_path / "silver" / "dataset" / "clean.csv"
    _write_silver(silver_path)
    repository.build("dataset", silver_path, silver_version=1)

    with pytest.raises(GoldTableStale):
        repository.aggregate(
            "dataset", 2, group_by=None, column=None, aggregation="count", limit=10
        )
    with pytest.raises(ColumnNotFound):
        repository.aggregate(
            "dataset", 1, group_by='team"; DROP TABLE silver_data;--', column=None,
            aggregation="count", limit=10,
        )

    still_available = repository.aggregate(
        "dataset", 1, group_by=None, column=None, aggregation="count", limit=10
    )
    assert still_available["rows"][0]["value"] == 3


def test_aggregate_requires_a_built_gold_table(tmp_path):
    repository = DuckDBGoldRepository(tmp_path)

    with pytest.raises(GoldTableNotBuilt):
        repository.aggregate(
            "missing", 1, group_by=None, column=None, aggregation="count", limit=10
        )
