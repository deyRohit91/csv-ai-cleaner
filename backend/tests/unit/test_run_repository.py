import pytest

from app.exceptions.domain_errors import ActiveRunExists
from app.repositories.metadata_repository import MetadataRepository


def test_only_one_active_run_per_dataset_and_terminal_runs_release_lock(tmp_path):
    metadata = MetadataRepository(tmp_path / "metadata.db")
    plan = {"version": 1, "steps": []}

    first = metadata.create_run("dataset", plan)
    assert first["status"] == "queued"
    with pytest.raises(ActiveRunExists):
        metadata.create_run("dataset", plan)

    metadata.update_run(first["id"], "running")
    assert metadata.get_active_run("dataset")["id"] == first["id"]
    metadata.update_run(first["id"], "succeeded", result={"applied": True})

    second = metadata.create_run("dataset", plan)
    assert second["id"] != first["id"]
    assert second["status"] == "queued"
