import os
import re
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

import pandas as pd


SUPPORTED_JAVA_VERSIONS = {17, 21, 25}


def _java_major(java_home: Path) -> int | None:
    java = java_home / "bin" / "java"
    if not java.is_file():
        return None
    result = subprocess.run([str(java), "-version"], capture_output=True, text=True, check=False)
    match = re.search(r'version "(\d+)', result.stderr + result.stdout)
    return int(match.group(1)) if result.returncode == 0 and match else None


def _resolve_java_home() -> Path:
    configured = os.environ.get("JAVA_HOME")
    if configured:
        home = Path(configured).expanduser().resolve()
        major = _java_major(home)
        if major not in SUPPORTED_JAVA_VERSIONS:
            supported = ", ".join(str(version) for version in sorted(SUPPORTED_JAVA_VERSIONS))
            raise RuntimeError(f"Spark requires Java {supported}; JAVA_HOME points to {home}")
        return home

    candidates: list[Path] = []
    if sys.platform == "darwin":
        brew = shutil.which("brew")
        if brew:
            result = subprocess.run(
                [brew, "--prefix", "openjdk@17"], capture_output=True, text=True, check=False,
            )
            if result.returncode == 0 and result.stdout.strip():
                candidates.append(Path(result.stdout.strip()) / "libexec/openjdk.jdk/Contents/Home")
        java_home = Path("/usr/libexec/java_home")
        if java_home.is_file():
            result = subprocess.run(
                [str(java_home), "-v", "17"], capture_output=True, text=True, check=False,
            )
            if result.returncode == 0 and result.stdout.strip():
                candidates.append(Path(result.stdout.strip()))

    for candidate in candidates:
        home = candidate.resolve()
        if _java_major(home) in SUPPORTED_JAVA_VERSIONS:
            os.environ["JAVA_HOME"] = str(home)
            return home
    raise RuntimeError("Spark needs a supported Java runtime; set JAVA_HOME to Java 17, 21, or 25")


@lru_cache(maxsize=1)
def get_spark_session():
    _resolve_java_home()

    from delta import configure_spark_with_delta_pip
    from pyspark.sql import SparkSession

    from app.core.config import settings

    builder = (
        SparkSession.builder.master(settings.spark_master)
        .appName(settings.app_name)
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", str(settings.spark_shuffle_partitions))
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
    )
    spark = configure_spark_with_delta_pip(builder).getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    return spark


class SparkDeltaRepository:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = Path(base_dir)

    def bronze_path(self, dataset_id: str) -> Path:
        return self.base_dir / "bronze" / dataset_id / "table"

    def silver_path(self, dataset_id: str) -> Path:
        return self.base_dir / "silver" / dataset_id / "table"

    def write_bronze(self, dataset_id: str, frame: pd.DataFrame) -> int:
        from pyspark.sql.types import StringType, StructField, StructType

        schema = StructType([StructField(str(column), StringType(), True) for column in frame.columns])
        rows = (
            tuple(None if pd.isna(value) else str(value) for value in row)
            for row in frame.itertuples(index=False, name=None)
        )
        spark_frame = get_spark_session().createDataFrame(rows, schema=schema)
        return self._write(spark_frame, self.bronze_path(dataset_id))

    def write_silver(self, dataset_id: str, frame: pd.DataFrame) -> int:
        from pyspark.sql.types import (
            BooleanType, DateType, DoubleType, LongType, StringType, StructField, StructType, TimestampType,
        )

        fields = []
        for column in frame.columns:
            series = frame[column]
            if pd.api.types.is_bool_dtype(series.dtype):
                data_type = BooleanType()
            elif pd.api.types.is_integer_dtype(series.dtype):
                data_type = LongType()
            elif pd.api.types.is_float_dtype(series.dtype):
                data_type = DoubleType()
            elif pd.api.types.is_datetime64_any_dtype(series.dtype):
                present = series.dropna()
                is_date_only = present.empty or bool(present.eq(present.dt.normalize()).all())
                data_type = DateType() if is_date_only else TimestampType()
            else:
                data_type = StringType()
            fields.append(StructField(str(column), data_type, True))
        schema = StructType(fields)

        def value_for(column: str, value):
            if pd.isna(value):
                return None
            if isinstance(schema[column].dataType, StringType):
                return str(value)
            if isinstance(schema[column].dataType, LongType):
                return int(value)
            if isinstance(schema[column].dataType, DoubleType):
                return float(value)
            if isinstance(schema[column].dataType, BooleanType):
                return bool(value)
            if isinstance(schema[column].dataType, DateType):
                return value.date() if hasattr(value, "date") else value
            if isinstance(schema[column].dataType, TimestampType):
                return value.to_pydatetime() if hasattr(value, "to_pydatetime") else value
            return value

        rows = (
            tuple(value_for(str(column), value) for column, value in zip(frame.columns, row))
            for row in frame.itertuples(index=False, name=None)
        )
        spark_frame = get_spark_session().createDataFrame(rows, schema=schema)
        return self._write(spark_frame, self.silver_path(dataset_id))

    @staticmethod
    def _write(frame, path: Path) -> int:
        path.parent.mkdir(parents=True, exist_ok=True)
        (
            frame.write.format("delta")
            .option("delta.columnMapping.mode", "name")
            .option("overwriteSchema", "true")
            .mode("overwrite")
            .save(str(path))
        )
        from delta.tables import DeltaTable

        version = DeltaTable.forPath(get_spark_session(), str(path)).history(1).select("version").first()
        return int(version["version"])
