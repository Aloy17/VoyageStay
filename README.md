# VoyageStay – Hotel Reservation and Revenue Management System

**VoyageStay** is an MCA academic Python project demonstrating relational database
design (3NF), object-oriented reservation management, synthetic data
generation, Pandas data cleaning, REST API currency ETL, and SQL analytical
reporting for a fictional hotel chain operating six properties in Kochi,
India.

> **Academic Note:** This application uses SQLite and synthetic/illustrative
> data for an academic demonstration. It is not intended for production
> deployment or real financial settlement.

---

## 1. Problem Statement

Hotel chains operating across multiple properties and serving international
guests need reliable ways to prevent double-booked rooms, maintain clean guest
and reservation records, convert multi-currency payments into a single base
currency (`INR`), and analyze seasonal occupancy and revenue trends without
double-counting split payments.

## 2. Project Objectives

- Design and verify a normalized (3NF) six-table SQLite schema with strict
  referential integrity and calendar-date constraints.
- Generate a reproducible synthetic dataset (3,000 reservations) containing
  realistic data-quality issues for cleaning practice.
- Build a beginner-friendly Python OOP reservation CRUD CLI with room
  availability and overlap validation.
- Clean and transform reservation, guest, and payment data with Pandas.
- Integrate the Frankfurter REST API to fetch latest exchange rates and convert
  foreign-currency payments into `INR`.
- Implement SQL analytical queries (JOINs, aggregates, CTEs, window functions,
  views, and index optimization) and cross-check seasonal metrics with Pandas.

## 3. Technology Stack

- **Language:** Python 3 (macOS compatible, `pathlib` for filesystem paths)
- **Database:** SQLite 3 (`PRAGMA foreign_keys = ON;`)
- **Data Processing:** `pandas`
- **Synthetic Data:** `Faker`, Python `random`
- **API & Config:** `requests`, `python-dotenv`, `decimal.Decimal`
- **Testing & Linting:** `pytest`, `flake8` (max line length 79)

## 4. Main Features

- **3NF SQLite Schema & Verification:** Six tables (`hotels`, `rooms`,
  `guests`, `reservations`, `payments`, `exchange_rates`) with `CHECK`,
  `UNIQUE`, and `ON DELETE RESTRICT` constraints.
- **OOP Reservation CLI (`main.py` / `src/reservation_manager.py`):**
  `main.py` provides the interactive menu while `src/reservation_manager.py`
  implements `ReservationManager`, custom `InvalidStayDatesError`, CRUD
  operations, `Active` room checks, non-cancelled overlap prevention (allowing
  same-day turnover), and cancellation without availability blocking.
- **Reproducible Seeding (`seed.py`):** Fixed-seed (`42`) generation of 6
  Kochi hotels, 120 rooms, 1,030 guests, 3,000 reservations, 3,221 payments, and
  1,900 exchange-rate records, with an idempotency guard.
- **Pandas Cleaning (`clean_data.py` / `src/data_cleaner.py`):** Guest name/
  country normalization, duplicate-guest flagging, length-of-stay calculation,
  overlap flagging, seasonal classification, and separate payment cleaning.
- **Frankfurter Latest-Rate ETL (`run_etl.py` / `src/etl.py`):** Fetches latest
  `USD`, `EUR`, `GBP`, and `SGD` rates (`base=INR`), inverts to INR per foreign
  unit, uses illustrative `Sample Fallback` for `AED`, UPSERTs rates safely,
  and converts foreign payments while preserving `amount_original` and
  `currency_code`.
- **SQL Analytics & Optimization (`database/analysis.sql` / `src/sql_analysis.py`):**
  Multi-table JOINs, `Completed`-only revenue aggregates, CTEs, `RANK()` and
  running-total window functions, `seasonal_stay_analysis` view, index
  optimization (`idx_payments_payment_date`), and Pandas cross-check.

## 5. Database Tables and Relationships

1. **`hotels`** (`hotel_id` PK) — Six Kochi hotel properties.
2. **`rooms`** (`room_id` PK, `hotel_id` FK → `hotels`) — 1:N from `hotels`;
   `UNIQUE (hotel_id, room_number)`.
3. **`guests`** (`guest_id` PK) — Guest master records (`UNIQUE` email and
   `(id_type, id_number)`).
4. **`reservations`** (`reservation_id` PK, `room_id` FK → `rooms`, `guest_id`
   FK → `guests`) — 1:N from `rooms` and `guests`; ISO `YYYY-MM-DD` calendar
   date checks and `check_out_date > check_in_date`.
5. **`exchange_rates`** (`rate_id` PK) — Daily foreign-currency rates stored as
   INR per 1 foreign unit (`UNIQUE (currency_code, rate_date)` and
   `UNIQUE (rate_id, currency_code)`).
6. **`payments`** (`payment_id` PK, `reservation_id` FK → `reservations`,
   composite FK `(exchange_rate_id, currency_code)` → `exchange_rates`) —
   Supports multiple payments per reservation, preserves `amount_original` and
   `currency_code`, and requires `exchange_rate_id IS NULL` for `INR`.

See [docs/database_design.md](docs/database_design.md) and
[docs/er_diagram.md](docs/er_diagram.md) for full details.

## 6. Architecture and Folder Structure

```text
VoyageStay/
├── database/
│   ├── schema.sql               # 3NF SQLite DDL and constraints
│   ├── verify_schema.py         # In-memory schema & constraint verifier
│   └── analysis.sql             # Analytical SQL, view, and index
├── data/
│   └── processed/               # Cleaned CSVs and data_quality_report.txt
├── docs/
│   ├── database_design.md       # 1NF/2NF/3NF justification
│   └── er_diagram.md            # Mermaid ER diagram
├── logs/                        # Runtime logs (gitignored)
├── reports/
│   ├── VoyageStay_Project_Report.pdf
│   └── test_results.txt
├── src/
│   ├── log_utils.py             # Shared logging configuration helper
│   ├── reservation_manager.py   # ReservationManager & InvalidStayDatesError
│   ├── data_cleaner.py          # Pandas cleaning and feature engineering
│   ├── etl.py                   # Frankfurter API integration & payment ETL
│   └── sql_analysis.py          # SQL runner, EXPLAIN QUERY PLAN, cross-check
├── tests/                       # Pytest test suite (46 tests, temp DBs)
├── main.py                      # Interactive reservation CLI
├── seed.py                      # Reproducible synthetic data generator
├── clean_data.py                # Data-cleaning pipeline entry point
├── run_etl.py                   # Exchange-rate ETL entry point
├── requirements.txt
├── .env.example
├── .flake8
└── .gitignore
```

## 7. Setup on macOS

1. **Navigate to the project directory:**

   ```zsh
   cd VoyageStay
   ```

2. **Create and activate a Python 3 virtual environment:**

   ```zsh
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. **Install dependencies:**

   ```zsh
   pip install -r requirements.txt
   ```

4. **Configure environment variables using `.env`:**

   ```zsh
   cp .env.example .env
   ```

   `.env.example` contains:

   ```dotenv
   FRANKFURTER_BASE_URL=https://api.frankfurter.dev/v1
   API_TIMEOUT=15
   ALLOW_SAMPLE_RATES=true
   ```

## 8. Running the Project Modules

- **Verify database schema (in-memory):**

  ```zsh
  python database/verify_schema.py
  ```

- **Initialize and seed `data/voyagestay.db` (run once):**

  ```zsh
  python seed.py
  ```

- **Run the reservation management CLI:**

  ```zsh
  python main.py
  ```

- **Run the Pandas data-cleaning pipeline:**

  ```zsh
  python clean_data.py
  ```

- **Run the Frankfurter exchange-rate ETL:**

  ```zsh
  python run_etl.py
  ```

  - Requests `GET {FRANKFURTER_BASE_URL}/latest?base=INR&symbols=USD,EUR,GBP,SGD`
    and inverts rates to INR per 1 unit of foreign currency.
  - Because Frankfurter/ECB does not publish `AED`, `AED` uses an illustrative
    `Sample Fallback` rate when `ALLOW_SAMPLE_RATES=true` (and fails safely
    when `ALLOW_SAMPLE_RATES=false`).
  - **Important:** This demonstration applies the **latest available fetched
    rates** to foreign-currency payments rather than performing historical
    transaction-date conversion. `amount_original` and `currency_code` are
    always preserved, `INR` payments remain unchanged (`exchange_rate_id` is
    `NULL`), and sample fallback rates are not suitable for real financial
    settlement.

- **Run SQL analysis and Pandas cross-check:**

  ```zsh
  python -m src.sql_analysis
  ```

  - Revenue queries (`revenue_by_currency`, `total_inr_revenue`,
    `hotel_performance_cte_and_rank`, `running_total_revenue`) count **only**
    `Completed` payments (`Pending` and `Refunded` payments are excluded).

- **Run tests and Flake8:**

  ```zsh
  pytest -v
  flake8 .
  ```

  Runtime logs are written to `logs/etl.log` (ETL) and `logs/voyagestay.log`
  (reservation management and data cleaning).

## 9. Seasonal Analysis & Example Outputs

Reservations are classified by `check_in_date` month:

| Season | Months | Reservations | Avg Stay (Nights) |
| :--- | :--- | ---: | ---: |
| Monsoon | June–September | 1,041 | 3.29 |
| Winter | December–February | 770 | 3.33 |
| Summer | March–May | 754 | 3.34 |
| Post-monsoon | October–November | 435 | 3.26 |

- `data/processed/cleaned_reservations.csv`: 3,000 rows (1 row per reservation)
- `data/processed/cleaned_payments.csv`: 3,221 rows (original currencies preserved)
- `data/processed/seasonal_analysis.csv`: 4 seasonal summary rows
- `data/processed/data_quality_report.txt`: Documents 68 duplicate guest
  groups, 32 overlapping reservation pairs, 38 blank/`N/A` guest phones, and
  separates expected NULLs (`2,272` INR `exchange_rate_id` NULLs, `387` optional
  `transaction_ref` NULLs) from unexpected missing values (`0`).
- **Index optimization (`idx_payments_payment_date`):** Improved the Monsoon
  payment query plan from `SCAN payments` + `USE TEMP B-TREE FOR ORDER BY` to
  `SEARCH payments USING INDEX idx_payments_payment_date (payment_date>? AND payment_date<?)`.

## 10. Known Limitations

- **Latest-rate ETL:** Applies the latest fetched rates to foreign-currency
  payments instead of historical transaction-date rates.
- **AED fallback:** Frankfurter does not publish `AED`, requiring an
  illustrative `Sample Fallback` rate when `ALLOW_SAMPLE_RATES=true`.
- **Single-user SQLite:** Designed for academic demonstration, not concurrent
  multi-user production workloads.
- **Interactive CLI testing:** `main.py` is verified via smoke exit and
  unit-tested `ReservationManager` methods rather than automated terminal input
  simulation.

## 11. AI Assistance Disclosure

AI coding assistance was used during this MCA academic project to help scaffold
modules, refine SQL/Pandas logic, draft documentation, and review test
coverage. All code, database constraints, outputs, and tests were executed and
verified locally.
