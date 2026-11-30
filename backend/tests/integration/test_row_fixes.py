from pathlib import Path

FIXTURE = Path(__file__).parents[1] / "fixtures" / "messy_sales.csv"
API = "/api/v1"


def upload(client) -> str:
    with open(FIXTURE, "rb") as f:
        response = client.post(f"{API}/datasets", files={"file": ("messy_sales.csv", f, "text/csv")})
    assert response.status_code == 201
    return response.json()["id"]


def add_steps(client, dataset_id: str, steps: list[dict], note: str | None = None) -> None:
    plan = client.get(f"{API}/datasets/{dataset_id}/plan").json()
    plan["steps"].extend(steps)
    response = client.put(f"{API}/datasets/{dataset_id}/plan", json=plan, params={"note": note} if note else None)
    assert response.status_code == 200


def test_drop_rows_step_with_version_note(client):
    dataset_id = upload(client)
    step = {"id": "x1", "type": "drop_rows_where", "params": {"column": "city", "op": "equals", "value": "pune"}}
    add_steps(client, dataset_id, [step], note="Delete Pune rows")

    preview = client.get(f"{API}/datasets/{dataset_id}/preview").json()
    assert preview["rows_after"] == 11
    entry = next(e for e in preview["change_log"] if e["type"] == "drop_rows_where")
    assert entry["status"] == "applied" and "Removed 2" in entry["note"]

    rows = client.get(f"{API}/datasets/{dataset_id}/rows", params={"source": "after"}).json()
    assert rows["total"] == 11
    assert client.get(f"{API}/datasets/{dataset_id}/plan/versions").json()[0]["note"] == "Delete Pune rows"


def test_replace_values_step(client):
    dataset_id = upload(client)
    step = {"id": "x2", "type": "replace_values",
            "params": {"column": "status", "find": "Delivered", "replace_with": "Done"}}
    add_steps(client, dataset_id, [step])
    found = client.get(f"{API}/datasets/{dataset_id}/rows", params={"source": "after", "search": "done"}).json()
    assert found["total"] == 9


def test_chat_can_delete_rows(client, llm):
    dataset_id = upload(client)
    llm.responses.append({
        "reply": "I will delete the Pune rows.",
        "operations": [{"op": "add", "step": {
            "type": "drop_rows_where", "params": {"column": "city", "op": "equals", "value": "pune"}}}],
    })
    result = client.post(f"{API}/datasets/{dataset_id}/chat", json={"message": "delete the Pune rows"}).json()
    assert result["changed"] is True
    assert result["plan"]["steps"][-1]["type"] == "drop_rows_where"
    assert client.post(f"{API}/datasets/{dataset_id}/apply").json()["rows_after"] == 11