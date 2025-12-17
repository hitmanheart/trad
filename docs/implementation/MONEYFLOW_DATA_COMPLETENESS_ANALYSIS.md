# moneyflow 数据完整性分析

**分析时间：** 2025-11-07 01:00
**关键发现：** moneyflow 业务语义与 stock_daily 不同，需要特殊处理

---

## ?? 核心问题

### 用户担心

> "moneyflow 数据可能不是所有股票都有（某些股票当日无交易）"

**担心的原因：**
1. 如果股票当日无交易 → 无 moneyflow 数据（正常）
2. 如果股票有交易，但 Tushare API 不返回 → 数据丢失（异常）

**关键问题：**
- **如何区分"正常无数据"和"异常丢失"？**

---

## ?? 业务语义对比

### stock_daily 的业务语义

**数据特点：**
- ? 如果股票当日有交易 → **必须有数据**
- ? 如果股票当日停牌 → **不应该有数据**
- ? 数据完整性标准：**有交易的股票都应该有数据**

**Tushare API 保证：**
- ? `daily(trade_date)` 返回该日**所有有交易**的股票
- ? 返回数量 ≈ 已上市股票数量（排除停牌）

**完整性验证：**
```python
# generic_tushare_adapter.py:369-426
if dt_key == "stock" and symbols:
    downloaded_count = len(downloaded_symbols)
    expected_count = len(expected_symbols)  # 已上市的股票

    if downloaded_count < expected_count * 0.9:
        # 缺失超过10%，触发告警和补全
```

---

### moneyflow 的业务语义 ??

**数据特点：**
- ? 如果股票当日有交易 → **应该有 moneyflow 数据**
- ? 如果股票当日停牌 → **不应该有数据**
- ?? 但 Tushare API 可能不返回所有有交易的股票

**Tushare API 的潜在限制：**
1. **小盘股可能无数据**：成交量太小的股票可能不统计资金流
2. **ST股票可能无数据**：某些特殊状态的股票可能不提供资金流
3. **新上市股票可能无数据**：上市初期可能没有资金流统计
4. **数据延迟**：某些股票的资金流数据可能延迟几天

**当前状态：**
- ? moneyflow **没有完整性验证**
- ? 无法区分"正常无数据"和"异常丢失"
- ? 可能导致数据静默丢失

---

## ?? 解决方案

### 方案A：添加完整性验证（与 stock_daily 一致）??

**优点：**
- ? 可以检测数据丢失
- ? 可以触发补全

**缺点：**
- ? 如果 moneyflow API 本身就不返回某些股票，补全也会失败
- ? 会产生大量误报（将"正常无数据"误判为"异常丢失"）

**适用场景：**
- 假设 moneyflow API 应该返回所有有交易的股票

---

### 方案B：宽松验证（只记录，不补全）?

**逻辑：**
```python
if dt_key == "fund_data" and symbols:
    downloaded_count = len(downloaded_symbols)
    expected_count = len(expected_symbols)  # 已上市的股票

    # 只记录覆盖率，不强制补全
    coverage = downloaded_count / expected_count * 100
    logger.info(f"?? [覆盖率] {day}: {downloaded_count}/{expected_count} ({coverage:.1f}%)")

    # 只有覆盖率极低时才告警
    if coverage < 50:
        logger.warning(f"?? [覆盖率低] {day}: moneyflow覆盖率仅{coverage:.1f}%")
```

**优点：**
- ? 不会误判
- ? 可以监控数据质量
- ? 不会尝试补全无法补全的数据

**缺点：**
- ? 无法补全真正丢失的数据

---

### 方案C：智能验证（区分正常和异常）?? **推荐**

**核心思想：**
- moneyflow 数据覆盖率通常在 70-90%（合理范围）
- 只有当覆盖率明显异常时才告警

**逻辑：**
```python
if dt_key == "fund_data" and symbols:
    downloaded_count = len(downloaded_symbols)
    expected_count = len(expected_symbols)
    coverage = downloaded_count / expected_count * 100

    # 建立基准：moneyflow正常覆盖率70-90%
    if coverage < 50:
        # 覆盖率极低，可能是数据下载失败
        logger.error(f"?? [异常] {day}: moneyflow覆盖率仅{coverage:.1f}%，可能下载失败")
        errors.append(f"{day}: moneyflow覆盖率过低")
    elif coverage < 70:
        # 覆盖率偏低，记录告警
        logger.warning(f"?? [覆盖率低] {day}: moneyflow覆盖率{coverage:.1f}%")
    else:
        # 覆盖率正常
        logger.info(f"? [覆盖率正常] {day}: moneyflow覆盖率{coverage:.1f}%")
```

**优点：**
- ? 可以检测真正的异常（覆盖率<50%）
- ? 不会误判正常情况（覆盖率70-90%）
- ? 提供数据质量监控

---

### 方案D：参考历史数据建立动态基准 ?? **最佳**

**核心思想：**
- 基于历史数据，计算每只股票的"正常覆盖率"
- 只有明显低于历史基准时才告警

**逻辑：**
```python
# 1. 统计历史30天的覆盖率
historical_coverage = []
for past_day in past_30_days:
    past_df = load_data(past_day)
    coverage = len(past_df) / expected_count
    historical_coverage.append(coverage)

# 2. 计算基准（历史平均值）
baseline_coverage = mean(historical_coverage)  # 例如：85%

# 3. 当前数据验证
current_coverage = downloaded_count / expected_count
if current_coverage < baseline_coverage * 0.8:  # 低于基准的80%
    logger.error(f"?? [异常] 当前覆盖率{current_coverage:.1f}%，明显低于历史基准{baseline_coverage:.1f}%")
```

**优点：**
- ? 自适应（根据历史数据动态调整）
- ? 准确率高（基于实际业务数据）
- ? 可以检测异常下降

**缺点：**
- ? 需要历史数据（首次下载无法使用）

---

## ?? 缺口检测调整方案

### 当前逻辑（stock_daily）

```python
# gap_detector.py:211-217
if data_type in (DataType.STOCK, DataType.STOCK_FUNDAMENTAL, DataType.SHARE_CAPITAL):
    adjusted_window = self._adjust_stock_date_window(symbol, start_date, end_date)
    # 调整为：只检测该股票上市到退市之间的缺口
```

**假设：**
- 股票上市后，每个交易日都应该有数据

---

### moneyflow 的特殊情况 ??

**问题：**
1. **新上市股票**：上市初期可能无 moneyflow 数据（成交量小）
2. **ST股票**：某些时期可能无 moneyflow 数据
3. **小盘股**：持续可能无 moneyflow 数据

**建议的缺口检测逻辑：**

**选项1：完全复用 stock_daily（假设都应该有数据）**
```python
if data_type in (DataType.STOCK, DataType.STOCK_FUNDAMENTAL, DataType.SHARE_CAPITAL, DataType.FUND_FLOW_BUNDLE):
    adjusted_window = self._adjust_stock_date_window(symbol, start_date, end_date)
```

**风险：**
- ? 会将"正常无数据"误判为"缺口"
- ? 触发不必要的重新下载

**选项2：宽松检测（不调整窗口，接受部分缺失）**
```python
if data_type in (DataType.STOCK, DataType.STOCK_FUNDAMENTAL, DataType.SHARE_CAPITAL):
    # moneyflow 不做上市日期调整
    adjusted_window = self._adjust_stock_date_window(symbol, start_date, end_date)
```

**优点：**
- ? 不会误判
- ? 接受 moneyflow 数据的自然稀疏性

**缺点：**
- ? 无法检测真正的缺口

**选项3：分级检测（推荐）**
```python
if data_type in (DataType.STOCK, DataType.STOCK_FUNDAMENTAL, DataType.SHARE_CAPITAL):
    # 严格检测：必须有数据
    adjusted_window = self._adjust_stock_date_window(symbol, start_date, end_date)
elif data_type == DataType.FUND_FLOW_BUNDLE:
    # 宽松检测：允许部分缺失
    adjusted_window = self._adjust_stock_date_window(symbol, start_date, end_date)
    # 但只检测连续缺失超过30天的情况
```

---

## ?? 推荐方案

### 阶段1：保守方案（先确保数据下载成功）

**下载验证：**
- ? 添加覆盖率记录（只记录，不补全）
- ? 基准：覆盖率 > 50% 视为正常
- ? 覆盖率 < 50% 视为异常

**缺口检测：**
- ?? **暂时不添加** FUND_DATA 到上市日期调整
- ?? 先下载3年数据，统计实际覆盖率
- ?? 基于实际数据再决定缺口检测策略

### 阶段2：优化方案（基于实际数据）

**根据实际下载结果：**
1. 如果覆盖率 > 95% → 可以严格检测（与 stock_daily 一致）
2. 如果覆盖率 70-95% → 使用智能验证（动态基准）
3. 如果覆盖率 < 70% → 使用宽松检测（只检测极端缺失）

---

**分析完成时间：** 2025-11-07 01:00
**待用户确认：** 是否先下载3年数据，再基于实际情况调整验证逻辑？
