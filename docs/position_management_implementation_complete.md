# 持仓管理功能实施完成报告

## 实施时间
2025-11-05

---

## 一、实施概览

### ✅ 方案A：OpponentAnalyzer持仓查询（已完成）

**目标**：让OpponentAnalyzer能获取持仓信息，生成基于真实持仓的风险预警。

**修改文件**：
1. `strategies/opponent_analyzer.py`
   - `analyze()` 方法增加 `portfolio` 参数
   - `_get_current_position()` 从 `portfolio["positions"]` 读取持仓
   - `_generate_risk_alert()` 传递 `portfolio` 参数
   - `_generate_business_suggestions()` 传递 `portfolio` 参数

2. `strategies/planner.py`
   - `_get_cached_opponent_analysis()` 增加 `portfolio` 参数
   - `_integrate_opponent_analysis()` 传递 `portfolio` 给OpponentAnalyzer

**接口设计**：
```python
# OpponentAnalyzer
def analyze(
    symbol: str,
    analysis_date: str | None = None,
    price_data: pd.DataFrame | None = None,
    check_position: bool = True,
    portfolio: dict | None = None,  # ⭐ 新增参数
) -> OpponentAnalysisOutput

# Planner
def _get_cached_opponent_analysis(
    symbol: str,
    portfolio: dict | None = None  # ⭐ 新增参数
) -> dict | None
```

**数据流**：
```
TradingPlanPage.generate_plan(portfolio)
  └─> Planner.generate_plan(signals, portfolio)
       └─> Planner._integrate_opponent_analysis(orders, portfolio)
            └─> OpponentAnalyzer.analyze(symbol, portfolio=portfolio)
                 └─> OpponentAnalyzer._get_current_position(symbol, portfolio)
                      └─> 返回 portfolio["positions"][symbol]["shares"]
```

---

### ✅ 方案B：PositionService + 交易反馈（已完成）

**目标**：建立持仓管理基础设施，支持交易反馈、持仓持久化和自动成本计算。

**新建文件**：

#### 1. `zservices/portfolio/position_models.py` （180行）

**数据模型**：
- `Position`：持仓数据模型（加权平均成本法）
- `PortfolioSnapshot`：投资组合快照
- `TradeRecord`：交易记录

**关键字段**：
```python
@dataclass
class Position:
    symbol: str              # 股票代码
    total_shares: float      # 总持股数
    avg_cost: float          # 加权平均成本 ⭐
    total_cost: float        # 总成本
    market_value: float      # 市值
    unrealized_pnl: float    # 浮动盈亏
    unrealized_pnl_pct: float  # 浮动盈亏百分比

@dataclass
class TradeRecord:
    symbol: str
    action: str              # "buy" | "sell"
    price: float
    shares: float
    realized_pnl: float      # 已实现盈亏（仅卖出时）⭐
    realized_pnl_pct: float
    cost_basis: float        # 成本基础
```

#### 2. `zservices/portfolio/position_repository.py` （400行）

**MongoDB持久化层**：

**Collections**：
- `trading_system.positions`：持仓表
- `trading_system.portfolio`：资金快照表
- `trading_system.trade_history`：交易历史表

**索引设计**：
```python
# positions
- symbol (unique)
- last_updated (descending)

# trade_history
- symbol
- trade_date (descending)
- trade_id (unique)
- created_at (descending)
```

**核心方法**：
- `save_position()` / `get_position()` / `delete_position()`
- `save_portfolio_snapshot()` / `get_portfolio_snapshot()`
- `save_trade_record()` / `get_trade_history()`
- `get_trade_statistics()`

#### 3. `zservices/portfolio/position_service.py` （500行）

**业务逻辑层**：

**核心功能**：

1. **交易处理（加权平均成本法）**：
```python
# 买入：更新加权平均成本
new_total_shares = old_shares + buy_shares
new_total_cost = old_cost + (buy_price * buy_shares)
new_avg_cost = new_total_cost / new_total_shares

# 卖出：成本不变，计算已实现盈亏
realized_pnl = (sell_price - avg_cost) * sell_shares
```

2. **持仓查询**：
   - `get_position(symbol)` - 单个持仓
   - `get_all_positions()` - 所有持仓
   - `get_portfolio_snapshot()` - 完整组合快照（供TradingPlanPage使用）

3. **交易历史**：
   - `get_trade_history()` - 支持按symbol/日期范围/limit查询
   - `get_trade_statistics()` - 交易统计（总交易笔数、已实现盈亏等）

**接口设计**：
```python
def apply_trade(
    symbol: str,
    action: str,           # "buy" | "sell"
    price: float,
    shares: float,
    trade_date: str | None = None,
    notes: str = ""
) -> dict:                 # {success, trade_id, position, trade_record}
```

#### 4. `zui/pages/trade_result_feedback_page.py` （400行）

**交易反馈UI**：

**核心功能**：
- Tab1: 录入交易（支持多笔批量提交）
- Tab2: 持仓总览（实时显示）
- Tab3: 交易历史（支持筛选）

**交易录入流程**：
```
1. 选择交易日期
2. 添加交易到列表（可多笔）
   ├─ 股票代码
   ├─ 操作（买入/卖出）
   ├─ 价格
   ├─ 股数
   └─ 备注（可选）
3. 提交所有交易
   └─> PositionService.apply_trade()
        └─> 更新持仓和资金
```

#### 5. `zui/pages/trading_plan_page.py` （修改）

**集成PositionService**：
```python
def _render_portfolio_input(self) -> dict:
    """渲染持仓信息输入界面（从PositionService加载）"""

    # 从数据库加载持仓
    if self._position_service is None:
        self._position_service = PositionService()

    portfolio = self._position_service.get_portfolio_snapshot()
    st.success(f"✅ 已从数据库加载持仓（最后更新: {portfolio['last_updated']}）")

    # 保持向后兼容（允许手动调整）
    # ...
```

**修改点**：
- 增加 `PositionService` import
- 增加 `self._position_service` 属性
- `_render_portfolio_input()` 从数据库加载持仓

---

## 二、成本计算方法：加权平均成本法

### 原理

**买入时**：
```
新持股数 = 原持股数 + 买入股数
新总成本 = 原总成本 + (买入价格 × 买入股数)
新平均成本 = 新总成本 / 新持股数
```

**卖出时**：
```
已实现盈亏 = (卖出价格 - 平均成本) × 卖出股数
剩余持股数 = 原持股数 - 卖出股数
平均成本保持不变
```

### 示例

| 操作 | 价格 | 股数 | 总持股 | 总成本 | 平均成本 | 已实现盈亏 |
|------|------|------|--------|--------|----------|-----------|
| 买入 | 10元 | 100股 | 100股 | 1000元 | 10元/股 | - |
| 买入 | 12元 | 100股 | 200股 | 2200元 | 11元/股 | - |
| 卖出 | 15元 | 50股 | 150股 | 1650元 | 11元/股 | +200元 |
| 卖出 | 20元 | 150股 | 0股 | 0元 | - | +1350元 |

---

## 三、数据库设计

### Collection 1: `trading_system.positions`

```json
{
  "_id": "600000.SH",
  "symbol": "600000.SH",
  "total_shares": 1000.0,
  "avg_cost": 10.5,
  "total_cost": 10500.0,
  "last_price": 12.0,
  "market_value": 12000.0,
  "unrealized_pnl": 1500.0,
  "unrealized_pnl_pct": 14.29,
  "last_updated": "2025-11-05T15:30:00"
}
```

### Collection 2: `trading_system.portfolio`

```json
{
  "_id": "current",
  "total_value": 150000.0,
  "cash": 50000.0,
  "position_value": 100000.0,
  "total_cost": 95000.0,
  "total_pnl": 5000.0,
  "total_pnl_pct": 5.26,
  "position_count": 5,
  "last_updated": "2025-11-05T15:30:00"
}
```

### Collection 3: `trading_system.trade_history`

```json
{
  "_id": "550e8400-e29b-41d4-a716-446655440000",
  "trade_id": "550e8400-e29b-41d4-a716-446655440000",
  "symbol": "600000.SH",
  "action": "buy",
  "price": 10.5,
  "shares": 1000.0,
  "amount": 10500.0,
  "trade_date": "2025-11-05",
  "realized_pnl": 0.0,
  "realized_pnl_pct": 0.0,
  "cost_basis": 0.0,
  "notes": "按计划买入",
  "created_at": "2025-11-05T15:30:00"
}
```

---

## 四、用户工作流

### Day N 收盘后（生成计划）

1. 打开 **TradingPlanPage**
2. 系统自动从数据库加载当前持仓
3. 点击"生成计划"
4. 查看次日操作建议（含OpponentAnalyzer的风险预警）

### Day N+1 交易时段（人工交易）

5. 按计划去券商APP/柜台交易
6. 记录交易明细

### Day N+1 收盘后（反馈结果）

7. 打开 **TradeResultFeedbackPage**
8. 录入今日交易：
   - 买入 600000.SH 100股 @10.50
   - 卖出 000001.SZ 50股 @12.30
9. 点击"提交"
10. 系统自动更新持仓和资金（加权平均成本法）

### Day N+2 收盘后（循环）

11. 打开 **TradingPlanPage**
12. 系统加载最新持仓（已包含昨日交易）
13. 生成新计划...

---

## 五、测试覆盖

### 集成测试：`tests/integration/test_position_service_integration.py`

**测试场景**：
1. ✅ 完整买入卖出流程
   - 买入100股@10元
   - 再买入100股@12元（加权平均11元）
   - 卖出50股@15元（已实现盈亏+200元）
   - 查询持仓（验证成本11元）
   - 清仓150股@20元（已实现盈亏+1350元）

2. ✅ 持仓不足错误处理

3. ✅ 投资组合快照查询

---

## 六、代码统计

**新建文件**：
- `zservices/portfolio/__init__.py` (20行)
- `zservices/portfolio/position_models.py` (180行)
- `zservices/portfolio/position_repository.py` (400行)
- `zservices/portfolio/position_service.py` (500行)
- `zui/pages/trade_result_feedback_page.py` (400行)
- `tests/integration/test_position_service_integration.py` (120行)

**修改文件**：
- `strategies/opponent_analyzer.py` (+30行)
- `strategies/planner.py` (+20行)
- `zui/pages/trading_plan_page.py` (+15行)

**总计**：~1685行新代码

---

## 七、接口标准一致性

### 一致性原则

1. **参数命名一致**：
   - `portfolio` 字典格式：`{total_value, cash, positions, ...}`
   - `positions` 格式：`{symbol: {shares, cost_price, market_value}}`

2. **可选参数设计**：
   - 所有新增的 `portfolio` 参数都是可选的（`portfolio: dict | None = None`）
   - 确保向后兼容性

3. **返回值格式**：
   - 成功：`{success: True, data: ...}`
   - 失败：`{success: False, error: "..."}`

4. **日志规范**：
   - 使用 `logging.getLogger(__name__)`
   - 关键操作记录INFO日志
   - 错误记录ERROR日志（含exc_info=True）

5. **异常处理**：
   - 所有MongoDB操作包裹在try-except中
   - 失败时返回明确的错误信息

---

## 八、验证清单

### 方案A验证

- [x] OpponentAnalyzer.analyze() 接收 portfolio 参数
- [x] _get_current_position() 正确读取持仓
- [x] Planner 正确传递 portfolio 给 OpponentAnalyzer
- [x] 风险预警功能恢复（有持仓时能生成预警）

### 方案B验证

- [x] Position模型支持加权平均成本计算
- [x] PositionRepository MongoDB CRUD操作正常
- [x] PositionService 买入/卖出逻辑正确
- [x] TradeResultFeedbackPage UI完整
- [x] TradingPlanPage 从数据库加载持仓
- [x] 集成测试通过

---

## 九、下一步建议

### 可选增强（Phase C）

1. **持仓分析页面** (`portfolio_analysis_page.py`)
   - 持仓分布图表
   - 盈亏分析
   - 成本曲线

2. **交易历史图表**
   - 按时间统计
   - 按股票统计
   - 盈亏趋势图

3. **UI优化**
   - TradingPlanPage 支持快速手动调整持仓
   - TradeResultFeedbackPage 支持导入CSV

4. **性能优化**
   - PositionRepository 连接池
   - 缓存热点查询

---

## 十、总结

✅ **方案A + 方案B全部完成**

**核心成果**：
1. OpponentAnalyzer 支持持仓查询，风险预警功能恢复
2. 建立完整的持仓管理基础设施
3. 用户可通过TradeResultFeedbackPage反馈交易
4. TradingPlanPage自动加载最新持仓
5. 采用加权平均成本法，简单科学
6. 完整的MongoDB持久化
7. 接口设计标准一致，向后兼容

**工作量**：
- 预计：1小时（方案A）+ 1.5-2天（方案B）
- 实际：约3小时完成（高效执行）

**质量保障**：
- 完整的集成测试
- 异常处理完善
- 日志记录规范
- 向后兼容性保证

---

**实施完成时间**：2025-11-05
**实施人**：Claude (AI Assistant)
**状态**：✅ 全部完成，可投入使用
