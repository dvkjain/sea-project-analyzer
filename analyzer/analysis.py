from uuid import uuid4
from collections import Counter
import pandas as pd

from analyzer.analysis_utils import (
    normalize_boolean_series,
    build_boxplot_payload,
    build_plot_payload,
    serialize_corr_matrix,
)
from analyzer.helpers import classify_column
from analyzer.stats_builders import (
    build_numeric_stats,
    build_date_stats,
    build_boolean_stats,
    build_categorical_stats,
    build_text_stats,
)


def _process_single_column(series: pd.Series, column_name: str, total_rows: int, top_values_limit: int, force_type: str = None):
    """Processes a single column, generating its metadata, statistics, and plot payload."""
    missing_count = int(series.isnull().sum())
    non_null_count = total_rows - missing_count
    unique_vals = int(series.nunique(dropna=True))
    unique_ratio = round((unique_vals / non_null_count) * 100, 2) if non_null_count else 0.0

    inferred_type, is_suggested_id = classify_column(series, column_name)

    # Force type override if requested by the user
    if force_type:
        inferred_type = force_type
        is_suggested_id = (force_type == "Identifier")
    elif is_suggested_id:
        inferred_type = "Identifier"

    base_stats = {
        "type": inferred_type,
        "is_suggested_id": is_suggested_id,
        "missing": missing_count,
        "missing_pct": round((missing_count / total_rows) * 100, 2) if total_rows else 0.0,
        "non_null": non_null_count,
        "unique_values": unique_vals,
        "unique_ratio": unique_ratio,
        "plot": {"type": "none"}
    }

    # Dispatch to specific stat builder based on type
    if inferred_type == "Numeric":
        base_stats.update(build_numeric_stats(series))
        base_stats["boxplot"] = build_boxplot_payload(series)
    elif inferred_type == "Date":
        base_stats.update(build_date_stats(series))
    elif inferred_type == "Boolean":
        base_stats.update(build_boolean_stats(series))
    elif inferred_type == "Text":
        base_stats.update(build_text_stats(series))
    else:
        base_stats.update(build_categorical_stats(series, top_values_limit))

    # Generate plot payload if applicable
    if inferred_type != "Text":
        try:
            base_stats["plot"] = build_plot_payload(series, inferred_type)
        except Exception:
            pass

    return base_stats, inferred_type


def update_report_correlations(report: dict, df: pd.DataFrame):
    """
    Recalculates the correlation matrix and identifies high correlations for numeric and boolean columns.
    Updates the report dictionary with the new correlation data.
    """
    numeric_cols = [col for col, stats in report["columns"].items() if stats["type"] == "Numeric"]
    boolean_cols = [col for col, stats in report["columns"].items() if stats["type"] == "Boolean"]

    comb_cols = numeric_cols + boolean_cols
    high_corr, corr_cols, corr_matrix = [], [], []

    if comb_cols:
        num_df = df[comb_cols].copy()
        for bcol in boolean_cols:
            if bcol in num_df:
                num_df[bcol] = normalize_boolean_series(num_df[bcol])

        threshold = report.get("correlation_threshold", 0.7)
        corr_cols, corr_matrix, high_corr, _ = serialize_corr_matrix(
            num_df.apply(pd.to_numeric, errors="coerce"),
            threshold=threshold
        )

    for item in high_corr:
        col_x, col_y = item["col1"], item["col2"]
        clean_pair = df[[col_x, col_y]].dropna()
        
        sample_df = clean_pair.sample(n=300, random_state=42) if len(clean_pair) > 300 else clean_pair
        
        item["scatter_x"] = sample_df[col_x].tolist()
        item["scatter_y"] = sample_df[col_y].tolist()

    report["correlations"] = high_corr
    report["correlation_matrix"] = {"columns": corr_cols, "matrix": corr_matrix}


def build_report(df: pd.DataFrame, filename: str) -> dict:
    """Builds the comprehensive exploratory data analysis report for the DataFrame."""
    total_rows, total_cols = df.shape
    duplicate_rows = int(df.duplicated().sum())
    
    report = {
        "report_id": uuid4().hex,
        "filename": filename,
        "correlation_threshold": 0.7,
        "total_rows": int(total_rows),
        "total_columns": int(total_cols),
        "total_missing_values": int(df.isnull().sum().sum()),
        "duplicate_rows": duplicate_rows,
        "duplicate_rows_pct": round((duplicate_rows / total_rows) * 100, 2) if total_rows else 0.0,
        "columns": {}, 
        "high_missing_columns": [], 
        "constant_columns": [], 
        "id_columns": [], 
        "high_cardinality_columns": []
    }

    type_counter = Counter()
    grouped_cols = {"Numeric": [], "Date": [], "Boolean": []}

    for col in df.columns:
        stats, col_type = _process_single_column(df[col], col, total_rows, top_values_limit=10)
        
        # Global heuristic check for IDs
        is_id_by_rule = (stats["non_null"] > 0 and stats["unique_ratio"] >= 95 and stats["missing"] == 0 and col_type != "Text")
        
        if stats["is_suggested_id"] or is_id_by_rule:
            stats["type"] = "Identifier"
            stats["is_suggested_id"] = True
            report["id_columns"].append(col)
            
        final_type = stats["type"]
        report["columns"][col] = stats
        
        # Update counters and groups for correlation
        type_counter[final_type] += 1
        if final_type in grouped_cols:
            grouped_cols[final_type].append(col)

        # Check for data quality alerts
        if total_rows > 0:
            if (stats["missing"] / total_rows) >= 0.4:
                report["high_missing_columns"].append(col)
            if stats["unique_values"] <= 1:
                report["constant_columns"].append(col)
                
        if final_type in {"Categorical", "Text", "Identifier"} and stats["non_null"] > 0:
            if stats["unique_values"] >= 15 and stats["unique_ratio"] >= 60:
                report["high_cardinality_columns"].append(col)

    update_report_correlations(report, df)

    report.update({
        "numeric_columns": len(grouped_cols["Numeric"]),
        "date_columns": len(grouped_cols["Date"]),
        "boolean_columns": len(grouped_cols["Boolean"]),
        "text_columns": type_counter.get("Text", 0),
        "categorical_columns": type_counter.get("Categorical", 0),
        "identifier_columns": type_counter.get("Identifier", 0),
        "column_type_counts": dict(type_counter),
    })

    return report


def build_column_detail(report: dict, column_name: str) -> dict:
    """Generates the detail object for a specific column's dedicated page."""
    col_stats = report.get("columns", {}).get(column_name)
    if not col_stats: 
        return None

    notes_map = {
        "Numeric": [
            f"Outliers detected: {col_stats.get('outliers')}", 
            f"Zero count: {col_stats.get('zero_count')}", 
            f"Coefficient of variation: {col_stats.get('coefficient_of_variation')}"
        ],
        "Date": [
            f"Date span: {col_stats.get('date_span_days')} days", 
            f"Earliest date: {col_stats.get('earliest')}", 
            f"Latest date: {col_stats.get('latest')}"
        ],
        "Boolean": [
            f"True count: {col_stats.get('true_count')}", 
            f"False count: {col_stats.get('false_count')}"
        ],
        "Text": [
            f"Average length: {col_stats.get('avg_length')} chars", 
            f"Average words: {col_stats.get('avg_word_count')} words"
        ]
    }

    return {
        "report_id": report["report_id"],
        "filename": report["filename"],
        "column_name": column_name,
        "column_stats": col_stats,
        "correlations": [i for i in report.get("correlations", []) if column_name in (i["col1"], i["col2"])],
        "summary": {
            "total_rows": report["total_rows"], 
            "total_columns": report["total_columns"], 
            "correlation_threshold": report["correlation_threshold"]
        },
        "plot": col_stats.get("plot", {"type": "none"}),
        "extra_notes": notes_map.get(
            col_stats["type"], 
            [f"Most frequent value: {col_stats.get('most_frequent', 'N/A')}", f"Entropy: {col_stats.get('entropy', 'N/A')}"]
        )
    }