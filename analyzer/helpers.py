import pandas as pd

# Boolean validation sets
TRUE_VALS = {"true", "yes", "y", "1", "t", 1, '1', True}
FALSE_VALS = {"false", "no", "n", "0", "f", 0, '0', False}
BOOL_VALS = TRUE_VALS | FALSE_VALS

# Common ID keywords for inference
ID_KEYWORDS = ("id", "code", "uuid", "key", "nif", "cpf")

def safe_number(value, digits=2):
    """Rounds a number to the specified digits, returning 'N/A' for NaN values."""
    return "N/A" if pd.isna(value) else round(float(value), digits)

def skew_label(skew_val):
    """Returns a descriptive label for the skewness value."""
    if pd.isna(skew_val):
        return "N/A"
    return "Right Skewed" if skew_val > 1 else ("Left Skewed" if skew_val < -1 else "Normal")

def classify_column(series: pd.Series, column_name: str):
    """Classifies the data type of the column and infers if it behaves like an ID."""
    non_null = series.dropna()
    if non_null.empty:
        return "Empty", False
        
    unique_vals = non_null.nunique()
    total_len = len(non_null)
    unique_ratio = unique_vals / total_len
    
    avg_length = non_null.astype(str).str.len().mean()
    
    # Heuristic to detect potential Identifier columns
    is_suggested_id = (
        unique_ratio > 0.9 
        and avg_length <= 40 
        and any(token in column_name.lower() for token in ID_KEYWORDS)
    )

    # 1. Check for Boolean
    if pd.api.types.is_bool_dtype(series) or set(non_null.unique()).issubset(BOOL_VALS):
        return "Boolean", is_suggested_id
        
    # 2. Check for Numeric
    if pd.api.types.is_numeric_dtype(series):
        is_integer_col = pd.api.types.is_integer_dtype(series)
        
        # If not natively read as integer (e.g. due to NaNs), check if values are perfect integers (like 1.0, 2.0)
        if not is_integer_col:
            is_integer_col = (non_null % 1 == 0).all()
            
        # Treat as Categorical if it's an integer with very few unique categories
        if is_integer_col and unique_vals <= 5:
            return "Categorical", is_suggested_id
            
        return "Numeric", is_suggested_id
        
    # 3. Check for Date (Native)
    if pd.api.types.is_datetime64_any_dtype(series):
        return "Date", is_suggested_id
        
    # Attempt to parse a sample as Date if stored as string
    try:
        pd.to_datetime(non_null.head(100), errors='raise')
        return "Date", is_suggested_id
    except Exception:
        pass
        
    # 4. Fallback logic: Text vs Categorical
    # If strings are long or most of them are unique, it's free Text. Otherwise, Categorical.
    if avg_length > 50 or unique_ratio > 0.5:
        return "Text", is_suggested_id
        
    return "Categorical", is_suggested_id