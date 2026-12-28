"""Clean order-line data for the Online Retail RFM project.

The source CSV uses Windows-1252, not UTF-8, so encoding is an explicit input
rather than something the script guesses. Amount is derived as quantity * unit
price. Every filter records rows before/after in the JSON audit; outliers are
kept and handled separately in the report.

Usage:
    python src/clean_data.py --input data/raw/online-retail/Online_Retail.csv \
        --output data/processed/orders_clean.csv.gz \
        --report data/processed/cleaning_summary.json \
        --encoding cp1252 --datetime-format "%m/%d/%y %H:%M" \
        --timezone Europe/London --currency GBP --exclude-non-product \
        --non-product-codes "POST,DOT,..."
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pandas as pd

# Column aliases are matched after lower-casing and removing spaces, "_" and "-".
COLUMN_ALIASES: dict[str, list[str]] = {
    "order_id": ["invoice_no", "invoice", "order_id", "order_no", "订单号", "订单编号"],
    "customer_id": [
        "customer_id",
        "customer_id_number",
        "user_id",
        "客户id",
        "客户编号",
        "用户id",
        "用户编号",
    ],
    "order_time": [
        "invoice_date",
        "order_time",
        "order_date",
        "下单时间",
        "订单时间",
        "交易时间",
    ],
    "quantity": ["quantity", "qty", "数量", "购买数量"],
    "unit_price": ["unit_price", "price", "单价", "商品单价"],
    "amount": ["amount", "revenue", "sales", "line_total", "金额", "销售额", "实付金额"],
    "stock_code": ["stock_code", "sku", "product_code", "商品编码", "商品编号"],
    "description": ["description", "product_name", "title", "商品名称", "商品描述"],
    "country": ["country", "国家", "地区"],
    "status": ["status", "order_status", "订单状态"],
}

KEY_COLUMNS = ("order_id", "customer_id", "order_time")
VALUE_COLUMNS = ("quantity", "unit_price", "amount")
FINAL_COLUMNS = (
    "order_id",
    "customer_id",
    "order_time",
    "quantity",
    "unit_price",
    "amount",
    "stock_code",
    "description",
    "country",
)
CANCEL_STATUSES = {
    "cancelled",
    "canceled",
    "returned",
    "return",
    "refund",
    "refunded",
    "void",
    "已取消",
    "取消",
    "退货",
    "退款",
    "作废",
}
DEFAULT_NON_PRODUCT_CODES = "POST,D,M,BANK CHARGES,PADS,CRUK,ADJUST"


def normalize_column_name(name: object) -> str:
    """Return a comparable column name (lower-case, spaces/punctuation removed)."""
    return re.sub(r"[\s_\-]+", "", str(name).strip().lower())


def normalize_identifier(series: pd.Series) -> pd.Series:
    """Normalize IDs read from Excel floats or strings without losing leading IDs."""
    result = series.astype("string").str.strip()
    result = result.str.replace(r"\.0$", "", regex=True)
    result = result.mask(result.str.lower().isin({"", "nan", "none", "<na>"}))
    return result


def read_input(path: Path, sheet: str, encoding: str) -> pd.DataFrame:
    """Read xlsx/xls/csv/csv.gz, optionally concatenating all Excel sheets."""
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xls"}:
        if str(sheet).lower() == "all":
            parts = pd.read_excel(path, sheet_name=None)
            frames = list(parts.values())
            raw = pd.concat(frames, ignore_index=True)
        else:
            sheet_value: int | str = int(sheet) if str(sheet).isdigit() else str(sheet)
            raw = pd.read_excel(path, sheet_name=sheet_value)
    else:
        raw = pd.read_csv(path, low_memory=False, encoding=encoding)
    return raw


def map_columns(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str], list[str]]:
    """Rename source columns to the canonical schema and report what was mapped."""
    normalized: dict[str, object] = {}
    for column in raw.columns:
        normalized.setdefault(normalize_column_name(column), column)

    rename: dict[object, str] = {}
    mapping: dict[str, str] = {}
    missing: list[str] = []
    mapped_targets: set[str] = set()

    for target, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            source = normalized.get(normalize_column_name(alias))
            if source is not None and target not in mapped_targets:
                rename[source] = target
                mapping[target] = str(source)
                mapped_targets.add(target)
                break
        if target in KEY_COLUMNS and target not in mapping:
            missing.append(target)

    frame = raw.rename(columns=rename)
    return frame, mapping, missing


def drop_rows(
    frame: pd.DataFrame,
    keep: pd.Series,
    label: str,
    audit: list[dict[str, object]],
) -> pd.DataFrame:
    before = len(frame)
    dropped = frame.loc[~keep]
    amount_removed = (
        round(float(dropped["amount"].sum()), 2) if "amount" in dropped.columns else None
    )
    result = frame.loc[keep].copy()
    audit.append(
        {
            "step": label,
            "rows_before": int(before),
            "rows_after": int(len(result)),
            "dropped": int(before - len(result)),
            "amount_removed": amount_removed,
        }
    )
    return result


def to_number(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


def match_cancelled_purchases(frame: pd.DataFrame) -> tuple[set[int], dict[str, int | float]]:
    """Find positive lines that exactly reverse a later C invoice.

    Online Retail records a cancellation as a separate negative line. Dropping
    only that negative line leaves the original purchase in the customer's
    history. This function matches customer + stock + quantity + price and
    chooses the closest earlier positive line, one-to-one. It is deliberately
    conservative: partial returns, price changes and ambiguous matches stay in
    the unmatched bucket and are disclosed rather than forced into a netting
    rule.
    """
    required = {"order_id", "customer_id", "stock_code", "quantity", "unit_price", "order_time"}
    if not required.issubset(frame.columns):
        return set(), {"c_lines": 0, "matched_c_lines": 0, "matched_positive_rows": 0}

    work = frame.loc[
        frame["order_id"].astype("string").str.upper().str.startswith("C")
        & (frame["quantity"] < 0)
        & (frame["unit_price"] > 0)
    ].copy()
    positive = frame.loc[
        (frame["quantity"] > 0)
        & (frame["unit_price"] > 0)
        & ~frame["order_id"].astype("string").str.upper().str.startswith("C")
    ].copy()
    if work.empty or positive.empty:
        return set(), {
            "c_lines": int(len(work)),
            "matched_c_lines": 0,
            "matched_positive_rows": 0,
            "unmatched_c_lines": int(len(work)),
        }

    def make_key(part: pd.DataFrame, signed: bool) -> pd.Series:
        quantity = -part["quantity"] if signed else part["quantity"]
        return (
            part["customer_id"].astype("string")
            + "|"
            + part["stock_code"].astype("string").str.upper().str.strip()
            + "|"
            + quantity.astype("Int64").astype("string")
            + "|"
            + part["unit_price"].round(2).astype("string")
        )

    work["_key"] = make_key(work, signed=True)
    positive["_key"] = make_key(positive, signed=False)
    work["_c_row"] = work.index
    positive["_p_row"] = positive.index
    pairs = work[["_c_row", "_key", "order_time", "order_id"]].merge(
        positive[["_p_row", "_key", "order_time", "order_id"]],
        on="_key",
        how="inner",
        suffixes=("_c", "_p"),
    )
    pairs = pairs.loc[pairs["order_time_p"] <= pairs["order_time_c"]].copy()
    pairs["_days"] = (
        pairs["order_time_c"] - pairs["order_time_p"]
    ).dt.total_seconds() / 86400.0
    pairs = pairs.sort_values(["_c_row", "_days", "_p_row"])
    matched = pairs.drop_duplicates("_c_row", keep="first").drop_duplicates("_p_row", keep="first")
    matched_rows = set(int(row) for row in matched["_p_row"])
    matched_c_rows = set(int(row) for row in matched["_c_row"])
    unmatched_c = work.loc[~work["_c_row"].isin(matched_c_rows)]
    stats: dict[str, int | float] = {
        "c_lines": int(len(work)),
        "candidate_pairs": int(len(pairs)),
        "matched_c_lines": int(len(matched)),
        "matched_positive_rows": int(len(matched)),
        "matched_c_invoices": int(matched["order_id_c"].nunique()),
        "matched_positive_invoices": int(matched["order_id_p"].nunique()),
        "matched_positive_amount": round(
            float(frame.loc[list(matched_rows), "amount"].sum()), 2
        ),
        "matched_c_amount": round(
            float(work.loc[work["_c_row"].isin(matched_c_rows), "amount"].sum()), 2
        ),
        "unmatched_c_lines": int(len(unmatched_c)),
        "unmatched_c_amount": round(float(unmatched_c["amount"].sum()), 2),
        "same_day_matches": int((matched["_days"] == 0).sum()),
    }
    return matched_rows, stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Raw xlsx/xls/csv/csv.gz file.")
    parser.add_argument(
        "--output", default="data/processed/orders_clean.csv.gz", help="Cleaned line-item file."
    )
    parser.add_argument(
        "--report",
        default="data/processed/cleaning_summary.json",
        help="JSON file for the cleaning audit.",
    )
    parser.add_argument(
        "--sheet",
        default="0",
        help="Excel sheet name/index, or 'all' for Online Retail II.",
    )
    parser.add_argument(
        "--dayfirst",
        action="store_true",
        help="Interpret ambiguous day/month values as day-first. UCI uses month-first.",
    )
    parser.add_argument(
        "--datetime-format",
        default=None,
        help="Optional strptime format for order_time, e.g. '%%m/%%d/%%y %%H:%%M'. "
        "Passing it avoids locale-dependent parsing on this source file.",
    )
    parser.add_argument(
        "--encoding",
        default="utf-8",
        help="Encoding for CSV inputs. Online Retail's Kaggle copy is cp1252.",
    )
    parser.add_argument(
        "--timezone",
        default="source-local",
        help="Label of the single analysis timezone, e.g. Europe/London. "
        "For tz-aware input, values are converted to this timezone and stored naive.",
    )
    parser.add_argument("--currency", default="GBP", help="Currency label stored in the audit.")
    parser.add_argument(
        "--exclude-non-product",
        action="store_true",
        help="Exclude known non-product stock codes (recommended for UCI Online Retail).",
    )
    parser.add_argument(
        "--match-cancellations",
        action="store_true",
        help="Also remove the earlier positive line that a C invoice exactly reverses.",
    )
    parser.add_argument(
        "--non-product-codes",
        default=DEFAULT_NON_PRODUCT_CODES,
        help="Comma-separated stock codes used with --exclude-non-product.",
    )
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        raise SystemExit(f"Input not found: {input_path}")

    raw = read_input(input_path, args.sheet, args.encoding)
    raw_rows, raw_columns = len(raw), [str(column) for column in raw.columns]
    frame, mapping, missing = map_columns(raw)
    if missing:
        raise SystemExit(
            "Missing required column(s): "
            + ", ".join(missing)
            + ". Check the input columns or edit COLUMN_ALIASES in src/clean_data.py."
        )

    has_amount = "amount" in frame.columns
    has_price_components = {"quantity", "unit_price"}.issubset(frame.columns)
    if not has_amount and not has_price_components:
        raise SystemExit("Need either an amount column or both quantity and unit_price columns.")

    # Numeric conversion must happen before deriving amount so mixed/string CSV types do not break it.
    for column in VALUE_COLUMNS:
        if column in frame.columns:
            frame[column] = to_number(frame[column])
    if not has_amount:
        frame["amount"] = frame["quantity"] * frame["unit_price"]
        amount_definition = "quantity * unit_price (derived)"
    else:
        amount_definition = "source amount column (used as provided)"
    if not {"quantity", "unit_price"}.issubset(frame.columns):
        amount_definition += "; quantity/unit_price not available"

    audit: list[dict[str, object]] = []

    # Required keys, normalized to strings so IDs survive Excel/CSV round trips.
    frame["order_id"] = normalize_identifier(frame["order_id"])
    frame["customer_id"] = normalize_identifier(frame["customer_id"])
    frame = drop_rows(
        frame,
        frame["order_id"].notna(),
        "drop missing/blank order_id",
        audit,
    )
    frame = drop_rows(
        frame,
        frame["customer_id"].notna(),
        "drop missing/blank customer_id (needed for customer-level RFM)",
        audit,
    )

    # Timestamps. Keep one analysis timezone; tz-aware input is converted then stored naive.
    if args.datetime_format:
        parsed_time = pd.to_datetime(
            frame["order_time"], errors="coerce", format=args.datetime_format
        )
    else:
        parsed_time = pd.to_datetime(frame["order_time"], errors="coerce", dayfirst=args.dayfirst)
    if isinstance(parsed_time.dtype, pd.DatetimeTZDtype):
        if args.timezone == "source-local":
            raise SystemExit(
                "Input is timezone-aware. Pass an explicit --timezone (e.g. Europe/London or UTC)."
            )
        parsed_time = parsed_time.dt.tz_convert(args.timezone).dt.tz_localize(None)
    frame["order_time"] = parsed_time
    frame = drop_rows(frame, frame["order_time"].notna(), "parse order_time (drop invalid dates)", audit)

    # Numeric fields were coerced above. If qty/price are present, require them to
    # be valid because they participate in purchase/return validation, even when
    # the source amount is used.
    valid_numbers = frame["order_time"].notna()  # all rows here already have a valid time
    for column in ("quantity", "unit_price", "amount"):
        if column in frame.columns:
            valid_numbers &= frame[column].notna()
    frame = drop_rows(
        frame,
        valid_numbers,
        "coerce numeric fields (drop non-numeric values)",
        audit,
    )

    # Informational flags counted before the corresponding row filters.
    diagnostics = {
        "cancellation_status_rows": int(
            frame["status"].astype("string").str.strip().str.lower().isin(CANCEL_STATUSES).sum()
            if "status" in frame.columns
            else 0
        ),
        "negative_quantity_rows": int((frame["quantity"] <= 0).sum())
        if "quantity" in frame.columns
        else 0,
        "nonpositive_unit_price_rows": int((frame["unit_price"] <= 0).sum())
        if "unit_price" in frame.columns
        else 0,
        "nonpositive_amount_rows": int((frame["amount"] <= 0).sum()),
        "order_id_c_prefix_rows": int(
            frame["order_id"].str.upper().str.startswith("C").fillna(False).sum()
        ),
    }

    if "status" in frame.columns:
        status = frame["status"].astype("string").str.strip().str.lower()
        frame = drop_rows(
            frame,
            ~status.isin(CANCEL_STATUSES),
            "drop cancelled/returned/refunded status rows",
            audit,
        )

    cancellation_match: dict[str, int | float] | None = None
    matched_positive_rows: set[int] = set()
    if args.match_cancellations:
        matched_positive_rows, cancellation_match = match_cancelled_purchases(frame)

    if "quantity" in frame.columns:
        frame = drop_rows(
            frame,
            frame["quantity"] > 0,
            "drop non-positive quantity (returns/cancellations)",
            audit,
        )
    if matched_positive_rows:
        frame = drop_rows(
            frame,
            ~frame.index.isin(matched_positive_rows),
            "drop original positive lines exactly reversed by a C invoice",
            audit,
        )
    if "unit_price" in frame.columns:
        frame = drop_rows(
            frame,
            frame["unit_price"] > 0,
            "drop non-positive unit_price (free/zero-priced lines)",
            audit,
        )
    frame = drop_rows(
        frame,
        frame["amount"] > 0,
        "drop non-positive amount (refunds/adjustments)",
        audit,
    )
    if args.exclude_non_product and "stock_code" in frame.columns:
        non_product_codes = {
            code.strip().upper() for code in args.non_product_codes.split(",") if code.strip()
        }
        stock_codes = frame["stock_code"].astype("string").str.strip().str.upper()
        frame = drop_rows(
            frame,
            ~stock_codes.isin(non_product_codes),
            "drop requested non-product stock codes (postage/manual/adjustment)",
            audit,
        )

    # Retain the canonical model only.
    columns = [column for column in FINAL_COLUMNS if column in frame.columns]
    frame = frame[columns].copy()

    before_duplicates = len(frame)
    duplicate_rows = frame.loc[frame.duplicated(keep="first")]
    frame = frame.drop_duplicates()
    audit.append(
        {
            "step": "drop exact duplicate rows (conservative: identical across retained columns)",
            "rows_before": int(before_duplicates),
            "rows_after": int(len(frame)),
            "dropped": int(before_duplicates - len(frame)),
            "amount_removed": round(float(duplicate_rows["amount"].sum()), 2),
        }
    )

    frame = frame.sort_values(
        ["order_time", "order_id"], kind="mergesort"
    ).reset_index(drop=True)
    if frame.empty:
        raise SystemExit("Cleaning removed every row. Inspect the input mapping and audit rules.")

    output_path = Path(args.output)
    report_path = Path(args.report)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(output_path, index=False, encoding="utf-8", date_format="%Y-%m-%d %H:%M:%S")

    final = {
        "rows": int(len(frame)),
        "customers": int(frame["customer_id"].nunique()),
        "orders": int(frame["order_id"].nunique()),
        "revenue": round(float(frame["amount"].sum()), 2),
        "min_order_time": frame["order_time"].min().isoformat(sep=" ") if len(frame) else None,
        "max_order_time": frame["order_time"].max().isoformat(sep=" ") if len(frame) else None,
    }
    summary = {
        "source_file": input_path.name,
        "input_encoding": args.encoding,
        "datetime_format": args.datetime_format,
        "currency": args.currency,
        "timezone": args.timezone,
        "amount_definition": amount_definition,
        "input_columns": raw_columns,
        "column_mapping": mapping,
        "exclude_non_product": bool(args.exclude_non_product),
        "non_product_codes": args.non_product_codes,
        "match_cancellations": bool(args.match_cancellations),
        "cancellation_match": cancellation_match or {},
        "row_funnel": audit,
        "raw_rows": int(raw_rows),
        "diagnostics_before_value_filters": diagnostics,
        "final": final,
        "retained_share": round(final["rows"] / raw_rows, 4) if raw_rows else 0,
        "notes": [
            "Missing customer_id is dropped because it cannot be assigned to a customer-level RFM.",
            "Returns/cancellations are excluded, not netted into another customer's revenue.",
            "With --match-cancellations, the closest earlier positive line that a C invoice exactly reverses is also dropped; partial/ambiguous returns stay unmatched and are disclosed.",
            "Outliers are not automatically removed; inspect them and report sensitivity.",
            "Time is stored as a single analysis timezone without tzinfo; label it in the report.",
            "When both source amount and quantity/unit_price exist, source amount is used.",
            "Non-product stock codes are only excluded when --exclude-non-product is supplied.",
            "Dropping missing customer rows can remove negative adjustment lines, so that funnel step's amount_removed is not a meaningful revenue impact.",
        ],
    }
    report_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Cleaned rows: {len(frame):,} / {raw_rows:,} raw rows")
    print(f"Customers: {final['customers']:,}; orders: {final['orders']:,}; revenue: {final['revenue']:,.2f}")
    print(f"Wrote: {output_path}")
    print(f"Audit: {report_path}")


if __name__ == "__main__":
    main()
