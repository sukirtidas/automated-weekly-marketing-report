"""Small unit tests for the calculations used by the weekly report."""

import ast
from datetime import date, timedelta
from pathlib import Path
from types import ModuleType

import pandas as pd
from pytest import MonkeyPatch

from marketing_report.data import (
    clean_marketing_data,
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
    calculate_metrics,
    campaign_budget_analysis,
    completed_week_rows,
    full_week_rows,
    latest_completed_week_pair,
    weekly_performance,
)
from marketing_report.pipeline import load_report_source, run_pipeline
from marketing_report import pipeline


def _load_dashboard_get_data() -> object:
    dashboard_path = Path(__file__).resolve().parents[1] / "dashboard.py"
    tree = ast.parse(dashboard_path.read_text())
    function = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "get_data"
    )
    function.decorator_list = []

    module = ModuleType("dashboard_get_data")
    module.__dict__.update(
        {
            "pd": pd,
            "clean_marketing_data": clean_marketing_data,
            "load_marketing_data": load_marketing_data,
            "load_marketing_data_url": load_marketing_data_url,
        }
    )
    exec(compile(ast.Module(body=[function], type_ignores=[]), dashboard_path, "exec"), module.__dict__)
    return module.get_data


def _load_dashboard_reporting_week_pair() -> object:
    dashboard_path = Path(__file__).resolve().parents[1] / "dashboard.py"
    tree = ast.parse(dashboard_path.read_text())
    function = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "reporting_week_pair"
    )

    module = ModuleType("dashboard_reporting_week_pair")
    module.__dict__.update(
        {
            "pd": pd,
            "completed_week_rows": completed_week_rows,
            "latest_completed_week_pair": latest_completed_week_pair,
        }
    )
    exec(compile(ast.Module(body=[function], type_ignores=[]), dashboard_path, "exec"), module.__dict__)
    return module.reporting_week_pair


def _load_dashboard_functions(*names: str) -> dict[str, object]:
    dashboard_path = Path(__file__).resolve().parents[1] / "dashboard.py"
    tree = ast.parse(dashboard_path.read_text())
    functions = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in names
    ]
    module = ModuleType("dashboard_extracted_functions")
    module.__dict__.update(
        {
            "pd": pd,
            "format_percent": lambda value: f"{value:.2f}%",
            "format_currency": lambda value: f"₹{value:.2f}",
            "format_ratio": lambda value: f"{value:.2f}x",
        }
    )
    exec(
        compile(
            ast.Module(body=functions, type_ignores=[]),
            dashboard_path,
            "exec",
        ),
        module.__dict__,
    )
    return {name: getattr(module, name) for name in names}


def test_dashboard_delta_text_uses_ascii_minus_for_falls() -> None:
    functions = _load_dashboard_functions("delta_text")

    assert functions["delta_text"](100, 150) == "-50"
    assert functions["delta_text"](100, 150, currency=True) == "-₹50"
    assert "\u2212" not in functions["delta_text"](100, 150)


def test_completed_trend_rows_excludes_incomplete_ist_week() -> None:
    module = ModuleType("dashboard_completed_trends")
    module.__dict__.update(
        {
            "pd": pd,
            "INDIA_TIME_ZONE": pipeline.INDIA_TIME_ZONE,
            "timedelta": timedelta,
        }
    )
    tree = ast.parse(
        Path(__file__).resolve().parents[1].joinpath("dashboard.py").read_text()
    )
    function = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "completed_trend_rows"
    )
    exec(
        compile(ast.Module(body=[function], type_ignores=[]), "<dashboard>", "exec"),
        module.__dict__,
    )

    weekly = pd.DataFrame(
        {
            "week_start": [pd.Timestamp("2026-12-21"), pd.Timestamp("2026-12-28")],
            "week_end": [pd.Timestamp("2026-12-27"), pd.Timestamp("2027-01-03")],
        }
    )
    completed = module.completed_trend_rows(
        weekly,
        as_of=pd.Timestamp("2026-12-31 12:00", tz="Asia/Kolkata"),
    )

    assert completed["week_start"].tolist() == [pd.Timestamp("2026-12-21")]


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


def test_smart_insights_do_not_name_extremes_with_one_campaign() -> None:
    campaign = pd.DataFrame(
        [{
            "campaign_name": "Only",
            "roi_pct": 10.0,
            "impressions": 100,
            "ctr_pct": 5.0,
            "revenue_inr": 100,
            "spend_inr": 50,
        }]
    )
    channels = pd.DataFrame(
        [{"channel": "Email", "roi_pct": 10.0, "spend_inr": 50, "roas": 2.0}]
    )

    insights = build_smart_insights(
        {"roas": 2.0, "roi_pct": 10.0},
        campaign,
        channels,
    )

    assert insights["best_roi_campaign"] is None
    assert insights["best_roi_channel"] is None
    assert insights["ctr_leader"] is None
    assert insights["ctr_laggard"] is None
    assert insights["roas_leader"] is None
    assert insights["highest_revenue_campaign"] is None
    assert insights["highest_spend_campaign"] is None


def test_smart_insights_do_not_name_tied_extremes() -> None:
    campaigns = pd.DataFrame(
        [
            {
                "campaign_name": "A",
                "roi_pct": 10.0,
                "impressions": 100,
                "ctr_pct": 5.0,
                "revenue_inr": 100,
                "spend_inr": 50,
            },
            {
                "campaign_name": "B",
                "roi_pct": 10.0,
                "impressions": 100,
                "ctr_pct": 5.0,
                "revenue_inr": 100,
                "spend_inr": 50,
            },
        ]
    )
    channels = pd.DataFrame(
        [
            {"channel": "Email", "roi_pct": 10.0, "spend_inr": 50, "roas": 2.0},
            {"channel": "Search", "roi_pct": 10.0, "spend_inr": 50, "roas": 2.0},
        ]
    )

    insights = build_smart_insights(
        {"roas": 2.0, "roi_pct": 10.0},
        campaigns,
        channels,
    )

    assert insights["best_roi_campaign"] is None
    assert insights["best_roi_channel"] is None
    assert insights["ctr_leader"] is None
    assert insights["ctr_laggard"] is None
    assert insights["roas_leader"] is None
    assert insights["highest_revenue_campaign"] is None
    assert insights["highest_spend_campaign"] is None


def test_weekly_top_campaign_and_channel_require_distinct_comparison() -> None:
    campaigns = pd.DataFrame(
        [
            {"campaign_name": "A", "roi_pct": 10.0, "revenue_inr": 100},
            {"campaign_name": "B", "roi_pct": 10.0, "revenue_inr": 100},
        ]
    )
    channels = pd.DataFrame(
        [
            {"channel": "Email", "roi_pct": 10.0, "revenue_inr": 100},
            {"channel": "Search", "roi_pct": 10.0, "revenue_inr": 100},
        ]
    )

    assert select_distinct_extreme(campaigns, "roi_pct", False) is None
    assert select_distinct_extreme(channels, "roi_pct", False) is None


def test_smart_insights_do_not_scale_negative_roi_campaign() -> None:
    campaigns = pd.DataFrame(
        [
            {
                "campaign_name": "A",
                "roi_pct": -10.0,
                "impressions": 100,
                "ctr_pct": 5.0,
                "revenue_inr": 90,
                "spend_inr": 100,
            },
            {
                "campaign_name": "B",
                "roi_pct": -20.0,
                "impressions": 100,
                "ctr_pct": 4.0,
                "revenue_inr": 80,
                "spend_inr": 100,
            },
        ]
    )

    insights = build_smart_insights(
        {"roas": 0.85, "roi_pct": -15.0},
        campaigns,
        pd.DataFrame(),
    )

    assert not any("controlled scaling" in suggestion for suggestion in insights["suggestions"])


def test_smart_insights_do_not_conflict_scale_and_review_for_one_campaign() -> None:
    campaigns = pd.DataFrame(
        [
            {
                "campaign_name": "A",
                "roi_pct": 50.0,
                "impressions": 100,
                "ctr_pct": 2.0,
                "revenue_inr": 150,
                "spend_inr": 100,
            },
            {
                "campaign_name": "B",
                "roi_pct": 10.0,
                "impressions": 100,
                "ctr_pct": 5.0,
                "revenue_inr": 110,
                "spend_inr": 100,
            },
        ]
    )

    insights = build_smart_insights(
        {"roas": 1.3, "roi_pct": 30.0},
        campaigns,
        pd.DataFrame(),
    )
    suggestions = "\n".join(insights["suggestions"])

    assert "controlled scaling" in suggestions
    assert "Review creative" not in suggestions


def test_negative_roi_warnings_include_every_selected_campaign() -> None:
    campaigns = pd.DataFrame(
        [
            {
                "campaign_name": "A",
                "spend_inr": 100.0,
                "revenue_inr": 80.0,
                "roi_pct": -20.0,
            },
            {
                "campaign_name": "B",
                "spend_inr": 50.0,
                "revenue_inr": 75.0,
                "roi_pct": 50.0,
            },
            {
                "campaign_name": "C",
                "spend_inr": 200.0,
                "revenue_inr": 150.0,
                "roi_pct": -25.0,
            },
        ]
    )

    warnings = negative_roi_campaign_warnings(campaigns)

    assert [warning["campaign_name"] for warning in warnings] == ["A", "C"]
    assert warnings[0]["spend_inr"] == 100.0
    assert warnings[0]["revenue_inr"] == 80.0
    assert warnings[0]["roi_pct"] == -20.0


def test_negative_roi_warning_handles_one_selected_campaign() -> None:
    campaigns = pd.DataFrame(
        [{
            "campaign_name": "Only",
            "spend_inr": 100.0,
            "revenue_inr": 80.0,
            "roi_pct": -20.0,
        }]
    )

    warnings = negative_roi_campaign_warnings(campaigns)

    assert [warning["campaign_name"] for warning in warnings] == ["Only"]


def test_completed_weeks_excludes_current_week() -> None:
    data, _ = clean_marketing_data(_example_data())
    weeks = weekly_performance(data)
    completed = completed_week_rows(weeks, as_of=pd.Timestamp("2026-12-29"))
    assert completed["week_start"].tolist() == [pd.Timestamp("2026-12-21")]


def test_completed_week_rows_includes_week_ending_on_sunday() -> None:
    weeks = pd.DataFrame(
        {
            "week_start": [pd.Timestamp("2026-12-14")],
            "week_end": [pd.Timestamp("2026-12-20")],
        }
    )

    completed = completed_week_rows(weeks, as_of=pd.Timestamp("2026-12-27"))

    assert completed["week_start"].tolist() == [pd.Timestamp("2026-12-14")]


def test_completed_week_rows_excludes_new_week_on_monday() -> None:
    weeks = pd.DataFrame(
        {
            "week_start": [
                pd.Timestamp("2026-12-14"),
                pd.Timestamp("2026-12-21"),
            ],
            "week_end": [
                pd.Timestamp("2026-12-20"),
                pd.Timestamp("2026-12-27"),
            ],
        }
    )

    completed = completed_week_rows(weeks, as_of=pd.Timestamp("2026-12-21"))

    assert completed["week_start"].tolist() == [pd.Timestamp("2026-12-14")]


def test_completed_week_rows_excludes_current_week_on_tuesday() -> None:
    weeks = pd.DataFrame(
        {
            "week_start": [
                pd.Timestamp("2026-12-14"),
                pd.Timestamp("2026-12-21"),
            ],
            "week_end": [
                pd.Timestamp("2026-12-20"),
                pd.Timestamp("2026-12-27"),
            ],
        }
    )

    completed = completed_week_rows(weeks, as_of=pd.Timestamp("2026-12-22"))

    assert completed["week_start"].tolist() == [pd.Timestamp("2026-12-14")]


def test_completed_week_rows_returns_latest_available_week_without_history() -> None:
    weeks = pd.DataFrame(
        {
            "week_start": [pd.Timestamp("2026-12-21")],
            "week_end": [pd.Timestamp("2026-12-27")],
        }
    )

    completed = completed_week_rows(weeks, as_of=pd.Timestamp("2026-12-21"))

    assert completed["week_start"].tolist() == [pd.Timestamp("2026-12-21")]


def test_full_week_rows_excludes_weeks_cut_by_selected_dates() -> None:
    weekly = pd.DataFrame(
        {
            "week_start": [
                pd.Timestamp("2026-12-14"),
                pd.Timestamp("2026-12-21"),
                pd.Timestamp("2026-12-28"),
            ],
            "week_end": [
                pd.Timestamp("2026-12-20"),
                pd.Timestamp("2026-12-27"),
                pd.Timestamp("2027-01-03"),
            ],
        }
    )

    full = full_week_rows(
        weekly,
        pd.Timestamp("2026-12-21"),
        pd.Timestamp("2026-12-23"),
        pd.Timestamp("2026-12-14"),
        pd.Timestamp("2027-01-03"),
    )

    assert full.empty


def test_full_week_rows_keeps_only_weeks_fully_inside_selected_dates() -> None:
    weekly = pd.DataFrame(
        {
            "week_start": [
                pd.Timestamp("2026-12-14"),
                pd.Timestamp("2026-12-21"),
                pd.Timestamp("2026-12-28"),
            ],
            "week_end": [
                pd.Timestamp("2026-12-20"),
                pd.Timestamp("2026-12-27"),
                pd.Timestamp("2027-01-03"),
            ],
        }
    )

    full = full_week_rows(
        weekly,
        pd.Timestamp("2026-12-14"),
        pd.Timestamp("2026-12-27"),
        pd.Timestamp("2026-12-14"),
        pd.Timestamp("2027-01-03"),
    )

    assert full["week_start"].tolist() == [
        pd.Timestamp("2026-12-14"),
        pd.Timestamp("2026-12-21"),
    ]


def test_full_week_rows_keeps_week_at_untouched_dataset_end() -> None:
    weekly = pd.DataFrame(
        {
            "week_start": [pd.Timestamp("2026-12-21")],
            "week_end": [pd.Timestamp("2026-12-27")],
        }
    )

    full = full_week_rows(
        weekly,
        pd.Timestamp("2026-12-21"),
        pd.Timestamp("2026-12-26"),
        pd.Timestamp("2026-12-21"),
        pd.Timestamp("2026-12-26"),
    )
    completed = completed_week_rows(full, as_of=pd.Timestamp("2026-12-31"))

    assert full["week_start"].tolist() == [pd.Timestamp("2026-12-21")]
    assert completed["week_start"].tolist() == [pd.Timestamp("2026-12-21")]


def test_dashboard_weekly_summary_handles_no_full_week_without_stopping() -> None:
    dashboard_path = Path(__file__).resolve().parents[1] / "dashboard.py"
    tree = ast.parse(dashboard_path.read_text())
    function = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "render_weekly_performance_summary"
    )

    messages: list[str] = []

    class FakeStreamlit:
        def divider(self) -> None:
            pass

        def subheader(self, text: str) -> None:
            pass

        def info(self, text: str) -> None:
            messages.append(text)

        def stop(self) -> None:
            raise AssertionError("Dashboard should continue when no full week remains.")

    module = ModuleType("dashboard_weekly_summary")
    module.__dict__.update(
        {
            "pd": pd,
            "INDIA_TIME_ZONE": pipeline.INDIA_TIME_ZONE,
            "st": FakeStreamlit(),
            "reporting_week_pair": lambda weekly, as_of=None: (None, None),
        }
    )
    exec(
        compile(ast.Module(body=[function], type_ignores=[]), dashboard_path, "exec"),
        module.__dict__,
    )

    module.render_weekly_performance_summary(
        pd.DataFrame(),
        pd.DataFrame(),
        pd.DataFrame(),
    )

    assert messages == ["No full week is available in the selected date range."]


def test_latest_completed_week_pair_handles_empty_and_single_week() -> None:
    assert latest_completed_week_pair(pd.DataFrame()) == (None, None)

    weekly = pd.DataFrame(
        {
            "week_start": [pd.Timestamp("2026-12-21")],
            "week_end": [pd.Timestamp("2026-12-27")],
        }
    )
    latest, previous = latest_completed_week_pair(weekly)

    assert latest["week_start"] == pd.Timestamp("2026-12-21")
    assert previous is None


def test_dashboard_reporting_week_pair_uses_completed_weeks() -> None:
    reporting_week_pair = _load_dashboard_reporting_week_pair()
    weekly = pd.DataFrame(
        {
            "week_start": [
                pd.Timestamp("2026-12-14"),
                pd.Timestamp("2026-12-21"),
                pd.Timestamp("2026-12-28"),
            ],
            "week_end": [
                pd.Timestamp("2026-12-20"),
                pd.Timestamp("2026-12-27"),
                pd.Timestamp("2027-01-03"),
            ],
        }
    )

    latest, previous = reporting_week_pair(
        weekly,
        as_of=pd.Timestamp("2026-12-28"),
    )

    assert latest["week_start"] == pd.Timestamp("2026-12-21")
    assert previous["week_start"] == pd.Timestamp("2026-12-14")


def test_dashboard_extracted_date_and_filter_helpers() -> None:
    functions = _load_dashboard_functions(
        "normalize_date_range",
        "filter_dashboard_data",
    )
    normalize = functions["normalize_date_range"]
    filter_data = functions["filter_dashboard_data"]

    start, end = normalize(
        (pd.Timestamp("2026-12-21").date(), pd.Timestamp("2026-12-27").date()),
        pd.Timestamp("2026-12-21").date(),
        pd.Timestamp("2026-12-27").date(),
    )
    data = clean_marketing_data(_example_data())[0]
    filtered = filter_data(
        data,
        start,
        end,
        ["Email"],
        ["Email"],
        ["Email"],
    )

    assert start == pd.Timestamp("2026-12-21")
    assert end == pd.Timestamp("2026-12-27")
    assert filtered["campaign_id"].tolist() == ["CMP1", "CMP1"]


def test_dashboard_extracted_budget_totals() -> None:
    budget_totals = _load_dashboard_functions("budget_totals")["budget_totals"]
    budget = pd.DataFrame(
        {
            "actual_spend_inr": [50.0, 25.0],
            "planned_budget_inr": [100.0, float("nan")],
        }
    )

    totals = budget_totals(budget)

    assert totals == (75.0, 100.0, 50.0, 50.0)


def test_dashboard_loads_google_sheets_and_returns_source_metadata(
    monkeypatch: MonkeyPatch,
) -> None:
    get_data = _load_dashboard_get_data()
    source = "https://example.test/export.csv"
    raw = _example_data()
    captured: dict[str, object] = {}

    def fake_read_csv(url: str, **kwargs: object) -> pd.DataFrame:
        captured["url"] = url
        captured["kwargs"] = kwargs
        return raw

    monkeypatch.setattr("marketing_report.data.pd.read_csv", fake_read_csv)

    data, metadata = get_data(source, use_google_sheets=True)

    assert captured == {
        "url": source,
        "kwargs": {"thousands": ","},
    }
    assert data["campaign_id"].tolist() == raw["campaign_id"].tolist()
    assert metadata == {
        "name": "Google Sheets (Live Data)",
        "location": source,
    }


def test_dashboard_loads_local_csv_and_returns_source_metadata(
    tmp_path: object,
) -> None:
    get_data = _load_dashboard_get_data()
    local_path = tmp_path / "local_marketing.csv"
    _example_data().to_csv(local_path, index=False)

    data, metadata = get_data(str(local_path), use_google_sheets=False)

    assert data["campaign_id"].tolist() == ["CMP1", "CMP1", "CMP1"]
    assert metadata == {
        "name": "Local CSV (Backup Data)",
        "location": str(local_path),
    }


def test_dashboard_google_sheets_loading_rejects_empty_data(
    monkeypatch: MonkeyPatch,
) -> None:
    get_data = _load_dashboard_get_data()

    monkeypatch.setattr("marketing_report.data.pd.read_csv", lambda *args, **kwargs: pd.DataFrame())

    try:
        get_data("https://example.test/export.csv", use_google_sheets=True)
    except ValueError as error:
        assert "no campaign records" in str(error)
    else:
        raise AssertionError("Empty Google Sheets data should raise ValueError.")


def test_dashboard_google_sheets_loading_rejects_invalid_data(
    monkeypatch: MonkeyPatch,
) -> None:
    get_data = _load_dashboard_get_data()
    invalid = pd.DataFrame({"date": ["2026-12-21"]})

    monkeypatch.setattr("marketing_report.data.pd.read_csv", lambda *args, **kwargs: invalid)

    try:
        get_data("https://example.test/export.csv", use_google_sheets=True)
    except ValueError as error:
        assert "missing required columns" in str(error)
    else:
        raise AssertionError("Invalid Google Sheets data should raise ValueError.")


def test_dashboard_local_loading_rejects_empty_data(
    tmp_path: object,
) -> None:
    get_data = _load_dashboard_get_data()
    local_path = tmp_path / "empty.csv"
    local_path.write_text("")

    try:
        get_data(str(local_path), use_google_sheets=False)
    except pd.errors.EmptyDataError:
        pass
    else:
        raise AssertionError("Empty local CSV should raise an empty-data error.")


def test_cleaning_normalizes_headers_and_reports_removed_or_fixed_values() -> None:
    raw = _example_data().iloc[:2].copy()
    raw.columns = [f"{column} " for column in raw.columns]
    raw.loc[raw.index[0], "date "] = "2026-99-99"
    raw["clicks "] = raw["clicks "].astype("object")
    raw.loc[raw.index[1], "clicks "] = "not-a-number"

    cleaned, quality = clean_marketing_data(raw)

    assert cleaned.empty
    assert quality["invalid_date_rows"] == 1
    assert quality["rows_removed_for_invalid_date_or_key"] == 1
    assert quality["invalid_required_numeric_rows_excluded"] == 1
    assert quality["invalid_optional_numeric_values_treated_as_missing"] == 0


def test_cleaning_strips_currency_formatting_and_excludes_bad_required_numbers() -> None:
    raw = _example_data()
    raw["spend_inr"] = ["₹1,000", "abc", "100"]
    raw["revenue_inr"] = ["2,000", "100", "-1"]

    cleaned, quality = clean_marketing_data(raw)

    assert cleaned["spend_inr"].tolist() == [1000]
    assert cleaned["revenue_inr"].tolist() == [2000]
    assert quality["invalid_required_numeric_rows_excluded"] == 2


def test_cleaning_treats_unreadable_and_negative_budget_as_missing() -> None:
    raw = _example_data()
    raw["budget_inr"] = ["₹1,000", "abc", "-50"]

    cleaned, quality = clean_marketing_data(raw)

    assert cleaned["budget_inr"].iloc[0] == 1000
    assert cleaned["budget_inr"].iloc[1:].isna().all()
    assert quality["invalid_optional_numeric_values_treated_as_missing"] == 2


def test_cleaning_counts_a_row_once_for_multiple_numeric_errors() -> None:
    raw = _example_data()
    raw["spend_inr"] = ["abc", "100", "100"]
    raw["revenue_inr"] = ["-1", "100", "100"]
    raw["clicks"] = ["bad", "10", "10"]

    cleaned, quality = clean_marketing_data(raw)

    assert len(cleaned) == 2
    assert quality["invalid_required_numeric_rows_excluded"] == 1


def test_cleaning_accepts_iso_and_dmy_dates_with_explicit_formats() -> None:
    raw = _example_data()
    raw["date"] = ["2026-12-05", "05/12/2026", "2026-12-07"]
    raw["campaign_id"] = ["CMP1", "CMP2", "CMP3"]

    cleaned, quality = clean_marketing_data(raw)

    assert cleaned["date"].tolist() == [
        pd.Timestamp("2026-12-05"),
        pd.Timestamp("2026-12-05"),
        pd.Timestamp("2026-12-07"),
    ]
    assert quality["invalid_date_rows"] == 0
    assert quality["rows_removed_for_invalid_date_or_key"] == 0


def test_cleaning_counts_unsupported_or_invalid_dates() -> None:
    raw = _example_data()
    raw["date"] = ["2026-12-05", "05/12/2026", "2026/12/07"]
    raw["campaign_id"] = ["CMP1", "CMP2", "CMP3"]

    cleaned, quality = clean_marketing_data(raw)

    assert cleaned["date"].tolist() == [
        pd.Timestamp("2026-12-05"),
        pd.Timestamp("2026-12-05"),
    ]
    assert quality["invalid_date_rows"] == 1
    assert quality["rows_removed_for_invalid_date_or_key"] == 1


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
    assert quality["invalid_optional_numeric_values_treated_as_missing"] == 0


def test_campaign_budget_analysis_sums_daily_budgets() -> None:
    data = _example_data()
    data["budget_inr"] = [100.0, 100.0, 100.0]

    budget = campaign_budget_analysis(data)

    assert len(budget) == 1
    assert budget.iloc[0]["planned_budget_inr"] == 300
    assert budget.iloc[0]["actual_spend_inr"] == 150
    assert budget.iloc[0]["remaining_budget_inr"] == 150
    assert budget.iloc[0]["budget_utilisation_pct"] == 50
    assert budget.iloc[0]["budget_status"] == "Within Budget"


def test_campaign_budget_analysis_marks_all_missing_budgets_unavailable() -> None:
    data = _example_data()

    budget = campaign_budget_analysis(data)

    assert len(budget) == 1
    assert pd.isna(budget.iloc[0]["planned_budget_inr"])
    assert pd.isna(budget.iloc[0]["remaining_budget_inr"])
    assert pd.isna(budget.iloc[0]["budget_utilisation_pct"])
    assert budget.iloc[0]["budget_status"] == "No Budget Configured"
    assert budget.iloc[0]["actual_spend_inr"] == 150


def test_campaign_budget_analysis_marks_campaign_with_any_missing_budget() -> None:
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
    assert configured["planned_budget_inr"] == 300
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
    assert budget.iloc[0]["remaining_budget_inr"] == 300
    assert budget.iloc[0]["budget_utilisation_pct"] == 0
    assert budget.iloc[0]["budget_status"] == "Budget Not Utilised"


def test_campaign_budget_analysis_uses_valid_budget_across_multiple_weeks() -> None:
    data = _example_data()
    data["budget_inr"] = [100.0, 120.0, 120.0]

    budget = campaign_budget_analysis(data)

    assert budget.iloc[0]["planned_budget_inr"] == 340
    assert budget.iloc[0]["actual_spend_inr"] == 150
    assert budget.iloc[0]["remaining_budget_inr"] == 190
    assert budget.iloc[0]["budget_utilisation_pct"] == 44.11764705882353
    assert budget.iloc[0]["budget_status"] == "Within Budget"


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


def test_pipeline_strict_mode_accepts_google_sheets_with_current_week(
    monkeypatch: MonkeyPatch,
) -> None:
    source_data = clean_marketing_data(_example_data())[0]
    source_data["date"] = pd.to_datetime(
        ["2026-12-21", "2026-12-22", "2026-12-27"]
    )
    monkeypatch.setenv("REQUIRE_GOOGLE_SHEETS", "true")
    monkeypatch.setenv("GOOGLE_SHEET_CSV_URL", "https://example.test/export.csv")
    monkeypatch.setattr(
        "marketing_report.pipeline.load_marketing_data_url",
        lambda url: (source_data, {}),
    )
    monkeypatch.setattr(
        pipeline,
        "_today_in_india",
        lambda: date(2026, 12, 31),
    )

    loaded, _ = load_report_source()

    assert loaded["date"].min() == pd.Timestamp("2026-12-21")


def test_pipeline_strict_mode_rejects_stale_google_sheets(
    monkeypatch: MonkeyPatch,
) -> None:
    source_data = clean_marketing_data(_example_data())[0]
    source_data["date"] = pd.to_datetime(
        ["2026-12-14", "2026-12-15", "2026-12-20"]
    )
    monkeypatch.setenv("REQUIRE_GOOGLE_SHEETS", "true")
    monkeypatch.setenv("GOOGLE_SHEET_CSV_URL", "https://example.test/export.csv")
    monkeypatch.setattr(
        "marketing_report.pipeline.load_marketing_data_url",
        lambda url: (source_data, {}),
    )
    monkeypatch.setattr(
        pipeline,
        "_today_in_india",
        lambda: date(2026, 12, 31),
    )

    try:
        load_report_source()
    except RuntimeError as error:
        assert "last completed reporting week (2026-12-21 to 2026-12-27)" in str(error)
        assert "Asia/Kolkata" in str(error)
    else:
        raise AssertionError("Strict mode should reject stale Google Sheets data.")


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


def test_excel_report_saves_formula_like_text_as_plain_text(tmp_path: object) -> None:
    from openpyxl import load_workbook

    output_path = tmp_path / "plain-text.xlsx"
    write_excel_report(
        output_path,
        pd.DataFrame([{"item": "=1+1", "value": "=1+1"}]),
        pd.DataFrame(),
        pd.DataFrame(),
        pd.DataFrame([{"campaign_name": "=1+1"}]),
        pd.DataFrame(),
        pd.DataFrame([{"campaign_name": "=1+1", "date": pd.Timestamp("2026-12-05")}]),
        {},
    )

    workbook = load_workbook(output_path)
    formula_like_cells = [
        workbook["Summary"]["A2"],
        workbook["Summary"]["B2"],
        workbook["Campaigns"]["A2"],
        workbook["Cleaned Data"]["A2"],
    ]

    assert all(cell.value == "=1+1" for cell in formula_like_cells)
    assert all(cell.data_type == "s" for cell in formula_like_cells)
    assert workbook["Cleaned Data"]["B2"].value == pd.Timestamp("2026-12-05")
    workbook.close()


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


def test_complete_daily_budgets_are_kept_for_every_campaign() -> None:
    from marketing_report.data import load_marketing_data

    data, _ = load_marketing_data("weekly_marketing_campaign_dataset.csv")
    result = campaign_budget_analysis(data)

    assert data["budget_inr"].dtype == "float64"
    assert result["planned_budget_inr"].notna().all()
