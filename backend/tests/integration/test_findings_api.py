import csv
import io


def test_findings_endpoint_reports_profile_issues_and_cast_suggestions(client):
    buffer = io.StringIO()
    csv.writer(buffer).writerows([
        ["id", "amount", "comment", "name", "name_copy"],
        ["001", "10", "", "A", "A"],
        ["002", "20", "good", "B", "B"],
        ["002", "20", "good", "B", "B"],
    ])
    uploaded = client.post(
        "/api/v1/datasets",
        files={"file": ("findings.csv", buffer.getvalue().encode(), "text/csv")},
    )
    assert uploaded.status_code == 201, uploaded.text

    response = client.get(f"/api/v1/datasets/{uploaded.json()['id']}/findings")
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["total"] == len(result["findings"])

    findings = {(finding["code"], finding["column"]): finding for finding in result["findings"]}
    assert findings[("duplicate_rows", None)]["affected_rows"] == 1
    assert findings[("duplicate_rows", None)]["suggested_step"] is None
    assert "confirm a stable key or timestamp" in findings[("duplicate_rows", None)]["description"]
    assert findings[("duplicate_columns", None)]["affected_columns"] == ["name", "name_copy"]
    assert findings[("missing_values", "comment")]["affected_rows"] == 1
    assert findings[("type_cast", "amount")]["suggested_step"]["params"] == {
        "column": "amount", "to": "integer",
    }
    assert ("type_cast", "id") not in findings
