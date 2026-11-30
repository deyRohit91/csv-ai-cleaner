import sqlite3

from app.repositories.metadata_repository import MetadataRepository


def test_chat_token_usage_migrates_existing_messages(tmp_path):
    database = tmp_path / "metadata.db"
    with sqlite3.connect(database) as connection:
        connection.execute(
            """
            CREATE TABLE chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dataset_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                plan_version INTEGER,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            INSERT INTO chat_messages (dataset_id, role, content, created_at)
            VALUES ('dataset', 'assistant', 'Previous answer', '2026-01-01T00:00:00+00:00')
            """
        )

    repository = MetadataRepository(database)
    repository.add_chat_message(
        "dataset",
        "assistant",
        "New answer",
        token_usage={
            "input_tokens": 12,
            "output_tokens": 4,
            "total_tokens": 16,
            "cached": False,
            "reasoning_tokens": 3,
        },
    )

    history = repository.list_chat_messages("dataset")
    assert history[0]["token_usage"] is None
    assert history[1]["token_usage"] == {
        "input_tokens": 12,
        "output_tokens": 4,
        "total_tokens": 16,
        "cached": False,
        "reasoning_tokens": 3,
    }
