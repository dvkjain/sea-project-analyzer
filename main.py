import os
import io
import pandas as pd

from fastapi import FastAPI, File, UploadFile, Request, HTTPException, Form
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import StreamingResponse, RedirectResponse

from analyzer.analysis import (
    CORRELATED_TYPES,
    analyze_column,
    build_column_detail,
    build_report,
    conversion_error,
    numeric_values,
    summarize_report,
)
from analyzer.analysis_utils import build_pair_plot
from analyzer.pdf_generator import create_pdf_report
from report_store import dataset_path, get_report, save_report

# Folders are resolved from this file, so the app works whatever directory it is started from
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MAX_UPLOAD_BYTES = 4 * 1024 * 1024

app = FastAPI(title="Sea Project - CSV Analyzer")
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")

# Routes are plain `def`: FastAPI runs them in a threadpool, so pandas work never blocks the server.


def read_upload(filename: str, content: bytes) -> pd.DataFrame:
    """Parses an uploaded file into a DataFrame based on its extension."""
    ext = filename.lower().split('.')[-1]
    if ext not in ("csv", "txt", "xls", "xlsx", "json"):
        raise HTTPException(status_code=400, detail="Unsupported file extension.")
    try:
        if ext in ("csv", "txt"):
            try:
                return pd.read_csv(io.BytesIO(content), encoding="utf-8")
            except UnicodeDecodeError:
                return pd.read_csv(io.BytesIO(content), encoding="latin1")
        if ext in ("xls", "xlsx"):
            return pd.read_excel(io.BytesIO(content))
        try:
            return pd.read_json(io.BytesIO(content), lines=True)
        except ValueError:
            return pd.read_json(io.BytesIO(content))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Error reading file: {e}")


def require_report(report_id: str) -> dict:
    report = get_report(report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    return report


def load_dataset(report_id: str) -> pd.DataFrame:
    """The uploaded data of a report (kept for type changes and pair plots)."""
    parquet_path = dataset_path(report_id)
    if not os.path.exists(parquet_path):
        raise HTTPException(status_code=400, detail="Original data expired or missing.")
    return pd.read_parquet(parquet_path)


@app.get("/")
def home(request: Request):
    """Renders the upload homepage."""
    return templates.TemplateResponse(request=request, name="index.html")


@app.post("/analyze")
def analyze_csv(file: UploadFile = File(...)):
    """Handles file upload, parses data, generates the initial report, and redirects to results."""
    filename = file.filename or "uploaded"
    content = file.file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=400, detail="The uploaded file exceeds the maximum allowed size of 4 MB.")

    df = read_upload(filename, content)
    report = build_report(df, filename)
    save_report(report)

    # Keep the original data so the report can be recalculated when a column's type changes
    df.to_parquet(dataset_path(report["report_id"]))

    # Post/Redirect/Get: reloading the results page won't resubmit the upload
    return RedirectResponse(url=f"/reports/{report['report_id']}", status_code=303)


@app.get("/reports/{report_id}")
def results_view(request: Request, report_id: str):
    """Renders the main dashboard for a generated report."""
    return templates.TemplateResponse(request=request, name="results.html", context={"data": require_report(report_id)})


@app.get("/reports/{report_id}/pair")
def pair_plot(report_id: str, x: str, y: str):
    """Data for the plot of two correlated columns, built from all rows when the user opens it."""
    report = require_report(report_id)
    df = load_dataset(report_id)

    columns = report["columns"]
    for name in (x, y):
        if name not in df.columns or columns.get(name, {}).get("type") not in CORRELATED_TYPES:
            raise HTTPException(status_code=404, detail=f"No numeric or boolean column named '{name}'.")

    return build_pair_plot(numeric_values(df[x], columns[x]["type"]), numeric_values(df[y], columns[y]["type"]))


@app.post("/update_column_type/{report_id}")
def update_column_type(report_id: str, column_name: str = Form(...), new_type: str = Form(...)):
    """Updates the data type of a specific column and recalculates the report."""
    report = require_report(report_id)
    df = load_dataset(report_id)
    if column_name not in df.columns:
        raise HTTPException(status_code=404, detail="Column not found in dataset.")

    error = conversion_error(df[column_name], column_name, new_type)
    if error:
        raise HTTPException(status_code=400, detail=error)

    report["columns"][column_name], _ = analyze_column(df[column_name], column_name, len(df), force_type=new_type)
    summarize_report(report, df)
    save_report(report)
    return {"status": "success", "message": "Column updated"}


@app.get("/export/pdf/{report_id}")
def export_report_pdf(report_id: str):
    """Generates and returns a downloadable PDF version of the report."""
    return StreamingResponse(
        create_pdf_report(require_report(report_id)),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=report_{report_id}.pdf"},
    )


@app.get("/columns/{report_id}/{column_name:path}")
def column_detail(request: Request, report_id: str, column_name: str):
    """Renders the detailed view for a specific column."""
    column = build_column_detail(require_report(report_id), column_name)
    if not column:
        raise HTTPException(status_code=404, detail="Column not found")
    return templates.TemplateResponse(request=request, name="column_detail.html", context={"column": column})


if __name__ == "__main__":
    # `python main.py` starts the server with auto-reload (same as `uvicorn main:app --reload`)
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=True)
