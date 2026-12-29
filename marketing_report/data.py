"""Load and clean the source marketing CSV."""

from pathlib import Path

import pandas as pd

REQUIRED_COLUMNS = [
    "date",
    "campaign_id",
    "campaign_name",
    "channel",
    "campaign_type",
    "impressions",
    "clicks",
    "leads",
    "conversions",
    "engagements",
    "spend_inr",
    "revenue_inr",
]
TEXT_COLUMNS = ["campaign_id", "campaign_name", "channel", "campaign_type"]
COUNT_COLUMNS = ["impressions", "clicks", "leads", "conversions", "engagements"]
NUMERIC_COLUMNS = COUNT_COLUMNS + ["spend_inr", "revenue_inr"]


def clean_marketing_data(raw_data: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """Standardise columns and values, dropping unusable rows and exact duplicates."""
    data = raw_data.copy()
    data.columns = [str(column).strip() for column in data.columns]
    missing_columns = sorted(set(REQUIRED_COLUMNS) - set(data.columns))
    if missing_columns:
        raise ValueError(
            "The source CSV is missing required columns: " + ", ".join(missing_columns)
        )

    original_rows = len(data)
    original_dates = pd.to_datetime(data["date"], errors="coerce", format="mixed")
    original_keys = data[["campaign_id", "channel"]].astype("string")
    original_keys = original_keys.apply(lambda column: column.str.strip())
    bad_original_keys = original_keys.isna().any(axis=1) | original_keys.eq("").any(axis=1)
    rows_removed_for_date_or_key = int((original_dates.isna() | bad_original_keys).sum())

    data = data[REQUIRED_COLUMNS].copy()
    data["date"] = pd.to_datetime(
        data["date"], errors="coerce", format="mixed"
    ).dt.normalize()
    invalid_dates = int(data["date"].isna().sum())

    for column in TEXT_COLUMNS:
        data[column] = data[column].astype("string").str.strip()
    missing_keys = data[["campaign_id", "channel"]].isna().any(axis=1)
    missing_keys |= data[["campaign_id", "channel"]].eq("").any(axis=1)
    data = data.loc[data["date"].notna() & ~missing_keys].copy()

    invalid_numeric_values = 0
    for column in NUMERIC_COLUMNS:
        converted = pd.to_numeric(data[column], errors="coerce")
        invalid_numeric_values += int(converted.isna().sum())
        data[column] = converted.fillna(0)
    negative_count_values = int((data[COUNT_COLUMNS] < 0).sum().sum())
    data[COUNT_COLUMNS] = data[COUNT_COLUMNS].clip(lower=0)

    for column in TEXT_COLUMNS:
        data[column] = data[column].fillna("Unknown").replace("", "Unknown")

    before_deduplication = len(data)
    data = data.drop_duplicates().sort_values(["date", "campaign_id"]).reset_index(drop=True)
    exact_duplicates = before_deduplication - len(data)

    cleaning_summary = {
        "input_rows": original_rows,
        "invalid_date_rows": invalid_dates,
        "rows_removed_for_invalid_date_or_key": rows_removed_for_date_or_key,
        "invalid_numeric_values_filled_with_zero": invalid_numeric_values,
        "negative_count_values_clipped_to_zero": negative_count_values,
        "exact_duplicate_rows_removed": exact_duplicates,
        "clean_rows": len(data),
    }
    return data, cleaning_summary


def load_marketing_data(csv_path: str | Path) -> tuple[pd.DataFrame, dict[str, int]]:
    """Read the CSV with Pandas and return its cleaned data plus quality counts."""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Marketing dataset was not found: {path}")
    raw_data = pd.read_csv(path)
    if raw_data.empty:
        raise ValueError(f"Marketing dataset contains no rows: {path}")
    cleaned_data, cleaning_summary = clean_marketing_data(raw_data)
    if cleaned_data.empty:
        raise ValueError("No valid rows remain after cleaning the marketing dataset.")
    return cleaned_data, cleaning_summary
