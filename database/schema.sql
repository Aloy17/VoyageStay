-- VoyageStay: Hotel Reservation and Revenue Management System
-- SQLite 3NF Database Schema

PRAGMA foreign_keys = ON;

-- 1. Hotels operated by VoyageStay in Kochi, India
CREATE TABLE IF NOT EXISTS hotels (
    hotel_id INTEGER PRIMARY KEY AUTOINCREMENT,
    hotel_code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    location_area TEXT NOT NULL,
    address TEXT NOT NULL,
    city TEXT NOT NULL DEFAULT 'Kochi',
    star_rating INTEGER NOT NULL CHECK (star_rating BETWEEN 1 AND 5),
    phone TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 2. Individual rooms belonging to each hotel
-- ON DELETE RESTRICT prevents deleting a hotel that still has rooms.
CREATE TABLE IF NOT EXISTS rooms (
    room_id INTEGER PRIMARY KEY AUTOINCREMENT,
    hotel_id INTEGER NOT NULL,
    room_number TEXT NOT NULL,
    room_type TEXT NOT NULL CHECK (
        room_type IN ('Standard', 'Deluxe', 'Suite', 'Executive')
    ),
    capacity INTEGER NOT NULL CHECK (capacity > 0),
    base_rate_inr REAL NOT NULL CHECK (base_rate_inr > 0),
    status TEXT NOT NULL DEFAULT 'Active' CHECK (
        status IN ('Active', 'Maintenance')
    ),
    UNIQUE (hotel_id, room_number),
    FOREIGN KEY (hotel_id)
        REFERENCES hotels (hotel_id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE
);

-- 3. Guest master records
CREATE TABLE IF NOT EXISTS guests (
    guest_id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT NOT NULL,
    country TEXT NOT NULL,
    id_type TEXT NOT NULL CHECK (
        id_type IN ('Passport', 'Aadhaar', 'Driving License', 'Voter ID')
    ),
    id_number TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (id_type, id_number)
);

-- 4. Room reservations
-- Dates use ISO-8601 format (YYYY-MM-DD) so lexicographical comparisons work.
-- check_out_date > check_in_date enforces at least a 1-night stay.
-- Same-day turnover (existing.check_out_date == new.check_in_date) is
-- non-overlapping and will be validated in Python.
-- ON DELETE RESTRICT protects reservations from room or guest deletion.
CREATE TABLE IF NOT EXISTS reservations (
    reservation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_ref TEXT NOT NULL UNIQUE,
    room_id INTEGER NOT NULL,
    guest_id INTEGER NOT NULL,
    check_in_date TEXT NOT NULL CHECK (
        check_in_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
        AND date(check_in_date) IS check_in_date
    ),
    check_out_date TEXT NOT NULL CHECK (
        check_out_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
        AND date(check_out_date) IS check_out_date
    ),
    num_guests INTEGER NOT NULL CHECK (num_guests > 0),
    nightly_rate_inr REAL NOT NULL CHECK (nightly_rate_inr > 0),
    status TEXT NOT NULL DEFAULT 'Confirmed' CHECK (
        status IN ('Confirmed', 'CheckedIn', 'CheckedOut', 'Cancelled')
    ),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    CHECK (check_out_date > check_in_date),
    FOREIGN KEY (room_id)
        REFERENCES rooms (room_id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE,
    FOREIGN KEY (guest_id)
        REFERENCES guests (guest_id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE
);

-- Index to speed up room availability / overlap queries in Python
CREATE INDEX IF NOT EXISTS idx_reservations_room_dates
    ON reservations (room_id, check_in_date, check_out_date);

-- 5. Daily foreign-currency exchange rates (INR per 1 unit of foreign currency)
CREATE TABLE IF NOT EXISTS exchange_rates (
    rate_id INTEGER PRIMARY KEY AUTOINCREMENT,
    currency_code TEXT NOT NULL CHECK (
        length(currency_code) = 3
        AND currency_code = upper(currency_code)
        AND currency_code != 'INR'
    ),
    rate_date TEXT NOT NULL CHECK (
        rate_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
        AND date(rate_date) IS rate_date
    ),
    inr_per_unit REAL NOT NULL CHECK (inr_per_unit > 0),
    source TEXT NOT NULL DEFAULT 'Frankfurter API',
    fetched_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (currency_code, rate_date),
    -- Supports composite FK from payments to enforce currency consistency
    UNIQUE (rate_id, currency_code)
);

-- 6. Payments (supports multiple payments per reservation)
-- Preserves original payment amount and currency alongside settled INR value.
-- exchange_rate_id is NULL for INR payments and required for foreign currency.
-- Composite FK (exchange_rate_id, currency_code) ensures a foreign-currency
-- payment can only reference an exchange rate for that exact currency.
-- ON DELETE RESTRICT protects payment records from accidental deletion.
CREATE TABLE IF NOT EXISTS payments (
    payment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    reservation_id INTEGER NOT NULL,
    exchange_rate_id INTEGER,
    payment_date TEXT NOT NULL CHECK (
        payment_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
        AND date(payment_date) IS payment_date
    ),
    amount_original REAL NOT NULL CHECK (amount_original > 0),
    currency_code TEXT NOT NULL CHECK (
        length(currency_code) = 3
        AND currency_code = upper(currency_code)
    ),
    amount_inr REAL NOT NULL CHECK (amount_inr > 0),
    payment_method TEXT NOT NULL CHECK (
        payment_method IN ('Card', 'UPI', 'Bank Transfer', 'Cash')
    ),
    payment_status TEXT NOT NULL DEFAULT 'Completed' CHECK (
        payment_status IN ('Completed', 'Pending', 'Refunded')
    ),
    transaction_ref TEXT UNIQUE,
    CHECK (
        (currency_code = 'INR' AND exchange_rate_id IS NULL)
        OR (currency_code != 'INR' AND exchange_rate_id IS NOT NULL)
    ),
    FOREIGN KEY (reservation_id)
        REFERENCES reservations (reservation_id)
        ON DELETE RESTRICT
        ON UPDATE CASCADE,
    FOREIGN KEY (exchange_rate_id, currency_code)
        REFERENCES exchange_rates (rate_id, currency_code)
        ON DELETE RESTRICT
        ON UPDATE CASCADE
);
