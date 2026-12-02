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


# ---------- Pair plot (opened from a strong correlation) ----------

def correlated_csv(rows: int) -> bytes:
    # Repeated values keep the columns from being flagged as IDs; y follows x closely
    x = [(i * 37) % (rows // 4) for i in range(rows)]
    return pd.DataFrame({"x": x, "y": [v * 2 + (i % 5) for i, v in enumerate(x)]}).to_csv(index=False).encode()


def pair_plot(report_id, x="x", y="y"):
    return client.get(f"/reports/{report_id}/pair", params={"x": x, "y": y})


def test_strong_pairs_store_no_points_in_the_report():
    report = get_report(upload(correlated_csv(200)))
    assert [(c["col1"], c["col2"]) for c in report["correlations"]] == [("x", "y")]
    assert "scatter_x" not in report["correlations"][0]


def test_small_pair_plot_has_every_point():
    plot = pair_plot(upload(correlated_csv(200))).json()
    assert plot["kind"] == "points"
    assert plot["total"] == len(plot["x"]) == len(plot["y"]) == 200


def test_large_pair_plot_is_a_density_map_of_all_rows():
    plot = pair_plot(upload(correlated_csv(20000))).json()
    assert plot["kind"] == "density"
    assert plot["total"] == 20000
    assert sum(c for row in plot["z"] for c in row if c) == 20000     # every row is counted in the grid
    assert len(plot["sparse_x"]) <= plot["sparse_total"]


def test_pair_plot_rejects_unknown_or_non_numeric_columns():
    report_id = upload()
    assert pair_plot(report_id, "age", "nope").status_code == 404
    assert pair_plot(report_id, "age", "department").status_code == 404   # categorical


# ---------- Boxplot outliers ----------

def heavy_tail_csv(rows: int, outlier_every: int) -> bytes:
    # Values 0-99, plus a far-away value on every `outlier_every`-th row (the outliers)
    values = [1000 + i if i % outlier_every == 0 else i % 100 for i in range(rows)]
    return pd.DataFrame({"amount": values}).to_csv(index=False).encode()


def test_boxplot_draws_every_outlier_when_there_are_few():
    report_id = upload(heavy_tail_csv(1000, 10), "few.csv")
    box = get_report(report_id)["columns"]["amount"]["boxplot"]
    assert len(box["outliers"]) == box["outliers_total"] == 100
    assert "Showing" not in client.get(f"/columns/{report_id}/amount").text


def test_boxplot_keeps_the_extremes_and_says_so_when_capped():
    report_id = upload(heavy_tail_csv(20000, 5), "many.csv")
    stats = get_report(report_id)["columns"]["amount"]
    box = stats["boxplot"]
    all_outliers = [1000 + i for i in range(0, 20000, 5)]

    assert box["outliers_total"] == len(all_outliers) == stats["outliers"] == 4000
    assert len(box["outliers"]) == 2000
    assert min(all_outliers) in box["outliers"] and max(all_outliers) in box["outliers"]
    assert sorted(all_outliers)[-100:] == sorted(box["outliers"])[-100:]     # the 100 highest are all drawn
    assert "Showing 2,000 of 4,000 outliers" in client.get(f"/columns/{report_id}/amount").text
