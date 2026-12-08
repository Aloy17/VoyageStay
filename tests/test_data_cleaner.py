"""Tests for the VoyageStay Pandas data cleaning pipeline."""

from pathlib import Path
import sqlite3

import pandas as pd
import pytest

from src.data_cleaner import (
    assign_season,
    clean_guests,
    clean_payments,
    clean_reservations,
    run_cleaning_pipeline,
)

SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent / "database" / "schema.sql"
)


@pytest.mark.parametrize(
    "month,expected",
    [
        (12, "Winter"),
        (1, "Winter"),
        (2, "Winter"),
        (3, "Summer"),
        (4, "Summer"),
        (5, "Summer"),
        (6, "Monsoon"),
        (7, "Monsoon"),
        (8, "Monsoon"),
        (9, "Monsoon"),
        (10, "Post-monsoon"),
        (11, "Post-monsoon"),
    ],
)
def test_assign_season_all_months(month: int, expected: str) -> None:
    """Every month maps to its project-specific season."""
    assert assign_season(month) == expected


def test_clean_guests_normalizes_and_flags_duplicates() -> None:
    """Guest cleaning trims whitespace, normalizes country, flags dups."""
    df = pd.DataFrame(
        [
            {
                "guest_id": 1,
                "full_name": "  asha menon ",
                "email": "ASHA@EXAMPLE.COM",
                "phone": "+91-9847011111",
                "country": "india",
            },
            {
                "guest_id": 2,
                "full_name": "Asha Menon",
                "email": "asha.alt@example.com",
                "phone": "+91-9847011111",
                "country": "",
            },
            {
                "guest_id": 3,
                "full_name": "Ravi Nair",
                "email": "ravi@example.com",
                "phone": "N/A",
                "country": "IND",
            },
        ]
    )
    cleaned, stats = clean_guests(df)
    assert len(cleaned) == 3
    assert cleaned.loc[0, "full_name"] == "Asha Menon"
    assert cleaned.loc[0, "country"] == "India"
    assert pd.isna(cleaned.loc[1, "country"])
    assert pd.isna(cleaned.loc[2, "phone"])
    assert cleaned.loc[2, "country"] == "India"
    assert stats["potential_duplicate_groups"] == 1
    assert bool(cleaned.loc[0, "is_potential_duplicate"]) is True
    assert bool(cleaned.loc[1, "is_potential_duplicate"]) is True
    assert bool(cleaned.loc[2, "is_potential_duplicate"]) is False


def test_clean_reservations_length_of_stay_and_overlaps() -> None:
    """Reservations keep 1 row each, compute stay length, flag overlaps."""
    hotels = pd.DataFrame(
        [
            {
                "hotel_id": 1,
                "hotel_code": "VS-1",
                "name": "VoyageStay Test",
                "location_area": "Kochi",
            }
        ]
    )
    rooms = pd.DataFrame(
        [
            {
                "room_id": 1,
                "hotel_id": 1,
                "room_number": "101",
                "room_type": "Deluxe",
                "capacity": 2,
                "base_rate_inr": 5000.0,
                "status": "Active",
            }
        ]
    )
    guests = pd.DataFrame(
        [
            {
                "guest_id": 1,
                "full_name": "Asha Menon",
                "email": "a@example.com",
                "phone": "123",
                "country": "India",
                "is_potential_duplicate": False,
            }
        ]
    )
    res = pd.DataFrame(
        [
            {
                "reservation_id": 1,
                "booking_ref": "BK-1",
                "room_id": 1,
                "guest_id": 1,
                "check_in_date": "2026-01-10",
                "check_out_date": "2026-01-14",
                "num_guests": 1,
                "nightly_rate_inr": 5000.0,
                "status": "Confirmed",
            },
            {
                "reservation_id": 2,
                "booking_ref": "BK-2",
                "room_id": 1,
                "guest_id": 1,
                "check_in_date": "2026-01-12",
                "check_out_date": "2026-01-15",
                "num_guests": 1,
                "nightly_rate_inr": 5000.0,
                "status": "Confirmed",
            },
            {
                "reservation_id": 3,
                "booking_ref": "BK-3",
                "room_id": 1,
                "guest_id": 1,
                "check_in_date": "2026-01-15",
                "check_out_date": "2026-01-17",
                "num_guests": 1,
                "nightly_rate_inr": 5000.0,
                "status": "Confirmed",
            },
        ]
    )

    cleaned, stats = clean_reservations(res, guests, rooms, hotels)
    assert len(cleaned) == 3
    assert cleaned["length_of_stay"].tolist() == [4, 3, 2]
    assert cleaned["season"].tolist() == ["Winter", "Winter", "Winter"]
    assert stats["overlapping_pairs"] == 1
    assert cleaned["is_overlapping"].tolist() == [True, True, False]


def test_pipeline_end_to_end_on_temp_db(tmp_path: Path) -> None:
    """Pipeline creates all 4 output files and preserves 1 row/reservation."""
    db_path = tmp_path / "temp.db"
    out_dir = tmp_path / "processed"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.execute(
            "INSERT INTO hotels "
            "(hotel_code, name, location_area, address, star_rating, "
            "phone, email) VALUES ('VS-1', 'Test Hotel', 'Kochi', "
            "'1 Road', 4, '123', 'h@example.com');"
        )
        conn.execute(
            "INSERT INTO rooms "
            "(hotel_id, room_number, room_type, capacity, base_rate_inr, "
            "status) VALUES (1, '101', 'Deluxe', 2, 5000.0, 'Active');"
        )
        conn.execute(
            "INSERT INTO guests "
            "(full_name, email, phone, country, id_type, id_number) "
            "VALUES ('Asha', 'a@example.com', '123', 'India', "
            "'Passport', 'P1');"
        )
        conn.execute(
            "INSERT INTO reservations "
            "(booking_ref, room_id, guest_id, check_in_date, check_out_date, "
            "num_guests, nightly_rate_inr, status) "
            "VALUES ('BK-1', 1, 1, '2026-07-01', '2026-07-04', 1, 5000.0, "
            "'Confirmed');"
        )
        conn.execute(
            "INSERT INTO payments "
            "(reservation_id, exchange_rate_id, payment_date, "
            "amount_original, currency_code, amount_inr, payment_method) "
            "VALUES (1, NULL, '2026-07-01', 5000.0, 'INR', 5000.0, 'UPI');"
        )
        conn.execute(
            "INSERT INTO payments "
            "(reservation_id, exchange_rate_id, payment_date, "
            "amount_original, currency_code, amount_inr, payment_method) "
            "VALUES (1, NULL, '2026-07-04', 10000.0, 'INR', 10000.0, 'Card');"
        )
        conn.commit()
    finally:
        conn.close()

    run_cleaning_pipeline(db_path=db_path, output_dir=out_dir)

    res_csv = pd.read_csv(out_dir / "cleaned_reservations.csv")
    pay_csv = pd.read_csv(out_dir / "cleaned_payments.csv")
    assert len(res_csv) == 1
    assert len(pay_csv) == 2
    assert (out_dir / "seasonal_analysis.csv").is_file()
    report_path = out_dir / "data_quality_report.txt"
    assert report_path.is_file()
    report_text = report_path.read_text(encoding="utf-8")
    assert "Expected / Optional NULLs" in report_text
    assert "Unexpected Missing Values" in report_text


def test_clean_reservations_flags_invalid_dates() -> None:
    """Malformed or inverted reservation dates are flagged, not crashed."""
    hotels = pd.DataFrame(
        [{"hotel_id": 1, "hotel_code": "VS-1", "name": "Test",
          "location_area": "Kochi"}]
    )
    rooms = pd.DataFrame(
        [{"room_id": 1, "hotel_id": 1, "room_number": "101",
          "room_type": "Deluxe", "capacity": 2, "base_rate_inr": 5000.0,
          "status": "Active"}]
    )
    guests = pd.DataFrame(
        [{"guest_id": 1, "full_name": "Asha", "email": "a@example.com",
          "phone": "123", "country": "India",
          "is_potential_duplicate": False}]
    )
    res = pd.DataFrame(
        [
            {"reservation_id": 1, "booking_ref": "BK-BAD", "room_id": 1,
             "guest_id": 1, "check_in_date": "bad-date",
             "check_out_date": "2026-01-05", "num_guests": 1,
             "nightly_rate_inr": 5000.0, "status": "Confirmed"},
            {"reservation_id": 2, "booking_ref": "BK-INV", "room_id": 1,
             "guest_id": 1, "check_in_date": "2026-01-10",
             "check_out_date": "2026-01-08", "num_guests": 1,
             "nightly_rate_inr": 5000.0, "status": "Confirmed"},
        ]
    )
    cleaned, stats = clean_reservations(res, guests, rooms, hotels)
    assert stats["invalid_records"] == 2
    assert cleaned["is_valid_record"].tolist() == [False, False]
    assert pd.isna(cleaned.loc[0, "season"])


def test_clean_payments_distinguishes_expected_and_unexpected_nulls() -> None:
    """INR NULL exchange_rate_id is expected; FX NULL rate_id is flagged."""
    df = pd.DataFrame(
        [
            {"payment_id": 1, "reservation_id": 1, "exchange_rate_id": None,
             "payment_date": "2026-01-10", "amount_original": 1000.0,
             "currency_code": "INR", "amount_inr": 1000.0,
             "transaction_ref": None},
            {"payment_id": 2, "reservation_id": 1, "exchange_rate_id": None,
             "payment_date": "2026-01-10", "amount_original": 10.0,
             "currency_code": "USD", "amount_inr": 840.0,
             "transaction_ref": "TXN-1"},
        ]
    )
    _, stats = clean_payments(df)
    assert stats["expected_nulls"]["inr_null_exchange_rate_id"] == 1
    assert stats["expected_nulls"]["optional_null_transaction_ref"] == 1
    assert (
        stats["unexpected_missing_values"]["fx_missing_exchange_rate_id"] == 1
    )
