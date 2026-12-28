# 原始数据

本目录不提交原始 CSV，只保留下载说明。

- 数据集：Online Retail（Kaggle 上的 UCI Online Retail 镜像）
- Kaggle 页面：<https://www.kaggle.com/datasets/tunguz/online-retail>
- 原始发布方：UCI Machine Learning Repository，Daqing Chen
- UCI 页面：<https://archive.ics.uci.edu/dataset/352/online+retail>
- 引用：Chen, D. (2015). Online Retail [Dataset]. UCI Machine Learning Repository. <https://doi.org/10.24432/C5BW33>
- 许可：Kaggle 页面标注 CC0；UCI 原始页面为 CC BY 4.0。公开复用时按 CC BY 4.0 署名更稳妥。
- 文件：`Online_Retail.csv`，541,909 行、8 列，43,954,909 字节
- SHA-256：`5c1b5517919301b1da060b3dc486614f487da43515a9b2a52709e2b04d5da575`

## 下载

需要 Kaggle API 凭据（`~/.kaggle/kaggle.json`，不要提交到仓库）：

```bash
kaggle datasets download -d tunguz/online-retail -p data/raw/online-retail --unzip
```

也可以直接打开 Kaggle 页面下载，解压后确认文件路径为：

```text
data/raw/online-retail/Online_Retail.csv
```

原文件是 Windows-1252 编码，日期为月/日/年，清洗命令已显式传入编码和日期格式。
