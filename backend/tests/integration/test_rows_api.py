from pathlib import Path

FIXTURE = Path(__file__).parents[1] / "fixtures" / "messy_sales.csv"
API = "/api/v1"


def upload(client) -> str:
    with open(FIXTURE, "rb") as f:
        response = client.post(f"{API}/datasets", files={"file": ("messy_sales.csv", f, "text/csv")})
    assert response.status_code == 201
    return response.json()["id"]


def rows(client, dataset_id: str, **params) -> dict:
    response = client.get(f"{API}/datasets/{dataset_id}/rows", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_raw_view_returns_every_row_with_notes(client):
    dataset_id = upload(client)
    page = rows(client, dataset_id, source="raw")
    assert page["total"] == 14 and len(page["rows"]) == 14
    assert len(page["columns"]) == 10
    assert page["rows"][0]["n"] == 1

    summary = page["summary"]
    assert summary["rows_with_missing"] == 14  # every row has an empty Notes cell
    assert summary["duplicate_rows"] == 1
    assert summary["rows_with_spaces"] == 4

    blank_row = page["rows"][5]
    assert blank_row["notes"][0].startswith("Blank row")
    assert len(blank_row["missing"]) == 10


def test_filters_paging_and_search(client):
    dataset_id = upload(client)

    dup = rows(client, dataset_id, source="raw", filter="duplicates")
    assert dup["total"] == 1 and dup["rows"][0]["n"] == 5
    assert "Duplicate of row 4" in dup["rows"][0]["notes"]

    window = rows(client, dataset_id, source="raw", offset=10, limit=5)
    assert [r["n"] for r in window["rows"]] == [11, 12, 13, 14]
    assert window["total"] == 14

    found = rows(client, dataset_id, source="raw", search="rahul")
    assert found["total"] == 1 and found["rows"][0]["n"] == 1


def test_after_view_applies_the_saved_plan_to_every_row(client):
    dataset_id = upload(client)
    page = rows(client, dataset_id, source="after")
    assert page["total"] == 13 and len(page["columns"]) == 8

    summary = page["summary"]
    assert summary["missing_cells"] == 8
    assert summary["rows_with_missing"] == 6
    assert summary["duplicate_rows"] > 0

    phone = rows(client, dataset_id, source="after", filter="missing", column="phone")
    assert phone["total"] == 3


def test_changing_the_plan_refreshes_the_after_view(client):
    dataset_id = upload(client)
    assert rows(client, dataset_id, source="after")["total"] == 13

    plan = client.get(f"{API}/datasets/{dataset_id}/plan").json()
    for step in plan["steps"]:
        if step["type"] == "drop_duplicate_rows":
            step["enabled"] = False
    client.put(f"{API}/datasets/{dataset_id}/plan", json=plan)
    assert rows(client, dataset_id, source="after")["total"] == 13


def test_rows_errors(client):
    assert client.get(f"{API}/datasets/nope/rows").status_code == 404
    dataset_id = upload(client)
    assert client.get(f"{API}/datasets/{dataset_id}/rows", params={"source": "bad"}).status_code == 422