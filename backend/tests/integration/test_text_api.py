import csv
import io

API = "/api/v1"

ROWS = [
    ["id", "feedback", "tags"],
    ["1", "I love this product, it is great!", "Fast/,Quality"],
    ["2", "Terrible service and awful support.", "Slow"],
    ["3", "Received on Monday", "Delivery"],
    ["4", "Great phone, fast delivery!", "Fast/,Quality/,Value"],
    ["5", "The box was damaged and the delivery was late.", "Slow/,Delivery"],
    ["6", "", "Value"],
    ["7", "Love it. Excellent quality and good value.", "Quality"],
]


def upload(client) -> str:
    buffer = io.StringIO()
    csv.writer(buffer).writerows(ROWS)
    response = client.post(f"{API}/datasets",
                           files={"file": ("feedback.csv", buffer.getvalue().encode(), "text/csv")})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def add_steps(client, dataset_id: str, steps: list[dict]) -> None:
    plan = client.get(f"{API}/datasets/{dataset_id}/plan").json()
    plan["steps"].extend(steps)
    assert client.put(f"{API}/datasets/{dataset_id}/plan", json=plan).status_code == 200


def test_text_steps_add_columns_to_every_row(client):
    dataset_id = upload(client)
    add_steps(client, dataset_id, [
        {"id": "t1", "type": "sentiment", "params": {"column": "feedback"}},
        {"id": "t2", "type": "text_stats", "params": {"column": "feedback"}},
        {"id": "t3", "type": "count_items", "params": {"column": "tags"}},
    ])
    page = client.get(f"{API}/datasets/{dataset_id}/rows", params={"source": "after"}).json()
    assert page["total"] == 7 and len(page["columns"]) == 10
    for name in ("feedback_sentiment_label", "feedback_word_count", "tags_count"):
        assert name in page["columns"]

    cells = [row["cells"] for row in page["rows"]]
    labels = [c["feedback_sentiment_label"] for c in cells]
    assert labels[0] == "positive" and labels[1] == "negative" and labels[2] == "neutral"
    assert labels[3] == "positive" and labels[5] is None and labels[6] == "positive"
    assert cells[0]["feedback_word_count"] == 7
    assert [cells[0]["tags_count"], cells[3]["tags_count"], cells[4]["tags_count"]] == [2, 3, 2]


def test_text_columns_and_summary(client):
    dataset_id = upload(client)
    columns = {c["column"]: c for c in client.get(f"{API}/datasets/{dataset_id}/text/columns").json()}
    assert columns["feedback"]["is_free_text"] is True
    assert columns["tags"]["is_free_text"] is False
    assert "id" not in columns

    summary = client.get(f"{API}/datasets/{dataset_id}/text/summary", params={"column": "feedback"}).json()
    assert summary["rows_analyzed"] == 6 and summary["rows_empty"] == 1
    sentiment = summary["sentiment"]
    assert sentiment["positive"] + sentiment["neutral"] + sentiment["negative"] == 6
    assert sentiment["positive"] >= 3 and sentiment["negative"] >= 1
    counts = {w["word"]: w["count"] for w in summary["top_words"]}
    assert counts["delivery"] == 2 and counts["love"] == 2
    assert summary["top_positive"] and summary["top_negative"]


def test_text_endpoint_errors(client):
    dataset_id = upload(client)
    missing = client.get(f"{API}/datasets/{dataset_id}/text/summary", params={"column": "ghost"})
    assert missing.status_code == 422 and missing.json()["error"]["code"] == "COLUMN_NOT_FOUND"

    add_steps(client, dataset_id, [{"id": "c1", "type": "cast_type", "params": {"column": "id", "to": "integer"}}])
    numeric = client.get(f"{API}/datasets/{dataset_id}/text/summary", params={"column": "id"})
    assert numeric.status_code == 422 and numeric.json()["error"]["code"] == "TEXT_COLUMN_REQUIRED"


def test_chat_adds_a_sentiment_step(client, llm):
    dataset_id = upload(client)
    llm.responses.append({
        "reply": "I added sentiment for the feedback column.",
        "operations": [{"op": "add", "step": {
            "type": "sentiment", "params": {"column": "feedback", "outputs": ["score", "label"]}}}],
    })
    result = client.post(f"{API}/datasets/{dataset_id}/chat",
                         json={"message": "add sentiment for the feedback column"}).json()
    assert result["changed"] is True and result["plan"]["steps"][-1]["type"] == "sentiment"

    log = client.post(f"{API}/datasets/{dataset_id}/apply").json()["change_log"]
    entry = next(e for e in log if e["type"] == "sentiment")
    assert entry["status"] == "applied" and entry["cols_after"] == entry["cols_before"] + 2


def test_chat_rejects_unknown_text_metrics(client, llm):
    dataset_id = upload(client)
    llm.responses.append({
        "reply": "Done",
        "operations": [{"op": "add", "step": {
            "type": "text_stats", "params": {"column": "feedback", "metrics": ["vibes"]}}}],
    })
    result = client.post(f"{API}/datasets/{dataset_id}/chat", json={"message": "measure the vibes"}).json()
    assert result["changed"] is False and len(result["rejected"]) == 1