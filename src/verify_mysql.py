"""Compare the MySQL 8 RFM result with the pandas result.

The MySQL output is exported by the commands in reports/mysql_verification.md and
kept as data/processed/mysql_rfm_validation.tsv. This script reconciles it
without needing a live database connection, so the comparison can be rerun on a
machine where MySQL is not currently running.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mysql-tsv", default="data/processed/mysql_rfm_validation.tsv"
    )
    parser.add_argument("--rfm", default="data/processed/rfm_scored.csv")
    parser.add_argument("--output", default="data/processed/mysql_validation.json")
    args = parser.parse_args()

    mysql = pd.read_csv(
        args.mysql_tsv,
        sep="\t",
        encoding="utf-8",
        dtype={"customer_id": "string"},
    )
    pandas_df = pd.read_csv(
        args.rfm,
        dtype={"customer_id": "string"},
    )
    mysql["customer_id"] = mysql["customer_id"].astype("string")
    pandas_df["customer_id"] = pandas_df["customer_id"].astype("string")

    merged = pandas_df.merge(
        mysql,
        on="customer_id",
        how="outer",
        suffixes=("_pandas", "_mysql"),
        indicator=True,
    )
    both = merged.loc[merged["_merge"] == "both"].copy()
    comparisons = {
        "customers_only_in_pandas": int((merged["_merge"] == "left_only").sum()),
        "customers_only_in_mysql": int((merged["_merge"] == "right_only").sum()),
        "last_order_time_mismatches": int(
            (both["last_order_time_pandas"] != both["last_order_time_mysql"]).sum()
        ),
        "recency_mismatches": int(
            (both["recency_pandas"] != both["recency_mysql"]).sum()
        ),
        "frequency_mismatches": int(
            (both["frequency_pandas"] != both["frequency_mysql"]).sum()
        ),
        "monetary_mismatches": int(
            (
                (both["monetary_pandas"] - both["monetary_mysql"]).abs() > 0.01
            ).sum()
        ),
        "r_score_mismatches": int(
            (both["r_score_pandas"] != both["r_score_mysql"]).sum()
        ),
        "f_score_mismatches": int(
            (both["f_score_pandas"] != both["f_score_mysql"]).sum()
        ),
        "m_score_mismatches": int(
            (both["m_score_pandas"] != both["m_score_mysql"]).sum()
        ),
        "segment_mismatches": int(
            (both["segment_pandas"] != both["segment_mysql"]).sum()
        ),
    }
    crosswalk = (
        both.groupby(["segment_pandas", "segment_mysql"], observed=True)
        .size()
        .reset_index(name="customers")
        .sort_values(["segment_pandas", "segment_mysql"])
    )
    crosswalk.to_csv("reports/mysql_segment_crosswalk.csv", index=False)

    validation = {
        "engine": "MySQL 8.4.11",
        "note": "MySQL 8.4.11 executed on 2026-12-30; the Python result remains the canonical 8-class label source.",
        "mysql_counts": {
            "customers": int(mysql["customer_id"].nunique()),
            "orders": int(mysql["frequency"].sum()),
            "revenue": round(float(mysql["monetary"].sum()), 2),
        },
        "pandas_counts": {
            "customers": int(pandas_df["customer_id"].nunique()),
            "orders": int(pandas_df["frequency"].sum()),
            "revenue": round(float(pandas_df["monetary"].sum()), 2),
        },
        "mysql_segment_counts": {
            str(key): int(value) for key, value in mysql["segment"].value_counts().items()
        },
        "pandas_segment_counts": {
            str(key): int(value) for key, value in pandas_df["segment"].value_counts().items()
        },
        "comparisons": comparisons,
    }
    Path(args.output).write_text(
        json.dumps(validation, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("MySQL counts:", validation["mysql_counts"])
    print("Pandas counts:", validation["pandas_counts"])
    print("Comparisons:", comparisons)
    print("Wrote", args.output)


if __name__ == "__main__":
    main()
