"""Tests for ReservationManager using a temporary SQLite database."""

from pathlib import Path
import sqlite3

import pytest

from src.reservation_manager import InvalidStayDatesError, ReservationManager

SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent / "database" / "schema.sql"
)


@pytest.fixture()
def manager(tmp_path):
    """Create a temporary SQLite database with schema and minimal rows."""
    db_path = tmp_path / "test_voyagestay.db"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.execute(
            "INSERT INTO hotels "
            "(hotel_code, name, location_area, address, star_rating, "
            "phone, email) "
            "VALUES ('VS-T1', 'VoyageStay Test', 'Fort Kochi', "
            "'1 Test St', 4, '+91-484-1111111', 't1@voyagestay.in');"
        )
        conn.execute(
            "INSERT INTO rooms "
            "(hotel_id, room_number, room_type, capacity, base_rate_inr, "
            "status) VALUES (1, '101', 'Deluxe', 2, 5000.0, 'Active');"
        )
        conn.execute(
            "INSERT INTO rooms "
            "(hotel_id, room_number, room_type, capacity, base_rate_inr, "
            "status) VALUES (1, '102', 'Standard', 2, 3500.0, 'Maintenance');"
        )
        conn.execute(
            "INSERT INTO guests "
            "(full_name, email, phone, country, id_type, id_number) "
            "VALUES ('Asha Menon', 'asha@example.com', '+91-9847011111', "
            "'India', 'Passport', 'P1111111');"
        )
        conn.execute(
            "INSERT INTO guests "
            "(full_name, email, phone, country, id_type, id_number) "
            "VALUES ('Ravi Nair', 'ravi@example.com', '+91-9847022222', "
            "'India', 'Aadhaar', '2222-3333-4444');"
        )
        conn.commit()
    finally:
        conn.close()

    return ReservationManager(db_path=db_path)


def test_date_validation_accepts_valid_dates():
    """Valid ISO dates with check_in < check_out are accepted."""
    mgr = ReservationManager()
    ci, co = mgr.validate_stay_dates("2026-04-10", "2026-04-15")
    assert ci.isoformat() == "2026-04-10"
    assert co.isoformat() == "2026-04-15"


@pytest.mark.parametrize(
    "check_in,check_out",
    [
        ("2026-02-30", "2026-03-02"),
        ("2026-04-10", "2026-04-10"),
        ("2026-04-15", "2026-04-10"),
        ("20260410", "20260415"),
        ("10-04-2026", "15-04-2026"),
    ],
)
def test_date_validation_rejects_invalid_dates(check_in, check_out):
    """Invalid formats, impossible calendar dates, or ci >= co fail."""
    mgr = ReservationManager()
    with pytest.raises(InvalidStayDatesError):
        mgr.validate_stay_dates(check_in, check_out)


def test_maintenance_and_missing_room_rejected(manager):
    """Bookings for Maintenance or non-existent rooms are rejected."""
    with pytest.raises(ValueError, match="Maintenance"):
        manager.create_reservation(1, 2, "2026-04-10", "2026-04-12")

    with pytest.raises(ValueError, match="does not exist"):
        manager.create_reservation(1, 999, "2026-04-10", "2026-04-12")


def test_overlap_and_same_day_turnover(manager):
    """Overlapping stays fail; same-day checkout/check-in succeeds."""
    res1 = manager.create_reservation(1, 1, "2026-04-10", "2026-04-15")
    assert res1 > 0

    with pytest.raises(ValueError, match="already booked"):
        manager.create_reservation(2, 1, "2026-04-12", "2026-04-16")

    # Same-day turnover (check_in == existing check_out) must succeed
    res2 = manager.create_reservation(2, 1, "2026-04-15", "2026-04-18")
    assert res2 > res1


def test_cancelled_reservation_does_not_block_room(manager):
    """Cancelled reservations do not block overlapping dates."""
    res_id = manager.create_reservation(1, 1, "2026-05-01", "2026-05-05")
    manager.update_reservation(res_id, status="Cancelled")

    new_id = manager.create_reservation(2, 1, "2026-05-02", "2026-05-04")
    assert new_id > res_id


def test_crud_and_update_self_exclusion(manager):
    """Create, read, update (without self-conflict), and delete work."""
    res_id = manager.create_reservation(1, 1, "2026-06-10", "2026-06-14", 2)
    record = manager.get_reservation_by_id(res_id)
    assert record is not None
    assert record["guest_name"] == "Asha Menon"
    assert record["room_number"] == "101"

    # Extending stay by 1 day on the same reservation must not self-conflict
    assert manager.update_reservation(
        res_id, guest_id=2, check_out_date="2026-06-15"
    )
    updated = manager.get_reservation_by_id(res_id)
    assert updated is not None
    assert updated["guest_name"] == "Ravi Nair"
    assert updated["check_out_date"] == "2026-06-15"

    # Creating a second reservation then updating it to overlap must fail
    res2 = manager.create_reservation(1, 1, "2026-06-20", "2026-06-22")
    with pytest.raises(ValueError, match="already booked"):
        manager.update_reservation(res2, check_in_date="2026-06-14")

    assert manager.delete_reservation(res2)
    assert manager.get_reservation_by_id(res2) is None
    assert len(manager.get_all_reservations()) == 1


def test_delete_restricted_when_payment_exists(manager):
    """Deleting a reservation with linked payments is blocked."""
    res_id = manager.create_reservation(1, 1, "2026-07-01", "2026-07-03")
    conn = sqlite3.connect(manager.db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute(
            "INSERT INTO payments "
            "(reservation_id, exchange_rate_id, payment_date, "
            "amount_original, currency_code, amount_inr, payment_method) "
            "VALUES (?, NULL, '2026-07-01', 5000.0, 'INR', 5000.0, 'UPI');",
            (res_id,),
        )
        conn.commit()
    finally:
        conn.close()

    with pytest.raises(ValueError, match="payment records are linked"):
        manager.delete_reservation(res_id)


def test_reference_data_queries(manager):
    """Reference data helpers return hotels, rooms, and guests."""
    assert len(manager.get_hotels()) == 1
    assert len(manager.get_rooms()) == 2
    assert len(manager.get_guests()) == 2


def test_update_room_updates_nightly_rate(manager):
    """Changing room updates nightly_rate_inr; same-room edits keep it."""
    conn = sqlite3.connect(manager.db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        new_room_id = conn.execute(
            "INSERT INTO rooms "
            "(hotel_id, room_number, room_type, capacity, base_rate_inr, "
            "status) VALUES (1, '103', 'Suite', 4, 9000.0, 'Active');"
        ).lastrowid
        conn.commit()
    finally:
        conn.close()

    res_id = manager.create_reservation(1, 1, "2026-08-01", "2026-08-04")
    initial = manager.get_reservation_by_id(res_id)
    assert initial is not None
    assert initial["nightly_rate_inr"] == 5000.0

    # Updating only dates/guest must preserve the existing nightly rate
    manager.update_reservation(
        res_id, guest_id=2, check_out_date="2026-08-05"
    )
    same_room = manager.get_reservation_by_id(res_id)
    assert same_room is not None
    assert same_room["room_id"] == 1
    assert same_room["nightly_rate_inr"] == 5000.0

    # Changing room_id must update nightly_rate_inr to the new room's rate
    manager.update_reservation(res_id, room_id=int(new_room_id))
    changed_room = manager.get_reservation_by_id(res_id)
    assert changed_room is not None
    assert changed_room["room_id"] == int(new_room_id)
    assert changed_room["nightly_rate_inr"] == 9000.0


def test_invalid_reservation_ids_and_fk_enforcement(manager):
    """Missing reservation IDs fail cleanly and FK enforcement is active."""
    assert manager.get_reservation_by_id(999) is None

    with pytest.raises(ValueError, match="does not exist"):
        manager.update_reservation(999, num_guests=1)

    with pytest.raises(ValueError, match="does not exist"):
        manager.delete_reservation(999)

    conn = manager._get_connection()
    try:
        fk_enabled = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
    finally:
        conn.close()
    assert fk_enabled == 1


def test_failed_update_leaves_reservation_unchanged(manager):
    """Failed update rolls back and preserves original reservation fields."""
    res_id = manager.create_reservation(1, 1, "2026-09-01", "2026-09-04", 1)
    with pytest.raises(ValueError, match="exceeds room capacity"):
        manager.update_reservation(
            res_id, check_out_date="2026-09-06", num_guests=5
        )

    after = manager.get_reservation_by_id(res_id)
    assert after is not None
    assert after["check_out_date"] == "2026-09-04"
    assert after["num_guests"] == 1


def test_cancel_reservation_normal_conditions(manager):
    """A reservation can be cancelled under normal conditions."""
    res_id = manager.create_reservation(1, 1, "2026-10-01", "2026-10-04", 1)
    assert manager.update_reservation(res_id, status="Cancelled") is True

    cancelled = manager.get_reservation_by_id(res_id)
    assert cancelled is not None
    assert cancelled["status"] == "Cancelled"
    assert cancelled["nightly_rate_inr"] == 5000.0


def test_cancel_overlapping_reservation_succeeds(manager):
    """Cancelling an overlapping reservation succeeds without room check."""
    res1 = manager.create_reservation(1, 1, "2026-11-10", "2026-11-15", 1)

    conn = sqlite3.connect(manager.db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        res2 = conn.execute(
            "INSERT INTO reservations "
            "(booking_ref, room_id, guest_id, check_in_date, check_out_date, "
            "num_guests, nightly_rate_inr, status) "
            "VALUES ('BK-OVL-1', 1, 2, '2026-11-12', '2026-11-16', 1, "
            "5000.0, 'Confirmed');"
        ).lastrowid
        conn.commit()
    finally:
        conn.close()

    assert manager.update_reservation(int(res2), status="Cancelled") is True

    updated_res2 = manager.get_reservation_by_id(int(res2))
    kept_res1 = manager.get_reservation_by_id(res1)
    assert updated_res2 is not None
    assert updated_res2["status"] == "Cancelled"
    assert kept_res1 is not None
    assert kept_res1["status"] == "Confirmed"


def test_cancel_reservation_when_room_in_maintenance(manager):
    """Cancelling an existing booking succeeds even if room is Maintenance."""
    res_id = manager.create_reservation(1, 1, "2026-12-01", "2026-12-03", 1)

    conn = sqlite3.connect(manager.db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute(
            "UPDATE rooms SET status = 'Maintenance' WHERE room_id = 1;"
        )
        conn.commit()
    finally:
        conn.close()

    assert manager.update_reservation(res_id, status="Cancelled") is True
    cancelled = manager.get_reservation_by_id(res_id)
    assert cancelled is not None
    assert cancelled["status"] == "Cancelled"


def test_invalid_status_guest_and_capacity_rejected(manager):
    """Invalid status, missing guest, and over-capacity bookings fail."""
    with pytest.raises(ValueError, match="Guest ID 999 does not exist"):
        manager.create_reservation(999, 1, "2026-12-05", "2026-12-07", 1)

    with pytest.raises(ValueError, match="exceeds room capacity"):
        manager.create_reservation(1, 1, "2026-12-05", "2026-12-07", 5)

    res_id = manager.create_reservation(1, 1, "2026-12-05", "2026-12-07", 1)
    with pytest.raises(ValueError, match="Invalid status"):
        manager.update_reservation(res_id, status="Archived")

    with pytest.raises(ValueError, match="Guest ID 999 does not exist"):
        manager.update_reservation(res_id, guest_id=999)
