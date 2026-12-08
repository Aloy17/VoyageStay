"""SQL analysis, query-plan optimization, and Pandas cross-check."""

from pathlib import Path
import sqlite3
import sys

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "voyagestay.db"
DEFAULT_ANALYSIS_SQL = PROJECT_ROOT / "database" / "analysis.sql"
DEFAULT_SEASONAL_CSV = (
    PROJECT_ROOT / "data" / "processed" / "seasonal_analysis.csv"
)


def load_named_queries(sql_path: Path | None = None) -> dict[str, str]:
    """Parse -- @name: <key> SQL blocks from database/analysis.sql."""
    resolved = Path(sql_path) if sql_path is not None else DEFAULT_ANALYSIS_SQL
    if not resolved.is_file():
        raise FileNotFoundError(f"SQL analysis file not found: {resolved}")

    queries: dict[str, str] = {}
    current_name: str | None = None
    buffer: list[str] = []

    for line in resolved.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("-- @name:"):
            if current_name is not None:
                queries[current_name] = "\n".join(buffer).strip()
            current_name = stripped.split(":", 1)[1].strip()
            buffer = []
        elif current_name is not None:
            buffer.append(line)

    if current_name is not None:
        queries[current_name] = "\n".join(buffer).strip()

    return queries


def explain_query_plan(
    conn: sqlite3.Connection,
    query: str,
    params: tuple = (),
) -> list[str]:
    """Return EXPLAIN QUERY PLAN detail lines for a parameterized query."""
    rows = conn.execute(f"EXPLAIN QUERY PLAN {query}", params).fetchall()
    return [str(row[-1]) for row in rows]


def cross_check_seasonal_analysis(
    conn: sqlite3.Connection,
    csv_path: Path | None = None,
    tolerance: float = 0.01,
) -> dict:
    """Compare SQL seasonal_stay_analysis view against Pandas CSV output."""
    resolved_csv = (
        Path(csv_path) if csv_path is not None else DEFAULT_SEASONAL_CSV
    )
    if not resolved_csv.is_file():
        raise FileNotFoundError(
            f"Pandas seasonal CSV not found at {resolved_csv}"
        )

    sql_rows = conn.execute(
        "SELECT season, reservation_count, avg_length_of_stay "
        "FROM seasonal_stay_analysis;"
    ).fetchall()
    sql_map = {
        str(season): (int(count), float(avg_stay))
        for season, count, avg_stay in sql_rows
    }

    pandas_df = pd.read_csv(resolved_csv)
    pandas_map = {
        str(row["season"]): (
            int(row["reservation_count"]),
            float(row["avg_length_of_stay"]),
        )
        for _, row in pandas_df.iterrows()
    }

    all_seasons = sorted(set(sql_map.keys()) | set(pandas_map.keys()))
    comparisons: list[dict] = []
    all_match = len(all_seasons) == 4

    for season in all_seasons:
        sql_vals = sql_map.get(season)
        pd_vals = pandas_map.get(season)
        if sql_vals is None or pd_vals is None:
            all_match = False
            comparisons.append(
                {
                    "season": season,
                    "sql_count": sql_vals[0] if sql_vals else None,
                    "pandas_count": pd_vals[0] if pd_vals else None,
                    "sql_avg": sql_vals[1] if sql_vals else None,
                    "pandas_avg": pd_vals[1] if pd_vals else None,
                    "match": False,
                }
            )
            continue

        count_ok = sql_vals[0] == pd_vals[0]
        avg_ok = abs(sql_vals[1] - pd_vals[1]) <= tolerance
        row_match = count_ok and avg_ok
        if not row_match:
            all_match = False

        comparisons.append(
            {
                "season": season,
                "sql_count": sql_vals[0],
                "pandas_count": pd_vals[0],
                "sql_avg": sql_vals[1],
                "pandas_avg": pd_vals[1],
                "match": row_match,
            }
        )

    return {"all_match": all_match, "comparisons": comparisons}


def run_sql_analysis(
    db_path: Path | None = None,
    sql_path: Path | None = None,
    csv_path: Path | None = None,
) -> dict:
    """Execute analytical SQL, index optimization, and seasonal cross-check."""
    resolved_db = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
    if not resolved_db.is_file():
        raise FileNotFoundError(f"Database not found at {resolved_db}")

    queries = load_named_queries(sql_path)
    conn = sqlite3.connect(resolved_db)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")

        with conn:
            conn.execute(queries["create_seasonal_view"])

        seasonal_view = conn.execute(queries["query_seasonal_view"]).fetchall()
        sample_joins = conn.execute(
            queries["join_reservations"], (5,)
        ).fetchall()
        hotel_counts = conn.execute(
            queries["reservations_per_hotel"]
        ).fetchall()
        currency_rev = conn.execute(queries["revenue_by_currency"]).fetchall()
        total_rev = conn.execute(queries["total_inr_revenue"]).fetchone()
        hotel_rank = conn.execute(
            queries["hotel_performance_cte_and_rank"]
        ).fetchall()
        running_rev = conn.execute(
            queries["running_total_revenue"], (10,)
        ).fetchall()

        opt_params = ("2026-06-01", "2026-09-30")
        plan_before = explain_query_plan(
            conn, queries["optimization_target_query"], opt_params
        )
        with conn:
            conn.execute(queries["create_payment_date_index"])
        plan_after = explain_query_plan(
            conn, queries["optimization_target_query"], opt_params
        )
        opt_rows = conn.execute(
            queries["optimization_target_query"], opt_params
        ).fetchall()

        cross_check = cross_check_seasonal_analysis(conn, csv_path=csv_path)

        return {
            "seasonal_view": seasonal_view,
            "sample_joins": sample_joins,
            "hotel_counts": hotel_counts,
            "currency_rev": currency_rev,
            "total_rev": total_rev,
            "hotel_rank": hotel_rank,
            "running_rev": running_rev,
            "plan_before": plan_before,
            "plan_after": plan_after,
            "optimized_row_count": len(opt_rows),
            "cross_check": cross_check,
        }
    finally:
        conn.close()


def print_analysis_report(results: dict) -> None:
    """Print SQL analysis results, query plans, and Pandas cross-check."""
    print("=== VoyageStay SQL Analysis ===")

    print("\n1. Seasonal Stay Analysis View (seasonal_stay_analysis):")
    for season, count, avg_s, min_s, max_s in results["seasonal_view"]:
        print(
            f"   {season:12s} | Reservations: {count:4d} | "
            f"Avg: {avg_s:.2f} | Min: {min_s} | Max: {max_s}"
        )

    print("\n2. Hotel Performance & Revenue Ranking (CTE + RANK()):")
    for rank, name, total_r, active_r, rev_inr in results["hotel_rank"]:
        print(
            f"   #{rank} {name:30s} | Total: {total_r:4d} | "
            f"Active: {active_r:4d} | Revenue: INR {rev_inr:,.2f}"
        )

    print("\n3. Payment Revenue by Currency (Non-Refunded):")
    for curr, cnt, orig_sum, inr_sum in results["currency_rev"]:
        print(
            f"   {curr}: {cnt:4d} payments | Orig: {orig_sum:14,.2f} | "
            f"INR: {inr_sum:14,.2f}"
        )
    tot_cnt, tot_inr = results["total_rev"]
    print(f"   TOTAL: {tot_cnt} payments | INR {tot_inr:,.2f}")

    print("\n4. Index Optimization (idx_payments_payment_date):")
    print(f"   Before index: {results['plan_before']}")
    print(f"   After index:  {results['plan_after']}")
    print(f"   Monsoon payments matched: {results['optimized_row_count']}")

    print("\n5. SQL View vs Pandas seasonal_analysis.csv Cross-Check:")
    for row in results["cross_check"]["comparisons"]:
        print(
            f"   {row['season']:12s} | SQL=({row['sql_count']}, "
            f"{row['sql_avg']}) | Pandas=({row['pandas_count']}, "
            f"{row['pandas_avg']}) | Match={row['match']}"
        )
    print(
        f"   Overall cross-check match: {results['cross_check']['all_match']}"
    )


if __name__ == "__main__":
    output = run_sql_analysis()
    print_analysis_report(output)
    sys.exit(0 if output["cross_check"]["all_match"] else 1)
