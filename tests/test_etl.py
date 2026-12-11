"""Mocked unit and integration tests for the revised VoyageStay ETL."""

from decimal import Decimal
from pathlib import Path
import sqlite3
from unittest.mock import MagicMock, patch

import pytest
import requests

from src.etl import (
    ExchangeRateError,
    fetch_frankfurter_rates,
    get_exchange_rates,
    load_etl_config,
    persist_exchange_rates,
    run_etl_pipeline,
)

SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent / "database" / "schema.sql"
)


@pytest.fixture()
def etl_db(tmp_path):
    """Create an isolated temporary SQLite database with schema and rows."""
    db_path = tmp_path / "test_etl.db"
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.execute(
            "INSERT INTO hotels "
            "(hotel_code, name, location_area, address, star_rating, "
            "phone, email) VALUES ('VS-1', 'Test Hotel', 'Kochi', "
            "'1 Road', 4, '123', 'h@example.com');"
        )
        conn.execute(
            "INSERT INTO rooms "
            "(hotel_id, room_number, room_type, capacity, base_rate_inr, "
            "status) VALUES (1, '101', 'Deluxe', 2, 5000.0, 'Active');"
        )
        conn.execute(
            "INSERT INTO guests "
            "(full_name, email, phone, country, id_type, id_number) "
            "VALUES ('Asha', 'a@example.com', '123', 'India', "
            "'Passport', 'P1');"
        )
        conn.execute(
            "INSERT INTO reservations "
            "(booking_ref, room_id, guest_id, check_in_date, check_out_date, "
            "num_guests, nightly_rate_inr, status) "
            "VALUES ('BK-1', 1, 1, '2026-12-07', '2026-12-10', 1, 5000.0, "
            "'Confirmed');"
        )
        # Synthetic rates including one on 2026-12-07 (to be replaced by API)
        # and a future-dated synthetic rate on 2026-12-15 (must not interfere)
        conn.execute(
            "INSERT INTO exchange_rates "
            "(currency_code, rate_date, inr_per_unit, source) "
            "VALUES ('USD', '2026-12-07', 84.0, 'Synthetic Reference');"
        )
        conn.execute(
            "INSERT INTO exchange_rates "
            "(currency_code, rate_date, inr_per_unit, source) "
            "VALUES ('USD', '2026-12-15', 99.0, 'Synthetic Reference');"
        )
        conn.execute(
            "INSERT INTO exchange_rates "
            "(currency_code, rate_date, inr_per_unit, source) "
            "VALUES ('EUR', '2026-12-01', 90.0, 'Synthetic Reference');"
        )
        conn.execute(
            "INSERT INTO exchange_rates "
            "(currency_code, rate_date, inr_per_unit, source) "
            "VALUES ('GBP', '2026-12-01', 105.0, 'Synthetic Reference');"
        )
        conn.execute(
            "INSERT INTO exchange_rates "
            "(currency_code, rate_date, inr_per_unit, source) "
            "VALUES ('AED', '2026-12-01', 22.5, 'Synthetic Reference');"
        )
        conn.execute(
            "INSERT INTO exchange_rates "
            "(currency_code, rate_date, inr_per_unit, source) "
            "VALUES ('SGD', '2026-12-01', 62.0, 'Synthetic Reference');"
        )

        # Payments across INR and all 5 foreign currencies
        conn.execute(
            "INSERT INTO payments "
            "(reservation_id, exchange_rate_id, payment_date, "
            "amount_original, currency_code, amount_inr, payment_method) "
            "VALUES (1, NULL, '2026-12-07', 2500.0, 'INR', 2500.0, 'UPI');"
        )
        conn.execute(
            "INSERT INTO payments "
            "(reservation_id, exchange_rate_id, payment_date, "
            "amount_original, currency_code, amount_inr, payment_method) "
            "VALUES (1, 1, '2026-12-07', 100.12, 'USD', 1.0, 'Card');"
        )
        conn.execute(
            "INSERT INTO payments "
            "(reservation_id, exchange_rate_id, payment_date, "
            "amount_original, currency_code, amount_inr, payment_method) "
            "VALUES (1, 3, '2026-12-07', 50.0, 'EUR', 4500.0, 'Card');"
        )
        conn.execute(
            "INSERT INTO payments "
            "(reservation_id, exchange_rate_id, payment_date, "
            "amount_original, currency_code, amount_inr, payment_method) "
            "VALUES (1, 4, '2026-12-07', 10.0, 'GBP', 1050.0, 'Card');"
        )
        conn.execute(
            "INSERT INTO payments "
            "(reservation_id, exchange_rate_id, payment_date, "
            "amount_original, currency_code, amount_inr, payment_method) "
            "VALUES (1, 5, '2026-12-07', 20.0, 'AED', 450.0, 'Card');"
        )
        conn.execute(
            "INSERT INTO payments "
            "(reservation_id, exchange_rate_id, payment_date, "
            "amount_original, currency_code, amount_inr, payment_method) "
            "VALUES (1, 6, '2026-12-07', 30.0, 'SGD', 1860.0, 'Card');"
        )
        conn.commit()
    finally:
        conn.close()
    return db_path


def _mock_response(payload, status_code=200):
    """Create a mock requests.Response object."""
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = payload
    if status_code >= 400:
        err = requests.HTTPError(response=resp)
        resp.raise_for_status.side_effect = err
    else:
        resp.raise_for_status.return_value = None
    return resp


def test_fetch_frankfurter_rates_success_and_inversion():
    """Valid Frankfurter response is inverted to INR per 1 foreign unit."""
    payload = {
        "amount": 1.0,
        "base": "INR",
        "date": "2026-12-07",
        "rates": {"USD": 0.0125, "EUR": 0.01, "GBP": 0.008, "SGD": 0.016},
    }
    with patch("src.etl.requests.get", return_value=_mock_response(payload)):
        r_date, rates = fetch_frankfurter_rates(
            "https://api.frankfurter.dev/v1", 10
        )
    assert r_date == "2026-12-07"
    assert rates["USD"] == Decimal("80.0000")
    assert rates["EUR"] == Decimal("100.0000")
    assert rates["GBP"] == Decimal("125.0000")
    assert rates["SGD"] == Decimal("62.5000")


def test_aed_fallback_and_api_failure_handling():
    """AED uses Sample Fallback; API failure obeys ALLOW_SAMPLE_RATES."""
    payload = {
        "amount": 1.0,
        "base": "INR",
        "date": "2026-12-07",
        "rates": {"USD": 0.0125, "EUR": 0.01, "GBP": 0.01, "SGD": 0.016},
    }
    cfg_on = {
        "base_url": "https://api.frankfurter.dev/v1",
        "timeout": 5,
        "allow_sample_rates": True,
    }
    cfg_off = dict(cfg_on, allow_sample_rates=False)

    with patch("src.etl.requests.get", return_value=_mock_response(payload)):
        bundle = get_exchange_rates(cfg_on)
        assert bundle["mode"] == "live_with_sample_fallback"
        aed_row = None
        for rate_row in bundle["rates"]:
            if rate_row[0] == "AED":
                aed_row = rate_row
                break
        assert aed_row is not None
        assert aed_row[3] == "Sample Fallback"

        with pytest.raises(ExchangeRateError):
            get_exchange_rates(cfg_off)

    with patch("src.etl.requests.get", side_effect=requests.Timeout()):
        fb_bundle = get_exchange_rates(cfg_on)
        assert fb_bundle["mode"] == "sample_fallback"
        with pytest.raises(ExchangeRateError):
            get_exchange_rates(cfg_off)


def test_upsert_replaces_synthetic_but_never_overwrites_api(etl_db):
    """API UPSERT replaces synthetic row; fallback never overwrites API."""
    conn = sqlite3.connect(etl_db)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        counts1, _ = persist_exchange_rates(
            conn,
            [("USD", "2026-12-07", Decimal("85.1234"), "Frankfurter API")],
        )
        assert counts1 == {"inserted": 0, "updated": 1, "skipped": 0}

        # Fallback for same (USD, 2026-12-07) must NOT overwrite API rate
        counts2, rate_map = persist_exchange_rates(
            conn,
            [("USD", "2026-12-07", Decimal("84.5000"), "Sample Fallback")],
        )
        assert counts2 == {"inserted": 0, "updated": 0, "skipped": 1}
        assert rate_map["USD"][1] == Decimal("85.1234")

        row = conn.execute(
            "SELECT inr_per_unit, source FROM exchange_rates "
            "WHERE currency_code = 'USD' AND rate_date = '2026-12-07';"
        ).fetchone()
        assert row == (85.1234, "Frankfurter API")
        conn.commit()
    finally:
        conn.close()


def test_etl_full_conversion_idempotency_and_recalculation(etl_db, tmp_path):
    """ETL converts all 5 FX currencies, keeps INR, and recalculates."""
    payload1 = {
        "amount": 1.0,
        "base": "INR",
        "date": "2026-12-07",
        "rates": {
            "USD": 0.0125,  # 80.0000 INR
            "EUR": 0.01,    # 100.0000 INR
            "GBP": 0.008,   # 125.0000 INR
            "SGD": 0.016,   # 62.5000 INR
        },
    }
    env_file = tmp_path / ".env"
    env_file.write_text("ALLOW_SAMPLE_RATES=true\n", encoding="utf-8")
    log_file = tmp_path / "etl.log"

    with patch("src.etl.requests.get", return_value=_mock_response(payload1)):
        run1 = run_etl_pipeline(
            db_path=etl_db, env_path=env_file, log_path=log_file
        )
        run2 = run_etl_pipeline(
            db_path=etl_db, env_path=env_file, log_path=log_file
        )

    assert run1["rates_inserted"] == 4
    assert run1["rates_updated"] == 1
    assert run1["foreign_converted"] == 5
    assert run1["inr_skipped"] == 1

    # Second run with identical rates is completely idempotent
    assert run2["rates_inserted"] == 0
    assert run2["rates_updated"] == 0
    assert run2["rates_skipped"] == 5
    assert run2["foreign_converted"] == 0
    assert run2["foreign_already_current"] == 5
    assert run2["inr_skipped"] == 1

    conn = sqlite3.connect(etl_db)
    try:
        fk_check = conn.execute("PRAGMA foreign_key_check;").fetchall()
        assert fk_check == []
        rows = conn.execute(
            "SELECT p.currency_code, p.amount_original, p.amount_inr, "
            "p.exchange_rate_id, er.rate_date, er.source "
            "FROM payments p "
            "LEFT JOIN exchange_rates er ON p.exchange_rate_id = er.rate_id "
            "ORDER BY p.payment_id;"
        ).fetchall()
    finally:
        conn.close()

    # INR unchanged
    assert rows[0] == ("INR", 2500.0, 2500.0, None, None, None)
    # USD: 100.12 * 80.0000 = 8009.60 (not interfered by 2026-12-15 rate 99.0)
    assert rows[1][2] == 8009.60
    assert rows[1][4] == "2026-12-07"
    assert rows[1][5] == "Frankfurter API"
    # EUR: 50 * 100 = 5000.0
    assert rows[2][2] == 5000.0
    # GBP: 10 * 125 = 1250.0
    assert rows[3][2] == 1250.0
    # AED: 20 * 23.0 = 460.0 (Sample Fallback)
    assert rows[4][2] == 460.0
    assert rows[4][5] == "Sample Fallback"
    # SGD: 30 * 62.5 = 1875.0
    assert rows[5][2] == 1875.0

    # Newer rate date (2026-12-08) triggers recalculation
    payload2 = {
        "amount": 1.0,
        "base": "INR",
        "date": "2026-12-08",
        "rates": {
            "USD": 0.01,    # 100.0000 INR
            "EUR": 0.01,
            "GBP": 0.008,
            "SGD": 0.016,
        },
    }
    with patch("src.etl.requests.get", return_value=_mock_response(payload2)):
        run3 = run_etl_pipeline(
            db_path=etl_db, env_path=env_file, log_path=log_file
        )
    assert run3["rates_inserted"] == 5
    assert run3["foreign_converted"] == 5

    conn = sqlite3.connect(etl_db)
    try:
        usd_inr = conn.execute(
            "SELECT amount_inr FROM payments WHERE currency_code = 'USD';"
        ).fetchone()[0]
    finally:
        conn.close()
    assert usd_inr == 10012.0


def test_transaction_rolls_back_on_failure(etl_db, tmp_path):
    """Transaction rollback restores inserts, updates, payments, and FKs."""
    conn = sqlite3.connect(etl_db)
    try:
        rates_before = conn.execute(
            "SELECT rate_id, currency_code, rate_date, inr_per_unit, source "
            "FROM exchange_rates ORDER BY rate_id;"
        ).fetchall()
        payments_before = conn.execute(
            "SELECT payment_id, exchange_rate_id, amount_original, "
            "currency_code, amount_inr FROM payments ORDER BY payment_id;"
        ).fetchall()
    finally:
        conn.close()

    # Live payload triggers BOTH an UPDATE (USD on 2026-12-07) and INSERTs
    # (EUR, GBP, AED, SGD on 2026-12-07) before convert_payments fails.
    payload = {
        "amount": 1.0,
        "base": "INR",
        "date": "2026-12-07",
        "rates": {"USD": 0.0125, "EUR": 0.01, "GBP": 0.008, "SGD": 0.016},
    }
    env_file = tmp_path / ".env"
    env_file.write_text("ALLOW_SAMPLE_RATES=true\n", encoding="utf-8")
    with patch("src.etl.convert_payments", side_effect=RuntimeError("boom")):
        with patch(
            "src.etl.requests.get", return_value=_mock_response(payload)
        ):
            with pytest.raises(RuntimeError, match="boom"):
                run_etl_pipeline(
                    db_path=etl_db,
                    env_path=env_file,
                    log_path=tmp_path / "etl.log",
                )

    conn = sqlite3.connect(etl_db)
    try:
        rates_after = conn.execute(
            "SELECT rate_id, currency_code, rate_date, inr_per_unit, source "
            "FROM exchange_rates ORDER BY rate_id;"
        ).fetchall()
        payments_after = conn.execute(
            "SELECT payment_id, exchange_rate_id, amount_original, "
            "currency_code, amount_inr FROM payments ORDER BY payment_id;"
        ).fetchall()
        fk_check = conn.execute("PRAGMA foreign_key_check;").fetchall()
    finally:
        conn.close()

    assert rates_after == rates_before
    assert payments_after == payments_before
    assert fk_check == []


def test_fetch_frankfurter_rates_invalid_responses_and_config(
    tmp_path, monkeypatch
):
    """HTTP errors, non-positive rates, empty rates, and bad timeout fail."""
    bad_resp = _mock_response({}, status_code=503)
    with patch("src.etl.requests.get", return_value=bad_resp):
        with pytest.raises(ExchangeRateError, match="HTTP error: 503"):
            fetch_frankfurter_rates("https://api.frankfurter.dev/v1", 5)

    neg_payload = {
        "amount": 1.0,
        "base": "INR",
        "date": "2026-12-07",
        "rates": {"USD": -0.5},
    }
    with patch(
        "src.etl.requests.get", return_value=_mock_response(neg_payload)
    ):
        with pytest.raises(ExchangeRateError, match="positive"):
            fetch_frankfurter_rates("https://api.frankfurter.dev/v1", 5)

    empty_payload = {
        "amount": 1.0,
        "base": "INR",
        "date": "2026-12-07",
        "rates": {},
    }
    with patch(
        "src.etl.requests.get", return_value=_mock_response(empty_payload)
    ):
        with pytest.raises(ExchangeRateError, match="no usable"):
            fetch_frankfurter_rates("https://api.frankfurter.dev/v1", 5)

    monkeypatch.setenv("API_TIMEOUT", "0")
    with pytest.raises(ExchangeRateError, match="API_TIMEOUT"):
        load_etl_config(env_path=tmp_path / ".env")


def test_unsupported_currency_payment_is_unconverted(etl_db, tmp_path):
    """Payments in unsupported currencies are skipped safely as unconverted."""
    conn = sqlite3.connect(etl_db)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        jpy_rate_id = conn.execute(
            "INSERT INTO exchange_rates "
            "(currency_code, rate_date, inr_per_unit, source) "
            "VALUES ('JPY', '2026-12-01', 0.56, 'Synthetic Reference');"
        ).lastrowid
        conn.execute(
            "INSERT INTO payments "
            "(reservation_id, exchange_rate_id, payment_date, "
            "amount_original, currency_code, amount_inr, payment_method) "
            "VALUES (1, ?, '2026-12-07', 1000.0, 'JPY', 560.0, 'Card');",
            (jpy_rate_id,),
        )
        conn.commit()
    finally:
        conn.close()

    payload = {
        "amount": 1.0,
        "base": "INR",
        "date": "2026-12-07",
        "rates": {"USD": 0.0125, "EUR": 0.01, "GBP": 0.008, "SGD": 0.016},
    }
    env_file = tmp_path / ".env"
    env_file.write_text("ALLOW_SAMPLE_RATES=true\n", encoding="utf-8")

    with patch("src.etl.requests.get", return_value=_mock_response(payload)):
        summary = run_etl_pipeline(
            db_path=etl_db, env_path=env_file, log_path=tmp_path / "etl.log"
        )

    assert summary["unconverted"] == 1
    assert summary["foreign_converted"] == 5
