"""Chart payloads for Plotly, built on the server from all rows."""
from typing import Any, Dict

import numpy as np
import pandas as pd

from analyzer.column_types import CORRELATED_TYPES, category_values, normalize_boolean_series, numeric_values
from analyzer.correlations import MAX_ASSOCIATION_CATEGORIES


def to_numeric_series(series: pd.Series) -> pd.Series:
    """Converts a pandas Series to numeric (float), coercing errors to NaN."""
    return pd.to_numeric(series, errors="coerce").astype(float)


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


def pair_plot_payload(columns: dict, df: pd.DataFrame, x: str, y: str):
    """The chart for two columns, chosen by their types; None if the pair has no chart."""
    x_type, y_type = columns[x]["type"], columns[y]["type"]

    if x_type in CORRELATED_TYPES and y_type in CORRELATED_TYPES:
        return build_pair_plot(numeric_values(df[x], x_type), numeric_values(df[y], y_type))

    if x_type != "Categorical" or columns[x]["unique_values"] > MAX_ASSOCIATION_CATEGORIES:
        return None
    if y_type == "Boolean" or (y_type == "Categorical" and columns[y]["unique_values"] <= MAX_ASSOCIATION_CATEGORIES):
        return build_crosstab_plot(category_values(df[x], x_type), category_values(df[y], y_type))
    if y_type == "Numeric":
        return build_group_boxes(category_values(df[x], x_type), pd.to_numeric(df[y], errors="coerce"))
    return None
