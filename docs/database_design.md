# VoyageStay Database Design & 3NF Justification

## 1. Overview

VoyageStay operates six hotels across Kochi, India. The SQLite database is
structured into six normalized tables (`hotels`, `rooms`, `guests`,
`reservations`, `payments`, and `exchange_rates`) with strict referential
integrity (`PRAGMA foreign_keys = ON;`) and `CHECK` constraints to prevent
invalid domain values.

---

## 2. Entities, Keys, and Purpose

| Table | Purpose | Primary Key | Foreign Keys |
| :--- | :--- | :--- | :--- |
| `hotels` | Stores the six Kochi hotel properties and contact details. | `hotel_id` | None |
| `rooms` | Stores physical rooms per hotel, capacity, and base INR rate. | `room_id` | `hotel_id -> hotels(hotel_id)` |
| `guests` | Stores guest master records and government ID details. | `guest_id` | None |
| `reservations` | Records room bookings, ISO dates, and agreed nightly rate. | `reservation_id` | `room_id -> rooms(room_id)`, `guest_id -> guests(guest_id)` |
| `exchange_rates` | Stores daily foreign-currency rates as INR per 1 foreign unit. | `rate_id` | None |
| `payments` | Records one or more payments per reservation in original currency and INR. | `payment_id` | `reservation_id -> reservations(reservation_id)`, `(exchange_rate_id, currency_code) -> exchange_rates(rate_id, currency_code)` |

---

## 3. Relationships and Cardinalities

1. **`hotels` to `rooms` (1 : N)**
   - One hotel has many rooms; each room belongs to exactly one hotel.
   - `UNIQUE (hotel_id, room_number)` allows room numbers like `101` to exist in multiple hotels without collision.
2. **`rooms` to `reservations` (1 : N)**
   - One room can have many reservations over time; each reservation is for one specific room.
3. **`guests` to `reservations` (1 : N)**
   - One guest can make many reservations; each reservation belongs to one primary guest.
4. **`reservations` to `payments` (1 : N)**
   - One reservation can have multiple payments (e.g., advance deposit + checkout settlement, or split payments). Each payment belongs to one reservation.
5. **`exchange_rates` to `payments` (1 : N, optional on the payment side)**
   - One dated exchange rate can be referenced by many foreign-currency payments.
   - `exchange_rate_id` is `NULL` when `currency_code = 'INR'` and `NOT NULL` when `currency_code != 'INR'`, enforced by a table-level `CHECK` constraint.
   - A composite foreign key `(exchange_rate_id, currency_code) REFERENCES exchange_rates(rate_id, currency_code)` guarantees that a foreign-currency payment can only reference an exchange-rate row for the same currency (while allowing `INR` payments with `exchange_rate_id IS NULL`).

### Referential Integrity (`ON DELETE` Behaviour)

All foreign keys use `ON DELETE RESTRICT` and `ON UPDATE CASCADE`. This protects
historical reservation and payment records from accidental deletion of a hotel,
room, guest, reservation, or exchange rate.

---

## 4. Normalization Justification (1NF, 2NF, 3NF)

### First Normal Form (1NF)
- Every table has an atomic primary key (`hotel_id`, `room_id`, `guest_id`, `reservation_id`, `rate_id`, `payment_id`).
- Every column stores a single atomic value (e.g., `check_in_date`, `check_out_date`, `amount_original`, `currency_code`).
- There are no repeating groups or comma-separated lists (for example, multiple payments for a reservation are stored as separate rows in `payments` rather than `payment_1`, `payment_2` columns).

### Second Normal Form (2NF)
- Every table is in 1NF and uses a single-column surrogate primary key (`INTEGER PRIMARY KEY AUTOINCREMENT`).
- Because no table has a composite primary key, partial functional dependencies are impossible: every non-key attribute depends on the entire primary key of its table.

### Third Normal Form (3NF)
- Every table is in 2NF and contains no transitive dependencies (no non-key attribute depends on another non-key attribute):
  - **`hotels`**: Address, area, rating, and contact info depend only on `hotel_id`.
  - **`rooms`**: Room number, type, capacity, and `base_rate_inr` depend only on `room_id` (not duplicated in `reservations`).
  - **`guests`**: Name, contact details, country, and ID fields depend only on `guest_id` (not duplicated in `reservations`).
  - **`reservations`**: Stores `nightly_rate_inr` as the contracted booking rate at the time of reservation (which may differ from the room's current `base_rate_inr`), and omits derived totals like `total_amount` (which would depend on `check_in_date`, `check_out_date`, and `nightly_rate_inr`).
  - **`exchange_rates`**: `inr_per_unit` depends only on `(currency_code, rate_date)` (represented by `rate_id`), stored once per currency per day instead of being repeated in `hotels` or `reservations`.
  - **`payments`**: Stores `amount_original` and `currency_code` (the original tender) and links `(exchange_rate_id, currency_code)` to `exchange_rates` for foreign currencies. `amount_inr` is stored even though it can be calculated from `amount_original * inr_per_unit`; this is an intentional derived-value storage decision (a financial snapshot) so that the exact INR settlement amount recorded at payment time is preserved as a historical transaction value regardless of later rounding rules, payment-gateway fees, or rate corrections.

---

## 5. Why Six Separate Tables Instead of One Flat Table

Storing everything in one flat table would cause severe **update, insertion, and deletion anomalies** as well as unnecessary data duplication:
- **Update anomaly**: Changing a hotel's phone number or a room's `base_rate_inr` would require updating every historical reservation row for that room.
- **Insertion anomaly**: You could not register a new hotel, room, guest, or daily exchange rate without creating a dummy reservation.
- **Deletion anomaly**: Cancelling or removing a reservation could erase the only record of a guest or hotel.
- **Multi-payment duplication**: A flat table would duplicate all hotel, room, and guest columns for every partial payment on the same reservation.

Separating the six entities eliminates this duplication so each fact is stored in exactly one place.

---

## 6. Room Availability & Overlap Handling

- Reservation dates (`check_in_date`, `check_out_date`), `exchange_rates.rate_date`, and `payments.payment_date` are stored as ISO-8601 `TEXT` (`YYYY-MM-DD`) and validated with both `GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'` and `date(col) IS col`, so impossible calendar dates (such as `2026-02-30` or `2026-13-01`) are rejected at the database level.
- `CHECK (check_out_date > check_in_date)` guarantees every stay is at least one night.
- Two active reservations for the same `room_id` do **not** overlap when the earlier reservation's `check_out_date` equals the later reservation's `check_in_date` (same-day checkout/check-in turnover).
- Overlap validation (`new_check_in < existing_check_out AND new_check_out > existing_check_in` for non-cancelled reservations) will be implemented in Python rather than complex SQLite triggers, supported by `idx_reservations_room_dates`.

---

## 7. Assumptions

1. All hotels are located in Kochi, India (`city` defaults to `'Kochi'`), and base accounting/reporting currency is `INR`.
2. Each reservation books one room for one primary guest.
3. Exchange rates are stored as `inr_per_unit` (INR per 1 unit of foreign currency, excluding `'INR'` itself).
4. `transaction_ref` on `payments` is nullable (e.g., for cash payments) while remaining unique when provided.
5. `payments.amount_inr` is an intentional financial snapshot (a derived-value storage decision) rather than an independently non-derived attribute, preserving the historical INR settlement value recorded at payment time.
