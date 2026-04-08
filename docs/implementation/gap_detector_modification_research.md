# GapDetector 修复调研报告

**调研时间：** 2025-11-06
**调研目的：** 全面调研 GapDetector 代码现状，确保修改不会产生脑裂开发
**调研背景：** 需要为 STOCK_FUNDAMENTAL 和 SHARE_CAPITAL 添加上市日期调整逻辑

---

## ?? 调研项 1：代码结构分析

### GapDetector 类结构

**文件位置：** `zservices/data/core/gap_detector.py`

**类层次：**
```
GapDetector
├── __init__()
├── detect_gaps()                    # 公共入口
│   └── _detect_symbol_based_gaps()  # symbol_based 模式
│       └── _detect_gaps_for_symbol()  # 单个标的检测（修改点）
│           └── _adjust_stock_date_window()  # 上市日期调整（已存在）
├── _ensure_stock_lifecycle_cache()
├── _adjust_stock_date_window()
├── _get_trading_days()
├── _count_trading_days()
├── _determine_priority()
├── _estimate_volume()
├── _estimate_time()
└── _make_gate_decision()
```

### 调用链路分析

**主要调用方：**

1. **DataOperationService** (`zservices/data/data_operation_service.py`)
   - 方法：`orchestrate_multi_type_data_download()`
   - 用途：10种数据类型的统一缺口分析

2. **StockDataHandler** (`zservices/data/handlers/stock_data_handler.py`)
   - 构造函数：`self.gap_detector = GapDetector(MetadataManager())`
   - 用途：股票数据的缺口检测

3. **FundDataHandler** (`zservices/data/handlers/fund_data_handler.py`)
   - 方法：`get_data_gaps()`
   - 用途：资金数据的缺口检测

**关键发现：**
- ? `_detect_gaps_for_symbol()` 只在 `_detect_symbol_based_gaps()` 中被调用
- ? `_detect_symbol_based_gaps()` 只在 `detect_gaps()` 中被调用
- ? **修改点唯一，影响面可控**

---

## ?? 调研项 2：存储模式确认

### 配置文件分析

**文件位置：** `config/data_download_config.py:117-129`

```python
STORAGE_MODE_CONFIG = {
    DataType.STOCK: "symbol_based",                    # ? 已应用上市日期调整
    DataType.STOCK_FUNDAMENTAL: "symbol_based",        # ?? 需要添加
    DataType.SHARE_CAPITAL: "symbol_based",            # ?? 需要添加
    DataType.INDEX_DAILY: "symbol_based",
    DataType.FUND_FLOW_BUNDLE: "date_based",
    DataType.HSGT_FLOW: "date_based",
    DataType.DRAGON_TIGER_LIST: "date_based",
    DataType.INSTITUTIONAL_FLOW: "date_based",
    DataType.STOCK_BASIC: "global_versioned",
    DataType.MACRO: "global_versioned",
}
```

**结论：**
- ? STOCK_FUNDAMENTAL 和 SHARE_CAPITAL 都是 `symbol_based` 存储模式
- ? 符合应用上市日期调整的前提条件

---

## ?? 调研项 3：当前实现分析

### 上市日期调整逻辑（已存在）

**方法：** `_adjust_stock_date_window()` (Line 341-367)

**功能：**
1. 从 stock_basic 文件读取 list_date 和 delist_date
2. 调整检测窗口：
   - 如果 list_date > end_date → 返回 None（该股票尚未上市）
   - effective_start = max(start_date, list_date)
   - effective_end = min(end_date, delist_date) if delist_date else end_date

**当前应用范围：** 仅限 `DataType.STOCK` (Line 202-208)

```python
# 当前实现
if data_type == DataType.STOCK:  # ? 只针对 STOCK
    adjusted_window = self._adjust_stock_date_window(symbol, start_date, end_date)
    if adjusted_window is None:
        return gaps
    start_date, end_date = adjusted_window
```

---

## ?? 调研项 4：相关数据类型分析

### 股票维度数据类型

**需要上市日期调整的数据类型：**

| 数据类型 | 存储模式 | 是否股票维度 | 当前状态 | 建议 |
|---------|---------|------------|---------|------|
| STOCK | symbol_based | ? | ? 已应用 | - |
| STOCK_FUNDAMENTAL | symbol_based | ? | ? 未应用 | ? 需要添加 |
| SHARE_CAPITAL | symbol_based | ? | ? 未应用 | ? 需要添加 |
| INDEX_DAILY | symbol_based | ? (指数) | ? 未应用 | ? 不需要 |

**理由：**
- ? STOCK_FUNDAMENTAL (daily_basic)：基本面数据，未上市股票无此数据
- ? SHARE_CAPITAL (share_float)：股本结构，未上市股票无此数据
- ? INDEX_DAILY：指数数据，无上市/退市概念

---

## ?? 调研项 5：上市日期相关逻辑调研

### 系统中其他使用上市日期的地方

1. **StockLifecycle** (`zservices/data/data_baseline_service.py:45-74`)
   - 方法：`is_active_on_date()`
   - 用途：判断股票在指定日期是否活跃

2. **LifecycleInfo** (`zservices/data/data_type_specific_handler.py:141-170`)
   - 方法：`is_active_on_date()`, `get_active_days_in_range()`
   - 用途：检查股票活跃状态、计算活跃天数

3. **StockDataTypeHandler** (`zservices/data/data_type_specific_handler.py:244-324`)
   - 方法：`adjust_gap_for_lifecycle()`
   - 用途：根据生命周期调整缺口

**发现：**
- ? 系统中已有多处使用上市日期的逻辑
- ? GapDetector 的上市日期调整与其他模块一致
- ? 修改不会破坏现有逻辑

---

## ?? 调研项 6：测试覆盖分析

### 现有测试

1. **测试文件：** `tests/zservices/services/test_data_type_specific_handler.py`
   - 测试类：`TestLifecycleInfo`, `TestStockDataTypeHandler`
   - 覆盖范围：LifecycleInfo 的 `is_active_on_date()` 方法

2. **GapDetector 测试：**
   - ? **未找到专门的 GapDetector 测试用例**
   - ?? 需要在修改后添加测试

### 测试计划

**需要添加的测试：**
1. 测试 STOCK_FUNDAMENTAL 的上市日期调整
2. 测试 SHARE_CAPITAL 的上市日期调整
3. 测试未上市股票返回空缺口
4. 测试已退市股票返回空缺口

---

## ?? 调研项 7：日志分析

### stock_fundamental 下载日志

**日志文件：** `/app/logs/app/app.log`

**发现：**
- ? 日志中有 `daily_basic` 相关记录（这是 stock_fundamental 的 Tushare API）
- ? 日志显示了 rate limit 配置，包含 `daily_basic` 端点
- ?? **未找到昨天下载的具体耗时日志**（可能已滚动删除）

**需要进一步调研：**
- 查看 MongoDB 任务记录（如果有）
- 查看元数据文件的更新时间
- 设置环境变量 `TUSHARE_WRITE_WORKERS` 查看并发度

---

## ?? 修改方案

### 修改内容

**文件：** `zservices/data/core/gap_detector.py`

**修改位置：** Line 202-208

**修改前：**
```python
# 针对股票数据，结合上市/退市信息调整检测窗口
if data_type == DataType.STOCK:
    adjusted_window = self._adjust_stock_date_window(symbol, start_date, end_date)
    if adjusted_window is None:
        return gaps
    start_date, end_date = adjusted_window
    if start_date > end_date:
        return gaps
```

**修改后：**
```python
# 针对股票相关数据，结合上市/退市信息调整检测窗口
# ? 扩展到所有股票维度数据：避免检测未上市/已退市股票的缺口
if data_type in (DataType.STOCK, DataType.STOCK_FUNDAMENTAL, DataType.SHARE_CAPITAL):
    adjusted_window = self._adjust_stock_date_window(symbol, start_date, end_date)
    if adjusted_window is None:
        return gaps
    start_date, end_date = adjusted_window
    if start_date > end_date:
        return gaps
```

### 影响面分析

**? 安全性检查：**
- ? 修改点唯一（只有一处）
- ? 调用链路清晰（只通过 detect_gaps 入口）
- ? 不影响其他数据类型
- ? 向后兼容（扩展而非修改）

**?? 需要注意的地方：**
- ?? 确保 stock_basic 文件存在且包含 list_date 和 delist_date 字段
- ?? 添加测试用例验证修改效果
- ?? 更新相关文档

---

## ?? 下一步行动

### 行动 1：验证修改正确性

**任务：**
1. ? 已修改代码（完成）
2. ?? 运行 linter 检查语法
3. ?? 添加单元测试
4. ?? 运行测试验证

### 行动 2：查找下载日志

**任务：**
1. 查看元数据文件更新时间
2. 查找 MongoDB 任务记录（如果有）
3. 查看环境变量 `TUSHARE_WRITE_WORKERS`

### 行动 3：性能优化调研

**任务：**
1. 确认实际并发度
2. 分析文件 I/O 瓶颈
3. 制定优化方案（如果需要）

---

**调研完成时间：** 2025-11-06 19:00
**调研结论：**
? 修改安全可行，影响面可控
? STOCK_FUNDAMENTAL 和 SHARE_CAPITAL 都应该应用上市日期调整
?? 需要添加测试用例和进一步的日志调研
