# Sea Analyzer

![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Pandas](https://img.shields.io/badge/Pandas-150458?logo=pandas&logoColor=white)
![Plotly](https://img.shields.io/badge/Plotly-3F4F75?logo=plotly&logoColor=white)

**Sea Analyzer** is a web app for automated exploratory data analysis. Upload a CSV, Excel or JSON file and get, in a few seconds: the type of every column, summary statistics, outliers, data quality alerts, correlations, associations between categories, interactive charts and a PDF report.

**Live demo:** https://sea-analyzer.onrender.com (free hosting: the first request after a while can take about a minute to wake the server up)

---

## Features

- **Column type detection.** Each column is classified as numeric, categorical, boolean, date, text or identifier, and the type can be changed per column from the report. Identifiers (IDs, codes, keys) are kept out of the statistics so they don't distort them.
- **Statistics per type.**
  - *Numeric:* mean, median, standard deviation, quartiles, outliers (1.5 × IQR), skewness, kurtosis, coefficient of variation.
  - *Categorical:* most frequent value, top values and entropy.
  - *Boolean:* true/false counts.
  - *Date:* earliest, latest and span.
  - *Text:* character and word lengths.
- **Data quality alerts.** Duplicate rows, mostly-missing columns (≥ 40%), constant columns and detected identifiers.
- **Correlations.**
  - *Pearson and Spearman* matrices for numeric and boolean columns, with a switch between the two.
  - *Strong pairs:* a pair is listed when |r| or |ρ| ≥ 0.7, with both values shown, so curved relationships and outlier-distorted ones aren't missed.
- **Categorical associations.** Cramér's V (bias-corrected) between categorical columns, and the correlation ratio η between a categorical and a numeric column.
- **Interactive charts** (Plotly):
  - histograms, boxplots and category bar charts for each column;
  - a chart for each strong pair, opened on click and built from **all** rows: a scatter plot up to 5,000 points, a density map with the isolated points drawn on top for larger data, a contingency heatmap for two categorical columns, or one boxplot per category.
- **PDF export** with the summary, alerts, strong correlations, associations, both correlation heatmaps and the statistics of every analyzed column (identifiers are left out).
- **Light and dark mode**, charts included.

## How it works

```mermaid
flowchart LR
    Browser["Browser<br/>pages and charts"] <--> Server["main.py<br/>FastAPI routes"]
    Server --> Analyzer["analyzer/<br/>statistics and PDF"]
    Server --> Store["report_store.py<br/>temporary storage"]
```

The layers have one job each:

| Layer | Responsibility |
|---|---|
| `templates/`, `static/` | Show the report. The browser receives summaries (histogram bins, quartiles, matrices) and only draws them with Plotly. |
| `main.py` | HTTP routes: parse the request, call the analyzer, render a page or return JSON. |
| `analyzer/` | Pure analysis: a DataFrame goes in, a report (a plain dict) comes out. No knowledge of HTTP or storage. |
| `report_store.py` | Saves and loads reports (SQLite) and the uploaded data (Parquet), and deletes them when they expire. |

### Design decisions

- **Statistics are computed once, on the server.** The browser never receives the raw data, only what each chart needs. Pages stay light even for large files, and the numbers on the page, in the PDF and in the charts always match.
- **Charts use all the data.** Histograms, boxplots and heatmaps are computed from every row. When a chart would be unreadable or too heavy (a scatter plot with tens of thousands of points, thousands of outlier dots), it switches to a density view or draws a capped sample that always includes the most extreme values, and the caption says so.
- **The right measure for each pair of types.** Pearson and Spearman need ordered values, so categories are never turned into numbers for them. Categorical columns get Cramér's V and η instead, and text and identifier columns are left out entirely.
- **Ephemeral by design.** Reports and uploaded data are deleted one hour after the upload: the rule is checked whenever a report is opened and at every new upload, and at most 1,000 reports are kept. On the free Render plan the server's disk is also wiped whenever the service sleeps (after 15 minutes without visits) or is redeployed.
- **Simple stack.** Server-rendered pages with one small JavaScript file. No frontend framework and no build step.

## Project structure

```
main.py                 HTTP routes
report_store.py         SQLite + Parquet storage, expiry
analyzer/
  column_types.py       type detection, boolean values, column conversions
  stats_builders.py     statistics for each column type
  charts.py             chart payloads (histogram, boxplot, scatter/density, contingency, boxes)
  correlations.py       Pearson, Spearman, strong pairs, Cramér's V, correlation ratio
  analysis.py           builds the report: one column at a time, then report-wide values
  pdf_generator.py      PDF export and its heatmaps (matplotlib)
templates/              Jinja pages: base layout, upload, report, column details, macros
static/                 app.js (interactions and Plotly charts), styles.css
tests/test_app.py       end-to-end tests through the HTTP routes
```

## Tech stack

- **Backend:** Python, FastAPI, SQLite
- **Data processing:** pandas, NumPy, PyArrow (Parquet)
- **Frontend:** Jinja templates, CSS, vanilla JavaScript
- **Charts:** Plotly.js on the page, matplotlib in the PDF
- **PDF:** ReportLab

## Online access

No installation needed: you can also use the app in your browser at

https://sea-analyzer.onrender.com

## Running locally

Requires **Python 3.10 or newer**.

```bash
git clone https://github.com/dvkjain/sea-project-analyzer.git
cd sea-project-analyzer

python -m venv .venv
source .venv/bin/activate        # on Windows: .venv\Scripts\activate
pip install -r requirements.txt

python main.py                   # or: uvicorn main:app --reload
```

Then open http://127.0.0.1:8000. The server restarts by itself when a Python file changes.

Supported uploads: CSV, XLSX and JSON (up to 4 MB). Legacy `.xls` files additionally need `pip install xlrd`.

## Running tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests in `tests/test_app.py` go through the app the way a user does: they upload sample datasets, open every page, change column types, open the pair charts, export the PDF and check that reports expire. They store their data in a temporary folder, never in the project.
