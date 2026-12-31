"""Small unit tests for the calculations used by the weekly report."""

import pandas as pd
from pytest import MonkeyPatch

from marketing_report.data import clean_marketing_data
from marketing_report.data import load_marketing_data_url
from marketing_report.excel_report import add_data_source_to_summary
from marketing_report.excel_report import write_excel_report
from marketing_report.metrics import (
    calculate_metrics,
    campaign_budget_analysis,
    completed_week_rows,
    weekly_performance,
)
from marketing_report.pipeline import load_report_source, run_pipeline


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


def test_pipeline_strict_mode_fails_when_google_sheets_url_is_missing(
    monkeypatch: MonkeyPatch,
) -> None:
    monkeypatch.setenv("REQUIRE_GOOGLE_SHEETS", "true")
    monkeypatch.delenv("GOOGLE_SHEET_CSV_URL", raising=False)

    try:
        load_report_source()
    except RuntimeError as error:
        assert "GOOGLE_SHEET_CSV_URL" in str(error)
    else:
        raise AssertionError("Strict mode should fail without a Google Sheets URL.")


def test_pipeline_strict_mode_fails_without_local_csv_fallback(
    monkeypatch: MonkeyPatch,
) -> None:
    calls: list[str] = []

    def fail_google_sheets(url: str) -> tuple[pd.DataFrame, dict[str, int]]:
        calls.append(url)
        raise OSError("connection failed")

    def load_local(path: object) -> tuple[pd.DataFrame, dict[str, int]]:
        calls.append(str(path))
        return _example_data(), {}

    monkeypatch.setenv("REQUIRE_GOOGLE_SHEETS", "true")
    monkeypatch.setenv("GOOGLE_SHEET_CSV_URL", "https://example.test/export.csv")
    monkeypatch.setattr(
        "marketing_report.pipeline.load_marketing_data_url",
        fail_google_sheets,
    )
    monkeypatch.setattr(
        "marketing_report.pipeline.load_marketing_data",
        load_local,
    )

    try:
        load_report_source()
    except RuntimeError as error:
        assert "connection failed" in str(error)
    else:
        raise AssertionError("Strict mode should fail when Google Sheets loading fails.")

    assert calls == ["https://example.test/export.csv"]


def test_pipeline_strict_mode_loads_google_sheets_successfully(
    monkeypatch: MonkeyPatch,
) -> None:
    source_data = clean_marketing_data(_example_data())[0]
    calls: list[str] = []

    def load_google_sheets(url: str) -> tuple[pd.DataFrame, dict[str, int]]:
        calls.append(url)
        return source_data, {}

    monkeypatch.setenv("REQUIRE_GOOGLE_SHEETS", "true")
    monkeypatch.setenv("GOOGLE_SHEET_CSV_URL", "https://example.test/export.csv")
    monkeypatch.setattr(
        "marketing_report.pipeline.load_marketing_data_url",
        load_google_sheets,
    )

    loaded, _ = load_report_source()

    assert calls == ["https://example.test/export.csv"]
    assert loaded["campaign_id"].tolist() == source_data["campaign_id"].tolist()


def test_pipeline_explicit_local_csv_input_is_preserved_in_strict_mode(
    tmp_path: object,
    monkeypatch: MonkeyPatch,
) -> None:
    local_path = tmp_path / "local_marketing.csv"
    clean_marketing_data(_example_data())[0].to_csv(local_path, index=False)
    monkeypatch.setenv("REQUIRE_GOOGLE_SHEETS", "true")
    monkeypatch.delenv("GOOGLE_SHEET_CSV_URL", raising=False)

    loaded, _ = load_report_source(input_path=local_path)

    assert loaded["campaign_id"].tolist() == ["CMP1", "CMP1", "CMP1"]


def test_excel_report_tracks_google_sheets_source(
    tmp_path: object,
    monkeypatch: MonkeyPatch,
) -> None:
    from openpyxl import load_workbook

    source_url = "https://example.test/sheet.csv"
    source_data = _example_data()
    source_data["budget_inr"] = [100.0, 100.0, 100.0]
    source_data, _ = clean_marketing_data(source_data)

    monkeypatch.setattr(
        "marketing_report.pipeline.load_marketing_data_url",
        lambda url: (source_data, {}),
    )

    dated_path, _ = run_pipeline(
        output_dir=tmp_path,
        as_of=pd.Timestamp("2026-12-29"),
        google_sheet_csv_url=source_url,
    )

    workbook = load_workbook(dated_path, read_only=True, data_only=True)
    summary = {
        row[0]: row[1]
        for row in workbook["Summary"].iter_rows(min_row=2, values_only=True)
    }
    workbook.close()

    assert summary["Data Source"] == "Google Sheets (Live Data)"
    assert summary["Data Source Location"] == source_url


def test_excel_report_tracks_local_csv_source(
    tmp_path: object,
) -> None:
    from openpyxl import load_workbook

    source_data = _example_data()
    source_data["budget_inr"] = [100.0, 100.0, 100.0]
    source_path = tmp_path / "local_marketing.csv"
    source_data.to_csv(source_path, index=False)

    dated_path, _ = run_pipeline(
        input_path=source_path,
        output_dir=tmp_path,
        as_of=pd.Timestamp("2026-12-29"),
    )

    workbook = load_workbook(dated_path, read_only=True, data_only=True)
    summary = {
        row[0]: row[1]
        for row in workbook["Summary"].iter_rows(min_row=2, values_only=True)
    }
    workbook.close()

    assert summary["Data Source"] == "Local CSV (Backup Data)"
    assert summary["Data Source Location"] == str(source_path)


def test_pipeline_google_sheets_fallback_tracks_local_csv_source(
    tmp_path: object,
    monkeypatch: MonkeyPatch,
) -> None:
    from openpyxl import load_workbook

    source_url = "https://example.test/sheet.csv"
    local_path = tmp_path / "weekly_marketing_campaign_dataset.csv"
    local_data = _example_data()
    local_data["budget_inr"] = [100.0, 100.0, 100.0]
    local_data.to_csv(local_path, index=False)

    monkeypatch.setattr(
        "marketing_report.pipeline.load_marketing_data_url",
        lambda url: (_ for _ in ()).throw(OSError("live source failed")),
    )
    monkeypatch.setattr(
        "marketing_report.pipeline.DEFAULT_DATA_PATH",
        local_path,
    )

    dated_path, _ = run_pipeline(
        output_dir=tmp_path,
        as_of=pd.Timestamp("2026-12-29"),
        google_sheet_csv_url=source_url,
    )

    workbook = load_workbook(dated_path, read_only=True, data_only=True)
    summary = {
        row[0]: row[1]
        for row in workbook["Summary"].iter_rows(min_row=2, values_only=True)
    }
    workbook.close()

    assert summary["Data Source"] == "Local CSV (Backup Data)"
    assert summary["Data Source Location"] == local_path.name


def test_dashboard_excel_export_uses_loader_source_metadata(
    tmp_path: object,
) -> None:
    from openpyxl import load_workbook

    source = {
        "name": "Google Sheets (Live Data)",
        "location": "https://example.test/dashboard-sheet.csv",
    }
    base_summary = pd.DataFrame(
        [{"item": "Report period start", "value": "2026-12-21"}]
    )
    summary = add_data_source_to_summary(base_summary, source)
    output_path = tmp_path / "dashboard.xlsx"

    write_excel_report(
        output_path,
        summary,
        pd.DataFrame(),
        pd.DataFrame(),
        pd.DataFrame(),
        pd.DataFrame(),
        pd.DataFrame(),
        {},
    )

    workbook = load_workbook(output_path, read_only=True, data_only=True)
    generated_summary = {
        row[0]: row[1]
        for row in workbook["Summary"].iter_rows(min_row=2, values_only=True)
    }
    workbook.close()

    assert generated_summary["Data Source"] == source["name"]
    assert generated_summary["Data Source Location"] == source["location"]


def test_report_generation_preserves_all_excel_worksheets(
    tmp_path: object,
) -> None:
    from openpyxl import load_workbook

    source_data = _example_data()
    source_data["budget_inr"] = [100.0, 100.0, 100.0]
    source_path = tmp_path / "local_marketing.csv"
    source_data.to_csv(source_path, index=False)

    dated_path, _ = run_pipeline(
        input_path=source_path,
        output_dir=tmp_path,
        as_of=pd.Timestamp("2026-12-29"),
    )

    workbook = load_workbook(dated_path, read_only=True)
    assert workbook.sheetnames == [
        "Summary",
        "Week Comparison",
        "Weekly Trend",
        "Campaigns",
        "Channels",
        "Budget Utilisation",
        "Data Quality",
        "Cleaned Data",
    ]
    workbook.close()
