"""
generate_report.py

CLI for generating processing reports from pipeline_log.jsonl.

Usage:
  python generate_report.py daily
  python generate_report.py weekly
  python generate_report.py monthly
  python generate_report.py all
"""

import sys
from src.reports import daily_report, weekly_report, monthly_report, all_time_report

REPORTS = {
    "daily": daily_report,
    "weekly": weekly_report,
    "monthly": monthly_report,
    "all": all_time_report,
}

if __name__ == "__main__":
    kind = sys.argv[1] if len(sys.argv) > 1 else "all"
    if kind not in REPORTS:
        print(f"Unknown report type '{kind}'. Choose from: {', '.join(REPORTS)}")
        sys.exit(1)

    report = REPORTS[kind]()
    print(report.render())