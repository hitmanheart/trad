# 缺口检测机制现状分析（2025-11-04 快照）

## 用户问题

"定时缺口检测是什么时候执行？前面是你设计的每天凌晨检测过去7天的股票日线数据缺口，应该已经有代码实现。如果没有实现也没关系，看看你说的定时缺口检测是什么机制，能实现缺口的检测和发现就行。"

## 核心答案

**当前系统的缺口检测机制**：

### 1. 现有机制：集成在数据更新流程中

**执行时机**：每日 **17:30** （而非凌晨）

**实现位置**：`zservices/jobs/unified_data_download_job.py` - `execute_daily_data_update()`

```python
def execute_daily_data_update(...):
    """执行每日数据更新（增量更新10种数据类型）

    这是统一的入口函数，可被以下方式调用：
    1. 定时任务（每日17:30）
    2. 手工按钮（UI触发）
    """

    # ========== 阶段1: 缺口分析 ==========
    from zservices.data.core.gap_detector import GapDetector

    detector = GapDetector(MetadataManager())

    # 检测股票日线缺口（近3年）
    stock_res = detector.detect_gaps(
        data_type=DataType.STOCK,
        symbols=stock_symbols,
        start_date=start_yyyymmdd,  # 3年前
        end_date=end_yyyymmdd,      # 今天
    )

    # 检测指数日线缺口（近3年）
    index_res = detector.detect_gaps(
        data_type=DataType.INDEX_DAILY,
        symbols=index_symbols,
        start_date=start_yyyymmdd,
        end_date=end_yyyymmdd,
    )

    # ========== 阶段2: 数据下载（含缺口补全）==========
    # ... 下载逻辑 ...
```

**检测范围**：
- **时间范围**：近 **3 年**（而非7天）
- **数据类型**：股票日线、指数日线

**触发方式**：
1. **定时触发**：每日17:30（通过 `DataUpdateScheduler` 的 `daily_workflow` 任务）
2. **手动触发**：数据管理页面的"手动触发当日更新"按钮

---

## 2. 缺口检测能力：GapDetector

**核心类**：`zservices/data/core/gap_detector.py` - `GapDetector`

### 2.1 检测策略

**策略A：连续时间序列检测**
- 检测每个标的（股票/指数）在指定时间范围内的交易日数据是否完整
- 考虑股票上市日期（通过 `stock_basic` 的 `list_date` 字段）

### 2.2 缺口类型

1. **前缺口**：元数据记录的起始日期 > 请求的起始日期
   - 例如：请求 2022-01-01 ~ 2025-11-04，但实际数据从 2023-01-01 开始
   - 缺失：2022-01-01 ~ 2022-12-31

2. **中缺口**：元数据记录的时间范围内有缺失的交易日
   - 例如：2023-03-15 ~ 2023-03-20 期间缺失 2023-03-17 的数据

3. **后缺口**：元数据记录的结束日期 < 请求的结束日期
   - 例如：请求 2022-01-01 ~ 2025-11-04，但实际数据到 2025-10-30
   - 缺失：2025-10-31 ~ 2025-11-04

### 2.3 输出结果

```python
@dataclass
class GapAnalysisResult:
    data_type: DataType
    total_symbols: int          # 总标的数
    total_gaps: int             # 总缺口数
    gaps: list[DataGap]         # 缺口列表（含symbol、日期范围、缺口天数）
    estimated_volume_mb: float  # 预估总数据量
    estimated_time_minutes: float  # 预估总下载时间
    gate_decision: GateDecision # PASS/WARN/BLOCK
    gate_message: str           # Gate消息
```

### 2.4 Gate决策

- **PASS**：缺口数量可接受（< 阈值）
- **WARN**：缺口数量较多，需要关注
- **BLOCK**：缺口数量过多，建议暂停下游任务

---

## 3. 补全机制

### 3.1 实时补全（P2优化）

在下载过程中，如果发现单日数据不完整（缺失 ≤ 100个），立即补全。

**实现位置**：`zservices/data/adapters/generic_tushare_adapter.py`

```python
# 下载单日全量股票数据
df = handler.download(data_type=DataType.STOCK, trade_date=day)

# 完整性验证
if downloaded_count < expected_count * 0.9:
    missing_count = expected_count - downloaded_count

    # 自动补全（缺失<=100个时）
    if missing_count <= 100:
        for sym in missing_symbols:
            df_补全 = handler.download(symbol=sym, start_date=day, end_date=day)
            # 合并到主数据
```

### 3.2 批量补全（设计中，未完全实现）

在缺口检测后，如果发现大量缺口（> 100个），应该触发批量补全任务。

**当前状态**：
- ✅ **缺口检测**：已实现（`GapDetector`）
- ❓ **自动补全**：部分实现（实时补全 ≤ 100个）
- ❌ **批量补全**：未明确实现（缺口检测后的自动补全流程）

---

## 4. 定时任务配置

### 4.1 当前已有的定时任务

`zservices/jobs/data_update_scheduler.py` - `DataUpdateSchedulerConfig.schedule_config`

```python
self.schedule_config = {
    "daily_basic_update": "0 18 * * 1-5",      # 工作日18点更新基本面数据
    "stock_price_update": "0 16 * * 1-5",      # 工作日16点更新股价数据（统一缺口检测 + 多数据类型下载，含 SHARE_CAPITAL）
    "news_data_update": "0 */6 * * *",         # 每6小时更新新闻数据
    "daily_workflow": "30 17 * * 1-5",         # 每日17:30启动完整工作流（✅ 包含缺口检测）
    "weekly_redownload": "0 3 * * 6",          # 每周六凌晨3点重下载当周数据
    "monthly_trading_calendar_update": "0 5 1 * *",  # 每月1日05:00刷新交易日历（接入 refresh_trading_calendar）
}
```

**关键任务**：
- **`daily_workflow`**：每日17:30启动，包含缺口检测（近3年）+ 数据下载

### 4.2 缺少的"每天凌晨检测过去7天"任务

**当前系统中没有独立的"每天凌晨检测过去7天"的定时任务**。

用户提到的这个设计可能是：
1. **之前的设计计划**，但未实施
2. **与当前机制的混淆**：当前是"每日17:30检测近3年"

---

## 5. 机制对比

| 维度 | 用户预期（凌晨检测7天） | 当前实现（17:30检测3年） |
|------|----------------------|----------------------|
| **执行时间** | 凌晨（例如2:00 AM） | 每日17:30（市场收盘后） |
| **时间范围** | 过去7天 | 近3年 |
| **执行频率** | 每日 | 每日 |
| **触发方式** | 独立定时任务 | 集成在数据更新流程中 |
| **补全动作** | 自动补全缺口 | 实时补全（≤100个），批量补全未完全实现 |

---

## 6. 当前机制的优劣

### 6.1 优势

1. **集成度高**：缺口检测与数据下载集成，流程顺畅
2. **覆盖范围广**：检测近3年数据，不遗漏历史缺口
3. **实时补全**：下载过程中自动补全小规模缺失（≤100个）
4. **时机合理**：17:30市场收盘后，数据稳定时检测

### 6.2 劣势

1. **时效性略差**：17:30才检测，而非凌晨
2. **范围过大**：检测近3年可能耗时较长（尽管有Gate决策控制）
3. **批量补全未完全实现**：大规模缺口（>100个）只记录，不自动补全

---

## 7. 建议优化方案

### 7.1 方案A：保持现状 + 增强批量补全

**保持现有机制**：每日17:30检测近3年

**增强补全能力**：
```python
# 在 execute_daily_data_update() 中
if stock_res.total_gaps > 0:
    # 如果缺口数量 > 阈值，触发批量补全
    if stock_res.total_gaps <= 1000:  # 可配置阈值
        logger.info(f"发现 {stock_res.total_gaps} 个缺口，启动批量补全...")
        for gap in stock_res.gaps:
            # 调用下载服务补全缺口
            pass
    else:
        # 缺口过多，发送告警
        logger.error(f"缺口过多 {stock_res.total_gaps}，需人工介入")
```

### 7.2 方案B：新增独立的凌晨缺口检测任务

**新增定时任务**：每天凌晨2:00检测过去7天

```python
self.schedule_config = {
    # ... 现有配置 ...
    "gap_detection_daily": "0 2 * * *",  # 每天凌晨2点检测过去7天
}
```

**实现逻辑**：
```python
elif job_name == "gap_detection_daily":
    from datetime import timedelta
    today = datetime.now()
    start_date = (today - timedelta(days=7)).strftime("%Y%m%d")
    end_date = today.strftime("%Y%m%d")

    # 调用 GapDetector
    detector = GapDetector(MetadataManager())
    result = detector.detect_gaps(
        data_type=DataType.STOCK,
        symbols=symbols,
        start_date=start_date,
        end_date=end_date,
    )

    # 自动补全缺口
    if result.total_gaps > 0:
        for gap in result.gaps:
            # 调用下载服务补全
            pass
```

### 7.3 方案推荐

**推荐方案A**（保持现状 + 增强补全）：
1. **避免重复检测**：17:30已经检测近3年（含过去7天），无需凌晨再检测
2. **简化架构**：减少定时任务数量，降低维护成本
3. **重点优化**：补全能力是关键，而非检测时机

---

## 8. 总结

### 8.1 当前机制

- ✅ **已实现**：每日17:30检测近3年数据缺口（集成在数据更新流程中）
- ✅ **已实现**：实时完整性验证 + 自动补全（≤100个）
- ❌ **未实现**：批量补全机制（大规模缺口自动补全）
- ❌ **未实现**：独立的"每天凌晨检测过去7天"定时任务

### 8.2 用户预期的"凌晨检测7天"

**当前系统中不存在此机制**，但现有的"17:30检测近3年"机制已覆盖此需求（过去7天包含在近3年中）。

### 8.3 核心价值

**现有机制能够实现缺口的检测和发现**：
1. **检测能力**：✅ 完全实现（`GapDetector`）
2. **发现机制**：✅ 定时检测（每日17:30）+ 手动触发（UI按钮）
3. **补全能力**：⚠️ 部分实现（实时补全 ≤ 100个，批量补全未完全实现）

---

## 修复日期

2025-11-04
