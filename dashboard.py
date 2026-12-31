
"""Interactive business analytics dashboard for weekly marketing performance."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.express as px
import streamlit as st

from marketing_report.data import (
    load_marketing_data,
    load_marketing_data_url,
)
from marketing_report.excel_report import add_data_source_to_summary, write_excel_report
from marketing_report.insights import (
    build_smart_insights,
    negative_roi_campaign_warnings,
    select_distinct_extreme,
)
from marketing_report.metrics import (
    aggregate_by,
    calculate_metrics,
    campaign_budget_analysis,
    completed_week_rows,
    compare_latest_weeks,
    full_week_rows,
    latest_completed_week_pair,
    weekly_performance,
)

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_PATH = PROJECT_ROOT / "weekly_marketing_campaign_dataset.csv"

GOOGLE_SHEET_CSV_URL = (
    "https://docs.google.com/spreadsheets/d/"
    "1X5ZfE8WmxT0M_mSdPrNg-0E_BX12wCbrtzKa90GMCzk/export?format=csv"
)

INDIA_TIME_ZONE = ZoneInfo("Asia/Kolkata")

PLOT_LAYOUT = {
    "template": "plotly_white",
    "margin": {"l": 12, "r": 12, "t": 24, "b": 12},
    "font": {"family": "Inter, Arial, sans-serif", "color": "#334155"},
}

st.set_page_config(
    page_title="Marketing Performance | Weekly Report",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
        .stApp { background: #f5f7fb; }
        .block-container {
            max-width: 1500px;
            padding-top: 1.7rem;
            padding-bottom: 3rem;
        }
        [data-testid="stSidebar"] { background: #12263f; }
        [data-testid="stSidebar"] * { color: #eef4fb; }
        [data-testid="stSidebar"] [data-baseweb="select"] * {
            color: #18283d;
        }
        [data-testid="stSidebar"] [data-testid="stButton"] button {
            color: #eef4fb;
            background: #2463eb;
            border: 1px solid #2463eb;
        }
        [data-testid="stSidebar"] [data-testid="stButton"] button * {
            color: #eef4fb;
        }
        [data-testid="stSidebar"] [data-testid="stDateInput"] input,
        [data-testid="stSidebar"] [data-testid="stDateInput"] [data-baseweb="input"] input {
            color: #18283d !important;
            -webkit-text-fill-color: #18283d !important;
        }
        [data-testid="stMetric"] {
            background: #ffffff;
            border: 1px solid #e5eaf1;
            border-radius: 10px;
            padding: 16px 18px;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
        }
        [data-testid="stMetricLabel"] {
            color: #64748b;
            font-size: 0.86rem;
        }
        [data-testid="stMetricValue"] {
            color: #102a43;
            font-size: 1.65rem;
        }
        h1, h2, h3 {
            color: #102a43;
            letter-spacing: -0.02em;
        }
        div[data-testid="stDataFrame"] {
            border: 1px solid #e5eaf1;
            border-radius: 8px;
        }
        .report-caption {
            color: #64748b;
            font-size: 0.92rem;
        }
        [data-testid="stSidebar"] [data-testid="stDateInputField"] * {
            color: #18283d !important;
            -webkit-text-fill-color: #18283d !important;
        }
        [data-testid="stSidebar"] [data-testid="stDateInputField"] span:focus {
            color: #ffffff !important;
            -webkit-text-fill-color: #ffffff !important;
        }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data(ttl=60, show_spinner="Loading and cleaning campaign data…")
def get_data(
    source: str,
    use_google_sheets: bool,
) -> tuple[pd.DataFrame, dict[str, str]]:
    """Load, clean, and identify campaign data from Google Sheets or local CSV."""

    if use_google_sheets:
        try:
            data, _ = load_marketing_data_url(source)
        except ValueError as error:
            if str(error) == "Google Sheets CSV contains no rows.":
                raise ValueError(
                    "Google Sheet contains no campaign records."
                ) from error
            if str(error) == "No valid rows remain after cleaning Google Sheets data.":
                raise ValueError(
                    "No valid campaign records found in Google Sheets."
                ) from error
            raise
        return data, {
            "name": "Google Sheets (Live Data)",
            "location": source,
        }

    data, _ = load_marketing_data(source)
    return data, {
        "name": "Local CSV (Backup Data)",
        "location": source,
    }


def format_percent(value: float) -> str:
    """Format percentages and display undefined rates as a dash."""
    return f"{value:,.2f}%" if pd.notna(value) else "—"


def format_currency(value: float) -> str:
    """Format INR values and display undefined costs as a dash."""
    return f"₹{value:,.2f}" if pd.notna(value) else "—"


def format_ratio(value: float) -> str:
    """Format ROAS as a revenue-to-spend ratio."""
    return f"{value:,.2f}x" if pd.notna(value) else "—"


def delta_text(
    current: float,
    previous: float,
    currency: bool = False,
) -> str | None:
    """Format the absolute change from the previous available week."""

    if pd.isna(previous):
        return None

    change = current - previous

    if currency:
        return f"{'+' if change >= 0 else '-'}₹{abs(change):,.0f}"

    return f"{'+' if change >= 0 else '-'}{abs(change):,.0f}"


def reporting_week_pair(
    weekly: pd.DataFrame,
    as_of: pd.Timestamp | None = None,
) -> tuple[pd.Series | None, pd.Series | None]:
    """Select the latest completed week and previous completed week."""
    completed = completed_week_rows(weekly, as_of=as_of)
    return latest_completed_week_pair(completed)


def completed_trend_rows(
    weekly: pd.DataFrame,
    as_of: pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Keep weekly trends ending on or before the latest Sunday in India."""
    if weekly.empty:
        return weekly.copy()

    now = (
        pd.Timestamp.now(tz=INDIA_TIME_ZONE)
        if as_of is None
        else pd.Timestamp(as_of)
    )
    if now.tzinfo is not None:
        now = now.tz_convert(INDIA_TIME_ZONE)
    now = now.tz_localize(None).normalize()
    current_week_start = now - timedelta(days=int(now.weekday()))
    last_completed_sunday = current_week_start - timedelta(days=1)
    return weekly.loc[weekly["week_end"] <= last_completed_sunday].copy()


def select_dashboard_source() -> tuple[pd.DataFrame, dict[str, str], bool]:
    """Render source selection and load the selected marketing data."""
    with st.sidebar:
        st.markdown("## Marketing analytics")
        st.markdown(
            '<p class="report-caption">Weekly campaign performance</p>',
            unsafe_allow_html=True,
        )

        if st.button("🔄 Refresh Data", use_container_width=True):
            st.cache_data.clear()
            st.rerun()

        data_source = st.radio(
            "Choose data source",
            ["Google Sheets (Live)", "Local CSV (Backup)"],
        )

    use_google_sheets = data_source == "Google Sheets (Live)"
    selected_source = (
        GOOGLE_SHEET_CSV_URL
        if use_google_sheets
        else str(DATA_PATH)
    )

    try:
        data, source_metadata = get_data(selected_source, use_google_sheets)
    except (
        FileNotFoundError,
        ValueError,
        KeyError,
        pd.errors.ParserError,
        pd.errors.EmptyDataError,
        OSError,
    ) as error:
        st.error(f"Could not load the marketing dataset: {error}")
        st.stop()

    if data.empty:
        st.error("No campaign data is available.")
        st.stop()

    return data, source_metadata, use_google_sheets


def select_dashboard_filters(
    data: pd.DataFrame,
    use_google_sheets: bool,
) -> tuple[object, list[str], list[str], list[str]]:
    """Render sidebar filters and return the selected values."""
    minimum_date = data["date"].min().date()
    maximum_date = data["date"].max().date()

    with st.sidebar:
        st.divider()
        st.subheader("Filters")

        selected_dates = st.date_input(
            "Reporting date range",
            value=(minimum_date, maximum_date),
            min_value=minimum_date,
            max_value=maximum_date,
        )

        campaign_types = sorted(
            data["campaign_type"].dropna().unique().tolist()
        )
        selected_types = st.multiselect(
            "Campaign type",
            campaign_types,
            default=campaign_types,
        )

        channels = sorted(data["channel"].dropna().unique().tolist())
        selected_channels = st.multiselect(
            "Marketing channel",
            channels,
            default=channels,
        )

        campaign_names = sorted(
            data["campaign_name"].dropna().unique().tolist()
        )
        selected_campaigns = st.multiselect(
            "Campaign",
            campaign_names,
            default=campaign_names,
        )

        st.divider()

        source_label = (
            "Google Sheets (Live)"
            if use_google_sheets
            else DATA_PATH.name
        )

        st.caption(f"Source: {source_label}")
        st.caption("Data refreshes from the source when the app reruns.")

    return (
        selected_dates,
        selected_types,
        selected_channels,
        selected_campaigns,
    )


def normalize_date_range(
    selected_dates: object,
    minimum_date: object,
    maximum_date: object,
) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Normalize Streamlit date-input values into a start and end timestamp."""
    if isinstance(selected_dates, (tuple, list)) and len(selected_dates) == 2:
        return (
            pd.Timestamp(selected_dates[0] or minimum_date),
            pd.Timestamp(selected_dates[1] or maximum_date),
        )

    if isinstance(selected_dates, (tuple, list)) and selected_dates:
        selected = pd.Timestamp(selected_dates[0])
        return selected, selected

    if selected_dates:
        selected = pd.Timestamp(selected_dates)
        return selected, selected

    return (
        pd.Timestamp(minimum_date),
        pd.Timestamp(maximum_date),
    )


def filter_dashboard_data(
    data: pd.DataFrame,
    start_date: pd.Timestamp,
    end_date: pd.Timestamp,
    selected_types: list[str],
    selected_channels: list[str],
    selected_campaigns: list[str],
) -> pd.DataFrame:
    """Apply date and sidebar filters to the loaded data."""
    return data.loc[
        data["date"].between(start_date, end_date)
        & data["campaign_type"].isin(selected_types)
        & data["channel"].isin(selected_channels)
        & data["campaign_name"].isin(selected_campaigns)
    ].copy()


def build_kpi_rows(metrics: dict[str, float]) -> list[tuple[str, str]]:
    """Build the KPI labels and formatted values displayed on the dashboard."""
    return [
        ("Total revenue", f"₹{metrics['revenue_inr']:,.2f}"),
        ("Marketing spend", f"₹{metrics['spend_inr']:,.2f}"),
        ("Clicks", f"{metrics['clicks']:,.0f}"),
        ("Leads", f"{metrics['leads']:,.0f}"),
        ("Conversions", f"{metrics['conversions']:,.0f}"),
        ("ROI", format_percent(metrics["roi_pct"])),
        ("CTR", format_percent(metrics["ctr_pct"])),
        ("CPC", format_currency(metrics["cpc_inr"])),
        ("CPL", format_currency(metrics["cpl_inr"])),
        ("ROAS", format_ratio(metrics["roas"])),
    ]


def render_kpis(metrics: dict[str, float]) -> None:
    """Render the KPI dashboard and metric captions."""
    st.subheader("Key performance indicators")

    kpi_rows = build_kpi_rows(metrics)
    for row_start in (0, 5):
        kpi_columns = st.columns(5)
        for column, (label, value) in zip(
            kpi_columns,
            kpi_rows[row_start:row_start + 5],
        ):
            column.metric(label, value)

    st.caption(
        "Conversion rate (conversions ÷ clicks): "
        f"{format_percent(metrics['conversion_rate_pct'])}"
    )
    st.caption(
        "CTR = clicks ÷ impressions · "
        "CPC = spend ÷ clicks · "
        "CPL = spend ÷ leads · "
        "ROAS = revenue ÷ spend."
    )


def budget_totals(
    budget_analysis: pd.DataFrame,
) -> tuple[float, float, float, float]:
    """Calculate the dashboard budget summary values."""
    actual_marketing_spend = float(
        budget_analysis["actual_spend_inr"].sum()
    )
    configured_budget_mask = budget_analysis["planned_budget_inr"].notna()
    total_planned_budget = (
        float(
            budget_analysis.loc[
                configured_budget_mask,
                "planned_budget_inr",
            ].sum()
        )
        if configured_budget_mask.any()
        else float("nan")
    )
    configured_actual_spend = float(
        budget_analysis.loc[
            configured_budget_mask,
            "actual_spend_inr",
        ].sum()
    )
    remaining_budget = (
        total_planned_budget - configured_actual_spend
        if pd.notna(total_planned_budget)
        else float("nan")
    )
    overall_budget_utilisation = (
        configured_actual_spend / total_planned_budget * 100
        if pd.notna(total_planned_budget) and total_planned_budget > 0
        else float("nan")
    )
    return (
        actual_marketing_spend,
        total_planned_budget,
        remaining_budget,
        overall_budget_utilisation,
    )


def render_budget_analysis(budget_analysis: pd.DataFrame) -> tuple[float, float, float]:
    """Render budget KPIs, table, and chart."""
    st.divider()
    st.subheader("Budget Utilisation Analysis")

    (
        actual_marketing_spend,
        total_planned_budget,
        remaining_budget,
        overall_budget_utilisation,
    ) = budget_totals(budget_analysis)

    budget_columns = st.columns(4)
    budget_columns[0].metric(
        "Total planned budget",
        format_currency(total_planned_budget),
    )
    budget_columns[1].metric(
        "Actual marketing spend",
        format_currency(actual_marketing_spend),
    )
    budget_columns[2].metric(
        "Remaining budget",
        format_currency(remaining_budget),
    )
    budget_columns[3].metric(
        "Budget utilisation",
        format_percent(overall_budget_utilisation),
    )

    budget_table = budget_analysis.rename(
        columns={
            "campaign_name": "Campaign name",
            "planned_budget_inr": "Planned budget",
            "actual_spend_inr": "Actual spend",
            "remaining_budget_inr": "Remaining budget",
            "budget_utilisation_pct": "Budget utilisation (%)",
            "budget_status": "Budget status",
        }
    )
    st.dataframe(budget_table, width="stretch", hide_index=True)

    budget_chart = px.bar(
        budget_analysis,
        x="campaign_name",
        y=["planned_budget_inr", "actual_spend_inr"],
        barmode="group",
        labels={
            "campaign_name": "Campaign",
            "value": "Amount (INR)",
            "variable": "Budget type",
        },
    )
    budget_chart.update_layout(**PLOT_LAYOUT, legend_title_text="")
    st.plotly_chart(budget_chart, width="stretch")
    return total_planned_budget, remaining_budget, overall_budget_utilisation


def render_weekly_performance_summary(
    weekly: pd.DataFrame,
    campaign_summary: pd.DataFrame,
    channel_summary: pd.DataFrame,
    filtered: pd.DataFrame | None = None,
) -> None:
    """Render the completed-week summary and top campaign/channel."""
    st.divider()
    st.subheader("Weekly performance summary")

    latest_week, previous_week = reporting_week_pair(
        weekly,
        as_of=pd.Timestamp.now(tz=INDIA_TIME_ZONE).tz_localize(None),
    )
    if latest_week is None:
        st.info("No full week is available in the selected date range.")
        return

    st.caption(
        f"Latest completed week in the selected range: "
        f"{latest_week['week_start']:%d %b}–"
        f"{latest_week['week_end']:%d %b %Y}. "
        "Changes compare with the previous completed week."
    )

    summary_columns = st.columns(4)
    if previous_week is not None:
        summary_columns[0].metric(
            "Weekly revenue",
            f"₹{latest_week['revenue_inr']:,.0f}",
            delta_text(
                latest_week["revenue_inr"],
                previous_week["revenue_inr"],
                currency=True,
            ),
        )
        summary_columns[1].metric(
            "Weekly conversions",
            f"{latest_week['conversions']:,.0f}",
            delta_text(
                latest_week["conversions"],
                previous_week["conversions"],
            ),
        )
        summary_columns[2].metric(
            "Weekly ROI",
            format_percent(latest_week["roi_pct"]),
            f"{latest_week['roi_pct'] - previous_week['roi_pct']:+.1f} pp"
            if pd.notna(latest_week["roi_pct"])
            and pd.notna(previous_week["roi_pct"])
            else None,
        )
    else:
        summary_columns[0].metric(
            "Weekly revenue",
            f"₹{latest_week['revenue_inr']:,.0f}",
        )
        summary_columns[1].metric(
            "Weekly conversions",
            f"{latest_week['conversions']:,.0f}",
        )
        summary_columns[2].metric(
            "Weekly ROI",
            format_percent(latest_week["roi_pct"]),
        )

    if filtered is not None:
        latest_week_start = pd.Timestamp(latest_week["week_start"])
        latest_week_end = pd.Timestamp(latest_week["week_end"])
        latest_week_rows = filtered.loc[
            filtered["date"].between(latest_week_start, latest_week_end)
        ]
        latest_campaign_summary = aggregate_by(
            latest_week_rows,
            ["campaign_name", "channel"],
        )
        latest_channel_summary = aggregate_by(latest_week_rows, ["channel"])
    else:
        latest_campaign_summary = campaign_summary
        latest_channel_summary = channel_summary

    best_campaign = select_distinct_extreme(
        latest_campaign_summary,
        "roi_pct",
        ascending=False,
    )
    best_channel = select_distinct_extreme(
        latest_channel_summary,
        "roi_pct",
        ascending=False,
    )

    if best_campaign is not None:
        summary_columns[3].metric(
            "Top campaign by ROI",
            str(best_campaign["campaign_name"]),
        )

    if best_channel is not None:
        channel_text = (
            f"Top channel by ROI: **{best_channel['channel']}** "
            f"({format_percent(best_channel['roi_pct'])})."
        )
    else:
        channel_text = ""

    if best_campaign is not None:
        campaign_text = (
            f"Top campaign: **{best_campaign['campaign_name']}** "
            f"({format_percent(best_campaign['roi_pct'])})."
        )
    else:
        campaign_text = ""

    if channel_text or campaign_text:
        st.caption(f"{channel_text} {campaign_text}".strip())


def render_smart_insights(
    metrics: dict[str, float],
    campaign_summary: pd.DataFrame,
    channel_summary: pd.DataFrame,
) -> None:
    """Render smart insights, observations, and actionable suggestions."""
    st.divider()
    st.subheader("Smart Insights")

    insights = build_smart_insights(metrics, campaign_summary, channel_summary)
    best_roi_campaign = insights["best_roi_campaign"]
    best_roi_channel = insights["best_roi_channel"]
    highest_revenue_campaign = insights["highest_revenue_campaign"]
    highest_spend_campaign = insights["highest_spend_campaign"]
    ctr_leader = insights["ctr_leader"]
    ctr_laggard = insights["ctr_laggard"]
    roas_leader = insights["roas_leader"]
    negative_roi_warnings = negative_roi_campaign_warnings(campaign_summary)

    insight_columns = st.columns(4)
    insight_columns[0].metric(
        "Best campaign by ROI",
        str(best_roi_campaign["campaign_name"])
        if best_roi_campaign is not None
        else "No defined ROI",
    )
    insight_columns[1].metric(
        "Best channel by ROI",
        str(best_roi_channel["channel"])
        if best_roi_channel is not None
        else "No defined ROI",
    )
    insight_columns[2].metric(
        "Highest-revenue campaign",
        str(highest_revenue_campaign["campaign_name"])
        if highest_revenue_campaign is not None
        else "No comparison",
    )
    insight_columns[3].metric(
        "Highest-spend campaign",
        str(highest_spend_campaign["campaign_name"])
        if highest_spend_campaign is not None
        else "No comparison",
    )

    if best_roi_campaign is not None:
        st.caption(
            f"Highest campaign ROI: "
            f"{format_percent(best_roi_campaign['roi_pct'])} "
            f"from **{best_roi_campaign['campaign_name']}**."
        )
    if best_roi_channel is not None:
        st.caption(
            f"Highest channel ROI: "
            f"{format_percent(best_roi_channel['roi_pct'])} "
            f"from **{best_roi_channel['channel']}**."
        )

    if highest_revenue_campaign is not None:
        st.caption(
            f"Highest-revenue campaign: "
            f"**{highest_revenue_campaign['campaign_name']}** "
            f"({format_currency(highest_revenue_campaign['revenue_inr'])})."
        )
    if highest_spend_campaign is not None:
        st.caption(
            f"Highest-spend campaign: "
            f"**{highest_spend_campaign['campaign_name']}** "
            f"({format_currency(highest_spend_campaign['spend_inr'])})."
        )

    observation_left, observation_right = st.columns(2)

    with observation_left:
        st.markdown("**CTR performance observation**")
        if ctr_leader is None or ctr_laggard is None:
            st.info(
                "CTR cannot be calculated for the selected records "
                "because impressions are zero."
            )
        else:
            st.write(
                f"Overall CTR is **{format_percent(metrics['ctr_pct'])}**. "
                f"**{ctr_leader['campaign_name']}** has the strongest campaign "
                f"CTR at **{format_percent(ctr_leader['ctr_pct'])}**, while "
                f"**{ctr_laggard['campaign_name']}** is lowest at "
                f"**{format_percent(ctr_laggard['ctr_pct'])}**."
            )

    with observation_right:
        st.markdown("**ROAS performance observation**")
        if pd.isna(metrics["roas"]):
            st.info(
                "ROAS cannot be calculated for the selected records "
                "because total spend is zero."
            )
        else:
            roas_observation = (
                f"Overall ROAS is **{format_ratio(metrics['roas'])}**, "
                f"meaning **{format_currency(metrics['revenue_inr'])}** "
                f"in revenue was generated from "
                f"**{format_currency(metrics['spend_inr'])}** in spend."
            )
            if roas_leader is not None:
                roas_observation += (
                    f" The strongest channel is "
                    f"**{roas_leader['channel']}** at "
                    f"**{format_ratio(roas_leader['roas'])}**."
                )
            st.write(roas_observation)

    if pd.notna(metrics["roi_pct"]) and metrics["roi_pct"] < 0:
        st.warning(
            "Overall ROI is negative "
            f"({format_percent(metrics['roi_pct'])}). "
            "Review spend allocation and pause or optimize campaigns that "
            "do not justify their cost."
        )

    for warning in negative_roi_warnings:
        st.warning(
            f"**{warning['campaign_name']}** has negative ROI: "
            f"spend ₹{warning['spend_inr']:,.2f}, "
            f"revenue ₹{warning['revenue_inr']:,.2f}, "
            f"ROI {format_percent(warning['roi_pct'])}."
        )

    st.markdown("**Actionable suggestions**")
    for suggestion in insights["suggestions"]:
        st.write(f"- {suggestion}")


def render_charts_and_comparisons(
    weekly: pd.DataFrame,
    campaign_summary: pd.DataFrame,
    channel_summary: pd.DataFrame,
) -> None:
    """Render weekly trends and campaign/channel comparison charts."""
    st.divider()
    st.subheader("Weekly trends")

    completed_trends = completed_trend_rows(weekly)
    st.caption(
        "Weeks shown have finished in Asia/Kolkata; the current incomplete week "
        "is excluded."
    )

    trend_left, trend_right = st.columns(2)
    with trend_left:
        st.markdown("**Revenue by week**")
        figure = px.line(
            completed_trends,
            x="week_start",
            y="revenue_inr",
            markers=True,
            labels={"week_start": "Week starting", "revenue_inr": "Revenue (INR)"},
            color_discrete_sequence=["#2463eb"],
        )
        figure.update_layout(**PLOT_LAYOUT)
        st.plotly_chart(figure, width="stretch")

    with trend_right:
        st.markdown("**Conversions by week**")
        figure = px.line(
            completed_trends,
            x="week_start",
            y="conversions",
            markers=True,
            labels={"week_start": "Week starting", "conversions": "Conversions"},
            color_discrete_sequence=["#0f9b78"],
        )
        figure.update_layout(**PLOT_LAYOUT)
        st.plotly_chart(figure, width="stretch")

    st.divider()
    st.subheader("Performance comparisons")

    comparison_left, comparison_right = st.columns(2)
    with comparison_left:
        st.markdown("**Revenue by campaign**")
        figure = px.bar(
            campaign_summary.sort_values("revenue_inr"),
            x="revenue_inr",
            y="campaign_name",
            orientation="h",
            color="channel",
            hover_data=[
                "spend_inr",
                "conversions",
                "ctr_pct",
                "roas",
                "roi_pct",
            ],
            labels={
                "revenue_inr": "Revenue (INR)",
                "campaign_name": "Campaign",
                "channel": "Channel",
            },
        )
        figure.update_layout(**PLOT_LAYOUT, legend_title_text="Channel")
        st.plotly_chart(figure, width="stretch")

    with comparison_right:
        st.markdown("**Revenue by marketing channel**")
        figure = px.bar(
            channel_summary.sort_values("revenue_inr"),
            x="revenue_inr",
            y="channel",
            orientation="h",
            color="channel",
            hover_data=[
                "spend_inr",
                "clicks",
                "conversions",
                "ctr_pct",
                "roas",
                "roi_pct",
            ],
            labels={
                "revenue_inr": "Revenue (INR)",
                "channel": "Marketing channel",
            },
        )
        figure.update_layout(**PLOT_LAYOUT, showlegend=False)
        st.plotly_chart(figure, width="stretch")


def render_detailed_tables(
    weekly: pd.DataFrame,
    campaign_summary: pd.DataFrame,
    channel_summary: pd.DataFrame,
    filtered: pd.DataFrame,
) -> None:
    """Render campaign, channel, weekly, and source-record tables."""
    st.divider()
    st.subheader("Detailed performance data")

    campaign_tab, channel_tab, weekly_tab, records_tab = st.tabs(
        ["Campaigns", "Channels", "Weekly", "Source records"]
    )

    with campaign_tab:
        ranked_campaigns = campaign_summary.sort_values(
            "campaign_id",
            ascending=True,
            na_position="last",
        )
        st.dataframe(ranked_campaigns, width="stretch", hide_index=True)

    with channel_tab:
        ranked_channels = channel_summary.sort_values(
            ["roi_pct", "revenue_inr"],
            ascending=False,
            na_position="last",
        )
        st.dataframe(ranked_channels, width="stretch", hide_index=True)

    with weekly_tab:
        st.dataframe(
            weekly.drop(columns="week_label"),
            width="stretch",
            hide_index=True,
        )

    with records_tab:
        st.dataframe(
            filtered.sort_values("date", ascending=False),
            width="stretch",
            hide_index=True,
        )


def build_dashboard_export_summary(
    start_date: pd.Timestamp,
    end_date: pd.Timestamp,
    metrics: dict[str, float],
    total_planned_budget: float,
    remaining_budget: float,
    overall_budget_utilisation: float,
    source_metadata: dict[str, str],
) -> pd.DataFrame:
    """Build the dashboard Excel export summary with existing fields."""
    summary = pd.DataFrame(
        [
            {
                "item": "Selected period start",
                "value": start_date.date().isoformat(),
            },
            {
                "item": "Selected period end",
                "value": end_date.date().isoformat(),
            },
            {
                "item": "Report generated (UTC)",
                "value": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
            },
            {"item": "Total revenue (INR)", "value": metrics["revenue_inr"]},
            {
                "item": "Total marketing spend (INR)",
                "value": metrics["spend_inr"],
            },
            {
                "item": "Total planned budget (INR)",
                "value": total_planned_budget,
            },
            {"item": "Remaining budget (INR)", "value": remaining_budget},
            {
                "item": "Budget utilisation (%)",
                "value": overall_budget_utilisation,
            },
            {"item": "Total clicks", "value": metrics["clicks"]},
            {"item": "Total leads", "value": metrics["leads"]},
            {"item": "Total conversions", "value": metrics["conversions"]},
            {
                "item": "Click-through rate (%)",
                "value": metrics["ctr_pct"],
            },
            {
                "item": "Conversion rate (%)",
                "value": metrics["conversion_rate_pct"],
            },
            {"item": "Cost per click (INR)", "value": metrics["cpc_inr"]},
            {"item": "Cost per lead (INR)", "value": metrics["cpl_inr"]},
            {"item": "Return on ad spend", "value": metrics["roas"]},
            {"item": "ROI (%)", "value": metrics["roi_pct"]},
        ]
    )
    return add_data_source_to_summary(summary, source_metadata)


def render_excel_export(
    start_date: pd.Timestamp,
    end_date: pd.Timestamp,
    metrics: dict[str, float],
    total_planned_budget: float,
    remaining_budget: float,
    overall_budget_utilisation: float,
    source_metadata: dict[str, str],
    weekly: pd.DataFrame,
    campaign_summary: pd.DataFrame,
    channel_summary: pd.DataFrame,
    filtered: pd.DataFrame,
    budget_analysis: pd.DataFrame,
) -> None:
    """Create and render the existing filtered Excel download."""
    export_summary = build_dashboard_export_summary(
        start_date,
        end_date,
        metrics,
        total_planned_budget,
        remaining_budget,
        overall_budget_utilisation,
        source_metadata,
    )

    with TemporaryDirectory() as temporary_directory:
        export_path = Path(temporary_directory) / "weekly_marketing_report.xlsx"
        write_excel_report(
            export_path,
            export_summary,
            compare_latest_weeks(weekly),
            weekly.drop(columns="week_label"),
            campaign_summary,
            channel_summary,
            filtered,
            {"dashboard_filtered_rows": len(filtered)},
            budget_analysis,
        )
        excel_bytes = export_path.read_bytes()

    st.download_button(
        label="Download filtered Excel report",
        data=excel_bytes,
        file_name=(
            f"marketing_report_{start_date:%Y%m%d}_"
            f"{end_date:%Y%m%d}.xlsx"
        ),
        mime=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        ),
        type="primary",
    )


# Sidebar and data source selection
data, source_metadata, use_google_sheets = select_dashboard_source()
minimum_date = data["date"].min().date()
maximum_date = data["date"].max().date()
(
    selected_dates,
    selected_types,
    selected_channels,
    selected_campaigns,
) = select_dashboard_filters(data, use_google_sheets)
start_date, end_date = normalize_date_range(
    selected_dates,
    minimum_date,
    maximum_date,
)
filtered = filter_dashboard_data(
    data,
    start_date,
    end_date,
    selected_types,
    selected_channels,
    selected_campaigns,
)


# Dashboard heading
st.title("Marketing performance")

st.markdown(
    f'<p class="report-caption">Campaign results from '
    f'{start_date:%d %b %Y} to {end_date:%d %b %Y} · '
    f'Currency: INR · {len(filtered):,} source records</p>',
    unsafe_allow_html=True,
)

st.divider()

if filtered.empty:
    st.info(
        "No records match these filters. "
        "Widen the date range or select more campaigns/channels."
    )
    st.stop()


# Calculate overall metrics
metrics = calculate_metrics(filtered)


# Advanced KPI dashboard
render_kpis(metrics)


# Weekly and campaign summaries
weekly = weekly_performance(filtered)
weekly["week_label"] = weekly["week_start"].dt.strftime("%d %b %Y")
full_weeks = full_week_rows(
    weekly,
    start_date,
    end_date,
    data["date"].min(),
    data["date"].max(),
)

campaign_summary = aggregate_by(
    filtered,
    ["campaign_id", "campaign_name", "campaign_type", "channel"],
)

campaign_summary = campaign_summary.sort_values(
    ["revenue_inr", "roi_pct"],
    ascending=False,
    na_position="last",
)

budget_analysis = campaign_budget_analysis(filtered)

channel_summary = aggregate_by(filtered, ["channel"]).sort_values(
    ["revenue_inr", "roi_pct"],
    ascending=False,
    na_position="last",
)


# Budget utilisation analysis
(
    total_planned_budget,
    remaining_budget,
    overall_budget_utilisation,
) = render_budget_analysis(budget_analysis)


# Weekly performance summary
render_weekly_performance_summary(
    full_weeks,
    campaign_summary,
    channel_summary,
    filtered,
)


# Smart insights
render_smart_insights(metrics, campaign_summary, channel_summary)


# Weekly trends
render_charts_and_comparisons(
    weekly,
    campaign_summary,
    channel_summary,
)


# Detailed performance tables
render_detailed_tables(
    weekly,
    campaign_summary,
    channel_summary,
    filtered,
)


# Excel report export
render_excel_export(
    start_date,
    end_date,
    metrics,
    total_planned_budget,
    remaining_budget,
    overall_budget_utilisation,
    source_metadata,
    full_weeks,
    campaign_summary,
    channel_summary,
    filtered,
    budget_analysis,
)
