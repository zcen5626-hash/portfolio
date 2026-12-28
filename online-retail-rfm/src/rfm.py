"""Compute customer-level RFM metrics, quintile scores and eight segments.

The reference date defaults to the day after the last order. Recency is lower-is-better;
Frequency (distinct order_id) and Monetary (sum of positive cleaned amount) are
higher-is-better. Scores are 1-5 using rank(method="first") + qcut(5), which avoids
qcut duplicate-edge errors when many customers share the same value.

Usage:
    python src/rfm.py --input data/processed/orders_clean.csv.gz \
        --output data/processed/rfm_scored.csv \
        --summary data/processed/rfm_summary.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

SEGMENT_ORDER = [
    "重要价值客户",
    "重要发展客户",
    "重要保持客户",
    "重要挽留客户",
    "一般价值客户",
    "一般发展客户",
    "一般保持客户",
    "一般挽留客户",
]
REQUIRED_COLUMNS = ["customer_id", "order_id", "order_time", "amount"]


def score_quintile(values: pd.Series, higher_is_better: bool) -> pd.Series:
    """Return 1-5 scores; ties are broken deterministically by the sorted row order."""
    if len(values) < 5:
        raise ValueError("At least 5 customers are required for five RFM score groups.")
    ranks = values.rank(method="first", ascending=True)
    bins = pd.qcut(ranks, q=5, labels=False, duplicates="raise").astype("int8") + 1
    if not higher_is_better:
        bins = 6 - bins
    return bins.astype("int8")


def assign_segment(row: pd.Series, high: int) -> str:
    """Map high/low R, F, M combinations to the eight standard RFM segments."""
    r_high = row["r_score"] >= high
    f_high = row["f_score"] >= high
    m_high = row["m_score"] >= high

    conditions = [
        r_high and f_high and m_high,
        r_high and not f_high and m_high,
        not r_high and f_high and m_high,
        not r_high and not f_high and m_high,
        r_high and f_high and not m_high,
        r_high and not f_high and not m_high,
        not r_high and f_high and not m_high,
    ]
    labels = SEGMENT_ORDER[:7]
    for condition, label in zip(conditions, labels):
        if condition:
            return label
    return SEGMENT_ORDER[-1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Cleaned order-line CSV/CSV.GZ.")
    parser.add_argument("--output", default="data/processed/rfm_scored.csv")
    parser.add_argument("--summary", default="data/processed/rfm_summary.json")
    parser.add_argument(
        "--snapshot",
        default=None,
        help="Reference date as YYYY-MM-DD. Defaults to max(order_time) date + 1 day.",
    )
    parser.add_argument(
        "--high-threshold",
        type=int,
        default=4,
        choices=[2, 3, 4, 5],
        help="A score >= this value is treated as high when forming segments.",
    )
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        raise SystemExit(f"Input not found: {input_path}")

    orders = pd.read_csv(
        input_path,
        dtype={"customer_id": "string", "order_id": "string"},
        parse_dates=["order_time"],
        low_memory=False,
    )
    missing = [column for column in REQUIRED_COLUMNS if column not in orders.columns]
    if missing:
        raise SystemExit(f"Missing required columns: {', '.join(missing)}")
    if orders[REQUIRED_COLUMNS].isna().any().any():
        raise SystemExit("Cleaned input still contains nulls in required RFM columns.")
    if (orders["amount"] <= 0).any():
        raise SystemExit("Cleaned input must have strictly positive amount values.")
    if orders.empty:
        raise SystemExit("Cleaned input has no rows.")

    orders = orders.sort_values("customer_id", kind="mergesort").reset_index(drop=True)
    last_order_max = orders["order_time"].max().normalize()
    if args.snapshot:
        snapshot = pd.Timestamp(args.snapshot).normalize()
    else:
        snapshot = last_order_max + pd.Timedelta(days=1)
    if snapshot < last_order_max:
        raise SystemExit(
            f"Snapshot {snapshot.date()} is earlier than the last order date {last_order_max.date()}."
        )

    rfm = (
        orders.groupby("customer_id", as_index=False, sort=True)
        .agg(
            first_order_time=("order_time", "min"),
            last_order_time=("order_time", "max"),
            frequency=("order_id", "nunique"),
            monetary=("amount", "sum"),
        )
        .sort_values("customer_id", kind="mergesort")
        .reset_index(drop=True)
    )
    last_order_dates = rfm["last_order_time"].dt.normalize()
    rfm["recency"] = (snapshot - last_order_dates).dt.days.astype("int64")
    rfm["frequency"] = rfm["frequency"].astype("int64")
    rfm["monetary"] = rfm["monetary"].round(2)
    rfm["avg_order_value"] = (rfm["monetary"] / rfm["frequency"]).round(2)

    rfm["r_score"] = score_quintile(rfm["recency"], higher_is_better=False)
    rfm["f_score"] = score_quintile(rfm["frequency"], higher_is_better=True)
    rfm["m_score"] = score_quintile(rfm["monetary"], higher_is_better=True)
    rfm["segment"] = rfm.apply(assign_segment, axis=1, high=args.high_threshold)

    if rfm["segment"].isna().any() or not rfm["segment"].isin(SEGMENT_ORDER).all():
        raise SystemExit("Segment assignment produced an unexpected label.")
    if not rfm["r_score"].between(1, 5).all():
        raise SystemExit("RFM scores must be between 1 and 5.")

    output_frame = rfm[
        [
            "customer_id",
            "first_order_time",
            "last_order_time",
            "recency",
            "frequency",
            "monetary",
            "avg_order_value",
            "r_score",
            "f_score",
            "m_score",
            "segment",
        ]
    ].copy()
    output_path = Path(args.output)
    summary_path = Path(args.summary)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    output_frame.to_csv(
        output_path, index=False, encoding="utf-8", date_format="%Y-%m-%d %H:%M:%S"
    )

    segment_counts = (
        rfm["segment"].value_counts().reindex(SEGMENT_ORDER, fill_value=0).astype("int64")
    )
    segment_revenue = (
        rfm.groupby("segment")["monetary"].sum().reindex(SEGMENT_ORDER, fill_value=0).round(2)
    )
    segment_summary = []
    for segment in SEGMENT_ORDER:
        count = int(segment_counts[segment])
        revenue = float(segment_revenue[segment])
        segment_summary.append(
            {
                "segment": segment,
                "customers": count,
                "customer_share": round(count / len(rfm), 4) if len(rfm) else 0,
                "revenue": round(revenue, 2),
                "revenue_share": round(revenue / rfm["monetary"].sum(), 4)
                if rfm["monetary"].sum()
                else 0,
            }
        )

    score_distribution = {
        column: {
            str(score): int((rfm[column] == score).sum()) for score in range(1, 6)
        }
        for column in ("r_score", "f_score", "m_score")
    }
    repeat_customers = int((rfm["frequency"] >= 2).sum())
    summary = {
        "snapshot_date": snapshot.date().isoformat(),
        "high_threshold": args.high_threshold,
        "customers": int(len(rfm)),
        "orders": int(rfm["frequency"].sum()),
        "revenue": round(float(rfm["monetary"].sum()), 2),
        "repeat_customers": repeat_customers,
        "repeat_rate": round(repeat_customers / len(rfm), 4) if len(rfm) else 0,
        "avg_order_value": round(float(rfm["monetary"].sum()) / rfm["frequency"].sum(), 2)
        if rfm["frequency"].sum()
        else 0,
        "method": {
            "recency": "(snapshot_date - date(last_order_time)) in days",
            "frequency": "COUNT(DISTINCT order_id)",
            "monetary": "SUM(cleaned amount)",
            "scores": "1-5 quintiles: rank(method='first') then qcut(5); R is reversed",
            "segments": "R/F/M score >= high_threshold is high; all 8 combinations mapped",
        },
        "segment_summary": segment_summary,
        "score_distribution": score_distribution,
        "input_rows": int(len(orders)),
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Snapshot date: {snapshot.date()}")
    print(f"Customers: {len(rfm):,}; orders: {rfm['frequency'].sum():,}; revenue: {rfm['monetary'].sum():,.2f}")
    print("Segment counts:")
    for row in segment_summary:
        print(f"  {row['segment']}: {row['customers']:,} ({row['customer_share']:.1%})")
    print(f"Wrote: {output_path}")
    print(f"Summary: {summary_path}")


if __name__ == "__main__":
    main()
