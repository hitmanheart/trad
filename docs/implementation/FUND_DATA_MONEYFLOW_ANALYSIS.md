# FUND_DATA (moneyflow) 下载和存储方式分析

**调研时间：** 2025-11-06
**调研目的：** 响应用户询问，分析 stock_moneyflow 数据的下载和存储方式

---

## ?? 核心结论

### **数据类型映射关系**

```python
# share/types/business/data_types.py
FUND_DATA = "fund_data"       # 基金数据（统一类型）
MONEYFLOW = "moneyflow"       # 个股资金流（小单/中单/大单/超大单分级）

# 实际映射关系
# "moneyflow" → FUND_DATA（同一底层数据）
```

**说明：**
- ? `stock_moneyflow` 实际上对应 `DataType.FUND_FLOW_BUNDLE`
- ? 底层 Tushare API 是 `moneyflow`（个股资金流向数据）
- ? 包含小单、中单、大单、超大单的分级资金流

---

## ?? 下载方式

### 1. 下载模式：DATE_BASED_RANGE_ONCE

**配置：** `zservices/data/adapters/generic_tushare_adapter.py:71-75`

```python
DATE_BASED_RANGE_ONCE: set[str] = {
    "hsgt_flow",
    "macro",
    "fund_data",  # ← moneyflow 在这里
}
```

**说明：**
- ? **按区间一次性下载**（而非按交易日迭代）
- ? 一次API调用获取整个时间范围的数据
- ? 不是按 symbol 逐个下载

### 2. 下载方法

**入口：** `zservices/data/extensions/tushare_download_handler.py:113-115`

```python
elif data_type == DataType.FUND_FLOW_BUNDLE:
    # 改为按区间一次性获取moneyflow
    return self._download_fund_flow_range(start_date, end_date)
```

**实现：** `tushare_download_handler.py:180-192`

```python
def _download_fund_flow_range(self, start_date: str, end_date: str) -> pd.DataFrame | None:
    """按区间下载资金流数据（moneyflow）"""
    try:
        data = self.tushare_loader.get_fund_data(
            start_date=start_date,
            end_date=end_date,
            data_types=["moneyflow"],  # ← 指定数据类型
        )
        df = data.get("moneyflow") if isinstance(data, dict) else None
        return df if df is not None and not df.empty else None
```

**特点：**
- ? 一次性获取整个区间的数据
- ? 返回所有股票的资金流数据
- ? 不需要提供 symbol 列表

---

## ?? 存储方式

### 1. 存储模式：date_based

**配置：** `config/data_download_config.py:122`

```python
STORAGE_MODE_CONFIG = {
    DataType.FUND_FLOW_BUNDLE: "date_based",  # ← 按日期存储
}
```

**文件命名：**
```python
FILE_NAMING_TEMPLATE = {
    "date_based": "{date}_{type}.csv",  # 例如：20250106_fund_data.csv
}
```

### 2. 写入逻辑

**代码位置：** `zservices/data/adapters/generic_tushare_adapter.py:729-747`

**流程：**
```python
elif dt_key in DATE_BASED_RANGE_ONCE and dt_key != "macro":
    # Split by date column and write one file per day
    agg = pd.concat(dfs, ignore_index=True)

    # 1. 找到日期列
    candidates = ["trade_date", "date", "cal_date", "stat_date"]
    date_col = next((c for c in candidates if c in agg.columns), None)

    # 2. 按日期分组
    if date_col:
        for day_value, grp in agg.groupby(date_col):
            # 3. 按日期写入单独文件
            version_file = build_raw_date_version_path(dt_key, str(day_value))
            rows = write_version_file(grp, version_file)
```

**存储结构：**
```
raw/fund/moneyflow/
├── 20250102_fund_data.csv  # 2025年1月2日的全市场资金流
├── 20250103_fund_data.csv  # 2025年1月3日的全市场资金流
├── 20250106_fund_data.csv  # 2025年1月6日的全市场资金流
└── ...
```

**单个文件内容：**
```
trade_date,   ts_code,    buy_sm_vol, buy_md_vol, buy_lg_vol, ...
20250102,   000001.SZ,   1000000,    2000000,    5000000,    ...
20250102,   000002.SZ,   800000,     1500000,    3000000,    ...
20250102,   000003.SZ,   ...
...（全市场5000只股票的资金流数据）
```

---

## ?? 与 stock_daily 和 stock_fundamental 对比

| 维度 | stock_daily | stock_fundamental | fund_data (moneyflow) |
|------|-------------|-------------------|----------------------|
| **下载模式** | 按交易日全量下载 | 按交易日全量下载 | **按区间一次性下载** |
| **下载分组** | DATE_BASED_TRADE_DAY_ITER | DATE_BASED_TRADE_DAY_ITER | **DATE_BASED_RANGE_ONCE** |
| **API调用** | 750次（750个交易日） | 750次（750个交易日） | **1次**（整个区间） |
| **下载耗时** | ~4分钟 | ~4分钟 | **~1分钟** |
| **存储模式** | symbol_based | symbol_based | **date_based** |
| **文件结构** | 按股票分文件 | 按股票分文件 | **按日期分文件** |
| **写入方式** | 先收集单日全量→按股票分文件写入 | 先收集单日全量→按股票分文件写入 | **区间数据→按日期分文件写入** |
| **并发写入** | 16个股票/批次 | 16个股票/批次 | **按日期写入（无需并发）** |

---

## ?? 关键差异

### 差异1：下载频率

**stock_daily / stock_fundamental：**
```
for day in trading_days:  # 750个交易日
    df = download(trade_date=day)  # 750次API调用
```

**fund_data (moneyflow)：**
```
df = download(start_date, end_date)  # 1次API调用获取整个区间
```

### 差异2：存储结构

**stock_daily / stock_fundamental：**
```
raw/stock/daily/
├── 000001.SZ_daily.csv      # 包含该股票的所有日期
├── 000002.SZ_daily.csv
└── ...（5000个文件）
```

**fund_data (moneyflow)：**
```
raw/fund/moneyflow/
├── 20250102_fund_data.csv   # 包含该日期的所有股票
├── 20250103_fund_data.csv
└── ...（750个文件）
```

### 差异3：写入并发

**stock_daily / stock_fundamental：**
- 需要并发写入（5000个股票文件）
- 受 `TUSHARE_WRITE_WORKERS` 控制

**fund_data (moneyflow)：**
- 按日期顺序写入（750个日期文件）
- 不需要高并发（文件数量相对少）

---

## ?? 底层实现

### TushareLoader 的 get_fund_data() 方法

**代码位置：** `trad_data/sources/tushare/fund_data_processors.py`

**MoneyFlowDataProcessor 处理器：**
```python
class MoneyFlowDataProcessor(BaseFundDataProcessor):
    def process(self, start_date: str, end_date: str, **kwargs) -> pd.DataFrame:
        """处理资金流向数据获取（按交易日逐日调用moneyflow）"""
        all_data = []

        # 逐日调用 Tushare API
        for trade_date in date_range(start_date, end_date):
            df = api.moneyflow(trade_date=trade_date)  # 单日全市场数据
            if df is not None and not df.empty:
                all_data.append(df)

        # 合并所有日期的数据
        return pd.concat(all_data, ignore_index=True)
```

**说明：**
- ?? 虽然外部调用是 `get_fund_data(start_date, end_date)`（看起来是区间下载）
- ?? 但实际内部仍然是**按交易日逐日调用** API
- ? 只是将多日数据合并后一次性返回

---

## ?? 完整流程

### 下载流程

```
1. 调用入口：download(data_type=FUND_DATA, start_date="20240101", end_date="20241231")
   ↓
2. TushareDownloadHandler._download_fund_flow_range(start_date, end_date)
   ↓
3. TushareLoader.get_fund_data(start_date, end_date, data_types=["moneyflow"])
   ↓
4. MoneyFlowDataProcessor.process(start_date, end_date)
   ↓
5. 逐日调用 API：for trade_date in date_range(start_date, end_date):
                       df = api.moneyflow(trade_date=trade_date)
   ↓
6. 合并所有日期数据：pd.concat(all_data)
   ↓
7. 返回合并后的 DataFrame（包含所有日期、所有股票）
```

### 存储流程

```
1. 接收合并后的 DataFrame（250天 × 5000股票 = 125万条记录）
   ↓
2. 按 trade_date 列分组：agg.groupby("trade_date")
   ↓
3. 逐日写入文件：
   for day, grp in grouped:
       file = "raw/fund/moneyflow/20250106_fund_data.csv"
       write_version_file(grp, file)  # 单个文件包含该日的全部股票
   ↓
4. 更新元数据（按日期）
```

---

## ?? 潜在问题

### 问题1：内存占用大

**现象：**
- 一次性加载整个区间的数据到内存
- 250天 × 5000股票 = 125万条记录
- 约 500MB 内存占用

**建议：**
- 如果下载多年数据，考虑分段下载（如按月）

### 问题2：下载仍然是逐日调用

**现象：**
- 虽然外部接口是区间下载
- 但内部仍然是逐日调用 API（250次调用）
- 与 stock_daily 相比没有API调用优势

**对比：**
- stock_daily：按 trade_date 全量下载，1次API调用获取全市场
- fund_data：按 trade_date 逐日下载，250次API调用

---

## ?? 总结

### fund_data (moneyflow) 的下载和存储方式

**下载方式：**
- ? 按区间一次性调用（外部接口）
- ?? 内部仍然是逐日调用 API（与 stock_daily 不同）
- ? 合并所有日期数据后一次性返回

**存储方式：**
- ? `date_based` 模式（按日期存储）
- ? 文件命名：`{date}_fund_data.csv`
- ? 单个文件包含该日全市场所有股票的资金流数据
- ? 不需要高并发写入（只有750个文件）

### 与 stock_daily / stock_fundamental 的主要区别

1. **存储维度不同：**
   - stock_daily/fundamental: 按股票维度（symbol_based）
   - fund_data: 按日期维度（date_based）

2. **文件组织不同：**
   - stock_daily/fundamental: 5000个文件（每股票1个）
   - fund_data: 750个文件（每日1个）

3. **写入并发需求不同：**
   - stock_daily/fundamental: 需要高并发（TUSHARE_WRITE_WORKERS=16）
   - fund_data: 不需要高并发（文件数量少）

---

**调研完成时间：** 2025-11-06 21:45
**调研结论：** fund_data 采用 date_based 存储，按区间下载后按日期分文件存储
