"""Frankfurter latest-rate integration and payment ETL for VoyageStay.

This demonstration fetches the latest available exchange rates from the
Frankfurter API (with an illustrative sample fallback for AED, which
Frankfurter does not publish) and applies those latest rates to all
foreign-currency payments. It does not perform historical transaction-date
currency conversion.
"""

from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import logging
import os
from pathlib import Path
import sqlite3

from dotenv import load_dotenv
import requests

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "voyagestay.db"
DEFAULT_LOG_PATH = PROJECT_ROOT / "logs" / "etl.log"
DEFAULT_BASE_URL = "https://api.frankfurter.dev/v1"
DEFAULT_TIMEOUT = 15

FRANKFURTER_CURRENCIES = ("USD", "EUR", "GBP", "SGD")
SUPPORTED_CURRENCIES = ("USD", "EUR", "GBP", "AED", "SGD")

# Clearly isolated illustrative sample rates (INR per 1 unit of foreign
# currency). AED is not published by Frankfurter/ECB; other rates are used
# only when ALLOW_SAMPLE_RATES=true and live API data is unavailable.
# Not suitable for real financial settlement.
SAMPLE_RATES_INR_PER_UNIT: dict[str, Decimal] = {
    "USD": Decimal("84.5000"),
    "EUR": Decimal("91.8000"),
    "GBP": Decimal("107.2000"),
    "AED": Decimal("23.0000"),
    "SGD": Decimal("62.9000"),
}


class ExchangeRateError(RuntimeError):
    """Raised when exchange rates cannot be fetched or validated."""


def configure_logging(log_path: Path | None = None) -> logging.Logger:
    """Configure and return the VoyageStay ETL logger."""
    logger = logging.getLogger("voyagestay.etl")
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    )

    resolved_log = Path(log_path) if log_path is not None else DEFAULT_LOG_PATH
    resolved_log.parent.mkdir(parents=True, exist_ok=True)
    file_handler = logging.FileHandler(resolved_log, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger


def load_etl_config(env_path: Path | None = None) -> dict:
    """Load ETL configuration from .env and environment variables."""
    if env_path is not None:
        load_dotenv(dotenv_path=env_path, override=False)
    else:
        load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)

    base_url = os.getenv("FRANKFURTER_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    raw_timeout = os.getenv("API_TIMEOUT", str(DEFAULT_TIMEOUT))
    try:
        timeout = int(raw_timeout)
        if timeout <= 0:
            raise ValueError("API_TIMEOUT must be positive.")
    except ValueError as exc:
        raise ExchangeRateError(
            f"Invalid API_TIMEOUT value: {raw_timeout!r}"
        ) from exc

    raw_allow = os.getenv("ALLOW_SAMPLE_RATES", "true").strip().lower()
    allow_sample_rates = raw_allow in ("1", "true", "yes", "on")

    return {
        "base_url": base_url,
        "timeout": timeout,
        "allow_sample_rates": allow_sample_rates,
    }


def _parse_positive_decimal(value: object, label: str) -> Decimal:
    """Parse a value into a strictly positive Decimal."""
    if isinstance(value, bool) or value is None:
        raise ExchangeRateError(f"Invalid rate value for {label}: {value!r}")
    try:
        dec = Decimal(str(value))
    except InvalidOperation as exc:
        raise ExchangeRateError(
            f"Non-numeric rate value for {label}: {value!r}"
        ) from exc
    if not dec.is_finite() or dec <= Decimal("0"):
        raise ExchangeRateError(
            f"Rate for {label} must be positive, got {dec}"
        )
    return dec


def fetch_frankfurter_rates(
    base_url: str,
    timeout: int,
    currencies: tuple[str, ...] = FRANKFURTER_CURRENCIES,
    logger: logging.Logger | None = None,
) -> tuple[str, dict[str, Decimal]]:
    """Fetch latest rates from Frankfurter (base=INR) and invert them."""
    log = logger or configure_logging()
    target_currencies = [c for c in currencies if c != "INR"]
    url = f"{base_url}/latest"
    params = {"base": "INR", "symbols": ",".join(target_currencies)}

    log.info("Requesting Frankfurter exchange rates from %s", url)
    try:
        response = requests.get(url, params=params, timeout=timeout)
        response.raise_for_status()
        payload = response.json()
    except requests.Timeout as exc:
        log.error("Frankfurter API request timed out after %ss.", timeout)
        raise ExchangeRateError("Frankfurter API request timed out.") from exc
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else "?"
        log.error("Frankfurter API returned HTTP %s.", status)
        raise ExchangeRateError(
            f"Frankfurter API HTTP error: {status}"
        ) from exc
    except (requests.RequestException, ValueError) as exc:
        log.error("Frankfurter API request/JSON failure: %s", exc)
        raise ExchangeRateError(f"Frankfurter API error: {exc}") from exc

    if not isinstance(payload, dict) or "rates" not in payload:
        raise ExchangeRateError("Invalid Frankfurter API response structure.")

    rate_date = payload.get("date")
    rates_obj = payload.get("rates")
    if not isinstance(rate_date, str) or not isinstance(rates_obj, dict):
        raise ExchangeRateError("Missing 'date' or 'rates' in API response.")

    inr_per_unit_rates: dict[str, Decimal] = {}
    for curr in target_currencies:
        if curr not in rates_obj:
            continue
        foreign_per_inr = _parse_positive_decimal(rates_obj[curr], curr)
        # Invert foreign-per-1-INR to INR-per-1-foreign-unit.
        inr_per_unit = (Decimal("1") / foreign_per_inr).quantize(
            Decimal("0.0001"), rounding=ROUND_HALF_UP
        )
        inr_per_unit_rates[curr] = inr_per_unit

    if not inr_per_unit_rates:
        raise ExchangeRateError(
            "Frankfurter API returned no usable currency rates."
        )

    return rate_date, inr_per_unit_rates


def get_exchange_rates(
    config: dict,
    rate_date_fallback: str | None = None,
    logger: logging.Logger | None = None,
) -> dict:
    """Obtain latest INR-per-unit rates from Frankfurter + AED fallback."""
    log = logger or configure_logging()
    allow_sample = config["allow_sample_rates"]
    rates_out: list[tuple[str, str, Decimal, str]] = []
    used_live = False
    used_sample = False

    try:
        api_date, live_rates = fetch_frankfurter_rates(
            base_url=config["base_url"],
            timeout=config["timeout"],
            currencies=FRANKFURTER_CURRENCIES,
            logger=log,
        )
        used_live = True
        for curr in SUPPORTED_CURRENCIES:
            if curr in live_rates:
                rates_out.append(
                    (curr, api_date, live_rates[curr], "Frankfurter API")
                )
            elif allow_sample and curr in SAMPLE_RATES_INR_PER_UNIT:
                used_sample = True
                log.warning(
                    "Currency %s not provided by Frankfurter; using "
                    "illustrative Sample Fallback rate.",
                    curr,
                )
                rates_out.append(
                    (
                        curr,
                        api_date,
                        SAMPLE_RATES_INR_PER_UNIT[curr],
                        "Sample Fallback",
                    )
                )
            else:
                raise ExchangeRateError(
                    f"Missing exchange rate for {curr} and sample fallback "
                    "is disabled."
                )
    except ExchangeRateError as exc:
        if not allow_sample:
            log.error("Exchange rate retrieval failed: %s", exc)
            raise
        used_sample = True
        fallback_date = (
            rate_date_fallback
            if rate_date_fallback is not None
            else date.today().isoformat()
        )
        log.warning(
            "Using illustrative sample exchange rates because API failed: %s",
            exc,
        )
        for curr, rate_val in SAMPLE_RATES_INR_PER_UNIT.items():
            rates_out.append(
                (curr, fallback_date, rate_val, "Sample Fallback")
            )

    if used_live and used_sample:
        mode = "live_with_sample_fallback"
    elif used_live:
        mode = "live_api"
    else:
        mode = "sample_fallback"

    return {"mode": mode, "rates": rates_out}


def persist_exchange_rates(
    conn: sqlite3.Connection,
    rates: list[tuple[str, str, Decimal, str]],
    logger: logging.Logger | None = None,
) -> tuple[dict[str, int], dict[str, tuple[int, Decimal]]]:
    """UPSERT rates safely without overwriting genuine API rates."""
    log = logger or configure_logging()
    inserted = 0
    updated = 0
    skipped = 0
    fetched_rate_map: dict[str, tuple[int, Decimal]] = {}

    for currency_code, rate_date, inr_per_unit, new_source in rates:
        existing = conn.execute(
            "SELECT rate_id, inr_per_unit, source FROM exchange_rates "
            "WHERE currency_code = ? AND rate_date = ?;",
            (currency_code, rate_date),
        ).fetchone()

        if existing is None:
            cursor = conn.execute(
                "INSERT INTO exchange_rates "
                "(currency_code, rate_date, inr_per_unit, source) "
                "VALUES (?, ?, ?, ?);",
                (currency_code, rate_date, float(inr_per_unit), new_source),
            )
            rate_id = int(cursor.lastrowid)
            inserted += 1
            fetched_rate_map[currency_code] = (rate_id, inr_per_unit)
            log.info(
                "Inserted rate: 1 %s = %.4f INR on %s (%s).",
                currency_code,
                float(inr_per_unit),
                rate_date,
                new_source,
            )
            continue

        rate_id = int(existing[0])
        existing_rate = Decimal(str(existing[1])).quantize(
            Decimal("0.0001"), rounding=ROUND_HALF_UP
        )
        existing_source = existing[2]

        # Never overwrite a genuine Frankfurter API rate with a fallback rate.
        if (
            existing_source == "Frankfurter API"
            and new_source != "Frankfurter API"
        ):
            skipped += 1
            fetched_rate_map[currency_code] = (rate_id, existing_rate)
            log.info(
                "Preserved genuine API rate for %s on %s over %s.",
                currency_code,
                rate_date,
                new_source,
            )
            continue

        if existing_source == new_source and existing_rate == inr_per_unit:
            skipped += 1
            fetched_rate_map[currency_code] = (rate_id, existing_rate)
            log.info(
                "Skipped unchanged rate for %s on %s.",
                currency_code,
                rate_date,
            )
            continue

        conn.execute(
            "UPDATE exchange_rates "
            "SET inr_per_unit = ?, source = ?, fetched_at = datetime('now') "
            "WHERE rate_id = ?;",
            (float(inr_per_unit), new_source, rate_id),
        )
        updated += 1
        fetched_rate_map[currency_code] = (rate_id, inr_per_unit)
        log.info(
            "Updated rate_id=%d (%s on %s): %s -> %s (%.4f INR).",
            rate_id,
            currency_code,
            rate_date,
            existing_source,
            new_source,
            float(inr_per_unit),
        )

    counts = {"inserted": inserted, "updated": updated, "skipped": skipped}
    return counts, fetched_rate_map


def convert_payments(
    conn: sqlite3.Connection,
    fetched_rate_map: dict[str, tuple[int, Decimal]],
    logger: logging.Logger | None = None,
) -> dict[str, int]:
    """Convert foreign payments using the current ETL run's fetched rates."""
    log = logger or configure_logging()
    rows = conn.execute(
        "SELECT payment_id, amount_original, currency_code, "
        "exchange_rate_id, amount_inr "
        "FROM payments ORDER BY payment_id;"
    ).fetchall()

    converted = 0
    already_current = 0
    inr_skipped = 0
    unconverted = 0

    for (
        payment_id,
        raw_amount_orig,
        currency,
        existing_rate_id,
        raw_existing_inr,
    ) in rows:
        amount_orig = Decimal(str(raw_amount_orig))
        existing_inr = Decimal(str(raw_existing_inr)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        if currency == "INR":
            inr_skipped += 1
            continue

        if currency not in fetched_rate_map:
            unconverted += 1
            log.warning(
                "No fetched rate for payment ID %d (%s).",
                payment_id,
                currency,
            )
            continue

        rate_id, inr_per_unit = fetched_rate_map[currency]
        new_inr = (amount_orig * inr_per_unit).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        if existing_rate_id == rate_id and existing_inr == new_inr:
            already_current += 1
            continue

        conn.execute(
            "UPDATE payments "
            "SET exchange_rate_id = ?, amount_inr = ? "
            "WHERE payment_id = ?;",
            (rate_id, float(new_inr), payment_id),
        )
        converted += 1
        log.info(
            "Converted payment ID %d: %.2f %s -> %.2f INR (rate_id=%d).",
            payment_id,
            float(amount_orig),
            currency,
            float(new_inr),
            rate_id,
        )

    return {
        "converted": converted,
        "already_current": already_current,
        "inr_skipped": inr_skipped,
        "unconverted": unconverted,
    }


def run_etl_pipeline(
    db_path: Path | None = None,
    env_path: Path | None = None,
    log_path: Path | None = None,
) -> dict:
    """Execute the latest-rate exchange-rate and payment conversion ETL."""
    logger = configure_logging(log_path=log_path)
    resolved_db = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
    if not resolved_db.is_file():
        raise FileNotFoundError(f"Database not found at {resolved_db}")

    config = load_etl_config(env_path=env_path)
    rate_bundle = get_exchange_rates(config, logger=logger)
    rates = rate_bundle["rates"]

    conn = sqlite3.connect(resolved_db)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        with conn:
            rate_counts, fetched_rate_map = persist_exchange_rates(
                conn, rates, logger=logger
            )
            conv_stats = convert_payments(
                conn, fetched_rate_map, logger=logger
            )
    except Exception as exc:
        conn.rollback()
        logger.error("ETL failed and rolled back: %s", exc)
        raise
    finally:
        conn.close()

    summary = {
        "rate_mode": rate_bundle["mode"],
        "rates_fetched": len(rates),
        "rates_inserted": rate_counts["inserted"],
        "rates_updated": rate_counts["updated"],
        "rates_skipped": rate_counts["skipped"],
        "foreign_converted": conv_stats["converted"],
        "foreign_already_current": conv_stats["already_current"],
        "inr_skipped": conv_stats["inr_skipped"],
        "unconverted": conv_stats["unconverted"],
    }
    logger.info("ETL completed successfully: %s", summary)
    return summary
