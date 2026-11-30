import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from app.exceptions.domain_errors import ActiveRunExists, RunNotFound

SCHEMA = """
CREATE TABLE IF NOT EXISTS datasets (
    id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    encoding TEXT NOT NULL,
    delimiter TEXT NOT NULL,
    row_count INTEGER NOT NULL,
    col_count INTEGER NOT NULL,
    status TEXT NOT NULL,
    profile TEXT,
    quality_before TEXT,
    quality_after TEXT,
    assessment TEXT,
    row_count_clean INTEGER,
    col_count_clean INTEGER,
    bronze_table_version INTEGER,
    silver_table_version INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dataset_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    plan TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (dataset_id, version)
);
CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dataset_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    plan_version INTEGER,
    input_tokens INTEGER,
    output_tokens INTEGER,
    total_tokens INTEGER,
    cached INTEGER,
    reasoning_tokens INTEGER,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cleaning_runs (
    id TEXT PRIMARY KEY,
    dataset_id TEXT NOT NULL,
    plan_version INTEGER NOT NULL,
    plan TEXT NOT NULL,
    status TEXT NOT NULL,
    result TEXT,
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_run_per_dataset
    ON cleaning_runs(dataset_id) WHERE status IN ('queued', 'running');
"""

JSON_FIELDS = ("profile", "quality_before", "quality_after", "assessment")
UPDATABLE = {
    "status", "quality_after", "assessment", "row_count_clean", "col_count_clean", "silver_table_version",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class MetadataRepository:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.executescript(SCHEMA)
            dataset_columns = {row["name"] for row in conn.execute("PRAGMA table_info(datasets)")}
            for column in ("bronze_table_version", "silver_table_version", "assessment"):
                if column not in dataset_columns:
                    column_type = "TEXT" if column == "assessment" else "INTEGER"
                    conn.execute(f"ALTER TABLE datasets ADD COLUMN {column} {column_type}")
            plan_columns = {row["name"] for row in conn.execute("PRAGMA table_info(plans)")}
            if "note" not in plan_columns:  # upgrade databases created in Phase 1
                conn.execute("ALTER TABLE plans ADD COLUMN note TEXT NOT NULL DEFAULT ''")
            chat_columns = {row["name"] for row in conn.execute("PRAGMA table_info(chat_messages)")}
            for column in ("input_tokens", "output_tokens", "total_tokens", "cached", "reasoning_tokens"):
                if column not in chat_columns:
                    conn.execute(f"ALTER TABLE chat_messages ADD COLUMN {column} INTEGER")

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def _encode(row: dict) -> dict:
        out = dict(row)
        for key in JSON_FIELDS:
            if out.get(key) is not None:
                out[key] = json.dumps(out[key])
        return out

    @staticmethod
    def _decode(row: dict) -> dict:
        for key in JSON_FIELDS:
            if row.get(key):
                row[key] = json.loads(row[key])
        return row

    # ---- datasets ----
    def create_dataset(self, record: dict) -> dict:
        now = _now()
        row = self._encode({**record, "created_at": now, "updated_at": now})
        columns = ", ".join(row)
        marks = ", ".join(f":{key}" for key in row)
        with self._conn() as conn:
            conn.execute(f"INSERT INTO datasets ({columns}) VALUES ({marks})", row)
        return self.get_dataset(record["id"])

    def get_dataset(self, dataset_id: str) -> dict | None:
        with self._conn() as conn:
            row = conn.execute("SELECT * FROM datasets WHERE id = ?", (dataset_id,)).fetchone()
        return self._decode(dict(row)) if row else None

    def list_datasets(self) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM datasets ORDER BY created_at DESC").fetchall()
        return [self._decode(dict(r)) for r in rows]

    def update_dataset(self, dataset_id: str, **fields) -> None:
        unknown = set(fields) - UPDATABLE
        if unknown:
            raise ValueError(f"Cannot update fields: {sorted(unknown)}")
        data = self._encode(fields)
        data["updated_at"] = _now()
        assignments = ", ".join(f"{key} = :{key}" for key in data)
        with self._conn() as conn:
            conn.execute(
                f"UPDATE datasets SET {assignments} WHERE id = :id",
                {**data, "id": dataset_id},
            )

    def delete_dataset(self, dataset_id: str) -> None:
        with self._conn() as conn:
            active = conn.execute(
                "SELECT 1 FROM cleaning_runs WHERE dataset_id = ? AND status IN ('queued', 'running')",
                (dataset_id,),
            ).fetchone()
            if active:
                raise ActiveRunExists()
            conn.execute("DELETE FROM chat_messages WHERE dataset_id = ?", (dataset_id,))
            conn.execute("DELETE FROM plans WHERE dataset_id = ?", (dataset_id,))
            conn.execute("DELETE FROM cleaning_runs WHERE dataset_id = ?", (dataset_id,))
            conn.execute("DELETE FROM datasets WHERE id = ?", (dataset_id,))

    def create_run(self, dataset_id: str, plan: dict) -> dict:
        run_id = uuid.uuid4().hex
        now = _now()
        try:
            with self._conn() as conn:
                conn.execute("BEGIN IMMEDIATE")
                active = conn.execute(
                    "SELECT 1 FROM cleaning_runs WHERE dataset_id = ? AND status IN ('queued', 'running')",
                    (dataset_id,),
                ).fetchone()
                if active:
                    raise ActiveRunExists()
                conn.execute(
                    """
                    INSERT INTO cleaning_runs
                        (id, dataset_id, plan_version, plan, status, created_at, updated_at)
                    VALUES (?, ?, ?, ?, 'queued', ?, ?)
                    """,
                    (run_id, dataset_id, plan["version"], json.dumps(plan), now, now),
                )
        except sqlite3.IntegrityError as exc:
            raise ActiveRunExists() from exc
        return self.get_run(dataset_id, run_id)

    def get_run(self, dataset_id: str, run_id: str) -> dict:
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM cleaning_runs WHERE dataset_id = ? AND id = ?",
                (dataset_id, run_id),
            ).fetchone()
        if row is None:
            raise RunNotFound()
        result = dict(row)
        result["plan"] = json.loads(result["plan"])
        if result["result"]:
            result["result"] = json.loads(result["result"])
        return result

    def get_active_run(self, dataset_id: str) -> dict | None:
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT id FROM cleaning_runs
                WHERE dataset_id = ? AND status IN ('queued', 'running')
                ORDER BY created_at DESC LIMIT 1
                """,
                (dataset_id,),
            ).fetchone()
        return self.get_run(dataset_id, row["id"]) if row else None

    def has_active_run(self, dataset_id: str, exclude_run_id: str | None = None) -> bool:
        query = "SELECT 1 FROM cleaning_runs WHERE dataset_id = ? AND status IN ('queued', 'running')"
        params: tuple = (dataset_id,)
        if exclude_run_id is not None:
            query += " AND id != ?"
            params = (dataset_id, exclude_run_id)
        with self._conn() as conn:
            return conn.execute(query, params).fetchone() is not None

    def update_run(
        self, run_id: str, status: str, *, result: dict | None = None,
        error_code: str | None = None, error_message: str | None = None,
    ) -> None:
        if status not in {"queued", "running", "succeeded", "failed"}:
            raise ValueError(f"Unknown cleaning run status: {status}")
        now = _now()
        started = now if status == "running" else None
        completed = now if status in {"succeeded", "failed"} else None
        with self._conn() as conn:
            cursor = conn.execute(
                """
                UPDATE cleaning_runs
                SET status = ?, result = ?, error_code = ?, error_message = ?,
                    started_at = COALESCE(started_at, ?), completed_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, json.dumps(result) if result is not None else None, error_code,
                 error_message, started, completed, now, run_id),
            )
            if cursor.rowcount == 0:
                raise RunNotFound()

    def fail_interrupted_runs(self) -> int:
        now = _now()
        with self._conn() as conn:
            result = conn.execute(
                """
                UPDATE cleaning_runs
                SET status = 'failed', error_code = 'RUN_INTERRUPTED',
                    error_message = 'The backend restarted before this run completed.',
                    completed_at = ?, updated_at = ?
                WHERE status IN ('queued', 'running')
                """,
                (now, now),
            )
            return result.rowcount

    # ---- plans (every save is a new, immutable version) ----
    def save_plan(self, dataset_id: str, plan: dict, note: str = "") -> dict:
        with self._conn() as conn:
            current = conn.execute(
                "SELECT COALESCE(MAX(version), 0) FROM plans WHERE dataset_id = ?",
                (dataset_id,),
            ).fetchone()[0]
            stored = {**plan, "version": current + 1}
            conn.execute(
                "INSERT INTO plans (dataset_id, version, plan, created_at, note) VALUES (?, ?, ?, ?, ?)",
                (dataset_id, stored["version"], json.dumps(stored), _now(), note),
            )
        return stored

    def get_plan(self, dataset_id: str, version: int | None = None) -> dict | None:
        with self._conn() as conn:
            if version is None:
                row = conn.execute(
                    "SELECT plan FROM plans WHERE dataset_id = ? ORDER BY version DESC LIMIT 1",
                    (dataset_id,),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT plan FROM plans WHERE dataset_id = ? AND version = ?",
                    (dataset_id, version),
                ).fetchone()
        return json.loads(row["plan"]) if row else None

    def list_plan_versions(self, dataset_id: str) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT version, created_at, note, plan FROM plans WHERE dataset_id = ? ORDER BY version DESC",
                (dataset_id,),
            ).fetchall()
        return [
            {
                "version": r["version"],
                "created_at": r["created_at"],
                "note": r["note"] or "",
                "step_count": len(json.loads(r["plan"]).get("steps", [])),
            }
            for r in rows
        ]

    # ---- chat ----
    def add_chat_message(
        self,
        dataset_id: str,
        role: str,
        content: str,
        plan_version: int | None = None,
        token_usage: dict | None = None,
    ) -> None:
        usage = token_usage or {}
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO chat_messages
                    (dataset_id, role, content, plan_version, input_tokens, output_tokens,
                     total_tokens, cached, reasoning_tokens, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dataset_id, role, content, plan_version,
                    usage.get("input_tokens"), usage.get("output_tokens"), usage.get("total_tokens"),
                    int(usage["cached"]) if "cached" in usage else None,
                    usage.get("reasoning_tokens"), _now(),
                ),
            )

    def list_chat_messages(self, dataset_id: str, limit: int = 200) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM (SELECT * FROM chat_messages WHERE dataset_id = ? ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
                (dataset_id, limit),
            ).fetchall()
        messages = []
        for row in rows:
            message = dict(row)
            if message["input_tokens"] is not None:
                message["token_usage"] = {
                    "input_tokens": message["input_tokens"],
                    "output_tokens": message["output_tokens"],
                    "total_tokens": message["total_tokens"],
                    "cached": bool(message["cached"]),
                    "reasoning_tokens": message["reasoning_tokens"],
                }
            else:
                message["token_usage"] = None
            for column in (
                "input_tokens", "output_tokens", "total_tokens", "cached", "reasoning_tokens"
            ):
                message.pop(column)
            messages.append(message)
        return messages

    def clear_chat(self, dataset_id: str) -> None:
        with self._conn() as conn:
            conn.execute("DELETE FROM chat_messages WHERE dataset_id = ?", (dataset_id,))