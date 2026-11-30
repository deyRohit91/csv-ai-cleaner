import json
from pathlib import Path

from app.ai.llm import DisabledLLM
from app.core.dependencies import get_llm
from app.main import app

FIXTURE = Path(__file__).parents[1] / "fixtures" / "messy_sales.csv"
API = "/api/v1"


def upload(client) -> str:
    with open(FIXTURE, "rb") as f:
        response = client.post(f"{API}/datasets", files={"file": ("messy_sales.csv", f, "text/csv")})
    assert response.status_code == 201
    return response.json()["id"]


def add_duplicate_step(client, dataset_id: str) -> str:
    plan = client.get(f"{API}/datasets/{dataset_id}/plan").json()
    step_id = "confirmed-duplicates"
    plan["steps"].append({
        "id": step_id,
        "type": "drop_duplicate_rows",
        "params": {},
        "enabled": True,
        "reason": "User confirmed exact duplicate rows should be removed",
    })
    response = client.put(f"{API}/datasets/{dataset_id}/plan", json=plan)
    assert response.status_code == 200
    return step_id


def chat(client, dataset_id: str, message: str) -> dict:
    response = client.post(f"{API}/datasets/{dataset_id}/chat", json={"message": message})
    assert response.status_code == 200
    return response.json()


def test_ai_status(client):
    body = client.get(f"{API}/ai/status").json()
    assert set(body) == {"enabled", "model", "samples_enabled"}
    assert isinstance(body["samples_enabled"], bool)


def test_ai_plan_omits_samples_when_sharing_is_disabled(client, llm, monkeypatch):
    monkeypatch.setattr("app.services.ai_planner_service.settings.ai_send_samples", False)
    dataset_id = upload(client)
    llm.responses.append({
        "summary": "Clean the dataset",
        "steps": [{"type": "normalize_nulls", "params": {}}],
    })

    response = client.post(f"{API}/datasets/{dataset_id}/plan/ai")

    assert response.status_code == 200
    prompt = llm.calls[0][1]
    assert "sample_rows" not in prompt
    assert '"samples"' not in prompt


def test_ai_plan_keeps_only_valid_steps(client, llm):
    dataset_id = upload(client)
    llm.responses.append({
        "summary": "Clean headers and names",
        "steps": [
            {"type": "snake_case_headers", "params": {}, "reason": "messy headers"},
            {"type": "normalize_nulls", "params": {}},
            {"type": "change_case", "params": {"column": "cust_nm", "mode": "title"}, "reason": "names"},
            {"type": "change_case", "params": {"column": "ghost", "mode": "upper"}},
            {"type": "made_up_step", "params": {}},
            {"type": "drop_duplicate_rows", "params": {}},
        ],
    })
    result = client.post(f"{API}/datasets/{dataset_id}/plan/ai").json()
    assert [s["type"] for s in result["plan"]["steps"]] == [
        "snake_case_headers", "normalize_nulls", "change_case", "drop_duplicate_rows",
    ]
    assert len(result["warnings"]) == 2
    assert result["plan"]["version"] == 2
    assert result["summary"] == "Clean headers and names"
    assert "Cust Nm" in llm.calls[0][1]  # the AI really received the column names


def test_chat_disables_duplicate_removal(client, llm):
    dataset_id = upload(client)
    sid = add_duplicate_step(client, dataset_id)
    llm.responses.append({
        "reply": "I turned off duplicate row removal.",
        "operations": [{"op": "disable", "id": sid}],
    })
    result = chat(client, dataset_id, "do not remove duplicate rows")
    assert result["changed"] is True
    assert result["plan"]["version"] == 3
    assert next(s for s in result["plan"]["steps"] if s["id"] == sid)["enabled"] is False
    assert client.post(f"{API}/datasets/{dataset_id}/apply").json()["rows_after"] == 13


def test_chat_rejects_invalid_operations(client, llm):
    dataset_id = upload(client)
    llm.responses.append({
        "reply": "Done",
        "operations": [
            {"op": "add", "step": {"type": "change_case", "params": {"column": "ghost", "mode": "upper"}}},
            {"op": "remove", "id": "zzz"},
        ],
    })
    result = chat(client, dataset_id, "uppercase the ghost column")
    assert result["changed"] is False
    assert len(result["rejected"]) == 2
    assert result["plan"]["version"] == 1
    assert result["reply"].startswith("I couldn't update the plan:")


def test_chat_adds_a_valid_step(client, llm):
    dataset_id = upload(client)
    llm.responses.append({
        "reply": "I will fill missing amounts with the median.",
        "operations": [{"op": "add", "step": {
            "type": "fill_nulls", "params": {"column": "amount_rs", "strategy": "median"}}}],
    })
    result = chat(client, dataset_id, "fill missing amounts with the median")
    assert result["changed"] is True and len(result["applied"]) == 1
    assert result["plan"]["steps"][-1]["type"] == "fill_nulls"
    log = client.post(f"{API}/datasets/{dataset_id}/apply").json()["change_log"]
    assert next(e for e in log if e["type"] == "fill_nulls")["status"] == "applied"


def test_chat_uses_exact_pandas_dtype_when_updating_a_cast(client, llm):
    uploaded = client.post(
        f"{API}/datasets",
        files={"file": ("cities.csv", b"city\nMumbai\nDelhi\n", "text/csv")},
    )
    dataset_id = uploaded.json()["id"]
    plan = client.get(f"{API}/datasets/{dataset_id}/plan").json()
    plan["steps"].append({
        "id": "cast-city",
        "type": "cast_type",
        "params": {"column": "city", "to": "text"},
        "enabled": True,
    })
    assert client.put(f"{API}/datasets/{dataset_id}/plan", json=plan).status_code == 200

    llm.responses.append({
        "reply": "Changed city to pandas object dtype.",
        "operations": [{"op": "update", "id": "cast-city", "params": {"to": "object"}}],
    })
    result = chat(client, dataset_id, "make city pandas object dtype")

    assert result["changed"] is True
    assert result["plan"]["steps"][-1]["params"]["to"] == "object"
    prompt = json.loads(llm.calls[0][1])
    assert prompt["column_types"]["city"] == "text"
    assert prompt["pandas_dtypes"]["city"] == "string"

    applied = client.post(f"{API}/datasets/{dataset_id}/apply")
    assert applied.status_code == 200
    inspected = client.post(
        f"{API}/datasets/{dataset_id}/inspect",
        json={"expression": "df.info()", "source": "after"},
    )
    assert inspected.status_code == 200
    assert "city" in inspected.json()["output"]
    assert "object" in inspected.json()["output"]


def test_chat_question_changes_nothing(client, llm):
    dataset_id = upload(client)
    llm.responses.append({"reply": "It cleans headers, nulls and duplicates.", "operations": []})
    result = chat(client, dataset_id, "what does the plan do?")
    assert result["changed"] is False
    assert result["plan"]["version"] == 1
    assert "headers" in result["reply"]
    assert result["token_usage"] == {
        "input_tokens": 17,
        "output_tokens": 5,
        "total_tokens": 22,
        "cached": False,
        "reasoning_tokens": 2,
    }


def test_chat_history_is_saved(client, llm):
    dataset_id = upload(client)
    llm.responses.append({"reply": "Hello!", "operations": []})
    chat(client, dataset_id, "hi")
    history = client.get(f"{API}/datasets/{dataset_id}/chat").json()
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[0]["content"] == "hi"
    assert history[0]["token_usage"] is None
    assert history[1]["token_usage"]["input_tokens"] == 17
    assert history[1]["token_usage"]["output_tokens"] == 5


def test_restore_old_version(client, llm):
    dataset_id = upload(client)
    sid = add_duplicate_step(client, dataset_id)
    llm.responses.append({"reply": "ok", "operations": [{"op": "disable", "id": sid}]})
    chat(client, dataset_id, "do not remove duplicates")

    restored = client.post(f"{API}/datasets/{dataset_id}/plan/restore/2").json()
    assert restored["version"] == 4
    assert next(s for s in restored["steps"] if s["id"] == sid)["enabled"] is True

    versions = client.get(f"{API}/datasets/{dataset_id}/plan/versions").json()
    assert [v["version"] for v in versions] == [4, 3, 2, 1]
    assert versions[0]["note"] == "Restored version 2"
    assert client.get(f"{API}/datasets/{dataset_id}/plan/versions/99").status_code == 404


def test_ai_not_configured(client):
    app.dependency_overrides[get_llm] = lambda: DisabledLLM()
    dataset_id = upload(client)
    response = client.post(f"{API}/datasets/{dataset_id}/plan/ai")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "AI_UNAVAILABLE"