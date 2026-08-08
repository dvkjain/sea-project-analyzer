import os
import io
from collections import Counter
import pandas as pd

from fastapi import FastAPI, File, UploadFile, Request, HTTPException, Form
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import StreamingResponse, RedirectResponse
from fastapi.concurrency import run_in_threadpool

from analyzer.analysis import build_column_detail, build_report, _process_single_column, update_report_correlations
from report_store import get_report, save_report
from analyzer.pdf_generator import create_pdf_report

# Ensure the directory for storing uploaded dataframes exists
os.makedirs("data_store", exist_ok=True)

app = FastAPI(title="Sea Project - CSV Analyzer")
templates = Jinja2Templates(directory="templates")
app.mount("/static", StaticFiles(directory="static"), name="static")

@app.get("/")
async def home(request: Request):
    """Renders the upload homepage."""
    return templates.TemplateResponse(request=request, name="index.html")

@app.post("/analyze")
async def analyze_csv(file: UploadFile = File(...)):
    """Handles file upload, parses data, generates the initial report, and redirects to results."""
    filename = file.filename or "uploaded"
    content = await file.read()
    
    # Restrict file size to 4MB
    max_size = 4 * 1024 * 1024
    if len(content) > max_size:
        raise HTTPException(status_code=400, detail="The uploaded file exceeds the maximum allowed size of 4 MB.")

    ext = filename.lower().split('.')[-1]
    
    # Parse the file based on its extension using threadpool to avoid blocking the event loop
    try:
        if ext in ("csv", "txt"):
            try:
                df = await run_in_threadpool(pd.read_csv, io.BytesIO(content), encoding="utf-8")
            except UnicodeDecodeError:
                df = await run_in_threadpool(pd.read_csv, io.BytesIO(content), encoding="latin1")
        elif ext in ("xls", "xlsx"):
            df = await run_in_threadpool(pd.read_excel, io.BytesIO(content))
        elif ext == "json":
            try:
                df = await run_in_threadpool(pd.read_json, io.BytesIO(content), lines=True)
            except ValueError:
                df = await run_in_threadpool(pd.read_json, io.BytesIO(content))
        else:
            raise HTTPException(status_code=400, detail="Unsupported file extension.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Error reading file: {e}")

    # Process data and generate the report
    report = await run_in_threadpool(build_report, df, filename)
    save_report(report)
    
    # Save the original dataframe to disk for future column type updates
    await run_in_threadpool(df.to_parquet, f"data_store/{report['report_id']}.parquet")

    # Use PRG (Post/Redirect/Get) pattern to avoid form resubmission
    return RedirectResponse(url=f"/reports/{report['report_id']}", status_code=303)


@app.get("/reports/{report_id}")
async def results_view(request: Request, report_id: str):
    """Renders the main dashboard for a generated report."""
    report = get_report(report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
        
    return templates.TemplateResponse(
        request=request,
        name="results.html",
        context={"data": report},
    )


@app.post("/update_column_type/{report_id}")
async def update_column_type(report_id: str, column_name: str = Form(...), new_type: str = Form(...)):
    """Updates the data type of a specific column and recalculates its statistics."""
    report = get_report(report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
        
    parquet_path = f"data_store/{report_id}.parquet"
    if not os.path.exists(parquet_path):
        raise HTTPException(status_code=400, detail="Original data expired or missing.")
        
    df = await run_in_threadpool(pd.read_parquet, parquet_path)
    if column_name not in df.columns:
        raise HTTPException(status_code=404, detail="Column not found in dataset.")

    valid_series = df[column_name].dropna()
    
    # Compatibility checks for forcing Numeric and Date conversions
    if not valid_series.empty:
        if new_type == "Numeric":
            test_numeric = pd.to_numeric(valid_series, errors="coerce").astype(float)
            if test_numeric.dropna().empty:
                raise HTTPException(status_code=400, detail=f"Cannot change '{column_name}' to Numeric. The text inside cannot be read as numbers.")
        elif new_type == "Date":
            test_date = pd.to_datetime(valid_series, errors="coerce")
            if test_date.dropna().empty:
                raise HTTPException(status_code=400, detail=f"Cannot change '{column_name}' to Date. The data format is not recognized as valid dates.")
        elif new_type == "Boolean":
            # Extract unique non-null values
            unique_vals = valid_series.dropna().unique()
            
            # Check if the column has exactly two categories
            if len(unique_vals) != 2:
                raise HTTPException(
                    status_code=400,
                    detail=f"Cannot change '{column_name}' to Boolean. It requires exactly 2 unique values, but has {len(unique_vals)}."
                )
            
            # Check if those categories are recognized boolean terms
            from analyzer.helpers import BOOL_VALS
            accepted_strs = {str(v).lower() for v in BOOL_VALS}
            norm_unique = {str(v).strip().lower() for v in unique_vals}
            
            if not norm_unique.issubset(accepted_strs):
                raise HTTPException(
                    status_code=400,
                    detail=f"Cannot change '{column_name}' to Boolean. The values must be recognized boolean terms (e.g., True/False, 1/0, Yes/No)."
                )

    # Recalculate statistics for the column with the forced type
    new_stats, _ = await run_in_threadpool(
        _process_single_column, 
        df[column_name], 
        column_name, 
        len(df), 
        top_values_limit=10, 
        force_type=new_type 
    )
    
    report["columns"][column_name] = new_stats
    
    # Update the id_columns list efficiently using a set
    id_cols = set(report.get("id_columns", []))
    if new_type == "Identifier":
        id_cols.add(column_name)
    else:
        id_cols.discard(column_name)
    report["id_columns"] = list(id_cols)
            
    # Recalculate global column counters using Counter for an O(N) single-pass update
    type_counts = Counter(c["type"] for c in report["columns"].values())
    report["numeric_columns"] = type_counts.get("Numeric", 0)
    report["categorical_columns"] = type_counts.get("Categorical", 0)
    report["boolean_columns"] = type_counts.get("Boolean", 0)
    report["text_columns"] = type_counts.get("Text", 0)

    await run_in_threadpool(update_report_correlations, report, df)
    
    save_report(report) 
    return {"status": "success", "message": "Column updated"}


@app.get("/export/pdf/{report_id}")
async def export_report_pdf(report_id: str):
    """Generates and returns a downloadable PDF version of the report."""
    report = get_report(report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    
    # Generate PDF in threadpool to prevent CPU blocking
    pdf_buffer = await run_in_threadpool(create_pdf_report, report)
    
    return StreamingResponse(
        pdf_buffer, 
        media_type="application/pdf", 
        headers={"Content-Disposition": f"attachment; filename=report_{report_id}.pdf"}
    )


@app.get("/columns/{report_id}/{column_name:path}")
async def column_detail(request: Request, report_id: str, column_name: str):
    """Renders the detailed view for a specific column."""
    report = get_report(report_id)
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")

    column = build_column_detail(report, column_name)
    if not column:
        raise HTTPException(status_code=404, detail="Column not found")

    return templates.TemplateResponse(
        request=request,
        name="column_detail.html",
        context={"column": column},
    )