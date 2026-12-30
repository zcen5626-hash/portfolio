# MySQL 8 实际执行记录

这次不只是写 SQL 脚本，确实在本机 MySQL 8.4.11 里建库、导入、执行并做了逐客户对账。

## 环境

- MySQL：8.4.11 Windows ZIP，安装在 `E:\MySQL8\mysql-8.4.11-winx64`
- 数据目录：`E:\MySQL8\data`
- 监听：`127.0.0.1:3306`，只绑定本机
- 库/表：`rfm_shop.orders_clean`
- 客户端配置：`E:\MySQL8\client.cnf`，使用 `rfm_user@127.0.0.1`，不是 root 密码
- root 和 `rfm_user` 的密码在 `E:\MySQL8\credentials.json`，没有写进仓库，也没有写进看板

## 导入

1. 用 `sql/schema.sql` 建库和表。
2. 把 `data/processed/orders_clean.csv.gz` 解压到 `E:\MySQL8\orders_clean.csv`。
3. 用 `LOAD DATA LOCAL INFILE` 导入，字段顺序与清理后的 CSV 一致。

核对结果：

| 项目 | MySQL | pandas |
|---|---:|---:|
| orders_clean 行数 | 388,475 | 388,475 |
| 客户数 | 4,324 | 4,324 |
| 订单数 | 18,283 | 18,283 |
| 金额 | £8,351,998.73 | £8,351,998.73 |
| 时间范围 | 2010-12-01 08:26 至 2011-12-09 12:50 | 同左 |

## RFM 执行

执行的脚本就是仓库里的 `sql/rfm_mysql.sql`，没有改 SQL 口径。它用 CTE 和 `NTILE(5)` 计算 R/F/M、1–5 分和 8 类标签。

输出保存在 [data/processed/mysql_rfm_validation.tsv](../data/processed/mysql_rfm_validation.tsv)，对账脚本是 [src/verify_mysql.py](../src/verify_mysql.py)，机器可读结果在 [data/processed/mysql_validation.json](../data/processed/mysql_validation.json)。

| 项目 | 结果 |
|---|---|
| 客户数 | MySQL 4,324 = pandas 4,324 |
| 订单数 | MySQL 18,283 = pandas 18,283 |
| 金额 | MySQL £8,351,998.73 = pandas £8,351,998.73 |
| 最近购买时间 | 0 差异 |
| 逐客户 R/F/M 原始值 | 0 差异 |
| R 分数 | 2 个边界客户不同 |
| F 分数 | 2 个边界客户不同 |
| M 分数 | 2 个边界客户不同 |
| 8 类标签 | 2 人不同 |

MySQL 分数边界差异来自 `NTILE` 和 Python `rank(method="first") + qcut` 对并列值的处理不同，不是 R/F/M 原始值算错。8 类标签最终以 Python 为准；MySQL 是第二实现和交叉验证。

6 个分数边界客户中，最终只有 2 个客户的分层发生变化：

- 客户 15651：Python 为“一般保持客户”，MySQL 为“一般挽留客户”（F 分数 4/3）。
- 客户 16511：Python 为“重要价值客户”，MySQL 为“一般价值客户”（M 分数 4/3）。

逐类差异见 [reports/mysql_segment_crosswalk.csv](mysql_segment_crosswalk.csv)。这个结果与 DuckDB 等价实现的“2 人分层不同”一致。

## 复现线索

MySQL 的简化执行命令（密码从本地 `client.cnf` 读取）：

```powershell
$mysql = 'E:\MySQL8\mysql-8.4.11-winx64\bin\mysql.exe'
& $mysql --defaults-extra-file='E:\MySQL8\client.cnf' --protocol=tcp `
  --default-character-set=utf8mb4 --batch --raw `
  -e "SOURCE E:/MySQL8/rfm_mysql.sql" > E:\MySQL8\mysql_rfm.tsv
```

验证脚本不连接数据库，它读取上面的 TSV 和 `rfm_scored.csv`：

```powershell
python src/verify_mysql.py
```

## 备注

- 看板不连 MySQL；它读 `data/processed/` 里的预处理文件。MySQL 只用于 SQL 口径对账。
- 本地 MySQL 是便携安装，当前通过 `mysqld` 进程运行；要长期开机自启，需要把 `mysqld --install` 注册成 Windows 服务，这需要管理员权限。
- 原始数据库密码没有进 Git，也没有进 Streamlit Cloud。
