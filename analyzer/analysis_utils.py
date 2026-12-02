"""Chart payloads for Plotly, and the correlation matrix."""
import pandas as pd
import numpy as np
from typing import Tuple, List, Dict, Any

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

    # Find each point's cell, and keep the points that sit in nearly empty cells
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
        # Plotly wants rows = y; empty cells become None so they are left blank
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

            # Create explanatory text for each bar showing the real boundaries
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

        # The categorical type use the top 50 categories for fast rendering
        clean_text = series.dropna().astype(str).str.strip()
        counts = clean_text.value_counts().head(50)
        
        return {
            "type": "bar", 
            "labels": counts.index.tolist(), 
            "values": [int(x) for x in counts.values]
        }
    
    except Exception:
        return {"type": "none"}


MAX_OUTLIER_POINTS = 2000       # outlier dots drawn on a boxplot
EXTREME_OUTLIERS_EACH_SIDE = 100  # the lowest and highest outliers are always among them


def pick_outliers_to_draw(outliers: pd.Series) -> pd.Series:
    """
    All outliers if there are few. Otherwise the most extreme ones on each side plus a random
    sample of the rest: a boxplot's dots show how far the data reaches, so the extremes must
    never be left out. Quartiles, whiskers and the outlier count always use every value.
    """
    if len(outliers) <= MAX_OUTLIER_POINTS:
        return outliers

    ordered = outliers.sort_values()
    extremes = pd.concat([ordered.head(EXTREME_OUTLIERS_EACH_SIDE), ordered.tail(EXTREME_OUTLIERS_EACH_SIDE)])
    middle = ordered.iloc[EXTREME_OUTLIERS_EACH_SIDE:-EXTREME_OUTLIERS_EACH_SIDE]
    sampled = middle.sample(n=MAX_OUTLIER_POINTS - len(extremes), random_state=42)
    return pd.concat([extremes, sampled])


def build_boxplot_payload(series: pd.Series) -> Dict[str, Any]:
    """Returns a pre-calculated boxplot payload with exact mathematical precision."""
    try:
        clean = to_numeric_series(series).dropna()
        if clean.empty:
            return {"type": "none"}

        # Exact math based on 100% of the data
        q1 = float(clean.quantile(0.25))
        median = float(clean.median())
        q3 = float(clean.quantile(0.75))
        iqr = q3 - q1
        
        # IQR rule boundaries
        lower_bound = q1 - 1.5 * iqr
        upper_bound = q3 + 1.5 * iqr
        
        # Lower/upper fences are the min/max real values that are NOT outliers
        lower_fence = float(clean[clean >= lower_bound].min())
        upper_fence = float(clean[clean <= upper_bound].max())

        # Filter outliers (points outside the fences)
        outliers = clean[(clean < lower_bound) | (clean > upper_bound)]

        # Draw at most MAX_OUTLIER_POINTS outliers so the browser stays fast
        outliers_to_send = pick_outliers_to_draw(outliers)

        return {
            "type": "boxplot_precomputed",
            "q1": q1,
            "median": median,
            "q3": q3,
            "lowerfence": lower_fence,
            "upperfence": upper_fence,
            "outliers": [float(x) for x in outliers_to_send],
            "outliers_total": int(len(outliers)),   # lets the page say when not all are drawn
        }
    
    except Exception:
        return {"type": "none"}


def serialize_corr_matrix(df: pd.DataFrame, threshold: float = 0.7) -> Tuple[List[str], List[List[float]], List[Dict[str, Any]], pd.DataFrame]:
    """Calculates the correlation matrix, returning columns, filled matrix, and strong correlations."""
    if df.shape[1] <= 1:
        return [], [], [], pd.DataFrame()

    corr = df.corr()
    high = []
    
    # Iterate over the upper triangle to extract strong unique relationships
    for i in range(len(corr.columns)):
        for j in range(i + 1, len(corr.columns)):
            v = corr.iloc[i, j]
            if pd.notna(v) and abs(v) >= threshold:
                high.append({
                    "col1": corr.columns[i], 
                    "col2": corr.columns[j], 
                    "value": round(float(v), 2)
                })

    # Fill NaN values with 0.0 for stable frontend rendering
    corr_filled = corr.round(2).fillna(0.0)
    
    return corr.columns.tolist(), corr_filled.values.tolist(), high, corr_filled