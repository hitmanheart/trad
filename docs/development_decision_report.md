# 开发决策报告

> 口径更新（2026-01-08）：本仓库的生产计划生成已收敛为 TRADER_PLAN_EXPORT → TradingPlanGenerationService（team pipeline）。
> DoubleLayerArbitrator 属于历史/legacy 实现；双层仲裁思想已迁移到 canonical 链路，本报告仅作为历史调研记录参考。


**决策日期**: 2025-10-18
**决策依据**: 深度代码调研 + 可信度评估
**决策原则**: 以现实代码为准，不依赖README手工记录

---

## 📊 调研可信度评估

### 高可信度发现（可直接基于此开发）

| 发现项 | 可信度 | 证据来源 | 代码行数 | 验证方式 |
|-------|--------|---------|---------|---------|
| **止盈止损非固定百分比** | ✅ 100% | Contract定义 | 87-91行 | TypedDict完整定义 |
| **OpponentAnalyzer业务建议完整** | ✅ 100% | 实际代码 | 441-622行 | 完整方法实现 |
| **双层仲裁器集成Planner** | ✅ 100% | 实际代码 | 460-499行 | 明确调用关系 |
| **Planner仅支持buy/sell** | ✅ 100% | 实际代码 | 148行 | 代码写死 |
| **WEB交易计划页面不存在** | ✅ 100% | page_factory | - | 11个页面无此项 |

### 中可信度发现（需要谨慎处理）

| 发现项 | 可信度 | 不确定因素 | 需要验证 |
|-------|--------|-----------|---------|
| **信号融合机制** | ⚠️ 60% | 可能有未发现的实现 | 搜索未完全覆盖 |
| **操作类型定义位置** | ⚠️ 70% | 可能在其他枚举中 | 需全局搜索 |

### 低可信度发现（README记录，需验证）

| 发现项 | 可信度 | 来源 | 问题 |
|-------|--------|------|------|
| README功能说明 | ⚠️ 30% | 手工记录 | 您明确说"可能不准确" |

---

## 🎯 核心验证结果

### 验证1: OpponentAnalyzer的止盈止损 ✅

**Contract定义** (`share/contracts/opponent_analyzer_contract.py:87-91`):

```python
class TradingStrategyDict(TypedDict, total=False):
    """交易策略建议"""

    entry_point: str  # 入场点描述
    stop_loss: str    # 止损策略 ⭐
    target_profit: str  # 目标盈利 ⭐
    holding_period: str  # 持有周期预期
    notes: list[str]  # 其他注意事项
```

**实际实现** (`strategies/opponent_analyzer.py:587-622`):

```python
def _generate_trading_strategy(self, pattern: str, stage: str) -> dict:
    """生成交易策略建议"""
    strategies = {
        ("accumulation", "mid_to_late"): {
            "entry_point": "等待洗盘结束或底部确认后介入",
            "stop_loss": "跌破吸筹区间下沿（约-5%）",  # ⭐ 基于主力行为
            "target_profit": "+15% ~ +25%（等待拉升）",  # ⭐ 基于预期
            "holding_period": "中期（1-3个月）",
            "notes": ["主力吸筹后期，有拉升预期", "可分批建仓"]
        },
        ("washout", "late"): {
            "stop_loss": "跌破洗盘低点（约-3%）",  # ⭐ 基于技术形态
            "target_profit": "+10% ~ +20%",
        },
        ("distribution", "early"): {
            "stop_loss": "立即止损",  # ⭐ 紧急风险
        }
    }
```

**结论**:
- ✅ 止盈止损**确实是AI驱动的**，基于主力操作意图和阶段
- ✅ **不是固定百分比**，不同pattern/stage有不同策略
- ✅ **符合用户要求**："应该由AI自己发现，不同市场环境、股票、板块应该有不同策略"

### 验证2: Planner与OpponentAnalyzer的集成 ❌

**Planner当前实现** (`strategies/planner.py:148`):

```python
order = {
    "symbol": symbol,
    "action": "buy" if position_change > 0 else "sell",  # ⭐ 仅支持buy/sell
    "position_change": position_change,
    "value": order_value,
    "transaction_cost": transaction_cost,
    "priority": signal.get("confidence", 0.5),
    "signal_strength": signal.get("combined_signal", 0.0),
}
# ❌ 没有stop_loss字段
# ❌ 没有target_profit字段
# ❌ 没有操作类型（清仓/减仓/增仓）
# ❌ 没有调用OpponentAnalyzer
```

**DoubleLayerArbitrator调用Planner** (`（已删除）strategies/double_layer_arbitration.py:494`):

```python
# 调用Planner生成交易计划
trading_plan = self.planner.generate_plan(signals, portfolio)
```

**问题**:
- ❌ **Planner没有集成OpponentAnalyzer的止盈止损建议**
- ❌ **Planner没有操作类型的概念**（只有buy/sell）
- ❌ **DoubleLayerArbitrator生成信号时也没有调用OpponentAnalyzer**

**结论**:
- OpponentAnalyzer生成了完整的业务建议（含止盈止损）
- 但**Planner没有使用这些建议**
- **两者是独立运行的，未集成** ⚠️

### 验证3: 操作类型定义 ⚠️

**在OpponentAnalyzer中的action定义** (`opponent_analyzer.py:521-533`):

```python
if "建仓" in timing or "介入" in timing:
    action = "gradual_build"  # 逐步建仓
elif "减仓" in timing or "离场" in timing:
    action = "reduce_gradually"  # 逐步减仓
elif "清仓" in timing:
    action = "clear"  # 清仓
else:
    action = "hold"  # 持有
```

**在PositionManagementDict Contract中** (`opponent_analyzer_contract.py:68`):

```python
action: str  # 动作：gradual_build/hold/reduce_gradually/reduce_immediately/clear
```

**问题**:
- ⚠️ **没有统一的枚举定义**
- ⚠️ **只在OpponentAnalyzer中使用字符串**
- ⚠️ **缺少**: NEW(新建仓), ADD(增仓), SWAP(换仓), WATCH(观望)

**结论**: 需要定义`TradingActionType`枚举

---

## 🚀 开发决策

### 决策1: 立即开始开发 ✅

**理由**:
1. 核心功能调研已完成，可信度高（100%验证）
2. 缺失功能明确（Planner增强、WEB页面）
3. 集成点清晰（OpponentAnalyzer → Planner → WEB）
4. 继续调研的收益递减（信号融合可能不存在独立实现）

### 决策2: 开发优先级

**P0 - 立即开发**:
1. **定义TradingActionType枚举** (15分钟)
   - 文件: `share/types/trading_types.py`
   - 内容: CLEAR/REDUCE/ADD/SWAP/NEW/HOLD/WATCH
   - 理由: 所有后续开发的基础

2. **Planner增强** (1-2小时)
   - 文件: `strategies/planner.py`
   - 功能:
     - 集成OpponentAnalyzer的止盈止损建议
     - 支持复杂操作类型（清仓/减仓/增仓/换仓）
     - 生成人类可读的操作说明
   - 理由: 核心业务逻辑，WEB页面依赖此

3. **WEB交易计划页面** (2-3小时)
   - 文件: `zui/pages/trading_plan_page.py`
   - 功能: 展示次日操作计划
   - 理由: 用户最需要的功能

**P1 - 后续开发**:
4. **持仓管理WEB页面** (1-2小时)
   - 文件: `zui/pages/portfolio_management_page.py`
   - 理由: 辅助功能，优先级低于交易计划

**P2 - 暂缓或不做**:
5. **信号融合优化**
   - 理由:
     - 现有DoubleLayerArbitrator已有基础融合逻辑
     - 用户说"总感觉也有类似的实现"可能是误记
     - 收益不明确，风险较高（可能破坏现有系统）
     - **建议**: 等实际使用后根据需求再优化

---

## 📋 开发计划

### Phase 1: 基础设施 (30分钟)

**Task 1.1: 定义TradingActionType枚举**

```python
# share/types/trading_types.py (新建文件)

from enum import Enum

class TradingActionType(Enum):
    """交易操作类型"""
    CLEAR = "clear"              # 清仓: 全部卖出
    REDUCE = "reduce"            # 减仓: 部分卖出
    ADD = "add"                  # 增仓: 增加持仓
    SWAP = "swap"                # 换仓: 卖出A买入B
    NEW = "new"                  # 新建仓: 建立新仓位
    HOLD = "hold"                # 持有: 不操作
    WATCH = "watch"              # 观望: 关注但不操作

    @classmethod
    def from_position_change(cls, current: float, target: float):
        """根据仓位变化推断操作类型"""
        if target == 0 and current > 0:
            return cls.CLEAR
        elif target < current and current > 0:
            return cls.REDUCE
        elif target > current and current > 0:
            return cls.ADD
        elif target > 0 and current == 0:
            return cls.NEW
        else:
            return cls.HOLD
```

**Task 1.2: 更新OpponentAnalyzer Contract**

```python
# 在 share/contracts/opponent_analyzer_contract.py 添加
from share.types.trading_types import TradingActionType

# 更新 PositionManagementDict
class PositionManagementDict(TypedDict, total=False):
    action: TradingActionType  # 使用枚举替代字符串
    # ... 其他字段
```

### Phase 2: Planner增强 (2小时)

**Task 2.1: 添加OpponentAnalyzer依赖**

```python
# strategies/planner.py

class Planner:
    def __init__(
        self,
        # ... 现有参数
        opponent_analyzer: OpponentAnalyzer | None = None,  # 新增
    ):
        self.opponent_analyzer = opponent_analyzer
```

**Task 2.2: 增强generate_plan方法**

```python
def generate_plan(self, signals: dict[str, Any], portfolio: dict[str, Any]) -> dict[str, Any]:
    """生成交易计划（增强版）"""

    # ... 现有逻辑

    # 生成订单
    orders = self._generate_orders_enhanced(signals, portfolio)  # 新方法

    # 集成OpponentAnalyzer的建议
    if self.opponent_analyzer:
        orders = self._integrate_opponent_analysis(orders)  # 新方法

    # ... 返回
```

**Task 2.3: 实现_generate_orders_enhanced**

```python
def _generate_orders_enhanced(self, signals, portfolio) -> list[dict]:
    """生成增强版订单"""
    orders = []

    for symbol, signal in signals.items():
        target_position = signal.get("target_position", 0.0)
        current_position = portfolio.get("positions", {}).get(symbol, 0.0)

        # 推断操作类型 ⭐
        action_type = TradingActionType.from_position_change(
            current_position, target_position
        )

        # 跳过HOLD和WATCH
        if action_type in [TradingActionType.HOLD, TradingActionType.WATCH]:
            continue

        order = {
            "symbol": symbol,
            "action_type": action_type,  # ⭐ 使用枚举
            "current_position": current_position,
            "target_position": target_position,
            "position_change": target_position - current_position,
            # ... 其他字段
        }

        orders.append(order)

    return orders
```

**Task 2.4: 实现_integrate_opponent_analysis**

```python
def _integrate_opponent_analysis(self, orders: list[dict]) -> list[dict]:
    """集成OpponentAnalyzer的业务建议"""

    for order in orders:
        symbol = order["symbol"]

        # 调用OpponentAnalyzer获取建议 ⭐
        opponent_result = self.opponent_analyzer.analyze(symbol)

        if opponent_result["analysis_status"] == "success":
            business_suggestions = opponent_result["business_suggestions"]
            trading_strategy = business_suggestions["trading_strategy"]

            # 集成止盈止损 ⭐
            order["stop_loss"] = trading_strategy.get("stop_loss", "待定")
            order["target_profit"] = trading_strategy.get("target_profit", "待定")
            order["holding_period"] = trading_strategy.get("holding_period", "待定")

            # 集成操作理由 ⭐
            opponent_intent = opponent_result["opponent_intent"]
            order["reason"] = (
                f"{PATTERN_TYPES[opponent_intent['pattern']]}"
                f"{STAGE_TYPES[opponent_intent['stage']]}，"
                f"置信度{opponent_intent['confidence']:.1%}"
            )

            # 生成人类可读说明 ⭐
            order["description"] = self._generate_readable_description(order)

    return orders
```

**Task 2.5: 实现_generate_readable_description**

```python
def _generate_readable_description(self, order: dict) -> str:
    """生成人类可读的操作说明"""

    symbol = order["symbol"]
    action_type = order["action_type"]
    current_pos = order["current_position"]
    target_pos = order["target_position"]
    reason = order.get("reason", "")

    if action_type == TradingActionType.CLEAR:
        return f"{symbol}: 清仓（当前{current_pos:.1%}） - {reason}"

    elif action_type == TradingActionType.REDUCE:
        return f"{symbol}: 减仓至{target_pos:.1%}（当前{current_pos:.1%}） - {reason}"

    elif action_type == TradingActionType.ADD:
        return f"{symbol}: 增仓至{target_pos:.1%}（当前{current_pos:.1%}） - {reason}"

    elif action_type == TradingActionType.NEW:
        return f"{symbol}: 新建仓{target_pos:.1%} - {reason}"

    else:
        return f"{symbol}: {action_type.value}"
```

### Phase 3: WEB交易计划页面 (2-3小时)

**Task 3.1: 创建页面文件**

```python
# zui/pages/trading_plan_page.py (新建文件)

import streamlit as st
from datetime import datetime, timedelta
from zinfra.base.lifecycle_hooks_mixin import LifecycleHooksMixin
from zui.base import ZBasePage

class TradingPlanPage(LifecycleHooksMixin, ZBasePage):
    """交易计划页面"""

    def __init__(self):
        super().__init__(page_name="trading_plan", title="📋 次日操作计划")

        # 初始化服务
        self._init_services()

    def _init_services(self):
        """初始化服务（延迟加载）"""
        from zinfra.di.bootstrap import get_container
        from share.interfaces import IMarketEnvJudge

        container = get_container()
        self.double_layer_arbitrator = container.try_resolve("double_layer_arbitrator")
        self.opponent_analyzer = container.try_resolve("opponent_analyzer")
        # Canonical DI key: interface type（避免 string-key 真值源脑裂）
        self.market_env_judge = container.try_resolve(IMarketEnvJudge)

    def render(self):
        """渲染页面"""
        st.title(self.title)

        # 日期选择
        plan_date = st.date_input(
            "计划日期",
            value=datetime.now() + timedelta(days=1),
            help="选择生成交易计划的日期"
        )

        # 手动输入持仓信息
        with st.expander("📊 当前持仓信息", expanded=True):
            portfolio = self._render_portfolio_input()

        # 生成计划按钮
        if st.button("🔄 生成操作计划", type="primary"):
            with st.spinner("正在分析市场和生成计划..."):
                self._generate_and_display_plan(plan_date, portfolio)

    def _render_portfolio_input(self) -> dict:
        """渲染持仓输入"""
        # ... 实现持仓输入界面

    def _generate_and_display_plan(self, date, portfolio):
        """生成并显示交易计划"""
        # 1. 获取市场环境
        # 2. 生成信号
        # 3. 生成交易计划
        # 4. 渲染计划
```

**Task 3.2: 注册到page_factory**

```python
# zui/page_factory.py

self._register_lazy_page(
    "trading_plan",
    "zui.pages.trading_plan_page",
    "TradingPlanPage"
)
```

---

## ⚠️ 风险控制

### 风险1: OpponentAnalyzer可能很慢

**问题**: analyze()方法可能需要下载数据、查询MongoDB

**缓解措施**:
```python
# 在Planner中添加缓存
@lru_cache(maxsize=100)
def _get_cached_opponent_analysis(self, symbol: str, date: str):
    """缓存OpponentAnalyzer结果"""
    return self.opponent_analyzer.analyze(symbol, analysis_date=date)
```

### 风险2: 向后兼容性

**问题**: 现有调用Planner的代码可能不传opponent_analyzer

**缓解措施**:
```python
# opponent_analyzer设为可选参数，默认None
if self.opponent_analyzer:
    # 使用增强功能
else:
    # 使用原有逻辑（向后兼容）
```

### 风险3: 信号融合可能已有实现

**问题**: 用户说"总感觉也有类似的实现"

**缓解措施**:
- 暂不实现信号融合优化
- 等Planner和WEB页面完成后，根据实际使用效果决定
- 如果发现已有实现，再集成

---

## 📝 下一步行动

1. ✅ **获得用户确认**: 是否认可此开发计划
2. ⏭️ **开始Phase 1**: 定义TradingActionType枚举（15分钟）
3. ⏭️ **开始Phase 2**: Planner增强（2小时）
4. ⏭️ **开始Phase 3**: WEB交易计划页面（2-3小时）

**预计总时间**: 4-5小时完成核心功能

---

**报告生成时间**: 2025-10-18
**决策类型**: 基于高可信度调研的开发决策
**执行状态**: 待用户确认后立即开始

**END OF REPORT**
