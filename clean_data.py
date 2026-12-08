"""Entry point for running the VoyageStay Pandas data cleaning pipeline."""

import sys

from src.data_cleaner import run_cleaning_pipeline


def main() -> int:
    """Run the cleaning pipeline and print a concise summary."""
    result = run_cleaning_pipeline()
    guest_stats = result["guest_stats"]
    res_stats = result["reservation_stats"]
    pay_stats = result["payment_stats"]
    summaries = result["summaries"]

    print("VoyageStay Data Cleaning Complete")
    print(f"Outputs written to: {result['output_dir']}")
    print(
        f"Rows loaded -> Guests: {guest_stats['total_guests']}, "
        f"Reservations: {res_stats['total_reservations']}, "
        f"Payments: {pay_stats['total_payments']}"
    )
    print(
        f"Data quality findings -> "
        f"Duplicate guest groups: "
        f"{guest_stats['potential_duplicate_groups']}, "
        f"Overlapping pairs: {res_stats['overlapping_pairs']}, "
        f"Invalid reservations: {res_stats['invalid_records']}, "
        f"Blank guest phones: {guest_stats['missing_or_blank_phones']}"
    )
    print(
        f"Overall average length of stay: "
        f"{summaries['avg_length_of_stay']} nights"
    )
    print("Seasonal average length of stay:")
    for _, row in summaries["seasonal_analysis"].iterrows():
        print(
            f"  {row['season']}: {row['reservation_count']} reservations, "
            f"avg {row['avg_length_of_stay']} nights"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
