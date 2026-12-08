"""CLI entry point for the VoyageStay exchange-rate and payment ETL."""

from pathlib import Path
import sqlite3
import sys

from src.etl import ExchangeRateError, run_etl_pipeline


def main(db_path: Path | None = None) -> int:
    """Run the ETL pipeline and print a concise execution summary."""
    try:
        summary = run_etl_pipeline(db_path=db_path)
    except (ExchangeRateError, FileNotFoundError, sqlite3.Error) as exc:
        print(f"ETL FAILED: {exc}")
        return 1

    print("VoyageStay ETL Complete")
    print(f"  Rate source mode: {summary['rate_mode']}")
    print(f"  Rates fetched: {summary['rates_fetched']}")
    print(f"  New rates inserted: {summary['rates_inserted']}")
    print(f"  Existing rates updated: {summary['rates_updated']}")
    print(f"  Existing rates skipped: {summary['rates_skipped']}")
    print(f"  Foreign payments converted: {summary['foreign_converted']}")
    print(
        f"  Foreign payments already current: "
        f"{summary['foreign_already_current']}"
    )
    print(f"  INR payments skipped: {summary['inr_skipped']}")
    print(f"  Payments unable to convert: {summary['unconverted']}")

    if summary["rate_mode"] != "live_api":
        print(
            "WARNING: Illustrative sample fallback rates were used (e.g., "
            "AED or offline fallback); not suitable for real financial "
            "settlement."
        )
    if summary["unconverted"] > 0:
        print(
            "WARNING: Some foreign payments could not be converted. "
            "See logs/etl.log for details."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
