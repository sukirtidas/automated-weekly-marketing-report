"""Orchestrate cleaning, analysis, and weekly Excel report generation."""

from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .data import load_marketing_data
from .excel_report import write_excel_report
from .metrics import aggregate_by, calculate_metrics, compare_latest_weeks, completed_week_rows, week_over_week, weekly_performance

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_PATH = PROJECT_ROOT / "weekly_marketing_campaign_dataset.csv"
DEFAULT_REPORTS_DIR = PROJECT_ROOT / "reports"


def _summary_table(week: pd.Series, metrics: dict[str, float], generated_at: str) -> pd.DataFrame:
    """Create a label/value table for the Excel Summary sheet."""
    return pd.DataFrame(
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


def run_pipeline(
    input_path: str | Path | None = None,
    output_dir: str | Path | None = None,
    as_of: pd.Timestamp | None = None,
) -> list[Path]:
    """Build this week's report and a stable latest-report workbook."""
    input_path = input_path or DEFAULT_DATA_PATH
    output_dir = output_dir or DEFAULT_REPORTS_DIR
    data, cleaning_summary = load_marketing_data(input_path)
    all_weekly = weekly_performance(data)
    report_weeks = completed_week_rows(all_weekly, as_of=as_of).reset_index(drop=True)
    latest_week = report_weeks.iloc[-1]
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

    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    summary = _summary_table(latest_week, latest_metrics, generated_at)
    report_dir = Path(output_dir)
    week_end_text = latest_week["week_end"].strftime("%Y-%m-%d")
    dated_path = report_dir / f"weekly_marketing_report_{week_end_text}.xlsx"
    latest_path = report_dir / "latest_weekly_marketing_report.xlsx"
    report_arguments = (summary, comparison, weekly_with_changes, campaigns, channels, data, cleaning_summary)
    write_excel_report(dated_path, *report_arguments)
    write_excel_report(latest_path, *report_arguments)
    return [dated_path, latest_path]
