# 每日工作流程时序分析

**创建时间**: 2025-10-14 20:50
**问题**: OpponentAnalyzer什么时候分析？每日工作流程如何编排？

---

## 🔍 现状调研

### 1. 当前数据更新调度

#### DataUpdateScheduler默认配置
```python
# zservices/jobs/data_update_scheduler.py:80-83
{
    "share_capital_update": "0 7 * * *",        # 每日7:00
    "daily_basic_update": "0 18 * * 1-5",       # 工作日18:00
    "stock_price_update": "0 16 * * 1-5",       # 工作日16:00
    "news_data_update": "0 */6 * * *",          # 每6小时
}
```

#### config/data_update_schedule.json配置
```json
{
  "daily_schedule": {
    "start_time": "17:30",  # ⭐ 整体启动时间
    "timezone": "Asia/Shanghai"
  },
  "schedules": [
    {
      "name": "major_indices_update",
      "time_window": "16:10-16:15"  # 指数数据
    },
    {
      "name": "full_market_daily_update",
      "time_window": "16:00-17:00"  # 日线数据
    },
    {
      "name": "full_market_fund_flow",
      "time_window": "16:20-16:40"  # 资金流向
    }
  ]
}
```

### 2. 选股调度现状

**❌ 未发现选股定时任务**

搜索结果：
- ❌ 无`StockSelector`的定时调度配置
- ❌ 无每日选股的cron任务
- ❌ 无交易信号生成的定时任务

**结论**: 选股流程目前是**手动触发**或**回测时调用**，**没有生产环境的每日自动选股**。

---

## ⚠️ 问题识别

### 问题1: 时间配置不一致

| 位置 | 股价更新时间 | 冲突 |
|------|-------------|------|
| DataUpdateScheduler代码 | 16:00 | ⚠️ |
| data_update_schedule.json | 16:00-17:00 | ⚠️ |
| data_update_schedule.json | 17:30（整体启动） | ⚠️ 矛盾 |

**问题**: `start_time: 17:30`与具体任务时间`16:00-17:00`矛盾。

### 问题2: 缺少选股调度

**现状**: 数据下载有调度，但**选股/分析/决策流程无调度**。

**影响**:
- ❌ 无法自动生成每日交易信号
- ❌ OpponentAnalyzer无明确调用时机
- ❌ 系统无法自动化运行

### 问题3: OpponentAnalyzer位置不明确

**问题**: OpponentAnalyzer应该在选股**前**还是**后**运行？

- 方案A: 选股前分析（批量分析候选股池）
- 方案B: 选股时分析（按需分析）
- 方案C: 选股后分析（验证选股结果）

---

## 🎯 理想的每日工作流程

### 完整时序编排

```
【收盘】15:00
    ↓
【阶段1: 数据采集】15:30-16:30
    ├─ 15:30-15:35: 指数数据下载（主要指数）
    ├─ 15:35-16:15: 全市场K线数据下载（5000+股票）
    └─ 16:15-16:30: 资金流向数据下载

    ↓
【阶段2: 数据准备】16:30-17:00
    ├─ 16:30-16:40: StockPoolManager更新（筛选非垃圾股）
    │   输出: 2000-3000只股票
    ├─ 16:40-16:50: FundamentalAnalyzer批量评分（基本面筛选）
    │   输出: 100-450只候选股
    └─ 16:50-17:00: 数据质量检查

    ↓
【阶段3: 对手盘分析】17:00-17:15 ⭐ OpponentAnalyzer在此
    ├─ 17:00-17:10: 批量分析候选股（100-450只）
    │   分析对手盘意图、主力行为
    └─ 17:10-17:15: 生成对手盘报告
    │   输出: 每只股票的对手盘评级

    ↓
【阶段4: 智能选股】17:15-17:30
    ├─ 17:15-17:20: MarketEnvJudge判断市场环境
    ├─ 17:20-17:25: StockSelector综合选股
    │   输入: 候选股 + 基本面评分 + 对手盘分析
    │   输出: Top 20只股票
    └─ 17:25-17:30: RiskManager风险评估

    ↓
【阶段5: 策略决策】17:30-17:45
    ├─ 17:30-17:35: StrategyArbiter权重分配
    ├─ 17:35-17:40: 生成交易信号
    └─ 17:40-17:45: 保存结果、发送通知

    ↓
【完成】17:45
    输出: 明日交易计划
```

---

## 💡 OpponentAnalyzer的最佳时机

### 建议: **阶段3（17:00-17:15）**

**理由**:

1. ✅ **数据依赖满足**
   - 前置：K线、资金流向、基本面数据已就绪
   - 后续：为选股提供对手盘评级

2. ✅ **时间充裕**
   - 分析100-450只候选股
   - 预估: 250只 × 2秒/只 = 8-10分钟

3. ✅ **逻辑清晰**
   ```
   基本面筛选 → 对手盘验证 → 综合选股
   （量化指标） （市场博弈） （智能决策）
   ```

4. ✅ **可缓存优化**
   - 分析结果存MongoDB
   - 下次选股直接读取

### 不建议的方案

❌ **选股时按需分析**（原方案）
- 问题: 选股时实时分析，延长选股时间
- 影响: 17:15-17:30只有15分钟，时间紧张

❌ **选股后验证分析**
- 问题: 太晚，无法影响选股决策
- 影响: 对手盘信息无法利用

---

## 📋 调度配置方案

### 方案A: 扩展DataUpdateScheduler（推荐）

```python
# zservices/jobs/data_update_scheduler.py

class DataUpdateTaskType(Enum):
    # 现有任务
    SHARE_CAPITAL = "share_capital_update"
    DAILY_BASIC = "daily_basic_update"
    STOCK_PRICE = "stock_price_update"
    NEWS_DATA = "news_data_update"

    # 新增任务
    STOCK_POOL_UPDATE = "stock_pool_update"          # 股票池更新
    FUNDAMENTAL_ANALYSIS = "fundamental_analysis"     # 基本面分析
    OPPONENT_ANALYSIS = "opponent_analysis"           # 对手盘分析 ⭐
    STOCK_SELECTION = "stock_selection"               # 智能选股
    SIGNAL_GENERATION = "signal_generation"           # 信号生成

# 调度配置
schedule_config = {
    # 阶段1: 数据采集
    "stock_price_update": "30 15 * * 1-5",      # 15:30

    # 阶段2: 数据准备
    "stock_pool_update": "30 16 * * 1-5",       # 16:30
    "fundamental_analysis": "40 16 * * 1-5",    # 16:40

    # 阶段3: 对手盘分析 ⭐
    "opponent_analysis": "0 17 * * 1-5",        # 17:00

    # 阶段4: 智能选股
    "stock_selection": "15 17 * * 1-5",         # 17:15

    # 阶段5: 策略决策
    "signal_generation": "30 17 * * 1-5",       # 17:30
}
```

### 方案B: 创建独立的TradingScheduler

```python
# zservices/jobs/trading_scheduler.py（新建）

class TradingScheduler:
    """交易流程调度器（选股、分析、决策）"""

    def __init__(self):
        self.scheduler = BackgroundScheduler()
        self._setup_daily_workflow()

    def _setup_daily_workflow(self):
        # 16:30 更新股票池
        self.scheduler.add_job(
            self._update_stock_pool,
            CronTrigger(hour=16, minute=30),
            id="update_stock_pool"
        )

        # 16:40 基本面分析
        self.scheduler.add_job(
            self._fundamental_analysis,
            CronTrigger(hour=16, minute=40),
            id="fundamental_analysis"
        )

        # 17:00 对手盘分析 ⭐
        self.scheduler.add_job(
            self._opponent_analysis,
            CronTrigger(hour=17, minute=0),
            id="opponent_analysis"
        )

        # 17:15 智能选股
        self.scheduler.add_job(
            self._stock_selection,
            CronTrigger(hour=17, minute=15),
            id="stock_selection"
        )

        # 17:30 生成信号
        self.scheduler.add_job(
            self._signal_generation,
            CronTrigger(hour=17, minute=30),
            id="signal_generation"
        )
```

---

## 🔧 实施建议

### 推荐: **方案A（扩展DataUpdateScheduler）**

**理由**:
1. ✅ 统一调度体系（符合用户要求）
2. ✅ 复用现有基础设施（重试、监控、历史）
3. ✅ 避免创建新的调度器（防止脑裂）

**实施步骤**:
1. 扩展`DataUpdateTaskType`枚举
2. 实现`_update_opponent_analysis_data()`方法
3. 添加cron配置`"opponent_analysis": "0 17 * * 1-5"`
4. 实现其他业务任务（股票池更新、选股、信号生成）

---

## ❓ 待确认问题

### 问题1: 当前有选股定时任务吗？

**调研结果**: ❌ 没有

**影响**:
- 如果没有，OpponentAnalyzer即使添加了调度，也无人消费结果
- 需要先实现完整的选股调度流程

### 问题2: 生产环境如何运行？

**可能情况**:
- A. 手动运行选股脚本？
- B. 外部cron触发？
- C. 目前仅用于回测，未上生产？

### 问题3: 是否需要实时选股？

**场景区分**:
- 每日选股: 17:00执行（对手盘分析有意义）
- 实时选股: 盘中任意时间（对手盘分析可能过时）

---

## 🎯 总结与建议

### 现状问题:
1. ❌ 数据更新有调度，业务流程无调度
2. ❌ OpponentAnalyzer无明确调用时机
3. ❌ 配置文件时间设置矛盾

### 建议方案:

**短期（立即）**:
1. ✅ 在DataUpdateScheduler添加OpponentAnalyzer任务
2. ✅ 调度时间: 每日17:00（工作日）
3. ✅ 分析对象: 基本面筛选后的100-450只候选股

**中期（1-2周）**:
1. ✅ 实现完整的每日选股调度流程
2. ✅ 添加股票池更新、基本面分析的定时任务
3. ✅ 统一所有调度到DataUpdateScheduler

**长期（1个月）**:
1. ✅ 添加Web管理界面，可视化查看每日流程
2. ✅ 添加告警机制（任务失败/超时）
3. ✅ 性能优化（并行分析、缓存）

---

## 📝 下一步行动

**请用户确认**:

1. **OpponentAnalyzer调度时间**: 每日17:00（工作日）可以吗？
2. **分析范围**: 基本面筛选后的候选股（100-450只）？
3. **是否需要同时实现选股调度**？还是仅添加OpponentAnalyzer？
4. **生产环境现状**: 目前如何运行选股流程？

确认后立即实施！
