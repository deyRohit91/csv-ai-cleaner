import csv
import io

from app.ai.llm import DisabledLLM
from app.core.dependencies import get_llm
from app.main import app

API = "/api/v1"

ROWS = [
    ["id", "full_name", "email", "order_date", "amount", "city"],
    ["1", "Rahul Sharma", "rahul@gmail.com", "05/01/2024", "1,200", "Mumbai"],
    ["2", "Priya Verma", "priya@company.in", "2024-01-07", "850", "Delhi"],
    ["3", "Amit Kumar Patel", "amit@gmail.com", "12/01/2024", "2,300", "Mumbai"],
    ["4", "Sneha Iyer", "sneha@yahoo.com", "15/01/2024", "1,500", "Chennai"],
    ["5", "Karan Singh", "karan@company.in", "20/01/2024", "3,100", "Delhi"],
]

SUGGESTIONS = {
    "summary": "Split names, parse dates and group cities.",
    "suggestions": [
        {"type": "split_column", "params": {"column": "full_name", "into": ["first_name", "last_name"]},
         "reason": "Separate first and last names"},
        {"type": "extract_part", "params": {"column": "email", "kind": "email_domain"}, "reason": "Email provider"},
        {"type": "date_parts", "params": {"column": "order_date", "parts": ["year", "weekday"]}, "reason": "Trends"},
        {"type": "bin_numeric", "params": {"column": "amount", "edges": [0, 1000, 2000, 5000]},
         "reason": "Order size bands"},
        {"type": "map_values", "params": {"column": "city", "output": "region",
                                          "mapping": {"Mumbai": "West", "Delhi": "North", "Chennai": "South"}},
         "reason": "Group cities into regions"},
        {"type": "date_parts", "params": {"column": "ghost"}, "reason": "bad column"},
        {"type": "magic_column", "params": {}, "reason": "unknown type"},
        {"type": "drop_column", "params": {"column": "city"}, "reason": "not a column-adding step"},
        {"type": "split_column", "params": {"column": "full_name", "into": ["first_name", "x"]},
         "reason": "name already taken by the first suggestion"},
    ],
}

NEW_COLUMNS = [
    "id", "full_name", "first_name", "last_name", "email", "email_email_domain", "order_date",
    "order_date_year", "order_date_weekday", "amount", "amount_group", "city", "region",
]


def upload(client) -> str:
    buffer = io.StringIO()
    csv.writer(buffer).writerows(ROWS)
    response = client.post(f"{API}/datasets",
                           files={"file": ("orders.csv", buffer.getvalue().encode(), "text/csv")})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def after_rows(client, dataset_id: str):
    page = client.get(f"{API}/datasets/{dataset_id}/rows", params={"source": "after"}).json()
    return page["columns"], [row["cells"] for row in page["rows"]]


def steps_from(suggestions: list[dict]) -> list[dict]:
    return [{"type": s["type"], "params": s["params"], "reason": s["reason"]} for s in suggestions]


def test_suggest_then_add_creates_the_columns(client, llm):
    dataset_id = upload(client)
    llm.responses.append(SUGGESTIONS)
    result = client.post(f"{API}/datasets/{dataset_id}/columns/suggest").json()
    assert [s["type"] for s in result["suggestions"]] == [
        "split_column", "extract_part", "date_parts", "bin_numeric", "map_values"]
    assert len(result["warnings"]) == 4
    assert result["suggestions"][0]["new_columns"] == ["first_name", "last_name"]

    added = client.post(f"{API}/datasets/{dataset_id}/columns/add",
                        json={"steps": steps_from(result["suggestions"]), "note": "Added AI columns"})
    assert added.status_code == 200, added.text
    assert added.json()["version"] == 2

    versions = client.get(f"{API}/datasets/{dataset_id}/plan/versions").json()
    assert versions[0]["note"] == "Added AI columns"

    columns, cells = after_rows(client, dataset_id)
    assert columns == NEW_COLUMNS
    assert [c["first_name"] for c in cells] == ["Rahul", "Priya", "Amit", "Sneha", "Karan"]
    assert cells[2]["last_name"] == "Kumar Patel"
    assert [c["email_email_domain"] for c in cells] == ["gmail.com", "company.in", "gmail.com", "yahoo.com", "company.in"]
    assert [c["order_date_weekday"] for c in cells] == ["Friday", "Sunday", "Friday", "Monday", "Saturday"]
    assert [c["amount_group"] for c in cells] == ["1000-2000", "0-1000", "2000-5000", "1000-2000", "2000-5000"]
    assert [c["region"] for c in cells] == ["West", "North", "West", "South", "North"]


def test_new_columns_are_in_the_applied_file_and_download(client, llm):
    dataset_id = upload(client)
    llm.responses.append(SUGGESTIONS)
    suggestions = client.post(f"{API}/datasets/{dataset_id}/columns/suggest").json()["suggestions"]
    client.post(f"{API}/datasets/{dataset_id}/columns/add", json={"steps": steps_from(suggestions)})

    applied = client.post(f"{API}/datasets/{dataset_id}/apply").json()
    new_types = {"split_column", "extract_part", "date_parts", "bin_numeric", "map_values"}
    entries = [e for e in applied["change_log"] if e["type"] in new_types]
    assert len(entries) == 5 and all(e["status"] == "applied" for e in entries)
    assert applied["columns_after"] == len(NEW_COLUMNS)

    header = client.get(f"{API}/datasets/{dataset_id}/download").text.splitlines()[0]
    assert header.split(",") == NEW_COLUMNS


def test_add_rejects_the_whole_batch_when_a_step_is_invalid(client):
    dataset_id = upload(client)
    response = client.post(f"{API}/datasets/{dataset_id}/columns/add", json={"steps": [
        {"type": "split_column", "params": {"column": "full_name", "into": ["a", "b"]}},
        {"type": "date_parts", "params": {"column": "city"}},  # city is text, not a date
        {"type": "date_parts", "params": {"column": "ghost"}},
    ]})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "INVALID_PLAN" and len(error["details"]["problems"]) == 2
    assert client.get(f"{API}/datasets/{dataset_id}/plan").json()["version"] == 1


def test_suggestions_that_do_not_fit_the_column_type_are_skipped(client, llm):
    dataset_id = upload(client)
    llm.responses.append({"summary": "x", "suggestions": [
        {"type": "date_parts", "params": {"column": "city"}, "reason": "wrong"}]})
    result = client.post(f"{API}/datasets/{dataset_id}/columns/suggest").json()
    assert result["suggestions"] == [] and len(result["warnings"]) == 1
    assert "not a date" in result["warnings"][0]


def test_chat_adds_derived_columns_and_sees_the_column_types(client, llm):
    dataset_id = upload(client)
    llm.responses.append({"reply": "Done", "operations": [
        {"op": "add", "step": {"type": "split_column", "params": {"column": "full_name", "into": ["first_name", "last_name"]}}},
        {"op": "add", "step": {"type": "date_parts", "params": {"column": "order_date", "parts": ["year", "month_name"]}}},
    ]})
    result = client.post(f"{API}/datasets/{dataset_id}/chat",
                         json={"message": "split the name and add the year and month name"}).json()
    assert result["changed"] is True and len(result["applied"]) == 2 and result["rejected"] == []

    prompt = llm.calls[0][1]
    assert '"column_types"' in prompt and '"order_date": "date"' in prompt

    columns, cells = after_rows(client, dataset_id)
    assert "first_name" in columns and "order_date_month_name" in columns
    assert cells[0]["first_name"] == "Rahul" and cells[0]["order_date_month_name"] == "January"


def test_suggest_needs_the_ai_and_a_real_dataset(client):
    assert client.post(f"{API}/datasets/nope/columns/suggest").status_code == 404
    app.dependency_overrides[get_llm] = lambda: DisabledLLM()
    dataset_id = upload(client)
    response = client.post(f"{API}/datasets/{dataset_id}/columns/suggest")
    assert response.status_code == 503 and response.json()["error"]["code"] == "AI_UNAVAILABLE"