# 股票日线数据缺口问题评估报告

**日期：** 2025-11-04
**评估范围：** 数据下载缺口、写入策略、补全机制
**状态：** 仅评估，不修复

---

## 📋 用户反馈的问题

1. **数据缺口严重** - 文件大小从1KB到60KB不等
2. **缺口产生原因** - 是否有限流、超时、写入丢失问题
3. **写入策略改进** - 是否可以单日全量下载后统一写入
4. **缺口检测补全** - 如何确保数据完整性
5. **UI清理** - 删除"补充缺失数据"按钮和相关代码

---

## 🔍 问题1：为何会产生数据缺口？

### 现有错误处理机制分析

#### 1.1 API限流保护

**文件：** `config/tushare_rate_limits.py`

```python
TUSHARE_RATE_LIMITS = {
    DataType.STOCK: {
        "official_limit": 500,  # 官方限制
        "safe_limit": 450,      # 使用90%
    }
}
```

**下载处理：** `zservices/data/extensions/tushare_download_handler.py:54-76`

```python
def _pro_call(self, method_name: str, **kwargs):
    max_attempts = self.tushare_loader.rate_limit_retry_count  # 重试次数
    for attempt in range(max_attempts):
        try:
            self.tushare_loader._wait_rate_limit(method_name)  # 等待限流
            df = method(**kwargs)
            return df if df is not None and not df.empty else None
        except Exception as e:
            # 指数退避重试
            if not self.tushare_loader._handle_rate_limit_error(...):
                logger.warning(f"Pro call {method_name} failed: {e}")
                break  # ⚠️ 失败后break，不抛出异常
    return None  # ⚠️ 失败返回None
```

**⚠️ 关键发现：失败静默处理**

#### 1.2 下载失败处理

**文件：** `zservices/data/adapters/generic_tushare_adapter.py:280-290`

```python
# 逐个symbol下载
for sym in symbols or []:
    df = handler.download(
        data_type=dt_enum,
        symbol=sym,
        start_date=req.start_date,
        end_date=req.end_date,
    )
    if df is not None and not df.empty:
        symbol_dfs.append((sym, df))
    # ⚠️ 如果df为None，静默跳过，不记录错误
```

**❌ 问题：**
- 单个股票下载失败返回 `None`
- 代码静默跳过，继续下一个
- **没有记录哪些股票失败了**
- **没有重试机制（在symbol层面）**

#### 1.3 可能的缺口原因

| 原因 | 可能性 | 影响 |
|-----|--------|------|
| **API限流触发** | 🔴 高 | 超过450次/分钟，后续请求失败 |
| **网络超时** | 🟡 中 | 个别股票请求超时 |
| **数据源无数据** | 🟢 低 | 新上市股票，历史数据不全 |
| **错误静默处理** | 🔴 高 | 失败返回None，无告警 |
| **无重试机制** | 🔴 高 | 单次失败即跳过 |

### 典型场景：3年数据下载

**股票数量：** ~5568个
**交易日数：** ~750天（3年）
**总请求数：** 5568 * 750 / 批次大小

**如果按单日单symbol下载：**
- 每天请求5568次
- 超过限制450次/分钟 🔴
- 需要：5568 / 450 = **12.4分钟/天**
- 总时间：750天 * 12.4分钟 = **155小时** ⚠️

**实际观察：** 昨晚23点前停止
- 如果从上午开始，运行~12小时
- 理论只能下载：12小时 * 60分钟 / 12.4分钟 ≈ **58天数据**
- **缺口严重！** 🔴

---

## 🔍 问题2：当前单日下载和写入策略

### 现有策略分析

#### 策略1：逐symbol下载+写入

**代码位置：** `generic_tushare_adapter.py:280-290, 434-440`

```python
# DATE_BASED_TRADE_DAY_ITER 类型（如stock）
# 单日全量下载，按symbol分组

for sym in symbols:  # 5568个股票
    df = handler.download(..., symbol=sym, ...)  # 逐个下载
    if df is not None:
        symbol_dfs.append((sym, df))  # 收集
    # ⚠️ 失败静默跳过

# 然后写入
for sym, df_sym in symbol_dfs:
    rows = _merge_and_write_symbol(sym, df_sym)  # 逐个写入
```

**❌ 问题：**
1. **逐个下载**：5568次API调用 → 触发限流
2. **逐个写入**：5568次磁盘I/O → 效率低
3. **失败静默**：无法知道哪些失败
4. **无批次控制**：一次性请求所有symbol

#### 策略2：trade_date模式（已实现但未充分利用）

**代码位置：** `tushare_download_handler.py:108-110`

```python
if data_type == DataType.STOCK:
    if trade_date:
        return self._download_stock_daily_by_trade_date(trade_date)  # ✅ 单次全量
    return self._download_stock_daily(symbol, start_date, end_date)    # ⚠️ 逐个
```

**✅ 优势：**
- `_download_stock_daily_by_trade_date(trade_date)`
- **一次API调用**获取全市场所有股票当日数据
- **避免限流**
- **效率高**

**⚠️ 问题：**
- 当前代码路径可能没有充分使用这个模式

---

## 🎯 问题3：缺口检测和补全机制

### 现有机制评估

#### 3.1 "检测数据缺失"按钮

**位置：** `simplified_download_tab.py:826-852`

```python
if st.button("🔍 检测缺失数据"):
    # 早期实现：missing_check = web_service.check_missing_data()
    # 现行推荐（最近 N 个交易日缺口视图）：
    missing_check = web_service.check_recent_gaps(max_days=10)
    missing_count = missing_check.get("missing_count", 0)
```

**功能（现行推荐）：** `DataDownloadWebService.check_recent_gaps(max_days=...)`

**检测逻辑（新版）：**
- 基于 `DownloadStatusManager` + 交易日历，从“最近 N 个交易日”窗口中找出任何 `status != success` 的日期；
- 返回真实缺口日期列表 `missing_dates`，以及窗口内交易日 `window_trading_days`；
- 不再依赖“从最早成功日期到今天”的整体区间推断。

**⚠️ 局限性（仍然存在）：**
- ✅ 能检测缺失的“日期级”缺口；
- ❌ **无法检测单日内缺失的 symbol**；
- ❌ 无法直接反映单日内部数据行级完整性。

#### 3.2 理想的缺口检测

**应该检测：**
1. **日期级缺口** - 哪些交易日完全缺失 ✅ 已有
2. **Symbol级缺口** - 哪些股票在某日缺失 ❌ **缺失**
3. **数据完整性** - 文件大小异常检测 ❌ **缺失**

**建议的检测逻辑：**

```python
def detect_symbol_level_gaps(date: str, data_type: str):
    """检测单日内的symbol级缺口"""
    # 1. 获取应该有的symbol列表
    all_symbols = get_all_active_symbols(date)  # ~5568个

    # 2. 扫描实际文件
    actual_symbols = set()
    for file in glob("*_daily.csv"):
        symbol = file.split("_")[0]
        # 检查文件中是否有该日期的数据
        df = pd.read_csv(file, dtype={'trade_date': str})
        if date in df['trade_date'].values:
            actual_symbols.add(symbol)

    # 3. 计算缺失
    missing_symbols = set(all_symbols) - actual_symbols

    return missing_symbols
```

#### 3.3 "补充缺失数据"功能评估

**当前功能：** `fill_missing_data(missing_dates, data_types)`

**局限性：**
- ✅ 能补充缺失的**整天**数据
- ❌ **无法补充单日内缺失的股票**
- ❌ 补充时仍用逐symbol下载，可能再次触发限流

**用户需求分析：**
- 用户期望：自动补全数据
- 当前实现：手动触发，只能补全日期级缺口
- **不符合需求，建议删除** ✅

---

## 🎯 问题4：删除"补充缺失数据"按钮

### 需要删除的部分

#### 4.1 UI部分

**文件：** `simplified_download_tab.py`

**删除范围：** Line 876-951（约76行）

```python
# ===== 补充缺失数据 =====
with st.expander("🔧 补充缺失数据"):  # ← 整个expander删除
    st.markdown("### 检测并补充缺失的交易日数据")

    # 检测缺失数据按钮
    if st.button("🔍 检测缺失数据"):
        ...

    # 补充按钮
    if st.button("🚀 开始补充 (X天)"):
        ...
```

#### 4.2 后端服务（可选保留）

**文件：** `zservices/data/data_download_web_service.py`

**方法：**
- `check_missing_data()` - Line 404-426
- `detect_missing_dates()` - Line 428-452
- `fill_missing_data()` - Line 454-495

**建议：** ⚠️ **保留代码，只删除UI**

**理由：**
- 可能被其他服务调用
- 可用于定时任务
- 删除后端代码风险高

---

## 💡 改进方案建议

### 方案1：单日全量下载（推荐）

#### 优化目标
- 减少API调用次数
- 避免限流
- 统一写入时机

#### 实现方案

**使用已有的 `trade_date` 模式：**

```python
# 当前流程（逐symbol，慢）
for symbol in all_symbols:  # 5568次API调用
    df = handler.download(symbol=symbol, start_date=..., end_date=...)
    write_to_file(symbol, df)

# 优化后流程（单日全量，快）
for trade_date in trading_dates:  # 每天1次API调用
    df_all = handler.download(trade_date=trade_date)  # ✅ 一次获取全市场
    # df_all 包含所有股票的当日数据

    # 按symbol分组写入
    for symbol, df_sym in df_all.groupby('symbol'):
        write_to_file(symbol, df_sym)
```

**优势：**
- ✅ API调用：5568次 → 1次/天（减少99.98%）
- ✅ 避免限流：1次/天远低于450次/分钟
- ✅ 原子性：整天数据要么全成功，要么全失败
- ✅ 易于检测：检查每天的下载状态即可

**修改点：**
- `generic_tushare_adapter.py` 中DATE_BASED路径
- 优先使用 `trade_date` 模式而非 `symbol` 模式

#### 预期效果

| 指标 | 当前（symbol模式） | 优化后（trade_date模式） |
|-----|------------------|----------------------|
| API调用/天 | 5568次 | 1次 ✅ |
| 触发限流 | 🔴 必然（12分钟/天） | 🟢 不可能 |
| 下载3年时间 | ~155小时 | ~30分钟 ✅ |
| 数据缺口 | 🔴 严重 | 🟢 极少 |
| 文件大小一致性 | ❌ 不一致 | ✅ 基本一致 |

### 方案2：增强错误处理和重试

#### 当前问题

```python
# generic_tushare_adapter.py:282-290
for sym in symbols:
    df = handler.download(...)
    if df is not None:
        symbol_dfs.append((sym, df))
    # ❌ 失败静默跳过，不记录
```

#### 改进建议

```python
failed_symbols = []
for sym in symbols:
    df = handler.download(...)
    if df is not None:
        symbol_dfs.append((sym, df))
    else:
        failed_symbols.append(sym)  # ✅ 记录失败
        logger.warning(f"下载失败: {sym}")

# 重试失败的symbol
if failed_symbols:
    logger.info(f"重试 {len(failed_symbols)} 个失败的股票...")
    time.sleep(60)  # 等待1分钟
    for sym in failed_symbols:
        df = handler.download(...)
        if df is not None:
            symbol_dfs.append((sym, df))
```

### 方案3：批次下载控制

#### 问题
- 当前一次下载所有5568个symbol
- 没有批次控制
- 触发限流后全部失败

#### 改进

```python
def download_symbols_in_batches(symbols, batch_size=100):
    """批次下载，避免限流"""
    all_dfs = []

    for i in range(0, len(symbols), batch_size):
        batch = symbols[i:i+batch_size]
        logger.info(f"下载批次 {i//batch_size + 1}, 股票数: {len(batch)}")

        batch_dfs = []
        for sym in batch:
            df = handler.download(...)
            if df is not None:
                batch_dfs.append((sym, df))

        all_dfs.extend(batch_dfs)

        # 批次间延迟（避免限流）
        if i + batch_size < len(symbols):
            time.sleep(15)  # 每批次间隔15秒

    return all_dfs
```

---

## 🔍 问题2：单日全量下载后统一写入

### 当前策略

**流程：** 下载一个写一个

```python
for sym, df_sym in symbol_dfs:
    _merge_and_write_symbol(sym, df_sym)  # 逐个写入
    total_rows += rows
```

**问题：**
- ⚠️ 如果中途失败，部分写入
- ⚠️ 5568次磁盘I/O
- ⚠️ 难以回滚

### 改进策略：统一写入

#### 方案A：收集全部数据后批量写入

```python
# 1. 下载全部数据（不写入）
all_symbol_dfs = []
failed_symbols = []

for sym in symbols:
    df = handler.download(...)
    if df is not None:
        all_symbol_dfs.append((sym, df))
    else:
        failed_symbols.append(sym)

# 2. 检查完整性
if len(failed_symbols) > 0:
    logger.warning(f"失败 {len(failed_symbols)} 个: {failed_symbols[:10]}")
    # 决定：是否继续写入？还是重试？

# 3. 统一写入（事务性）
if len(all_symbol_dfs) >= len(symbols) * 0.95:  # 95%成功率
    for sym, df_sym in all_symbol_dfs:
        _merge_and_write_symbol(sym, df_sym)
    logger.info(f"✅ 写入完成: {len(all_symbol_dfs)} 个股票")
else:
    logger.error(f"❌ 成功率过低，跳过写入")
```

**优势：**
- ✅ 完整性检查
- ✅ 可以选择是否写入
- ✅ 更容易回滚

**劣势：**
- 🔴 占用内存：5568个DataFrame
- 🟡 失败风险：内存不足

#### 方案B：分批下载+统一写入（推荐）

```python
# 1. 分批下载（100个/批）
batch_size = 100
all_dfs = []

for i in range(0, len(symbols), batch_size):
    batch = symbols[i:i+batch_size]

    # 下载该批次
    batch_dfs = download_batch(batch)

    # 检查批次完整性
    if len(batch_dfs) >= len(batch) * 0.9:  # 90%成功
        all_dfs.extend(batch_dfs)
    else:
        # 重试该批次
        retry_dfs = download_batch(batch)
        all_dfs.extend(retry_dfs)

    time.sleep(15)  # 批次间延迟

# 2. 统一写入
for sym, df in all_dfs:
    _merge_and_write_symbol(sym, df)
```

**优势：**
- ✅ 内存可控（批次大小）
- ✅ 批次级重试
- ✅ 避免限流
- ✅ 渐进式写入

---

## 🔍 问题3：缺口补全机制

### 当前"检测数据缺失"功能

**检测范围：** ❌ **只检测日期级缺口**

```python
# 只能发现：哪些天完全没有数据
missing_dates = ["2025-10-15", "2025-10-20"]  # 整天缺失

# 无法发现：某天只有部分股票数据
# 例如：2025-10-30只下载了3000个股票，缺失2568个
```

### 改进建议

#### 方案A：Symbol级缺口检测（推荐）

```python
def detect_symbol_gaps(start_date, end_date):
    """检测symbol级别的数据缺口"""
    gaps = {}

    # 获取所有应有的股票
    all_symbols = get_all_symbols()

    # 逐日检查
    for trade_date in get_trading_dates(start_date, end_date):
        missing_in_date = []

        for symbol in all_symbols:
            file_path = f"{symbol}_daily.csv"

            # 检查文件是否存在
            if not file_path.exists():
                missing_in_date.append(symbol)
                continue

            # 检查文件中是否有该日期
            df = pd.read_csv(file_path, dtype={'trade_date': str})
            if trade_date not in df['trade_date'].values:
                missing_in_date.append(symbol)

        if missing_in_date:
            gaps[trade_date] = missing_in_date

    return gaps  # {"2025-10-30": ["000001.SZ", ...]}
```

#### 方案B：文件大小异常检测

```python
def detect_abnormal_file_sizes():
    """检测文件大小异常（可能的数据不完整）"""
    sizes = []
    for file in glob("*_daily.csv"):
        sizes.append((file, os.path.getsize(file)))

    # 计算中位数和标准差
    median_size = statistics.median([s for _, s in sizes])
    std_size = statistics.stdev([s for _, s in sizes])

    # 找出异常小的文件
    abnormal = []
    threshold = median_size - 2 * std_size  # 小于中位数-2倍标准差

    for file, size in sizes:
        if size < threshold:
            abnormal.append((file, size, median_size))

    return abnormal
```

#### 方案C：自动补全（推荐）

**集成到下载流程：**

```python
def download_single_day_with_validation(date, data_types):
    """下载单日数据并验证完整性"""
    # 1. 下载
    result = download_single_day(date, data_types)

    # 2. 验证完整性
    if data_type == DataType.STOCK:
        all_symbols = get_all_symbols()
        downloaded_symbols = get_downloaded_symbols_for_date(date)

        missing = set(all_symbols) - downloaded_symbols

        # 3. 自动补全缺失的symbol
        if missing and len(missing) <= 100:  # 缺失不多时
            logger.info(f"发现 {len(missing)} 个缺失股票，自动补全...")
            for sym in missing:
                df = handler.download(symbol=sym, trade_date=date)
                if df is not None:
                    _merge_and_write_symbol(sym, df)

    return result
```

---

## 🗑️ 问题4：删除"补充缺失数据"功能

### 需要删除的UI代码

**文件：** `zui/pages/data_management_page_modules/simplified_download_tab.py`

**删除部分：**

```python
# Line 876-951 (76行)
# ===== 补充缺失数据 =====
with st.expander("🔧 补充缺失数据"):
    st.markdown("### 检测并补充缺失的交易日数据")

    # 检测缺失数据
    if st.button("🔍 检测缺失数据 / Check Missing Data", key="check_missing"):
        ...

    # 补充按钮
    if "missing_data_info" in st.session_state:
        ...
        if st.button("🚀 开始补充 (X天) / Start Filling"):
            ...

    st.caption("💡 补充功能最多支持10天，超过请使用初始数据下载")
```

### 保留的后端代码（不删除）

**文件：** `zservices/data/data_download_web_service.py`

> 说明：本文档在 2025-11 编写时仍以 `check_missing_data` / `fill_missing_data` 为缺口检测入口；
> 这些接口已在 2025-12-10 被 `check_recent_gaps` / `fill_recent_gaps` 所取代，以上内容按最新实现修订。

---

## 📊 完整评估总结

### 问题1：数据缺口产生原因

| 原因 | 严重程度 | 证据 |
|-----|---------|------|
| **API限流触发** | 🔴 高 | 5568次调用 >> 450次/分钟限制 |
| **错误静默处理** | 🔴 高 | 失败返回None，无告警 |
| **无重试机制** | 🔴 高 | 单次失败即跳过 |
| **无批次控制** | 🔴 高 | 一次性请求所有symbol |
| **下载时间过长** | 🟡 中 | 理论需155小时，实际12小时 |

**结论：** 缺口主要由**API限流**和**错误静默处理**导致

### 问题2：写入策略改进

**当前策略：** ❌ 逐symbol下载+写入

**推荐策略：** ✅ 单日全量下载+分批写入

**实现方式：**
- 使用已有的 `trade_date` 模式
- 单次API调用获取全市场数据
- 按symbol分组后写入

**预期效果：**
- 下载时间：155小时 → 30分钟（减少99.7%）
- API调用：750天 * 5568次 → 750次（减少99.98%）
- 文件大小：基本一致（都包含~750行）

### 问题3：缺口检测补全

**当前机制：** ⚠️ 只检测日期级缺口

**改进建议：**
1. **Symbol级检测** - 检测单日内缺失的股票
2. **文件大小检测** - 异常小的文件标记
3. **自动补全** - 下载后立即验证并补全
4. **删除手动补全UI** - 改为自动化

### 问题4：删除"补充缺失数据"按钮

**需删除：** ✅ UI部分（76行代码）

**需保留：** ✅ 后端服务（可能被其他地方调用）

**位置：**
- 删除：`simplified_download_tab.py` Line 876-951
- 保留：`data_download_web_service.py` 后端方法

---

## 🎯 推荐实施顺序

### 优先级P0（立即）
1. **删除UI按钮** - 76行代码，1小时
2. **文档说明** - 更新用户指南

### 优先级P1（本周）
1. **优化为trade_date模式** - 减少API调用99.98%
2. **增强错误日志** - 记录失败的symbol
3. **添加重试机制** - symbol级重试

### 优先级P2（下周）
1. **Symbol级缺口检测** - 新增检测逻辑
2. **自动补全机制** - 下载后验证
3. **文件大小监控** - 告警异常

---

**评估完成时间：** 2025-11-04
**建议：** 立即删除UI，优化下载策略
**预期效果：** 下载时间减少99.7%，缺口基本消除
