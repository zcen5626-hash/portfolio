import json
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parents[1]


def read_json(name: str) -> dict:
    return json.loads((BASE_DIR / name).read_text(encoding="utf-8"))


def test_cleaning_funnel_and_final_counts():
    summary = read_json("data/processed/cleaning_summary.json")
    assert summary["raw_rows"] - sum(step["dropped"] for step in summary["row_funnel"]) == summary["final"]["rows"]
    assert summary["final"]["rows"] == 388475
    assert summary["final"]["customers"] == 4324
    assert summary["final"]["orders"] == 18283
    assert summary["final"]["revenue"] == 8351998.73
    assert summary["match_cancellations"] is True
    assert summary["cancellation_match"]["matched_positive_rows"] == 2761


def test_clean_orders_are_analytical_table():
    orders = pd.read_csv(
        BASE_DIR / "data/processed/orders_clean.csv.gz",
        dtype={"order_id": "string", "customer_id": "string"},
        parse_dates=["order_time"],
    )
    assert not orders["customer_id"].isna().any()
    assert (orders["amount"] > 0).all()
    assert not orders["order_id"].str.upper().str.startswith("C").any()
    assert orders["order_time"].notna().all()
    assert not orders.duplicated().any()


def test_rfm_contract_and_totals():
    orders = pd.read_csv(
        BASE_DIR / "data/processed/orders_clean.csv.gz",
        dtype={"order_id": "string", "customer_id": "string"},
    )
    rfm = pd.read_csv(BASE_DIR / "data/processed/rfm_scored.csv", dtype={"customer_id": "string"})
    summary = read_json("data/processed/rfm_summary.json")
    assert rfm["customer_id"].is_unique
    assert (rfm["recency"] >= 0).all()
    assert (rfm["frequency"] >= 1).all()
    assert (rfm["monetary"] > 0).all()
    for column in ("r_score", "f_score", "m_score"):
        assert rfm[column].between(1, 5).all()
    assert len(rfm) == orders["customer_id"].nunique() == summary["customers"]
    assert int(rfm["frequency"].sum()) == orders["order_id"].nunique() == summary["orders"]
    assert round(float(rfm["monetary"].sum()), 2) == summary["revenue"]
    assert rfm["segment"].nunique() == 8
    assert summary["snapshot_date"] == "2011-12-10"


def test_mysql_reconciliation_is_documented():
    validation = read_json("data/processed/mysql_validation.json")
    assert validation["mysql_counts"] == {
        "customers": 4324,
        "orders": 18283,
        "revenue": 8351998.73,
    }
    assert validation["mysql_counts"] == validation["pandas_counts"]
    assert validation["comparisons"]["recency_mismatches"] == 0
    assert validation["comparisons"]["frequency_mismatches"] == 0
    assert validation["comparisons"]["monetary_mismatches"] == 0
    assert validation["comparisons"]["segment_mismatches"] == 2


def test_sql_reconciliation_is_documented():
    validation = read_json("data/processed/sql_validation.json")
    assert validation["sql_totals"]["customers"] == validation["pandas_totals"]["customers"]
    assert validation["sql_totals"]["orders"] == validation["pandas_totals"]["orders"]
    assert validation["sql_totals"]["revenue"] == validation["pandas_totals"]["revenue"]
    assert validation["comparisons"]["recency_mismatches"] == 0
    assert validation["comparisons"]["frequency_mismatches"] == 0
    assert validation["comparisons"]["monetary_mismatches"] == 0
    assert validation["comparisons"]["segment_mismatches"] == 2
    assert validation["mysql_scripts_syntax"]["parsed"] is True
