"""Online Retail customer-value dashboard.

Run from the project root:
    streamlit run app/streamlit_app.py

The app reads the processed files only. Date, country and segment filters change
the order window; RFM labels stay fixed at the 2011-12-10 snapshot.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

BASE_DIR = Path(__file__).resolve().parents[1]
PROCESSED_DIR = BASE_DIR / "data" / "processed"
ORDERS_PATH = PROCESSED_DIR / "orders_clean.csv.gz"
RFM_PATH = PROCESSED_DIR / "rfm_scored.csv"
CLEANING_SUMMARY_PATH = PROCESSED_DIR / "cleaning_summary.json"
RFM_SUMMARY_PATH = PROCESSED_DIR / "rfm_summary.json"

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


@st.cache_data(show_spinner="正在加载数据…")
def load_data(
    orders_path: str,
    rfm_path: str,
    orders_mtime: float,
    rfm_mtime: float,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    _ = (orders_mtime, rfm_mtime)
    orders = pd.read_csv(
        orders_path,
        dtype={"order_id": "string", "customer_id": "string"},
        parse_dates=["order_time"],
        low_memory=False,
    )
    rfm = pd.read_csv(
        rfm_path,
        dtype={"customer_id": "string"},
        parse_dates=["first_order_time", "last_order_time"],
    )
    required_orders = {"order_id", "customer_id", "order_time", "amount", "country"}
    required_rfm = {"customer_id", "recency", "frequency", "monetary", "segment"}
    if not required_orders.issubset(orders.columns):
        raise ValueError(f"orders_clean 缺少列：{sorted(required_orders - set(orders.columns))}")
    if not required_rfm.issubset(rfm.columns):
        raise ValueError(f"rfm_scored 缺少列：{sorted(required_rfm - set(rfm.columns))}")
    if orders["order_time"].isna().any():
        raise ValueError("orders_clean 中有无法解析的 order_time。")
    if rfm["customer_id"].duplicated().any():
        raise ValueError("rfm_scored 的 customer_id 必须唯一。")
    if not set(rfm["segment"]).issubset(set(SEGMENT_ORDER)):
        raise ValueError("rfm_scored 中存在未定义的客户分层标签。")

    rfm["segment"] = pd.Categorical(rfm["segment"], categories=SEGMENT_ORDER, ordered=True)
    orders = orders.merge(
        rfm[["customer_id", "segment"]],
        on="customer_id",
        how="left",
        validate="many_to_one",
    )
    if orders["segment"].isna().any():
        raise ValueError("有订单无法匹配到 RFM 客户，请重新运行 src/rfm.py。")
    return orders, rfm


@st.cache_data(show_spinner=False)
def load_summary(path: str, mtime: float) -> dict:
    _ = mtime
    path_obj = Path(path)
    if not path_obj.exists():
        return {}
    return json.loads(path_obj.read_text(encoding="utf-8"))


@st.cache_data(show_spinner=False)
def to_csv_bytes(_frame: pd.DataFrame, cache_key: str) -> bytes:
    _ = cache_key
    return _frame.to_csv(index=False).encode("utf-8-sig")


def gbp(value: float, decimals: int = 0) -> str:
    return f"£{value:,.{decimals}f}"


def style_figure(fig: go.Figure, height: int = 360) -> go.Figure:
    fig.update_layout(
        template="plotly_white",
        height=height,
        margin=dict(l=12, r=12, t=54, b=16),
        title_x=0.01,
        title_font_size=15,
        font=dict(color="#1F2937"),
        hovermode="x unified",
        legend_title_text="",
    )
    return fig


def segment_rule_table() -> pd.DataFrame:
    return pd.DataFrame(
        [
            ("重要价值客户", "高", "高", "高"),
            ("重要发展客户", "高", "低", "高"),
            ("重要保持客户", "低", "高", "高"),
            ("重要挽留客户", "低", "低", "高"),
            ("一般价值客户", "高", "高", "低"),
            ("一般发展客户", "高", "低", "低"),
            ("一般保持客户", "低", "高", "低"),
            ("一般挽留客户", "低", "低", "低"),
        ],
        columns=["客户分层", "R（高=近期购买）", "F（高=下单频繁）", "M（高=消费高）"],
    )


st.set_page_config(
    page_title="Online Retail 客户价值看板",
    page_icon="📊",
    layout="wide",
)
st.markdown(
    """
    <style>
    div[data-testid="stMetric"] {
        border: 1px solid #E6EAF0;
        border-radius: 10px;
        padding: 13px 16px;
        background: #FFFFFF;
    }
    div[data-testid="stMetricLabel"] { font-size: 0.82rem; color: #6B7280; }
    div[data-testid="stMetricValue"] { font-size: 1.52rem; }
    div[data-testid="stTabs"] button { font-weight: 600; }
    div[data-testid="stToolbar"] { display: none; }
    </style>
    """,
    unsafe_allow_html=True,
)

missing_files = [str(path.relative_to(BASE_DIR)) for path in (ORDERS_PATH, RFM_PATH) if not path.exists()]
if missing_files:
    st.title("Online Retail 客户价值看板")
    st.error("缺少预处理文件：" + "、".join(missing_files))
    st.code(
        "python src/clean_data.py --input data/raw/online-retail/Online_Retail.csv "
        "--output data/processed/orders_clean.csv.gz\n"
        "python src/rfm.py --input data/processed/orders_clean.csv.gz "
        "--output data/processed/rfm_scored.csv"
    )
    st.stop()

try:
    orders, rfm = load_data(
        str(ORDERS_PATH),
        str(RFM_PATH),
        ORDERS_PATH.stat().st_mtime,
        RFM_PATH.stat().st_mtime,
    )
except Exception as exc:
    st.title("Online Retail 客户价值看板")
    st.error(f"数据加载失败：{exc}")
    st.stop()

clean_summary = load_summary(
    str(CLEANING_SUMMARY_PATH),
    CLEANING_SUMMARY_PATH.stat().st_mtime if CLEANING_SUMMARY_PATH.exists() else 0.0,
)
rfm_summary = load_summary(
    str(RFM_SUMMARY_PATH),
    RFM_SUMMARY_PATH.stat().st_mtime if RFM_SUMMARY_PATH.exists() else 0.0,
)
currency = str(clean_summary.get("currency", "GBP"))
timezone_label = str(clean_summary.get("timezone", "Europe/London"))
snapshot_date = str(rfm_summary.get("snapshot_date", "2011-12-10"))
high_threshold = int(rfm_summary.get("high_threshold", 4))
money = "£" if currency.upper() == "GBP" else f"{currency} "

min_date = orders["order_time"].min().date()
max_date = orders["order_time"].max().date()
available_segments = [item for item in SEGMENT_ORDER if item in set(rfm["segment"].astype(str))]
available_countries = sorted(orders["country"].dropna().astype(str).unique())

with st.sidebar:
    st.header("筛选")
    date_values = st.date_input(
        "订单日期（含首尾）",
        value=(min_date, max_date),
        min_value=min_date,
        max_value=max_date,
        help="只改变订单统计范围，不会重新计算客户的全量 RFM 分层。",
    )
    selected_segments = st.pills(
        "客户分层",
        options=available_segments,
        selection_mode="multi",
        default=available_segments,
        help="标签来自 2011-12-10 的全量快照，多选可组合查看。",
    )
    selected_country = st.selectbox(
        "国家 / 地区",
        options=["全部"] + available_countries,
        index=0,
        help="用于查看区域结构；默认全量。",
    )
    granularity = st.radio(
        "趋势粒度",
        options=["按日", "按周", "按月"],
        index=2,
        horizontal=True,
    )
    st.divider()
    st.caption(
        f"RFM 快照：{snapshot_date}\n\n"
        f"数据时区：{timezone_label}\n\n"
        "日期、国家筛选只影响订单和活跃客户，不重算分层。"
    )

st.title("Online Retail 客户价值看板")
st.caption(
    f"英国礼品电商 · 数据期间 {min_date} 至 {max_date} ｜ "
    f"RFM 快照 {snapshot_date} ｜ 币种 {currency} ｜ 时区 {timezone_label}"
)
st.info(
    "R/F/M 八个分层固定在 2011-12-10 的全量快照；左侧日期和国家筛选改变的是订单范围与"
    "“所选期间有购买的活跃客户”。不要把筛选后的客户数当成重新分层后的客户数。"
)

if not isinstance(date_values, (tuple, list)) or len(date_values) != 2:
    st.warning("请在左侧选择完整的开始和结束日期。")
    st.stop()
start_date, end_date = date_values
if start_date > end_date:
    st.error("开始日期不能晚于结束日期。")
    st.stop()
if not selected_segments:
    st.warning("请至少选择一个客户分层。")
    st.stop()

start_ts = pd.Timestamp(start_date)
end_exclusive = pd.Timestamp(end_date) + pd.Timedelta(days=1)
view = orders.loc[(orders["order_time"] >= start_ts) & (orders["order_time"] < end_exclusive)]
if selected_country != "全部":
    view = view.loc[view["country"] == selected_country]
view = view.loc[view["segment"].isin(selected_segments)].copy()
if view.empty:
    st.warning("当前日期、国家、分层组合下没有订单，请调整筛选。")
    st.stop()

period_revenue = float(view["amount"].sum())
period_orders = int(view["order_id"].nunique())
active_customers = int(view["customer_id"].nunique())
aov = period_revenue / period_orders if period_orders else 0.0
active_ids = view["customer_id"].unique()
rfm_active = rfm.loc[
    rfm["segment"].isin(selected_segments) & rfm["customer_id"].isin(active_ids)
].copy()

kpi_cols = st.columns(4)
kpi_cols[0].metric("商品销售额", gbp(period_revenue), help="已剔除取消/退货、非正金额、邮费/手续费等非商品行。")
kpi_cols[1].metric("订单数", f"{period_orders:,}", help="按 order_id 去重，不是订单行数。")
kpi_cols[2].metric("活跃客户数", f"{active_customers:,}", help="所选期间有购买记录的客户；默认全量等于总客户数。")
kpi_cols[3].metric("客单价", gbp(aov, 2), help="商品销售额 / 去重订单数。")

tab_overview, tab_rfm, tab_customers, tab_detail = st.tabs(
    ["经营总览", "RFM 分层", "客户档案", "订单明细"]
)

with tab_overview:
    trend_freq = {"按日": "D", "按周": "W-MON", "按月": "ME"}[granularity]
    trend = (
        view.set_index("order_time")["amount"]
        .resample(trend_freq)
        .sum()
        .fillna(0.0)
        .reset_index()
        .rename(columns={"order_time": "period", "amount": "revenue"})
    )
    fig_trend = px.area(
        trend,
        x="period",
        y="revenue",
        title=f"商品销售额趋势（{granularity}）",
        labels={"period": "", "revenue": f"销售额（{currency}）"},
        color_discrete_sequence=["#4E79A7"],
    )
    fig_trend.update_traces(line=dict(width=2.2), fillcolor="rgba(78,121,167,0.12)")
    fig_trend.update_yaxes(tickprefix=money, tickformat=",.0f")
    st.plotly_chart(
        style_figure(fig_trend, 380),
        use_container_width=True,
        config={"displayModeBar": False},
    )
    st.caption(
        "周、月粒度的首尾周期可能不完整；2011-12 的数据只到 9 日。"
        "金额为当前筛选下的商品销售额，不含邮费与手续费。"
    )

    left, right = st.columns([1.05, 1.0])
    with left:
        country_view = (
            view.groupby("country", as_index=False)["amount"]
            .sum()
            .sort_values("amount", ascending=False)
            .head(10)
            .sort_values("amount")
        )
        fig_country = px.bar(
            country_view,
            x="amount",
            y="country",
            orientation="h",
            title="销售额最高的国家 / 地区",
            labels={"amount": "销售额", "country": ""},
            color_discrete_sequence=["#76B7B2"],
            text=country_view["amount"].map(lambda value: f"{value / period_revenue:.1%}"),
        )
        fig_country.update_traces(textposition="outside", cliponaxis=False)
        fig_country.update_xaxes(tickprefix=money, tickformat=",.0f", title=None)
        fig_country.update_yaxes(title=None)
        fig_country.update_layout(showlegend=False)
        st.plotly_chart(
            style_figure(fig_country, 420),
            use_container_width=True,
            config={"displayModeBar": False},
        )

    with right:
        product_view = (
            view.assign(product=view["description"].fillna("未描述").astype(str).str.strip())
            .groupby("product", as_index=False)["amount"]
            .sum()
            .sort_values("amount", ascending=False)
            .head(10)
            .sort_values("amount")
        )
        product_view["short"] = product_view["product"].map(
            lambda value: value if len(value) <= 28 else value[:27] + "…"
        )
        fig_product = px.bar(
            product_view,
            x="amount",
            y="short",
            orientation="h",
            title="销售额最高的 10 个商品",
            labels={"amount": "销售额", "short": ""},
            color_discrete_sequence=["#F28E2B"],
        )
        fig_product.update_xaxes(tickprefix=money, tickformat=",.0f", title=None)
        fig_product.update_yaxes(title=None)
        fig_product.update_layout(showlegend=False)
        st.plotly_chart(
            style_figure(fig_product, 420),
            use_container_width=True,
            config={"displayModeBar": False},
        )
        st.caption("商品名称取自清洗后的 Description；空值归入“未描述”。")

    left, right = st.columns([1, 1])
    with left:
        seg_revenue = (
            view.groupby("segment", as_index=False, observed=True)["amount"]
            .sum()
            .sort_values("amount", ascending=False)
        )
        fig_seg_rev = px.bar(
            seg_revenue,
            x="amount",
            y="segment",
            orientation="h",
            title="所选期间各分层销售额",
            labels={"amount": "销售额", "segment": ""},
            color="segment",
            color_discrete_map=SEGMENT_COLORS,
        )
        fig_seg_rev.update_xaxes(tickprefix=money, tickformat=",.0f", title=None)
        fig_seg_rev.update_yaxes(title=None, categoryorder="array", categoryarray=seg_revenue["segment"])
        fig_seg_rev.update_layout(showlegend=False)
        st.plotly_chart(
            style_figure(fig_seg_rev, 360),
            use_container_width=True,
            config={"displayModeBar": False},
        )

    with right:
        customer_revenue = (
            view.groupby("customer_id", as_index=False)["amount"]
            .sum()
            .sort_values("amount", ascending=False)
        )
        customer_revenue["cum_share"] = customer_revenue["amount"].cumsum() / period_revenue
        customer_revenue["customer_pct"] = np.arange(1, len(customer_revenue) + 1) / len(customer_revenue)
        top20_count = max(1, int(round(len(customer_revenue) * 0.20)))
        top20 = customer_revenue["cum_share"].iloc[top20_count - 1]
        fig_pareto = go.Figure()
        fig_pareto.add_trace(
            go.Scatter(
                x=customer_revenue["customer_pct"] * 100,
                y=customer_revenue["cum_share"] * 100,
                mode="lines",
                line=dict(color="#59A14F", width=2.2),
                name="累计销售额",
            )
        )
        fig_pareto.add_vline(x=20, line_dash="dash", line_color="#9CA3AF")
        fig_pareto.add_hline(y=top20 * 100, line_dash="dot", line_color="#9CA3AF")
        fig_pareto.add_annotation(
            x=24,
            y=max(top20 * 100 - 10, 5),
            text=f"前 20% 客户贡献 {top20:.1%}",
            showarrow=False,
            font=dict(size=12, color="#374151"),
        )
        fig_pareto.update_layout(
            title="客户集中度（所选期间销售额）",
            xaxis_title="客户占比（按销售额降序）",
            yaxis_title="累计销售额占比（%）",
            xaxis_range=[0, 100],
            yaxis_range=[0, 100],
        )
        st.plotly_chart(
            style_figure(fig_pareto, 360),
            use_container_width=True,
            config={"displayModeBar": False},
        )

with tab_rfm:
    if start_date != min_date or end_date != max_date or len(selected_segments) < len(available_segments):
        st.caption("当前是部分日期或部分分层视图；分层标签仍为全量快照，图表只统计所选期间活跃客户。")

    left, right = st.columns([1, 1.15])
    with left:
        segment_counts = (
            rfm_active.groupby("segment", observed=True)
            .size()
            .reindex(SEGMENT_ORDER, fill_value=0)
            .reset_index(name="customers")
        )
        segment_counts = segment_counts.loc[segment_counts["customers"] > 0]
        fig_pie = px.pie(
            segment_counts,
            names="segment",
            values="customers",
            hole=0.58,
            color="segment",
            color_discrete_map=SEGMENT_COLORS,
            category_orders={"segment": segment_counts["segment"].tolist()},
            title="活跃客户的分层构成",
        )
        fig_pie.update_traces(
            textposition="inside",
            texttemplate="%{percent}",
            textfont_size=12,
            insidetextorientation="horizontal",
            hovertemplate="%{label}<br>活跃客户：%{value:,}<br>占比：%{percent}<extra></extra>",
        )
        fig_pie.update_layout(
            margin=dict(l=8, r=8, t=54, b=8),
            title_x=0.01,
            legend_title_text="客户分层",
        )
        st.plotly_chart(
            fig_pie,
            use_container_width=True,
            config={"displayModeBar": False},
        )

    with right:
        score_distribution = pd.DataFrame({"得分": [1, 2, 3, 4, 5]})
        for column, label in (("r_score", "R"), ("f_score", "F"), ("m_score", "M")):
            counts = rfm_active[column].value_counts().reindex(range(1, 6), fill_value=0)
            score_distribution[label] = score_distribution["得分"].map(counts).fillna(0).astype(int)
        score_long = score_distribution.melt(
            id_vars="得分", var_name="维度", value_name="客户数"
        )
        fig_score = px.bar(
            score_long,
            x="得分",
            y="客户数",
            color="维度",
            barmode="group",
            title="R / F / M 得分分布",
            color_discrete_sequence=["#4E79A7", "#F28E2B", "#59A14F"],
            category_orders={"得分": [1, 2, 3, 4, 5], "维度": ["R", "F", "M"]},
        )
        fig_score.update_xaxes(dtick=1)
        fig_score.update_layout(showlegend=True, legend_orientation="h")
        st.plotly_chart(
            style_figure(fig_score, 360),
            use_container_width=True,
            config={"displayModeBar": False},
        )
    st.caption(
        "R 高分表示近期购买；F/M 高分表示更频繁或更高消费。得分是全量客户内的相对五分位，"
        "不是绝对值；五分位分组人数相差 1 是正常现象。"
    )

    segment_rfm = rfm_active.groupby("segment", observed=True).agg(
        customers=("customer_id", "nunique"),
        avg_recency=("recency", "mean"),
        avg_frequency=("frequency", "mean"),
        avg_monetary=("monetary", "mean"),
    )
    segment_period = view.groupby("segment", observed=True).agg(
        period_revenue=("amount", "sum"),
        period_orders=("order_id", "nunique"),
    )
    segment_stats = segment_rfm.join(segment_period, how="left")
    segment_stats = segment_stats.reindex(
        [item for item in SEGMENT_ORDER if item in set(segment_stats.index)]
    )
    segment_stats["customer_share"] = (
        segment_stats["customers"] / segment_stats["customers"].sum() * 100
    )
    segment_stats["revenue_share"] = (
        segment_stats["period_revenue"] / segment_stats["period_revenue"].sum() * 100
    ).fillna(0)
    segment_table = segment_stats.reset_index().rename(
        columns={
            "segment": "客户分层",
            "customers": "活跃客户数",
            "customer_share": "客户占比",
            "avg_recency": "平均 R（天）",
            "avg_frequency": "平均 F（单）",
            "avg_monetary": "平均 M（历史）",
            "period_revenue": "期间销售额",
            "period_orders": "期间订单数",
            "revenue_share": "期间销售额占比",
        }
    )
    segment_table = segment_table[
        [
            "客户分层",
            "活跃客户数",
            "客户占比",
            "平均 R（天）",
            "平均 F（单）",
            "平均 M（历史）",
            "期间销售额",
            "期间订单数",
            "期间销售额占比",
        ]
    ]
    st.subheader("分层明细")
    st.dataframe(
        segment_table,
        hide_index=True,
        use_container_width=True,
        column_config={
            "客户占比": st.column_config.NumberColumn(format="%.1f%%"),
            "平均 R（天）": st.column_config.NumberColumn(format="%.1f"),
            "平均 F（单）": st.column_config.NumberColumn(format="%.1f"),
            "平均 M（历史）": st.column_config.NumberColumn(format=f"{money}%.2f"),
            "期间销售额": st.column_config.NumberColumn(format=f"{money}%.2f"),
            "期间销售额占比": st.column_config.NumberColumn(format="%.1f%%"),
        },
    )
    st.caption(
        "平均 R/F/M 来自全量快照；期间销售额和期间订单数随日期、国家筛选变化。"
        "“客户占比”的分母是当前筛选下所选期间有购买的活跃客户。"
    )

    with st.expander("查看 8 类分层规则"):
        st.dataframe(segment_rule_table(), hide_index=True, use_container_width=True)
        st.caption(f"R/F/M 得分 ≥ {high_threshold} 记为高；R 高分代表最近购买。")

with tab_customers:
    st.subheader("客户档案")
    st.caption(
        "这是全量快照客户表，只受左侧“客户分层”筛选影响，不受订单日期和国家筛选影响；"
        "用来查名单和导出，不用来重算 RFM。"
    )
    customer_query = st.text_input(
        "搜索客户 ID",
        placeholder="输入完整或部分客户 ID",
        key="customer_query",
    )
    customer_table = rfm.loc[rfm["segment"].isin(selected_segments)].copy()
    if customer_query.strip():
        customer_table = customer_table.loc[
            customer_table["customer_id"].str.contains(
                customer_query.strip(), case=False, na=False, regex=False
            )
        ]
    if customer_table.empty:
        st.info("没有匹配的客户。")
    else:
        customer_table = customer_table.sort_values("monetary", ascending=False)
        st.caption(f"共 {len(customer_table):,} 位客户；按历史累计消费从高到低展示，最多预览 1,000 行。")
        display = customer_table[
            [
                "customer_id",
                "segment",
                "first_order_time",
                "last_order_time",
                "recency",
                "frequency",
                "monetary",
                "avg_order_value",
                "r_score",
                "f_score",
                "m_score",
            ]
        ].rename(
            columns={
                "customer_id": "客户ID",
                "segment": "分层",
                "first_order_time": "首购时间",
                "last_order_time": "最近购买",
                "recency": "R（天）",
                "frequency": "F（单）",
                "monetary": "M（历史）",
                "avg_order_value": "客单价",
                "r_score": "R分",
                "f_score": "F分",
                "m_score": "M分",
            }
        )
        st.dataframe(
            display.head(1000),
            hide_index=True,
            use_container_width=True,
            height=480,
            column_config={
                "M（历史）": st.column_config.NumberColumn(format=f"{money}%.2f"),
                "客单价": st.column_config.NumberColumn(format=f"{money}%.2f"),
                "首购时间": st.column_config.DatetimeColumn(format="YYYY-MM-DD"),
                "最近购买": st.column_config.DatetimeColumn(format="YYYY-MM-DD"),
            },
        )
        customer_cache_key = "|".join(
            [
                ",".join(selected_segments),
                customer_query.strip(),
                str(RFM_PATH.stat().st_mtime),
            ]
        )
        customer_csv = to_csv_bytes(display, "customers|" + customer_cache_key)
        st.download_button(
            "下载客户档案 CSV",
            data=customer_csv,
            file_name="rfm_customers.csv",
            mime="text/csv",
        )

with tab_detail:
    st.subheader("清洗后订单明细")
    st.caption("这里只包含可归属客户、金额为正、已剔除取消/退货的有效商品行，不是原始流水。")
    order_query = st.text_input(
        "按客户 ID 搜索订单",
        placeholder="输入完整或部分客户 ID，留空查看全部",
        key="order_query",
    )
    detail = view
    if order_query.strip():
        detail = detail.loc[
            detail["customer_id"].str.contains(
                order_query.strip(), case=False, na=False, regex=False
            )
        ]
    if detail.empty:
        st.info("没有匹配的订单行，请调整客户 ID 或左侧筛选。")
    else:
        detail = detail.sort_values(["order_time", "order_id"], ascending=[False, False])
        preferred_columns = [
            "order_time",
            "order_id",
            "customer_id",
            "segment",
            "stock_code",
            "description",
            "quantity",
            "unit_price",
            "amount",
            "country",
        ]
        display = detail[[column for column in preferred_columns if column in detail.columns]].rename(
            columns={
                "order_time": "订单时间",
                "order_id": "订单号",
                "customer_id": "客户ID",
                "segment": "分层",
                "stock_code": "商品编码",
                "description": "商品名称",
                "quantity": "数量",
                "unit_price": "单价",
                "amount": "金额",
                "country": "国家/地区",
            }
        )
        st.caption(f"当前筛选共 {len(detail):,} 条订单行；页面只预览前 1,000 行，完整结果可下载。")
        st.dataframe(
            display.head(1000),
            hide_index=True,
            use_container_width=True,
            height=520,
            column_config={
                "数量": st.column_config.NumberColumn(format="%.0f"),
                "单价": st.column_config.NumberColumn(format=f"{money}%.2f"),
                "金额": st.column_config.NumberColumn(format=f"{money}%.2f"),
            },
        )
        detail_cache_key = "|".join(
            [
                str(start_date),
                str(end_date),
                selected_country,
                ",".join(selected_segments),
                order_query.strip(),
                str(ORDERS_PATH.stat().st_mtime),
                str(RFM_PATH.stat().st_mtime),
            ]
        )
        detail_csv = to_csv_bytes(display, "orders|" + detail_cache_key)
        st.download_button(
            "下载当前筛选订单 CSV",
            data=detail_csv,
            file_name=f"orders_{start_date}_{end_date}.csv",
            mime="text/csv",
        )

st.divider()
st.caption(
    "口径：R = 快照日与最近购买日的天数差；F = 去重订单数；M = 清洗后商品销售额合计。"
    "分层用于运营优先级排序，不等同于因果结论或正式流失预测。"
)
