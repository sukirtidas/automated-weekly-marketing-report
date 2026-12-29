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


def add_derived_metrics(totals: pd.DataFrame) -> pd.DataFrame:
    """Add rate metrics after aggregation so rates use the correct denominators."""
    result = totals.copy()
    result["conversion_rate_pct"] = (
        result["conversions"].div(result["clicks"].where(result["clicks"].ne(0))) * 100
    )
    result["roi_pct"] = (
        (result["revenue_inr"] - result["spend_inr"])
        .div(result["spend_inr"].where(result["spend_inr"].ne(0)))
        * 100
    )
    return result


def calculate_metrics(data: pd.DataFrame) -> dict[str, float]:
    """Calculate totals and weighted rates for a group of source rows."""
    totals = {column: float(data[column].sum()) for column in SUM_COLUMNS}
    metrics = add_derived_metrics(pd.DataFrame([totals])).iloc[0].to_dict()
    return {key: float(value) if pd.notna(value) else float("nan") for key, value in metrics.items()}


def aggregate_by(data: pd.DataFrame, dimensions: list[str]) -> pd.DataFrame:
    """Sum raw measures by one or more dimensions, then calculate rates/ROI."""
    totals = data.groupby(dimensions, dropna=False, as_index=False)[SUM_COLUMNS].sum()
    return add_derived_metrics(totals)


def weekly_performance(data: pd.DataFrame) -> pd.DataFrame:
    """Summarise Monday-to-Sunday weeks, including weeks with partial data."""
    dated = data.copy()
    dated["week_start"] = dated["date"] - pd.to_timedelta(dated["date"].dt.weekday, unit="D")
    dated["week_end"] = dated["week_start"] + timedelta(days=6)
    return aggregate_by(dated, ["week_start", "week_end"]).sort_values("week_start").reset_index(drop=True)


def completed_week_rows(weekly: pd.DataFrame, as_of: pd.Timestamp | None = None) -> pd.DataFrame:
    """Keep weeks ending before the current Monday; fall back if history is very short."""
    if weekly.empty:
        return weekly.copy()
    today = pd.Timestamp(as_of or pd.Timestamp.today()).normalize()
    current_week_start = today - timedelta(days=today.weekday())
    last_completed_sunday = current_week_start - timedelta(days=1)
    complete = weekly.loc[weekly["week_end"] <= last_completed_sunday]
    return complete if not complete.empty else weekly.tail(1).copy()


def week_over_week(weekly: pd.DataFrame) -> pd.DataFrame:
    """Add prior available week values and percent changes to the weekly table."""
    result = weekly.sort_values("week_start").reset_index(drop=True).copy()
    for column in ["revenue_inr", "spend_inr", "clicks", "leads", "conversions", "conversion_rate_pct", "roi_pct"]:
        previous = result[column].shift(1)
        result[f"previous_{column}"] = previous
        result[f"{column}_change_pct"] = (
            (result[column] - previous).div(previous.where(previous.ne(0))) * 100
        )
    return result


def compare_latest_weeks(weekly: pd.DataFrame) -> pd.DataFrame:
    """Return current and previous available week metrics and their changes."""
    measures = ["revenue_inr", "spend_inr", "clicks", "leads", "conversions", "conversion_rate_pct", "roi_pct"]
    current = weekly.iloc[-1]
    previous = weekly.iloc[-2] if len(weekly) > 1 else None
    rows = []
    for metric in measures:
        current_value = current[metric]
        previous_value = previous[metric] if previous is not None else float("nan")
        difference = current_value - previous_value if pd.notna(previous_value) else float("nan")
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
