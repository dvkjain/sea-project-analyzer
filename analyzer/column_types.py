"""Column type detection, the boolean vocabulary, and converting columns for the statistics."""
import numpy as np
import pandas as pd


TRUE_WORDS = {"true", "yes", "y", "t", "1"}
FALSE_WORDS = {"false", "no", "n", "f", "0"}
ID_KEYWORDS = ("id", "code", "uuid", "key", "nif", "cpf")


def to_bool(value):
    """True/False for a recognised boolean value (True, 1, 1.0, "Yes", " t "...), otherwise None."""
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, float, np.integer, np.floating)) and not pd.isna(value):
        return True if value == 1 else (False if value == 0 else None)
    text = str(value).strip().lower()
    return True if text in TRUE_WORDS else (False if text in FALSE_WORDS else None)


def normalize_boolean_series(series: pd.Series) -> pd.Series:
    """Maps recognised boolean values to 1/0 and anything else to pd.NA."""
    return series.map(lambda v: {True: 1, False: 0}.get(to_bool(v), pd.NA))


def classify_column(series: pd.Series, column_name: str):
    """Classifies the data type of the column and infers if it behaves like an ID."""
    non_null = series.dropna()
    if non_null.empty:
        return "Empty", False

    unique_vals = non_null.nunique()
    unique_ratio = unique_vals / len(non_null)
    avg_length = non_null.astype(str).str.len().mean()

    # bool(): `avg_length <= 40` is a numpy bool, which can't be saved as JSON
    is_suggested_id = bool(
        unique_ratio > 0.9
        and avg_length <= 40
        and any(token in column_name.lower() for token in ID_KEYWORDS)
    )

    if pd.api.types.is_bool_dtype(series) or all(to_bool(v) is not None for v in non_null.unique()):
        return "Boolean", is_suggested_id

    if pd.api.types.is_numeric_dtype(series):
        # Whole numbers with few distinct values are codes (NaNs make pandas read 1, 2 as 1.0, 2.0)
        is_integer_col = pd.api.types.is_integer_dtype(series) or bool((non_null % 1 == 0).all())
        if is_integer_col and unique_vals <= 5:
            return "Categorical", is_suggested_id
        return "Numeric", is_suggested_id

    if pd.api.types.is_datetime64_any_dtype(series):
        return "Date", is_suggested_id
    try:
        pd.to_datetime(non_null.head(100), errors='raise')
        return "Date", is_suggested_id
    except Exception:
        pass

    if avg_length > 50 or unique_ratio > 0.5:
        return "Text", is_suggested_id
    return "Categorical", is_suggested_id


CORRELATED_TYPES = ("Numeric", "Boolean")


def numeric_values(series: pd.Series, column_type: str) -> pd.Series:
    """The column as numbers, for correlations and pair plots (booleans become 1/0)."""
    if column_type == "Boolean":
        series = normalize_boolean_series(series)
    return pd.to_numeric(series, errors="coerce")


def category_values(series: pd.Series, column_type: str) -> pd.Series:
    """The column as category labels (booleans normalised, so "Yes" and "yes" are one category)."""
    if column_type == "Boolean":
        return normalize_boolean_series(series).map({1: "True", 0: "False"})
    return series.astype(str).str.strip().where(series.notna())
