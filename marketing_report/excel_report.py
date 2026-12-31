"""Create a formatted Excel workbook for a reporting week."""

from pathlib import Path
from typing import Any

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill

CURRENCY_COLUMNS = {
    "spend_inr",
    "revenue_inr",
    "planned_budget_inr",
    "actual_spend_inr",
    "remaining_budget_inr",
}
PERCENT_COLUMNS = {"conversion_rate_pct", "roi_pct", "change_pct"}


def _force_text_cells_to_plain_text(path: Path) -> None:
    """Prevent text beginning with formula prefixes from becoming formulas."""
    from openpyxl import load_workbook

    workbook = load_workbook(path)
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
    workbook.save(path)


def add_data_source_to_summary(
    summary: pd.DataFrame,
    source: dict[str, str],
) -> pd.DataFrame:
    """Add actual loading-source metadata to an Excel Summary table."""
    result = summary.copy()
    source_rows = pd.DataFrame(
        [
            {"item": "Data Source", "value": source["name"]},
            {"item": "Data Source Location", "value": source["location"]},
        ]
    )
    source_rows = source_rows.set_index("item")
    result = result.set_index("item")
    result = result.drop(
        index=["Data Source", "Data Source Location"],
        errors="ignore",
    )
    insert_at = min(3, len(result))
    result = pd.concat(
        [
            result.iloc[:insert_at],
            source_rows,
            result.iloc[insert_at:],
        ]
    )
    return result.reset_index()


def _style_workbook(path: Path) -> None:
    """Apply readable headers, filters, frozen panes, and basic number formats."""
    from openpyxl import load_workbook

    workbook = load_workbook(path)
    for sheet in workbook.worksheets:
        sheet.freeze_panes = "A2"
        if sheet.max_row > 1 and sheet.title != "Summary":
            sheet.auto_filter.ref = sheet.dimensions
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="17324D")
            cell.alignment = Alignment(horizontal="center", vertical="center")
        for column_cells in sheet.columns:
            header = str(column_cells[0].value or "")
            width = min(max(max(len(str(cell.value or "")) for cell in column_cells[:100]) + 2, 12), 34)
            sheet.column_dimensions[column_cells[0].column_letter].width = width
            if header in CURRENCY_COLUMNS or "revenue_inr" in header or "spend_inr" in header:
                for cell in column_cells[1:]:
                    cell.number_format = '"₹"#,##0.00;[Red]-"₹"#,##0.00'
            if header in PERCENT_COLUMNS or header.endswith("_pct"):
                for cell in column_cells[1:]:
                    cell.number_format = '0.00"%"'
        if sheet.title == "Summary":
            for label_cell, value_cell in sheet.iter_rows(min_row=2, max_col=2):
                label = str(label_cell.value or "")
                if "(INR)" in label:
                    value_cell.number_format = '"₹"#,##0.00;[Red]-"₹"#,##0.00'
                elif "(%)" in label:
                    value_cell.number_format = '0.00"%"'
    workbook.save(path)


def write_excel_report(
    output_path: str | Path,
    summary: pd.DataFrame,
    comparison: pd.DataFrame,
    weekly: pd.DataFrame,
    campaigns: pd.DataFrame,
    channels: pd.DataFrame,
    cleaned_data: pd.DataFrame,
    cleaning_summary: dict[str, Any],
    budget_analysis: pd.DataFrame | None = None,
) -> Path:
    """Write the summary, comparisons, breakdowns, and cleaned source to Excel."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    quality = pd.DataFrame(
        [{"data_quality_check": key, "count": value} for key, value in cleaning_summary.items()]
    )
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        summary.to_excel(writer, sheet_name="Summary", index=False)
        comparison.to_excel(writer, sheet_name="Week Comparison", index=False)
        weekly.to_excel(writer, sheet_name="Weekly Trend", index=False)
        campaigns.to_excel(writer, sheet_name="Campaigns", index=False)
        channels.to_excel(writer, sheet_name="Channels", index=False)
        if budget_analysis is not None:
            budget_analysis.to_excel(
                writer,
                sheet_name="Budget Utilisation",
                index=False,
            )
        quality.to_excel(writer, sheet_name="Data Quality", index=False)
        cleaned_data.to_excel(writer, sheet_name="Cleaned Data", index=False)
    _style_workbook(path)
    _force_text_cells_to_plain_text(path)
    return path
