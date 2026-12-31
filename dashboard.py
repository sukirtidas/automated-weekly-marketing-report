
"""Interactive business analytics dashboard for weekly marketing performance."""

from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import plotly.express as px
import streamlit as st

from marketing_report.data import (
    clean_marketing_data,
    load_marketing_data,
)
from marketing_report.excel_report import write_excel_report
from marketing_report.excel_report import add_data_source_to_summary
from marketing_report.metrics import (
    aggregate_by,
    calculate_metrics,
    campaign_budget_analysis,
    compare_latest_weeks,
    weekly_performance,
)

PROJECT_ROOT = Path(__file__).resolve().parent
DATA_PATH = PROJECT_ROOT / "weekly_marketing_campaign_dataset.csv"

GOOGLE_SHEET_CSV_URL = (
    "https://docs.google.com/spreadsheets/d/"
    "1X5ZfE8WmxT0M_mSdPrNg-0E_BX12wCbrtzKa90GMCzk/export?format=csv"
)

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
        raw_data = pd.read_csv(source, thousands=",")

        if raw_data.empty:
            raise ValueError("Google Sheet contains no campaign records.")

        data, _ = clean_marketing_data(raw_data)

        if data.empty:
            raise ValueError(
                "No valid campaign records found in Google Sheets."
            )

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
        return f"{'+' if change >= 0 else '−'}₹{abs(change):,.0f}"

    return f"{'+' if change >= 0 else '−'}{abs(change):,.0f}"


# Sidebar and data source selection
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


# Sidebar filters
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


# Date range handling
if isinstance(selected_dates, (tuple, list)) and len(selected_dates) == 2:
    start_date = pd.Timestamp(selected_dates[0] or minimum_date)
    end_date = pd.Timestamp(selected_dates[1] or maximum_date)

elif isinstance(selected_dates, (tuple, list)) and selected_dates:
    start_date = end_date = pd.Timestamp(selected_dates[0])

elif selected_dates:
    start_date = end_date = pd.Timestamp(selected_dates)

else:
    start_date = pd.Timestamp(minimum_date)
    end_date = pd.Timestamp(maximum_date)


# Apply filters
filtered = data.loc[
    data["date"].between(start_date, end_date)
    & data["campaign_type"].isin(selected_types)
    & data["channel"].isin(selected_channels)
    & data["campaign_name"].isin(selected_campaigns)
].copy()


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
st.subheader("Key performance indicators")

kpi_rows = [
    (
        "Total revenue",
        f"₹{metrics['revenue_inr']:,.2f}",
    ),
    (
        "Marketing spend",
        f"₹{metrics['spend_inr']:,.2f}",
    ),
    (
        "Clicks",
        f"{metrics['clicks']:,.0f}",
    ),
    (
        "Leads",
        f"{metrics['leads']:,.0f}",
    ),
    (
        "Conversions",
        f"{metrics['conversions']:,.0f}",
    ),
    (
        "ROI",
        format_percent(metrics["roi_pct"]),
    ),
    (
        "CTR",
        format_percent(metrics["ctr_pct"]),
    ),
    (
        "CPC",
        format_currency(metrics["cpc_inr"]),
    ),
    (
        "CPL",
        format_currency(metrics["cpl_inr"]),
    ),
    (
        "ROAS",
        format_ratio(metrics["roas"]),
    ),
]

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


# Weekly and campaign summaries
weekly = weekly_performance(filtered)
weekly["week_label"] = weekly["week_start"].dt.strftime("%d %b %Y")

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
st.divider()
st.subheader("Budget Utilisation Analysis")

actual_marketing_spend = float(
    budget_analysis["actual_spend_inr"].sum()
)
configured_budget_mask = budget_analysis["planned_budget_inr"].notna()
total_planned_budget = float(
    budget_analysis.loc[
        configured_budget_mask,
        "planned_budget_inr",
    ].sum()
) if configured_budget_mask.any() else float("nan")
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

st.dataframe(
    budget_table,
    width="stretch",
    hide_index=True,
)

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
budget_chart.update_layout(
    **PLOT_LAYOUT,
    legend_title_text="",
)
st.plotly_chart(budget_chart, width="stretch")


# Weekly performance summary
st.divider()
st.subheader("Weekly performance summary")

latest_week = weekly.iloc[-1]
previous_week = weekly.iloc[-2] if len(weekly) > 1 else None

st.caption(
    f"Latest week in the selected range: "
    f"{latest_week['week_start']:%d %b}–"
    f"{latest_week['week_end']:%d %b %Y}. "
    "Changes compare with the previous available week."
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


# Top-performing campaign and channel
best_campaign = campaign_summary.sort_values(
    ["roi_pct", "revenue_inr"],
    ascending=False,
    na_position="last",
).iloc[0]

best_channel = channel_summary.sort_values(
    ["roi_pct", "revenue_inr"],
    ascending=False,
    na_position="last",
).iloc[0]

summary_columns[3].metric(
    "Top campaign by ROI",
    str(best_campaign["campaign_name"]),
)

st.caption(
    f"Top channel by ROI: **{best_channel['channel']}** "
    f"({format_percent(best_channel['roi_pct'])}). "
    f"Top campaign: **{best_campaign['campaign_name']}** "
    f"({format_percent(best_campaign['roi_pct'])})."
)


# Smart insights
st.divider()
st.subheader("Smart Insights")

roi_campaigns = campaign_summary.loc[
    campaign_summary["roi_pct"].notna()
]
roi_channels = channel_summary.loc[
    channel_summary["roi_pct"].notna()
]

if roi_campaigns.empty:
    best_roi_campaign = None
else:
    best_roi_campaign = roi_campaigns.sort_values(
        ["roi_pct", "revenue_inr"],
        ascending=False,
        na_position="last",
    ).iloc[0]

if roi_channels.empty:
    best_roi_channel = None
else:
    best_roi_channel = roi_channels.sort_values(
        ["roi_pct", "revenue_inr"],
        ascending=False,
        na_position="last",
    ).iloc[0]

highest_revenue_campaign = campaign_summary.sort_values(
    ["revenue_inr", "roi_pct"],
    ascending=False,
    na_position="last",
).iloc[0]

highest_spend_campaign = campaign_summary.sort_values(
    ["spend_inr", "roi_pct"],
    ascending=False,
    na_position="last",
).iloc[0]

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
    str(highest_revenue_campaign["campaign_name"]),
)

insight_columns[3].metric(
    "Highest-spend campaign",
    str(highest_spend_campaign["campaign_name"]),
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

st.caption(
    f"Highest-revenue campaign: "
    f"**{highest_revenue_campaign['campaign_name']}** "
    f"({format_currency(highest_revenue_campaign['revenue_inr'])}); "
    f"highest-spend campaign: "
    f"**{highest_spend_campaign['campaign_name']}** "
    f"({format_currency(highest_spend_campaign['spend_inr'])})."
)

observation_left, observation_right = st.columns(2)

with observation_left:
    st.markdown("**CTR performance observation**")

    ctr_campaigns = campaign_summary.loc[
        campaign_summary["impressions"].gt(0)
        & campaign_summary["ctr_pct"].notna()
    ]

    if ctr_campaigns.empty:
        st.info(
            "CTR cannot be calculated for the selected records "
            "because impressions are zero."
        )
    else:
        ctr_leader = ctr_campaigns.sort_values(
            ["ctr_pct", "clicks"],
            ascending=False,
            na_position="last",
        ).iloc[0]
        ctr_laggard = ctr_campaigns.sort_values(
            ["ctr_pct", "clicks"],
            ascending=True,
            na_position="last",
        ).iloc[0]

        st.write(
            f"Overall CTR is **{format_percent(metrics['ctr_pct'])}**. "
            f"**{ctr_leader['campaign_name']}** has the strongest campaign "
            f"CTR at **{format_percent(ctr_leader['ctr_pct'])}**, while "
            f"**{ctr_laggard['campaign_name']}** is lowest at "
            f"**{format_percent(ctr_laggard['ctr_pct'])}**."
        )

with observation_right:
    st.markdown("**ROAS performance observation**")

    roas_channels = channel_summary.loc[
        channel_summary["spend_inr"].gt(0)
        & channel_summary["roas"].notna()
    ]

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

        if not roas_channels.empty:
            roas_leader = roas_channels.sort_values(
                ["roas", "revenue_inr"],
                ascending=False,
                na_position="last",
            ).iloc[0]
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

suggestions = []

if best_roi_campaign is not None:
    suggestions.append(
        f"Prioritize **{best_roi_campaign['campaign_name']}** for testing "
        "and controlled scaling because it has the strongest campaign ROI "
        f"({format_percent(best_roi_campaign['roi_pct'])})."
    )

if not ctr_campaigns.empty:
    suggestions.append(
        f"Review creative, audience, and placement for "
        f"**{ctr_laggard['campaign_name']}**, which has the lowest campaign "
        f"CTR ({format_percent(ctr_laggard['ctr_pct'])})."
    )

if not roas_channels.empty:
    suggestions.append(
        f"Audit spend in lower-performing channels and shift budget toward "
        f"**{roas_leader['channel']}** if its "
        f"{format_ratio(roas_leader['roas'])} ROAS remains stable."
    )

suggestions.append(
    f"Review **{highest_spend_campaign['campaign_name']}**, the highest-spend "
    f"campaign ({format_currency(highest_spend_campaign['spend_inr'])}), "
    "and require a clear revenue or conversion gain before increasing budget."
)

st.markdown("**Actionable suggestions**")

for suggestion in suggestions:
    st.write(f"- {suggestion}")


# Weekly trends
st.divider()
st.subheader("Weekly trends")

trend_left, trend_right = st.columns(2)

with trend_left:
    st.markdown("**Revenue by week**")

    revenue_figure = px.line(
        weekly,
        x="week_start",
        y="revenue_inr",
        markers=True,
        labels={
            "week_start": "Week starting",
            "revenue_inr": "Revenue (INR)",
        },
        color_discrete_sequence=["#2463eb"],
    )

    revenue_figure.update_layout(**PLOT_LAYOUT)
    st.plotly_chart(revenue_figure, width="stretch")


with trend_right:
    st.markdown("**Conversions by week**")

    conversion_figure = px.line(
        weekly,
        x="week_start",
        y="conversions",
        markers=True,
        labels={
            "week_start": "Week starting",
            "conversions": "Conversions",
        },
        color_discrete_sequence=["#0f9b78"],
    )

    conversion_figure.update_layout(**PLOT_LAYOUT)
    st.plotly_chart(conversion_figure, width="stretch")


# Performance comparisons
st.divider()
st.subheader("Performance comparisons")

comparison_left, comparison_right = st.columns(2)

with comparison_left:
    st.markdown("**Revenue by campaign**")

    campaign_figure = px.bar(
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

    campaign_figure.update_layout(
        **PLOT_LAYOUT,
        legend_title_text="Channel",
    )

    st.plotly_chart(campaign_figure, width="stretch")


with comparison_right:
    st.markdown("**Revenue by marketing channel**")

    channel_figure = px.bar(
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

    channel_figure.update_layout(
        **PLOT_LAYOUT,
        showlegend=False,
    )

    st.plotly_chart(channel_figure, width="stretch")


# Detailed performance tables
st.divider()
st.subheader("Detailed performance data")

campaign_tab, channel_tab, weekly_tab, records_tab = st.tabs(
    ["Campaigns", "Channels", "Weekly", "Source records"]
)

with campaign_tab:

    # Sort campaign IDs in ascending order
    ranked_campaigns = campaign_summary.sort_values(
        "campaign_id",
        ascending=True,
        na_position="last",
    )

    st.dataframe(
        ranked_campaigns,
        width="stretch",
        hide_index=True,
    )


with channel_tab:
    ranked_channels = channel_summary.sort_values(
        ["roi_pct", "revenue_inr"],
        ascending=False,
        na_position="last",
    )

    st.dataframe(
        ranked_channels,
        width="stretch",
        hide_index=True,
    )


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


# Excel report export
export_summary = pd.DataFrame(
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
            "value": datetime.now(timezone.utc).strftime(
                "%Y-%m-%d %H:%M UTC"
            ),
        },
        {
            "item": "Total revenue (INR)",
            "value": metrics["revenue_inr"],
        },
        {
            "item": "Total marketing spend (INR)",
            "value": metrics["spend_inr"],
        },
        {
            "item": "Total planned budget (INR)",
            "value": total_planned_budget,
        },
        {
            "item": "Remaining budget (INR)",
            "value": remaining_budget,
        },
        {
            "item": "Budget utilisation (%)",
            "value": overall_budget_utilisation,
        },
        {
            "item": "Total clicks",
            "value": metrics["clicks"],
        },
        {
            "item": "Total leads",
            "value": metrics["leads"],
        },
        {
            "item": "Total conversions",
            "value": metrics["conversions"],
        },
        {
            "item": "Click-through rate (%)",
            "value": metrics["ctr_pct"],
        },
        {
            "item": "Conversion rate (%)",
            "value": metrics["conversion_rate_pct"],
        },
        {
            "item": "Cost per click (INR)",
            "value": metrics["cpc_inr"],
        },
        {
            "item": "Cost per lead (INR)",
            "value": metrics["cpl_inr"],
        },
        {
            "item": "Return on ad spend",
            "value": metrics["roas"],
        },
        {
            "item": "ROI (%)",
            "value": metrics["roi_pct"],
        },
    ]
)
export_summary = add_data_source_to_summary(export_summary, source_metadata)

with TemporaryDirectory() as temporary_directory:

    export_path = (
        Path(temporary_directory) / "weekly_marketing_report.xlsx"
    )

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
