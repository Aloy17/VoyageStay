"""VoyageStay Reservation Management CLI."""

import sqlite3
import sys

from src.reservation_manager import InvalidStayDatesError, ReservationManager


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
