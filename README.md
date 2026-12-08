# VoyageStay – Hotel Reservation and Revenue Management System

An MCA academic Python project for managing hotel reservations, room
inventory, currency conversion rates, and revenue reporting.

## Project Structure

- `database/` – SQLite database files
- `data/` – Input and reference datasets
- `docs/` – Project documentation
- `logs/` – Application log files
- `reports/` – Generated revenue and operational reports
- `src/` – Application source modules
- `tests/` – Automated test suite
- `main.py` – Application entry point
- `seed.py` – Data seeding script

## Setup (macOS Terminal)

1. Navigate to the project directory:

   ```zsh
   cd VoyageStay
   ```

2. Create and activate a Python 3 virtual environment:

   ```zsh
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. Install dependencies:

   ```zsh
   pip install -r requirements.txt
   ```

4. Configure environment variables:

   ```zsh
   cp .env.example .env
   ```
