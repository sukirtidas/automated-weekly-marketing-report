# Automated Weekly Marketing Report

[![Python](https://img.shields.io/badge/Python-3.11-blue?logo=python&logoColor=white)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-Dashboard-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-Automation-2088FF?logo=github-actions&logoColor=white)](https://github.com/features/actions)
[![License](https://img.shields.io/badge/License-Not_Specified-lightgrey)](#)

An end-to-end Python project for cleaning marketing campaign data, analysing weekly performance, visualising results, and producing formatted Excel reports. It combines an interactive Streamlit dashboard with a scheduled GitHub Actions reporting pipeline.

**Live dashboard:** [automated-marketing-report.streamlit.app](https://automated-marketing-report.streamlit.app/)

**Repository:** [github.com/sukirtidas/automated-weekly-marketing-report](https://github.com/sukirtidas/automated-weekly-marketing-report)

> This repository uses demonstration campaign data. It does not represent real business performance or a live advertising account.

## Project overview

Automated Weekly Marketing Report turns campaign-level marketing records into a reusable reporting workflow. The project:

- Cleans and validates source data.
- Calculates marketing performance metrics and weekly summaries.
- Provides interactive campaign, channel, and date filtering.
- Highlights budget utilisation at campaign level.
- Generates formatted Excel workbooks for reporting and sharing.
- Runs automatically every Monday through GitHub Actions.

The dashboard and the Excel pipeline use the same core cleaning and calculation modules, keeping metric definitions consistent across both outputs.

## What I Found

> These findings come from synthetic demonstration data and are not real business results.

- **Campaign loss:** Summer Product Launch generated **₹70,920.46** in revenue on **₹153,526.77** of spend, a **₹82,606.31 loss** and **-53.81% ROI** in the synthetic dataset. The practical action is to test a controlled landing-page, audience, or creative experiment before increasing spend, without assuming the data identifies the cause.
- **Revenue and ROI leader:** Weekly Newsletter generated **₹1,053,963.35** in revenue and achieved **1,875.61% ROI**. This indicates that the campaign produced strong modeled returns relative to spend. A practical next step would be to test controlled scaling while monitoring conversion quality and spend efficiency.
- **Channel performance:** Email achieved **19.76x ROAS**, compared with an overall ROAS of **3.40x**. Email was therefore substantially more efficient in the synthetic dataset. The practical action is to prioritize well-performing Email audiences and creatives, while retaining a monitoring buffer for diminishing returns.
- **CTR performance:** Weekly Newsletter had the highest campaign CTR at **8.04%**, while Summer Product Launch had the lowest at **3.49%**. This suggests stronger audience engagement for Weekly Newsletter and weaker engagement for Summer Product Launch. The practical action is to reuse the higher-performing campaign's targeting and creative patterns, and revise the lower-performing campaign's creative, audience, or placement.

## Dashboard Preview

![Dashboard overview showing Key Performance Indicators and Budget Utilisation](dashboard-overview.png)

*Key Performance Indicators and Budget Utilisation*

![Smart insights showing the Weekly Performance Summary](smart-insights.png)

*Weekly Performance Summary and Smart Insights*

![Performance comparisons showing Campaign and Channel Comparisons](performance-comparisons.png)

*Campaign and Channel Comparisons*

![Detailed performance data](detailed-performance-data.png)

*Detailed Performance Data*

## Key features

- Google Sheets live CSV integration.
- Local CSV fallback for offline or unconfigured environments.
- Interactive Streamlit dashboard with Plotly charts.
- Date range, campaign type, marketing channel, and campaign filters.
- Ten primary KPI cards plus conversion-rate reporting.
- Weekly performance comparisons and Monday-to-Sunday summaries.
- Campaign and channel rankings.
- Smart Insights with leaders, observations, warnings, and actionable suggestions.
- Campaign-level budget utilisation analysis.
- Budget planned-versus-actual spend chart.
- Formatted Excel downloads and GitHub Actions artifacts.
- Automated tests for cleaning and calculation behavior.

## Technologies used

| Technology | Purpose |
| --- | --- |
| Python 3.11 | Core programming language |
| Pandas | CSV loading, cleaning, aggregation, and analysis |
| Streamlit | Interactive web dashboard |
| Plotly Express | Interactive charts |
| OpenPyXL | Formatted Excel workbook generation |
| Pytest | Automated tests |
| GitHub Actions | Scheduled report generation and artifact upload |

## Project architecture

```text
automated-weekly-marketing-report/
├── .github/
│   └── workflows/
│       └── weekly-report.yml    # Scheduled and manual report workflow
├── marketing_report/
│   ├── data.py                  # CSV loading, validation, and cleaning
│   ├── excel_report.py          # Excel workbook creation and styling
│   ├── metrics.py               # KPI, ranking, weekly, and budget calculations
│   └── pipeline.py              # End-to-end report orchestration
├── reports/                     # Generated dated and latest reports
├── tests/
│   └── test_metrics.py          # Calculation and integration-focused tests
├── dashboard.py                 # Streamlit dashboard
├── main.py                      # Command-line report entry point
├── requirements.txt             # Python dependencies
└── weekly_marketing_campaign_dataset.csv
```

### Architecture diagram

```mermaid
flowchart TD
    GS["Google Sheets CSV export"] -->|"GOOGLE_SHEET_CSV_URL"| DSL["marketing_report/data.py<br/>load_marketing_data_url()"]
    LOCAL["weekly_marketing_campaign_dataset.csv"] -->|"Local CSV fallback"| DL["marketing_report/data.py<br/>load_marketing_data()"]

    DSL --> CLEAN["marketing_report/data.py<br/>clean_marketing_data()<br/>Validate columns, dates and numeric values"]
    DL --> CLEAN
    CLEAN --> DASHDATA["dashboard.py<br/>Load and cache cleaned data"]
    CLEAN --> PIPE["marketing_report/pipeline.py<br/>run_pipeline()"]

    DASHDATA --> FILTER["dashboard.py<br/>Sidebar filters<br/>Date, campaign type, channel and campaign"]
    FILTER --> METRICS["marketing_report/metrics.py<br/>calculate_metrics()<br/>aggregate_by()"]
    METRICS --> KPIS["dashboard.py<br/>10 KPI cards and conversion rate"]
    METRICS --> WEEKLY["marketing_report/metrics.py<br/>weekly_performance()<br/>compare_latest_weeks()"]
    METRICS --> COMPARISONS["dashboard.py<br/>Campaign and channel comparisons"]
    WEEKLY --> DASHOUT["dashboard.py<br/>Weekly trends and Smart Insights"]
    FILTER --> BUDGET["marketing_report/metrics.py<br/>campaign_budget_analysis()"]
    BUDGET --> BUDGETOUT["dashboard.py<br/>Budget KPIs, campaign table and chart"]
    COMPARISONS --> DASHOUT
    KPIS --> DASHOUT
    BUDGETOUT --> DASHOUT
    DASHOUT --> STREAMLIT["Streamlit dashboard<br/>dashboard.py"]
    STREAMLIT --> DOWNLOAD["Filtered Excel report download"]

    PIPE --> REPORTMETRICS["marketing_report/metrics.py<br/>calculate_metrics(), aggregate_by()<br/>weekly_performance(), compare_latest_weeks()"]
    REPORTMETRICS --> REPORTBUDGET["marketing_report/metrics.py<br/>campaign_budget_analysis()"]
    REPORTMETRICS --> EXCEL["marketing_report/excel_report.py<br/>write_excel_report()"]
    REPORTBUDGET --> EXCEL
    EXCEL --> REPORTFILES["reports/<br/>dated weekly report and latest_weekly_marketing_report.xlsx"]

    SCHEDULE["GitHub Actions<br/>.github/workflows/weekly-report.yml<br/>Monday 03:30 UTC / 09:00 AM IST"] -->|"workflow run"| MAIN["main.py<br/>report entry point"]
    MAIN --> PIPE
    SCHEDULE -->|"workflow_dispatch"| MAIN
    REPORTFILES --> UPLOAD["GitHub Actions artifact<br/>weekly-marketing-report-<run number>"]
    UPLOAD --> ARTIFACT["Downloadable Excel report artifact"]
```

## Dashboard features

The Streamlit dashboard supports source selection and interactive filtering by:

- Reporting date range
- Campaign type
- Marketing channel
- Campaign name

The dashboard includes:

- Key performance indicators
- Budget utilisation analysis
- Weekly performance summary
- Smart Insights
- Weekly revenue and conversion trends
- Revenue comparisons by campaign and marketing channel
- Campaign, channel, weekly, and source-record tables
- Filtered Excel report download

### KPI cards

The dashboard displays:

1. Total revenue
2. Marketing spend
3. Clicks
4. Leads
5. Conversions
6. ROI
7. CTR
8. CPC
9. CPL
10. ROAS

It also reports conversion rate alongside the KPI section.

### Metric definitions

- **CTR** = clicks ÷ impressions × 100
- **Conversion rate** = conversions ÷ clicks × 100
- **CPC** = marketing spend ÷ clicks
- **CPL** = marketing spend ÷ leads
- **ROAS** = revenue ÷ marketing spend
- **ROI** = (revenue − marketing spend) ÷ marketing spend × 100

Undefined rates are displayed as unavailable when a denominator is zero.

### Smart Insights

Smart Insights identifies:

- The campaign with the strongest ROI
- The channel with the strongest ROI
- The highest-revenue campaign
- The highest-spend campaign
- Highest and lowest campaign CTR
- Strongest channel ROAS
- Negative overall ROI warnings
- Actionable optimization suggestions

## Budget Utilisation Analysis

When `budget_inr` is available, the dashboard treats it as a **synthetic daily planned budget** and calculates budget metrics at campaign level.

### Budget KPIs

- Total planned budget
- Actual marketing spend
- Remaining budget
- Budget utilisation percentage

The formulas are:

- **Remaining budget** = planned budget − actual spend
- **Budget utilisation** = (actual spend ÷ planned budget) × 100

Campaign-level outputs include:

- Campaign name
- Planned budget
- Actual spend
- Remaining budget
- Budget utilisation percentage
- Budget status

Supported statuses are:

- **No Budget Configured**
- **Within Budget**
- **Budget Exceeded**
- **Budget Not Utilised**

The campaign table is accompanied by a grouped chart comparing planned budget and actual spend. Daily budget values are summed across the selected rows for each campaign, making the planned budget a period total. If any selected row for a campaign has a blank budget, that campaign is reported as "No Budget Configured."

Missing budgets remain unavailable and are reported as "No Budget Configured"; they are not treated as zero. A genuinely configured zero budget remains distinguishable from a missing budget. Planned budget, remaining budget, utilisation, and overall budget totals are only calculated from campaigns with valid budget values. The local CSV remains usable when it does not contain `budget_inr`.

## Google Sheets integration and local fallback

The dashboard can read campaign data from the configured Google Sheets CSV export. The reporting pipeline uses the `GOOGLE_SHEET_CSV_URL` environment variable. The Google Sheet receives new synthetic rows every Monday through Google Apps Script. Live dashboard totals will therefore differ from the 'What I Found' figures, which use the fixed CSV (July–December 2026).

For a Google Sheets CSV export, configure:

```text
GOOGLE_SHEET_CSV_URL=https://docs.google.com/spreadsheets/d/1X5ZfE8WmxT0M_mSdPrNg-0E_BX12wCbrtzKa90GMCzk/export?format=csv
```

The pipeline applies the following source behavior:

1. An explicit `--input` file takes priority.
2. Otherwise, it uses `GOOGLE_SHEET_CSV_URL` when configured.
3. If the Google Sheets request or data processing fails, it falls back to `weekly_marketing_campaign_dataset.csv`.
4. If neither source produces valid data, report generation fails rather than creating a misleading report.

Numeric fields, including comma-formatted values such as `10,000`, are converted to numeric types before analysis.

## Excel report contents

The pipeline writes a dated workbook and refreshes `reports/latest_weekly_marketing_report.xlsx`.

The Excel workbook contains:

| Sheet | Contents |
| --- | --- |
| Summary | Reporting period, generation time, and key totals |
| Week Comparison | Current-versus-previous week metrics |
| Weekly Trend | Monday-to-Sunday performance |
| Campaigns | Campaign ranking and performance metrics |
| Channels | Channel ranking and performance metrics |
| Budget Utilisation | Campaign budget, spend, remaining budget, utilisation, and status |
| Data Quality | Cleaning counts and validation summary |
| Cleaned Data | Validated source records used for the report |

Workbook sheets include formatted headers, filters, frozen panes, and appropriate INR and percentage number formats.

## Installation and setup

### Prerequisites

- Python 3.11 or newer
- `pip`
- Git

### Clone the repository

```bash
git clone https://github.com/sukirtidas/automated-weekly-marketing-report.git
cd automated-weekly-marketing-report
```

### Create a virtual environment

Linux or macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Windows PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### Install dependencies

```bash
python -m pip install -r requirements.txt
```

### Configure Google Sheets

Set `GOOGLE_SHEET_CSV_URL` only if live Google Sheets loading is required:

Linux or macOS:

```bash
export GOOGLE_SHEET_CSV_URL="https://docs.google.com/spreadsheets/d/1X5ZfE8WmxT0M_mSdPrNg-0E_BX12wCbrtzKa90GMCzk/export?format=csv"
```

Windows PowerShell:

```powershell
$env:GOOGLE_SHEET_CSV_URL="https://docs.google.com/spreadsheets/d/1X5ZfE8WmxT0M_mSdPrNg-0E_BX12wCbrtzKa90GMCzk/export?format=csv"
```

If the variable is not set, the reporting pipeline uses the local demonstration CSV.

## Run the dashboard locally

From the project root:

```bash
python -m streamlit run dashboard.py
```

Streamlit will print a local URL, normally `http://localhost:8501`. Use the sidebar to select Google Sheets or the local CSV backup and apply dashboard filters.

## Generate reports locally

Using the configured Google Sheets URL or local fallback:

```bash
python main.py
```

Using a specific local CSV:

```bash
python main.py --input path/to/campaign-data.csv
```

Using a custom output directory:

```bash
python main.py --output-dir reports
```

## Run tests

```bash
python -m pytest -q
```

## GitHub Actions automation

The existing workflow at [`.github/workflows/weekly-report.yml`](.github/workflows/weekly-report.yml):

- Runs every Monday at **03:30 UTC**, corresponding to **09:00 AM IST**.
- Supports manual runs through `workflow_dispatch`.
- Sets up Python 3.11 and installs project dependencies.
- Runs the pytest suite.
- Passes `GOOGLE_SHEET_CSV_URL` from GitHub repository variables.
- Uses the local CSV if the variable is absent or Google Sheets loading fails.
- Generates dated and latest Excel workbooks.
- Uploads reports as GitHub Actions artifacts.
- Saves generated workbooks back to `reports/` when changes are produced.

GitHub Actions cron schedules are requested times and may begin slightly later during periods of high platform load.

### Required GitHub repository configuration

To use the live Google Sheet in automation:

1. Open **Settings → Secrets and variables → Actions → Variables**.
2. Create a repository variable named `GOOGLE_SHEET_CSV_URL`.
3. Set its value to the Google Sheets CSV export URL.
4. Confirm that repository Actions and workflow write permissions are enabled.

The workflow can still run without the repository variable by using the checked-in local demonstration CSV.

### Manual workflow run

1. Open the repository's **Actions** tab.
2. Select **Weekly marketing report**.
3. Choose **Run workflow**.
4. Select the branch and start the run.

Artifacts are uploaded as `weekly-marketing-report-<run number>` and retained for 30 days.

## Demonstration data

The repository includes `weekly_marketing_campaign_dataset.csv` as a demonstration dataset. Replace or update it only if you intend to use different campaign records, and preserve the required source columns and data format.

The project does not contain credentials or hardcoded authentication secrets.
