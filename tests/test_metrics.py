"""Small unit tests for the calculations used by the weekly report."""

import pandas as pd

from marketing_report.data import clean_marketing_data
from marketing_report.metrics import calculate_metrics, completed_week_rows, weekly_performance


def _example_data() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": ["2026-12-21", "2026-12-22", "2026-12-28"],
            "campaign_id": ["CMP1", "CMP1", "CMP1"],
            "campaign_name": ["Email", "Email", "Email"],
            "channel": ["Email", "Email", "Email"],
            "campaign_type": ["Email", "Email", "Email"],
            "impressions": [100, 100, 100],
            "clicks": [10, 10, 10],
            "leads": [4, 4, 4],
            "conversions": [2, 2, 2],
            "engagements": [5, 5, 5],
            "spend_inr": [50, 50, 50],
            "revenue_inr": [100, 100, 100],
        }
    )


def test_calculate_metrics_uses_weighted_conversion_rate_and_roi() -> None:
    data, _ = clean_marketing_data(_example_data())
    metrics = calculate_metrics(data.iloc[:2])
    assert metrics["revenue_inr"] == 200
    assert metrics["conversion_rate_pct"] == 20
    assert metrics["roi_pct"] == 100


def test_completed_weeks_excludes_current_week() -> None:
    data, _ = clean_marketing_data(_example_data())
    weeks = weekly_performance(data)
    completed = completed_week_rows(weeks, as_of=pd.Timestamp("2026-12-29"))
    assert completed["week_start"].tolist() == [pd.Timestamp("2026-12-21")]


def test_cleaning_normalizes_headers_and_reports_removed_or_fixed_values() -> None:
    raw = _example_data().iloc[:2].copy()
    raw.columns = [f"{column} " for column in raw.columns]
    raw.loc[raw.index[0], "date "] = "2026-99-99"
    raw["clicks "] = raw["clicks "].astype("object")
    raw.loc[raw.index[1], "clicks "] = "not-a-number"

    cleaned, quality = clean_marketing_data(raw)

    assert len(cleaned) == 1
    assert cleaned.iloc[0]["clicks"] == 0
    assert quality["invalid_date_rows"] == 1
    assert quality["rows_removed_for_invalid_date_or_key"] == 1
    assert quality["invalid_numeric_values_filled_with_zero"] == 1
