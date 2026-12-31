"""Command-line entry point for generating the weekly Excel report."""

import argparse
import logging
import os

from marketing_report.pipeline import run_pipeline

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def main() -> None:
	parser = argparse.ArgumentParser(description="Build the weekly marketing campaign report.")
	parser.add_argument(
		"--input",
		help="Path to the source CSV (defaults to weekly_marketing_campaign_dataset.csv).",
	)
	parser.add_argument(
		"--output-dir",
		help="Folder for generated Excel files (defaults to reports/).",
	)
	args = parser.parse_args()

	logger.info("Starting weekly marketing report generation.")
	try:
		report_paths = run_pipeline(
			input_path=args.input,
			output_dir=args.output_dir,
			google_sheet_csv_url=os.getenv("GOOGLE_SHEET_CSV_URL"),
		)
	except Exception:
		logger.exception("Weekly marketing report generation failed.")
		raise SystemExit(1)

	logger.info("Weekly marketing report generation completed successfully.")
	for report_path in report_paths:
		logger.info("Created report: %s", report_path)


if __name__ == "__main__":
	main()
