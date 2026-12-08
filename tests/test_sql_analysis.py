"""Tests for Step 7 SQL analysis, view, window functions, and index plan."""

from pathlib import Path
import sqlite3

import pandas as pd
import pytest

from src.sql_analysis import (
    cross_check_seasonal_analysis,
    explain_query_plan,
    load_named_queries,
    run_sql_analysis,
)

SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent / "database" / "schema.sql"
)


@pytest.fixture()
def analysis_db(tmp_path: Path) -> tuple[Path, Path]:
    """Create an isolated temp DB with multi-season and multi-payment data."""
    db_path = tmp_path / "test_analysis.db"
    csv_path = tmp_path / "seasonal_analysis.csv"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))

        conn.execute(
            "INSERT INTO hotels "
            "(hotel_code, name, location_area, address, star_rating, "
            "phone, email) VALUES ('VS-1', 'Fort Kochi Hotel', 'Fort Kochi', "
            "'1 St', 5, '111', 'h1@example.com');"
        )
        conn.execute(
            "INSERT INTO hotels "
            "(hotel_code, name, location_area, address, star_rating, "
            "phone, email) VALUES ('VS-2', 'Marine Drive Hotel', "
            "'Marine Drive', '2 St', 4, '222', 'h2@example.com');"
        )
        conn.execute(
            "INSERT INTO rooms "
            "(hotel_id, room_number, room_type, capacity, base_rate_inr, "
            "status) VALUES (1, '101', 'Deluxe', 2, 5000.0, 'Active');"
        )
        conn.execute(
            "INSERT INTO rooms "
            "(hotel_id, room_number, room_type, capacity, base_rate_inr, "
            "status) VALUES (2, '201', 'Standard', 2, 3000.0, 'Active');"
        )
        conn.execute(
            "INSERT INTO guests "
            "(full_name, email, phone, country, id_type, id_number) "
            "VALUES ('Asha Menon', 'asha@example.com', '999', 'India', "
            "'Passport', 'P1');"
        )

        # 4 reservations covering all 4 seasons
        bookings = [
            ("BK-W", 1, 1, "2026-01-10", "2026-01-13", 1, 5000.0, "Confirmed"),
            ("BK-S", 1, 1, "2026-04-05", "2026-04-07", 1, 5000.0, "Confirmed"),
            ("BK-M", 2, 1, "2026-07-01", "2026-07-05", 1, 3000.0, "Confirmed"),
            ("BK-P", 2, 1, "2026-10-15", "2026-10-16", 1, 3000.0, "Confirmed"),
        ]
        conn.executemany(
            "INSERT INTO reservations "
            "(booking_ref, room_id, guest_id, check_in_date, check_out_date, "
            "num_guests, nightly_rate_inr, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?);",
            bookings,
        )

        # Multiple payments on reservation 1 to verify no double-counting,
        # plus Pending and Refunded payments that must be excluded.
        payments = [
            (1, None, "2026-01-10", 5000.0, "INR", 5000.0, "UPI", "Completed"),
            (1, None, "2026-01-13", 10000.0, "INR", 10000.0, "Card",
             "Completed"),
            (2, None, "2026-04-05", 10000.0, "INR", 10000.0, "Card",
             "Completed"),
            (3, None, "2026-07-01", 6000.0, "INR", 6000.0, "Card",
             "Completed"),
            (3, None, "2026-07-02", 7500.0, "INR", 7500.0, "Card",
             "Pending"),
            (4, None, "2026-10-15", 3000.0, "INR", 3000.0, "Cash",
             "Refunded"),
        ]
        conn.executemany(
            "INSERT INTO payments "
            "(reservation_id, exchange_rate_id, payment_date, "
            "amount_original, currency_code, amount_inr, payment_method, "
            "payment_status) VALUES (?, ?, ?, ?, ?, ?, ?, ?);",
            payments,
        )
        conn.commit()
    finally:
        conn.close()

    pd.DataFrame(
        [
            {"season": "Winter", "reservation_count": 1,
             "avg_length_of_stay": 3.0},
            {"season": "Summer", "reservation_count": 1,
             "avg_length_of_stay": 2.0},
            {"season": "Monsoon", "reservation_count": 1,
             "avg_length_of_stay": 4.0},
            {"season": "Post-monsoon", "reservation_count": 1,
             "avg_length_of_stay": 1.0},
        ]
    ).to_csv(csv_path, index=False)

    return db_path, csv_path


def test_sql_analysis_view_joins_ranking_and_running_total(
    analysis_db: tuple[Path, Path],
) -> None:
    """Verify view, joins, CTE ranking, running total, and no double-count."""
    db_path, csv_path = analysis_db
    results = run_sql_analysis(db_path=db_path, csv_path=csv_path)

    # Seasonal view covers all 4 seasons and matches Pandas CSV
    assert len(results["seasonal_view"]) == 4
    assert results["cross_check"]["all_match"] is True

    # JOIN returns expected columns and 4 reservations
    assert len(results["sample_joins"]) == 4
    assert results["sample_joins"][0][1] == "Asha Menon"

    # Hotel ranking: Fort Kochi Hotel has 25000 INR (rank 1), Marine Drive
    # has 6000 INR (rank 2, since Pending 7500 and Refunded 3000 are
    # excluded). Total reservations for Fort Kochi must be 2 (no double-count).
    top_hotel = results["hotel_rank"][0]
    assert top_hotel[0] == 1
    assert top_hotel[1] == "Fort Kochi Hotel"
    assert top_hotel[2] == 2
    assert top_hotel[4] == 25000.0
    second_hotel = results["hotel_rank"][1]
    assert second_hotel[1] == "Marine Drive Hotel"
    assert second_hotel[4] == 6000.0

    # Revenue by currency excludes Pending (7500) and Refunded (3000)
    assert results["currency_rev"] == [("INR", 4, 31000.0, 31000.0)]

    # Total Completed revenue = 5000 + 10000 + 10000 + 6000 = 31000
    assert results["total_rev"] == (4, 31000.0)

    # Running total excludes Pending (7500) and Refunded (3000), ends at 31000
    assert results["running_rev"][-1][2] == 31000.0


def test_index_creation_and_query_plan_improvement(
    analysis_db: tuple[Path, Path],
) -> None:
    """Verify idx_payments_payment_date changes SCAN to USING INDEX."""
    db_path, _ = analysis_db
    queries = load_named_queries()
    conn = sqlite3.connect(db_path)
    try:
        before = explain_query_plan(
            conn,
            queries["optimization_target_query"],
            ("2026-06-01", "2026-09-30"),
        )
        assert any("SCAN payments" in line for line in before)

        conn.execute(queries["create_payment_date_index"])
        after = explain_query_plan(
            conn,
            queries["optimization_target_query"],
            ("2026-06-01", "2026-09-30"),
        )
        assert any("idx_payments_payment_date" in line for line in after)
        assert not any("TEMP B-TREE" in line for line in after)
    finally:
        conn.close()


def test_cross_check_detects_mismatch(
    analysis_db: tuple[Path, Path],
) -> None:
    """Cross-check returns all_match=False if CSV disagrees with SQL view."""
    db_path, csv_path = analysis_db
    queries = load_named_queries()
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(queries["create_seasonal_view"])
        pd.DataFrame(
            [{"season": "Winter", "reservation_count": 99,
              "avg_length_of_stay": 3.0}]
        ).to_csv(csv_path, index=False)
        res = cross_check_seasonal_analysis(conn, csv_path=csv_path)
        assert res["all_match"] is False
    finally:
        conn.close()
