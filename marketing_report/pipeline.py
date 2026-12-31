"""Orchestrate cleaning, analysis, and weekly Excel report generation."""

import logging
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from .data import load_marketing_data, load_marketing_data_url
from .excel_report import add_data_source_to_summary, write_excel_report
from .metrics import (
    aggregate_by,
    calculate_metrics,
    campaign_budget_analysis,
    compare_latest_weeks,
    completed_week_rows,
    latest_completed_week_pair,
    week_over_week,
    weekly_performance,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_PATH = PROJECT_ROOT / "weekly_marketing_campaign_dataset.csv"
DEFAULT_REPORTS_DIR = PROJECT_ROOT / "reports"
LOGGER = logging.getLogger(__name__)
INDIA_TIME_ZONE = ZoneInfo("Asia/Kolkata")


def _require_google_sheets() -> bool:
    """Return whether report generation requires live Google Sheets data."""
    return os.getenv("REQUIRE_GOOGLE_SHEETS", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _today_in_india() -> date:
    """Return today's date in India for reporting freshness checks."""
    return datetime.now(INDIA_TIME_ZONE).date()


def _last_completed_week(today: date) -> tuple[date, date]:
    """Return the Monday-to-Sunday week preceding today's Monday."""
    current_week_start = today - timedelta(days=today.weekday())
    week_start = current_week_start - timedelta(days=7)
    week_end = current_week_start - timedelta(days=1)
    return week_start, week_end


def _ensure_google_sheets_is_current(
    data: pd.DataFrame,
    today: date | None = None,
) -> None:
    """Require at least one row in the last completed India reporting week."""
    week_start, week_end = _last_completed_week(today or _today_in_india())
    has_current_rows = data["date"].between(
        pd.Timestamp(week_start),
        pd.Timestamp(week_end),
    ).any()
    if not has_current_rows:
        raise RuntimeError(
            "Google Sheets is required, but it has no rows in the last "
            f"completed reporting week ({week_start.isoformat()} to "
            f"{week_end.isoformat()}) in Asia/Kolkata."
        )


def _load_report_source_with_metadata(
    input_path: str | Path | None = None,
    google_sheet_csv_url: str | None = None,
) -> tuple[pd.DataFrame, dict[str, int], dict[str, str]]:
    """Load explicit input, configured Google Sheets data, or local fallback."""
    if input_path:
        return (
            *load_marketing_data(input_path),
            {
                "name": "Local CSV (Backup Data)",
                "location": str(Path(input_path)),
            },
        )

    configured_sheet_url = (
        google_sheet_csv_url
        if google_sheet_csv_url is not None
        else os.getenv("GOOGLE_SHEET_CSV_URL", "")
    ).strip()

    require_google_sheets = _require_google_sheets()
    if require_google_sheets and not configured_sheet_url:
        raise RuntimeError(
            "Google Sheets is required, but GOOGLE_SHEET_CSV_URL is not configured."
        )

    if configured_sheet_url:
        try:
            LOGGER.info("Loading live campaign data from Google Sheets.")
            data, cleaning_summary = load_marketing_data_url(configured_sheet_url)
            if require_google_sheets:
                _ensure_google_sheets_is_current(data)
            return (
                data,
                cleaning_summary,
                {
                    "name": "Google Sheets (Live Data)",
                    "location": configured_sheet_url,
                },
            )
        except Exception as error:
            if require_google_sheets:
                raise RuntimeError(
                    "Google Sheets is required, but loading failed: "
                    f"{type(error).__name__}: {error}"
                ) from error
            LOGGER.warning(
                "Google Sheets loading failed (%s); falling back to local CSV.",
                error,
            )

    LOGGER.info("Google Sheets URL is not configured; using local CSV.")
    return (
        *load_marketing_data(DEFAULT_DATA_PATH),
        {
            "name": "Local CSV (Backup Data)",
            "location": DEFAULT_DATA_PATH.name,
        },
    )


def load_report_source(
    input_path: str | Path | None = None,
    google_sheet_csv_url: str | None = None,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Load report data and return the existing data/quality tuple."""
    data, cleaning_summary, _ = _load_report_source_with_metadata(
        input_path,
        google_sheet_csv_url,
    )
    return data, cleaning_summary


def _summary_table(
    week: pd.Series,
    metrics: dict[str, float],
    generated_at: str,
    source: dict[str, str],
) -> pd.DataFrame:
    """Create a label/value table for the Excel Summary sheet."""
    summary = pd.DataFrame(
        [
            {"item": "Report period start", "value": week["week_start"].date().isoformat()},
            {"item": "Report period end", "value": week["week_end"].date().isoformat()},
            {"item": "Report generated (UTC)", "value": generated_at},
            {"item": "Total revenue (INR)", "value": metrics["revenue_inr"]},
            {"item": "Total marketing spend (INR)", "value": metrics["spend_inr"]},
            {"item": "Total clicks", "value": metrics["clicks"]},
            {"item": "Total leads", "value": metrics["leads"]},
            {"item": "Total conversions", "value": metrics["conversions"]},
            {"item": "Conversion rate (%)", "value": metrics["conversion_rate_pct"]},
            {"item": "ROI (%)", "value": metrics["roi_pct"]},
        ]
    )
    return add_data_source_to_summary(summary, source)


def run_pipeline(
    input_path: str | Path | None = None,
    output_dir: str | Path | None = None,
    as_of: pd.Timestamp | None = None,
    google_sheet_csv_url: str | None = None,
) -> list[Path]:
    """Build this week's report and a stable latest-report workbook."""
    data, cleaning_summary, source = _load_report_source_with_metadata(
        input_path,
        google_sheet_csv_url,
    )
    output_dir = output_dir or DEFAULT_REPORTS_DIR
    all_weekly = weekly_performance(data)
    report_weeks = completed_week_rows(all_weekly, as_of=as_of).reset_index(drop=True)
    latest_week, _ = latest_completed_week_pair(report_weeks)
    if latest_week is None:
        raise ValueError("No reporting weeks were available for the source data.")
    period_data = data.loc[
        data["date"].between(latest_week["week_start"], latest_week["week_end"])
    ].copy()
    if period_data.empty:
        raise ValueError("No source records were found for the selected reporting week.")

    latest_metrics = calculate_metrics(period_data)
    weekly_with_changes = week_over_week(report_weeks)
    comparison = compare_latest_weeks(report_weeks)
    campaigns = aggregate_by(period_data, ["campaign_id", "campaign_name", "channel", "campaign_type"])
    campaigns = campaigns.sort_values(["roi_pct", "revenue_inr"], ascending=False, na_position="last")
    channels = aggregate_by(period_data, ["channel"])
    channels = channels.sort_values(["roi_pct", "revenue_inr"], ascending=False, na_position="last")
    budget_analysis = campaign_budget_analysis(period_data)

    generated_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    summary = _summary_table(latest_week, latest_metrics, generated_at, source)
    report_dir = Path(output_dir)
    week_end_text = latest_week["week_end"].strftime("%Y-%m-%d")
    dated_path = report_dir / f"weekly_marketing_report_{week_end_text}.xlsx"
    latest_path = report_dir / "latest_weekly_marketing_report.xlsx"
    report_arguments = (
        summary,
        comparison,
        weekly_with_changes,
        campaigns,
        channels,
        data,
        cleaning_summary,
        budget_analysis,
    )
    write_excel_report(dated_path, *report_arguments)
    write_excel_report(latest_path, *report_arguments)
    return [dated_path, latest_path]
