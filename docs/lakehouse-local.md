# Local Delta Lake storage

The backend keeps the original CSV and downloadable cleaned CSV for compatibility, and also writes local Delta tables:

- Bronze: `data/bronze/<dataset-id>/table`
- Silver: `data/silver/<dataset-id>/table`
- Gold: `data/gold/<dataset-id>/analytics.duckdb`

Bronze is written during upload with source columns stored as text. Silver is written after a successful apply and keeps supported numeric, boolean, and timestamp types. Delta table versions are retained; the current Bronze and Silver versions are included in dataset details, and the Silver version is returned by apply.

Gold is built on demand from the latest cleaned CSV/Silver version. It materializes a DuckDB `silver_data` table and provides grouped row counts, distinct counts, sums, and averages through the dataset analytics API. The API accepts column names and a fixed aggregation list rather than arbitrary SQL. Gold records the source Silver version and rejects queries after Silver changes until Gold is rebuilt.

The backend uses PySpark 4.2.0 and Delta Lake 4.4.1. Spark requires Java 17, 21, or 25. On macOS, the backend looks for Homebrew `openjdk@17` when `JAVA_HOME` is unset; elsewhere, set `JAVA_HOME` to a supported JDK. Spark downloads the matching Delta JVM artifacts from Maven Central when the session is first started.

The default Spark master is `local[2]`; it can be changed with `SPARK_MASTER`. `SPARK_SHUFFLE_PARTITIONS` defaults to `4`.

The existing cleaner still executes transformations in Pandas. Delta persistence provides table formats and version history, and DuckDB provides a local analytical Gold layer, but this does not yet make cleaning out-of-memory or move transformations to Spark.

Run the local backend as a single worker. Run recovery currently treats queued/running runs as interrupted at application startup; multi-worker ownership leases are not implemented.
