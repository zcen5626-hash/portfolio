"""Build the EDA figures and the numbers used in the analysis report.

Run from the project root:
    python src/eda.py
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from matplotlib.ticker import FuncFormatter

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
SEGMENT_COLORS = {
    "重要价值客户": "#4E79A7",
    "重要发展客户": "#59A14F",
    "重要保持客户": "#F28E2B",
    "重要挽留客户": "#E15759",
    "一般价值客户": "#76B7B2",
    "一般发展客户": "#EDC948",
    "一般保持客户": "#B07AA1",
    "一般挽留客户": "#9C755F",
}
ORDER_FIGURES = "reports/figures"


def setup_plot() -> None:
    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Arial Unicode MS"]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["figure.facecolor"] = "white"
    plt.rcParams["axes.facecolor"] = "white"
    plt.rcParams["axes.edgecolor"] = "#D9D9D9"
    plt.rcParams["axes.grid"] = True
    plt.rcParams["grid.color"] = "#EDEDED"
    plt.rcParams["grid.linewidth"] = 0.8


def gbp(value: float, _position: object = None) -> str:
    return f"£{value:,.0f}"


def save(fig: plt.Figure, name: str) -> None:
    path = Path(ORDER_FIGURES) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=180, bbox_inches="tight")
    plt.close(fig)
    print(f"Wrote {path}")


def main() -> None:
    setup_plot()
    orders = pd.read_csv(
        "data/processed/orders_clean.csv.gz",
        dtype={"order_id": "string", "customer_id": "string"},
        parse_dates=["order_time"],
    )
    rfm = pd.read_csv(
        "data/processed/rfm_scored.csv",
        dtype={"customer_id": "string"},
        parse_dates=["first_order_time", "last_order_time"],
    )
    summary = json.loads(Path("data/processed/rfm_summary.json").read_text(encoding="utf-8"))
    cleaning = json.loads(Path("data/processed/cleaning_summary.json").read_text(encoding="utf-8"))

    orders["month"] = orders["order_time"].dt.to_period("M").dt.to_timestamp()
    orders["product"] = orders["description"].fillna("未描述").astype(str).str.strip()
    orders["product"] = orders["product"].replace({"": "未描述"})
    orders = orders.merge(rfm[["customer_id", "segment"]], on="customer_id", how="left")

    segment = (
        rfm.groupby("segment", observed=True)
        .agg(
            customers=("customer_id", "nunique"),
            avg_recency=("recency", "mean"),
            avg_frequency=("frequency", "mean"),
            avg_monetary=("monetary", "mean"),
            revenue=("monetary", "sum"),
        )
        .reindex(SEGMENT_ORDER)
        .reset_index()
    )
    segment["customer_share"] = segment["customers"] / segment["customers"].sum()
    segment["revenue_share"] = segment["revenue"] / segment["revenue"].sum()
    segment.to_csv("reports/segment_summary.csv", index=False)

    monthly = (
        orders.groupby("month")
        .agg(
            revenue=("amount", "sum"),
            orders=("order_id", "nunique"),
            customers=("customer_id", "nunique"),
            lines=("order_id", "size"),
        )
        .reset_index()
    )
    monthly.to_csv("reports/monthly_summary.csv", index=False)
    peak = monthly.loc[monthly["revenue"].idxmax()]
    trough = monthly.loc[monthly["revenue"].idxmin()]

    country = (
        orders.groupby("country")
        .agg(
            revenue=("amount", "sum"),
            orders=("order_id", "nunique"),
            customers=("customer_id", "nunique"),
        )
        .sort_values("revenue", ascending=False)
        .reset_index()
    )
    country["revenue_share"] = country["revenue"] / country["revenue"].sum()
    country.to_csv("reports/country_summary.csv", index=False)

    products = (
        orders.groupby("product")
        .agg(
            revenue=("amount", "sum"),
            quantity=("quantity", "sum"),
            orders=("order_id", "nunique"),
        )
        .sort_values("revenue", ascending=False)
        .reset_index()
    )
    products.head(20).to_csv("reports/top_products.csv", index=False)

    # Customer concentration: sort customers from highest to lowest spend.
    sorted_revenue = rfm["monetary"].sort_values(ascending=False).reset_index(drop=True)
    cumulative = sorted_revenue.cumsum() / sorted_revenue.sum()
    concentration = {}
    for pct in (0.01, 0.05, 0.10, 0.20, 0.50):
        count = max(1, int(round(len(rfm) * pct)))
        concentration[f"top_{int(pct * 100)}pct_revenue_share"] = float(
            cumulative.iloc[count - 1]
        )

    # Frequency bands are easier to read than a long tail of exact order counts.
    bins = [1, 2, 3, 4, 5, 6, 11, np.inf]
    labels = ["1", "2", "3", "4", "5", "6–10", "11+"]
    frequency_bands = (
        pd.cut(rfm["frequency"], bins=bins, right=False, labels=labels)
        .value_counts()
        .reindex(labels)
        .fillna(0)
        .astype(int)
    )
    frequency_bands.to_csv("reports/frequency_bands.csv", header=["customers"])

    # Monthly cohorts: only cohorts with at least six months of observation enter
    # the heatmap. 2011-12 is incomplete, so it is not used as a cohort endpoint.
    first_month = (
        orders.groupby("customer_id")["month"]
        .min()
        .rename("cohort_month")
        .reset_index()
    )
    cohort_orders = orders.merge(first_month, on="customer_id", how="left")
    cohort_orders["month_index"] = (
        cohort_orders["month"].dt.year * 12 + cohort_orders["month"].dt.month
    )
    cohort_orders["cohort_index"] = (
        cohort_orders["cohort_month"].dt.year * 12
        + cohort_orders["cohort_month"].dt.month
    )
    cohort_orders["offset"] = cohort_orders["month_index"] - cohort_orders["cohort_index"]

    cohort_sizes = first_month.groupby("cohort_month").size()
    mature_cohorts = [
        month
        for month in cohort_sizes.index
        if pd.Timestamp("2011-12-01") >= month + pd.DateOffset(months=7)
    ]
    retention = (
        cohort_orders[cohort_orders["offset"].between(0, 6)]
        .groupby(["cohort_month", "offset"])["customer_id"]
        .nunique()
        .unstack(fill_value=0)
        .reindex(index=mature_cohorts, columns=range(7), fill_value=0)
    )
    retention = retention.div(cohort_sizes.reindex(retention.index), axis=0)
    retention.index = retention.index.strftime("%Y-%m")
    retention.to_csv("reports/cohort_retention.csv")

    # ---- figure 1: customer vs revenue share by segment -----------------
    seg_plot = segment.copy()
    fig, ax = plt.subplots(figsize=(10, 5.2))
    y = np.arange(len(seg_plot))
    height = 0.36
    ax.barh(
        y + height / 2,
        seg_plot["customer_share"] * 100,
        height,
        color="#9FB6CD",
        label="客户数占比",
    )
    ax.barh(
        y - height / 2,
        seg_plot["revenue_share"] * 100,
        height,
        color=[SEGMENT_COLORS[s] for s in seg_plot["segment"]],
        label="销售额占比",
    )
    ax.set_yticks(y)
    ax.set_yticklabels(seg_plot["segment"])
    ax.invert_yaxis()
    ax.set_xlabel("占比（%）")
    ax.set_title("8 类客户：客户数占比与销售额占比", loc="left", fontsize=13)
    ax.legend(loc="lower right", frameon=False)
    ax.set_xlim(0, max(seg_plot["revenue_share"].max() * 100 + 5, 40))
    for idx, row in seg_plot.iterrows():
        ax.text(
            row["revenue_share"] * 100 + 1,
            idx - height / 2,
            f"{row['revenue_share']:.1%}",
            va="center",
            fontsize=8,
            color="#333333",
        )
    ax.grid(axis="y", visible=False)
    save(fig, "01_segment_customer_revenue.png")

    # ---- figure 2: monetary distribution ---------------------------------
    monetary = rfm["monetary"].clip(lower=1)
    fig, ax = plt.subplots(figsize=(9, 5.2))
    ax.hist(np.log10(monetary), bins=45, color="#4E79A7", edgecolor="white", linewidth=0.5)
    median = rfm["monetary"].median()
    mean = rfm["monetary"].mean()
    ax.axvline(np.log10(median), color="#E15759", linestyle="--", linewidth=1.5)
    ax.axvline(np.log10(mean), color="#F28E2B", linestyle=":", linewidth=1.5)
    ax.text(
        np.log10(median) + 0.05,
        ax.get_ylim()[1] * 0.92,
        f"中位数 £{median:,.0f}",
        color="#E15759",
    )
    ax.text(
        np.log10(mean) + 0.05,
        ax.get_ylim()[1] * 0.84,
        f"均值 £{mean:,.0f}",
        color="#F28E2B",
    )
    ax.set_xticks([2, 3, 4, 5])
    ax.set_xticklabels(["£100", "£1,000", "£10,000", "£100,000"])
    ax.set_xlabel("客户累计消费（log10 轴）")
    ax.set_ylabel("客户数")
    ax.set_title("客户消费金额分布：长尾明显", loc="left", fontsize=13)
    save(fig, "02_monetary_distribution.png")

    # ---- figure 3: frequency bands --------------------------------------
    fig, ax = plt.subplots(figsize=(9, 5.2))
    shares = frequency_bands / frequency_bands.sum()
    bars = ax.bar(frequency_bands.index.astype(str), shares * 100, color="#F28E2B")
    ax.set_xlabel("去重订单数")
    ax.set_ylabel("客户占比（%）")
    ax.set_title(
        f"复购订单数分布：{summary['repeat_rate']:.1%} 的客户有 2 单及以上",
        loc="left",
        fontsize=13,
    )
    for bar, value in zip(bars, shares * 100):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            value + 0.8,
            f"{value:.1f}%",
            ha="center",
            fontsize=8,
        )
    ax.set_ylim(0, max(shares * 100) * 1.15 + 2)
    save(fig, "03_frequency_distribution.png")

    # ---- figure 4: monthly revenue --------------------------------------
    fig, ax = plt.subplots(figsize=(10, 5.2))
    ax.plot(
        monthly["month"],
        monthly["revenue"],
        color="#4E79A7",
        marker="o",
        markersize=4,
        linewidth=2,
    )
    ax.fill_between(monthly["month"], monthly["revenue"], color="#4E79A7", alpha=0.08)
    ax.set_ylabel("商品销售额（GBP）")
    ax.set_title(
        f"月度商品销售额：{peak['month']:%Y-%m} 为峰值", loc="left", fontsize=13
    )
    ax.yaxis.set_major_formatter(FuncFormatter(gbp))
    ax.axvline(pd.Timestamp("2011-12-01"), color="#999999", linestyle=":", linewidth=1)
    ax.text(
        pd.Timestamp("2011-12-01"),
        monthly["revenue"].max() * 0.95,
        "2011-12 仅到 9 日",
        ha="left",
        va="top",
        fontsize=8,
        color="#666666",
        rotation=90,
    )
    ax.tick_params(axis="x", rotation=45)
    save(fig, "04_monthly_revenue.png")

    # ---- figure 5: customer concentration --------------------------------
    fig, ax = plt.subplots(figsize=(9, 5.2))
    x = np.arange(1, len(sorted_revenue) + 1) / len(sorted_revenue) * 100
    ax.plot(x, cumulative * 100, color="#59A14F", linewidth=2)
    ax.axvline(20, color="#999999", linestyle="--", linewidth=1)
    top20 = concentration["top_20pct_revenue_share"] * 100
    ax.axhline(top20, color="#999999", linestyle=":", linewidth=1)
    ax.text(
        22,
        top20 - 6,
        f"前 20% 客户贡献 {top20:.1f}% 销售额",
        fontsize=9,
        color="#333333",
    )
    ax.set_xlabel("客户占比：按累计消费从高到低排序（%）")
    ax.set_ylabel("累计销售额占比（%）")
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 101)
    ax.set_title("客户集中度：销售额高度集中在头部", loc="left", fontsize=13)
    save(fig, "05_customer_concentration.png")

    # ---- figure 6: top countries -----------------------------------------
    top_country = country[country["country"] != "United Kingdom"].head(10).iloc[::-1]
    fig, ax = plt.subplots(figsize=(9, 5.4))
    ax.barh(top_country["country"], top_country["revenue"], color="#76B7B2")
    ax.set_xlabel("商品销售额（GBP）")
    ax.set_title("英国以外销售额最高的 10 个国家/地区", loc="left", fontsize=13)
    ax.xaxis.set_major_formatter(FuncFormatter(gbp))
    for idx, value in enumerate(top_country["revenue"]):
        ax.text(value, idx, f" {value / country['revenue'].sum():.1%}", va="center", fontsize=8)
    ax.grid(axis="y", visible=False)
    save(fig, "06_top_countries.png")

    # ---- figure 7: cohort retention --------------------------------------
    fig, ax = plt.subplots(figsize=(9, 5.4))
    sns.heatmap(
        retention * 100,
        annot=True,
        fmt=".0f",
        cmap="Blues",
        cbar_kws={"label": "留存率（%）"},
        linewidths=0.5,
        linecolor="white",
        ax=ax,
    )
    ax.set_xlabel("首购后月数")
    ax.set_ylabel("首购 Cohort")
    ax.set_title("月度留存：首购后 6 个月的复购比例", loc="left", fontsize=13)
    save(fig, "07_cohort_retention.png")

    top_customers = rfm.nlargest(10, "monetary")[
        ["customer_id", "segment", "recency", "frequency", "monetary", "avg_order_value"]
    ].to_dict(orient="records")

    threshold_rows = []
    for threshold in (3, 4, 5):
        r_high = rfm["r_score"] >= threshold
        f_high = rfm["f_score"] >= threshold
        m_high = rfm["m_score"] >= threshold
        labels = np.select(
            [
                r_high & f_high & m_high,
                r_high & ~f_high & m_high,
                ~r_high & f_high & m_high,
                ~r_high & ~f_high & m_high,
                r_high & f_high & ~m_high,
                r_high & ~f_high & ~m_high,
                ~r_high & f_high & ~m_high,
            ],
            SEGMENT_ORDER[:7],
            default=SEGMENT_ORDER[-1],
        )
        variant = rfm.assign(threshold_segment=labels)
        counts = variant["threshold_segment"].value_counts()
        revenue = variant.groupby("threshold_segment")["monetary"].sum()
        for segment_name in SEGMENT_ORDER:
            threshold_rows.append(
                {
                    "threshold": threshold,
                    "segment": segment_name,
                    "customers": int(counts.get(segment_name, 0)),
                    "customer_share": float(counts.get(segment_name, 0) / len(variant)),
                    "revenue": float(revenue.get(segment_name, 0)),
                }
            )
    threshold = pd.DataFrame(threshold_rows)
    threshold["revenue_share"] = threshold["revenue"] / rfm["monetary"].sum()
    threshold.to_csv("reports/threshold_sensitivity.csv", index=False)

    eda = {
        "period": {
            "min": orders["order_time"].min().isoformat(sep=" "),
            "max": orders["order_time"].max().isoformat(sep=" "),
            "snapshot": summary["snapshot_date"],
        },
        "rows": int(len(orders)),
        "customers": int(rfm["customer_id"].nunique()),
        "orders": int(orders["order_id"].nunique()),
        "revenue": round(float(orders["amount"].sum()), 2),
        "average_order_value": float(orders["amount"].sum() / orders["order_id"].nunique()),
        "average_orders_per_customer": float(rfm["frequency"].mean()),
        "items_per_order": float(orders["quantity"].sum() / orders["order_id"].nunique()),
        "repeat_rate": summary["repeat_rate"],
        "repeat_customers": summary["repeat_customers"],
        "concentration": concentration,
        "monetary_median": float(rfm["monetary"].median()),
        "monetary_mean": float(rfm["monetary"].mean()),
        "frequency_bands": {str(k): int(v) for k, v in frequency_bands.items()},
        "monthly_peak": {
            "month": peak["month"].strftime("%Y-%m"),
            "revenue": float(peak["revenue"]),
        },
        "monthly_trough": {
            "month": trough["month"].strftime("%Y-%m"),
            "revenue": float(trough["revenue"]),
        },
        "top_country": {
            "country": str(country.iloc[0]["country"]),
            "revenue_share": float(country.iloc[0]["revenue_share"]),
        },
        "top_products": products.head(5).to_dict(orient="records"),
        "top_customers": top_customers,
        "threshold_sensitivity": threshold.to_dict(orient="records"),
        "segment": segment.to_dict(orient="records"),
        "cohort_retention": {
            str(idx): {str(column): round(float(value), 4) for column, value in row.items()}
            for idx, row in retention.iterrows()
        },
        "cleaning_final": cleaning["final"],
    }
    Path("reports/eda_summary.json").write_text(
        json.dumps(eda, ensure_ascii=False, indent=2, default=lambda value: value.item() if hasattr(value, "item") else str(value)),
        encoding="utf-8",
    )

    print(f"Revenue: £{eda['revenue']:,.2f}")
    print(f"Top 20% customers: {concentration['top_20pct_revenue_share']:.1%} of revenue")
    print(f"UK share: {country.iloc[0]['revenue_share']:.1%}")
    print(f"Peak month: {eda['monthly_peak']['month']} (£{eda['monthly_peak']['revenue']:,.0f})")
    print("Wrote reports/eda_summary.json")


if __name__ == "__main__":
    main()
