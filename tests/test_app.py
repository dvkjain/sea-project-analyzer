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
    assert columns["remote"]["type"] == "Boolean"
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
    # Repeated values, so the columns aren't flagged as IDs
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
    assert sum(c for row in plot["z"] for c in row if c) == 20000
    assert len(plot["sparse_x"]) <= plot["sparse_total"]


def test_pair_plot_rejects_unknown_or_non_numeric_columns():
    report_id = upload()
    assert pair_plot(report_id, "age", "nope").status_code == 404
    assert pair_plot(report_id, "age", "department").status_code == 404   # categorical


# ---------- Boxplot outliers ----------

def heavy_tail_csv(rows: int, outlier_every: int) -> bytes:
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
    assert sorted(all_outliers)[-100:] == sorted(box["outliers"])[-100:]
    assert "Showing 2,000 of 4,000 outliers" in client.get(f"/columns/{report_id}/amount").text


# ---------- PDF charts ----------

def pdf_images(report_id) -> int:
    """Number of images embedded in the report's PDF."""
    return client.get(f"/export/pdf/{report_id}").content.count(b"/Subtype /Image")


def test_pdf_has_the_pearson_and_spearman_heatmaps():
    # A curve, so the two matrices differ (identical images are stored once in a PDF)
    import math
    report_id = upload(two_columns_csv(lambda xs: [math.exp(x / 4) for x in xs]), "curve.csv")
    assert pdf_images(report_id) == 2


def test_pdf_has_no_chart_without_two_numeric_columns():
    report_id = upload(b"name,city\nAna,Lisbon\nBia,Porto\nCaio,Lisbon\n", "text.csv")
    assert pdf_images(report_id) == 0


def test_pdf_survives_markup_in_names():
    report_id = upload(b"a<b>,c\n1,x\n2,y\n3,x\n", "<odd>.csv")
    response = client.get(f"/export/pdf/{report_id}")
    assert response.status_code == 200 and response.content.startswith(b"%PDF")


# ---------- Spearman ----------

def two_columns_csv(y_values) -> bytes:
    x = [i % 50 for i in range(200)]          # repeated values, so x isn't flagged as an ID
    return pd.DataFrame({"x": x, "y": y_values(x)}).to_csv(index=False).encode()


def test_both_matrices_are_stored():
    report = get_report(upload(correlated_csv(200)))
    pearson, spearman = report["correlation_matrix"], report["spearman_matrix"]
    assert pearson["columns"] == spearman["columns"] == ["x", "y"]
    assert spearman["matrix"][0][0] == 1.0


def test_curved_relationship_is_found_by_spearman():
    import math
    report = get_report(upload(two_columns_csv(lambda xs: [math.exp(x / 4) for x in xs]), "curve.csv"))
    (pair,) = report["correlations"]
    assert pair["value"] < 0.7 <= pair["spearman"]       # Pearson alone would have missed it


def test_one_outlier_breaks_pearson_but_not_spearman():
    with_outlier = lambda xs: [1_000_000 if i == 7 else x + i % 3 for i, x in enumerate(xs)]
    report = get_report(upload(two_columns_csv(with_outlier), "outlier.csv"))
    (pair,) = report["correlations"]
    assert abs(pair["value"]) < 0.2 and pair["spearman"] > 0.9


def test_results_page_shows_both_values_and_the_switch():
    html = client.get(f"/reports/{upload(correlated_csv(200))}").text
    assert 'data-method="spearman"' in html
    assert "ρ " in html and "r " in html


def test_pdf_lists_spearman():
    response = client.get(f"/export/pdf/{upload(correlated_csv(200))}")
    assert response.status_code == 200


# ---------- Categorical associations ----------

def associations_csv() -> bytes:
    import numpy as np
    rng = np.random.default_rng(0)
    n = 600
    dept = rng.choice(["Sales", "Eng", "Support"], n)
    city = rng.choice(["Lisbon", "Porto", "Paris", "Lyon"], n)
    return pd.DataFrame({
        "department": dept,
        "salary": (pd.Series(dept).map({"Sales": 50, "Eng": 90, "Support": 40}) + rng.normal(0, 5, n)).round(),
        "city": city,
        "country": pd.Series(city).map({"Lisbon": "PT", "Porto": "PT", "Paris": "FR", "Lyon": "FR"}),
        "remote": np.where(dept == "Eng", "yes", "no"),
        "age": rng.integers(20, 60, n),                                          # unrelated to everything
        "notes": [f"free text comment number {i}" for i in range(n)],            # text: left out
        "store": [f"store-{i % 60}" for i in range(n)],                          # 60 categories: left out
        "store_region": [f"region-{(i % 60) // 6}" for i in range(n)],           # determined by store
    }).to_csv(index=False).encode()


def association_pairs(report):
    return {(a["col1"], a["col2"], a["measure"]) for a in report["associations"]}


def test_categorical_associations_are_found():
    report = get_report(upload(associations_csv(), "assoc.csv"))
    assert association_pairs(report) == {
        ("department", "remote", "cramers_v"),     # only engineers work remotely
        ("city", "country", "cramers_v"),          # a city belongs to one country
        ("department", "salary", "eta"),           # salary depends on department
    }
    values = [a["value"] for a in report["associations"]]
    assert values == sorted(values, reverse=True) and min(values) >= 0.5


def test_columns_with_too_many_categories_are_left_out():
    report = get_report(upload(associations_csv(), "assoc.csv"))
    assert report["columns"]["store"]["unique_values"] == 60
    assert not any("store" in (a["col1"], a["col2"]) for a in report["associations"])


def test_type_change_recomputes_associations():
    report_id = upload(associations_csv(), "assoc.csv")
    assert change_type(report_id, "department", "Text").status_code == 200
    assert association_pairs(get_report(report_id)) == {("city", "country", "cramers_v")}


def test_associations_on_the_page_and_in_the_pdf():
    report_id = upload(associations_csv(), "assoc.csv")
    html = client.get(f"/reports/{report_id}").text
    assert "Categorical associations" in html and "η 0.9" in html
    assert client.get(f"/export/pdf/{report_id}").status_code == 200


def test_categorical_pair_plot_is_a_contingency_table():
    plot = pair_plot(upload(associations_csv(), "assoc.csv"), "city", "country").json()
    assert plot["kind"] == "crosstab" and plot["total"] == 600
    assert sum(map(sum, plot["counts"])) == 600
    for row in plot["z"]:
        assert sorted(row) == [0.0, 100.0]        # every city is 100% in a single country


def test_categorical_boolean_pair_plot_uses_true_false_labels():
    plot = pair_plot(upload(associations_csv(), "assoc.csv"), "department", "remote").json()
    assert plot["kind"] == "crosstab"
    assert set(plot["x"]) == {"True", "False"}


def test_category_to_number_pair_plot_has_one_box_per_category():
    plot = pair_plot(upload(associations_csv(), "assoc.csv"), "department", "salary").json()
    assert plot["kind"] == "boxes" and plot["total"] == 600
    assert [b["category"] for b in plot["boxes"]] == ["Support", "Sales", "Eng"]    # by median
    assert sum(b["count"] for b in plot["boxes"]) == 600
    for box in plot["boxes"]:
        assert box["lowerfence"] <= box["q1"] <= box["median"] <= box["q3"] <= box["upperfence"]


def test_pairs_without_a_chart_are_404():
    report_id = upload(associations_csv(), "assoc.csv")
    assert pair_plot(report_id, "notes", "department").status_code == 404     # text
    assert pair_plot(report_id, "store", "store_region").status_code == 404   # 60 categories
    assert pair_plot(report_id, "salary", "department").status_code == 404    # number -> category


def test_association_rows_open_the_chart():
    html = client.get(f"/reports/{upload(associations_csv(), 'assoc.csv')}").text
    assert 'data-action="open-association"' in html


# ---------- Expiry (reports last REPORT_TTL_HOURS after the upload) ----------

import sqlite3  # noqa: E402
import time  # noqa: E402

import report_store  # noqa: E402


def age_report(report_id, hours):
    """Pretends the report was uploaded `hours` ago (its row and its data file)."""
    with sqlite3.connect(report_store.DB_NAME) as conn:
        conn.execute("UPDATE reports SET created_at = datetime('now', ?) WHERE report_id = ?", (f"-{hours} hours", report_id))
    then = time.time() - hours * 3600
    os.utime(report_store.dataset_path(report_id), (then, then))


def created_at(report_id):
    with sqlite3.connect(report_store.DB_NAME) as conn:
        row = conn.execute("SELECT created_at FROM reports WHERE report_id = ?", (report_id,)).fetchone()
    return row[0] if row else None


def test_expired_report_is_not_served_even_without_new_uploads():
    report_id = upload()
    age_report(report_id, 0.5)
    assert client.get(f"/reports/{report_id}").status_code == 200

    age_report(report_id, 1.5)          # nobody uploads anything in between
    assert client.get(f"/reports/{report_id}").status_code == 404
    assert created_at(report_id) is None                         # deleted, not just hidden
    assert not os.path.exists(report_store.dataset_path(report_id))


def test_type_change_does_not_restart_the_clock():
    report_id = upload()
    age_report(report_id, 0.9)
    before = created_at(report_id)
    assert change_type(report_id, "department", "Text").status_code == 200
    assert created_at(report_id) == before

    age_report(report_id, 1.1)
    assert client.get(f"/reports/{report_id}").status_code == 404
    assert change_type(report_id, "department", "Categorical").status_code == 404   # not "data expired"
