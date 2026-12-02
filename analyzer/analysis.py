"""Builds the report: per-column stats, then everything report-wide."""
from uuid import uuid4
from collections import Counter

import pandas as pd

from analyzer.charts import build_boxplot_payload, build_plot_payload
from analyzer.column_types import classify_column, to_bool
from analyzer.correlations import update_report_associations, update_report_correlations
from analyzer.stats_builders import (
    build_numeric_stats,
    build_date_stats,
    build_boolean_stats,
    build_categorical_stats,
    build_text_stats,
)


def analyze_column(series: pd.Series, column_name: str, total_rows: int, top_values_limit: int = 10, force_type: str = None):
    """Stats and plot payload for one column, as its detected type or as force_type."""
    missing_count = int(series.isnull().sum())
    non_null_count = total_rows - missing_count
    unique_vals = int(series.nunique(dropna=True))
    unique_ratio = round((unique_vals / non_null_count) * 100, 2) if non_null_count else 0.0

    inferred_type, is_suggested_id = classify_column(series, column_name)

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

    if inferred_type != "Text":
        try:
            base_stats["plot"] = build_plot_payload(series, inferred_type)
        except Exception:
            pass

    return base_stats, inferred_type


def conversion_error(series: pd.Series, column_name: str, new_type: str):
    """Why the column can't be switched to new_type, or None if it can."""
    values = series.dropna()
    if values.empty:
        return None

    if new_type == "Numeric" and pd.to_numeric(values, errors="coerce").dropna().empty:
        return f"Cannot change '{column_name}' to Numeric. The text inside cannot be read as numbers."

    if new_type == "Date" and pd.to_datetime(values, errors="coerce").dropna().empty:
        return f"Cannot change '{column_name}' to Date. The data format is not recognized as valid dates."

    if new_type == "Boolean":
        unique_vals = values.unique()
        if len(unique_vals) != 2:
            return f"Cannot change '{column_name}' to Boolean. It requires exactly 2 unique values, but has {len(unique_vals)}."
        if any(to_bool(v) is None for v in unique_vals):
            return f"Cannot change '{column_name}' to Boolean. The values must be recognized boolean terms (e.g., True/False, 1/0, Yes/No)."

    return None


def summarize_report(report: dict, df: pd.DataFrame):
    """Recomputes alerts, type counts, correlations and associations; used by upload and type changes."""
    columns = report["columns"]
    total_rows = report["total_rows"]

    def flagged(condition):
        return [name for name, stats in columns.items() if condition(stats)]

    report["id_columns"] = flagged(lambda s: s["type"] == "Identifier")
    report["high_missing_columns"] = flagged(lambda s: total_rows > 0 and s["missing"] / total_rows >= 0.4)
    report["constant_columns"] = flagged(lambda s: total_rows > 0 and s["unique_values"] <= 1)
    report["high_cardinality_columns"] = flagged(
        lambda s: s["type"] in {"Categorical", "Text", "Identifier"}
        and s["non_null"] > 0 and s["unique_values"] >= 15 and s["unique_ratio"] >= 60
    )

    update_report_correlations(report, df)
    update_report_associations(report, df)

    type_counts = Counter(stats["type"] for stats in columns.values())
    report.update({
        "numeric_columns": type_counts.get("Numeric", 0),
        "date_columns": type_counts.get("Date", 0),
        "boolean_columns": type_counts.get("Boolean", 0),
        "text_columns": type_counts.get("Text", 0),
        "categorical_columns": type_counts.get("Categorical", 0),
        "identifier_columns": type_counts.get("Identifier", 0),
        "column_type_counts": dict(type_counts),
    })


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
    }

    for col in df.columns:
        stats, col_type = analyze_column(df[col], col, total_rows)

        # Only on upload: a type the user picks later is never overridden
        is_id_by_rule = (stats["non_null"] > 0 and stats["unique_ratio"] >= 95 and stats["missing"] == 0 and col_type != "Text")
        if stats["is_suggested_id"] or is_id_by_rule:
            stats["type"] = "Identifier"
            stats["is_suggested_id"] = True

        report["columns"][col] = stats

    summarize_report(report, df)
    return report


def build_column_detail(report: dict, column_name: str) -> dict:
    """Generates the detail object for a specific column's dedicated page."""
    col_stats = report.get("columns", {}).get(column_name)
    if not col_stats:
        return None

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
    }
