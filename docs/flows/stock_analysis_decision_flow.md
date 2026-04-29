# StockSelector 数据→决策主流程说明（第一版）

> 历史说明（2026-03-31）：
> - 本文档主要解释早期 `StockSelector + FundamentalAnalyzer + AI Trader` 协作思路；
> - 不代表当前正式 `RL` 训练主链，也不代表当前正式选股主链；
> - 当前正式口径请优先查看 `README.md`、`docs/architecture/PROJECT_CONTRACTS.md`、`docs/architecture/MODEL_VERSION_REGISTRY.md`；
> - `OpponentAnalyzer` 和旧 `Planner` 已退役，本文中相关历史表述不得作为当前正式主链入口。
> - 若只是追旧基本面历史残留壳收口背景，可补看 `docs/architecture/FUNDAMENTAL_BOUNDARY_ARCHIVE.md`，但不要把它当正式主导航；
> - 若本文与正式契约冲突，以正式契约为准。

## 1. 范围与定位

- **用途**：给“参与股票分析与决策的 AI 角色 / 开发者”提供统一的参考，说明：
  - 数据从哪里来、以什么格式进入选股链路；
  - 哪些模块负责特征与信号的计算；
  - StockSelector 如何产出候选股列表，以及谁来消费这些结果。
- **不覆盖**：
  - 底层数据下载实现细节（参见 downloader / trad_data 相关文档）；
  - 全部 AI 角色列表（参见 `docs/ai_roles/ai_collaboration_guide.md` 与系统内省页面）。

---

## 2. 分层简图（与本流程直接相关）

- **数据服务层（系统组件）**
  - 代表模块：
    - `trad_data/*`：数据目录规范、标准化字段、缓存、数据质量验证。
    - `zservices/data/*`：统一下载服务、任务管理、缺口分析。
  - 作用：
    - 对接外部数据源（如 Tushare），完成日线/分钟线、资金流、基本面等原始数据的下载与落盘；
    - 提供统一的数据访问接口（如统一数据管理器）供上层特征与策略调用。

- **特征与分析层（参与决策过程的 AI/算法组件）**
  - `strategies/fundamental_analyzer.FundamentalAnalyzer`：历史基本面分析器（已退出正式主链默认输入）。
  - `zcore.indicators.technical_indicator_calculator.TechnicalIndicatorCalculator`：技术指标统一计算入口（封装 `indicators/*`）。
  - `zservices/market_env/market_env_judge_service.MarketEnvJudgeService`：市场环境判断（趋势、波动、风格等）。
  - 对手盘链路：历史辅助决策思路，当前正式主链已退役，不得恢复为默认输入。

- **选股决策层（历史总览说明，不等于当前正式主链）**
  - `strategies/stock_selector_moe.StockSelector`：
    - 统一选股入口（历史文件名保留）；
    - 当前正式基本面输入默认来自本地 `daily_basic` 共享服务，再结合技术面、环境信号生成候选池。

- **下游消费层**
  - `traders/trader_manager.TraderManager` + `strategies/ai_traders/*`：
    - 消费候选池与打分，结合各 Trader 风格与风险偏好给出具体交易决策；
    - 这里只是历史总览，不等于当前正式 `RL` 训练是从这条链直接发车；
  - 回测 / 评估：
    - `backtest/engine/real_daily_backtest.RealDailyBacktestEngine`；
    - `zcore/evaluation/*` 与 `zservices.metrics.performance_metrics_service.PerformanceMetricsService`。

---

## 3. 数据流：从原始数据到选股输入

1. **原始行情与基本面数据**
   - 来源：
     - Tushare / 其他外部接口 → `zservices/data/*` 下载 → `trad_data` 标准化与缓存；
   - 典型字段：
     - 行情：`open/high/low/close/volume/amount`；
     - 基本面：市值、市盈率、ROE、分红率、财务健康指标；
     - 资金行为：资金净流入、换手率、大单成交等（后续按需扩展）。

2. **统一数据访问**
   - 通过统一数据管理器（IDataManager 的具体实现，见 `share/interfaces/i_data_manager.py` 与对应实现）提供：
     - 单股票或多股票的日线 / 分钟线数据；
     - 财务与资金相关数据；
   - `TechnicalIndicatorCalculator` 依赖该管理器获取 `DataFrame` ，再调用 `IndicatorManager` 计算技术指标。

3. **市场环境特征**
   - `MarketEnvJudgeService` 使用指数、板块、成交量、波动率等特征，输出：
     - `environment`（如 TREND_UP / TREND_DOWN / NEUTRAL）；
     - `trend_direction`、`volatility_state` 等标签；
     - 概率分布与置信度。

4. **基本面与资金行为特征**
  - `daily_basic` 共享基本面：
    - 当前正式选股主线优先使用本地 `daily_basic` 快照构造稳定基本面输入；
    - 这样做的直接好处是输入更可回放，避免旧分析器链路再次混回正式主链；
  - `FundamentalAnalyzer`：
    - 只应按历史残留背景理解；
    - 当前不应被误读为正式 `RL` 主链或正式选股主链的默认基本面输入器；
  - 对手盘历史输入：
    - 仅作为历史设计背景；当前正式选股、计划、信号、仓位与 RL 主链不得依赖已退役 OpponentAnalyzer。

---

## 4. StockSelector 主流程

### 4.1 初始化与依赖

- 构造：
  - `StockSelector(config: dict | None)`：
    - 当前正式口径重点依赖：
      - 本地 `daily_basic` 共享服务；
      - `TechnicalIndicatorCalculator`（需要在系统初始化阶段注入统一数据管理器）；
      - `MarketEnvJudgeService`。
    - 若历史资料里仍出现 `FundamentalAnalyzer`，只应按历史残留背景理解，不应误读为当前正式默认依赖。

- 股票池：
  - 通过 `set_stock_pool(stock_pool: list[str])` 设置可选股票列表；
  - 按当前规划与代码实现：
    - 系统级股票池由 `trad_data/stock_pool_manager.StockPoolManager` 负责维护：
      - 以统一配置为基础, 结合垃圾股过滤、流通市值/成交额/股价阈值、退市风险等规则筛选出“可交易股票池”；
      - 通过 `trad_data.stock_pool_factory.StockPoolManagerFactory` 提供单例化访问与 DataLoader 注入, 避免在各处直接 new/配置；
    - `IndexManager` (`trad_data/index_manager.IndexManager`) 负责**数据文件覆盖范围与索引**, 不直接决定“股票池成分”, 应在文档中被视为 StockPoolManager 的**配套索引/覆盖信息提供者**, 而不是另一个股票池 SSOT；
    - 上层调用方如通过 `StockSelectionRequest.universe` 明确传入策略所需的 `universe`, 视为覆盖默认股票池:
      - 典型场景: 仅对某个指数成分池、主题池或特定 watchlist 做选股;
      - 推荐只在有明确业务理由时使用, 避免到处散落“手写股票池 list”, 保持默认 SSOT 作为大多数场景的统一入口。

- 接口：`select_with_contract(request: StockSelectionRequest, market_data: pd.DataFrame) -> StockSelectionResult`
  - 输入：
    - `request`：`StockSelectionRequest`，包含 `trader_type/as_of_date/universe/risk_profile/trace_id` 等；
    - `market_data`：以 `symbol` 为索引的 `DataFrame`，包含当前选股时点的市场数据（价格、成交量等），供 MarketEnvJudge 使用。
  - 步骤：
    1. 调用 `MarketEnvJudgeService.judge_market_state(market_data)` 获取当前市场环境；
    2. 根据 `request.trader_type` 选择具体路径：
       - `stable` → `_select_stable_stocks`；
       - `trend` → `_select_trend_stocks`；
       - `opportunistic` → `_select_opportunistic_stocks`；
    3. 每条路径都会：
       - 当前正式口径会消费本地 `daily_basic` 基本面输入做候选筛选；
       - 若历史资料里出现 `FundamentalAnalyzer`，只按历史残留背景理解，不应把它当当前正式默认筛选器；
       - 对于趋势型，会调用 `TechnicalIndicatorCalculator` 的高层接口（如 `get_trend_indicators_for_symbol`）获取技术趋势摘要；
       - 根据综合评分与技术确认条件，生成候选股列表。

### 4.3 选股契约细节（面向 Trader / Backtest）

- 契约类型：`share/contracts/stock_selection_contracts.py`
  - `StockSelectionRequest`：
    - `trader_type: str`；
    - `as_of_date: str`；
    - `universe: list[str]`（可为空，表示使用默认股票池）；
    - `risk_profile: str`；
    - `market_context: dict[str, Any] | None`；
    - `trace_id: str | None`。
  - `StockSelectionResult`：
    - `request: StockSelectionRequest`；
    - `selected_symbols: list[str]`；
    - `scores: list[StockScoreDict]`（可为空或简化）；
    - `used_moe: bool`；
    - `trace_id: str | None`；
    - `generated_at: str | None`；
    - `meta: dict[str, Any]`。

- 选股器接口（规划/实施中）：
  - `StockSelector.select_with_contract(request: StockSelectionRequest, market_data: pd.DataFrame) -> StockSelectionResult`：
    - 根据 `request.universe` 设置股票池（为空则使用默认 SSOT 股票池）；
    - 使用 `request.trader_type` + `market_data` 调用传统 `select_stocks` 流程；
    - 将结果封装为 `StockSelectionResult`，用于 Trader / Backtest 等下游模块消费。

---

## 5. 下游消费与整合边界

### 5.1 TraderManager 与 AI Traders

- `traders/trader_manager.TraderManager`：
  - 管理各种 Trader 实例（稳健/趋势/机会等），决定使用哪个 Trader 执行策略；
  - 当前更多承担历史残留/研究编排职责，不等于正式 `RL` 夜跑入口；
  - 未来与 StockSelector 的协作方式（规划中）：
    - 通过某个协作组件/接口获取 `StockSelectionResult`；
    - 将候选池与评分交给对应 Trader，结合风控与资金管理决策仓位与交易行为。

### 5.2 回测与评估

- 回测执行：
  - `backtest/engine/real_daily_backtest.RealDailyBacktestEngine` 负责运行统一训练/回测场景；
  - 回测结果通过统一格式写入 `data_cache/backtest_results`。

- 评估与指标：
  - `zcore/evaluation/*` 负责 Reward、TraderEvaluator 等评估逻辑；
  - `zservices.metrics.performance_metrics_service.PerformanceMetricsService` 提供统一指标计算（如 Sharpe、回撤等）。

- 自进化与监控（与 P3 系列任务相关）：
  - 自进化逻辑和监控模块只消费 `backtest/engine` + 评估结果，不直接调用 StockSelector；
  - StockSelector 的改动必须通过回测/评估验证对“赚钱能力”的真实影响。

---

## 6. 扩展与变更约束

- **禁止事项**：
  - 禁止在选股链路中直接访问 Tushare 或其他外部数据源，必须通过数据服务层；
  - 禁止在 StockSelector 内部实现独立的技术指标计算逻辑，应统一通过 `TechnicalIndicatorCalculator`；
  - 禁止新建与本文件描述不一致的“平行选股链路”。

- **允许扩展**：
  - 可以在不破坏现有契约的前提下：
    - 增加新的评分维度（如风险/流动性特征），但必须记录在本文件与相关契约中；
    - 为不同 TraderType 新增专用路径，只要不与现有路径语义冲突；
    - 扩展 `StockSelectionResult.meta`，用于记录版本号、环境标签快照等信息。

- **变更流程**：
  - 任何对选股主链路的结构性变更，都必须先更新：
    - 本文件（数据→决策流程）；
    - `fix-shuli-1.md` 中对应的调研/任务项状态；
    - `docs/ai_roles/ai_collaboration_guide.md` 中的协作说明。

> 本文为第一版流程说明，后续在 StockSelector / Trader / 回测 等模块发生实质调整时，需要同步更新，以保持“单一事实源”的一致性。***
