"""Seed the VoyageStay SQLite database with reproducible synthetic data."""

from datetime import date, timedelta
from pathlib import Path
import random
import sqlite3
import sys

from faker import Faker

RANDOM_SEED = 42
TARGET_RESERVATIONS = 3000
UNIQUE_GUEST_COUNT = 960
DUPLICATE_GUEST_COUNT = 70
INTENTIONAL_OVERLAPS = 30

SEASON_MONTHS = {
    "Winter": (12, 1, 2),
    "Summer": (3, 4, 5),
    "Monsoon": (6, 7, 8, 9),
    "Post-monsoon": (10, 11),
}

BASE_CURRENCIES = {
    "USD": 84.50,
    "EUR": 91.80,
    "GBP": 107.20,
    "AED": 23.00,
    "SGD": 62.90,
}

KOCHI_HOTELS = [
    (
        "VS-KOC-01",
        "VoyageStay Heritage Fort Kochi",
        "Fort Kochi",
        "14 Princess Street, Fort Kochi",
        "Kochi",
        5,
        "+91-484-2215101",
        "fortkochi@voyagestay.in",
    ),
    (
        "VS-KOC-02",
        "VoyageStay Marine Drive Bay",
        "Marine Drive",
        "88 Shanmugham Road, Marine Drive",
        "Kochi",
        5,
        "+91-484-2356202",
        "marinedrive@voyagestay.in",
    ),
    (
        "VS-KOC-03",
        "VoyageStay Harbour View",
        "Willingdon Island",
        "22 Bristow Road, Willingdon Island",
        "Kochi",
        4,
        "+91-484-2667303",
        "willingdon@voyagestay.in",
    ),
    (
        "VS-KOC-04",
        "VoyageStay InfoPark Suites",
        "Kakkanad",
        "45 Seaport-Airport Road, Kakkanad",
        "Kochi",
        4,
        "+91-484-2428404",
        "kakkanad@voyagestay.in",
    ),
    (
        "VS-KOC-05",
        "VoyageStay Grand Edappally",
        "Edappally",
        "110 NH Bypass, Edappally",
        "Kochi",
        4,
        "+91-484-2549505",
        "edappally@voyagestay.in",
    ),
    (
        "VS-KOC-06",
        "VoyageStay Backwater Transit",
        "Vyttila",
        "19 Sahodaran Ayyappan Road, Vyttila",
        "Kochi",
        3,
        "+91-484-2301606",
        "vyttila@voyagestay.in",
    ),
]

ROOM_SPECS = [
    ("Standard", 2, 3400.0, 4600.0),
    ("Deluxe", 2, 5200.0, 6800.0),
    ("Executive", 3, 7600.0, 9600.0),
    ("Suite", 4, 11500.0, 15500.0),
]

ID_TYPES = ("Passport", "Aadhaar", "Driving License", "Voter ID")
GUEST_COUNTRIES = [
    "India",
    "India",
    "India",
    "India",
    "United States",
    "United Kingdom",
    "United Arab Emirates",
    "Germany",
    "Singapore",
    "Australia",
]


def get_season(month: int) -> str:
    """Return the project-specific season name for a check-in month."""
    for season, months in SEASON_MONTHS.items():
        if month in months:
            return season
    raise ValueError(f"Invalid month: {month}")


def database_has_records(conn: sqlite3.Connection) -> dict[str, int]:
    """Return existing row counts for any non-empty core table."""
    tables = (
        "hotels",
        "rooms",
        "guests",
        "reservations",
        "payments",
        "exchange_rates",
    )
    counts: dict[str, int] = {}
    for table in tables:
        row = conn.execute(f"SELECT COUNT(*) FROM {table};").fetchone()
        if row and row[0] > 0:
            counts[table] = int(row[0])
    return counts


def build_rooms(rng: random.Random) -> list[tuple]:
    """Generate 20 rooms per hotel (120 rooms total)."""
    rooms: list[tuple] = []
    for hotel_id in range(1, len(KOCHI_HOTELS) + 1):
        for floor in (1, 2):
            for idx in range(1, 11):
                room_num = f"{floor}{idx:02d}"
                if idx <= 4:
                    spec = ROOM_SPECS[0]
                elif idx <= 7:
                    spec = ROOM_SPECS[1]
                elif idx <= 9:
                    spec = ROOM_SPECS[2]
                else:
                    spec = ROOM_SPECS[3]
                room_type, capacity, low_rate, high_rate = spec
                rate = round(rng.uniform(low_rate, high_rate), -2)
                status = "Maintenance" if rng.random() < 0.04 else "Active"
                rooms.append(
                    (hotel_id, room_num, room_type, capacity, rate, status)
                )
    return rooms


def _make_id_number(rng: random.Random, id_type: str, seq: int) -> str:
    """Create a deterministic, unique-by-sequence government ID string."""
    if id_type == "Passport":
        return f"P{rng.randint(100000, 999999)}{seq:04d}"
    if id_type == "Aadhaar":
        return f"{rng.randint(2000, 9999)}-{rng.randint(1000, 9999)}-{seq:04d}"
    if id_type == "Driving License":
        return f"KL07-{rng.randint(2015, 2025)}-{seq:06d}"
    return f"VTR-{rng.randint(100, 999)}-{seq:05d}"


def build_guests(fake: Faker, rng: random.Random) -> list[tuple]:
    """Generate unique guests plus intentional duplicates and dirty fields."""
    guests: list[tuple] = []
    used_emails: set[str] = set()

    for seq in range(1, UNIQUE_GUEST_COUNT + 1):
        full_name = fake.name()
        base_slug = full_name.lower().replace(" ", ".").replace("'", "")
        email = f"{base_slug}.{seq}@example.com"
        used_emails.add(email)

        phone = f"+91-9{rng.randint(100000000, 999999999)}"
        country = rng.choice(GUEST_COUNTRIES)
        id_type = rng.choice(ID_TYPES)
        id_number = _make_id_number(rng, id_type, seq)

        # Inject a small number of incomplete or inconsistent fields
        if seq % 45 == 0:
            phone = ""
        elif seq % 55 == 0:
            phone = "N/A"
        if seq % 40 == 0 and country == "India":
            country = rng.choice(["india", "IND", ""])
        if seq % 50 == 0:
            full_name = f"  {full_name.lower()}  "

        guests.append((full_name, email, phone, country, id_type, id_number))

    # Create duplicate guest records sharing name, phone, and country
    for dup_idx in range(DUPLICATE_GUEST_COUNT):
        orig = guests[dup_idx]
        orig_name, orig_email, orig_phone, orig_country, orig_id_type, _ = orig
        alt_id_types = [t for t in ID_TYPES if t != orig_id_type]
        dup_id_type = rng.choice(alt_id_types)
        dup_id_num = _make_id_number(
            rng, dup_id_type, UNIQUE_GUEST_COUNT + dup_idx + 1
        )
        local, domain = orig_email.split("@")
        dup_email = f"{local}+dup{dup_idx + 1}@{domain}".upper()
        while dup_email.lower() in used_emails:
            dup_email = f"{local}.alt{dup_idx + 1}@{domain}"
        used_emails.add(dup_email.lower())

        dup_name = (
            orig_name.strip().lower() if dup_idx % 2 == 0 else orig_name
        )
        guests.append(
            (
                dup_name,
                dup_email,
                orig_phone if orig_phone else "+91-9847000000",
                orig_country if orig_country else "India",
                dup_id_type,
                dup_id_num,
            )
        )

    return guests


def build_exchange_rates(
    rng: random.Random,
    start_date: date,
    end_date: date,
) -> tuple[list[tuple], dict[tuple[str, str], float]]:
    """Generate daily exchange rates (INR per 1 foreign unit)."""
    rows: list[tuple] = []
    rate_lookup: dict[tuple[str, str], float] = {}
    current_rates = dict(BASE_CURRENCIES)

    day = start_date
    while day <= end_date:
        day_str = day.isoformat()
        for currency, prev in current_rates.items():
            delta = rng.uniform(-0.35, 0.35)
            new_rate = round(max(1.0, prev + delta), 4)
            current_rates[currency] = new_rate
            rows.append((currency, day_str, new_rate, "Synthetic Reference"))
            rate_lookup[(currency, day_str)] = new_rate
        day += timedelta(days=1)

    return rows, rate_lookup


def _dates_overlap(
    start_a: date,
    end_a: date,
    start_b: date,
    end_b: date,
) -> bool:
    """Return True if two stays overlap (same-day turnover is allowed)."""
    return start_a < end_b and end_a > start_b


def build_reservations(
    rng: random.Random,
    rooms: list[tuple],
    guest_count: int,
    start_date: date,
    end_date: date,
) -> list[tuple]:
    """Generate 3,000 reservations across all seasons with some overlaps."""
    reservations: list[tuple] = []
    active_room_ids = [
        idx for idx, room in enumerate(rooms, start=1) if room[5] == "Active"
    ]
    room_bookings: dict[int, list[tuple[date, date]]] = {
        idx: [] for idx in active_room_ids
    }
    total_days = (end_date - start_date).days
    statuses = ("Confirmed", "CheckedIn", "CheckedOut", "Cancelled")
    status_weights = (0.20, 0.10, 0.60, 0.10)

    clean_target = TARGET_RESERVATIONS - INTENTIONAL_OVERLAPS

    # 1. Generate non-overlapping reservations on Active rooms only
    seq = 1
    while len(reservations) < clean_target:
        room_id = rng.choice(active_room_ids)
        check_in = start_date + timedelta(days=rng.randint(0, total_days - 7))
        nights = rng.randint(1, 6)
        check_out = check_in + timedelta(days=nights)

        has_conflict = any(
            _dates_overlap(check_in, check_out, s, e)
            for s, e in room_bookings[room_id]
        )
        if has_conflict:
            continue

        room_bookings[room_id].append((check_in, check_out))
        _, _, _, capacity, base_rate, _ = rooms[room_id - 1]
        guest_id = rng.randint(1, guest_count)
        num_guests = rng.randint(1, capacity)
        nightly_rate = round(base_rate * rng.uniform(0.90, 1.20), 2)
        status = rng.choices(statuses, weights=status_weights, k=1)[0]

        reservations.append(
            (
                f"VS-2026-{seq:04d}",
                room_id,
                guest_id,
                check_in.isoformat(),
                check_out.isoformat(),
                num_guests,
                nightly_rate,
                status,
            )
        )
        seq += 1

    # 2. Intentionally add overlapping active reservations for Pandas cleaning
    active_candidates = [
        r for r in reservations if r[7] != "Cancelled"
    ]
    rng.shuffle(active_candidates)
    added_overlaps = 0
    for base_res in active_candidates:
        if added_overlaps >= INTENTIONAL_OVERLAPS:
            break
        _, room_id, _, ci_str, co_str, _, _, _ = base_res
        base_ci = date.fromisoformat(ci_str)
        base_co = date.fromisoformat(co_str)
        overlap_ci = base_ci
        if (base_co - base_ci).days > 1:
            overlap_ci = base_ci + timedelta(days=1)
        overlap_co = overlap_ci + timedelta(days=rng.randint(1, 3))

        _, _, _, capacity, base_rate, _ = rooms[room_id - 1]
        guest_id = rng.randint(1, guest_count)
        num_guests = rng.randint(1, capacity)
        nightly_rate = round(base_rate * rng.uniform(0.95, 1.15), 2)

        reservations.append(
            (
                f"VS-2026-{seq:04d}",
                room_id,
                guest_id,
                overlap_ci.isoformat(),
                overlap_co.isoformat(),
                num_guests,
                nightly_rate,
                "Confirmed",
            )
        )
        seq += 1
        added_overlaps += 1

    return reservations


def build_payments(
    rng: random.Random,
    reservations: list[tuple],
    rate_id_map: dict[tuple[str, str], tuple[int, float]],
) -> list[tuple]:
    """Generate mixed-currency payments (single and split) for reservations."""
    payments: list[tuple] = []
    currencies = ("INR", "USD", "EUR", "GBP", "AED", "SGD")
    currency_weights = (0.70, 0.10, 0.06, 0.05, 0.05, 0.04)
    methods = ("Card", "UPI", "Bank Transfer", "Cash")
    txn_seq = 1

    for res_id, res in enumerate(reservations, start=1):
        _, _, _, ci_str, co_str, _, nightly_rate, res_status = res
        ci_date = date.fromisoformat(ci_str)
        co_date = date.fromisoformat(co_str)
        nights = (co_date - ci_date).days
        total_inr = round(nights * nightly_rate, 2)

        if res_status == "Cancelled" and rng.random() < 0.65:
            continue

        split = res_status != "Cancelled" and rng.random() < 0.15
        portions = (0.40, 0.60) if split else (1.0,)

        for idx, fraction in enumerate(portions):
            amount_inr = round(total_inr * fraction, 2)
            if amount_inr <= 0:
                amount_inr = 1.0

            pay_date = ci_date if idx == 0 else co_date
            pay_date_str = pay_date.isoformat()

            currency = rng.choices(
                currencies, weights=currency_weights, k=1
            )[0]
            if currency == "INR":
                exchange_rate_id = None
                amount_original = amount_inr
            else:
                rate_id, inr_per_unit = rate_id_map[(currency, pay_date_str)]
                exchange_rate_id = rate_id
                amount_original = round(amount_inr / inr_per_unit, 2)
                if amount_original <= 0:
                    amount_original = 0.01

            method = rng.choice(methods)
            if currency != "INR" and method == "UPI":
                method = "Card"

            if res_status == "Cancelled":
                pay_status = "Refunded"
            elif res_status == "Confirmed" and rng.random() < 0.15:
                pay_status = "Pending"
            else:
                pay_status = "Completed"

            txn_ref = None
            if method != "Cash" or rng.random() < 0.50:
                txn_ref = f"TXN-{txn_seq:06d}"
                txn_seq += 1

            payments.append(
                (
                    res_id,
                    exchange_rate_id,
                    pay_date_str,
                    amount_original,
                    currency,
                    amount_inr,
                    method,
                    pay_status,
                    txn_ref,
                )
            )

    return payments


def print_report_and_verify(conn: sqlite3.Connection) -> bool:
    """Print dataset counts, quality metrics, and integrity checks."""
    counts = {}
    for table in (
        "hotels",
        "rooms",
        "guests",
        "reservations",
        "payments",
        "exchange_rates",
    ):
        counts[table] = conn.execute(
            f"SELECT COUNT(*) FROM {table};"
        ).fetchone()[0]

    print("\n--- Seeded Record Counts ---")
    for table, count in counts.items():
        print(f"  {table}: {count}")

    dup_groups = conn.execute(
        "SELECT COUNT(*) FROM ("
        "  SELECT LOWER(TRIM(full_name)) AS norm_name, phone "
        "  FROM guests "
        "  WHERE phone NOT IN ('', 'N/A') "
        "  GROUP BY norm_name, phone "
        "  HAVING COUNT(*) > 1"
        ");"
    ).fetchone()[0]

    overlap_pairs = conn.execute(
        "SELECT COUNT(*) FROM reservations r1 "
        "JOIN reservations r2 "
        "  ON r1.room_id = r2.room_id "
        " AND r1.reservation_id < r2.reservation_id "
        "WHERE r1.status != 'Cancelled' "
        "  AND r2.status != 'Cancelled' "
        "  AND r1.check_in_date < r2.check_out_date "
        "  AND r1.check_out_date > r2.check_in_date;"
    ).fetchone()[0]

    season_rows = conn.execute(
        "SELECT CASE "
        "  WHEN CAST(strftime('%m', check_in_date) AS INTEGER) IN (12, 1, 2) "
        "    THEN 'Winter' "
        "  WHEN CAST(strftime('%m', check_in_date) AS INTEGER) IN (3, 4, 5) "
        "    THEN 'Summer' "
        "  WHEN CAST(strftime('%m', check_in_date) AS INTEGER) IN (6, 7, 8, 9)"
        "    THEN 'Monsoon' "
        "  ELSE 'Post-monsoon' END AS season, COUNT(*) "
        "FROM reservations GROUP BY season;"
    ).fetchall()

    currency_rows = conn.execute(
        "SELECT currency_code, COUNT(*) FROM payments "
        "GROUP BY currency_code ORDER BY COUNT(*) DESC;"
    ).fetchall()

    print("\n--- Data Quality & Distribution Summary ---")
    print(f"  Duplicate guest groups: {dup_groups}")
    print(f"  Overlapping reservation pairs: {overlap_pairs}")
    print("  Reservations by season:")
    for season, cnt in season_rows:
        print(f"    {season}: {cnt}")
    print("  Payments by currency:")
    for curr, cnt in currency_rows:
        print(f"    {curr}: {cnt}")

    fk_violations = conn.execute("PRAGMA foreign_key_check;").fetchall()
    bad_res_refs = conn.execute(
        "SELECT COUNT(*) FROM reservations r "
        "LEFT JOIN rooms rm ON r.room_id = rm.room_id "
        "LEFT JOIN guests g ON r.guest_id = g.guest_id "
        "WHERE rm.room_id IS NULL OR g.guest_id IS NULL;"
    ).fetchone()[0]
    bad_pay_refs = conn.execute(
        "SELECT COUNT(*) FROM payments p "
        "LEFT JOIN reservations r ON p.reservation_id = r.reservation_id "
        "WHERE r.reservation_id IS NULL;"
    ).fetchone()[0]
    bad_curr_refs = conn.execute(
        "SELECT COUNT(*) FROM payments p "
        "JOIN exchange_rates er ON p.exchange_rate_id = er.rate_id "
        "WHERE p.currency_code != er.currency_code;"
    ).fetchone()[0]
    maintenance_res = conn.execute(
        "SELECT COUNT(*) FROM reservations r "
        "JOIN rooms rm ON r.room_id = rm.room_id "
        "WHERE rm.status = 'Maintenance';"
    ).fetchone()[0]

    checks_ok = (
        counts["hotels"] == 6
        and counts["reservations"] == TARGET_RESERVATIONS
        and counts["guests"] >= 1000
        and len(fk_violations) == 0
        and bad_res_refs == 0
        and bad_pay_refs == 0
        and bad_curr_refs == 0
        and maintenance_res == 0
    )

    print("\n--- Integrity Verification ---")
    print(f"  Hotels == 6: {counts['hotels'] == 6}")
    print(f"  Reservations == 3000: {counts['reservations'] == 3000}")
    print(f"  Guests >= 1000: {counts['guests'] >= 1000}")
    print(f"  Reservations in Maintenance rooms: {maintenance_res}")
    print(f"  Foreign key violations: {len(fk_violations)}")
    print(f"  Orphan reservations: {bad_res_refs}")
    print(f"  Orphan payments: {bad_pay_refs}")
    print(f"  Currency mismatches: {bad_curr_refs}")
    return checks_ok


def seed_database() -> int:
    """Create and seed data/voyagestay.db inside a single transaction."""
    project_root = Path(__file__).resolve().parent
    schema_path = project_root / "database" / "schema.sql"
    db_path = project_root / "data" / "voyagestay.db"

    if not schema_path.is_file():
        print(f"ERROR: Schema file not found at {schema_path}")
        return 1

    db_path.parent.mkdir(parents=True, exist_ok=True)
    schema_sql = schema_path.read_text(encoding="utf-8")

    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.executescript(schema_sql)

        existing = database_has_records(conn)
        if existing:
            print(
                f"STOPPED: Database '{db_path}' already contains records: "
                f"{existing}."
            )
            print(
                "To avoid duplicating data, seeding was aborted. "
                "Remove the database manually only if you intend a fresh seed."
            )
            return 0

        rng = random.Random(RANDOM_SEED)
        fake = Faker("en_IN")
        fake.seed_instance(RANDOM_SEED)

        start_date = date(2025, 12, 1)
        end_date = date(2026, 11, 30)
        rate_end_date = date(2026, 12, 15)

        rooms = build_rooms(rng)
        guests = build_guests(fake, rng)
        exchange_rates, _ = build_exchange_rates(
            rng, start_date, rate_end_date
        )
        reservations = build_reservations(
            rng, rooms, len(guests), start_date, end_date
        )

        with conn:
            conn.executemany(
                "INSERT INTO hotels "
                "(hotel_code, name, location_area, address, city, "
                "star_rating, phone, email) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?);",
                KOCHI_HOTELS,
            )
            conn.executemany(
                "INSERT INTO rooms "
                "(hotel_id, room_number, room_type, capacity, "
                "base_rate_inr, status) "
                "VALUES (?, ?, ?, ?, ?, ?);",
                rooms,
            )
            conn.executemany(
                "INSERT INTO guests "
                "(full_name, email, phone, country, id_type, id_number) "
                "VALUES (?, ?, ?, ?, ?, ?);",
                guests,
            )
            conn.executemany(
                "INSERT INTO exchange_rates "
                "(currency_code, rate_date, inr_per_unit, source) "
                "VALUES (?, ?, ?, ?);",
                exchange_rates,
            )

            rate_rows = conn.execute(
                "SELECT rate_id, currency_code, rate_date, inr_per_unit "
                "FROM exchange_rates;"
            ).fetchall()
            rate_id_map = {
                (curr, r_date): (rate_id, val)
                for rate_id, curr, r_date, val in rate_rows
            }
            payments = build_payments(rng, reservations, rate_id_map)

            conn.executemany(
                "INSERT INTO reservations "
                "(booking_ref, room_id, guest_id, check_in_date, "
                "check_out_date, num_guests, nightly_rate_inr, status) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?);",
                reservations,
            )
            conn.executemany(
                "INSERT INTO payments "
                "(reservation_id, exchange_rate_id, payment_date, "
                "amount_original, currency_code, amount_inr, "
                "payment_method, payment_status, transaction_ref) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);",
                payments,
            )

        print(f"SUCCESS: Seeded database at {db_path}")
        return 0 if print_report_and_verify(conn) else 1
    except sqlite3.Error as exc:
        conn.rollback()
        print(f"ERROR: Database seeding failed and rolled back: {exc}")
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(seed_database())
