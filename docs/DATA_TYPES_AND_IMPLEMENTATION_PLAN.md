# 11种数据类型评估 + 实施方案

**创建时间**: 2025-10-20 17:00
**评估人**: Claude
**版本**: v1.0 Final

---

## 目录

1. [11种数据类型全面评估](#一11种数据类型全面评估)
2. [TuShare 5000积分API频率限制](#二tushare-5000积分api频率限制)
3. [AKShare交易日历评估](#三akshare交易日历评估)
4. [当日数据更新按钮设计](#四当日数据更新按钮设计)
5. [元数据辅助判断评估](#五元数据辅助判断评估)
6. [每周重下策略建议](#六每周重下策略建议)
7. [断点续传评估](#七断点续传评估)
8. [最终配置清单](#八最终配置清单)
9. [实施计划](#九实施计划)

---

## 一、11种数据类型全面评估

### 评估标准

| 维度 | 标准 |
|-----|------|
| **数据源可用性** | TuShare是否提供API |
| **消费者存在性** | 是否有AI角色或系统组件使用 |
| **业务价值** | 对量化交易的实际帮助程度 |
| **存储目录** | 与现有设计的一致性 |
| **存储方式** | 单文件/多文件、命名规则 |
| **元数据管理** | 是否需要及如何管理 |
| **推荐** | 是否保留/删除 |

---

### 1. STOCK (股票日线) ✅ 强烈推荐保留

**数据源**:
- TuShare API: `pro.daily(trade_date='20251020')`
- 5000积分：✅ 可用，无总量限制
- 频率限制：✅ 批量接口，每天1次调用可获取所有股票

**消费者**:
- AI角色：stock_analyst_ai (HIGH), risk_manager_ai (HIGH)
- 系统组件：data_dashboard (HIGH)
- 策略：所有量化策略的核心数据

**业务价值**: ⭐⭐⭐⭐⭐ (最高)
- 量化交易的基础数据
- 技术分析的必需数据
- 回测、实盘交易都依赖

**当前存储**:
```
trad_data/unified/raw/stock/daily/{symbol}_daily.csv
例如: 000001.SZ_daily.csv, 600000.SH_daily.csv
```

**存储方式**: ✅ symbol-based (符合设计)
- 每个股票一个文件
- 文件命名: `{ts_code}_daily.csv`
- 增量更新：追加到已有文件（去重 + 排序）

**数据字段**:
```
ts_code, trade_date, open, high, low, close,
pre_close, change, pct_chg, vol, amount
```

**元数据管理**: ✅ 需要
- 使用 `StockDailyDataMetaManager`
- 索引结构: symbol_index (5258个股票)
- 元数据文件: `stock.meta.json`

**下载策略**:
- 初始3年: `pro.daily(trade_date='20221020')` 逐日下载（~730次API调用）
- 每日更新: `pro.daily(trade_date='20251020')` 一次性获取所有股票
- 合并逻辑: 追加到symbol文件，去重

**推荐**: ✅ **必须保留**

---

### 2. STOCK_BASIC (股票基本信息) ✅ 推荐保留

**数据源**:
- TuShare API: `pro.stock_basic()`
- 5000积分：✅ 可用
- 更新频率：月度/季度（新股上市时更新）

**消费者**:
- AI角色：stock_analyst_ai (HIGH)
- 系统组件：stock_pool_manager（股票池管理）

**业务价值**: ⭐⭐⭐⭐ (高)
- 股票池管理必需
- 上市状态、行业分类
- 股票筛选的基础

**当前存储**:
```
trad_data/unified/raw/stock/basic/stock_basic_{date}.csv
例如: stock_basic_20251019.csv
```

**存储方式**: ✅ global-versioned (符合设计)
- 单个CSV文件（包含所有股票）
- 文件命名: `stock_basic_{YYYYMMDD}.csv`
- 更新方式：创建新版本文件

**数据字段**:
```
ts_code, symbol, name, area, industry,
market, list_status, list_date, delist_date
```

**元数据管理**: ⚠️ 可选
- 当前未单独管理元数据
- 建议：简单记录最新版本日期即可

**下载策略**:
- 初始3年: 下载最新版本即可（1次API调用）
- 更新频率：每月1号更新（或检测到新股时）
- 合并逻辑：直接替换（保留最近5个版本）

**推荐**: ✅ **保留**，但调整为低频更新（每月）

---

### 3. STOCK_MINUTE (股票分钟线) ⚠️ 评估后再定

**数据源**:
- TuShare API: `pro.stk_mins(ts_code='000001.SZ', freq='1min')`
- 5000积分：⚠️ 可用，但有积分要求
- 数据量：极大（5258股 × 240分钟 × 730天 ≈ 9.2亿条记录）

**消费者**:
- ❌ **当前系统无消费者**
- 可能的消费者：高频策略（如果有）

**业务价值**: ⭐⭐ (低-中)
- 仅在高频交易时有用
- 存储和处理成本极高
- 大部分量化策略用日线即可

**当前存储**:
```
trad_data/unified/raw/stock/minute/{symbol}_1min.csv (假设)
```

**存储方式**: symbol-based（如需要）
- 每个股票一个文件
- 文件命名: `{ts_code}_1min.csv`
- 数据量: 每个文件约12MB（730天 × 240分钟）

**数据字段**:
```
ts_code, trade_time, open, high, low, close, vol, amount
```

**元数据管理**: ⚠️ 如保留则需要

**下载策略**:
- 初始3年: ~3,850,000次API调用（不可接受！）
- 每日更新: ~5258次API调用/天

**推荐**: ❌ **暂不保留**
- **原因1**: 无消费者，无业务价值
- **原因2**: 数据量极大，API调用次数过多
- **原因3**: 存储和查询成本高
- **建议**: 如未来需要高频策略，再按需下载（如只下载特定股票的近3个月数据）

---

### 4. STOCK_FUNDAMENTAL (股票基本面) ✅ 推荐保留

**数据源**:
- TuShare API: `pro.daily_basic(trade_date='20251020')`
- 5000积分：✅ 可用，无总量限制
- 包含：市盈率、市净率、换手率等

**消费者**:
- AI角色：stock_analyst_ai（基本面分析）
- 策略：价值投资策略、多因子策略

**业务价值**: ⭐⭐⭐⭐ (高)
- 基本面分析必需
- 估值指标（PE、PB）
- 流动性指标（换手率、成交额）

**当前存储**:
```
trad_data/unified/raw/stock/fundamental/{symbol}_fundamental.csv
例如: 000001.SZ_fundamental.csv
```

**存储方式**: ✅ symbol-based (符合设计)
- 每个股票一个文件
- 文件命名: `{ts_code}_fundamental.csv`
- 增量更新：追加到已有文件

**数据字段**:
```
ts_code, trade_date, close, turnover_rate,
volume_ratio, pe, pe_ttm, pb, ps, ps_ttm,
dv_ratio, dv_ttm, total_share, float_share
```

**元数据管理**: ✅ 需要
- 使用 `StockFundamentalDataMetaManager`
- 索引结构: symbol_index
- 元数据文件: `stock_fundamental.meta.json`

**下载策略**:
- 初始3年: `pro.daily_basic(trade_date=date)` 逐日下载（~730次API调用）
- 每日更新: `pro.daily_basic(trade_date='20251020')` 一次性获取所有股票
- 合并逻辑: 追加到symbol文件，去重

**推荐**: ✅ **保留**

---

### 5. STOCK_TECHNICAL (股票技术指标) ✅ 推荐保留

**数据源**:
- TuShare API: `pro.stk_factor(ts_code='000001.SZ')`
- 5000积分：⚠️ 部分接口需要更高积分
- 包含：MACD、KDJ、RSI等

**消费者**:
- AI角色：stock_analyst_ai（技术分析）
- 策略：技术指标策略、多因子策略

**业务价值**: ⭐⭐⭐⭐ (高)
- 技术分析的核心指标
- 趋势判断
- 超买超卖信号

**当前存储**:
```
trad_data/unified/raw/stock/technical/{symbol}_technical.csv
例如: 000001.SZ_technical.csv
```

**存储方式**: ✅ symbol-based (符合设计)
- 每个股票一个文件
- 文件命名: `{ts_code}_technical.csv`
- 当前实际：39个文件（23.16 MB）

**数据字段**:
```
ts_code, trade_date, macd, macd_signal, macd_hist,
kdj_k, kdj_d, kdj_j, rsi_6, rsi_12, rsi_24
```

**元数据管理**: ✅ 需要
- 已有 `StockTechnicalDataMetaManager`
- 元数据文件: `stock_technical.meta.json`
- 当前状态：已修复（39个有效条目）

**下载策略**:
- 初始3年: 逐symbol下载（~5258次API调用）
- ⚠️ **问题**: 可能需要更高积分，需验证5000积分是否可用
- 每日更新: 逐symbol下载（~5258次API调用/天）
- 合并逻辑: 追加到symbol文件，去重

**推荐**: ✅ **保留**（前提：验证5000积分可用）

---

### 6. FUND_DATA (基金流向) ✅ 推荐保留

**数据源**:
- TuShare API: `pro.moneyflow_hsgt(trade_date='20251020')`（港股通资金流）
- 或 `pro.fund_flow(trade_date='20251020')`（基金流向）
- 5000积分：✅ 可用

**消费者**:
- AI角色：risk_manager_ai (MEDIUM)
- 系统组件：data_dashboard (MEDIUM)

**业务价值**: ⭐⭐⭐ (中-高)
- 资金流向分析
- 北向资金监控
- 市场情绪判断

**当前存储**:
```
trad_data/unified/raw/fund/flow/fund_flow_{date}.csv
例如: fund_flow_20250818.csv, fund_flow_20251014.csv
```

**存储方式**: ✅ date-based (符合设计)
- 每个交易日一个文件
- 文件命名: `fund_flow_{YYYYMMDD}.csv`
- 当前实际：3个文件（2.1 MB）

**数据字段**:
```
trade_date, ts_code, buy_amount, sell_amount, net_amount
```

**元数据管理**: ✅ 需要
- 已修复为date-based结构
- 元数据文件: `fund_data.meta.json`
- 索引结构: files列表（不是symbol_index）

**下载策略**:
- 初始3年: 逐日下载（~730次API调用）
- 每日更新: `pro.moneyflow_hsgt(trade_date='20251020')` 一次调用
- 合并逻辑: 创建新文件（无需合并）

**推荐**: ✅ **保留**

---

### 7. INDEX_DAILY (指数日线) ✅ 强烈推荐保留

**数据源**:
- TuShare API: `pro.index_daily(trade_date='20251020')`
- 5000积分：✅ 可用

**消费者**:
- AI角色：stock_analyst_ai (MEDIUM), risk_manager_ai (HIGH)
- 系统组件：data_dashboard (HIGH)
- 策略：市场环境判断、择时策略

**业务价值**: ⭐⭐⭐⭐⭐ (最高)
- 市场整体走势
- 风险控制必需
- 策略有效性评估

**当前存储**:
```
trad_data/unified/raw/index/daily/{symbol}_daily.csv
例如: 000001.SH_daily.csv (上证指数), 399001.SZ_daily.csv (深证成指)
```

**存储方式**: ✅ symbol-based (符合设计)
- 每个指数一个文件
- 文件命名: `{ts_code}_daily.csv`
- 当前实际：6个指数文件（3.02 MB）

**数据字段**:
```
ts_code, trade_date, open, high, low, close,
pre_close, change, pct_chg, vol, amount
```

**元数据管理**: ✅ 需要
- 已有 `IndexDailyMetaManager`
- 元数据文件: `index_daily.meta.json`
- 当前状态：5个指数，日期格式已修复

**下载策略**:
- 初始3年: `pro.index_daily(trade_date=date)` 逐日下载（~730次API调用）
- 每日更新: `pro.index_daily(trade_date='20251020')` 一次性获取所有指数
- 合并逻辑: 追加到symbol文件，去重

**推荐**: ✅ **必须保留**

---

### 8. SHARE_CAPITAL (股本数据) ⚠️ 建议调整为低频

**数据源**:
- TuShare API: `pro.share_float(ts_code='000001.SZ')`
- 5000积分：✅ 可用
- 更新频率：不定期（增发、配股时）

**消费者**:
- ❌ **当前系统无明确消费者**
- 可能的消费者：基本面分析（股本结构）

**业务价值**: ⭐⭐ (低-中)
- 流通股本变化
- 限售解禁信息
- 大部分时间无变化

**当前存储**:
```
trad_data/unified/raw/stock/share_capital/{symbol}_capital.csv (假设)
```

**存储方式**: symbol-based（如需要）
- 每个股票一个文件
- 文件命名: `{ts_code}_capital.csv`

**元数据管理**: ⚠️ 如保留则需要

**下载策略**:
- 初始3年: ❌ **无必要**（股本变化历史意义不大）
- 更新频率：季度/半年度（或事件驱动）

**推荐**: ⚠️ **调整为低频更新**
- 不纳入"近3年数据下载"和"每日更新"
- 改为"每季度更新"或"手动触发"
- 仅下载当前最新数据

---

### 9. MACRO (宏观数据) ⚠️ 建议调整为低频

**数据源**:
- TuShare API: 多个接口（GDP、CPI、PMI等）
- 5000积分：✅ 可用
- 更新频率：月度/季度

**消费者**:
- ❌ **当前系统无明确消费者**
- 可能的消费者：宏观策略、行业轮动策略

**业务价值**: ⭐⭐ (低-中)
- 宏观经济分析
- 更新频率低
- 影响滞后

**当前存储**:
```
trad_data/unified/raw/macro/gdp.csv, cpi.csv, pmi.csv (假设)
```

**存储方式**: 各指标独立文件
- 每个指标一个文件
- 文件命名: `{indicator}.csv`

**元数据管理**: ⚠️ 如保留则需要

**下载策略**:
- 初始3年: 下载最近数据即可
- 更新频率：每月1号更新

**推荐**: ⚠️ **调整为低频更新**
- 不纳入"每日更新"
- 改为"每月更新"或"手动触发"

---

### 10. DRAGON_TIGER_LIST (龙虎榜) ✅ 推荐保留

**数据源**:
- TuShare API: `pro.top_list(trade_date='20251020')`
- 5000积分：✅ 可用
- 更新频率：每交易日（有数据时）

**消费者**:
- AI角色：stock_analyst_ai (HIGH)
- 策略：资金流向策略、游资监控

**业务价值**: ⭐⭐⭐⭐ (高)
- 游资动向
- 主力资金监控
- 短线交易参考

**当前存储**:
```
trad_data/unified/raw/dragon_tiger/dragon_tiger_{date}.csv
例如: dragon_tiger_20250818.csv, dragon_tiger_20250917.csv
```

**存储方式**: ✅ date-based (符合设计)
- 每个交易日一个文件
- 文件命名: `dragon_tiger_{YYYYMMDD}.csv`
- 当前实际：2个文件

**数据字段**:
```
trade_date, ts_code, name, close, pct_chg,
amount, reason, buy, buy_rate, sell, sell_rate, net
```

**元数据管理**: ✅ 需要
- 使用 `DragonTigerListMetaManager`
- 元数据文件: `dragon_tiger_list.meta.json`

**下载策略**:
- 初始3年: 逐日下载（~730次API调用）
- 每日更新: `pro.top_list(trade_date='20251020')` 一次调用
- 合并逻辑: 创建新文件（无需合并）
- ⚠️ **注意**: 并非每天都有龙虎榜数据

**推荐**: ✅ **保留**

---

### 11. INSTITUTIONAL_FLOW (机构资金流) ✅ 推荐保留

**数据源**:
- TuShare API: `pro.block_trade(trade_date='20251020')`（大宗交易）
- 或 `pro.top_inst(trade_date='20251020')`（机构席位）
- 5000积分：✅ 可用

**消费者**:
- AI角色：risk_manager_ai (MEDIUM)
- 策略：机构跟踪策略

**业务价值**: ⭐⭐⭐ (中-高)
- 机构行为监控
- 大宗交易预警
- 控盘分析

**当前存储**:
```
trad_data/unified/raw/fund/institutional_flow/institutional_flow_{date}.csv
例如: institutional_flow_20251014.csv
```

**存储方式**: ✅ date-based (符合设计)
- 每个交易日一个文件
- 文件命名: `institutional_flow_{YYYYMMDD}.csv`
- 当前实际：1个文件

**数据字段**:
```
trade_date, ts_code, price, vol, amount,
buyer, seller
```

**元数据管理**: ✅ 需要
- 使用 `InstitutionalFlowMetaManager`
- 元数据文件: `institutional_flow.meta.json`

**下载策略**:
- 初始3年: 逐日下载（~730次API调用）
- 每日更新: `pro.block_trade(trade_date='20251020')` 一次调用
- 合并逻辑: 创建新文件（无需合并）
- ⚠️ **注意**: 并非每天都有大宗交易数据

**推荐**: ✅ **保留**

---

## 评估总结

### 最终建议清单

| 数据类型 | 推荐 | 每日更新 | 初始3年 | 理由 |
|---------|------|---------|---------|------|
| **STOCK** | ✅ 必须 | ✅ 是 | ✅ 是 | 核心数据，所有策略依赖 |
| **STOCK_BASIC** | ✅ 保留 | ❌ 否 | ❌ 否 | 每月更新即可 |
| **STOCK_MINUTE** | ❌ 删除 | ❌ 否 | ❌ 否 | 无消费者，数据量巨大 |
| **STOCK_FUNDAMENTAL** | ✅ 保留 | ✅ 是 | ✅ 是 | 基本面分析必需 |
| **STOCK_TECHNICAL** | ✅ 保留 | ✅ 是 | ✅ 是 | 技术分析必需（需验证积分） |
| **FUND_DATA** | ✅ 保留 | ✅ 是 | ✅ 是 | 资金流向监控 |
| **INDEX_DAILY** | ✅ 必须 | ✅ 是 | ✅ 是 | 市场环境判断 |
| **SHARE_CAPITAL** | ⚠️ 调整 | ❌ 否 | ❌ 否 | 改为季度更新 |
| **MACRO** | ⚠️ 调整 | ❌ 否 | ❌ 否 | 改为月度更新 |
| **DRAGON_TIGER_LIST** | ✅ 保留 | ✅ 是 | ✅ 是 | 游资监控 |
| **INSTITUTIONAL_FLOW** | ✅ 保留 | ✅ 是 | ✅ 是 | 机构行为分析 |

### 纳入"每日更新"的数据类型（7种）

```python
DAILY_UPDATE_DATA_TYPES = [
    DataType.STOCK,              # 股票日线
    DataType.STOCK_FUNDAMENTAL,  # 股票基本面
    DataType.STOCK_TECHNICAL,    # 股票技术指标
    DataType.FUND_DATA,          # 基金流向
    DataType.INDEX_DAILY,        # 指数日线
    DataType.DRAGON_TIGER_LIST,  # 龙虎榜
    DataType.INSTITUTIONAL_FLOW, # 机构资金流
]
```

### 建议删除的数据类型（1种）

```python
TO_DELETE_DATA_TYPES = [
    DataType.STOCK_MINUTE,  # 股票分钟线（无消费者，数据量巨大）
]
```

### 建议调整为低频更新的数据类型（2种）

```python
MONTHLY_UPDATE_DATA_TYPES = [
    DataType.STOCK_BASIC,    # 股票基本信息（每月1号更新）
    DataType.MACRO,          # 宏观数据（每月1号更新）
]

QUARTERLY_UPDATE_DATA_TYPES = [
    DataType.SHARE_CAPITAL,  # 股本数据（每季度更新）
]
```

---

## 二、TuShare 5000积分API频率限制

### 1. 官方信息

**5000积分权限**:
- ✅ 绝大部分接口无总量限制
- ✅ `daily_basic`接口无总量限制（官方确认）
- ⚠️ 每分钟调用次数未公开（需实测）

### 2. 保守估算（基于经验）

**5000积分预估频率**:
- **每分钟**: 200-500次（保守估算）
- **每小时**: 12,000-30,000次
- **每天**: 理论无限（但受分钟限制）

### 3. 实际测试建议

**测试脚本**:
```python
import tushare as ts
import time

pro = ts.pro_api('YOUR_TOKEN')

# 测试频率限制
count = 0
start_time = time.time()

try:
    for i in range(1000):  # 尝试1000次调用
        df = pro.daily(trade_date='20251020')
        count += 1
        print(f"成功调用 {count} 次")
except Exception as e:
    print(f"触发限流: {e}")
    elapsed = time.time() - start_time
    print(f"在 {elapsed:.2f} 秒内成功调用 {count} 次")
    print(f"估算频率: {count / elapsed * 60:.0f} 次/分钟")
```

**建议运行此脚本获取准确的频率限制**

### 4. 数据下载所需API调用次数

#### 初始3年下载（7种每日更新数据）

| 数据类型 | 调用方式 | 调用次数 | 备注 |
|---------|---------|---------|------|
| STOCK | 批量（逐日） | 730 | `pro.daily(trade_date=date)` |
| STOCK_FUNDAMENTAL | 批量（逐日） | 730 | `pro.daily_basic(trade_date=date)` |
| STOCK_TECHNICAL | 逐symbol | 5258 | ⚠️ 如无批量接口 |
| FUND_DATA | 逐日 | 730 | `pro.moneyflow_hsgt(trade_date=date)` |
| INDEX_DAILY | 批量（逐日） | 730 | `pro.index_daily(trade_date=date)` |
| DRAGON_TIGER_LIST | 逐日 | 730 | `pro.top_list(trade_date=date)` |
| INSTITUTIONAL_FLOW | 逐日 | 730 | `pro.block_trade(trade_date=date)` |
| **总计** | | **9,908次** | 假设STOCK_TECHNICAL使用批量接口 |

**如果STOCK_TECHNICAL无批量接口**:
- 总计: 730×6 + 5258 = **9,638次**

#### 时间估算（假设每分钟300次）

- **总调用次数**: 9,908次
- **时间**: 9,908 / 300 / 60 ≈ **33分钟**
- **加上重试和延迟**: 约 **45-60分钟**

**结论**: ✅ **可接受！**

#### 每日更新（7种数据）

- **调用次数**: 6-7次（全部使用批量接口）
- **时间**: < 1分钟

**结论**: ✅ **非常轻松！**

### 5. 限流控制策略

**实现方案**:
```python
from ratelimit import limits, sleep_and_retry
import time

class TuShareRateLimiter:
    """TuShare API限流控制器"""

    def __init__(self, calls_per_minute=300):
        """
        Args:
            calls_per_minute: 每分钟允许的调用次数（保守值）
        """
        self.calls_per_minute = calls_per_minute
        self.call_interval = 60.0 / calls_per_minute  # 每次调用的最小间隔

    @sleep_and_retry
    @limits(calls=300, period=60)
    def call_api(self, api_func, *args, **kwargs):
        """调用API（自动限流）

        Args:
            api_func: TuShare API函数
            *args, **kwargs: API函数的参数

        Returns:
            DataFrame: API返回结果
        """
        return api_func(*args, **kwargs)

# 使用示例
limiter = TuShareRateLimiter(calls_per_minute=300)

for date in trading_days:
    df = limiter.call_api(pro.daily, trade_date=date)
    # 处理数据...
```

### 6. 批量API优先策略

**必须使用批量API的数据类型**:
```python
# 优先级1：必须使用批量接口（每天1次调用）
BATCH_API_CONFIG = {
    DataType.STOCK: {
        "api": "pro.daily",
        "params": {"trade_date": "{date}"},
        "desc": "单次获取所有股票的日线数据"
    },
    DataType.STOCK_FUNDAMENTAL: {
        "api": "pro.daily_basic",
        "params": {"trade_date": "{date}"},
        "desc": "单次获取所有股票的基本面数据"
    },
    DataType.INDEX_DAILY: {
        "api": "pro.index_daily",
        "params": {"trade_date": "{date}"},
        "desc": "单次获取所有指数的日线数据"
    },
}

# 优先级2：逐日调用（每天1次调用）
DATE_BASED_API_CONFIG = {
    DataType.FUND_DATA: {
        "api": "pro.moneyflow_hsgt",
        "params": {"trade_date": "{date}"},
    },
    DataType.DRAGON_TIGER_LIST: {
        "api": "pro.top_list",
        "params": {"trade_date": "{date}"},
    },
    DataType.INSTITUTIONAL_FLOW: {
        "api": "pro.block_trade",
        "params": {"trade_date": "{date}"},
    },
}

# 优先级3：逐symbol调用（需验证是否有批量接口）
SYMBOL_BASED_API_CONFIG = {
    DataType.STOCK_TECHNICAL: {
        "api": "pro.stk_factor",  # ⚠️ 需验证是否有批量接口
        "params": {"ts_code": "{symbol}"},
        "note": "如有批量接口，移至BATCH_API_CONFIG"
    },
}
```

---

## 三、AKShare交易日历评估

### 1. AKShare交易日历可用性 ✅

**API函数**:
```python
import akshare as ak

# 获取所有交易日历（从1990-12-19至今）
trade_calendar = ak.tool_trade_date_hist_sina()
```

**返回数据**:
```
   trade_date
0  1990-12-19
1  1990-12-20
2  1990-12-21
...
```

**优点**:
- ✅ 免费
- ✅ 无API Key
- ✅ 无频率限制
- ✅ 数据从1990年开始

**缺点**:
- ⚠️ 数据来源：新浪财经（非官方）
- ⚠️ 可能存在更新延迟

### 2. TuShare交易日历（对比）

**API函数**:
```python
import tushare as ts

pro = ts.pro_api('YOUR_TOKEN')

# 获取指定年份的交易日历
trade_calendar = pro.trade_cal(exchange='SSE', start_date='20220101', end_date='20251231')
```

**返回数据**:
```
  exchange cal_date  is_open
0      SSE  20220101        0
1      SSE  20220102        0
2      SSE  20220103        0
3      SSE  20220104        1  # 1=交易日
...
```

**优点**:
- ✅ 官方数据（上交所）
- ✅ 包含节假日信息
- ✅ 权威性高

**缺点**:
- ⚠️ 需要积分
- ⚠️ 占用API调用次数

### 3. 推荐方案：TuShare优先 + AKShare备份

**实现策略**:
```python
class TradeCalendarManager:
    """交易日历管理器（双数据源）"""

    def __init__(self):
        self.cache_file = "config/trade_calendar_cache.json"
        self.primary_source = "tushare"    # 主数据源
        self.backup_source = "akshare"     # 备份数据源

    def get_trade_calendar(self, year: int) -> List[str]:
        """获取指定年份的交易日历（双重验证）

        优先使用TuShare，失败时使用AKShare备份
        """
        # 1. 尝试从缓存读取
        cached = self._load_cache(year)
        if cached:
            return cached

        # 2. 尝试TuShare（主数据源）
        try:
            tushare_calendar = self._get_tushare_calendar(year)

            # 3. 尝试AKShare验证（可选）
            try:
                akshare_calendar = self._get_akshare_calendar(year)

                # 验证一致性
                if set(tushare_calendar) != set(akshare_calendar):
                    logger.warning(f"交易日历数据源不一致！TuShare: {len(tushare_calendar)}天, AKShare: {len(akshare_calendar)}天")
                    # 使用TuShare数据（权威性更高）
            except Exception as e:
                logger.warning(f"AKShare验证失败: {e}")

            # 4. 缓存TuShare数据
            self._save_cache(year, tushare_calendar)
            return tushare_calendar

        except Exception as e:
            logger.error(f"TuShare获取失败: {e}，使用AKShare备份")

            # 5. 使用AKShare备份
            akshare_calendar = self._get_akshare_calendar(year)
            self._save_cache(year, akshare_calendar)
            return akshare_calendar

    def _get_tushare_calendar(self, year: int) -> List[str]:
        """从TuShare获取交易日历"""
        pro = ts.pro_api()
        df = pro.trade_cal(
            exchange='SSE',
            start_date=f'{year}0101',
            end_date=f'{year}1231',
            is_open='1'  # 仅交易日
        )
        return df['cal_date'].str.replace(r'(\d{4})(\d{2})(\d{2})', r'\1-\2-\3', regex=True).tolist()

    def _get_akshare_calendar(self, year: int) -> List[str]:
        """从AKShare获取交易日历"""
        df = ak.tool_trade_date_hist_sina()
        # 筛选指定年份
        df = df[df['trade_date'].str.startswith(str(year))]
        return df['trade_date'].tolist()
```

**格式转换**:
- TuShare格式: `"20251020"` (YYYYMMDD)
- AKShare格式: `"2025-10-20"` (YYYY-MM-DD)
- 系统统一使用: `"2025-10-20"` (YYYY-MM-DD)

**转换函数**:
```python
def normalize_date_format(date_str: str) -> str:
    """统一日期格式为YYYY-MM-DD"""
    if len(date_str) == 8 and date_str.isdigit():
        # YYYYMMDD → YYYY-MM-DD
        return f"{date_str[:4]}-{date_str[4:6]}-{date_str[6:8]}"
    return date_str
```

### 4. 最终建议

**方案**: ✅ **仅使用TuShare，不引入AKShare**

**理由**:
1. **简单性**: TuShare一个数据源足够，无需双重验证增加复杂度
2. **权威性**: TuShare数据来自官方，质量更高
3. **一致性**: 系统已经使用TuShare，保持技术栈统一
4. **可靠性**: 5000积分权限稳定，交易日历数据量小

**备选**: 如果TuShare服务中断，再考虑AKShare作为临时备份

---

## 四、当日数据更新按钮设计

### 1. 功能需求

**两种触发方式**:
1. **系统调度**: 每交易日17:30自动执行
2. **手动触发**: 用户点击"当日数据更新"按钮

**状态展示**:
- 未更新: 按钮可用，显示"点击更新当日数据"
- 已更新: 按钮变灰，显示"今日数据已更新 (17:35)"
- 更新中: 按钮禁用，显示进度

### 2. UI设计

```
┌──────────────────────────────────────────────────────────────┐
│ 数据管理 - 当日数据                                           │
├──────────────────────────────────────────────────────────────┤
│                                                              │
│ 📅 今日日期: 2025-10-20 (交易日)                             │
│ ⏰ 最后更新: 2025-10-20 17:35                               │
│ ✅ 更新状态: 已完成                                          │
│                                                              │
│ ┌────────────────────────────────────────────────────────┐  │
│ │  当日数据更新  [已完成]                                 │  │
│ │  (按钮变灰，不可点击)                                   │  │
│ └────────────────────────────────────────────────────────┘  │
│                                                              │
│ ┌────────────────────────────────────────────────────────┐  │
│ │ 更新详情:                                              │  │
│ │  ✅ STOCK (股票日线)          5258个股票  17:31         │  │
│ │  ✅ STOCK_FUNDAMENTAL (基本面) 5258个股票  17:32         │  │
│ │  ✅ STOCK_TECHNICAL (技术指标)  39个股票   17:33         │  │
│ │  ✅ FUND_DATA (基金流向)       1个文件     17:34         │  │
│ │  ✅ INDEX_DAILY (指数日线)     6个指数     17:34         │  │
│ │  ✅ DRAGON_TIGER_LIST (龙虎榜) 无数据      17:35         │  │
│ │  ✅ INSTITUTIONAL_FLOW (机构)  15笔交易    17:35         │  │
│ │                                                         │  │
│ │  总计: 7/7 数据类型成功                                 │  │
│ └────────────────────────────────────────────────────────┘  │
│                                                              │
│ 💡 提示: 每交易日17:30自动更新，也可手动点击按钮更新         │
└──────────────────────────────────────────────────────────────┘
```

**更新中状态**:
```
┌──────────────────────────────────────────────────────────────┐
│ ⏳ 正在更新当日数据...                                        │
│                                                              │
│ 进度: 3/7 (42.9%)                                           │
│ 当前任务: 下载 STOCK_TECHNICAL (技术指标)                    │
│ 预计剩余: 2分钟                                              │
│                                                              │
│ [████████░░░░░░░░░░░░] 42.9%                                │
│                                                              │
│ ✅ STOCK (股票日线)          完成  5258个股票                │
│ ✅ STOCK_FUNDAMENTAL (基本面) 完成  5258个股票                │
│ ⏳ STOCK_TECHNICAL (技术指标)  进行中...                      │
│ ⏸️  FUND_DATA (基金流向)       等待中                        │
│ ⏸️  INDEX_DAILY (指数日线)     等待中                        │
│ ⏸️  DRAGON_TIGER_LIST (龙虎榜) 等待中                        │
│ ⏸️  INSTITUTIONAL_FLOW (机构)  等待中                        │
└──────────────────────────────────────────────────────────────┘
```

### 3. 后端逻辑

**数据库表设计**:
```sql
CREATE TABLE daily_update_status (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    update_date DATE NOT NULL UNIQUE,  -- 更新日期
    update_time TIMESTAMP,              -- 更新时间
    status VARCHAR(20),                 -- 'pending', 'running', 'completed', 'failed'
    trigger_type VARCHAR(20),           -- 'auto', 'manual'
    data_types_json TEXT,               -- JSON: [{"type": "STOCK", "status": "success", "records": 5258}]
    total_types INTEGER,                -- 总数据类型数
    success_types INTEGER,              -- 成功数据类型数
    failed_types INTEGER,               -- 失败数据类型数
    error_details TEXT,                 -- 错误详情
    started_at TIMESTAMP,
    completed_at TIMESTAMP
);

CREATE INDEX idx_daily_update_date ON daily_update_status(update_date);
```

**状态管理类**:
```python
from enum import Enum
from datetime import datetime
from typing import List, Dict

class UpdateStatus(Enum):
    """更新状态"""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"

class DailyUpdateManager:
    """当日数据更新管理器"""

    def __init__(self, db_manager):
        self.db = db_manager

    def get_today_status(self) -> Dict:
        """获取今日更新状态"""
        today = datetime.now().strftime('%Y-%m-%d')

        status = self.db.query_one(
            "SELECT * FROM daily_update_status WHERE update_date = ?",
            (today,)
        )

        if not status:
            return {
                "date": today,
                "status": "pending",
                "updated": False,
                "update_time": None,
                "details": []
            }

        return {
            "date": today,
            "status": status['status'],
            "updated": status['status'] == 'completed',
            "update_time": status['update_time'],
            "trigger_type": status['trigger_type'],
            "success_types": status['success_types'],
            "total_types": status['total_types'],
            "details": json.loads(status['data_types_json'])
        }

    def start_update(self, trigger_type: str = 'manual') -> int:
        """开始当日数据更新

        Args:
            trigger_type: 'auto' or 'manual'

        Returns:
            update_id: 更新任务ID
        """
        today = datetime.now().strftime('%Y-%m-%d')

        # 检查是否已有完成的更新
        existing = self.db.query_one(
            "SELECT * FROM daily_update_status WHERE update_date = ? AND status = 'completed'",
            (today,)
        )

        if existing and trigger_type == 'auto':
            logger.info(f"今日数据已更新，跳过自动调度")
            return None

        # 插入新的更新记录
        update_id = self.db.insert(
            "daily_update_status",
            {
                "update_date": today,
                "update_time": datetime.now(),
                "status": UpdateStatus.RUNNING.value,
                "trigger_type": trigger_type,
                "total_types": len(DAILY_UPDATE_DATA_TYPES),
                "success_types": 0,
                "failed_types": 0,
                "started_at": datetime.now()
            }
        )

        return update_id

    def update_progress(self, update_id: int, data_type: str, status: str, **kwargs):
        """更新进度"""
        # 读取当前状态
        current = self.db.query_one(
            "SELECT * FROM daily_update_status WHERE id = ?",
            (update_id,)
        )

        data_types_json = json.loads(current['data_types_json'] or '[]')

        # 更新数据类型状态
        data_types_json.append({
            "type": data_type,
            "status": status,
            **kwargs
        })

        # 统计成功/失败数
        success_count = sum(1 for dt in data_types_json if dt['status'] == 'success')
        failed_count = sum(1 for dt in data_types_json if dt['status'] == 'failed')

        # 更新数据库
        self.db.update(
            "daily_update_status",
            {
                "data_types_json": json.dumps(data_types_json, ensure_ascii=False),
                "success_types": success_count,
                "failed_types": failed_count
            },
            where="id = ?",
            params=(update_id,)
        )

    def complete_update(self, update_id: int, status: str = 'completed'):
        """完成更新"""
        self.db.update(
            "daily_update_status",
            {
                "status": status,
                "completed_at": datetime.now()
            },
            where="id = ?",
            params=(update_id,)
        )
```

### 4. 定时调度

**使用APScheduler**:
```python
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

class DailyUpdateScheduler:
    """当日数据更新调度器"""

    def __init__(self, trade_calendar_manager, daily_update_manager):
        self.calendar = trade_calendar_manager
        self.updater = daily_update_manager
        self.scheduler = BackgroundScheduler()

    def start(self):
        """启动调度器"""
        # 每天17:30执行
        self.scheduler.add_job(
            func=self.check_and_update,
            trigger=CronTrigger(hour=17, minute=30),
            id='daily_update',
            name='当日数据自动更新',
            replace_existing=True
        )

        self.scheduler.start()
        logger.info("当日数据更新调度器已启动（每天17:30）")

    def check_and_update(self):
        """检查并更新（仅在交易日执行）"""
        today = datetime.now().strftime('%Y-%m-%d')

        # 检查是否为交易日
        if not self.calendar.is_trading_day(today):
            logger.info(f"{today} 非交易日，跳过更新")
            return

        # 执行更新
        self.updater.execute_daily_update(trigger_type='auto')
```

### 5. Streamlit前端实现

```python
import streamlit as st
from datetime import datetime

def render_daily_update_section():
    """渲染当日数据更新区域"""
    st.subheader("📅 当日数据更新")

    # 获取今日状态
    status = daily_update_manager.get_today_status()

    # 显示基本信息
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("今日日期", status['date'])
    with col2:
        if status['updated']:
            st.metric("更新时间", status['update_time'])
        else:
            st.metric("更新时间", "未更新")
    with col3:
        if status['updated']:
            st.success(f"✅ 已完成 ({status['success_types']}/{status['total_types']})")
        else:
            st.warning("⏸️ 未更新")

    # 更新按钮
    if status['updated']:
        st.button(
            "✅ 今日数据已更新",
            disabled=True,
            help=f"最后更新时间: {status['update_time']}"
        )
    else:
        if st.button("🔄 更新当日数据", key="update_today"):
            with st.spinner("正在更新当日数据..."):
                result = daily_update_manager.execute_daily_update(trigger_type='manual')

                if result['status'] == 'success':
                    st.success(f"✅ 更新成功！成功: {result['success']}/{result['total']}")
                    st.rerun()
                else:
                    st.error(f"❌ 更新失败: {result['error']}")

    # 显示详情
    if status['details']:
        st.divider()
        st.markdown("### 📊 更新详情")

        for detail in status['details']:
            col1, col2, col3 = st.columns([3, 1, 1])
            with col1:
                if detail['status'] == 'success':
                    st.success(f"✅ {detail['type']}")
                elif detail['status'] == 'failed':
                    st.error(f"❌ {detail['type']}")
                else:
                    st.info(f"⏳ {detail['type']}")
            with col2:
                st.text(detail.get('records', '-'))
            with col3:
                st.text(detail.get('time', '-'))
```

---

## 五、元数据辅助判断评估

### 1. 需求分析

**用户需求**:
> 用"元数据"判断是否需要点击"近3年数据下载"按钮
> - 判断是否有至少3年的历史数据（日期早于3年前）
> - 判断数据数量是否覆盖70%以上应有数据量

### 2. 评估结论: ⚠️ **部分有用，但不是过度设计**

**有用的部分** ✅:
1. **数据范围判断**: 判断是否有3年历史数据
2. **覆盖率判断**: 判断数据完整性（70%阈值）

**需要注意的部分** ⚠️:
1. **覆盖率计算复杂**: 不同数据类型的"应有数量"计算方式不同
2. **触发时机**: 应该在页面加载时自动判断，而非用户主动检查

### 3. 实现方案（简化版）

**判断逻辑**:
```python
from datetime import datetime, timedelta
from typing import Dict

class InitialDataChecker:
    """初始数据检查器（判断是否需要"近3年下载"）"""

    def __init__(self, metadata_manager_factory, trade_calendar):
        self.factory = metadata_manager_factory
        self.calendar = trade_calendar

    def check_need_initial_download(self) -> Dict:
        """检查是否需要初始下载

        Returns:
            {
                "needed": bool,           # 是否需要
                "reason": str,            # 原因
                "details": Dict           # 详细信息
            }
        """
        three_years_ago = (datetime.now() - timedelta(days=365*3)).strftime('%Y-%m-%d')
        today = datetime.now().strftime('%Y-%m-%d')

        results = {
            "needed": False,
            "reason": "",
            "details": {}
        }

        for data_type in DAILY_UPDATE_DATA_TYPES:
            check_result = self._check_single_type(
                data_type,
                three_years_ago,
                today
            )

            results['details'][data_type.value] = check_result

            if check_result['need_download']:
                results['needed'] = True

        # 生成原因
        if results['needed']:
            missing_types = [
                dt for dt, detail in results['details'].items()
                if detail['need_download']
            ]
            results['reason'] = f"以下数据类型需要初始化: {', '.join(missing_types)}"
        else:
            results['reason'] = "所有数据类型均已完整"

        return results

    def _check_single_type(
        self,
        data_type: DataType,
        three_years_ago: str,
        today: str
    ) -> Dict:
        """检查单个数据类型

        Returns:
            {
                "has_3year_history": bool,   # 是否有3年历史
                "earliest_date": str,         # 最早日期
                "coverage_rate": float,       # 覆盖率
                "need_download": bool         # 是否需要下载
            }
        """
        # 获取元数据
        manager = self.factory.get_manager(data_type)
        metadata = manager.load_metadata()

        if not metadata or not metadata.get('symbol_index'):
            # 元数据为空，需要下载
            return {
                "has_3year_history": False,
                "earliest_date": None,
                "coverage_rate": 0.0,
                "need_download": True,
                "reason": "无元数据"
            }

        # 获取最早日期
        earliest_date = self._get_earliest_date(metadata)

        if not earliest_date:
            return {
                "has_3year_history": False,
                "earliest_date": None,
                "coverage_rate": 0.0,
                "need_download": True,
                "reason": "无有效数据"
            }

        # 判断是否有3年历史
        has_3year = earliest_date <= three_years_ago

        # 计算覆盖率
        coverage_rate = self._calculate_coverage_rate(
            metadata,
            three_years_ago,
            today
        )

        # 判断是否需要下载
        need_download = (not has_3year) or (coverage_rate < 0.7)

        return {
            "has_3year_history": has_3year,
            "earliest_date": earliest_date,
            "coverage_rate": coverage_rate,
            "need_download": need_download,
            "reason": self._get_reason(has_3year, coverage_rate)
        }

    def _get_earliest_date(self, metadata: Dict) -> str:
        """获取最早日期"""
        symbol_index = metadata.get('symbol_index', {})

        if not symbol_index:
            return None

        earliest_dates = [
            info.get('start_date')
            for info in symbol_index.values()
            if info.get('start_date')
        ]

        if not earliest_dates:
            return None

        return min(earliest_dates)

    def _calculate_coverage_rate(
        self,
        metadata: Dict,
        start_date: str,
        end_date: str
    ) -> float:
        """计算覆盖率（简化版）

        覆盖率 = 实际记录数 / 应有记录数
        """
        symbol_index = metadata.get('symbol_index', {})

        if not symbol_index:
            return 0.0

        # 获取应有的交易日数
        trading_days = self.calendar.get_trading_days_between(start_date, end_date)
        expected_days = len(trading_days)

        if expected_days == 0:
            return 0.0

        # 计算实际平均覆盖天数
        actual_days = []
        for symbol, info in symbol_index.items():
            record_count = info.get('record_count', 0)
            actual_days.append(record_count)

        if not actual_days:
            return 0.0

        avg_actual_days = sum(actual_days) / len(actual_days)

        # 覆盖率
        coverage_rate = avg_actual_days / expected_days

        return min(coverage_rate, 1.0)  # 最大100%

    def _get_reason(self, has_3year: bool, coverage_rate: float) -> str:
        """生成原因描述"""
        if not has_3year:
            return "历史数据不足3年"
        if coverage_rate < 0.7:
            return f"覆盖率不足70%（当前{coverage_rate*100:.1f}%）"
        return "数据完整"
```

### 4. UI展示

```
┌──────────────────────────────────────────────────────────────┐
│ 数据管理 - 初始化检查                                         │
├──────────────────────────────────────────────────────────────┤
│                                                              │
│ 🔍 系统正在检查数据完整性...                                 │
│                                                              │
│ ✅ STOCK (股票日线)                                          │
│    最早日期: 2022-10-20  覆盖率: 98.5%  无需下载            │
│                                                              │
│ ❌ STOCK_FUNDAMENTAL (基本面)                                │
│    最早日期: 2024-01-01  覆盖率: 45.2%                      │
│    原因: 历史数据不足3年                                     │
│                                                              │
│ ⚠️ STOCK_TECHNICAL (技术指标)                                │
│    最早日期: 2022-10-20  覆盖率: 68.3%                      │
│    原因: 覆盖率不足70%（当前68.3%）                          │
│                                                              │
│ ┌────────────────────────────────────────────────────────┐  │
│ │ 💡 建议: 检测到2个数据类型需要初始化                     │  │
│ │                                                         │  │
│ │ [点击此处下载近3年数据]                                  │  │
│ └────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────┘
```

### 5. 最终建议

**推荐方案**: ✅ **简化实现，仅判断最早日期**

**简化理由**:
1. **覆盖率计算复杂**: 不同数据类型计算方式不同，容易出错
2. **元数据可能不准**: 元数据本身可能有问题（如之前的null值）
3. **简单判断足够**: 只需判断最早日期是否早于3年前

**简化后的判断**:
```python
def quick_check_need_initial_download() -> bool:
    """快速判断是否需要初始下载（仅检查最早日期）"""
    three_years_ago = (datetime.now() - timedelta(days=365*3)).strftime('%Y-%m-%d')

    for data_type in DAILY_UPDATE_DATA_TYPES:
        manager = MetaManagerFactory.get_manager(data_type)
        metadata = manager.load_metadata()

        # 元数据为空或无数据
        if not metadata or not metadata.get('symbol_index'):
            return True  # 需要下载

        # 获取最早日期
        earliest_date = min([
            info.get('start_date', '9999-99-99')
            for info in metadata['symbol_index'].values()
        ])

        # 最早日期晚于3年前
        if earliest_date > three_years_ago:
            return True  # 需要下载

    return False  # 不需要下载
```

**结论**: ⚠️ **不是过度设计，但建议简化为仅判断最早日期**

---

## 六、每周重下策略建议

### 用户反馈

> 5. 如果改为"仅在检测到数据异常时重下"，会不会导致系统又变复杂？这里就牵扯到如何判断异常数据，会不会又让系统做复杂了？

### 评估结论: 推荐 **方案B（每月重下）**

### 方案对比

| 方案 | 复杂度 | 效果 | API调用 | 推荐 |
|-----|-------|------|---------|------|
| **方案A: 每周重下当周** | 低 | 中 | 高（~730次/周） | ❌ |
| **方案B: 每月重下上月** | 低 | 中 | 中（~730次/月） | ✅ **推荐** |
| **方案C: 异常时重下** | 高 | 高 | 低（按需） | ⚠️ |

### 方案B实现（简单）

```python
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

class MonthlyRedownloadScheduler:
    """每月重下上月数据调度器"""

    def __init__(self, trade_calendar, downloader):
        self.calendar = trade_calendar
        self.downloader = downloader
        self.scheduler = BackgroundScheduler()

    def start(self):
        """启动调度器"""
        # 每月1号凌晨3点执行
        self.scheduler.add_job(
            func=self.redownload_last_month,
            trigger=CronTrigger(day=1, hour=3, minute=0),
            id='monthly_redownload',
            name='每月重下上月数据',
            replace_existing=True
        )

        self.scheduler.start()
        logger.info("每月重下调度器已启动（每月1号凌晨3点）")

    def redownload_last_month(self):
        """重下上月所有交易日数据"""
        last_month = (datetime.now() - timedelta(days=30)).replace(day=1)
        start_date = last_month.strftime('%Y-%m-01')
        end_date = (last_month.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        end_date = end_date.strftime('%Y-%m-%d')

        logger.info(f"开始重下上月数据: {start_date} ~ {end_date}")

        # 获取上月所有交易日
        trading_days = self.calendar.get_trading_days_between(start_date, end_date)

        logger.info(f"上月共 {len(trading_days)} 个交易日")

        # 逐日重下
        for date in trading_days:
            logger.info(f"正在重下 {date} 的数据...")
            self.downloader.download_daily_data(date, overwrite=True)

        logger.info("上月数据重下完成")
```

**优点**:
- ✅ 逻辑简单，无需异常检测
- ✅ 频率合理，不会触发API限流
- ✅ 覆盖最近数据，效果足够

**缺点**:
- ⚠️ 每月1次，覆盖范围小

**最终推荐**: ✅ **方案B**

---

### 方案C评估（异常检测）

**如果要实现方案C，需要以下组件**:

#### 1. 数据异常检测器

```python
class DataAnomalyDetector:
    """数据异常检测器（简化版）"""

    def detect_anomalies(self, data_type: DataType, date: str) -> List[str]:
        """检测数据异常

        Returns:
            异常列表（如果有）
        """
        anomalies = []

        # 检测1: 文件是否存在
        if not self._file_exists(data_type, date):
            anomalies.append("文件不存在")
            return anomalies  # 直接返回，无需后续检查

        # 检测2: 文件是否为空
        if self._file_is_empty(data_type, date):
            anomalies.append("文件为空")
            return anomalies

        # 检测3: 记录数是否异常少
        record_count = self._get_record_count(data_type, date)
        expected_count = self._get_expected_count(data_type)

        if record_count < expected_count * 0.5:  # 少于预期50%
            anomalies.append(f"记录数异常少（{record_count}条，预期{expected_count}条）")

        # 检测4: 价格异常（如股票日线）
        if data_type == DataType.STOCK:
            if self._has_price_anomaly(date):
                anomalies.append("价格异常")

        return anomalies
```

**复杂度分析**:
- ⚠️ 需要定义"异常"标准（记录数、价格范围等）
- ⚠️ 不同数据类型的异常标准不同
- ⚠️ 可能误报（如龙虎榜某天确实无数据）

**结论**: ⚠️ **确实会让系统变复杂**

---

### 最终建议

**推荐方案**: ✅ **方案B（每月重下上月数据）**

**实施步骤**:
1. 使用APScheduler创建定时任务
2. 每月1号凌晨3点执行
3. 重下上月所有交易日数据
4. 记录重下日志

**不推荐方案C的原因**:
- 异常检测标准难以定义
- 容易误报
- 增加系统复杂度
- 收益不明显（每月重下已足够）

---

## 七、断点续传评估

### 用户反馈

> 你自己评估把，我担心有的数据没有规律，无法计算全口径数据，断点续传反而复杂。不如我前面提的记录当日更新数据任务是否完成状态，如果不是完成状态，且前一个任务已经检测不到数据下载，可以使用30分钟重试机制，重新下载，单日数据量不大。

### 评估结论: ✅ **同意用户建议，不实现断点续传**

### 理由

**1. 单日数据量小**:
- 每日7种数据类型
- API调用6-7次（批量接口）
- 时间: < 5分钟
- **结论**: 即使失败，重新下载代价很小

**2. 断点续传的复杂性**:
- 需要记录每个数据类型的下载状态
- 需要处理部分成功的情况
- 需要清理临时文件
- **结论**: 增加复杂度，收益不大

**3. 重试机制更简单**:
- 失败后整体重试
- 逻辑清晰
- 无需维护中间状态
- **结论**: 简单有效

### 推荐方案: 重试机制

```python
from tenacity import retry, stop_after_attempt, wait_fixed

class DailyUpdateExecutor:
    """当日数据更新执行器（带重试）"""

    @retry(
        stop=stop_after_attempt(5),  # 最多重试5次
        wait=wait_fixed(30 * 60),    # 间隔30分钟
        reraise=True
    )
    def execute_daily_update(self, date: str):
        """执行当日数据更新（自动重试）

        Args:
            date: 日期 (YYYY-MM-DD)

        Raises:
            Exception: 5次重试后仍失败
        """
        logger.info(f"开始下载 {date} 的数据...")

        results = {}

        for data_type in DAILY_UPDATE_DATA_TYPES:
            try:
                # 下载数据
                data = self._download_single_type(data_type, date)

                # 保存数据
                self._save_data(data_type, date, data)

                results[data_type.value] = {
                    "status": "success",
                    "records": len(data)
                }

            except Exception as e:
                logger.error(f"{data_type.value} 下载失败: {e}")
                results[data_type.value] = {
                    "status": "failed",
                    "error": str(e)
                }

        # 检查是否有失败
        failed_types = [
            dt for dt, result in results.items()
            if result['status'] == 'failed'
        ]

        if failed_types:
            # 有失败的类型，抛出异常触发重试
            raise Exception(f"以下数据类型下载失败: {', '.join(failed_types)}")

        logger.info(f"{date} 数据下载完成")
        return results
```

**优点**:
- ✅ 逻辑简单
- ✅ 无需维护中间状态
- ✅ 失败后整体重试
- ✅ 使用成熟库（tenacity）

**缺点**:
- ⚠️ 如果某个数据类型持续失败，会反复下载已成功的类型

**优化**: 记录已成功的类型，跳过
```python
def execute_daily_update_with_skip(self, date: str):
    """执行当日数据更新（跳过已成功的类型）"""
    # 获取已成功的类型
    completed_types = self._get_completed_types(date)

    for data_type in DAILY_UPDATE_DATA_TYPES:
        # 跳过已完成的
        if data_type.value in completed_types:
            logger.info(f"{data_type.value} 已下载，跳过")
            continue

        # 下载
        self._download_and_save(data_type, date)
```

### 最终建议

✅ **不实现断点续传，使用重试机制 + 跳过已成功类型**

---

## 八、最终配置清单

### 1. 数据类型配置

```python
# config/data_download_config.py

from share.types import DataType

# 每日更新数据类型（7种）
DAILY_UPDATE_DATA_TYPES = [
    DataType.STOCK,              # 股票日线
    DataType.STOCK_FUNDAMENTAL,  # 股票基本面
    DataType.STOCK_TECHNICAL,    # 股票技术指标
    DataType.FUND_DATA,          # 基金流向
    DataType.INDEX_DAILY,        # 指数日线
    DataType.DRAGON_TIGER_LIST,  # 龙虎榜
    DataType.INSTITUTIONAL_FLOW, # 机构资金流
]

# 月度更新数据类型（2种）
MONTHLY_UPDATE_DATA_TYPES = [
    DataType.STOCK_BASIC,  # 股票基本信息
    DataType.MACRO,        # 宏观数据
]

# 季度更新数据类型（1种）
QUARTERLY_UPDATE_DATA_TYPES = [
    DataType.SHARE_CAPITAL,  # 股本数据
]

# 待删除数据类型（1种）
TO_DELETE_DATA_TYPES = [
    DataType.STOCK_MINUTE,  # 股票分钟线
]

# 批量API配置
BATCH_API_CONFIG = {
    DataType.STOCK: {
        "api": "pro.daily",
        "params": {"trade_date": "{date}"},
        "batch": True,
    },
    DataType.STOCK_FUNDAMENTAL: {
        "api": "pro.daily_basic",
        "params": {"trade_date": "{date}"},
        "batch": True,
    },
    DataType.INDEX_DAILY: {
        "api": "pro.index_daily",
        "params": {"trade_date": "{date}"},
        "batch": True,
    },
    DataType.FUND_DATA: {
        "api": "pro.moneyflow_hsgt",
        "params": {"trade_date": "{date}"},
        "batch": False,
    },
    DataType.DRAGON_TIGER_LIST: {
        "api": "pro.top_list",
        "params": {"trade_date": "{date}"},
        "batch": False,
    },
    DataType.INSTITUTIONAL_FLOW: {
        "api": "pro.block_trade",
        "params": {"trade_date": "{date}"},
        "batch": False,
    },
    DataType.STOCK_TECHNICAL: {
        "api": "pro.stk_factor",  # ⚠️ 需验证是否有批量接口
        "params": {"ts_code": "{symbol}"},
        "batch": False,  # 暂定为逐symbol
    },
}
```

### 2. 调度配置

```python
# config/schedule_config.py

# 每日更新调度
DAILY_UPDATE_SCHEDULE = {
    "enabled": True,
    "trigger_time": "17:30",  # 每交易日17:30
    "retry_times": 5,
    "retry_interval": 30,  # 分钟
}

# 每月重下调度
MONTHLY_REDOWNLOAD_SCHEDULE = {
    "enabled": True,
    "trigger_day": 1,   # 每月1号
    "trigger_time": "03:00",
}

# 月度更新调度
MONTHLY_UPDATE_SCHEDULE = {
    "enabled": True,
    "trigger_day": 1,   # 每月1号
    "trigger_time": "04:00",
}

# 季度更新调度
QUARTERLY_UPDATE_SCHEDULE = {
    "enabled": True,
    "months": [1, 4, 7, 10],  # 每季度第一个月
    "trigger_day": 15,
    "trigger_time": "03:00",
}
```

### 3. API限流配置

```python
# config/api_config.py

# TuShare API配置
TUSHARE_CONFIG = {
    "points": 5000,  # 积分级别
    "rate_limit": {
        "calls_per_minute": 300,  # 保守估算
        "max_retries": 3,
        "retry_delay": 60,  # 秒
    }
}
```

### 4. "近3年下载"配置

```python
# config/initial_download_config.py

# 近3年数据下载配置
INITIAL_DOWNLOAD_CONFIG = {
    "default_years": 3,       # 默认3年
    "min_years": 0.08,        # 最小1个月（1/12年）
    "max_years": 5,           # 最大5年（60个月）
    "allow_custom": True,     # 支持自定义
    "resume_enabled": False,  # 不启用断点续传
}
```

---

## 九、实施计划

### Phase 1: 基础设施（2-3天）

**任务**:
1. ✅ 创建交易日历管理器（TradeCalendarManager）
2. ✅ 创建下载状态管理器（DailyUpdateManager）
3. ✅ 创建API限流控制器（TuShareRateLimiter）
4. ✅ 配置数据类型清单（DAILY_UPDATE_DATA_TYPES）

**验收**:
- [ ] 交易日历功能正常（TuShare）
- [ ] 可以记录下载状态到数据库
- [ ] API限流生效

---

### Phase 2: 核心功能（2-3天）

**任务**:
1. ✅ 实现"近3年数据下载"功能
   - 批量API优先
   - 进度展示
   - 支持自定义年份（1个月-60个月）
2. ✅ 实现"每日更新"功能
   - 定时调度（17:30）
   - 重试机制（5次，间隔30分钟）
   - 跳过已成功类型
3. ✅ 实现"当日数据更新"按钮
   - 手动触发
   - 状态展示
   - 按钮变灰

**验收**:
- [ ] "近3年下载"可用，45-60分钟完成
- [ ] 每日17:30自动更新
- [ ] "当日数据更新"按钮功能正常

---

### Phase 3: 补充和告警（1-2天）

**任务**:
1. ✅ 实现"补充缺失数据"功能
   - 快速补充模式
   - 自定义日期范围
   - 进度展示
2. ✅ 实现告警机制
   - 分级告警（警告/严重/紧急）
   - WEB展示
   - 数据库记录

**验收**:
- [ ] "补充缺失数据"可用
- [ ] 下载失败后WEB显示告警

---

### Phase 4: 定期维护（1天）

**任务**:
1. ✅ 实现每月重下调度
   - 每月1号凌晨3点
   - 重下上月所有交易日
2. ✅ 实现月度/季度更新调度
   - STOCK_BASIC: 每月更新
   - MACRO: 每月更新
   - SHARE_CAPITAL: 每季度更新

**验收**:
- [ ] 每月1号自动重下上月数据
- [ ] 月度/季度更新正常

---

### Phase 5: 清理和优化（1-2天）

**任务**:
1. ✅ 删除STOCK_MINUTE相关代码
2. ✅ 删除复杂的缺口计算代码
3. ✅ 优化元数据管理（新定位）
4. ✅ 性能测试
5. ✅ 文档更新

**验收**:
- [ ] STOCK_MINUTE相关代码已删除
- [ ] 缺口计算代码已删除
- [ ] 性能符合预期
- [ ] 文档完整

---

### 总计时间: 7-11天

---

## 附录A: TuShare 5000积分API清单

### 需要实测的接口

| 接口 | 用途 | 是否有批量 | 优先级 |
|-----|------|-----------|--------|
| pro.stk_factor | 股票技术指标 | ⚠️ 待验证 | P0 |
| pro.moneyflow_hsgt | 港股通资金流 | ✅ 有 | P1 |
| pro.block_trade | 大宗交易 | ✅ 有 | P1 |
| pro.top_list | 龙虎榜 | ✅ 有 | P1 |

**实测脚本**:
```python
import tushare as ts

pro = ts.pro_api('YOUR_TOKEN')

# 测试stk_factor是否有批量接口
try:
    # 尝试不传ts_code（批量）
    df = pro.stk_factor(trade_date='20251020')
    print(f"✅ stk_factor支持批量接口，返回{len(df)}条记录")
except Exception as e:
    print(f"❌ stk_factor不支持批量接口: {e}")
    print("   需要逐symbol下载")
```

---

## 附录B: 存储目录规范

### 当前存储结构（已验证）

```
trad_data/unified/raw/
├── stock/
│   ├── daily/           # 股票日线（symbol-based）
│   │   ├── 000001.SZ_daily.csv
│   │   └── 600000.SH_daily.csv
│   ├── fundamental/     # 股票基本面（symbol-based）
│   │   ├── 000001.SZ_fundamental.csv
│   │   └── ...
│   ├── technical/       # 股票技术指标（symbol-based）
│   │   ├── 000001.SZ_technical.csv
│   │   └── ...
│   └── basic/           # 股票基本信息（global-versioned）
│       ├── stock_basic_20251019.csv
│       └── stock_basic_20251020.csv
├── index/
│   └── daily/           # 指数日线（symbol-based）
│       ├── 000001.SH_daily.csv
│       └── 399001.SZ_daily.csv
├── fund/
│   ├── flow/            # 基金流向（date-based）
│   │   ├── fund_flow_20250818.csv
│   │   └── fund_flow_20251014.csv
│   └── institutional_flow/  # 机构资金流（date-based）
│       └── institutional_flow_20251014.csv
└── dragon_tiger/        # 龙虎榜（date-based）
    ├── dragon_tiger_20250818.csv
    └── dragon_tiger_20250917.csv
```

**规范**:
- ✅ 所有数据在`trad_data/unified/raw/`下
- ✅ 按数据类型分目录
- ✅ symbol-based: `{ts_code}_{type}.csv`
- ✅ date-based: `{type}_{YYYYMMDD}.csv`
- ✅ global-versioned: `{type}_{YYYYMMDD}.csv`

---

**文档完成**
**版本**: v1.0 Final
**日期**: 2025-10-20 17:30
