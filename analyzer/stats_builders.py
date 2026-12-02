"""Per-type statistics for a column."""
import math
import pandas as pd
from analyzer.column_types import to_bool


def safe_number(value, digits=2):
    """Rounds a number to the specified digits, returning 'N/A' for NaN values."""
    return "N/A" if pd.isna(value) else round(float(value), digits)


def skew_label(skew_val):
    """Returns a descriptive label for the skewness value."""
    if pd.isna(skew_val):
        return "N/A"
    return "Right Skewed" if skew_val > 1 else ("Left Skewed" if skew_val < -1 else "Normal")


def build_numeric_stats(series: pd.Series) -> dict:
    """Generate descriptive statistics for numeric columns."""
    num_series = pd.to_numeric(series, errors="coerce").astype(float).dropna()
    
    if num_series.empty:
        zero_keys = ("outliers", "zero_count", "negative_count", "positive_count")
        all_keys = [
            "outliers", "mean", "median", "std", "variance", "min", "max", "q1", "q3", "p95", 
            "distribution", "skew_label", "skewness", "kurtosis", "coefficient_of_variation", 
            "zero_count", "negative_count", "positive_count"
        ]
        return {k: 0 if k in zero_keys else "N/A" for k in all_keys}

    q1, q3 = num_series.quantile([0.25, 0.75])
    iqr = q3 - q1
    mean_val, std_val = num_series.mean(), num_series.std()
    skew_val = num_series.skew()

    return {
        "outliers": int(((num_series < (q1 - 1.5 * iqr)) | (num_series > (q3 + 1.5 * iqr))).sum()),
        "mean": safe_number(mean_val),
        "median": safe_number(num_series.median()),
        "std": safe_number(std_val),
        "variance": safe_number(num_series.var()),
        "min": safe_number(num_series.min()),
        "max": safe_number(num_series.max()),
        "q1": safe_number(q1),
        "q3": safe_number(q3),
        "p95": safe_number(num_series.quantile(0.95)),
        "distribution": skew_label(skew_val),
        "skew_label": skew_label(skew_val),
        "skewness": safe_number(skew_val),
        "kurtosis": safe_number(num_series.kurt()),
        "coefficient_of_variation": safe_number((std_val / mean_val) if pd.notna(mean_val) and mean_val != 0 else float("nan")),
        "zero_count": int((num_series == 0).sum()),
        "negative_count": int((num_series < 0).sum()),
        "positive_count": int((num_series > 0).sum()),
    }

def build_date_stats(series: pd.Series) -> dict:
    """Generate statistics for date columns."""
    clean_dates = pd.to_datetime(series, errors="coerce").dropna()
    if clean_dates.empty:
        return {"earliest": "N/A", "latest": "N/A", "date_span_days": "N/A"}
        
    earliest, latest = clean_dates.min(), clean_dates.max()
    return {
        "earliest": earliest.strftime("%Y-%m-%d"),
        "latest": latest.strftime("%Y-%m-%d"),
        "date_span_days": (latest - earliest).days,
    }

def build_boolean_stats(series: pd.Series) -> dict:
    """Generate statistics for boolean columns."""
    values = [to_bool(v) for v in series.dropna()]
    return {
        "true_count": sum(1 for v in values if v is True),
        "false_count": sum(1 for v in values if v is False),
    }

def build_categorical_stats(series: pd.Series, top_values_limit: int) -> dict:
    """Generate statistics for categorical columns (frequency and entropy)."""
    clean_text = series.dropna().astype(str).str.strip()
    if clean_text.empty:
        return {"most_frequent": "N/A", "top_values": [], "entropy": "N/A"}

    val_counts = clean_text.value_counts()
    proportions = clean_text.value_counts(normalize=True)
    
    entropy = 0.0
    if len(proportions) > 1:
        entropy = round(float(-(proportions * proportions.apply(math.log2)).sum()), 2)

    return {
        "most_frequent": str(val_counts.index[0]),
        "top_values": [
            {"value": idx, "count": int(cnt), "share": round((cnt / len(clean_text)) * 100, 2)} 
            for idx, cnt in val_counts.head(top_values_limit).items()
        ],
        "entropy": entropy,
    }

def build_text_stats(series: pd.Series) -> dict:
    """Generate statistics for free text columns (length and word count)."""
    clean_text = series.dropna().astype(str).str.strip()
    clean_text = clean_text[clean_text != ""]
    
    if clean_text.empty:
        return {"avg_length": "N/A", "min_length": "N/A", "max_length": "N/A", "avg_word_count": "N/A"}
        
    lengths = clean_text.str.len()
    word_counts = clean_text.str.split().str.len()
    
    return {
        "avg_length": safe_number(lengths.mean(), 1),
        "min_length": int(lengths.min()),
        "max_length": int(lengths.max()),
        "avg_word_count": safe_number(word_counts.mean(), 1)
    }