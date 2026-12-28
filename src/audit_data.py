"""Reproduce the raw-data audit numbers used in reports/01_data_audit.md.

The script reads the untouched Kaggle CSV and the cleaning summary, so every
number in the audit can be regenerated. It is intentionally separate from the
cleaning step: audit first, decide later.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd


def money(value: float) -> str:
    return f"£{value:,.0f}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input", default="data/raw/online-retail/Online_Retail.csv"
    )
    parser.add_argument("--cleaning-summary", default="data/processed/cleaning_summary.json")
    parser.add_argument("--output", default="reports/01_data_audit.md")
    parser.add_argument("--json-output", default="data/processed/raw_audit.json")
    args = parser.parse_args()

    raw = pd.read_csv(args.input, encoding="cp1252", low_memory=False)
    raw_columns = [str(column) for column in raw.columns]
    raw["amount"] = raw["Quantity"] * raw["UnitPrice"]
    raw["invoice_date"] = pd.to_datetime(
        raw["InvoiceDate"], format="%m/%d/%y %H:%M", errors="coerce"
    )
    clean_summary = json.loads(Path(args.cleaning_summary).read_text(encoding="utf-8"))
    funnel = clean_summary["row_funnel"]
    non_product_step = next(
        step for step in funnel if step["step"].startswith("drop requested non-product")
    )
    matched = clean_summary.get("cancellation_match", {})
    non_product = {
        code.strip().upper()
        for code in clean_summary["non_product_codes"].split(",")
        if code.strip()
    }

    customer_missing = raw["CustomerID"].isna()
    c_invoice = raw["InvoiceNo"].astype(str).str.upper().str.startswith("C")
    negative_qty_no_c = (raw["Quantity"] < 0) & ~c_invoice
    positive_unit = raw["Quantity"] > 0
    positive_price = raw["UnitPrice"] > 0
    valid_price = positive_unit & positive_price

    guest_valid = raw.loc[customer_missing & valid_price].copy()
    guest_valid["amount"] = guest_valid["Quantity"] * guest_valid["UnitPrice"]

    non_product_rows = raw[
        raw["StockCode"].astype(str).str.strip().str.upper().isin(non_product)
    ].copy()
    non_product_rows["amount"] = non_product_rows["Quantity"] * non_product_rows["UnitPrice"]
    non_product_positive = non_product_rows[
        (non_product_rows["Quantity"] > 0) & (non_product_rows["UnitPrice"] > 0)
    ]

    invoice_amount = raw.groupby("InvoiceNo")["amount"].sum()
    customer_amount = raw.loc[raw["CustomerID"].notna()].groupby("CustomerID")["amount"].sum()

    audit = {
        "raw_rows": int(len(raw)),
        "raw_columns": raw_columns,
        "date_min": raw["invoice_date"].min().isoformat(sep=" "),
        "date_max": raw["invoice_date"].max().isoformat(sep=" "),
        "unparsed_dates": int(raw["invoice_date"].isna().sum()),
        "customers_before_cleaning": int(raw["CustomerID"].nunique()),
        "orders_before_cleaning": int(raw["InvoiceNo"].nunique()),
        "countries": int(raw["Country"].nunique()),
        "missing_customer_rows": int(customer_missing.sum()),
        "missing_customer_share": round(float(customer_missing.mean()), 4),
        "missing_customer_orders": int(raw.loc[customer_missing, "InvoiceNo"].nunique()),
        "guest_valid_rows": int(len(guest_valid)),
        "guest_valid_orders": int(guest_valid["InvoiceNo"].nunique()),
        "guest_valid_revenue": round(float(guest_valid["amount"].sum()), 2),
        "c_invoice_rows": int(c_invoice.sum()),
        "negative_quantity_rows": int((raw["Quantity"] < 0).sum()),
        "negative_quantity_without_c_rows": int(negative_qty_no_c.sum()),
        "zero_price_rows": int((raw["UnitPrice"] == 0).sum()),
        "negative_price_rows": int((raw["UnitPrice"] < 0).sum()),
        "missing_description_rows": int(raw["Description"].isna().sum()),
        "exact_duplicate_rows": int(raw.duplicated().sum()),
        "non_product_raw_rows": int(len(non_product_rows)),
        "non_product_negative_rows": int((non_product_rows["Quantity"] < 0).sum()),
        "non_product_positive_rows": int(len(non_product_positive)),
        "non_product_positive_revenue": round(float(non_product_positive["amount"].sum()), 2),
        "max_quantity": float(raw["Quantity"].max()),
        "min_quantity": float(raw["Quantity"].min()),
        "max_unit_price": float(raw["UnitPrice"].max()),
        "max_line_amount": float(raw["amount"].max()),
        "line_amount_p999": float(raw["amount"].quantile(0.999)),
        "max_invoice_amount": float(invoice_amount.max()),
        "max_customer_amount": float(customer_amount.max()),
        "cleaning_final": clean_summary["final"],
        "cancellation_match": clean_summary.get("cancellation_match", {}),
        "cleaning_raw_rows": clean_summary["raw_rows"],
    }
    audit["row_funnel_ok"] = (
        clean_summary["raw_rows"]
        - sum(step["dropped"] for step in clean_summary["row_funnel"])
        == clean_summary["final"]["rows"]
    )

    Path(args.json_output).write_text(
        json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    top_countries = (
        raw.assign(valid=valid_price)
        .loc[lambda frame: frame["valid"]]
        .groupby("Country")
        .agg(revenue=("amount", "sum"), lines=("Quantity", "size"))
        .sort_values("revenue", ascending=False)
        .head(5)
    )

    lines = [
        "# 数据审计：Online Retail（Kaggle 镜像）",
        "",
        "审计对象：`data/raw/online-retail/Online_Retail.csv`，来源见 README。"
        "这一步只记录问题，不做最终取舍；最终清洗结果来自 `src/clean_data.py`。",
        "",
        "## 1. 数据概况",
        "",
        f"- 原始行数：{audit['raw_rows']:,}；原始列数：{len(audit['raw_columns'])}",
        f"- 字段：{', '.join(audit['raw_columns'])}",
        f"- 时间范围：{audit['date_min']} 至 {audit['date_max']}（源文件为英国当地营业时间）",
        f"- 清洗前客户数：{audit['customers_before_cleaning']:,}；"
        f"订单号数：{audit['orders_before_cleaning']:,}；国家/地区：{audit['countries']}",
        f"- 文件编码：cp1252；日期格式：`%m/%d/%y %H:%M`，"
        "不按 day-first 解析，否则 12 月与 1 月会被读反。",
        f"- 清洗后：{audit['cleaning_final']['rows']:,} 行、"
        f"{audit['cleaning_final']['customers']:,} 位客户、"
        f"{audit['cleaning_final']['orders']:,} 笔订单、"
        f"商品销售额 {money(audit['cleaning_final']['revenue'])}。",
        "",
        "## 2. 主要问题与处理",
        "",
        "| 问题 | 规模 | 处理 | 影响 |",
        "|---|---:|---|---|",
        f"| `CustomerID` 缺失 | {audit['missing_customer_rows']:,} 行，"
        f"{audit['missing_customer_share']:.1%} | 删除，不填充假客户 | "
        f"无法进入客户级 RFM；这批数据中正数量、正单价的行有 {audit['guest_valid_rows']:,} 行、"
        f"{audit['guest_valid_orders']:,} 笔、{money(audit['guest_valid_revenue'])}"
        "（未剔除非商品，且不进入 RFM） |",
        f"| `C` 开头发票 | {audit['c_invoice_rows']:,} 行 | 负向行直接剔除 | "
        "属于取消/退货；若只删负向行，原正向订单仍会留在客户历史里 |",
        f"| 正向行被 C 发票冲销 | 匹配 {matched.get('matched_positive_rows', 0):,} 行 | "
        "客户、商品、数量、单价一致且早于 C 发票，一对一取最近一笔 | "
        f"涉及 {matched.get('matched_c_invoices', 0):,} 张 C 发票、"
        f"{matched.get('matched_positive_invoices', 0):,} 张正向发票，"
        f"剔除前正向金额 {money(matched.get('matched_positive_amount', 0))}；"
        f"仍有 {matched.get('unmatched_c_lines', 0):,} 行 C 明细无法精确匹配，"
        f"负向金额 {money(abs(matched.get('unmatched_c_amount', 0)))} |",
        f"| 负数量 | {audit['negative_quantity_rows']:,} 行 | 剔除 | "
        f"其中 {audit['negative_quantity_without_c_rows']:,} 行不是 C 发票，仍按负数量处理 |",
        f"| 单价为 0 或负数 | {audit['zero_price_rows']:,} 行零价，"
        f"{audit['negative_price_rows']:,} 行负价 | 剔除非正单价 | "
        "零价多为赠品、损坏或手工说明，不代表正常销售收入 |",
        f"| 非商品/费用代码 | 原始 {audit['non_product_raw_rows']:,} 行 | "
        "按明确代码剔除邮费、手续费、手工调整、坏账和礼品卡 | "
        f"清洗阶段实际删除 {non_product_step['dropped']:,} 行，"
        f"影响 {money(non_product_step['amount_removed'] or 0)}；"
        "DCGS 开头的实物商品保留 |",
        f"| 完全重复行 | {audit['exact_duplicate_rows']:,} 行 | "
        "在客户、金额、商品等保留字段上完全一致才删除 | "
        f"清洗过程中实际删除 {funnel[-1]['dropped']:,} 行；"
        "无法判断时宁可保留 |",
        f"| 描述缺失 | {audit['missing_description_rows']:,} 行 | 保留订单，描述留空 | "
        "不影响 RFM；做商品分析时将空描述归入“未描述” |",
        "",
        "## 3. 初步录入与极端值检查",
        "",
        f"- 行金额（数量 × 单价）最大值 {money(audit['max_line_amount'])}，"
        f"99.9 分位 {money(audit['line_amount_p999'])}；最大数量 {audit['max_quantity']:,.0f}，"
        f"最大单价 £{audit['max_unit_price']:,.2f}（C556445 的 Manual 行，负数量、非商品，会被剔除）。",
        f"- 单张发票最大金额 {money(audit['max_invoice_amount'])}；"
        f"原始单客户最大累计金额 {money(audit['max_customer_amount'])}（含取消、费用，不是主结果）。",
        "- 最大的两笔是客户 16446 的 581483（£168,470）和客户 12346 的 541431（£77,184）。"
        "它们分别在 12 分钟、16 分钟后被 C581484、C541433 全额冲销，已通过匹配规则从主结果删除；"
        "这也是为什么只删 C 行不够。",
        "- 主结果不删除其余大额订单：客户 14646、18102 等有持续批发记录。"
        "在 `reports/analysis_report.md` 中另做 Top 客户和阈值敏感性讨论。",
        "- 完全重复行也不直接等同于录入错误：同一发票同一商品两行可能是真实拆行。"
        "本项目的规则只删除保留字段完全一致的重复行，并在报告中披露数量。",
        "",
        "## 4. 清洗前金额最高的国家/地区",
        "",
        "下表是原始正数量、正单价行，未处理客户缺失、取消和费用，仅用于发现地域分布。",
        "",
        "| 国家/地区 | 原始正向行金额 |",
        "|---|---:|",
    ]
    for country, row in top_countries.iterrows():
        lines.append(f"| {country} | {money(float(row['revenue']))} |")

    lines += [
        "",
        "## 5. 清洗漏斗",
        "",
        "| 步骤 | 之前 | 之后 | 删除行 | 删除行金额 |",
        "|---|---:|---:|---:|---:|",
    ]
    for step in clean_summary["row_funnel"]:
        amount = step.get("amount_removed")
        amount_text = "—" if amount is None else money(float(amount))
        lines.append(
            f"| {step['step']} | {step['rows_before']:,} | "
            f"{step['rows_after']:,} | {step['dropped']:,} | {amount_text} |"
        )
    lines += [
        "",
        f"核对：原始 {clean_summary['raw_rows']:,} 行减去各步删除，"
        f"等于最终 {clean_summary['final']['rows']:,} 行；"
        f"`row_funnel_ok = {str(audit['row_funnel_ok']).lower()}`。",
        "",
        "## 6. 审计结论",
        "",
        "这份数据可以支撑客户级 RFM，但前提是接受“只分析有客户 ID、能确认未被取消的有效商品购买”。"
        "缺失客户、取消/退货、邮费与手续费都不能混进客户价值。"
        "取消匹配只处理“同客户、同商品、同数量、同单价、早于 C 发票”的精确冲销；"
        "部分退货和无法匹配的 C 行没有被静默净额化，这是本项目的口径边界。"
        "下一步按 `src/clean_data.py` 的固定规则生成可复现的明细和漏斗，"
        "再以 2011-12-10 为快照日计算 RFM。",
        "",
        f"机器可读结果：`{args.json_output}`。",
    ]
    Path(args.output).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {args.output}")
    print(f"Wrote {args.json_output}")


if __name__ == "__main__":
    main()
