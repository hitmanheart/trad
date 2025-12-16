# 10种数据类型特征分析报告

**分析时间**: 2025-10-19
**数据来源**: 真实采样数据（3个月样本：2025-07-19 至 2025-10-19）
**数据路径**: `/app/trad_data/unified/raw/`

---

## 一、存储模式分类

基于真实数据观察，10种数据类型可以分为4种存储模式：

### 模式A：按标的分文件（Symbol-based Storage）

**适用数据类型**：
1. **STOCK（股票日线数据）**
2. **INDEX_DAILY（指数日线数据）**
3. **STOCK_TECHNICAL（技术指标数据）**
4. **STOCK_FUNDAMENTAL（基本面指标数据）**
5. **SHARE_CAPITAL（股本结构数据）**

**文件组织**：
```
stock/daily/{symbol}_daily.csv
index/daily/{symbol}_daily.csv
stock/technical/{symbol}_technical.csv
stock/fundamental/{symbol}_fundamental.csv
stock/share_capital/{symbol}_share_capital.csv
```

**特点**：
- 每个标的独立文件
- 时间序列数据，按日期追加
- 查询单个标的效率高
- 适合按标的进行增量更新

---

### 模式B：按日期分文件（Date-based Storage）

**适用数据类型**：
6. **FUND_DATA（资金流数据）**
7. **DRAGON_TIGER_LIST（龙虎榜数据）**

**文件组织**：
```
fund/flow/fund_flow_{date}.csv       # 例如：fund_flow_20250818.csv
dragon_tiger/dragon_tiger_{date}.csv # 例如：dragon_tiger_20250818.csv
```

**特点**：
- 每个交易日独立文件
- 包含全市场或多个标的数据
- 适合按日期查询
- 下载时按日期维度进行

**数据量**：
- 资金流：每文件约730-744KB（5139条记录，全市场）
- 龙虎榜：每文件约14-16KB（70-81条记录，异常股票）

---

### 模式C：全局单文件+版本（Global Versioned Storage）

**适用数据类型**：
9. **STOCK_BASIC（股票基本信息）**

**文件组织**：
```
stock/basic/stock_basic_{date}.csv  # 例如：stock_basic_20251019.csv
```

**特点**：
- 全局单文件，包含全市场所有股票基本信息
- 按日期版本化存储
- 变更频率低（股票列表变化、退市等）
- 适合全量快照 + 定期更新

**数据量**：
- 每文件约341-467KB（5438条记录）

---

### 模式D：事件驱动存储（Event-based Storage）

**适用数据类型**：
8. **INSTITUTIONAL_FLOW（机构资金流数据）**
10. **ENHANCED_MONEY_FLOW（增强资金流数据）**

**文件组织**：
```
fund/institutional/{symbol}_institutional.csv  # 大股东增减持（按需）
fund/enhanced_flow/enhanced_flow_{date}.csv    # 北向资金（特定时段）
```

**特点**：
- 数据不连续，按事件发生时有数据
- 采样期间可能无数据（正常现象）
- 需要容忍"无数据"情况，不视为缺口

**观察结果**：
- INSTITUTIONAL_FLOW：采样期间5只股票均无数据（无大股东增减持事件）
- ENHANCED_MONEY_FLOW：采样3个日期均无数据

---

## 二、各数据类型详细分析

### 1. STOCK（股票日线数据）

**路径**: `stock/daily/{symbol}_daily.csv`

**字段结构**:
```
symbol, date, open, high, low, close, pre_close, change, pct_chg, volume, amount
```

**数据特征**:
- 每只股票一个文件
- 3个月59条记录（约59个交易日）
- 文件大小：约4-5KB
- 更新频率：每交易日1次

**业务特点**:
- 核心数据，查询频繁
- 按标的查询为主
- 需要支持时间范围查询
- 增量更新：按日期追加新数据

**缺口检测逻辑**:
- 基于交易日历检测缺失日期
- 需要考虑停牌情况
- 退市股票：停止更新，保留历史数据

---

### 2. INDEX_DAILY（指数日线数据）

**路径**: `index/daily/{symbol}_daily.csv`

**字段结构**:
```
symbol, date, open, high, low, close, pre_close, change, pct_chg, volume, amount
```

**数据特征**:
- 每个指数一个文件
- 3个月59条记录
- 文件大小：约6-7KB
- 指数数量少（6个主要指数）

**业务特点**:
- 指数不停牌，数据连续性好
- 查询频率高
- 相比股票，标的数量少，管理简单

**缺口检测逻辑**:
- 严格按交易日历检测（指数不停牌）
- 缺口即为数据缺失

---

### 3. FUND_DATA（资金流数据）

**路径**: `fund/flow/fund_flow_{date}.csv`

**字段结构**:
```
ts_code, trade_date, buy_sm_vol, buy_sm_amount, sell_sm_vol, sell_sm_amount,
buy_md_vol, buy_md_amount, sell_md_vol, sell_md_amount, buy_lg_vol, buy_lg_amount,
sell_lg_vol, sell_lg_amount, buy_elg_vol, buy_elg_amount, sell_elg_vol, sell_elg_amount,
net_mf_vol, net_mf_amount
```

**数据特征**:
- 按日期分文件，每文件包含全市场数据
- 每文件约5139条记录（活跃交易的股票）
- 文件大小：730-744KB
- 包含小单、中单、大单、特大单的买卖数据

**业务特点**:
- 全市场维度数据
- 查询模式：按日期查询全市场 或 按日期+股票查询
- 文件较大，需要考虑读取性能

**缺口检测逻辑**:
- 按交易日历检测缺失日期
- 每个日期文件应包含全市场数据

**元数据设计要点**:
- 记录每个日期文件的股票数量
- 记录文件大小（用于容量规划）

---

### 4. STOCK_TECHNICAL（技术指标数据）

**路径**: `stock/technical/{symbol}_technical.csv`

**字段结构**:
```
ts_code, trade_date, open, high, low, close, pre_close, change, pct_chg, vol,
amount, adj_factor, turnover_rate, turnover_rate_f, volume_ratio, pe, pe_ttm,
pb, ps, ps_ttm, dv_ratio, dv_ttm, total_share, float_share, free_share,
total_mv, circ_mv
```

**数据特征**:
- 每只股票一个文件
- 3个月59条记录
- 文件大小：约14-17KB（字段多）
- 包含PE、PB、换手率等技术指标

**业务特点**:
- 相比日线数据字段更多（技术指标丰富）
- 查询模式：按股票查询时间序列
- 用于技术分析和量化策略

**缺口检测逻辑**:
- 同STOCK，基于交易日历检测
- 需要考虑停牌

---

### 5. DRAGON_TIGER_LIST（龙虎榜数据）

**路径**: `dragon_tiger/dragon_tiger_{date}.csv`

**字段结构**:
```
trade_date, ts_code, name, close, pct_change, turnover_rate, amount,
l_sell, l_buy, l_amount, net_amount, net_rate, amount_rate,
float_values, reason
```

**数据特征**:
- 按日期分文件
- 每文件约70-81条记录（当日上榜股票）
- 文件大小：14-16KB
- 包含异动原因（reason字段）

**业务特点**:
- 稀疏数据，仅包含异常股票
- 每日上榜股票数量不固定
- 某些日期可能无数据（无股票上榜）

**缺口检测逻辑**:
- 按交易日历检测缺失日期
- "无数据"可能是正常情况（当日无股票上榜）
- 需要区分：数据未下载 vs 当日无上榜股票

**元数据设计要点**:
- 记录每日上榜股票数量（0表示当日无上榜）
- downloaded=true 但 record_count=0 表示"当日无上榜"
- downloaded=false 表示"数据未下载"

---

### 6. ENHANCED_MONEY_FLOW（增强资金流数据）

**路径**: `fund/enhanced_flow/enhanced_flow_{date}.csv`

**API接口**: `moneyflow_hsgt(trade_date)` - 沪深港通资金流

**数据特征**:
- 按日期分文件
- 北向资金、沪深港通数据
- **观察结果**：采样3个日期均无数据

**业务特点**:
- 特定时段有数据（港股通开市日）
- 某些日期可能无数据（港股休市、无交易等）

**缺口检测逻辑**:
- 需要区分：数据未下载 vs 当日港股休市
- 建议：先尝试下载，API返回空则标记为"当日无数据"

---

### 7. INSTITUTIONAL_FLOW（机构资金流数据）

**路径**: `fund/institutional/{symbol}_institutional.csv`

**API接口**: `stk_holdertrade(ts_code, start_date, end_date)` - 大股东增减持

**数据特征**:
- 按股票分文件
- 事件驱动型数据（大股东增减持公告）
- **观察结果**：采样5只股票均无数据

**业务特点**:
- 数据极度稀疏
- 大部分时间段、大部分股票无数据
- 只有公告时才有数据

**缺口检测逻辑**:
- **不应使用传统缺口检测**
- 下载策略：尝试下载，无数据则标记为"无事件"
- downloaded=true 但 record_count=0 表示"期间无增减持"

---

### 8. STOCK_FUNDAMENTAL（基本面指标数据）

**路径**: `stock/fundamental/{symbol}_fundamental.csv`

**字段结构**:
```
ts_code, trade_date, close, turnover_rate, turnover_rate_f, volume_ratio,
pe, pe_ttm, pb, ps, ps_ttm, dv_ratio, dv_ttm, total_share, float_share,
free_share, total_mv, circ_mv
```

**数据特征**:
- 每只股票一个文件
- 3个月59条记录
- 文件大小：约7-9KB
- 包含PE、PB、市值等基本面指标

**业务特点**:
- 类似STOCK_TECHNICAL，但侧重估值指标
- 查询模式：按股票查询时间序列

**缺口检测逻辑**:
- 同STOCK，基于交易日历检测

---

### 9. STOCK_BASIC（股票基本信息）

**路径**: `stock/basic/stock_basic_{date}.csv`

**字段结构**:
```
symbol, name, area, industry, list_date, market, exchange
```

**数据特征**:
- 全局单文件，按日期版本化
- 包含全市场5438只股票
- 文件大小：341-467KB
- 变更频率低（新股上市、退市时更新）

**业务特点**:
- 参考数据，用于股票池管理
- 不是时间序列数据
- 查询模式：获取最新版本即可

**缺口检测逻辑**:
- **不需要每日下载**
- 建议策略：
  - 首次全量下载
  - 定期更新（每周1次或检测到退市事件时）
  - 元数据记录最新版本日期

**元数据设计要点**:
- 只需记录最新版本的日期和股票数量
- 不需要symbol_index（全局文件，不按标的分）

---

### 10. SHARE_CAPITAL（股本结构数据）

**路径**: `stock/share_capital/{symbol}_share_capital.csv`

**字段结构**:
```
ts_code, ann_date, float_date, float_share, float_ratio, holder_name, share_type
```

**数据特征**:
- 每只股票一个文件
- 历史变更记录（不定期）
- 文件大小差异大：1KB到34KB不等
- 记录数量差异大：9条到457条不等

**业务特点**:
- 历史事件记录（解禁、定增等）
- 不是连续时间序列
- 查询模式：获取某只股票的股本变化历史

**缺口检测逻辑**:
- **不适用传统缺口检测**
- 下载策略：
  - 首次全量下载
  - 定期增量更新（检测新公告）
  - API查询：查询最新公告日期 > 本地最新日期

**元数据设计要点**:
- 记录每只股票的记录数量
- 记录最新公告日期（ann_date）
- 用于判断是否有新公告需要更新

---

## 三、存储策略建议

### 策略1：按标的分文件数据（Symbol-based）

**适用**：STOCK, INDEX_DAILY, STOCK_TECHNICAL, STOCK_FUNDAMENTAL

**增量更新策略**：
```python
# 1. 读取现有文件
existing_df = pd.read_csv(f"{symbol}_daily.csv")
latest_date = existing_df["date"].max()

# 2. 下载增量数据（latest_date之后）
new_df = tushare_loader.load_stock_daily(
    symbol=symbol,
    start_date=(latest_date + 1day),
    end_date=today
)

# 3. 合并并保存
merged_df = pd.concat([existing_df, new_df]).drop_duplicates(subset=["symbol", "date"])
merged_df.to_csv(f"{symbol}_daily.csv", index=False)
```

**元数据字段**：
```python
{
    "symbol": "000001.SZ",
    "start_date": "2025-07-21",  # 数据起始日期
    "end_date": "2025-10-18",    # 数据结束日期
    "record_count": 59,          # 记录条数
    "file_size_kb": 5.1,         # 文件大小
    "last_updated": "2025-10-19 19:43:42",  # 最后更新时间
}
```

---

### 策略2：按日期分文件数据（Date-based）

**适用**：FUND_DATA, DRAGON_TIGER_LIST

**增量更新策略**：
```python
# 1. 检测缺失日期
existing_dates = glob.glob("fund_flow_*.csv")  # [fund_flow_20250818.csv, ...]
existing_dates = [extract_date(f) for f in existing_dates]

# 2. 计算缺口
trading_calendar = get_trading_calendar(start_date, end_date)
missing_dates = set(trading_calendar) - set(existing_dates)

# 3. 下载缺失日期
for date in missing_dates:
    df = tushare_loader.pro.moneyflow(trade_date=date)
    if df is not None and not df.empty:
        df.to_csv(f"fund_flow_{date}.csv", index=False)
```

**元数据字段**：
```python
{
    "date": "20250818",
    "record_count": 5139,        # 当日股票数量
    "file_size_kb": 730.5,       # 文件大小
    "downloaded": True,          # 是否已下载
    "last_updated": "2025-10-19 19:43:43",
}
```

---

### 策略3：全局单文件+版本数据（Global Versioned）

**适用**：STOCK_BASIC

**更新策略**：
```python
# 1. 检查是否需要更新（每周1次或手动触发）
if need_update():
    # 2. 下载最新版本
    df = tushare_loader.load_stock_basic()
    today = datetime.now().strftime("%Y%m%d")
    df.to_csv(f"stock_basic_{today}.csv", index=False)

    # 3. 清理旧版本（保留最近2个版本）
    cleanup_old_versions(keep=2)
```

**元数据字段**：
```python
{
    "version_date": "20251019",  # 版本日期
    "record_count": 5438,        # 股票数量
    "file_size_kb": 341.6,       # 文件大小
    "last_updated": "2025-10-19 19:43:45",
}
```

---

### 策略4：事件驱动数据（Event-based）

**适用**：INSTITUTIONAL_FLOW, SHARE_CAPITAL, ENHANCED_MONEY_FLOW

**更新策略**：
```python
# 1. 尝试下载
df = tushare_loader.pro.stk_holdertrade(
    ts_code=symbol,
    start_date=last_update_date,
    end_date=today
)

# 2. 处理结果
if df is not None and not df.empty:
    # 有新数据：追加到文件
    existing_df = pd.read_csv(f"{symbol}_institutional.csv")
    merged_df = pd.concat([existing_df, df]).drop_duplicates()
    merged_df.to_csv(f"{symbol}_institutional.csv", index=False)

    # 更新元数据
    metadata.update(record_count=len(merged_df), last_ann_date=df["ann_date"].max())
else:
    # 无新数据：标记为"无事件"
    metadata.update(downloaded=True, record_count=0)
```

**元数据字段**：
```python
{
    "symbol": "000001.SZ",
    "record_count": 214,         # 历史事件数量
    "last_ann_date": "20230915", # 最新公告日期
    "downloaded": True,          # 是否已检查
    "last_checked": "2025-10-19 19:43:45",  # 最后检查时间
}
```

---

## 四、元数据设计建议

### 通用元数据字段

所有数据类型都应包含：
```python
{
    "data_type": "STOCK",              # 数据类型枚举
    "downloaded": True,                # 是否已下载
    "last_updated": "2025-10-19 19:43:42",  # 最后更新时间
    "record_count": 59,                # 记录条数
    "file_size_kb": 5.1,              # 文件大小（用于容量规划）
}
```

### 扩展字段（根据数据类型）

**按标的分文件（Symbol-based）**：
```python
{
    "symbol": "000001.SZ",            # 标的代码
    "start_date": "2025-07-21",       # 数据起始日期
    "end_date": "2025-10-18",         # 数据结束日期
}
```

**按日期分文件（Date-based）**：
```python
{
    "date": "20250818",               # 交易日期
    "symbols_count": 5139,            # 包含的标的数量（FUND_DATA专用）
}
```

**全局单文件（Global Versioned）**：
```python
{
    "version_date": "20251019",       # 版本日期
}
```

**事件驱动（Event-based）**：
```python
{
    "last_ann_date": "20230915",      # 最新公告日期（SHARE_CAPITAL专用）
    "last_checked": "2025-10-19",     # 最后检查日期（INSTITUTIONAL_FLOW专用）
}
```

---

## 五、缺口计算逻辑设计

### 类型1：连续时间序列数据（需严格缺口检测）

**适用**：STOCK, INDEX_DAILY, STOCK_TECHNICAL, STOCK_FUNDAMENTAL

**逻辑**：
```python
def calculate_gaps_for_continuous_data(symbol, start_date, end_date):
    """计算连续时间序列数据的缺口"""
    # 1. 获取交易日历
    trading_calendar = get_trading_calendar(start_date, end_date)

    # 2. 读取元数据
    metadata = get_metadata(symbol)
    existing_dates = get_existing_dates_from_file(f"{symbol}_daily.csv")

    # 3. 计算缺口
    gaps = []
    for date in trading_calendar:
        if date not in existing_dates:
            # 检查是否停牌
            if is_suspended(symbol, date):
                continue  # 停牌不算缺口
            gaps.append(date)

    return gaps
```

---

### 类型2：按日期分文件数据（检测缺失日期）

**适用**：FUND_DATA, DRAGON_TIGER_LIST

**逻辑**：
```python
def calculate_gaps_for_date_based_data(start_date, end_date):
    """计算按日期分文件数据的缺口"""
    # 1. 获取交易日历
    trading_calendar = get_trading_calendar(start_date, end_date)

    # 2. 获取已有文件日期
    existing_files = glob.glob("fund_flow_*.csv")
    existing_dates = [extract_date(f) for f in existing_files]

    # 3. 计算缺失日期
    missing_dates = set(trading_calendar) - set(existing_dates)

    return missing_dates
```

---

### 类型3：全局单文件（检查版本新鲜度）

**适用**：STOCK_BASIC

**逻辑**：
```python
def check_global_file_freshness():
    """检查全局文件是否需要更新"""
    # 1. 获取最新版本日期
    latest_file = max(glob.glob("stock_basic_*.csv"))
    version_date = extract_date(latest_file)

    # 2. 判断是否过期（超过7天）
    days_old = (datetime.now() - version_date).days

    if days_old > 7:
        return {"need_update": True, "reason": f"版本过期{days_old}天"}
    else:
        return {"need_update": False}
```

---

### 类型4：事件驱动数据（不使用传统缺口检测）

**适用**：INSTITUTIONAL_FLOW, SHARE_CAPITAL, ENHANCED_MONEY_FLOW

**逻辑**：
```python
def check_event_based_data_update(symbol):
    """检查事件驱动数据是否有新事件"""
    # 1. 读取元数据
    metadata = get_metadata(symbol)
    last_checked = metadata.get("last_checked")

    # 2. 判断是否需要检查（超过1天）
    if last_checked and (datetime.now() - last_checked).days < 1:
        return {"need_check": False}

    # 3. 需要检查：尝试API查询
    return {"need_check": True, "reason": "定期检查新事件"}
```

---

## 六、数据质量检查建议

### 检查项1：记录数量合理性

```python
# STOCK: 3个月约59条记录（交易日数量）
# FUND_DATA: 每日约5000+条（全市场活跃股票）
# DRAGON_TIGER_LIST: 每日70-80条（上榜股票，可能为0）
```

### 检查项2：字段完整性

```python
# 检查必要字段是否存在
required_fields = {
    "STOCK": ["symbol", "date", "open", "high", "low", "close", "volume"],
    "FUND_DATA": ["ts_code", "trade_date", "net_mf_amount"],
}
```

### 检查项3：日期连续性

```python
# 检测连续时间序列数据的日期跳跃
# 排除停牌、退市情况
```

---

## 七、容量规划参考

### 3个月数据量估算

| 数据类型 | 单文件大小 | 文件数量（5000股票） | 总容量估算 |
|---------|-----------|---------------------|-----------|
| STOCK | 5KB | 5000 | 24.4 MB |
| INDEX_DAILY | 7KB | 6 | 0.04 MB |
| FUND_DATA | 730KB | 59日 | 42.0 MB |
| STOCK_TECHNICAL | 16KB | 5000 | 78.1 MB |
| DRAGON_TIGER_LIST | 15KB | 59日 | 0.9 MB |
| STOCK_FUNDAMENTAL | 8KB | 5000 | 39.1 MB |
| STOCK_BASIC | 400KB | 1 | 0.4 MB |
| SHARE_CAPITAL | 20KB (avg) | 5000 | 97.7 MB |
| **总计** | - | - | **~282 MB** |

### 3年数据量估算

| 数据类型 | 3年总容量估算 |
|---------|-------------|
| STOCK | 293 MB |
| INDEX_DAILY | 0.5 MB |
| FUND_DATA | 504 MB |
| STOCK_TECHNICAL | 937 MB |
| DRAGON_TIGER_LIST | 10 MB |
| STOCK_FUNDAMENTAL | 469 MB |
| STOCK_BASIC | 5 MB |
| SHARE_CAPITAL | 117 MB |
| **总计** | **~2.3 GB** |

**结论**：3年数据约2.3GB，存储压力不大，可以使用CSV格式，无需压缩。

---

## 八、下载优先级建议

### P0（核心数据，首次下载必需）

1. STOCK（股票日线数据）
2. STOCK_BASIC（股票基本信息）

### P1（增强数据，建议首次下载）

3. INDEX_DAILY（指数日线数据）
4. FUND_DATA（资金流数据）
5. STOCK_FUNDAMENTAL（基本面指标数据）

### P2（进阶数据，可选）

6. STOCK_TECHNICAL（技术指标数据）
7. DRAGON_TIGER_LIST（龙虎榜数据）

### P3（事件数据，按需下载）

8. SHARE_CAPITAL（股本结构数据）
9. INSTITUTIONAL_FLOW（机构资金流数据）
10. ENHANCED_MONEY_FLOW（增强资金流数据）

---

## 九、关键发现总结

1. **存储模式多样性**：不是所有数据都适合"按标的分文件"，需要根据业务特点选择存储模式

2. **缺口检测差异化**：
   - 连续时间序列：严格缺口检测（STOCK, INDEX_DAILY）
   - 按日期分文件：检测缺失日期（FUND_DATA）
   - 全局单文件：检查版本新鲜度（STOCK_BASIC）
   - 事件驱动：不使用传统缺口检测（INSTITUTIONAL_FLOW）

3. **"无数据"的正常性**：
   - DRAGON_TIGER_LIST：当日无上榜股票
   - INSTITUTIONAL_FLOW：期间无增减持事件
   - ENHANCED_MONEY_FLOW：港股休市日
   - 需要区分："数据未下载" vs "当日无数据"

4. **容量规划**：3年数据约2.3GB，存储压力小，CSV格式即可

5. **下载频率控制**：480次/分钟（96%安全率），已验证可行

---

**报告日期**: 2025-10-19
**基于数据**: 真实采样数据（10种数据类型 × 3个月）
**下一步**: 基于本报告设计存储策略和元数据方案
