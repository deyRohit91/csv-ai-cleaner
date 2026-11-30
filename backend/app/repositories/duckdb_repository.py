import json
from datetime import datetime, timezone
from pathlib import Path

import duckdb

from app.exceptions.domain_errors import ColumnNotFound, GoldTableNotBuilt, GoldTableStale


class DuckDBGoldRepository:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = Path(base_dir)

    def database_path(self, dataset_id: str) -> Path:
        return self.base_dir / "gold" / dataset_id / "analytics.duckdb"

    def build(self, dataset_id: str, silver_path: Path, silver_version: int) -> dict:
        if not silver_path.is_file():
            raise GoldTableNotBuilt("The cleaned Silver data file is unavailable.")
        database_path = self.database_path(dataset_id)
        database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = duckdb.connect(str(database_path))
        try:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS gold_metadata (
                    generation BIGINT,
                    source_silver_version BIGINT,
                    built_at TIMESTAMPTZ,
                    row_count BIGINT,
                    columns_json VARCHAR
                )
                """
            )
            previous = connection.execute(
                "SELECT generation FROM gold_metadata LIMIT 1"
            ).fetchone()
            generation = int(previous[0]) + 1 if previous else 1
            built_at = datetime.now(timezone.utc)
            connection.execute("BEGIN TRANSACTION")
            connection.execute(
                """
                CREATE OR REPLACE TABLE silver_data AS
                SELECT * FROM read_csv_auto(?, all_varchar = true)
                """,
                [str(silver_path)],
            )
            row_count = int(connection.execute("SELECT COUNT(*) FROM silver_data").fetchone()[0])
            columns = [
                str(row[1]) for row in connection.execute("PRAGMA table_info('silver_data')").fetchall()
            ]
            column_count = len(columns)
            connection.execute("DELETE FROM gold_metadata")
            connection.execute(
                "INSERT INTO gold_metadata VALUES (?, ?, ?, ?, ?)",
                [generation, silver_version, built_at, row_count, json.dumps(columns)],
            )
            connection.execute("COMMIT")
            return {
                "dataset_id": dataset_id,
                "generation": generation,
                "source_silver_version": silver_version,
                "row_count": row_count,
                "column_count": column_count,
                "columns": columns,
                "built_at": built_at,
            }
        except Exception:
            connection.execute("ROLLBACK")
            raise
        finally:
            connection.close()

    def status(self, dataset_id: str, source_silver_version: int) -> dict | None:
        database_path = self.database_path(dataset_id)
        if not database_path.is_file():
            return None
        connection = duckdb.connect(str(database_path), read_only=True)
        try:
            metadata = connection.execute(
                """
                SELECT generation, source_silver_version, built_at, row_count, columns_json
                FROM gold_metadata LIMIT 1
                """
            ).fetchone()
            if metadata is None:
                return None
            generation, built_from, built_at, row_count, columns_json = metadata
            columns = json.loads(columns_json)
            return {
                "dataset_id": dataset_id,
                "generation": int(generation),
                "source_silver_version": int(built_from),
                "row_count": int(row_count),
                "column_count": len(columns),
                "columns": columns,
                "built_at": built_at,
                "stale": int(built_from) != source_silver_version,
            }
        finally:
            connection.close()

    def aggregate(
        self,
        dataset_id: str,
        source_silver_version: int,
        *,
        group_by: str | None,
        column: str | None,
        aggregation: str,
        limit: int,
    ) -> dict:
        database_path = self.database_path(dataset_id)
        if not database_path.is_file():
            raise GoldTableNotBuilt()
        connection = duckdb.connect(str(database_path), read_only=True)
        try:
            metadata = connection.execute(
                "SELECT generation, source_silver_version FROM gold_metadata LIMIT 1"
            ).fetchone()
            if metadata is None:
                raise GoldTableNotBuilt()
            generation, built_from = int(metadata[0]), int(metadata[1])
            if built_from != source_silver_version:
                raise GoldTableStale()
            columns = {
                str(row[1]) for row in connection.execute("PRAGMA table_info('silver_data')").fetchall()
            }
            if group_by is not None and group_by not in columns:
                raise ColumnNotFound(f"Column '{group_by}' was not found in the Gold table.")
            if column is not None and column not in columns:
                raise ColumnNotFound(f"Column '{column}' was not found in the Gold table.")

            group_expression = self._identifier(group_by) if group_by is not None else None
            metric_expression = self._identifier(column) if column is not None else None
            nonempty_metric = (
                f"NULLIF(TRIM(CAST({metric_expression} AS VARCHAR)), '')"
                if metric_expression is not None
                else None
            )
            numeric_metric = (
                f"TRY_CAST({nonempty_metric} AS DOUBLE)" if nonempty_metric is not None else None
            )

            if aggregation == "count":
                value_expression = f"COUNT({nonempty_metric})" if nonempty_metric else "COUNT(*)"
                values_expression = value_expression
            elif aggregation == "count_distinct":
                value_expression = f"COUNT(DISTINCT {nonempty_metric})"
                values_expression = f"COUNT({nonempty_metric})"
            elif aggregation == "sum":
                value_expression = f"SUM({numeric_metric})"
                values_expression = f"COUNT({numeric_metric})"
            else:
                value_expression = f"AVG({numeric_metric})"
                values_expression = f"COUNT({numeric_metric})"

            select_group = f"{group_expression} AS group_value, " if group_expression else ""
            group_clause = f" GROUP BY {group_expression}" if group_expression else ""
            order_clause = " ORDER BY rows DESC, group_value" if group_expression else ""
            rows = connection.execute(
                f"""
                SELECT {select_group}COUNT(*) AS rows,
                       {values_expression} AS values,
                       {value_expression} AS value
                FROM silver_data{group_clause}{order_clause}
                LIMIT ?
                """,
                [limit],
            ).fetchall()
            names = [str(column_info[0]) for column_info in connection.description]
            return {
                "dataset_id": dataset_id,
                "generation": generation,
                "source_silver_version": built_from,
                "group_by": group_by,
                "column": column,
                "aggregation": aggregation,
                "rows": [dict(zip(names, row)) for row in rows],
            }
        finally:
            connection.close()

    @staticmethod
    def _identifier(value: str | None) -> str:
        if value is None:
            raise ValueError("A column name is required")
        return '"' + value.replace('"', '""') + '"'
