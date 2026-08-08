import pandas as pd
import numpy as np
from typing import Tuple, List, Dict, Any

def normalize_boolean_series(series: pd.Series) -> pd.Series:
    """Maps common boolean string values to 1/0, returning pd.NA for unknown values."""
    normalized = series.astype(str).str.strip().str.lower()
    true_values = {"true", "yes", "y", "1"}
    false_values = {"false", "no", "n", "0"}
    
    return normalized.map(lambda v: 1 if v in true_values else (0 if v in false_values else pd.NA))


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


def build_boxplot_payload(series: pd.Series) -> Dict[str, Any]:
    """Returns a pre-calculated boxplot payload with exact mathematical precision."""
    try:
        clean = to_numeric_series(series).dropna()
        if clean.empty:
            return {"type": "none"}

        # 1. Exact math based on 100% of the data
        q1 = float(clean.quantile(0.25))
        median = float(clean.median())
        q3 = float(clean.quantile(0.75))
        iqr = q3 - q1
        
        # 1.5 * IQR rule boundaries
        lower_bound = q1 - 1.5 * iqr
        upper_bound = q3 + 1.5 * iqr
        
        # Lower/upper fences are the min/max real values that are NOT outliers
        lower_fence = float(clean[clean >= lower_bound].min())
        upper_fence = float(clean[clean <= upper_bound].max())

        # 2. Filter outliers (points outside the fences)
        outliers = clean[(clean < lower_bound) | (clean > upper_bound)]

        # 3. Performance protection for outliers
        # Cap at 2,000 outliers via random sampling to prevent browser freeze
        if len(outliers) > 2000:
            outliers_to_send = outliers.sample(n=2000, random_state=42).tolist()
        else:
            outliers_to_send = outliers.tolist()

        return {
            "type": "boxplot_precomputed",
            "q1": q1,
            "median": median,
            "q3": q3,
            "lowerfence": lower_fence,
            "upperfence": upper_fence,
            "outliers": [float(x) for x in outliers_to_send]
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