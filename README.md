# automated-weekly-marketing-report

An automated weekly marketing campaign performance reporting pipeline using Python, Streamlit and GitHub Actions.

A beginner-friendly Python pipeline that cleans the existing campaign CSV, calculates weekly business metrics, writes formatted Excel workbooks, and serves an interactive Streamlit dashboard.

## What was inspected

The project uses the existing `weekly_marketing_campaign_dataset.csv` without replacing it. Its columns are `date`, `campaign_id`, `campaign_name`, `channel`, `campaign_type`, `impressions`, `clicks`, `leads`, `conversions`, `engagements`, `spend_inr`, and `revenue_inr`. At inspection, it contained 900 rows from 2026-07-01 through 2026-12-27, five campaigns, all 12 fields populated, and no duplicate date/campaign pairs.

## Project layout

- `main.py` — command-line entry point for generating the report.
- `marketing_report/data.py` — validates required columns, parses dates/numbers, fills invalid numeric values with zero, clips negative count metrics to zero, and removes invalid-key/date rows and exact duplicates.
- `marketing_report/metrics.py` — calculates totals, conversion rate, ROI, Monday-to-Sunday summaries, and week-over-week changes.
- `marketing_report/excel_report.py` — writes and formats the Excel workbook.
- `marketing_report/pipeline.py` — connects data loading, calculations, rankings, and report creation.
- `dashboard.py` — interactive Streamlit dashboard with date, channel, and campaign filters plus Plotly charts.
- `.github/workflows/weekly-report.yml` — scheduled Monday workflow with a manual run option.
- `reports/` — generated Excel reports.
- `tests/` — calculation tests run locally and by GitHub Actions.

## Metric definitions

- **Conversion rate** = total conversions ÷ total clicks × 100. It is calculated after summing the data, so it is a weighted rate.
- **ROI** = (total revenue − total marketing spend) ÷ total marketing spend × 100.
- A rate is left blank when its denominator is zero.
- Weeks run Monday through Sunday. By default, the pipeline reports the most recent week that ended before the current Monday so a partial current week is not compared with a full one. If the CSV has no completed week yet, the latest available week is used.
- Campaigns and channels are ranked primarily by ROI, with revenue used as a tie-breaker. Both values remain visible in the workbook and dashboard.

## Set up locally (Windows PowerShell)

1. Create and activate a virtual environment:

   ```powershell
   py -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install the packages listed in `requirements.txt`:

   ```powershell
   py -m pip install -r requirements.txt
   ```

3. Generate the Excel report:

   ```powershell
   py main.py
   ```

   The pipeline writes a dated workbook (for example `reports/weekly_marketing_report_2026-12-27.xlsx`) and refreshes `reports/latest_weekly_marketing_report.xlsx`. The workbook contains Summary, Week Comparison, Weekly Trend, Campaigns, Channels, Data Quality, and Cleaned Data sheets.

4. Start the interactive dashboard:

   ```powershell
   py -m streamlit run dashboard.py
   ```

5. Run the tests:

   ```powershell
   py -m pytest -q
   ```

You can point the command-line report at another file or output folder with `py main.py --input path\to\data.csv --output-dir reports`.

## GitHub Actions weekly automation

The workflow is scheduled for every Monday at **03:30 UTC** (**09:00 IST**, UTC+05:30) and can also be run manually from the repository's Actions tab. It installs every dependency from `requirements.txt`, runs the tests, generates the dated and latest Excel workbooks in `reports/`, uploads both as a downloadable Actions artifact (kept for 30 days), and commits changed workbooks back into the repository.

To enable scheduled runs, push this project and the dataset to a GitHub repository, ensure Actions are enabled, and allow the workflow to write repository contents (Repository Settings → Actions → General → Workflow permissions → Read and write permissions). Scheduled workflows must be on the repository's default branch. GitHub cron schedules can be delayed during high load, so 09:00 IST is the requested schedule, not a guaranteed start minute. The workflow configuration is present locally, but automatic Monday execution is **not confirmed until it has run successfully in GitHub Actions**.

### Test the workflow on GitHub

1. Commit and push the project, including `.github/workflows/weekly-report.yml`, `requirements.txt`, `main.py`, `marketing_report/`, the CSV, and `reports/`, to GitHub's default branch.
2. In the repository, open **Actions** and select **Weekly marketing report**. If prompted, enable GitHub Actions for the repository.
3. Select **Run workflow**, choose the branch, and start the run. This invokes the same `workflow_dispatch` pipeline used by the Monday schedule.
4. Open the run and confirm that dependency installation, tests, report generation, artifact upload, and repository save steps succeeded. The generation log lists the `.xlsx` files created under `reports/`.
5. In the run's **Artifacts** section, download `weekly-marketing-report-<run number>` and verify that it contains the dated report and `latest_weekly_marketing_report.xlsx`. The artifact expires after 30 days. If repository write permissions are enabled, also check that the generated workbooks were committed to `reports/`.

The workflow prints progress and reports failures as GitHub Actions errors. The Python entry point logs a traceback and exits non-zero if report generation fails, which marks the job as failed.

The workflow intentionally commits generated report workbooks to the repository. Keep the source dataset in the repository or modify the workflow to retrieve it from a secure storage service before using this in production.

The scheduled workflow processes the CSV that is present in the repository at run time; it does not fetch new campaign data from an advertising platform. To get new weekly figures, update/replace the CSV (without changing its required columns) before the scheduled run, or extend the workflow with an authenticated data-export step for your marketing systems.
