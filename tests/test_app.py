"""
End-to-end tests through the HTTP routes: upload, every page, type changes, PDF export.

Run with:  pip install -r requirements-dev.txt && pytest
"""
import os
import tempfile

# Keep test reports and datasets out of the project folder (read when report_store is imported)
os.environ["SEA_DATA_DIR"] = tempfile.mkdtemp(prefix="sea-tests-")

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import main
from report_store import get_report

client = TestClient(main.app)

HOSTILE_NAME = "x');alert(1);('"


def sample_csv() -> bytes:
    n = 40
    return pd.DataFrame({
        "employee_id": range(1001, 1001 + n),
        "department": ["Sales", "Engineering", "Support", "Marketing"] * 10,
        "age": [22 + (i * 7) % 30 for i in range(n)],
        "remote": ["Yes", "No"] * 20,
        # Repeated dates: a column of all-distinct values would be flagged as an ID
        "hired": pd.date_range("2020-01-01", periods=n // 2, freq="9D").repeat(2).strftime("%Y-%m-%d"),
        # Long, mostly unique text: used to crash with "bool is not JSON serializable"
        "notes": [f"Employee {i} has been working on the quarterly reporting project for a while" for i in range(n)],
        HOSTILE_NAME: [i % 3 for i in range(n)],
    }).to_csv(index=False).encode()


def upload(content: bytes = None, filename: str = "sample.csv") -> str:
    response = client.post("/analyze", files={"file": (filename, content or sample_csv())}, follow_redirects=False)
    assert response.status_code == 303, response.text
    return response.headers["location"].rsplit("/", 1)[1]


def change_type(report_id, column, new_type):
    return client.post(f"/update_column_type/{report_id}", data={"column_name": column, "new_type": new_type})


def test_upload_and_every_page_renders():
    report_id = upload()
    assert client.get("/").status_code == 200
    assert client.get(f"/reports/{report_id}").status_code == 200
    for column in get_report(report_id)["columns"]:
        assert client.get(f"/columns/{report_id}/{column}").status_code == 200, column


def test_detected_types():
    columns = get_report(upload())["columns"]
    assert columns["employee_id"]["type"] == "Identifier"
    assert columns["department"]["type"] == "Categorical"
    assert columns["age"]["type"] == "Numeric"
    assert columns["remote"]["type"] == "Boolean"      # capitalised Yes/No
    assert columns["hired"]["type"] == "Date"
    assert columns["notes"]["type"] == "Text"


def test_boolean_spellings_are_counted():
    report_id = upload(b"flag\nt\nf\nt\n", "flags.csv")
    flag = get_report(report_id)["columns"]["flag"]
    assert flag["type"] == "Boolean"
    assert (flag["true_count"], flag["false_count"]) == (2, 1)
    assert flag["plot"]["values"] == [2, 1]


def test_type_change_recomputes_the_report():
    report_id = upload()
    assert change_type(report_id, "employee_id", "Numeric").status_code == 200

    report = get_report(report_id)
    assert report["columns"]["employee_id"]["type"] == "Numeric"
    assert "employee_id" not in report["id_columns"]
    assert report["identifier_columns"] == 0
    assert report["numeric_columns"] == 2
    assert "employee_id" in report["correlation_matrix"]["columns"]


def test_type_change_rejects_incompatible_data():
    response = change_type(upload(), "department", "Numeric")
    assert response.status_code == 400
    assert "cannot be read as numbers" in response.json()["detail"]


def test_column_names_cannot_inject_script():
    html = client.get(f"/reports/{upload()}").text
    assert "onclick" not in html
    assert HOSTILE_NAME not in html          # only its escaped form appears


@pytest.mark.parametrize("filename, content", [
    ("data.pdf", b"%PDF"),
    ("broken.xlsx", b"not a spreadsheet"),
])
def test_bad_uploads_are_rejected(filename, content):
    response = client.post("/analyze", files={"file": (filename, content)})
    assert response.status_code == 400


def test_pdf_export():
    response = client.get(f"/export/pdf/{upload()}")
    assert response.status_code == 200
    assert response.content.startswith(b"%PDF")


def test_unknown_report_is_404():
    assert client.get("/reports/nope").status_code == 404
