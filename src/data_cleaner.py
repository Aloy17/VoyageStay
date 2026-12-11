"""Pandas data cleaning and transformation pipeline for VoyageStay."""

import logging
from pathlib import Path
import sqlite3

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "voyagestay.db"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data" / "processed"
DEFAULT_LOG_PATH = PROJECT_ROOT / "logs" / "voyagestay.log"


def configure_logging(log_path=None):
    """Configure and return the VoyageStay data-cleaning logger."""
    logger = logging.getLogger("voyagestay.cleaner")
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


SEASON_MAP = {
    12: "Winter",
    1: "Winter",
    2: "Winter",
    3: "Summer",
    4: "Summer",
    5: "Summer",
    6: "Monsoon",
    7: "Monsoon",
    8: "Monsoon",
    9: "Monsoon",
    10: "Post-monsoon",
    11: "Post-monsoon",
}

COUNTRY_NORMALIZATION = {
    "india": "India",
    "ind": "India",
    "u.s.a.": "United States",
    "usa": "United States",
    "uk": "United Kingdom",
    "uae": "United Arab Emirates",
}


def assign_season(month):
    """Return the project-specific season for a check-in month (1-12)."""
    if month not in SEASON_MAP:
        raise ValueError(f"Invalid month: {month}")
    return SEASON_MAP[month]


def _normalize_country(value):
    """Standardize blank or abbreviated country values."""
    text = str(value).strip()
    if text in ("", "nan", "None"):
        return pd.NA
    return COUNTRY_NORMALIZATION.get(text.lower(), text)


def load_tables(db_path):
    """Load core SQLite tables into Pandas DataFrames."""
    if not db_path.is_file():
        raise FileNotFoundError(f"Database not found at {db_path}")

    conn = sqlite3.connect(db_path)
    try:
        tables = {}
        for name in ("hotels", "rooms", "guests", "reservations", "payments"):
            tables[name] = pd.read_sql_query(f"SELECT * FROM {name};", conn)
        return tables
    finally:
        conn.close()


def clean_guests(guests_df):
    """Clean guest fields and flag potential duplicate guest groups."""
    df = guests_df.copy()

    raw_blank_phones = int(df["phone"].isin(["", "N/A"]).sum())
    raw_blank_countries = int((df["country"].str.strip() == "").sum())

    df["full_name"] = (
        df["full_name"]
        .astype(str)
        .str.strip()
        .str.replace(r"\s+", " ", regex=True)
        .str.title()
    )
    df["email"] = df["email"].astype(str).str.strip().str.lower()

    df["phone"] = df["phone"].astype(str).str.strip()
    df.loc[df["phone"].isin(["", "N/A", "nan", "None"]), "phone"] = pd.NA

    df["country"] = df["country"].apply(_normalize_country)
    df["normalized_name"] = df["full_name"].str.lower()

    valid_phone = df["phone"].notna()
    df["is_potential_duplicate"] = False
    dup_mask = df.loc[valid_phone].duplicated(
        subset=["normalized_name", "phone"], keep=False
    )
    df.loc[dup_mask[dup_mask].index, "is_potential_duplicate"] = True

    dup_groups = int(
        df.loc[df["is_potential_duplicate"]]
        .groupby(["normalized_name", "phone"])
        .ngroups
    )

    stats = {
        "total_guests": int(len(df)),
        "missing_or_blank_phones": int(df["phone"].isna().sum()),
        "raw_blank_or_na_phones": raw_blank_phones,
        "missing_or_blank_countries": int(df["country"].isna().sum()),
        "raw_blank_countries": raw_blank_countries,
        "potential_duplicate_groups": dup_groups,
        "potential_duplicate_rows": int(df["is_potential_duplicate"].sum()),
    }
    return df, stats


def detect_overlapping_reservations(res_df):
    """Find overlapping non-cancelled reservations for the same room."""
    active = res_df.loc[res_df["status"] != "Cancelled"].sort_values(
        by=["room_id", "check_in_dt", "check_out_dt", "reservation_id"]
    )
    flagged_ids = set()
    overlap_pairs = []

    for _, group in active.groupby("room_id", sort=False):
        rows = list(group.itertuples(index=False))
        for i in range(len(rows)):
            first = rows[i]
            if pd.isna(first.check_in_dt) or pd.isna(first.check_out_dt):
                continue
            for j in range(i + 1, len(rows)):
                second = rows[j]
                if pd.isna(second.check_in_dt) or pd.isna(second.check_out_dt):
                    continue
                if second.check_in_dt >= first.check_out_dt:
                    break
                if (
                    first.check_in_dt < second.check_out_dt
                    and first.check_out_dt > second.check_in_dt
                ):
                    id_a = int(first.reservation_id)
                    id_b = int(second.reservation_id)
                    flagged_ids.add(id_a)
                    flagged_ids.add(id_b)
                    overlap_pairs.append((min(id_a, id_b), max(id_a, id_b)))

    return flagged_ids, overlap_pairs


def clean_reservations(res_df, guests_df, rooms_df, hotels_df):
    """Clean reservations, add date/season features, and merge dimensions."""
    df = res_df.copy()

    key_cols = [
        "booking_ref",
        "room_id",
        "guest_id",
        "check_in_date",
        "check_out_date",
        "num_guests",
        "nightly_rate_inr",
        "status",
    ]
    missing_counts = {col: int(df[col].isna().sum()) for col in key_cols}

    df["check_in_dt"] = pd.to_datetime(
        df["check_in_date"], format="%Y-%m-%d", errors="coerce"
    )
    df["check_out_dt"] = pd.to_datetime(
        df["check_out_date"], format="%Y-%m-%d", errors="coerce"
    )
    df["length_of_stay"] = (df["check_out_dt"] - df["check_in_dt"]).dt.days

    df["is_valid_record"] = (
        df["check_in_dt"].notna()
        & df["check_out_dt"].notna()
        & (df["length_of_stay"] > 0)
        & (df["num_guests"] > 0)
        & (df["nightly_rate_inr"] > 0)
    )

    df["check_in_month"] = df["check_in_dt"].dt.month
    df["check_in_year"] = df["check_in_dt"].dt.year
    df["season"] = df["check_in_month"].map(SEASON_MAP)

    flagged_ids, overlap_pairs = detect_overlapping_reservations(df)
    df["is_overlapping"] = df["reservation_id"].isin(flagged_ids)

    guest_cols = guests_df[
        [
            "guest_id",
            "full_name",
            "email",
            "phone",
            "country",
            "is_potential_duplicate",
        ]
    ].rename(columns={"full_name": "guest_name"})

    room_cols = rooms_df[
        [
            "room_id",
            "hotel_id",
            "room_number",
            "room_type",
            "capacity",
            "base_rate_inr",
            "status",
        ]
    ].rename(columns={"status": "room_status"})

    hotel_cols = hotels_df[
        ["hotel_id", "hotel_code", "name", "location_area"]
    ].rename(columns={"name": "hotel_name"})

    merged = (
        df.merge(guest_cols, on="guest_id", how="left")
        .merge(room_cols, on="room_id", how="left")
        .merge(hotel_cols, on="hotel_id", how="left")
        .sort_values(by="reservation_id")
        .reset_index(drop=True)
    )

    stats = {
        "total_reservations": int(len(merged)),
        "missing_values": missing_counts,
        "invalid_records": int((~merged["is_valid_record"]).sum()),
        "maintenance_room_bookings": int(
            (merged["room_status"] == "Maintenance").sum()
        ),
        "overlapping_pairs": len(overlap_pairs),
        "overlapping_flagged_rows": int(merged["is_overlapping"].sum()),
    }
    return merged, stats


def clean_payments(payments_df):
    """Clean payment records while preserving original currency and amount."""
    df = payments_df.copy()
    df["payment_dt"] = pd.to_datetime(
        df["payment_date"], format="%Y-%m-%d", errors="coerce"
    )
    if "transaction_ref" in df.columns:
        df["transaction_ref"] = df["transaction_ref"].replace("", pd.NA)

    unexpected_missing = {}
    for col in (
        "reservation_id",
        "payment_date",
        "amount_original",
        "currency_code",
        "amount_inr",
    ):
        unexpected_missing[col] = int(df[col].isna().sum())

    fx_missing_rate = (
        (df["currency_code"] != "INR") & df["exchange_rate_id"].isna()
    )
    unexpected_missing["fx_missing_exchange_rate_id"] = int(
        fx_missing_rate.sum()
    )

    inr_null_rate = (
        (df["currency_code"] == "INR") & df["exchange_rate_id"].isna()
    )
    expected_nulls = {
        "inr_null_exchange_rate_id": int(inr_null_rate.sum()),
        "optional_null_transaction_ref": int(
            df["transaction_ref"].isna().sum()
        ),
    }

    stats = {
        "total_payments": int(len(df)),
        "unexpected_missing_values": unexpected_missing,
        "expected_nulls": expected_nulls,
        "invalid_payment_dates": int(df["payment_dt"].isna().sum()),
        "currency_counts": df["currency_code"].value_counts().to_dict(),
    }
    return df.sort_values(by="payment_id").reset_index(drop=True), stats


def compute_summaries(reservations_df, payments_df):
    """Compute required Pandas aggregations and breakdowns."""
    seasonal = (
        reservations_df.groupby("season", as_index=False)
        .agg(
            reservation_count=("reservation_id", "count"),
            avg_length_of_stay=("length_of_stay", "mean"),
        )
        .sort_values(by="reservation_count", ascending=False)
        .reset_index(drop=True)
    )
    seasonal["avg_length_of_stay"] = seasonal["avg_length_of_stay"].round(2)

    by_hotel = (
        reservations_df.groupby("hotel_name", as_index=False)
        .agg(reservation_count=("reservation_id", "count"))
        .sort_values(by="reservation_count", ascending=False)
        .reset_index(drop=True)
    )

    by_room_type = (
        reservations_df.groupby("room_type", as_index=False)
        .agg(reservation_count=("reservation_id", "count"))
        .sort_values(by="reservation_count", ascending=False)
        .reset_index(drop=True)
    )

    by_currency = (
        payments_df.groupby("currency_code", as_index=False)
        .agg(payment_count=("payment_id", "count"))
        .sort_values(by="payment_count", ascending=False)
        .reset_index(drop=True)
    )

    return {
        "total_reservations": int(len(reservations_df)),
        "avg_length_of_stay": round(
            float(reservations_df["length_of_stay"].mean()), 2
        ),
        "seasonal_analysis": seasonal,
        "by_hotel": by_hotel,
        "by_room_type": by_room_type,
        "by_currency": by_currency,
    }


def _format_quality_report(guest_stats, res_stats, pay_stats, summaries):
    """Build a human-readable data quality report."""
    lines = [
        "VoyageStay Data Quality Report",
        "==============================",
        "",
        "1. Dataset Sizes",
        f"   - Guests loaded: {guest_stats['total_guests']}",
        f"   - Reservations loaded: {res_stats['total_reservations']}",
        f"   - Payments loaded: {pay_stats['total_payments']}",
        "",
        "2. Missing Values Found",
        "   Unexpected Missing Values:",
        f"   - Guest blank/N/A phones normalized to NA: "
        f"{guest_stats['missing_or_blank_phones']}",
        f"   - Guest blank countries normalized to NA: "
        f"{guest_stats['missing_or_blank_countries']}",
        f"   - Reservation key column nulls: {res_stats['missing_values']}",
        f"   - Payment unexpected missing values: "
        f"{pay_stats['unexpected_missing_values']}",
        "",
        "   Expected / Optional NULLs (Valid per Schema):",
        f"   - Payment exchange_rate_id NULL for INR payments "
        f"(no conversion needed): "
        f"{pay_stats['expected_nulls']['inr_null_exchange_rate_id']}",
        f"   - Payment transaction_ref NULL (optional in schema, e.g., cash): "
        f"{pay_stats['expected_nulls']['optional_null_transaction_ref']}",
        "",
        "3. Potential Duplicate Guest Groups",
        f"   - Duplicate groups (normalized name + phone): "
        f"{guest_stats['potential_duplicate_groups']}",
        f"   - Flagged guest rows: {guest_stats['potential_duplicate_rows']}",
        "",
        "4. Overlapping & Invalid Reservations",
        f"   - Overlapping non-cancelled pairs: "
        f"{res_stats['overlapping_pairs']}",
        f"   - Flagged reservation rows: "
        f"{res_stats['overlapping_flagged_rows']}",
        f"   - Invalid reservation records: {res_stats['invalid_records']}",
        f"   - Bookings on Maintenance rooms: "
        f"{res_stats['maintenance_room_bookings']}",
        "",
        "5. Cleaning Decisions & Reasons",
        "   - Guest names trimmed/title-cased and emails lowercased for "
        "consistent matching.",
        "   - Blank/N/A guest phones and blank countries converted to NA; "
        "country variants ('india', 'IND') mapped to 'India'.",
        "   - Potential duplicate guests flagged (is_potential_duplicate) "
        "rather than deleted to avoid merging distinct people sharing a "
        "contact number.",
        "   - Overlapping reservations flagged (is_overlapping) rather than "
        "silently deleted so all 3,000 reservations remain auditable.",
        "   - Payments are processed separately to preserve the "
        "one-row-per-reservation structure of the reservation dataset while "
        "retaining all individual payment records, original amounts, and "
        "currency codes.",
        "",
        "6. Summary Metrics",
        f"   - Overall average length of stay: "
        f"{summaries['avg_length_of_stay']} nights",
        f"   - Payment counts by currency: {pay_stats['currency_counts']}",
        "",
    ]
    return "\n".join(lines)


def run_cleaning_pipeline(db_path=None, output_dir=None, log_path=None):
    """Execute the Pandas cleaning pipeline and write CSV/report files."""
    logger = configure_logging(log_path=log_path)
    resolved_db = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
    resolved_out = (
        Path(output_dir) if output_dir is not None else DEFAULT_OUTPUT_DIR
    )
    resolved_out.mkdir(parents=True, exist_ok=True)

    logger.info("Starting data cleaning pipeline for %s.", resolved_db)
    try:
        tables = load_tables(resolved_db)
        cleaned_guests, guest_stats = clean_guests(tables["guests"])
        cleaned_reservations, res_stats = clean_reservations(
            tables["reservations"],
            cleaned_guests,
            tables["rooms"],
            tables["hotels"],
        )
        cleaned_payments, pay_stats = clean_payments(tables["payments"])
        summaries = compute_summaries(cleaned_reservations, cleaned_payments)
    except (FileNotFoundError, sqlite3.Error, KeyError, ValueError) as exc:
        logger.error("Data cleaning pipeline failed: %s", exc)
        raise

    if guest_stats["potential_duplicate_groups"] > 0:
        logger.warning(
            "Detected %d potential duplicate guest groups.",
            guest_stats["potential_duplicate_groups"],
        )
    if res_stats["overlapping_pairs"] > 0:
        logger.warning(
            "Detected %d overlapping non-cancelled reservation pairs.",
            res_stats["overlapping_pairs"],
        )
    if res_stats["invalid_records"] > 0:
        logger.warning(
            "Flagged %d invalid reservation records.",
            res_stats["invalid_records"],
        )
    if pay_stats["invalid_payment_dates"] > 0:
        logger.warning(
            "Found %d payments with invalid payment_date.",
            pay_stats["invalid_payment_dates"],
        )

    cleaned_reservations.to_csv(
        resolved_out / "cleaned_reservations.csv", index=False
    )
    cleaned_payments.to_csv(
        resolved_out / "cleaned_payments.csv", index=False
    )
    summaries["seasonal_analysis"].to_csv(
        resolved_out / "seasonal_analysis.csv", index=False
    )

    report_text = _format_quality_report(
        guest_stats, res_stats, pay_stats, summaries
    )
    (resolved_out / "data_quality_report.txt").write_text(
        report_text, encoding="utf-8"
    )
    logger.info(
        "Data cleaning completed: %d reservations, %d payments, %d guests.",
        res_stats["total_reservations"],
        pay_stats["total_payments"],
        guest_stats["total_guests"],
    )

    return {
        "guest_stats": guest_stats,
        "reservation_stats": res_stats,
        "payment_stats": pay_stats,
        "summaries": summaries,
        "output_dir": resolved_out,
    }
