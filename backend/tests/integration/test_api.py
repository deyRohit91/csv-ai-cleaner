from datetime import date
from pathlib import Path

FIXTURE = Path(__file__).parents[1] / "fixtures" / "messy_sales.csv"
API = "/api/v1"


def upload(client) -> str:
    with open(FIXTURE, "rb") as f:
        response = client.post(f"{API}/datasets", files={"file": ("messy_sales.csv", f, "text/csv")})
    assert response.status_code == 201
    return response.json()["id"]


def test_full_flow(client):
    with open(FIXTURE, "rb") as f:
        created = client.post(f"{API}/datasets", files={"file": ("messy_sales.csv", f, "text/csv")}).json()
    dataset_id = created["id"]
    assert created["bronze_table_version"] == 0
    assert created["row_count"] == 14 and created["col_count"] == 10

    plan = client.get(f"{API}/datasets/{dataset_id}/plan").json()
    assert len(plan["steps"]) >= 6

    preview = client.get(f"{API}/datasets/{dataset_id}/preview").json()
    assert preview["applied"] is False

    result = client.post(f"{API}/datasets/{dataset_id}/apply").json()
    assert result["rows_after"] == 13 and result["columns_after"] == 8
    assert result["silver_table_version"] == 0
    assert result["quality_after"]["score"] > result["quality_before"]["score"]
    assert client.get(f"{API}/datasets/{dataset_id}").json()["silver_table_version"] == 0

    rerun = client.post(f"{API}/datasets/{dataset_id}/apply").json()
    assert rerun["silver_table_version"] == 1

    download = client.get(f"{API}/datasets/{dataset_id}/download")
    assert download.status_code == 200
    assert "order_id" in download.text.splitlines()[0]

    custom_download = client.get(
        f"{API}/datasets/{dataset_id}/download",
        params={"filename": "Quarterly report"},
    )
    assert custom_download.status_code == 200
    assert "Quarterly%20report.csv" in custom_download.headers["content-disposition"]


def test_clean_upload_reports_assessment_and_skips_plan_generation(client):
    response = client.post(
        f"{API}/datasets",
        files={"file": ("people.csv", b"customer_id,name\n001,Alice\n002,Bob\n", "text/csv")},
    )

    assert response.status_code == 201
    dataset_id = response.json()["id"]
    assert response.json()["assessment"]["verdict"] == "clean"
    assert response.json()["assessment"]["issues"] == []
    assert client.get(f"{API}/datasets/{dataset_id}/plan").json()["steps"] == []


def test_dataset_inspection_supports_info_and_rejects_arbitrary_python(client):
    uploaded = client.post(
        f"{API}/datasets",
        files={"file": ("people.csv", b"name,age\nAlice,30\nBob,\n", "text/csv")},
    )
    dataset_id = uploaded.json()["id"]

    info = client.post(f"{API}/datasets/{dataset_id}/inspect", json={"expression": "df.info()"})
    assert info.status_code == 200
    assert "name" in info.json()["output"] and "age" in info.json()["output"]

    unsafe = client.post(
        f"{API}/datasets/{dataset_id}/inspect",
        json={"expression": "__import__('os').system('echo unsafe')"},
    )
    assert unsafe.status_code == 422
    assert unsafe.json()["error"]["code"] == "INVALID_INSPECTION_QUERY"


def test_dataset_inspection_after_plan_preserves_cast_dtypes(client):
    uploaded = client.post(
        f"{API}/datasets",
        files={"file": ("people.csv", b"name,dob\nAlice,1990-01-02\nBob,1985-06-15\n", "text/csv")},
    )
    dataset_id = uploaded.json()["id"]
    plan = client.get(f"{API}/datasets/{dataset_id}/plan").json()
    plan["steps"].append({
        "id": "cast-dob",
        "type": "cast_type",
        "params": {"column": "dob", "to": "date"},
        "enabled": True,
    })
    plan["steps"].append({
        "id": "cast-name",
        "type": "cast_type",
        "params": {"column": "name", "to": "text"},
        "enabled": True,
    })
    assert client.put(f"{API}/datasets/{dataset_id}/plan", json=plan).status_code == 200
    assert client.post(f"{API}/datasets/{dataset_id}/apply").status_code == 200

    after = client.post(
        f"{API}/datasets/{dataset_id}/inspect",
        json={"expression": "df.info()", "source": "after"},
    )
    raw = client.post(
        f"{API}/datasets/{dataset_id}/inspect",
        json={"expression": "df.info()", "source": "raw"},
    )

    assert after.status_code == 200
    assert "datetime64[ns]" in after.json()["output"]
    assert "string" in after.json()["output"]
    assert raw.status_code == 200
    assert "object" in raw.json()["output"]


def test_dataset_inspection_after_plan_reflects_string_and_integer_casts(client):
    uploaded = client.post(
        f"{API}/datasets",
        files={"file": ("values.csv", b"amount,label\n10,101\n,202\n12,303\n", "text/csv")},
    )
    dataset_id = uploaded.json()["id"]
    plan = client.get(f"{API}/datasets/{dataset_id}/plan").json()
    plan["steps"].extend([
        {
            "id": "cast-amount",
            "type": "cast_type",
            "params": {"column": "amount", "to": "integer"},
            "enabled": True,
        },
        {
            "id": "cast-label",
            "type": "cast_type",
            "params": {"column": "label", "to": "text"},
            "enabled": True,
        },
    ])
    assert client.put(f"{API}/datasets/{dataset_id}/plan", json=plan).status_code == 200
    assert client.post(f"{API}/datasets/{dataset_id}/apply").status_code == 200

    after = client.post(
        f"{API}/datasets/{dataset_id}/inspect",
        json={"expression": "df.info()", "source": "after"},
    )
    raw = client.post(
        f"{API}/datasets/{dataset_id}/inspect",
        json={"expression": "df.info()", "source": "raw"},
    )

    assert after.status_code == 200
    assert "Int64" in after.json()["output"]
    assert "string" in after.json()["output"]
    assert raw.status_code == 200
    assert "object" in raw.json()["output"]


def test_dataset_inspection_reports_formatted_date_string_after_apply(client):
    uploaded = client.post(
        f"{API}/datasets",
        files={"file": ("people.csv", b"name,dob\nAlice,07-07-2020\nBob,13-06-2020\n", "text/csv")},
    )
    dataset_id = uploaded.json()["id"]
    plan = client.get(f"{API}/datasets/{dataset_id}/plan").json()
    plan["steps"].append({
        "id": "cast-dob",
        "type": "cast_type",
        "params": {
            "column": "dob",
            "to": "text",
            "date_format": "%d-%m-%Y",
            "output_format": "%d/%m/%Y",
        },
        "enabled": True,
    })
    assert client.put(f"{API}/datasets/{dataset_id}/plan", json=plan).status_code == 200
    assert client.post(f"{API}/datasets/{dataset_id}/apply").status_code == 200

    inspected = client.post(
        f"{API}/datasets/{dataset_id}/inspect",
        json={"expression": "df.info()", "source": "after"},
    )

    assert inspected.status_code == 200
    assert "string" in inspected.json()["output"]
    values = client.post(
        f"{API}/datasets/{dataset_id}/inspect",
        json={"expression": "df['dob'].head(10)", "source": "after"},
    )
    assert "07/07/2020" in values.json()["output"]
    assert "13/06/2020" in values.json()["output"]


def test_manual_whitespace_edit_updates_preview_and_download(client):
    uploaded = client.post(
        f"{API}/datasets",
        files={"file": ("citations.csv", b"citation\n  Hello   world  \n", "text/csv")},
    )
    dataset_id = uploaded.json()["id"]
    edit = client.post(
        f"{API}/datasets/{dataset_id}/manual-edit",
        json={
            "expression": r'''df["citation"] = df["citation"].str.replace(r"\s+", " ", regex=True).str.strip()'''
        },
    )
    assert edit.status_code == 200
    assert edit.json()["steps"][0]["type"] == "trim_whitespace"

    plan = client.get(f"{API}/datasets/{dataset_id}/plan").json()
    for index, step in enumerate(edit.json()["steps"]):
        plan["steps"].append({
            "id": f"manual-{index}",
            "type": step["type"],
            "params": step["params"],
            "enabled": True,
            "reason": step["reason"],
        })
    assert client.put(f"{API}/datasets/{dataset_id}/plan", json=plan).status_code == 200
    preview = client.get(
        f"{API}/datasets/{dataset_id}/rows",
        params={"source": "after", "limit": 1},
    )
    assert preview.json()["rows"][0]["cells"]["citation"] == "Hello world"

    applied = client.post(f"{API}/datasets/{dataset_id}/apply")
    assert applied.status_code == 200
    cleaned = client.get(f"{API}/datasets/{dataset_id}/data", params={"source": "clean"})
    assert cleaned.json()["rows"][0]["citation"] == "Hello world"
    assert "Hello world" in client.get(f"{API}/datasets/{dataset_id}/download").text


def test_manual_decode_edit_cleans_escaped_citation_in_preview_and_download(client):
    uploaded = client.post(
        f"{API}/datasets",
        files={
            "file": (
                "citations.csv",
                b"citation\n  Winner\\u2019s\\n awarded \\uD83D\\uDE0A  \n",
                "text/csv",
            )
        },
    )
    dataset_id = uploaded.json()["id"]
    edit = client.post(
        f"{API}/datasets/{dataset_id}/manual-edit",
        json={
            "expression": (
                'df["citation"] = decode_escaped_text(df["citation"])\n'
                'df["citation"] = df["citation"].str.strip()'
            )
        },
    )
    assert edit.status_code == 200
    assert [step["type"] for step in edit.json()["steps"]] == [
        "decode_escaped_text",
        "trim_whitespace",
    ]

    plan = client.get(f"{API}/datasets/{dataset_id}/plan").json()
    for index, step in enumerate(edit.json()["steps"]):
        plan["steps"].append({
            "id": f"manual-{index}",
            "type": step["type"],
            "params": step["params"],
            "enabled": True,
            "reason": step["reason"],
        })
    assert client.put(f"{API}/datasets/{dataset_id}/plan", json=plan).status_code == 200

    preview = client.get(
        f"{API}/datasets/{dataset_id}/rows",
        params={"source": "after", "limit": 1},
    )
    assert preview.json()["rows"][0]["cells"]["citation"] == "Winner's awarded 😊"

    assert client.post(f"{API}/datasets/{dataset_id}/apply").status_code == 200
    download = client.get(f"{API}/datasets/{dataset_id}/download")
    assert "Winner's awarded 😊" in download.text
    assert "\\u" not in download.text and "\\n" not in download.text


def test_dataset_detail_backfills_assessment_for_existing_uploads(client):
    from app.core.dependencies import get_meta_repo
    from app.main import app

    dataset_id = upload(client)
    meta = app.dependency_overrides[get_meta_repo]()
    meta.update_dataset(dataset_id, assessment=None)

    response = client.get(f"{API}/datasets/{dataset_id}")

    assert response.status_code == 200
    assert response.json()["assessment"]["verdict"] in {"minor", "needs_cleaning"}
    assert meta.get_dataset(dataset_id)["assessment"] is not None


def test_plan_edit_creates_new_version(client):
    dataset_id = upload(client)
    plan = client.get(f"{API}/datasets/{dataset_id}/plan").json()
    for step in plan["steps"]:
        if step["type"] == "drop_duplicate_rows":
            step["enabled"] = False
    saved = client.put(f"{API}/datasets/{dataset_id}/plan", json=plan).json()
    assert saved["version"] == 2
    assert client.post(f"{API}/datasets/{dataset_id}/apply").json()["rows_after"] == 13


def test_errors_use_one_format(client):
    missing = client.get(f"{API}/datasets/nope")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "DATASET_NOT_FOUND"

    bad = client.post(f"{API}/datasets", files={"file": ("a.pdf", b"x", "application/pdf")})
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "INVALID_FILE_TYPE"

    uploaded = upload(client)
    not_cleaned = client.get(f"{API}/datasets/{uploaded}/download")
    assert not_cleaned.status_code == 409


def test_upload_rejects_malformed_rows_instead_of_skipping_them(client):
    response = client.post(
        f"{API}/datasets",
        files={"file": ("bad.csv", b"name,age\nAlice,30\nBob,40,extra\n", "text/csv")},
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "CSV_PARSE_ERROR"


def test_apply_does_not_save_a_result_when_a_step_fails(client, monkeypatch):
    from app.engines.pandas_engine import get_cleaner

    class BrokenCleaner:
        def apply(self, df, params):
            raise RuntimeError("test failure")

    monkeypatch.setattr("app.engines.pandas_engine.get_cleaner", lambda _: BrokenCleaner())
    dataset_id = upload(client)

    response = client.post(f"{API}/datasets/{dataset_id}/apply")

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "CLEANING_STEP_FAILED"
    assert response.json()["error"]["details"]["steps"]
    assert client.get(f"{API}/datasets/{dataset_id}/download").status_code == 409


def test_plan_update_rejects_invalid_steps_without_saving_a_version(client):
    dataset_id = upload(client)
    plan = client.get(f"{API}/datasets/{dataset_id}/plan").json()
    plan["steps"].append({
        "id": "invalid",
        "type": "change_case",
        "params": {"column": "missing_column", "mode": "upper"},
    })

    response = client.put(f"{API}/datasets/{dataset_id}/plan", json=plan)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_PLAN"
    assert response.json()["error"]["details"]["step_id"] == "invalid"
    versions = client.get(f"{API}/datasets/{dataset_id}/plan/versions").json()
    assert [version["version"] for version in versions] == [1]


def test_validation_preview_and_apply_separate_rejected_rows(client):
    source = b"name,email\nAlice,alice@example.com\nBob,not-an-email\nCarol,carol@example.org\n"
    uploaded = client.post(
        f"{API}/datasets",
        files={"file": ("people.csv", source, "text/csv")},
    )
    assert uploaded.status_code == 201
    dataset_id = uploaded.json()["id"]
    plan = client.get(f"{API}/datasets/{dataset_id}/plan").json()
    plan["steps"].append({
        "id": "validate-emails",
        "type": "validate_rows",
        "params": {"rules": [{"column": "email", "kind": "email"}]},
    })
    saved = client.put(f"{API}/datasets/{dataset_id}/plan", json=plan)
    assert saved.status_code == 200

    preview = client.get(f"{API}/datasets/{dataset_id}/preview").json()
    assert preview["rows_after"] == 2
    assert preview["rejected_count"] == 1

    result = client.post(f"{API}/datasets/{dataset_id}/apply").json()
    assert result["rejected_count"] == 1
    assert result["rows_after"] == 2
    rejected = client.get(f"{API}/datasets/{dataset_id}/rejected-rows/download")
    assert rejected.status_code == 200
    assert "not-an-email" in rejected.text
    assert "email: is not a valid email format" in rejected.text


def test_async_run_returns_persisted_status_and_result(client):
    dataset_id = upload(client)

    submitted = client.post(f"{API}/datasets/{dataset_id}/runs")

    assert submitted.status_code == 202
    run_id = submitted.json()["id"]
    status = client.get(f"{API}/datasets/{dataset_id}/runs/{run_id}")
    assert status.status_code == 200
    assert status.json()["status"] == "succeeded"
    assert status.json()["result"]["applied"] is True
    assert status.json()["result"]["plan_version"] == submitted.json()["plan_version"]
    assert client.get(f"{API}/datasets/{dataset_id}/runs/active").json() is None


def test_async_run_persists_cleaning_failure(client, monkeypatch):
    from app.exceptions.domain_errors import CleaningStepFailed
    from app.services.cleaning_service import CleaningService

    def fail(*args, **kwargs):
        raise CleaningStepFailed("test failure")

    monkeypatch.setattr(CleaningService, "apply", fail)
    dataset_id = upload(client)
    submitted = client.post(f"{API}/datasets/{dataset_id}/runs")

    assert submitted.status_code == 202
    status = client.get(f"{API}/datasets/{dataset_id}/runs/{submitted.json()['id']}")
    assert status.json()["status"] == "failed"
    assert status.json()["error_code"] == "CLEANING_STEP_FAILED"


def test_current_date_fill_is_fixed_in_the_persisted_run_snapshot(client):
    from app.core.dependencies import get_meta_repo
    from app.main import app

    source = b"start_date,employee\nN/A,Alice\n2024-01-01,Bob\n"
    uploaded = client.post(
        f"{API}/datasets",
        files={"file": ("dates.csv", source, "text/csv")},
    )
    assert uploaded.status_code == 201
    dataset_id = uploaded.json()["id"]
    plan = client.get(f"{API}/datasets/{dataset_id}/plan").json()
    plan["steps"].append({
        "id": "fill-with-today",
        "type": "fill_nulls",
        "params": {"column": "start_date", "strategy": "current_date"},
    })
    assert client.put(f"{API}/datasets/{dataset_id}/plan", json=plan).status_code == 200

    submitted = client.post(f"{API}/datasets/{dataset_id}/runs")

    assert submitted.status_code == 202
    status = client.get(f"{API}/datasets/{dataset_id}/runs/{submitted.json()['id']}").json()
    assert status["status"] == "succeeded"
    meta = app.dependency_overrides[get_meta_repo]()
    run_record = meta.get_run(dataset_id, submitted.json()["id"])
    fill_step = next(step for step in run_record["plan"]["steps"] if step["id"] == "fill-with-today")
    assert fill_step["params"]["as_of"] == date.today().isoformat()
    saved_plan = client.get(f"{API}/datasets/{dataset_id}/plan").json()
    saved_fill = next(step for step in saved_plan["steps"] if step["id"] == "fill-with-today")
    assert "as_of" not in saved_fill["params"]
    cleaned = client.get(f"{API}/datasets/{dataset_id}/data", params={"source": "clean"}).json()
    assert [row["start_date"] for row in cleaned["rows"]] == [date.today().isoformat(), "2024-01-01"]


def test_sync_apply_reserves_the_dataset_against_other_runs(client):
    from app.core.dependencies import get_meta_repo
    from app.main import app

    dataset_id = upload(client)
    meta = app.dependency_overrides[get_meta_repo]()
    meta.create_run(dataset_id, meta.get_plan(dataset_id))

    response = client.post(f"{API}/datasets/{dataset_id}/apply")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ACTIVE_RUN_EXISTS"


def test_apply_without_validation_removes_stale_rejected_file(client):
    source = b"name,email\nAlice,alice@example.com\nBob,not-an-email\n"
    uploaded = client.post(
        f"{API}/datasets",
        files={"file": ("people.csv", source, "text/csv")},
    )
    dataset_id = uploaded.json()["id"]
    plan = client.get(f"{API}/datasets/{dataset_id}/plan").json()
    plan["steps"].append({
        "id": "validate-emails",
        "type": "validate_rows",
        "params": {"rules": [{"column": "email", "kind": "email"}]},
    })
    assert client.put(f"{API}/datasets/{dataset_id}/plan", json=plan).status_code == 200
    assert client.post(f"{API}/datasets/{dataset_id}/apply").json()["rejected_count"] == 1

    plan = client.get(f"{API}/datasets/{dataset_id}/plan").json()
    plan["steps"] = [step for step in plan["steps"] if step["type"] != "validate_rows"]
    assert client.put(f"{API}/datasets/{dataset_id}/plan", json=plan).status_code == 200
    result = client.post(f"{API}/datasets/{dataset_id}/apply").json()
    assert result["rejected_count"] == 0
    assert client.get(f"{API}/datasets/{dataset_id}/rejected-rows/download").status_code == 409


def test_gold_analytics_builds_and_rejects_stale_silver_data(client):
    dataset_id = upload(client)
    assert client.post(f"{API}/datasets/{dataset_id}/analytics/query", json={}).status_code == 409
    assert client.get(f"{API}/datasets/{dataset_id}/analytics").json() is None

    applied = client.post(f"{API}/datasets/{dataset_id}/apply").json()
    built = client.post(f"{API}/datasets/{dataset_id}/analytics/build")
    assert built.status_code == 200
    assert built.json()["source_silver_version"] == applied["silver_table_version"]
    assert client.get(f"{API}/datasets/{dataset_id}/analytics").json()["stale"] is False

    query = client.post(
        f"{API}/datasets/{dataset_id}/analytics/query",
        json={"group_by": applied["after"]["columns"][0], "aggregation": "count"},
    )
    assert query.status_code == 200
    assert sum(row["rows"] for row in query.json()["rows"]) == applied["rows_after"]

    client.post(f"{API}/datasets/{dataset_id}/apply")
    stale = client.post(f"{API}/datasets/{dataset_id}/analytics/query", json={})
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "GOLD_TABLE_STALE"
    assert client.get(f"{API}/datasets/{dataset_id}/analytics").json()["stale"] is True