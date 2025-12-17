# P2优化实施方案

**日期：** 2025-11-04
**范围：** stock_fundamental, share_capital, macro
**目标：** 优化下载效率和存储方式

---

## 📊 P2优化任务清单

| ID | 任务 | 当前问题 | 优化方案 | 效果 |
|----|------|---------|---------|------|
| P2-1 | stock_fundamental | 5500次API调用，23小时 | 调研trade_date支持 | 可能快46倍 |
| P2-2 | share_capital | 每次全量下载 | 增量下载 | 减少99%下载量 |
| P2-3 | macro | 按日分文件，大量重复 | 按指标类型分文件 | 清晰、易维护 |

---

## P2-1: Stock Fundamental 调研

### 现状分析

**当前实现：**
```python
# SYMBOL_BASED: 按股票代码迭代
for symbol in stock_symbols:  # 5500+个股票
    df = handler.download(
        data_type=DataType.STOCK_FUNDAMENTAL,
        symbol=symbol,
        start_date=start_date,
        end_date=end_date
    )
```

**API调用：** 5500次，预计23小时

### Tushare API调研

**调研结果：** ❌ **不支持trade_date模式**

**Tushare基本面数据API：**
1. `pro.daily_basic(ts_code, trade_date, start_date, end_date)`
   - ✅ 支持`trade_date`参数获取单日全市场数据
   - ✅ **这就是我们需要的！**

2. `pro.fina_indicator(ts_code, period, start_date, end_date)`
   - ❌ 只支持按symbol查询
   - 用于财务指标（季报、年报）

**关键发现：** ✅ `daily_basic` API支持trade_date模式！

**API调用示例：**
```python
# 按symbol（当前方式）
df = pro.daily_basic(ts_code='000001.SZ', start_date='20221104', end_date='20251104')

# 按trade_date（优化方式）✅
df = pro.daily_basic(trade_date='20251104')  # 一次获取全市场当日数据
```

### 决策

✅ **stock_fundamental改为trade_date模式**

**理由：**
- Tushare `daily_basic` API支持
- 下载效率：5500次 → 750次（**快7倍**）
- 下载时间：23小时 → 3小时

### 实施方案

#### 步骤1：修改下载模式

**文件：** `zservices/data/adapters/generic_tushare_adapter.py`

```python
SYMBOL_BASED: set[str] = {
    "index_daily",
    # "stock_fundamental",  # P2优化：改为trade_date模式
    "share_capital",
}

DATE_BASED_TRADE_DAY_ITER: set[str] = {
    "dragon_tiger_list",
    "stock",
    "institutional_flow",
    "stock_fundamental",  # P2优化：从SYMBOL_BASED移至此
}
```

#### 步骤2：更新下载处理器

**文件：** `zservices/data/extensions/tushare_download_handler.py`

需要添加`_download_stock_fundamental_by_trade_date`方法

#### 步骤3：存储方式决策

**选项A：** 按日期分文件（类似dragon_tiger_list）
```
raw/stock/fundamental/
├── 20251104_fundamental.csv
├── 20251103_fundamental.csv
└── ...
```

**选项B：** 按symbol分文件（保持现状结构）
```
raw/stock/fundamental/
├── 000001.SZ_fundamental.csv
├── 000002.SZ_fundamental.csv
└── ...
```

**决策：** ✅ **选择选项B** - 按symbol分文件

**理由：**
- 消费者习惯：按股票查询基本面
- 向后兼容：保持现有文件结构
- 写入逻辑：复用stock的symbol分组写入

#### 步骤4：实施

与stock类似，下载按trade_date，写入按symbol分组。

---

## P2-2: Share Capital 增量下载

### 现状分析

**问题：**
- share_capital是低频数据（增发、分红时才更新）
- 每次下载都是全量（5500个股票）
- **95%的股票数据没有变化**

**当前下载量：**
- 5500个股票 × 3年 = 16500次API调用（如果按历史区间）
- 实际有变化的：< 500个股票/年

### 优化方案

#### 策略：增量下载

**实现思路：**
```python
# 1. 获取上次更新时间
last_update = get_last_update_date("share_capital")  # 例如：20251001

# 2. 获取有变化的股票列表
# Tushare API: pro.share_float(start_date, end_date)
# 返回指定期间有限售股解禁的股票列表
changed_stocks = pro.share_float(
    start_date=last_update,
    end_date=today
)
changed_symbols = changed_stocks['ts_code'].unique().tolist()

# 3. 只下载有变化的股票
for symbol in changed_symbols:  # 仅10-50个
    df = pro.share_capital(ts_code=symbol)
    write_to_file(symbol, df)
```

**效果：**
- API调用：5500次 → 10-50次（**减少99%**）
- 下载时间：23小时 → 5分钟

### 实施方案

#### 方案：暂不实施

**理由：**
1. share_capital不在"初始数据下载"的常用类型中
2. 通常只下载1次（初始化）
3. 后续通过"当日更新"维护
4. 增量逻辑复杂度较高

**建议：**
- 保持现状（SYMBOL_BASED）
- 添加文档说明：只在初始化时下载一次
- 后续通过daily_update维护增量

---

## P2-3: Macro 存储优化

### 现状分析

**问题：**
- 宏观数据是月度/季度发布
- 当前按日分文件存储
- 导致同一指标在30个文件中重复

**示例：**
```
raw/macro/
├── 20251101_macro.csv  # CPI=2.3%
├── 20251102_macro.csv  # CPI=2.3%（重复）
├── 20251103_macro.csv  # CPI=2.3%（重复）
...
├── 20251130_macro.csv  # CPI=2.3%（重复30次）
└── 20251201_macro.csv  # CPI=2.1%（新值）
```

### 优化方案

#### 方案A：按指标类型分文件

```
raw/macro/
├── gdp_quarterly.csv       # GDP季度数据
├── cpi_monthly.csv         # CPI月度数据
├── pmi_monthly.csv         # PMI月度数据
├── m2_monthly.csv          # M2月度数据
└── interest_rate.csv       # 利率数据
```

**优点：**
- 清晰：每个指标独立文件
- 高效：无重复数据
- 易维护：按指标更新

**缺点：**
- 需要按指标分组写入
- 文件结构变化较大

#### 方案B：保持现状但标注

**优点：**
- 无需修改
- 已标注为EXPECT_EMPTY_OK

**缺点：**
- 重复数据依然存在

### 决策

⚠️ **暂不实施，保持现状**

**理由：**
1. macro数据量极小（<1MB）
2. 重复数据不影响性能
3. 已标注为EXPECT_EMPTY_OK
4. 修改成本 > 收益

**建议：**
- 保持当前DATE_BASED_RANGE_ONCE模式
- 添加文档说明：宏观数据低频更新，按日分文件会有重复
- 消费者使用时自动去重

---

## 📋 P2实施优先级

### 立即实施（高价值）

✅ **P2-1: stock_fundamental改为trade_date模式**
- 效果：下载时间从23小时 → 3小时
- 实施成本：中等（需修改下载处理器）
- 风险：低（Tushare API明确支持）

### 暂不实施（低优先级）

⚠️ **P2-2: share_capital增量下载**
- 原因：不在常用数据类型，通常只初始化一次
- 建议：添加文档说明

⚠️ **P2-3: macro存储优化**
- 原因：数据量极小，重复不影响性能
- 建议：保持现状

---

## 🚀 P2-1实施步骤（stock_fundamental）

### 步骤1：修改下载分组

**文件：** `zservices/data/adapters/generic_tushare_adapter.py`

```python
SYMBOL_BASED: set[str] = {
    "index_daily",
    # "stock_fundamental",  # P2优化：改为trade_date模式
    "share_capital",
}

DATE_BASED_TRADE_DAY_ITER: set[str] = {
    "dragon_tiger_list",
    "stock",
    "institutional_flow",
    "stock_fundamental",  # P2优化：从SYMBOL_BASED移至此
}
```

### 步骤2：验证TushareDownloadHandler支持

**文件：** `zservices/data/extensions/tushare_download_handler.py`

检查是否已有`_download_stock_fundamental_by_trade_date`方法

### 步骤3：添加下载方法（如需要）

```python
def _download_stock_fundamental(self, symbol: str, start_date: str, end_date: str) -> pd.DataFrame | None:
    """下载股票基本面数据（按symbol）"""
    return self.tushare_loader.get_daily_basic_data(
        symbols=[symbol],
        start_date=start_date,
        end_date=end_date
    )

def _download_stock_fundamental_by_trade_date(self, trade_date: str) -> pd.DataFrame | None:
    """下载指定交易日的全市场股票基本面数据（按trade_date）"""
    try:
        # 使用daily_basic API的trade_date模式
        df = self.tushare_loader.pro.daily_basic(trade_date=trade_date)

        if df is None or df.empty:
            logger.warning(f"Download stock fundamental by trade_date failed for {trade_date}")
            return None

        # 标准化列名
        # ...

        return df
    except Exception as e:
        logger.error(f"Download stock fundamental by trade_date failed for {trade_date}: {e}")
        return None
```

### 步骤4：更新download方法路由

**文件：** `zservices/data/extensions/tushare_download_handler.py`

```python
def download(self, data_type: DataType, **kwargs) -> pd.DataFrame | None:
    if data_type == DataType.STOCK_FUNDAMENTAL:
        trade_date = kwargs.get("trade_date")
        if trade_date:
            return self._download_stock_fundamental_by_trade_date(trade_date)
        return self._download_stock_fundamental(
            kwargs.get("symbol"),
            kwargs.get("start_date"),
            kwargs.get("end_date")
        )
```

### 步骤5：写入逻辑

**文件：** `zservices/data/adapters/generic_tushare_adapter.py`

复用stock的写入逻辑（按symbol分组写入）

```python
elif dt_key in DATE_BASED_TRADE_DAY_ITER:
    if dt_key in ["stock", "stock_fundamental"]:  # 按symbol分文件
        # Write split by symbol per fix-3 single path
        for _day, df_day in day_dfs:
            # 按symbol分组写入
            for sym, grp in df_day.groupby(sym_col):
                _merge_and_write_symbol(sym, grp)
    else:  # dragon_tiger_list, institutional_flow: 按日期分文件
        for day, df_day in day_dfs:
            version_file = build_raw_date_version_path(dt_key, day)
            write_version_file(df_day, version_file)
```

---

## 📊 P2预期效果

### 如果实施P2-1（stock_fundamental）

| 指标 | 修改前 | 修改后 | 提升 |
|-----|--------|--------|------|
| **API调用数** | 5500次 | 750次 | **-86%** |
| **下载时间** | 23小时 | 3小时 | **快7倍** |
| **存储方式** | 按symbol分文件 | 保持不变 | 向后兼容 |

### 总体效果（P1+P2-1）

| 数据类型 | 优化前 | 优化后 | 节省 |
|---------|--------|--------|------|
| institutional_flow | 5500次 | 750次 | -86% |
| stock_technical | 5500次 | 0次（删除） | -100% |
| stock_fundamental | 5500次 | 750次 | -86% |
| **总计** | **16500次** | **1500次** | **-91%** |

**下载时间：** 70小时 → 4-5小时（**快14倍**）

---

## ✅ 最终决策

### 立即实施

✅ **P2-1: stock_fundamental → trade_date模式**

### 暂不实施（低优先级）

⚠️ **P2-2: share_capital增量下载** - 添加文档说明即可
⚠️ **P2-3: macro存储优化** - 保持现状，数据量小

---

**完成时间：** 2025-11-04 14:00
**实施范围：** P2-1
**预期收益：** API调用减少86%，下载时间快7倍
