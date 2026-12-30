"""Re-run the RFM aggregation in DuckDB and reconcile it with pandas.

MySQL is the deliverable SQL dialect, but many local Windows machines do not have
a MySQL 8 server. This script executes the same logic in DuckDB, records the
raw R/F/M reconciliation, and reports score-boundary differences instead of
pretending the two window functions are identical.
"""

from __future__ import annotations

import json
from pathlib import Path

import duckdb
import pandas as pd


def parse_mysql_scripts() -> dict[str, object]:
    """Parse (do not execute) the MySQL files with sqlglot when available."""
    try:
        import sqlglot
    except ImportError:
        return {"parsed": False, "reason": "sqlglot not installed"}
    parsed = []
    for path in sorted(Path("sql").glob("*.sql")):
        if path.name == "rfm_duckdb.sql":
            continue
        sqlglot.parse(path.read_text(encoding="utf-8"), read="mysql")
        parsed.append(path.name)
    return {"parsed": True, "version": sqlglot.__version__, "files": parsed}


def main() -> None:
    con = duckdb.connect()
    con.execute(
        """
        CREATE OR REPLACE TABLE orders_clean AS
        SELECT *
        FROM read_csv_auto(
            'data/processed/orders_clean.csv.gz',
            header = true,
            sample_size = -1
        )
        """
    )
    totals = con.execute(
        """
        SELECT
          COUNT(*) AS rows_count,
          COUNT(DISTINCT customer_id) AS customers,
          COUNT(DISTINCT order_id) AS orders,
          ROUND(SUM(amount), 2) AS revenue
        FROM orders_clean
        """
    ).fetchone()
    sql_result = con.execute(Path("sql/rfm_duckdb.sql").read_text(encoding="utf-8")).fetchdf()

    pandas_result = pd.read_csv(
        "data/processed/rfm_scored.csv",
        dtype={"customer_id": "string"},
    )
    sql_result["customer_id"] = sql_result["customer_id"].astype("string")
    pandas_result["customer_id"] = pandas_result["customer_id"].astype("string")

    merged = pandas_result.merge(
        sql_result[
            [
                "customer_id",
                "recency",
                "frequency",
                "monetary",
                "r_score",
                "f_score",
                "m_score",
                "segment",
            ]
        ],
        on="customer_id",
        how="outer",
        suffixes=("_pandas", "_sql"),
        indicator=True,
    )
    both = merged.loc[merged["_merge"] == "both"].copy()
    comparisons = {
        "customers_only_in_pandas": int((merged["_merge"] == "left_only").sum()),
        "customers_only_in_sql": int((merged["_merge"] == "right_only").sum()),
        "recency_mismatches": int((both["recency_pandas"] != both["recency_sql"]).sum()),
        "frequency_mismatches": int((both["frequency_pandas"] != both["frequency_sql"]).sum()),
        "monetary_mismatches": int(
            (
                (both["monetary_pandas"] - both["monetary_sql"]).abs() > 0.01
            ).sum()
        ),
        "r_score_mismatches": int((both["r_score_pandas"] != both["r_score_sql"]).sum()),
        "f_score_mismatches": int((both["f_score_pandas"] != both["f_score_sql"]).sum()),
        "m_score_mismatches": int((both["m_score_pandas"] != both["m_score_sql"]).sum()),
        "segment_mismatches": int((both["segment_pandas"] != both["segment_sql"]).sum()),
    }
    segment_counts = (
        both.groupby(["segment_pandas", "segment_sql"], observed=True)
        .size()
        .reset_index(name="customers")
        .sort_values(["segment_pandas", "segment_sql"])
    )
    segment_counts.to_csv("reports/sql_segment_crosswalk.csv", index=False)

    validation = {
        "engine": f"DuckDB {duckdb.__version__}",
        "note": "DuckDB equivalent; actual MySQL 8.4.11 execution is recorded in data/processed/mysql_validation.json.",
        "sql_files": sorted(path.name for path in Path("sql").glob("*.sql")),
        "sql_totals": {
            "rows": int(totals[0]),
            "customers": int(totals[1]),
            "orders": int(totals[2]),
            "revenue": float(totals[3]),
        },
        "pandas_totals": {
            "customers": int(pandas_result["customer_id"].nunique()),
            "orders": int(pandas_result["frequency"].sum()),
            "revenue": round(float(pandas_result["monetary"].sum()), 2),
        },
        "comparisons": comparisons,
        "mysql_scripts_syntax": parse_mysql_scripts(),
        "segment_mismatch_crosswalk_rows": int(
            (segment_counts["segment_pandas"] != segment_counts["segment_sql"]).sum()
        ),
    }
    Path("data/processed/sql_validation.json").write_text(
        json.dumps(validation, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("SQL totals:", validation["sql_totals"])
    print("Pandas totals:", validation["pandas_totals"])
    print("Comparisons:", comparisons)
    print("Wrote data/processed/sql_validation.json")


if __name__ == "__main__":
    main()
