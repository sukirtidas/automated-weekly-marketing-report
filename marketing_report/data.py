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
OPTIONAL_NUMERIC_COLUMNS = ["budget_inr"]


def parse_supported_dates(values: pd.Series) -> pd.Series:
    """Parse only YYYY-MM-DD and DD/MM/YYYY date values."""
    date_strings = values.astype("string").str.strip()
    iso_values = date_strings.str.fullmatch(r"\d{4}-\d{2}-\d{2}")
    dmy_values = date_strings.str.fullmatch(r"\d{2}/\d{2}/\d{4}")

    parsed = pd.Series(pd.NaT, index=date_strings.index, dtype="datetime64[ns]")
    parsed.loc[iso_values.fillna(False)] = pd.to_datetime(
        date_strings.loc[iso_values.fillna(False)],
        errors="coerce",
        format="%Y-%m-%d",
    )
    parsed.loc[dmy_values.fillna(False)] = pd.to_datetime(
        date_strings.loc[dmy_values.fillna(False)],
        errors="coerce",
        format="%d/%m/%Y",
    )
    return parsed.dt.normalize()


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
    original_dates = parse_supported_dates(data["date"])
    original_keys = data[["campaign_id", "channel"]].astype("string")
    original_keys = original_keys.apply(lambda column: column.str.strip())
    bad_original_keys = original_keys.isna().any(axis=1) | original_keys.eq("").any(axis=1)
    rows_removed_for_date_or_key = int((original_dates.isna() | bad_original_keys).sum())

    source_columns = REQUIRED_COLUMNS.copy()
    optional_numeric_columns_present = []
    for column in OPTIONAL_NUMERIC_COLUMNS:
        if column in data.columns:
            source_columns.append(column)
            optional_numeric_columns_present.append(column)

    data = data[source_columns].copy()
    for column in OPTIONAL_NUMERIC_COLUMNS:
        if column not in data.columns:
            data[column] = float("nan")

    data["date"] = parse_supported_dates(data["date"])
    invalid_dates = int(data["date"].isna().sum())

    for column in TEXT_COLUMNS:
        data[column] = data[column].astype("string").str.strip()
    missing_keys = data[["campaign_id", "channel"]].isna().any(axis=1)
    missing_keys |= data[["campaign_id", "channel"]].eq("").any(axis=1)
    data = data.loc[data["date"].notna() & ~missing_keys].copy()

    invalid_numeric_values = 0
    numeric_columns = NUMERIC_COLUMNS.copy()
    numeric_columns.extend(
        column
        for column in optional_numeric_columns_present
    )
    for column in numeric_columns:
        values = data[column]
        if values.dtype == "object":
            values = values.astype("string").str.replace(",", "", regex=False)
        converted = pd.to_numeric(values, errors="coerce")
        if column in OPTIONAL_NUMERIC_COLUMNS:
            missing_original_values = values.isna()
            invalid_numeric_values += int(
                (converted.isna() & ~missing_original_values).sum()
            )
        else:
            invalid_numeric_values += int(converted.isna().sum())
        if column in OPTIONAL_NUMERIC_COLUMNS:
            data[column] = converted
        else:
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


def load_marketing_data_url(
    csv_url: str,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Read and clean campaign data directly from a CSV export URL."""
    if not csv_url or not csv_url.strip():
        raise ValueError("Google Sheets CSV URL is empty.")

    raw_data = pd.read_csv(csv_url, thousands=",")
    if raw_data.empty:
        raise ValueError("Google Sheets CSV contains no rows.")

    cleaned_data, cleaning_summary = clean_marketing_data(raw_data)
    if cleaned_data.empty:
        raise ValueError("No valid rows remain after cleaning Google Sheets data.")

    return cleaned_data, cleaning_summary
