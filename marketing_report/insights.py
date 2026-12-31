"""Pure helpers for dashboard Smart Insights and suggestions."""

from typing import Any

import pandas as _pd


def select_distinct_extreme(
    frame: _pd.DataFrame,
    column: str,
    ascending: bool,
) -> _pd.Series | None:
    """Return an extreme only when at least two rows have distinct values."""
    if column not in frame.columns:
        return None
    valid = frame.loc[frame[column].notna()]
    if len(valid) < 2 or valid[column].nunique() < 2:
        return None
    ordered = valid.sort_values(
        [column, "revenue_inr" if "revenue_inr" in valid else column],
        ascending=[ascending, False],
        na_position="last",
    )
    return ordered.iloc[0]


def build_smart_insights(
    metrics: dict[str, float],
    campaign_summary: _pd.DataFrame,
    channel_summary: _pd.DataFrame,
) -> dict[str, Any]:
    """Build Smart Insights data without any Streamlit dependencies."""
    ctr_campaigns = campaign_summary.loc[
        campaign_summary["impressions"].gt(0)
        & campaign_summary["ctr_pct"].notna()
    ]
    roi_campaigns = campaign_summary.loc[campaign_summary["roi_pct"].notna()]
    roas_channels = channel_summary.loc[
        channel_summary["spend_inr"].gt(0)
        & channel_summary["roas"].notna()
    ] if not channel_summary.empty else channel_summary

    best_roi_campaign = select_distinct_extreme(
        roi_campaigns,
        "roi_pct",
        ascending=False,
    )
    roi_channels = (
        channel_summary.loc[channel_summary["roi_pct"].notna()]
        if not channel_summary.empty
        else channel_summary
    )
    best_roi_channel = select_distinct_extreme(
        roi_channels,
        "roi_pct",
        ascending=False,
    )
    ctr_leader = select_distinct_extreme(
        ctr_campaigns,
        "ctr_pct",
        ascending=False,
    )
    ctr_laggard = select_distinct_extreme(
        ctr_campaigns,
        "ctr_pct",
        ascending=True,
    )
    roas_leader = select_distinct_extreme(
        roas_channels,
        "roas",
        ascending=False,
    )

    highest_revenue_campaign = select_distinct_extreme(
        campaign_summary,
        "revenue_inr",
        ascending=False,
    )
    highest_spend_campaign = select_distinct_extreme(
        campaign_summary,
        "spend_inr",
        ascending=False,
    )

    suggestions: list[str] = []
    if (
        best_roi_campaign is not None
        and best_roi_campaign["roi_pct"] > 0
    ):
        suggestions.append(
            f"Prioritize **{best_roi_campaign['campaign_name']}** for testing "
            "and controlled scaling because it has the strongest campaign ROI "
            f"({best_roi_campaign['roi_pct']:.2f}%)."
        )

    scaling_campaign_name = (
        best_roi_campaign["campaign_name"]
        if best_roi_campaign is not None and best_roi_campaign["roi_pct"] > 0
        else None
    )
    if (
        ctr_laggard is not None
        and ctr_laggard["campaign_name"] != scaling_campaign_name
    ):
        suggestions.append(
            f"Review creative, audience, and placement for "
            f"**{ctr_laggard['campaign_name']}**, which has the lowest campaign "
            f"CTR ({ctr_laggard['ctr_pct']:.2f}%)."
        )

    if roas_leader is not None:
        suggestions.append(
            f"Audit spend in lower-performing channels and shift budget toward "
            f"**{roas_leader['channel']}** if its "
            f"{roas_leader['roas']:,.2f}x ROAS remains stable."
        )

    if highest_spend_campaign is not None:
        highest_spend_name = highest_spend_campaign["campaign_name"]
        scaling_campaign = highest_spend_name == scaling_campaign_name
        if not scaling_campaign:
            suggestions.append(
                f"Review **{highest_spend_name}**, the highest-spend campaign "
                f"(₹{highest_spend_campaign['spend_inr']:,.2f}), and require "
                "a clear revenue or conversion gain before increasing budget."
            )

    return {
        "best_roi_campaign": best_roi_campaign,
        "best_roi_channel": best_roi_channel,
        "ctr_leader": ctr_leader,
        "ctr_laggard": ctr_laggard,
        "roas_leader": roas_leader,
        "highest_revenue_campaign": highest_revenue_campaign,
        "highest_spend_campaign": highest_spend_campaign,
        "suggestions": suggestions,
    }


def negative_roi_campaign_warnings(
    campaign_summary: _pd.DataFrame,
) -> list[dict[str, Any]]:
    """Return display-ready warnings for every campaign with negative ROI."""
    if campaign_summary.empty or "roi_pct" not in campaign_summary.columns:
        return []

    negative = campaign_summary.loc[
        campaign_summary["roi_pct"].notna()
        & campaign_summary["roi_pct"].lt(0)
    ].copy()
    return [
        {
            "campaign_name": row["campaign_name"],
            "spend_inr": float(row["spend_inr"]),
            "revenue_inr": float(row["revenue_inr"]),
            "roi_pct": float(row["roi_pct"]),
        }
        for _, row in negative.sort_values("campaign_name").iterrows()
    ]
