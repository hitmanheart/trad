# stock_fundamental 深度调研报告

**调研时间：** 2025-11-06
**调研目的：** 深入分析 stock_fundamental 的实际下载方式和缺口检测机制
**调研背景：** 用户观察到 stock_fundamental 下载耗时24小时，且表现为2-3个文件的方式更新，与预期的单日全量批量写入不符

---

## 📊 问题1：stock_fundamental 的实际下载方式

### 代码配置分析

#### ✅ 理论配置（应该是单日全量批量写入）

```python
# zservices/data/adapters/generic_tushare_adapter.py:63-69
DATE_BASED_TRADE_DAY_ITER: set[str] = {
    "dragon_tiger_list",
    "stock",
    "institutional_flow",
    "stock_fundamental",  # P2优化：从SYMBOL_BASED移至此（daily_basic API支持trade_date）
}
```

**理论流程**：
1. ✅ 按交易日迭代：`for day in _iter_trade_days(req.start_date, req.end_date)`
2. ✅ 单日全量下载：`handler.download(data_type=dt_enum, trade_date=day)`
3. ✅ 收集完成后统一写入：`with ThreadPoolExecutor(max_workers=max_workers)`
4. ✅ 并发写入所有股票文件（第 617-655 行）

**写入逻辑**（第 584-713 行）：
```python
if dt_key in ["stock", "stock_fundamental"]:
    # Write split by symbol per fix-3 single path
    def _merge_and_write_symbol(sym: str, df_sym: pd.DataFrame) -> int:
        path = build_symbol_file_path(dt_key, sym)
        # ... 合并+去重+排序 ...
        rows = df_to_csv_atomic(combined, path)
        return int(rows)

    # Iterate each day and split by symbol
    for _day, df_day in day_dfs:
        # ... 并发写入 ...
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            # 并发写入所有股票文件
```

### ⚠️ 实际观察（用户报告）

用户观察到：
- ✅ 下载耗时 **24小时**
- ⚠️ **2-3个文件的方式在更新**，不是批量写入
- ⚠️ 不像单日全量数据下载完成后统一批量写入

### 🔍 可能的原因分析

#### 原因1：使用了不同的下载入口

**假设1.1：使用了旧的下载路径**
- 可能还有其他下载入口绕过了 `generic_tushare_adapter.py`
- 需要检查：`data_update_scheduler.py` 调用的 `_update_daily_basic_data()` 方法

**假设1.2：使用了symbol-based的下载方式**
- 虽然配置中 `stock_fundamental` 在 `DATE_BASED_TRADE_DAY_ITER` 集合
- 但可能某些路径仍然按 symbol 逐个下载

#### 原因2：ThreadPool并发度限制

```python
# 环境变量控制并发度
max_workers_str = os.getenv("TUSHARE_WRITE_WORKERS", "4")
max_workers = int(max_workers_str)  # 默认只有4个并发
```

**如果并发度=4，写入5000只股票：**
- 批次数 = 5000 / 4 = 1250 批次
- 每批写入时间 ≈ 0.1秒
- 总耗时 ≈ 1250 × 0.1 = 125秒 ≈ 2分钟

**结论：** 并发度不是瓶颈

#### 原因3：下载速度瓶颈

**Tushare API 限制：**
- 普通用户：200次/分钟
- 单日全量下载：~5000只股票 = 1次API调用（如果用trade_date模式）
- 单股票逐个下载：5000只股票 = 5000次API调用

**如果按symbol逐个下载：**
- 5000只股票 × (200次/分钟) = 25分钟
- 3年数据 × 250交易日/年 = 750天
- 总耗时 = 750 × 25分钟 ≈ 312小时（13天）

**如果按trade_date全量下载：**
- 750天 × 1次API调用 = 750次
- 750次 / (200次/分钟) ≈ 4分钟
- 加上写入时间：750天 × 2分钟 ≈ 25小时

**用户观察：24小时 → 接近按trade_date全量下载的理论时间**

### 🎯 结论

基于24小时的实际耗时分析：
- ✅ **很可能使用了按trade_date全量下载**（否则需要13天）
- ⚠️ **但写入方式可能不是批量并发**
- ⚠️ 需要进一步调研实际调用链路

---

## 📊 问题2：缺口检测准确性对比

### stock_daily 的缺口检测方式

#### 方式1：基于元数据（不准确）

```python
# zservices/data/core/gap_detector.py:195-292
def _detect_gaps_for_symbol(
    self, data_type: DataType, symbol: str, start_date: str, end_date: str
) -> list[DataGap]:
    # 1. 获取元数据
    metadata = self.metadata_manager.get_metadata(data_type, symbol)

    # 2. 比较 meta_start_date 和 meta_end_date
    # 3. 检测前缺口、后缺口
```

**问题：** 元数据可能不准确（文件损坏、手动删除等）

#### 方式2：基于上市日期（更准确）✅

```python
# zservices/data/core/gap_detector.py:202-208
def _detect_gaps_for_symbol(...):
    # 针对股票数据，结合上市/退市信息调整检测窗口
    if data_type == DataType.STOCK:
        adjusted_window = self._adjust_stock_date_window(symbol, start_date, end_date)
        if adjusted_window is None:
            return gaps
        start_date, end_date = adjusted_window
```

**_adjust_stock_date_window() 方法**（第 341-367 行）：
```python
def _adjust_stock_date_window(
    self, symbol: str, start_date: str, end_date: str
) -> tuple[str, str] | None:
    """根据上市/退市日期调整缺口检测时间窗口"""

    # 1. 读取 stock_basic 中的 list_date 和 delist_date
    list_date = info.get("list_date") or ""
    delist_date = info.get("delist_date") or ""

    # 2. 如果上市日期 > 结束日期，返回 None（该股票尚未上市）
    if list_date and list_date > end_date:
        return None

    # 3. 调整开始日期 = max(start_date, list_date)
    effective_start = max(start_date, list_date) if list_date else start_date

    # 4. 调整结束日期 = min(end_date, delist_date)
    effective_end = min(end_date, delist_date) if delist_date else end_date

    return (effective_start, effective_end)
```

**优势：**
- ✅ 避免检测未上市股票的缺口
- ✅ 避免检测已退市股票的缺口
- ✅ 准确反映股票的生命周期

### stock_fundamental 的缺口检测方式

#### 当前实现：仅基于元数据 ❌

```python
# zservices/data/core/gap_detector.py:195-208
def _detect_gaps_for_symbol(...):
    # ❌ 只有 DataType.STOCK 才会调用 _adjust_stock_date_window
    if data_type == DataType.STOCK:
        adjusted_window = self._adjust_stock_date_window(...)

    # stock_fundamental 不会走这个分支
```

**问题：**
- ❌ 未考虑股票上市日期
- ❌ 会检测未上市股票的缺口（误报）
- ❌ 会检测已退市股票的缺口（误报）

### 🎯 建议

#### 建议1：stock_fundamental 应该采用相同的上市日期调整逻辑

**修改方案**：
```python
def _detect_gaps_for_symbol(...):
    # 针对股票相关数据，结合上市/退市信息调整检测窗口
    if data_type in (DataType.STOCK, DataType.STOCK_FUNDAMENTAL):  # ✅ 添加 STOCK_FUNDAMENTAL
        adjusted_window = self._adjust_stock_date_window(symbol, start_date, end_date)
        if adjusted_window is None:
            return gaps
        start_date, end_date = adjusted_window
```

**理由：**
1. ✅ stock_fundamental 数据（daily_basic）也是按股票维度的
2. ✅ 未上市的股票没有基本面数据
3. ✅ 已退市的股票不需要检测基本面缺口
4. ✅ 提高缺口检测准确性

#### 建议2：统一所有股票相关数据类型的缺口检测逻辑

**应该应用上市日期调整的数据类型：**
- ✅ `DataType.STOCK` （已实现）
- ⚠️ `DataType.STOCK_FUNDAMENTAL` （建议实现）
- ⚠️ `DataType.SHARE_CAPITAL` （建议实现）
- ⚠️ `DataType.STOCK_TECHNICAL` （如果未来恢复）

---

## 📋 下一步行动

### 行动1：确认实际下载路径

**方法：**
1. 查看实际运行日志
2. 追踪 `data_update_scheduler.py` 的 `_update_daily_basic_data()` 调用链路
3. 确认是否有其他下载入口绕过了 `generic_tushare_adapter.py`

### 行动2：修复 stock_fundamental 缺口检测

**修改文件：** `zservices/data/core/gap_detector.py`

**修改内容：**
```python
# Line 202-208
if data_type in (DataType.STOCK, DataType.STOCK_FUNDAMENTAL, DataType.SHARE_CAPITAL):
    adjusted_window = self._adjust_stock_date_window(symbol, start_date, end_date)
    if adjusted_window is None:
        return gaps
    start_date, end_date = adjusted_window
```

### 行动3：优化写入效率（如果确认写入慢）

**如果确认写入是瓶颈：**
1. 提高 `TUSHARE_WRITE_WORKERS` 环境变量（默认4 → 16）
2. 使用批量写入（减少文件I/O次数）
3. 添加进度日志（便于监控）

---

**调研完成时间：** 2025-11-06 18:30
**调研结论：**
1. ⚠️ stock_fundamental 理论上应该使用单日全量批量写入，但实际运行可能走了不同路径
2. ✅ stock_fundamental 应该采用和 stock_daily 一样的上市日期缺口检测逻辑
3. 🔍 需要进一步确认实际运行的下载路径
