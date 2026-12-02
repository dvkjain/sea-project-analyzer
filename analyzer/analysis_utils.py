"""Chart payloads for Plotly, and the correlation matrix."""
import pandas as pd
import numpy as np
from typing import List, Dict, Any

from analyzer.helpers import normalize_boolean_series


def to_numeric_series(series: pd.Series) -> pd.Series:
    """Converts a pandas Series to numeric (float), coercing errors to NaN."""
    return pd.to_numeric(series, errors="coerce").astype(float)


SCATTER_MAX_POINTS = 5000
DENSITY_BINS = 50
SPARSE_CELL_MAX = 2
MAX_SPARSE_POINTS = 2000


def build_pair_plot(x: pd.Series, y: pd.Series) -> Dict[str, Any]:
    """Chart payload for two numeric columns, using all of their rows."""
    pair = pd.DataFrame({"x": x.values, "y": y.values}).dropna()
    total = len(pair)

    if total <= SCATTER_MAX_POINTS:
        return {"kind": "points", "total": total, "x": pair["x"].tolist(), "y": pair["y"].tolist()}

    counts, x_edges, y_edges = np.histogram2d(pair["x"], pair["y"], bins=DENSITY_BINS)

    x_cell = np.clip(np.digitize(pair["x"], x_edges) - 1, 0, DENSITY_BINS - 1)
    y_cell = np.clip(np.digitize(pair["y"], y_edges) - 1, 0, DENSITY_BINS - 1)
    sparse = pair[counts[x_cell, y_cell] <= SPARSE_CELL_MAX]
    sparse_total = len(sparse)
    if sparse_total > MAX_SPARSE_POINTS:
        sparse = sparse.sample(n=MAX_SPARSE_POINTS, random_state=42)

    def centers(edges):
        return [float(v) for v in 0.5 * (edges[:-1] + edges[1:])]

    return {
        "kind": "density",
        "total": total,
        "x": centers(x_edges),
        "y": centers(y_edges),
        # Plotly wants rows = y; None leaves empty cells blank
        "z": [[int(c) if c else None for c in row] for row in counts.T],
        "sparse_x": sparse["x"].tolist(),
        "sparse_y": sparse["y"].tolist(),
        "sparse_total": sparse_total,
    }


def build_plot_payload(series: pd.Series, inferred_type: str) -> Dict[str, Any]:
    """Returns a serializable payload for Plotly charts based on data type."""
    try:
        if inferred_type == "Numeric":
            clean_numeric = to_numeric_series(series).dropna()
            if clean_numeric.empty:
                return {"type": "none"}

            counts, bin_edges = np.histogram(clean_numeric, bins='auto')
            bin_centers = 0.5 * (bin_edges[:-1] + bin_edges[1:])

            hover_texts = [
                f"Range: {round(float(bin_edges[i]), 2)} to {round(float(bin_edges[i+1]), 2)}<br>Count: {int(counts[i])}"
                for i in range(len(counts))
            ]

            return {
                "type": "histogram_binned",
                "x": [round(float(val), 4) for val in bin_centers],
                "y": [int(val) for val in counts],
                "customdata": hover_texts
            }

        if inferred_type == "Boolean":
            mapped = normalize_boolean_series(series)
            return {
                "type": "pie", 
                "labels": ["True", "False"], 
                "values": [int((mapped == 1).sum()), int((mapped == 0).sum())]
            }

        clean_text = series.dropna().astype(str).str.strip()
        counts = clean_text.value_counts().head(50)
        
        return {
            "type": "bar", 
            "labels": counts.index.tolist(), 
            "values": [int(x) for x in counts.values]
        }
    
    except Exception:
        return {"type": "none"}


MAX_OUTLIER_POINTS = 2000
# Per box when a chart has one box per category (up to 50 boxes)
MAX_OUTLIER_POINTS_PER_GROUP = 200


def pick_outliers_to_draw(outliers: pd.Series, max_points: int = MAX_OUTLIER_POINTS) -> pd.Series:
    """At most max_points outliers, always keeping the most extreme ones on each side."""
    if len(outliers) <= max_points:
        return outliers

    each_side = max_points // 20
    ordered = outliers.sort_values()
    extremes = pd.concat([ordered.head(each_side), ordered.tail(each_side)])
    middle = ordered.iloc[each_side:-each_side]
    sampled = middle.sample(n=max_points - len(extremes), random_state=42)
    return pd.concat([extremes, sampled])


def build_boxplot_payload(series: pd.Series, max_outliers: int = MAX_OUTLIER_POINTS) -> Dict[str, Any]:
    """Boxplot payload computed from all values; the browser only draws it."""
    try:
        clean = to_numeric_series(series).dropna()
        if clean.empty:
            return {"type": "none"}

        q1 = float(clean.quantile(0.25))
        median = float(clean.median())
        q3 = float(clean.quantile(0.75))
        iqr = q3 - q1
        
        lower_bound = q1 - 1.5 * iqr
        upper_bound = q3 + 1.5 * iqr
        
        # Whiskers end at the most extreme values that are not outliers
        lower_fence = float(clean[clean >= lower_bound].min())
        upper_fence = float(clean[clean <= upper_bound].max())

        outliers = clean[(clean < lower_bound) | (clean > upper_bound)]

        outliers_to_send = pick_outliers_to_draw(outliers, max_outliers)

        return {
            "type": "boxplot_precomputed",
            "q1": q1,
            "median": median,
            "q3": q3,
            "lowerfence": lower_fence,
            "upperfence": upper_fence,
            "outliers": [float(x) for x in outliers_to_send],
            "outliers_total": int(len(outliers)),
        }
    
    except Exception:
        return {"type": "none"}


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


def build_crosstab_plot(a: pd.Series, b: pd.Series) -> Dict[str, Any]:
    """How each category of a splits across the categories of b (row %), from all rows."""
    table = pd.crosstab(a, b)
    rows = table.sum(axis=1).sort_values(ascending=False).index
    cols = table.sum(axis=0).sort_values(ascending=False).index
    table = table.loc[rows, cols]
    percent = table.div(table.sum(axis=1), axis=0) * 100
    return {
        "kind": "crosstab",
        "total": int(table.values.sum()),
        "x": [str(c) for c in table.columns],
        "y": [str(r) for r in table.index],
        "z": percent.round(1).values.tolist(),
        "counts": table.values.tolist(),
    }


def build_group_boxes(categories: pd.Series, values: pd.Series) -> Dict[str, Any]:
    """One boxplot per category, from all rows, ordered by median."""
    pair = pd.DataFrame({"category": categories.values, "value": values.values}).dropna()
    boxes = []
    for name, group in pair.groupby("category"):
        box = build_boxplot_payload(group["value"], MAX_OUTLIER_POINTS_PER_GROUP)
        if box["type"] != "none":
            boxes.append({"category": str(name), "count": len(group), **box})
    boxes.sort(key=lambda box: box["median"])
    return {"kind": "boxes", "total": len(pair), "boxes": boxes}
