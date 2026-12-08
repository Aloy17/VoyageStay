"""Reservation management logic for the VoyageStay application."""

from datetime import date
from pathlib import Path
import re
import sqlite3
import uuid

ISO_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
VALID_STATUSES = ("Confirmed", "CheckedIn", "CheckedOut", "Cancelled")
DEFAULT_DB_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "voyagestay.db"
)


class InvalidStayDatesError(ValueError):
    """Raised when check-in or check-out dates are invalid."""


class ReservationManager:
    """Manage hotel reservations and reference data in SQLite."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        """Initialize the manager with the SQLite database path."""
        self.db_path = (
            Path(db_path) if db_path is not None else DEFAULT_DB_PATH
        )

    def _get_connection(self) -> sqlite3.Connection:
        """Open a SQLite connection with foreign-key enforcement enabled."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    @staticmethod
    def validate_stay_dates(
        check_in_date: str,
        check_out_date: str,
    ) -> tuple[date, date]:
        """Validate ISO YYYY-MM-DD calendar dates and ensure check_in < out."""
        if not (
            isinstance(check_in_date, str)
            and isinstance(check_out_date, str)
            and ISO_DATE_PATTERN.match(check_in_date)
            and ISO_DATE_PATTERN.match(check_out_date)
        ):
            raise InvalidStayDatesError(
                "Dates must be in YYYY-MM-DD format."
            )

        try:
            check_in = date.fromisoformat(check_in_date)
            check_out = date.fromisoformat(check_out_date)
        except ValueError as exc:
            raise InvalidStayDatesError(
                f"Invalid calendar date: {exc}"
            ) from exc

        if check_in >= check_out:
            raise InvalidStayDatesError(
                "Check-in date must be earlier than check-out date."
            )

        return check_in, check_out

    def _check_room_availability(
        self,
        conn: sqlite3.Connection,
        room_id: int,
        check_in_date: str,
        check_out_date: str,
        exclude_reservation_id: int | None = None,
    ) -> sqlite3.Row:
        """Verify room exists, is Active, and has no overlapping stays."""
        room = conn.execute(
            "SELECT room_id, room_number, capacity, base_rate_inr, status "
            "FROM rooms WHERE room_id = ?;",
            (room_id,),
        ).fetchone()
        if room is None:
            raise ValueError(f"Room ID {room_id} does not exist.")
        if room["status"] != "Active":
            raise ValueError(
                f"Room {room['room_number']} (ID {room_id}) is currently "
                f"marked '{room['status']}' and cannot be booked."
            )

        query = (
            "SELECT reservation_id, booking_ref, check_in_date, "
            "check_out_date "
            "FROM reservations "
            "WHERE room_id = ? "
            "  AND status != 'Cancelled' "
            "  AND check_in_date < ? "
            "  AND check_out_date > ?"
        )
        params: list[object] = [room_id, check_out_date, check_in_date]
        if exclude_reservation_id is not None:
            query += " AND reservation_id != ?"
            params.append(exclude_reservation_id)
        query += ";"

        conflict = conn.execute(query, tuple(params)).fetchone()
        if conflict is not None:
            raise ValueError(
                f"Room ID {room_id} is already booked from "
                f"{conflict['check_in_date']} to {conflict['check_out_date']} "
                f"(Reservation ID {conflict['reservation_id']}, "
                f"Ref {conflict['booking_ref']})."
            )
        return room

    def create_reservation(
        self,
        guest_id: int,
        room_id: int,
        check_in_date: str,
        check_out_date: str,
        num_guests: int = 1,
    ) -> int:
        """Validate inputs, check availability, and insert a reservation."""
        self.validate_stay_dates(check_in_date, check_out_date)
        if num_guests <= 0:
            raise ValueError("Number of guests must be at least 1.")

        conn = self._get_connection()
        try:
            guest = conn.execute(
                "SELECT guest_id FROM guests WHERE guest_id = ?;",
                (guest_id,),
            ).fetchone()
            if guest is None:
                raise ValueError(f"Guest ID {guest_id} does not exist.")

            room = self._check_room_availability(
                conn, room_id, check_in_date, check_out_date
            )
            if num_guests > room["capacity"]:
                raise ValueError(
                    f"Number of guests ({num_guests}) exceeds room "
                    f"capacity ({room['capacity']})."
                )

            booking_ref = f"VS-{uuid.uuid4().hex[:8].upper()}"
            cursor = conn.execute(
                "INSERT INTO reservations "
                "(booking_ref, room_id, guest_id, check_in_date, "
                "check_out_date, num_guests, nightly_rate_inr, status) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, 'Confirmed');",
                (
                    booking_ref,
                    room_id,
                    guest_id,
                    check_in_date,
                    check_out_date,
                    num_guests,
                    room["base_rate_inr"],
                ),
            )
            conn.commit()
            return int(cursor.lastrowid)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def get_all_reservations(self, limit: int | None = 50) -> list[dict]:
        """Return reservations joined with guest, room, and hotel info."""
        conn = self._get_connection()
        try:
            query = (
                "SELECT r.reservation_id, r.booking_ref, r.guest_id, "
                "g.full_name AS guest_name, h.name AS hotel_name, "
                "r.room_id, rm.room_number, r.check_in_date, "
                "r.check_out_date, r.num_guests, r.nightly_rate_inr, "
                "r.status "
                "FROM reservations r "
                "JOIN guests g ON r.guest_id = g.guest_id "
                "JOIN rooms rm ON r.room_id = rm.room_id "
                "JOIN hotels h ON rm.hotel_id = h.hotel_id "
                "ORDER BY r.reservation_id DESC"
            )
            if limit is not None:
                query += " LIMIT ?;"
                rows = conn.execute(query, (limit,)).fetchall()
            else:
                query += ";"
                rows = conn.execute(query).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()

    def get_reservation_by_id(self, reservation_id: int) -> dict | None:
        """Return a single reservation by ID, or None if not found."""
        conn = self._get_connection()
        try:
            row = conn.execute(
                "SELECT r.reservation_id, r.booking_ref, r.guest_id, "
                "g.full_name AS guest_name, h.name AS hotel_name, "
                "r.room_id, rm.room_number, r.check_in_date, "
                "r.check_out_date, r.num_guests, r.nightly_rate_inr, "
                "r.status "
                "FROM reservations r "
                "JOIN guests g ON r.guest_id = g.guest_id "
                "JOIN rooms rm ON r.room_id = rm.room_id "
                "JOIN hotels h ON rm.hotel_id = h.hotel_id "
                "WHERE r.reservation_id = ?;",
                (reservation_id,),
            ).fetchone()
            return dict(row) if row is not None else None
        finally:
            conn.close()

    def update_reservation(
        self,
        reservation_id: int,
        room_id: int | None = None,
        guest_id: int | None = None,
        check_in_date: str | None = None,
        check_out_date: str | None = None,
        num_guests: int | None = None,
        status: str | None = None,
    ) -> bool:
        """Update an existing reservation after validating dates and room."""
        conn = self._get_connection()
        try:
            existing = conn.execute(
                "SELECT * FROM reservations WHERE reservation_id = ?;",
                (reservation_id,),
            ).fetchone()
            if existing is None:
                raise ValueError(
                    f"Reservation ID {reservation_id} does not exist."
                )

            new_room_id = (
                room_id if room_id is not None else existing["room_id"]
            )
            new_guest_id = (
                guest_id if guest_id is not None else existing["guest_id"]
            )
            new_check_in = (
                check_in_date
                if check_in_date is not None
                else existing["check_in_date"]
            )
            new_check_out = (
                check_out_date
                if check_out_date is not None
                else existing["check_out_date"]
            )
            new_num_guests = (
                num_guests
                if num_guests is not None
                else existing["num_guests"]
            )
            new_status = (
                status if status is not None else existing["status"]
            )

            self.validate_stay_dates(new_check_in, new_check_out)
            if new_num_guests <= 0:
                raise ValueError("Number of guests must be at least 1.")
            if new_status not in VALID_STATUSES:
                raise ValueError(
                    f"Invalid status '{new_status}'. "
                    f"Choose from: {', '.join(VALID_STATUSES)}."
                )

            guest = conn.execute(
                "SELECT guest_id FROM guests WHERE guest_id = ?;",
                (new_guest_id,),
            ).fetchone()
            if guest is None:
                raise ValueError(f"Guest ID {new_guest_id} does not exist.")

            room = self._check_room_availability(
                conn,
                new_room_id,
                new_check_in,
                new_check_out,
                exclude_reservation_id=reservation_id,
            )
            if new_num_guests > room["capacity"]:
                raise ValueError(
                    f"Number of guests ({new_num_guests}) exceeds room "
                    f"capacity ({room['capacity']})."
                )

            new_nightly_rate = (
                room["base_rate_inr"]
                if new_room_id != existing["room_id"]
                else existing["nightly_rate_inr"]
            )

            conn.execute(
                "UPDATE reservations "
                "SET room_id = ?, guest_id = ?, check_in_date = ?, "
                "    check_out_date = ?, num_guests = ?, "
                "    nightly_rate_inr = ?, status = ? "
                "WHERE reservation_id = ?;",
                (
                    new_room_id,
                    new_guest_id,
                    new_check_in,
                    new_check_out,
                    new_num_guests,
                    new_nightly_rate,
                    new_status,
                    reservation_id,
                ),
            )
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def delete_reservation(self, reservation_id: int) -> bool:
        """Delete a reservation by ID, respecting payment FK restrictions."""
        conn = self._get_connection()
        try:
            existing = conn.execute(
                "SELECT reservation_id FROM reservations "
                "WHERE reservation_id = ?;",
                (reservation_id,),
            ).fetchone()
            if existing is None:
                raise ValueError(
                    f"Reservation ID {reservation_id} does not exist."
                )

            conn.execute(
                "DELETE FROM reservations WHERE reservation_id = ?;",
                (reservation_id,),
            )
            conn.commit()
            return True
        except sqlite3.IntegrityError as exc:
            conn.rollback()
            raise ValueError(
                f"Cannot delete reservation ID {reservation_id} because "
                "payment records are linked to it."
            ) from exc
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def get_hotels(self) -> list[dict]:
        """Return all hotels ordered by hotel_id."""
        conn = self._get_connection()
        try:
            rows = conn.execute(
                "SELECT hotel_id, hotel_code, name, location_area, "
                "star_rating, phone FROM hotels ORDER BY hotel_id;"
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()

    def get_rooms(self, hotel_id: int | None = None) -> list[dict]:
        """Return rooms with hotel names, optionally filtered by hotel_id."""
        conn = self._get_connection()
        try:
            query = (
                "SELECT rm.room_id, rm.hotel_id, h.name AS hotel_name, "
                "rm.room_number, rm.room_type, rm.capacity, "
                "rm.base_rate_inr, rm.status "
                "FROM rooms rm "
                "JOIN hotels h ON rm.hotel_id = h.hotel_id"
            )
            if hotel_id is not None:
                query += " WHERE rm.hotel_id = ? ORDER BY rm.room_id;"
                rows = conn.execute(query, (hotel_id,)).fetchall()
            else:
                query += " ORDER BY rm.room_id;"
                rows = conn.execute(query).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()

    def get_guests(self, limit: int = 50) -> list[dict]:
        """Return guest records ordered by guest_id."""
        conn = self._get_connection()
        try:
            rows = conn.execute(
                "SELECT guest_id, full_name, email, phone, country "
                "FROM guests ORDER BY guest_id LIMIT ?;",
                (limit,),
            ).fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()
