from datetime import date

import pandas as pd

from app.repositories.delta_repository import SparkDeltaRepository, get_spark_session


def test_delta_repository_writes_bronze_and_silver_with_history(tmp_path):
    repository = SparkDeltaRepository(tmp_path)

    bronze = pd.DataFrame({
        "Order ID": ["001", "002"],
        "raw note": ["null", ""],
    })
    assert repository.write_bronze("sample", bronze) == 0
    assert repository.write_bronze("sample", bronze) == 1

    bronze_read = (
        get_spark_session().read.format("delta").load(str(repository.bronze_path("sample")))
        .orderBy("Order ID").collect()
    )
    assert [(row["Order ID"], row["raw note"]) for row in bronze_read] == [("001", "null"), ("002", "")]

    silver = pd.DataFrame({
        "id": pd.Series([1, 2], dtype="Int64"),
        "amount": [1.5, 2.5],
        "active": [True, False],
        "empty_text": [None, None],
    })
    assert repository.write_silver("sample", silver) == 0

    silver_frame = get_spark_session().read.format("delta").load(str(repository.silver_path("sample")))
    assert silver_frame.count() == 2
    assert silver_frame.schema["id"].dataType.simpleString() == "bigint"
    assert silver_frame.schema["empty_text"].dataType.simpleString() == "string"

    updated_silver = pd.DataFrame({"id": pd.Series([1], dtype="Int64"), "new label": ["clean"]})
    assert repository.write_silver("sample", updated_silver) == 1
    latest = get_spark_session().read.format("delta").load(str(repository.silver_path("sample")))
    assert latest.columns == ["id", "new label"]
    assert latest.first()["new label"] == "clean"


def test_silver_writes_date_only_values_before_1900(tmp_path):
    repository = SparkDeltaRepository(tmp_path)
    silver = pd.DataFrame({
        "doj": pd.to_datetime(["1899-12-31", "2024-01-01", None]),
        "updated_at": pd.to_datetime(["2024-01-01 08:30", "2024-01-02 09:15", None]),
    })

    assert repository.write_silver("historical-dates", silver) == 0

    spark_frame = get_spark_session().read.format("delta").load(
        str(repository.silver_path("historical-dates"))
    )
    assert spark_frame.schema["doj"].dataType.simpleString() == "date"
    assert spark_frame.schema["updated_at"].dataType.simpleString() == "timestamp"
    assert {row["doj"] for row in spark_frame.collect()} == {
        date(1899, 12, 31),
        date(2024, 1, 1),
        None,
    }
