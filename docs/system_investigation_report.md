# 系统调研报告 - 现状与优化方向

> 口径更新（2026-01-08）：DoubleLayerArbitrator（legacy）已删除；双层仲裁思想迁移到 TradingPlanGenerationService（team pipeline）。
> 本文档为历史调研记录，若与代码事实冲突，以 `README.md`、`docs/architecture/PROJECT_CONTRACTS.md` 与代码事实为准。


**调研日期**: 2025-10-18
**调研人**: Claude Code
**调研目的**: 评估现有实现，避免重复开发，完善缺失功能

---

## 📋 调研发现总结

### ✅ 已实现的核心功能

#### 1. TuShare限流配置
**发现位置**: `config/data_update_schedule.json`

```json
{
  "global_settings": {
    "rate_limit": 480,  // 每分钟480次，符合5000积分权限
    "max_retries": 3,
    "retry_delay_seconds": 20
  }
}
```

**结论**:
- ✅ **配置正确**: 480次/分钟，符合官网5000积分权限限制
- ✅ **非并发问题**: 是全局限流，不是单线程200次
- ⚠️ **建议**: 可以适当提高到490次/分钟，留10次缓冲

---

#### 2. 数据更新计划
**发现位置**: `config/data_update_schedule.json`

```json
{
  "daily_schedule": {
    "start_time": "17:30",           // 17:30开始
    "retry_interval_minutes": 30,
    "max_daily_retries": 5,
    "timezone": "Asia/Shanghai",
    "enabled": true
  },

  "schedules": [
    {
      "name": "full_market_daily_update",
      "data_type": "stock_daily",
      "time_window": "16:00-17:00",  // 16:00-17:00下载日线
      "priority": "high"
    },
    {
      "name": "full_market_fund_flow",
      "data_type": "moneyflow",
      "time_window": "16:20-16:40",  // 16:20-16:40下载资金流
      "priority": "high"
    }
  ]
}
```

**结论**:
- ✅ **已有完整的时间表**: 16:00-17:00数据下载，17:30开始正式处理
- ✅ **优先级设计**: high/medium/low三级优先级
- ⚠️ **缺失**: 没有看到"生成次日操作计划"的调度任务

---

#### 3. 交易计划生成器
**发现位置**: `strategies/planner.py` (231行)

**现有实现**:
```python
class Planner:
    def generate_plan(self, signals, portfolio) -> dict:
        """生成交易计划

        输出:
        {
            "orders": [
                {
                    "symbol": str,
                    "action": "buy" | "sell",
                    "position_change": float,  // 仓位变化
                    "value": float,            // 订单价值
                    "transaction_cost": float,
                    "priority": float,
                    "batch": int,              // 执行批次
                    "execution_order": int     // 执行顺序
                }
            ],
            "total_value": float,
            "status": "success" | "risk_blocked" | "no_signals"
        }
        """
```

**评估**:
- ✅ **基础框架存在**: 有订单生成、风险检查、执行优化
- ❌ **功能不完善**:
  1. **缺少清仓/减仓/换仓等复杂操作**
  2. **没有止盈止损点计算**
  3. **没有仓位比例管理**
  4. **没有考虑当前持仓和可用资金**
  5. **没有生成人类可读的操作说明**

---

#### 4. WEB界面页面
**发现位置**: `zui/page_factory.py`

**已注册页面**:
```python
available_pages = {
    "data_management": "Data Management",         # 数据管理
    "stock_pool_stats": "Stock Pool Stats",       # 股票池统计
    "news_policy_training": "News Policy Training", # 新闻训练
    "backtest_training": "Backtest Training",     # 回测训练
    "system_overview": "System Overview",         # 系统概览
    "background_service": "Background Service",   # 后台服务
    "alert_center": "Alert Center",               # 告警中心
    "evolution_monitoring": "Evolution Monitoring", # 进化监控
    "opponent_analyzer": "Opponent Analyzer",     # 对手分析
    "system_introspection": "System Introspection" # 系统内省
}
```

**评估**:
- ✅ **有10个功能页面**: 覆盖数据、训练、监控等
- ❌ **缺失关键页面**: **没有"交易决策/操作计划"页面** ⚠️
- ❌ **缺失持仓管理页面**: 没有当前持仓、资金状况的展示

---

#### 5. 信号融合机制
**发现位置（更新）**: legacy DoubleLayerArbitrator 已删除；请以 `zservices/trading/trading_plan_generation_service.py` 为准

**搜索结果**:
- ⚠️ **已更新**: legacy DoubleLayerArbitrator 已删除（git rm）；双层仲裁能力迁移到 canonical team pipeline
- ⚠️ **需要查看详细实现**: 评估是否需要优化

---

#### 6. 决策流程设计
**发现位置**: `README.md`, `DESIGN.md`

**需要查看**:
- README中是否有决策流程说明
- 是否与代码现状一致

---

## ❌ 确认的缺失功能

### 1. 完整的交易决策计划生成器 (高优先级)

**需要实现**:
```python
class TradingDecisionEngine:
    """交易决策引擎 - 生成完整的次日操作计划"""

    def generate_daily_plan(
        self,
        date: str,
        current_portfolio: Portfolio,  # 当前持仓
        available_cash: float,          # 可用资金
        signals: dict,                  # 所有信号源
        market_env: MarketEnvironment,  # 市场环境
        opponent_analysis: dict,        # 对手分析
        fund_behavior: dict             # 资金行为
    ) -> DailyTradingPlan:
        """
        生成次日操作计划

        包含:
        1. 清仓列表 (CLEAR)
        2. 减仓列表 (REDUCE)
        3. 增仓列表 (ADD)
        4. 换仓列表 (SWAP)
        5. 新建仓列表 (NEW)
        6. 持有列表 (HOLD)
        7. 每只股票的止盈止损点
        8. 每只股票的仓位比例建议
        9. 风险提示和总结
        10. 人类可读的操作说明
        """
```

---

### 2. WEB操作计划输出页面 (高优先级)

**需要新建**: `zui/pages/trading_plan_page.py`

**功能需求**:
```
页面标题: 📋 次日操作计划

【市场环境】
- 环境类型: 震荡市
- 波动率: 中等
- 建议操作: 谨慎加仓

【资金状况】
- 总资产: ¥1,000,000
- 可用现金: ¥300,000
- 持仓市值: ¥700,000
- 当前仓位: 70%
- 建议仓位: 65% (建议减仓5%)

【操作建议】(共12只)

清仓 (2只):
┌────────────────────────────────────┐
│ 000002.SZ 万科A                    │
│ 当前仓位: 15% (¥150,000)           │
│ 操作: 全部卖出                      │
│ 理由: 主力出货中期,风险高           │
│ 预期卖出价: ¥15.20                 │
│ 预期收回: ¥152,000                 │
└────────────────────────────────────┘

减仓 (1只):
┌────────────────────────────────────┐
│ 600000.SH 浦发银行                 │
│ 当前仓位: 20% (¥200,000)           │
│ 操作: 减仓至10%                     │
│ 理由: 短期涨幅过大,获利了结         │
│ 卖出金额: ¥100,000                 │
│ 剩余仓位: 10% (¥100,000)           │
│ 止盈: ¥19.50 | 止损: ¥16.80       │
└────────────────────────────────────┘

增仓 (2只):
┌────────────────────────────────────┐
│ 000001.SZ 平安银行                 │
│ 当前仓位: 10% (¥100,000)           │
│ 操作: 增仓至20%                     │
│ 理由: 主力吸筹后期,即将拉升         │
│ 买入金额: ¥100,000                 │
│ 建议价位: ¥10.50 - ¥11.00         │
│ 止盈: ¥13.50 | 止损: ¥9.80        │
└────────────────────────────────────┘

新建仓 (3只):
[同上格式...]

持有 (4只):
[简化显示,只显示股票代码和止盈止损更新]
```

---

### 3. 信号融合优化 (中优先级)

**现状（更新）**: legacy double_layer_arbitration.py 已删除；双层仲裁能力以 TradingPlanGenerationService（team pipeline）为准

**待实现**:
- 机器学习权重优化
- 信号质量评估
- 自适应融合策略

---

### 4. 持仓管理页面 (中优先级)

**需要新建**: `zui/pages/portfolio_management_page.py`

**功能**:
- 当前持仓一览
- 持仓盈亏统计
- 仓位分布饼图
- 行业集中度
- 每日资金变动曲线

---

## 🎯 立即执行的优化任务

### Phase 1: 核心功能补全 (本次会话)

#### Task 1: 完善交易决策计划生成器
**文件**: `strategies/trading_decision_engine.py` (新建)

**核心类**:
```python
class TradingDecisionEngine:
    """交易决策引擎"""

    def __init__(self):
        self.planner = Planner()  # 复用现有Planner
        self.signal_fusion_engine = None  # 信号融合引擎
        self.risk_manager = None

    def generate_daily_plan(self, ...) -> DailyTradingPlan:
        """生成次日完整操作计划"""

        # 1. 信号融合
        fused_signals = self._fuse_signals(...)

        # 2. 分析当前持仓
        position_analysis = self._analyze_current_positions(...)

        # 3. 生成操作建议
        operations = self._generate_operations(...)

        # 4. 计算止盈止损
        stop_levels = self._calculate_stop_levels(...)

        # 5. 风险检查
        risk_check = self._check_risk(...)

        # 6. 生成报告
        return self._generate_report(...)
```

---

#### Task 2: 新增WEB操作计划页面
**文件**: `zui/pages/trading_plan_page.py` (新建)

**实现**:
```python
def render_trading_plan():
    """渲染交易计划页面"""

    st.title("📋 次日操作计划")

    # 日期选择
    plan_date = st.date_input("计划日期", ...)

    # 生成计划按钮
    if st.button("生成操作计划"):
        with st.spinner("正在分析..."):
            plan = generate_plan_for_date(plan_date)
            st.session_state.current_plan = plan

    # 显示计划
    if "current_plan" in st.session_state:
        _render_plan_details(st.session_state.current_plan)
```

**注册到page_factory**:
```python
# 在zui/page_factory.py中添加
self._register_lazy_page(
    "trading_plan",
    "zui.pages.trading_plan_page",
    "render_trading_plan"
)
```

---

#### Task 3: 信号融合优化
**文件**: `strategies/signal_fusion/` (新建目录)

**实现**:
```
strategies/signal_fusion/
├── __init__.py
├── weight_learning_engine.py      # 权重学习
├── signal_quality_assessor.py     # 质量评估
├── adaptive_fusion_strategy.py    # 自适应融合
└── fusion_performance_tracker.py  # 性能追踪
```

---

## 📝 下一步行动

1. ✅ **立即开始Task 1**: 实现 `TradingDecisionEngine`
2. ✅ **立即开始Task 2**: 实现 `trading_plan_page.py`
3. ⏭️ **后续Task 3**: 优化信号融合机制

---

## 🔍 需要进一步调研的问题

1. **README中的决策流程**: 需要查看是否有更详细的设计文档
2. **双层仲裁（更新）**: legacy double_layer_arbitration.py 已删除；后续优化应面向 canonical team pipeline（TradingPlanGenerationService + TradeGate facts）
3. **训练计划**: 需要了解训练频率和调度
4. **增量下载实现**: 确认是否已完整实现

---

**END OF REPORT**
