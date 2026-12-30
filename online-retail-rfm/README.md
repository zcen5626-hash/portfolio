# Online Retail 客户价值 BI 看板

把一份 54 万行的英国电商流水，做成可解释、可复现、能直接拿去业务沟通的 RFM 分层项目。数据来自 Kaggle 上的 [Online Retail](https://www.kaggle.com/datasets/tunguz/online-retail)（UCI Online Retail 镜像），观察期 2010-12-01 至 2011-12-09。

![BI 看板总览](assets/screenshots/01_overview.png)

[在线看板](https://online-retail-rfm.streamlit.app/) ｜ [GitHub 项目页](https://github.com/zcen5626-hash/portfolio/tree/main/online-retail-rfm) ｜ [分析报告](reports/analysis_report.md) ｜ [数据审计](reports/01_data_audit.md) ｜ [MySQL 实跑记录](reports/mysql_verification.md) ｜ [SQL 脚本](sql/) ｜ [复现脚本](src/run_pipeline.py)

## 项目状态

| 模块 | 状态 |
|---|---|
| 数据审计、清洗、取消匹配 | 完成 |
| RFM 五分位与 8 类分层 | 完成 |
| Streamlit + Plotly BI 看板 | 完成，已部署 |
| 报告、审计、测试 | 完成 |
| DuckDB + MySQL 8.4.11 复算 | 完成 |
| MySQL 8 实际执行 | 完成，MySQL 8.4.11，388,475 行入库 |
| GitHub 接入 | 已接入 `portfolio/online-retail-rfm` |
| 公网部署 | 已部署 [online-retail-rfm.streamlit.app](https://online-retail-rfm.streamlit.app/) |

线上看板：[https://online-retail-rfm.streamlit.app/](https://online-retail-rfm.streamlit.app/)。项目在作品集仓库 [zcen5626-hash/portfolio](https://github.com/zcen5626-hash/portfolio) 的 `online-retail-rfm/` 目录；默认全量视图已核对为 4,324 客户、18,283 订单、£8,351,999。

## 关键发现

数据清洗后保留 388,475 行、4,324 位客户、18,283 笔订单，商品销售额 **£8,351,999**，客单价 **£456.82**。

- **重要价值客户 940 人，占客户数 21.7%，贡献 66.8% 销售额。** 客户集中度很高：Top 1% 客户贡献 30.2%，Top 20% 贡献 73.8%。
- **高历史价值但近期不活跃的客户有 681 人。** 其中重要保持 419 人、重要挽留 262 人，合计占客户数 15.7%、销售额 19.0%。这批人比“全量沉睡客户”更值得单独看。
- **复购并不低。** 2,822 位客户有 2 单及以上，复购率 65.3%；但 39.7% 的客户仍集中在“一般挽留”层，只贡献 7.0% 销售额。
- **销售旺季很明显。** 2011-11 销售额 £1,123,740，为全年峰值；2011-12 只有 9 天数据，不能直接当成“12 月暴跌”。
- **地域高度集中。** 英国客户贡献 82.4% 销售额；英国以外最大的是荷兰（3.4%）、爱尔兰（3.0%）、德国（2.4%）和法国（2.2%）。

## 数据选择

Kaggle 上真正带排行榜的电商竞赛里，H&M 的商品推荐数据有 3,100 万行交易，Instacart 有复购但没有价格；直接套 RFM 会让 M 或 F 的口径变形。这里用的是 Kaggle 上常见的真实交易数据 Online Retail（UCI 镜像），字段完整：订单号、客户 ID、时间、数量、单价、商品和国家。它不是模拟数据，也不追求某个排行榜分数。

这份数据有几个真实项目里才会遇到的问题：24.9% 的订单没有客户 ID、取消/退货单独记为 C 发票、取消后原订单仍留在正向记录里、邮费和手工调整混在商品行里、5,268 行完全重复记录，以及两笔 12 分钟后被全额冲销的巨额订单。清洗规则见下文和 [数据审计](reports/01_data_audit.md)。

## 口径

- 币种 GBP；源数据为英国当地时间，统一标为 `Europe/London`，不做 UTC 转换。
- 快照日 `2011-12-10`，即最后订单日 `2011-12-09` 加一天。
- **R**：`(快照日 - 最后购买日).days`；**F**：该客户 `COUNT(DISTINCT order_id)`；**M**：清洗后正向商品销售额合计。
- 评分：`rank(method="first")` 后 `qcut(5)`，输出 1–5 分；R 反向，5 分代表最近购买。
- 高/低阈值 4；R/F/M 均 ≥ 4 为高，形成 8 类客户。
- 看板日期筛选不重算分层，只改变订单范围和“所选期间有购买的活跃客户”。

## 清洗

主漏斗：

| 步骤 | 删除行 | 说明 |
|---|---:|---|
| 原始数据 | 541,909 | Kaggle CSV，cp1252，月/日/年 |
| 缺失客户 ID | 135,080 | 不填 0、不填 unknown；游客订单不进入客户级 RFM |
| C 发票 / 负数量 | 8,905 | 取消和退货 |
| 正向订单被 C 发票冲销 | 2,761 | 同客户、同商品、同数量、同单价、早于 C 发票，一对一取最近一笔 |
| 零单价 | 40 | 赠品、损坏、手工说明 |
| 非商品代码 | 1,503 | POST / DOT / C2 / M / D / S / BANK CHARGES / AMAZONFEE / CRUK / PADS / B / 礼品卡；DCGS 实物商品保留 |
| 完全重复行 | 5,145 | 保留字段完全一致才删 |
| **清洗后** | **388,475** | 4,324 客户 / 18,283 订单 / £8,351,999 |

几个容易踩的点：

- 如果只删 C 发票的负向行，原订单会留在客户历史里。客户 16446 的 581483（£168,470）在 12 分钟后被 C581484 全额冲销；客户 12346 的 541431（£77,184）在 16 分钟后被 C541433 冲销。规则会把这两笔一起剔除。
- 匹配是保守的：不猜部分退货，也不做净额。未匹配的 C 明细还有 6,144 行、负向金额约 £211,092，原正向订单可能仍在表里，主结果存在最多约 2.5% 的高估可能。这一点写进了报告的局限。
- 缺失客户里的正向购买单独计算为 132,220 行、1,428 笔、£1,755,277，不计入 RFM；它提醒我们 RFM 的结论只适用于有客户 ID 的那部分生意。
- 取消匹配后，客户数从 4,334 降到 4,324，10 位只剩被取消订单的客户不再出现在分层里。

可复现命令：

```bash
python src/run_pipeline.py
```

## 分析报告与图表

- [reports/analysis_report.md](reports/analysis_report.md)：口径、清洗、分层、复购、地域、Cohort、SQL 对账、运营建议和局限。
- [reports/01_data_audit.md](reports/01_data_audit.md)：原始数据的问题清单和漏斗。
- [reports/figures/](reports/figures/)：7 张 EDA 图。
- [reports/eda_summary.json](reports/eda_summary.json)：报告里的数字来源。

![RFM 分层截图](assets/screenshots/02_rfm_segments.png)

## BI 看板

入口：`app/streamlit_app.py`。四个页签：

1. **经营总览**：销售额趋势、国家/地区、Top 商品、分层销售额和客户集中度。
2. **RFM 分层**：活跃客户分层、R/F/M 得分分布、分层明细表、8 类规则。
3. **客户档案**：全量快照客户表，可按客户 ID 搜索、按分层筛选、导出 CSV。
4. **订单明细**：清洗后的订单行，支持客户 ID 搜索、预览前 1,000 行、导出当前筛选。

侧边栏支持日期、客户分层、国家/地区和趋势粒度筛选。看板读取 `data/processed/`，不连接 MySQL，也没有把密码写进页面。默认全量视图的 KPI 与 `rfm_summary.json` 一致。

<p>
  <img src="assets/screenshots/03_order_detail.png" width="49%" alt="订单明细截图">
  <img src="assets/screenshots/04_customer_file.png" width="49%" alt="客户档案截图">
</p>

## 运行

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
# source .venv/bin/activate

python -m pip install -r requirements.txt
streamlit run app/streamlit_app.py
```

默认地址 `http://localhost:8501`。

如果要从原始 CSV 重跑全流程：

```bash
python -m pip install -r requirements-dev.txt
python src/run_pipeline.py
python -m pytest -q
```

原始 CSV 未提交，下载方式和校验值见 [data/raw/README.md](data/raw/README.md)。没有原始 CSV 时，仍可用已提交的 `data/processed/` 启动看板。

## SQL

- [sql/schema.sql](sql/schema.sql)：MySQL 8 建库建表。
- [sql/rfm_mysql.sql](sql/rfm_mysql.sql)：CTE + `NTILE(5)` 的 MySQL 8 复算脚本。
- [sql/rfm_duckdb.sql](sql/rfm_duckdb.sql)：本机可执行的 DuckDB 等价实现。
- [src/verify_sql.py](src/verify_sql.py)：本地复算与逐客户对账。

对账结果：

- MySQL 8.4.11 实际入库 388,475 行；客户数 4,324、订单数 18,283、金额 £8,351,998.73，与 pandas 一致。
- 逐客户 R/F/M 原始值 0 差异；最近购买时间 0 差异。
- R/F/M 分数各有 2 个边界客户不同，6 个分数边界客户中最终 2 人分层不同。原因是 `NTILE` 与 Python `rank+qcut` 对并列边界的处理不同。
- MySQL 实际执行记录：[reports/mysql_verification.md](reports/mysql_verification.md)；机器可读结果：[data/processed/mysql_validation.json](data/processed/mysql_validation.json)、[reports/mysql_segment_crosswalk.csv](reports/mysql_segment_crosswalk.csv)。
- DuckDB 等价实现的结果见 [data/processed/sql_validation.json](data/processed/sql_validation.json) 和 [reports/sql_segment_crosswalk.csv](reports/sql_segment_crosswalk.csv)。

## 简历可用表述

下面只写已经做过的部分；公网看板和 MySQL 8 实际执行都已完成。

> **Online Retail 客户价值 BI 看板与 RFM 分层**｜Python · SQL · Streamlit
> - 清洗 541,909 行英国电商订单，处理缺失客户、取消/退货冲销、邮费/手续费、零价行和重复行，保留 388,475 行有效商品订单，覆盖 4,324 名客户；输出可审计的清洗漏斗和金额对账。
> - 按 2011-12-10 快照计算 R/F/M，用五分位打分并划分 8 类客户；940 名重要价值客户（21.7%）贡献 66.8% 销售额，识别 681 名高历史价值但近期不活跃客户（15.7% 客户、19.0% 销售额）。
> - 在 MySQL 8.4.11 实际建库并导入 388,475 行，执行 CTE/窗口函数复算；客户数、订单数、金额和逐客户 R/F/M 与 pandas 一致，6 个边界客户的评分差异、2 人的分层差异单独披露。
> - 另用 DuckDB 做等价复算，并把 MySQL、DuckDB 和 pandas 的三套结果都写进报告。
> - 用 Streamlit + Plotly 搭建四页签 BI 看板，支持日期、国家、分层筛选，查看经营趋势、TOP 国家/商品、客户集中度、RFM 分布、客户名单和订单明细，并导出 CSV。

如果简历只有两行：

> **Online Retail 客户价值 BI 看板与 RFM 分层**｜Python · SQL · Streamlit
> - 清洗 54.2 万行订单并保留 38.8 万行有效商品购买，按 R/F/M 五分位划分 8 类客户；940 名核心客户贡献 66.8% 销售额，识别 681 名高价值沉睡客户。
> - 用 MySQL 8.4.11 实际入库并核对 RFM，DuckDB 作为第二实现；搭建 Streamlit BI 看板支持日期/国家/分层筛选、客户名单查询和订单 CSV 导出。

## 项目结构

```text
online-retail-rfm/
├─ .streamlit/config.toml
├─ app/
│  ├─ streamlit_app.py
│  └─ requirements.txt
├─ assets/screenshots/
├─ data/
│  ├─ raw/README.md              # 原始数据说明，CSV 不提交
│  └─ processed/
│     ├─ orders_clean.csv.gz
│     ├─ rfm_scored.csv
│     ├─ cleaning_summary.json
│     ├─ rfm_summary.json
│     ├─ raw_audit.json
│     ├─ sql_validation.json
│     ├─ mysql_rfm_validation.tsv
│     └─ mysql_validation.json
├─ reports/
│  ├─ analysis_report.md
│  ├─ 01_data_audit.md
│  ├─ mysql_verification.md
│  ├─ eda_summary.json
│  ├─ monthly_summary.csv
│  ├─ segment_summary.csv
│  ├─ country_summary.csv
│  ├─ top_products.csv
│  ├─ frequency_bands.csv
│  ├─ cohort_retention.csv
│  ├─ threshold_sensitivity.csv
│  ├─ sql_segment_crosswalk.csv
│  ├─ mysql_segment_crosswalk.csv
│  └─ figures/
├─ sql/
├─ src/
├─ tests/
├─ requirements.txt
├─ requirements-dev.txt
└─ README.md
```

## 还没做和下一步

- 本机 MySQL 8.4.11 以 `E:\MySQL8` 便携目录方式运行，还没有注册成 Windows 服务/开机自启；服务化需要管理员权限。
- 未做 KMeans、流失预测或 A/B 实验。RFM 是描述性分层，不能替代预测模型，也不能说明“因为低 R 所以流失”。
- 没有成本、毛利、营销触达和退货原因数据，所以 M 不是利润，也不能计算 ROI。
- 部分退货没有强行净额化。若有退货原因、原订单号或库存系统数据，可以把退货匹配做成一對一或一对多的冲销，并单独给敏感性结果。
- 若要继续，我建议先补两件事：一是用业务确认阈值 4 和召回名单，二是把每个分层的触达结果做成实验，而不是继续堆模型。

## 在线看板与更新

在线看板：<https://online-retail-rfm.streamlit.app/>

Streamlit Community Cloud 的配置是：

- Repository：`zcen5626-hash/portfolio`
- Branch：`main`
- Main file path：`online-retail-rfm/app/streamlit_app.py`
- Requirements：`online-retail-rfm/app/requirements.txt`

看板读取仓库里的 `data/processed/`，不连接 MySQL，也不需要 `.streamlit/secrets.toml`。后续更新 `main` 分支后，Streamlit Cloud 会自动重新部署；如果改了依赖，首次重启会慢一些。详细依赖安装规则见 Streamlit 文档：<https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/app-dependencies>。

## 引用

- Chen, D. (2015). *Online Retail* [Dataset]. UCI Machine Learning Repository. <https://doi.org/10.24432/C5BW33>
- Kaggle 数据页：<https://www.kaggle.com/datasets/tunguz/online-retail>
- 原始数据许可：UCI 页面为 CC BY 4.0；Kaggle 镜像页标注 CC0。
