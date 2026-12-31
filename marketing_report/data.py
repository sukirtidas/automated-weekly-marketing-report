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


def parse_required_numbers(values: pd.Series) -> pd.Series:
    """Strip common currency formatting and convert required numeric values."""
    normalized = values.astype("string").str.strip().str.replace(
        "₹",
        "",
        regex=False,
    ).str.replace(",", "", regex=False)
    return pd.to_numeric(normalized, errors="coerce")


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

    converted_required = pd.DataFrame(index=data.index)
    for column in NUMERIC_COLUMNS:
        converted_required[column] = parse_required_numbers(data[column])

    invalid_required_mask = converted_required.isna() | converted_required.lt(0)
    invalid_required_rows = invalid_required_mask.any(axis=1)
    excluded_required_rows = int(invalid_required_rows.sum())

    converted_optional = pd.DataFrame(index=data.index)
    for column in optional_numeric_columns_present:
        converted = parse_required_numbers(data[column])
        converted_optional[column] = converted.mask(converted.lt(0))

    invalid_optional_rows = pd.Series(False, index=data.index)
    if optional_numeric_columns_present:
        normalized_optional = data[optional_numeric_columns_present].astype("string")
        normalized_optional = normalized_optional.apply(
            lambda column: column.str.strip()
        )
        nonblank_optional = (
            normalized_optional.notna() & normalized_optional.ne("")
        ).any(axis=1)
        invalid_optional_rows = nonblank_optional & converted_optional.isna().any(
            axis=1
        )
        invalid_optional_rows |= converted_optional.lt(0).fillna(False).any(
            axis=1
        )

    invalid_optional_values = int(invalid_optional_rows.sum())
    for column in optional_numeric_columns_present:
        data[column] = converted_optional[column].astype("float64")

    data = data.loc[~invalid_required_rows].copy()
    converted_required = converted_required.loc[~invalid_required_rows]
    for column in NUMERIC_COLUMNS:
        data[column] = converted_required[column]

    for column in TEXT_COLUMNS:
        data[column] = data[column].fillna("Unknown").replace("", "Unknown")

    before_deduplication = len(data)
    data = data.drop_duplicates().sort_values(["date", "campaign_id"]).reset_index(drop=True)
    exact_duplicates = before_deduplication - len(data)

    cleaning_summary = {
        "input_rows": original_rows,
        "invalid_date_rows": invalid_dates,
        "rows_removed_for_invalid_date_or_key": rows_removed_for_date_or_key,
        "invalid_required_numeric_rows_excluded": excluded_required_rows,
        "invalid_optional_numeric_values_treated_as_missing": invalid_optional_values,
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
