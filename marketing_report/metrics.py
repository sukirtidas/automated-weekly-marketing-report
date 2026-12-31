
"""Business metrics and weekly/campaign/channel aggregations."""

from datetime import timedelta

import pandas as pd

SUM_COLUMNS = [
    "impressions",
    "clicks",
    "leads",
    "conversions",
    "engagements",
    "spend_inr",
    "revenue_inr",
]

DERIVED_METRICS = [
    "ctr_pct",
    "conversion_rate_pct",
    "cpc_inr",
    "cpl_inr",
    "roas",
    "roi_pct",
]


def campaign_budget_analysis(data: pd.DataFrame) -> pd.DataFrame:
    """Summarise campaign budgets without treating missing budgets as zero."""
    if data.empty:
        return pd.DataFrame(
            columns=[
                "campaign_name",
                "planned_budget_inr",
                "actual_spend_inr",
                "remaining_budget_inr",
                "budget_utilisation_pct",
                "budget_status",
            ]
        )

    campaign_spend = (
        data.groupby(
            ["campaign_id", "campaign_name"],
            dropna=False,
            as_index=False,
        )
        .agg(actual_spend_inr=("spend_inr", "sum"))
    )

    if "budget_inr" not in data.columns:
        campaign_spend["planned_budget_inr"] = float("nan")
    else:
        campaign_budgets = (
            data.assign(
                planned_budget_inr=data["budget_inr"]
            )
            .groupby(
                ["campaign_id", "campaign_name"],
                dropna=False,
                as_index=False,
            )
            .agg(
                planned_budget_inr=("planned_budget_inr", "sum"),
                has_missing_budget=("planned_budget_inr", lambda values: values.isna().any()),
            )
        )
        campaign_budgets.loc[
            campaign_budgets["has_missing_budget"],
            "planned_budget_inr",
        ] = float("nan")
        campaign_budgets = campaign_budgets.drop(columns="has_missing_budget")
        campaign_spend = campaign_spend.merge(
            campaign_budgets,
            on=["campaign_id", "campaign_name"],
            how="left",
        )

    campaign_spend["actual_spend_inr"] = (
        campaign_spend["actual_spend_inr"]
        .fillna(0)
        .clip(lower=0)
    )
    campaign_spend["planned_budget_inr"] = campaign_spend[
        "planned_budget_inr"
    ].clip(lower=0)

    missing_budget = campaign_spend["planned_budget_inr"].isna()
    campaign_spend["remaining_budget_inr"] = float("nan")
    campaign_spend.loc[~missing_budget, "remaining_budget_inr"] = (
        campaign_spend.loc[~missing_budget, "planned_budget_inr"]
        - campaign_spend.loc[~missing_budget, "actual_spend_inr"]
    )

    campaign_spend["budget_utilisation_pct"] = float("nan")
    configured_budget = ~missing_budget & campaign_spend["planned_budget_inr"].ne(0)
    campaign_spend.loc[configured_budget, "budget_utilisation_pct"] = (
        campaign_spend.loc[configured_budget, "actual_spend_inr"]
        .div(campaign_spend.loc[configured_budget, "planned_budget_inr"])
        * 100
    )

    def status(row: pd.Series) -> str:
        planned = row["planned_budget_inr"]
        actual = row["actual_spend_inr"]

        if pd.isna(planned):
            return "No Budget Configured"
        if actual > planned:
            return "Budget Exceeded"
        if actual <= 0:
            return "Budget Not Utilised"
        return "Within Budget"

    campaign_spend["budget_status"] = campaign_spend.apply(status, axis=1)

    return campaign_spend[
        [
            "campaign_name",
            "planned_budget_inr",
            "actual_spend_inr",
            "remaining_budget_inr",
            "budget_utilisation_pct",
            "budget_status",
        ]
    ].sort_values(
        ["campaign_name", "planned_budget_inr"],
        na_position="last",
    ).reset_index(drop=True)


def add_derived_metrics(totals: pd.DataFrame) -> pd.DataFrame:
    """Add marketing performance metrics after aggregation."""
    result = totals.copy()

    # Click-through rate
    result["ctr_pct"] = (
        result["clicks"].div(
            result["impressions"].where(result["impressions"].ne(0))
        ) * 100
    )

    # Conversion rate
    result["conversion_rate_pct"] = (
        result["conversions"].div(
            result["clicks"].where(result["clicks"].ne(0))
        ) * 100
    )

    # Cost per click
    result["cpc_inr"] = (
        result["spend_inr"].div(
            result["clicks"].where(result["clicks"].ne(0))
        )
    )

    # Cost per lead
    result["cpl_inr"] = (
        result["spend_inr"].div(
            result["leads"].where(result["leads"].ne(0))
        )
    )

    # Return on ad spend
    result["roas"] = (
        result["revenue_inr"].div(
            result["spend_inr"].where(result["spend_inr"].ne(0))
        )
    )

    # Return on investment
    result["roi_pct"] = (
        (result["revenue_inr"] - result["spend_inr"])
        .div(result["spend_inr"].where(result["spend_inr"].ne(0)))
        * 100
    )

    return result


def calculate_metrics(data: pd.DataFrame) -> dict[str, float]:
    """Calculate totals and weighted rates for a group of source rows."""
    totals = {
        column: float(data[column].sum())
        for column in SUM_COLUMNS
    }

    metrics = add_derived_metrics(
        pd.DataFrame([totals])
    ).iloc[0].to_dict()

    return {
        key: float(value) if pd.notna(value) else float("nan")
        for key, value in metrics.items()
    }


def aggregate_by(data: pd.DataFrame, dimensions: list[str]) -> pd.DataFrame:
    """Sum raw measures by dimensions, then calculate rates and ROI."""
    totals = (
        data.groupby(dimensions, dropna=False, as_index=False)[SUM_COLUMNS]
        .sum()
    )

    return add_derived_metrics(totals)


def weekly_performance(data: pd.DataFrame) -> pd.DataFrame:
    """Summarise Monday-to-Sunday weeks, including weeks with partial data."""
    dated = data.copy()

    dated["week_start"] = (
        dated["date"]
        - pd.to_timedelta(dated["date"].dt.weekday, unit="D")
    )

    dated["week_end"] = dated["week_start"] + timedelta(days=6)

    return (
        aggregate_by(dated, ["week_start", "week_end"])
        .sort_values("week_start")
        .reset_index(drop=True)
    )


def completed_week_rows(
    weekly: pd.DataFrame,
    as_of: pd.Timestamp | None = None,
) -> pd.DataFrame:
    """Keep weeks ending before the current Monday; fall back if history is short."""
    if weekly.empty:
        return weekly.copy()

    today = pd.Timestamp(
        as_of if as_of is not None else pd.Timestamp.today()
    ).normalize()

    current_week_start = today - timedelta(days=today.weekday())
    last_completed_sunday = current_week_start - timedelta(days=1)

    complete = weekly.loc[
        weekly["week_end"] <= last_completed_sunday
    ]

    return complete if not complete.empty else weekly.tail(1).copy()


def full_week_rows(
    weekly: pd.DataFrame,
    period_start: pd.Timestamp,
    period_end: pd.Timestamp,
    data_start: pd.Timestamp,
    data_end: pd.Timestamp,
) -> pd.DataFrame:
    """Keep weeks cut by a narrowed filter out of selected reporting periods."""
    if weekly.empty:
        return weekly.copy()

    start = pd.Timestamp(period_start).normalize()
    end = pd.Timestamp(period_end).normalize()
    earliest = pd.Timestamp(data_start).normalize()
    latest = pd.Timestamp(data_end).normalize()

    keep = pd.Series(True, index=weekly.index)
    if start > earliest:
        keep &= weekly["week_start"] >= start
    if end < latest:
        keep &= weekly["week_end"] <= end

    return weekly.loc[keep].copy()


def latest_completed_week_pair(
    weekly: pd.DataFrame,
) -> tuple[pd.Series | None, pd.Series | None]:
    """Return the latest completed week and its previous week, when available."""
    if weekly.empty:
        return None, None

    ordered = weekly.sort_values("week_start").reset_index(drop=True)
    latest = ordered.iloc[-1]
    previous = ordered.iloc[-2] if len(ordered) > 1 else None
    return latest, previous


def week_over_week(weekly: pd.DataFrame) -> pd.DataFrame:
    """Add prior available week values and percentage changes."""
    result = (
        weekly.sort_values("week_start")
        .reset_index(drop=True)
        .copy()
    )

    measures = [
        "revenue_inr",
        "spend_inr",
        "clicks",
        "leads",
        "conversions",
        "ctr_pct",
        "conversion_rate_pct",
        "cpc_inr",
        "cpl_inr",
        "roas",
        "roi_pct",
    ]

    for column in measures:
        previous = result[column].shift(1)

        result[f"previous_{column}"] = previous

        result[f"{column}_change_pct"] = (
            (result[column] - previous)
            .div(previous.where(previous.ne(0)))
            * 100
        )

    return result


def compare_latest_weeks(weekly: pd.DataFrame) -> pd.DataFrame:
    """Compare the latest available week with the previous week."""
    measures = [
        "revenue_inr",
        "spend_inr",
        "clicks",
        "leads",
        "conversions",
        "ctr_pct",
        "conversion_rate_pct",
        "cpc_inr",
        "cpl_inr",
        "roas",
        "roi_pct",
    ]

    if weekly.empty:
        return pd.DataFrame(
            columns=[
                "metric",
                "current_week",
                "previous_week",
                "change",
                "change_pct",
            ]
        )

    current = weekly.iloc[-1]
    previous = weekly.iloc[-2] if len(weekly) > 1 else None

    rows = []

    for metric in measures:
        current_value = current[metric]

        previous_value = (
            previous[metric]
            if previous is not None
            else float("nan")
        )

        difference = (
            current_value - previous_value
            if pd.notna(previous_value)
            else float("nan")
        )

        percent_change = (
            difference / previous_value * 100
            if pd.notna(previous_value) and previous_value != 0
            else float("nan")
        )

        rows.append(
            {
                "metric": metric,
                "current_week": current_value,
                "previous_week": previous_value,
                "change": difference,
                "change_pct": percent_change,
            }
        )

    return pd.DataFrame(rows)