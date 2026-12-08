"""VoyageStay Reservation Management System (OOP + CLI)."""

# ============================================================================
# Section A: Imports and constants
# ============================================================================

from datetime import date
from pathlib import Path
import re
import sqlite3
import sys
import uuid

ISO_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
VALID_STATUSES = ("Confirmed", "CheckedIn", "CheckedOut", "Cancelled")
DEFAULT_DB_PATH = Path(__file__).resolve().parent / "data" / "voyagestay.db"


# ============================================================================
# Section B: Custom exception
# ============================================================================


class InvalidStayDatesError(ValueError):
    """Raised when check-in or check-out dates are invalid."""


# ============================================================================
# Section C: ReservationManager class
# ============================================================================


class ReservationManager:
    """Manage hotel reservations and reference data in SQLite."""

    def __init__(self, db_path=None):
        if db_path is None:
            self.db_path = DEFAULT_DB_PATH
        else:
            self.db_path = Path(db_path)

    def _get_connection(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def validate_stay_dates(self, check_in_date, check_out_date):
        """Check YYYY-MM-DD format, calendar validity, and check_in < out."""
        if not isinstance(check_in_date, str) or not isinstance(
            check_out_date, str
        ):
            raise InvalidStayDatesError("Dates must be YYYY-MM-DD strings.")

        if not ISO_DATE_PATTERN.match(
            check_in_date
        ) or not ISO_DATE_PATTERN.match(check_out_date):
            raise InvalidStayDatesError("Dates must be in YYYY-MM-DD format.")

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
        conn,
        room_id,
        check_in_date,
        check_out_date,
        exclude_reservation_id=None,
    ):
        """Ensure room exists, is Active, and has no overlapping stays."""
        room = conn.execute(
            "SELECT room_id, room_number, capacity, base_rate_inr, status "
            "FROM rooms WHERE room_id = ?;",
            (room_id,),
        ).fetchone()
        if room is None:
            raise ValueError(f"Room ID {room_id} does not exist.")
        if room["status"] != "Active":
            raise ValueError(
                f"Room {room['room_number']} (ID {room_id}) is marked "
                f"'{room['status']}' and cannot be booked."
            )

        sql = (
            "SELECT reservation_id, booking_ref, check_in_date, "
            "check_out_date "
            "FROM reservations "
            "WHERE room_id = ? "
            "  AND status != 'Cancelled' "
            "  AND check_in_date < ? "
            "  AND check_out_date > ?"
        )
        params = [room_id, check_out_date, check_in_date]
        if exclude_reservation_id is not None:
            sql += " AND reservation_id != ?"
            params.append(exclude_reservation_id)
        sql += ";"

        conflict = conn.execute(sql, tuple(params)).fetchone()
        if conflict is not None:
            raise ValueError(
                f"Room ID {room_id} is already booked from "
                f"{conflict['check_in_date']} to {conflict['check_out_date']} "
                f"(Reservation ID {conflict['reservation_id']}, "
                f"Ref {conflict['booking_ref']})."
            )
        return room

    def create_reservation(
        self, guest_id, room_id, check_in_date, check_out_date, num_guests=1
    ):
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

    def get_all_reservations(self, limit=50):
        """Return reservations joined with guest, room, and hotel details."""
        conn = self._get_connection()
        try:
            sql = (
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
                rows = conn.execute(sql + " LIMIT ?;", (limit,)).fetchall()
            else:
                rows = conn.execute(sql + ";").fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()

    def get_reservation_by_id(self, reservation_id):
        """Return one reservation dictionary by ID, or None if not found."""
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
            if row is None:
                return None
            return dict(row)
        finally:
            conn.close()

    def update_reservation(
        self,
        reservation_id,
        room_id=None,
        guest_id=None,
        check_in_date=None,
        check_out_date=None,
        num_guests=None,
        status=None,
    ):
        """Update an existing reservation and recalculate room rate."""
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
            new_status = status if status is not None else existing["status"]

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

            if new_room_id != existing["room_id"]:
                new_nightly_rate = room["base_rate_inr"]
            else:
                new_nightly_rate = existing["nightly_rate_inr"]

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

    def delete_reservation(self, reservation_id):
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

    def get_hotels(self):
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

    def get_rooms(self, hotel_id=None):
        """Return rooms with hotel names, optionally filtered by hotel_id."""
        conn = self._get_connection()
        try:
            sql = (
                "SELECT rm.room_id, rm.hotel_id, h.name AS hotel_name, "
                "rm.room_number, rm.room_type, rm.capacity, "
                "rm.base_rate_inr, rm.status "
                "FROM rooms rm "
                "JOIN hotels h ON rm.hotel_id = h.hotel_id"
            )
            if hotel_id is not None:
                rows = conn.execute(
                    sql + " WHERE rm.hotel_id = ? ORDER BY rm.room_id;",
                    (hotel_id,),
                ).fetchall()
            else:
                rows = conn.execute(sql + " ORDER BY rm.room_id;").fetchall()
            return [dict(row) for row in rows]
        finally:
            conn.close()

    def get_guests(self, limit=50):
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


# ============================================================================
# Section D: CLI functions
# ============================================================================


def read_int(prompt, default=None):
    """Read an integer from input; returns None if input is invalid."""
    raw = input(prompt).strip()
    if raw == "" and default is not None:
        return default
    try:
        return int(raw)
    except ValueError:
        print("Invalid input: please enter a valid integer.")
        return None


def read_optional_int(prompt):
    """Read an optional integer; blank returns None."""
    raw = input(prompt).strip()
    if raw == "":
        return None
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(
            "Please enter a valid integer or leave blank."
        ) from exc


def print_reservation(res):
    """Print one reservation record in a readable line."""
    print(
        f"ID: {res['reservation_id']} | Ref: {res['booking_ref']} | "
        f"Guest: {res['guest_name']} (ID {res['guest_id']}) | "
        f"Hotel: {res['hotel_name']} | Room: {res['room_number']} "
        f"(ID {res['room_id']}) | {res['check_in_date']} to "
        f"{res['check_out_date']} | Guests: {res['num_guests']} | "
        f"Rate: INR {res['nightly_rate_inr']:.2f} | Status: {res['status']}"
    )


def add_reservation_cli(manager):
    """Prompt for details and create a reservation."""
    guest_id = read_int("Guest ID: ")
    if guest_id is None:
        return
    room_id = read_int("Room ID: ")
    if room_id is None:
        return
    check_in = input("Check-in date (YYYY-MM-DD): ").strip()
    check_out = input("Check-out date (YYYY-MM-DD): ").strip()
    num_guests = read_int("Number of guests [1]: ", default=1)
    if num_guests is None:
        return

    try:
        new_id = manager.create_reservation(
            guest_id, room_id, check_in, check_out, num_guests
        )
        print(f"Reservation created successfully with ID {new_id}.")
    except (InvalidStayDatesError, ValueError, sqlite3.Error) as exc:
        print(f"Could not create reservation: {exc}")


def view_all_reservations_cli(manager):
    """Display recent reservations."""
    limit = read_int("How many reservations to display [20]: ", default=20)
    if limit is None or limit <= 0:
        print("Limit must be a positive integer.")
        return

    rows = manager.get_all_reservations(limit=limit)
    if not rows:
        print("No reservations found.")
        return

    print(f"\nShowing {len(rows)} reservation(s) (newest first):")
    for row in rows:
        print_reservation(row)


def find_reservation_cli(manager):
    """Look up and display a single reservation by ID."""
    res_id = read_int("Reservation ID: ")
    if res_id is None:
        return

    row = manager.get_reservation_by_id(res_id)
    if row is None:
        print(f"No reservation found with ID {res_id}.")
        return
    print_reservation(row)


def update_reservation_cli(manager):
    """Prompt for updated fields and update an existing reservation."""
    res_id = read_int("Reservation ID to update: ")
    if res_id is None:
        return

    existing = manager.get_reservation_by_id(res_id)
    if existing is None:
        print(f"No reservation found with ID {res_id}.")
        return

    print("Current reservation:")
    print_reservation(existing)
    print("Leave a field blank to keep its current value.")

    try:
        new_room = read_optional_int(f"New Room ID [{existing['room_id']}]: ")
        new_guest = read_optional_int(
            f"New Guest ID [{existing['guest_id']}]: "
        )
        new_ci = input(
            f"New Check-in (YYYY-MM-DD) [{existing['check_in_date']}]: "
        ).strip()
        new_co = input(
            f"New Check-out (YYYY-MM-DD) [{existing['check_out_date']}]: "
        ).strip()
        new_guests = read_optional_int(
            f"New Number of guests [{existing['num_guests']}]: "
        )
        new_status = input(f"New Status [{existing['status']}]: ").strip()

        manager.update_reservation(
            reservation_id=res_id,
            room_id=new_room,
            guest_id=new_guest,
            check_in_date=new_ci or None,
            check_out_date=new_co or None,
            num_guests=new_guests,
            status=new_status or None,
        )
        print(f"Reservation ID {res_id} updated successfully.")
    except (InvalidStayDatesError, ValueError, sqlite3.Error) as exc:
        print(f"Could not update reservation: {exc}")


def delete_reservation_cli(manager):
    """Delete a reservation by ID."""
    res_id = read_int("Reservation ID to delete: ")
    if res_id is None:
        return

    try:
        manager.delete_reservation(res_id)
        print(f"Reservation ID {res_id} deleted successfully.")
    except (ValueError, sqlite3.Error) as exc:
        print(f"Could not delete reservation: {exc}")


def view_reference_data_cli(manager):
    """Display hotels, rooms, or guests."""
    print("\nReference Data:")
    print("  1. Hotels")
    print("  2. Rooms")
    print("  3. Guests")
    choice = input("Select reference table (1-3): ").strip()

    if choice == "1":
        for hotel in manager.get_hotels():
            print(
                f"ID: {hotel['hotel_id']} | {hotel['hotel_code']} | "
                f"{hotel['name']} | {hotel['location_area']} | "
                f"{hotel['star_rating']}* | {hotel['phone']}"
            )
    elif choice == "2":
        hotel_id = read_optional_int("Filter by Hotel ID (blank for all): ")
        for room in manager.get_rooms(hotel_id=hotel_id):
            print(
                f"ID: {room['room_id']} | {room['hotel_name']} | "
                f"Room {room['room_number']} ({room['room_type']}) | "
                f"Cap: {room['capacity']} | INR {room['base_rate_inr']:.2f} | "
                f"Status: {room['status']}"
            )
    elif choice == "3":
        limit = read_int("How many guests to display [20]: ", default=20)
        if limit is None or limit <= 0:
            print("Limit must be a positive integer.")
            return
        for guest in manager.get_guests(limit=limit):
            print(
                f"ID: {guest['guest_id']} | {guest['full_name']} | "
                f"{guest['email']} | {guest['phone']} | {guest['country']}"
            )
    else:
        print("Invalid reference data choice.")


def print_menu():
    """Print the main CLI menu."""
    print("\n=== VoyageStay Reservation Management ===")
    print("1. Add reservation")
    print("2. View all reservations")
    print("3. Find reservation by ID")
    print("4. Update reservation")
    print("5. Delete reservation")
    print("6. View reference data (hotels, rooms and guests)")
    print("7. Exit")


def main():
    """Run the interactive VoyageStay CLI loop."""
    manager = ReservationManager()
    if not manager.db_path.is_file():
        print(f"Database not found at {manager.db_path}.")
        print("Run seed.py first to create and populate the database.")
        return 1

    while True:
        print_menu()
        try:
            choice = input("Choose an option (1-7): ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting VoyageStay.")
            return 0

        if choice == "1":
            add_reservation_cli(manager)
        elif choice == "2":
            view_all_reservations_cli(manager)
        elif choice == "3":
            find_reservation_cli(manager)
        elif choice == "4":
            update_reservation_cli(manager)
        elif choice == "5":
            delete_reservation_cli(manager)
        elif choice == "6":
            try:
                view_reference_data_cli(manager)
            except ValueError as exc:
                print(f"Invalid input: {exc}")
        elif choice == "7":
            print("Goodbye.")
            return 0
        else:
            print("Invalid choice. Please enter a number from 1 to 7.")


if __name__ == "__main__":
    sys.exit(main())
