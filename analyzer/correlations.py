"""Correlations (Pearson, Spearman) and categorical associations (Cramér's V, correlation ratio)."""
from typing import Any, Dict, List

import numpy as np
import pandas as pd

from analyzer.column_types import CORRELATED_TYPES, category_values, numeric_values


def correlation_matrix(df: pd.DataFrame, method: str = "pearson") -> pd.DataFrame:
    if df.shape[1] <= 1:
        return pd.DataFrame()
    return df.corr(method=method)


def matrix_payload(corr: pd.DataFrame) -> Dict[str, Any]:
    """The matrix for the heatmaps: rounded, with undefined cells (e.g. a constant column) as 0."""
    return {"columns": corr.columns.tolist(), "matrix": corr.round(2).fillna(0.0).values.tolist()}


def strong_pairs(pearson: pd.DataFrame, spearman: pd.DataFrame, threshold: float = 0.7) -> List[Dict[str, Any]]:
    """Pairs where Pearson or Spearman reaches the threshold, with both values."""
    def rounded(value):
        return round(float(value), 2) if pd.notna(value) else None

    pairs = []
    columns = pearson.columns
    for i in range(len(columns)):
        for j in range(i + 1, len(columns)):
            r, rho = pearson.iloc[i, j], spearman.iloc[i, j]
            if any(pd.notna(v) and abs(v) >= threshold for v in (r, rho)):
                pairs.append({"col1": columns[i], "col2": columns[j], "value": rounded(r), "spearman": rounded(rho)})
    return pairs


def update_report_correlations(report: dict, df: pd.DataFrame):
    """Pearson and Spearman matrices and strong pairs for the numeric and boolean columns."""
    columns = report["columns"]
    comb_cols = [col for t in CORRELATED_TYPES for col, stats in columns.items() if stats["type"] == t]
    num_df = pd.DataFrame({col: numeric_values(df[col], columns[col]["type"]) for col in comb_cols})

    pearson = correlation_matrix(num_df, "pearson")
    spearman = correlation_matrix(num_df, "spearman")

    report["correlations"] = strong_pairs(pearson, spearman, report.get("correlation_threshold", 0.7))
    report["correlation_matrix"] = matrix_payload(pearson)
    report["spearman_matrix"] = matrix_payload(spearman)


# A different scale from the 0.7 used for correlations: η = 0.5 means the categories explain 25%
ASSOCIATION_THRESHOLD = 0.5
MAX_ASSOCIATION_CATEGORIES = 50


def cramers_v(a: pd.Series, b: pd.Series):
    """Bias-corrected Cramér's V (Bergsma 2013), from 0 to 1. None if it can't be computed."""
    table = pd.crosstab(a, b)
    n = table.values.sum()
    rows, cols = table.shape
    if n < 2 or rows < 2 or cols < 2:
        return None

    expected = np.outer(table.sum(axis=1), table.sum(axis=0)) / n
    chi2 = ((table.values - expected) ** 2 / expected).sum()

    phi2 = max(0.0, chi2 / n - (cols - 1) * (rows - 1) / (n - 1))
    rows_corr = rows - (rows - 1) ** 2 / (n - 1)
    cols_corr = cols - (cols - 1) ** 2 / (n - 1)
    denominator = min(rows_corr - 1, cols_corr - 1)
    return float(np.sqrt(phi2 / denominator)) if denominator > 0 else None


def correlation_ratio(categories: pd.Series, values: pd.Series):
    """Correlation ratio η: how much of the values' variance the categories explain (0 to 1)."""
    pair = pd.DataFrame({"category": categories.values, "value": values.values}).dropna()
    total = pair["value"].var(ddof=0)
    if pair.empty or pair["category"].nunique() < 2 or total == 0:
        return None
    group_means = pair.groupby("category")["value"].transform("mean")
    return float(np.sqrt(group_means.var(ddof=0) / total))


def update_report_associations(report: dict, df: pd.DataFrame):
    """
    Strong associations involving categorical columns: Cramér's V with categorical and boolean
    columns, η with numeric ones. Numeric/boolean pairs are left to the correlation heatmaps.
    """
    columns = report["columns"]
    categorical = [c for c, s in columns.items()
                   if s["type"] == "Categorical" and 2 <= s["unique_values"] <= MAX_ASSOCIATION_CATEGORIES]
    boolean = [c for c, s in columns.items() if s["type"] == "Boolean"]
    numeric = [c for c, s in columns.items() if s["type"] == "Numeric"]
    labels = {c: category_values(df[c], columns[c]["type"]) for c in categorical + boolean}

    pairs = []

    def keep(col1, col2, measure, value):
        if value is not None and value >= ASSOCIATION_THRESHOLD:
            pairs.append({"col1": col1, "col2": col2, "measure": measure, "value": round(value, 2)})

    for i, a in enumerate(categorical):
        for b in categorical[i + 1:] + boolean:
            keep(a, b, "cramers_v", cramers_v(labels[a], labels[b]))
        for b in numeric:
            keep(a, b, "eta", correlation_ratio(labels[a], pd.to_numeric(df[b], errors="coerce")))

    report["associations"] = sorted(pairs, key=lambda pair: pair["value"], reverse=True)
    report["association_threshold"] = ASSOCIATION_THRESHOLD
