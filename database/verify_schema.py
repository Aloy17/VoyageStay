"""Verify the VoyageStay SQLite schema and constraints in memory."""

from pathlib import Path
import sqlite3
import sys

EXPECTED_TABLES = {
    "hotels",
    "rooms",
    "guests",
    "reservations",
    "payments",
    "exchange_rates",
}


def _expect_integrity_error(conn, sql, params, label):
    """Execute SQL and raise AssertionError if it does not fail."""
    try:
        conn.execute(sql, params)
    except sqlite3.IntegrityError:
        return
    raise AssertionError(f"Expected IntegrityError for: {label}")


def _seed_minimal_parents(conn):
    """Insert minimal in-memory parent rows for constraint tests."""
    conn.execute(
        "INSERT INTO hotels "
        "(hotel_code, name, location_area, address, star_rating, phone, email)"
        " VALUES (?, ?, ?, ?, ?, ?, ?);",
        (
            "VS-TEST-01",
            "VoyageStay Test",
            "Fort Kochi",
            "1 Test Road",
            4,
            "+91-484-0000000",
            "test@voyagestay.example",
        ),
    )
    conn.execute(
        "INSERT INTO rooms "
        "(hotel_id, room_number, room_type, capacity, base_rate_inr) "
        "VALUES (1, '101', 'Deluxe', 2, 5000.0);"
    )
    conn.execute(
        "INSERT INTO guests "
        "(full_name, email, phone, country, id_type, id_number) "
        "VALUES (?, ?, ?, ?, ?, ?);",
        (
            "Test Guest",
            "guest@example.com",
            "+91-9000000000",
            "India",
            "Passport",
            "P0000001",
        ),
    )
    conn.execute(
        "INSERT INTO reservations "
        "(booking_ref, room_id, guest_id, check_in_date, check_out_date, "
        "num_guests, nightly_rate_inr) "
        "VALUES ('BK-TEST-1', 1, 1, '2026-03-10', '2026-03-12', 2, 5000.0);"
    )
    usd_rate_id = conn.execute(
        "INSERT INTO exchange_rates (currency_code, rate_date, inr_per_unit) "
        "VALUES ('USD', '2026-03-10', 85.0);"
    ).lastrowid
    eur_rate_id = conn.execute(
        "INSERT INTO exchange_rates (currency_code, rate_date, inr_per_unit) "
        "VALUES ('EUR', '2026-03-10', 92.0);"
    ).lastrowid
    return 1, int(usd_rate_id), int(eur_rate_id)


def _run_constraint_tests(conn):
    """Verify calendar date checks and payment-currency consistency."""
    res_id, usd_rate_id, eur_rate_id = _seed_minimal_parents(conn)

    # 1. Valid ISO date must be accepted
    conn.execute(
        "INSERT INTO reservations "
        "(booking_ref, room_id, guest_id, check_in_date, check_out_date, "
        "num_guests, nightly_rate_inr) "
        "VALUES ('BK-OK-1', 1, 1, '2026-04-01', '2026-04-03', 1, 5000.0);"
    )

    # 2. Invalid calendar dates, unpadded dates, and bad strings must fail
    _expect_integrity_error(
        conn,
        "INSERT INTO reservations "
        "(booking_ref, room_id, guest_id, check_in_date, check_out_date, "
        "num_guests, nightly_rate_inr) "
        "VALUES ('BK-BAD-0', 1, 1, ?, '2026-04-05', 1, 5000.0);",
        ("2026-4-1",),
        "reservations.check_in_date = 2026-4-1 (unpadded)",
    )
    _expect_integrity_error(
        conn,
        "INSERT INTO reservations "
        "(booking_ref, room_id, guest_id, check_in_date, check_out_date, "
        "num_guests, nightly_rate_inr) "
        "VALUES ('BK-BAD-1', 1, 1, ?, '2026-03-05', 1, 5000.0);",
        ("2026-02-30",),
        "reservations.check_in_date = 2026-02-30",
    )
    _expect_integrity_error(
        conn,
        "INSERT INTO reservations "
        "(booking_ref, room_id, guest_id, check_in_date, check_out_date, "
        "num_guests, nightly_rate_inr) "
        "VALUES ('BK-BAD-2', 1, 1, '2026-02-28', ?, 1, 5000.0);",
        ("2026-02-29",),
        "reservations.check_out_date = 2026-02-29 (non-leap year)",
    )
    _expect_integrity_error(
        conn,
        "INSERT INTO exchange_rates (currency_code, rate_date, inr_per_unit) "
        "VALUES ('GBP', ?, 105.0);",
        ("2026-13-01",),
        "exchange_rates.rate_date = 2026-13-01",
    )
    _expect_integrity_error(
        conn,
        "INSERT INTO payments "
        "(reservation_id, exchange_rate_id, payment_date, amount_original, "
        "currency_code, amount_inr, payment_method) "
        "VALUES (?, NULL, ?, 1000.0, 'INR', 1000.0, 'UPI');",
        (res_id, "2026-04-31"),
        "payments.payment_date = 2026-04-31",
    )
    _expect_integrity_error(
        conn,
        "INSERT INTO payments "
        "(reservation_id, exchange_rate_id, payment_date, amount_original, "
        "currency_code, amount_inr, payment_method) "
        "VALUES (?, NULL, ?, 1000.0, 'INR', 1000.0, 'UPI');",
        (res_id, "invalid-date"),
        "payments.payment_date = invalid-date",
    )
    _expect_integrity_error(
        conn,
        "INSERT INTO exchange_rates (currency_code, rate_date, inr_per_unit) "
        "VALUES ('GBP', ?, 105.0);",
        ("",),
        "exchange_rates.rate_date = empty string",
    )

    # 2. USD payment referencing EUR exchange rate must be rejected
    _expect_integrity_error(
        conn,
        "INSERT INTO payments "
        "(reservation_id, exchange_rate_id, payment_date, amount_original, "
        "currency_code, amount_inr, payment_method) "
        "VALUES (?, ?, '2026-03-10', 100.0, 'USD', 8500.0, 'Card');",
        (res_id, eur_rate_id),
        "USD payment referencing EUR exchange rate",
    )

    # 3. Valid USD payment referencing USD exchange rate must succeed
    conn.execute(
        "INSERT INTO payments "
        "(reservation_id, exchange_rate_id, payment_date, amount_original, "
        "currency_code, amount_inr, payment_method) "
        "VALUES (?, ?, '2026-03-10', 100.0, 'USD', 8500.0, 'Card');",
        (res_id, usd_rate_id),
    )

    # 4. Valid INR payment without exchange-rate reference must succeed
    conn.execute(
        "INSERT INTO payments "
        "(reservation_id, exchange_rate_id, payment_date, amount_original, "
        "currency_code, amount_inr, payment_method) "
        "VALUES (?, NULL, '2026-03-10', 1500.0, 'INR', 1500.0, 'UPI');",
        (res_id,),
    )


def verify_schema():
    """Load schema.sql into memory and verify tables and constraints."""
    schema_path = Path(__file__).resolve().parent / "schema.sql"
    if not schema_path.is_file():
        print(f"FAILURE: Schema file not found at {schema_path}")
        return False

    schema_sql = schema_path.read_text(encoding="utf-8")

    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        fk_row = conn.execute("PRAGMA foreign_keys;").fetchone()
        if not (fk_row and fk_row[0] == 1):
            print("FAILURE: Foreign key enforcement is NOT enabled.")
            return False

        conn.executescript(schema_sql)

        fk_after = conn.execute("PRAGMA foreign_keys;").fetchone()
        if not (fk_after and fk_after[0] == 1):
            print("FAILURE: Foreign keys disabled after running schema.")
            return False

        rows = conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%';"
        ).fetchall()
        actual_tables = {row[0] for row in rows}

        missing = EXPECTED_TABLES - actual_tables
        extra = actual_tables - EXPECTED_TABLES
        if missing or extra:
            if missing:
                print(f"FAILURE: Missing tables: {sorted(missing)}")
            if extra:
                print(f"FAILURE: Unexpected tables: {sorted(extra)}")
            return False

        _run_constraint_tests(conn)

        print(
            "SUCCESS: All 6 tables created, foreign keys enabled, "
            "and all constraint tests passed."
        )
        print(f"Verified tables: {', '.join(sorted(actual_tables))}")
        return True
    except (sqlite3.Error, AssertionError) as exc:
        print(f"FAILURE: Verification failed: {exc}")
        return False
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(0 if verify_schema() else 1)
