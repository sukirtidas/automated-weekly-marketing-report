"""Small unit tests for the calculations used by the weekly report."""

import pandas as pd
from pytest import MonkeyPatch

from marketing_report.data import clean_marketing_data
from marketing_report.data import load_marketing_data_url
from marketing_report.metrics import (
    calculate_metrics,
    campaign_budget_analysis,
    completed_week_rows,
    weekly_performance,
)
from marketing_report.pipeline import load_report_source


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


def test_cleaning_keeps_optional_budget_column_numeric() -> None:
    raw = _example_data().iloc[:2].copy()
    raw["budget_inr"] = ["10,000", "12,000"]

    cleaned, _ = clean_marketing_data(raw)

    assert cleaned["budget_inr"].tolist() == [10000, 12000]


def test_cleaning_preserves_missing_optional_budgets() -> None:
    raw = _example_data().iloc[:2].copy()
    raw["budget_inr"] = [float("nan"), float("nan")]

    cleaned, quality = clean_marketing_data(raw)

    assert cleaned["budget_inr"].isna().all()
    assert quality["invalid_numeric_values_filled_with_zero"] == 0


def test_campaign_budget_analysis_counts_each_campaign_budget_once() -> None:
    data = _example_data()
    data["budget_inr"] = [100.0, 100.0, 100.0]

    budget = campaign_budget_analysis(data)

    assert len(budget) == 1
    assert budget.iloc[0]["planned_budget_inr"] == 100
    assert budget.iloc[0]["actual_spend_inr"] == 150
    assert budget.iloc[0]["remaining_budget_inr"] == -50
    assert budget.iloc[0]["budget_utilisation_pct"] == 150
    assert budget.iloc[0]["budget_status"] == "Budget Exceeded"


def test_campaign_budget_analysis_marks_all_missing_budgets_unavailable() -> None:
    data = _example_data()

    budget = campaign_budget_analysis(data)

    assert len(budget) == 1
    assert pd.isna(budget.iloc[0]["planned_budget_inr"])
    assert pd.isna(budget.iloc[0]["remaining_budget_inr"])
    assert pd.isna(budget.iloc[0]["budget_utilisation_pct"])
    assert budget.iloc[0]["budget_status"] == "No Budget Configured"
    assert budget.iloc[0]["actual_spend_inr"] == 150


def test_campaign_budget_analysis_handles_some_missing_budgets() -> None:
    data = _example_data()
    data = pd.concat([data, data.iloc[[0]].assign(campaign_id="CMP2", campaign_name="Search")])
    data["budget_inr"] = [100.0, 100.0, 100.0, float("nan")]

    budget = campaign_budget_analysis(data)

    missing = budget.loc[budget["campaign_name"] == "Search"].iloc[0]
    configured = budget.loc[budget["campaign_name"] == "Email"].iloc[0]
    assert pd.isna(missing["planned_budget_inr"])
    assert pd.isna(missing["remaining_budget_inr"])
    assert pd.isna(missing["budget_utilisation_pct"])
    assert missing["budget_status"] == "No Budget Configured"
    assert configured["planned_budget_inr"] == 100
    assert configured["actual_spend_inr"] == 150


def test_campaign_budget_analysis_preserves_configured_zero_budget() -> None:
    data = _example_data()
    data["budget_inr"] = 0.0

    budget = campaign_budget_analysis(data)

    assert budget.iloc[0]["planned_budget_inr"] == 0
    assert budget.iloc[0]["remaining_budget_inr"] == -150
    assert pd.isna(budget.iloc[0]["budget_utilisation_pct"])
    assert budget.iloc[0]["budget_status"] == "Budget Exceeded"


def test_campaign_budget_analysis_handles_zero_actual_spend() -> None:
    data = _example_data()
    data["spend_inr"] = 0.0
    data["budget_inr"] = 100.0

    budget = campaign_budget_analysis(data)

    assert budget.iloc[0]["actual_spend_inr"] == 0
    assert budget.iloc[0]["remaining_budget_inr"] == 100
    assert budget.iloc[0]["budget_utilisation_pct"] == 0
    assert budget.iloc[0]["budget_status"] == "Budget Not Utilised"


def test_campaign_budget_analysis_uses_valid_budget_across_multiple_weeks() -> None:
    data = _example_data()
    data["budget_inr"] = [100.0, float("nan"), 120.0]

    budget = campaign_budget_analysis(data)

    assert budget.iloc[0]["planned_budget_inr"] == 120
    assert budget.iloc[0]["actual_spend_inr"] == 150
    assert budget.iloc[0]["remaining_budget_inr"] == -30
    assert budget.iloc[0]["budget_utilisation_pct"] == 125
    assert budget.iloc[0]["budget_status"] == "Budget Exceeded"


def test_google_sheets_url_loader_preserves_and_normalizes_budget(
    monkeypatch: MonkeyPatch,
) -> None:
    raw = _example_data()
    raw["budget_inr"] = ["10,000", "10,000", "10,000"]
    captured: dict[str, object] = {}

    def fake_read_csv(url: str, **kwargs: object) -> pd.DataFrame:
        captured["url"] = url
        captured["kwargs"] = kwargs
        return raw

    monkeypatch.setattr("marketing_report.data.pd.read_csv", fake_read_csv)

    cleaned, _ = load_marketing_data_url("https://example.test/export.csv")

    assert captured["url"] == "https://example.test/export.csv"
    assert captured["kwargs"] == {"thousands": ","}
    assert cleaned["budget_inr"].tolist() == [10000, 10000, 10000]


def test_pipeline_falls_back_to_local_csv_when_google_sheets_fails(
    monkeypatch: MonkeyPatch,
) -> None:
    fallback_data = _example_data()
    fallback_data["budget_inr"] = [10000.0] * len(fallback_data)
    calls: list[str] = []

    def fail_google_sheets(url: str) -> tuple[pd.DataFrame, dict[str, int]]:
        calls.append(url)
        raise OSError("connection failed")

    def load_local(path: object) -> tuple[pd.DataFrame, dict[str, int]]:
        calls.append(str(path))
        return fallback_data, {}

    monkeypatch.setenv(
        "GOOGLE_SHEET_CSV_URL",
        "https://example.test/export.csv",
    )
    monkeypatch.setattr(
        "marketing_report.pipeline.load_marketing_data_url",
        fail_google_sheets,
    )
    monkeypatch.setattr(
        "marketing_report.pipeline.load_marketing_data",
        load_local,
    )

    loaded, _ = load_report_source()

    assert calls[0] == "https://example.test/export.csv"
    assert calls[1].endswith("weekly_marketing_campaign_dataset.csv")
    assert loaded["budget_inr"].tolist() == [10000.0] * len(fallback_data)
