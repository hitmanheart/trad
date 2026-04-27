# AI 角色协同指南（第一版草案）

> 历史说明（2026-03-31）：
> - 本文档偏系统能力总览，不等于当前正式训练/选股主链说明；
> - 若涉及正式 `RL` 训练入口、observation 版本、基本面正式边界，请优先看 `README.md`、`docs/architecture/PROJECT_CONTRACTS.md`、`docs/architecture/MODEL_VERSION_REGISTRY.md`；
> - 若只是想追旧基本面历史残留壳的收口过程，可补看 `docs/architecture/FUNDAMENTAL_BOUNDARY_ARCHIVE.md`，但不要把它当正式主导航；
> - 若本文与正式契约冲突，以正式契约为准。

## 结论小结

- 本指南只关注**代码层面的 AI 角色协作**，不重复 AGENT.md 中的人机协作规则。
- 当前系统中已经存在多种 AI 角色（选股、对手盘、环境判断、AI Trader、自进化评估等），本指南给出它们的职责边界、上下游依赖和典型协作链路，避免后续新增策略时再造“平行子系统”。
- 对新增/调整角色的统一要求是：**先更新协同文档与契约，再更新代码与测试**，并保证所有评估与自进化逻辑都依托统一的回测/实盘评估框架。

---

## 1. 范围与目标

- **范围**：
  - 覆盖“从股票数据到交易决策”的**核心 AI 交易/分析角色**：
    - 选股 AI（StockSelector）；
    - 对手盘分析官（OpponentAnalyzer）；
    - 环境判断官（MarketEnvJudgeService）；
    - 各类 AI Trader（Stable/Trend/Opportunistic/Explorer/Genetic 等）；
  - 同时给出这些 AI 角色所依赖的**系统组件/基础服务**：
    - 数据管家（Download/Data 管理服务）；
    - 训练/评估引擎；
    - 统一指标服务与进化监控模块。
  - 只讨论代码模块之间的协作关系，不涉及组织、团队层面的角色分工。
- **目标**：
  - 让“新增策略/模块的人”和“维护现有模块的 AI/人”都能快速回答：
    - 该 AI 角色在“股票分析和决策”链路中负责什么、不负责什么？
    - 需要从哪些系统组件拿数据/信号？
    - 产出的结果要给谁用？通过什么契约？
  - 降低误用模块、重复实现、架构脑裂的概率。

---

## 2. 核心 AI 交易/分析角色

> 这里的“AI 角色”指：在 `strategies.ai_role_registry` 中注册、直接参与股票分析或决策的实体（Trader / Analyzer / Selector / Optimizer 等），而数据服务、训练/评估引擎等属于系统组件，不算 AI 角色本身。

### 2.1 环境判断官（Market Environment Judge）

- **代表模块**：
  - `zservices/market_env/market_env_judge_service.py::MarketEnvJudgeService`；
  - `zcore/market_env/*`（特征工程、ML 模型）。
- **主要职责**：
  - 基于指数、概念、板块、成交量、波动率等数据判断当前市场环境；
  - 输出结构化的环境标签（如 TREND_UP/TREND_DOWN/NEUTRAL、高/低波动）及置信度；
  - 为选股、风控、RL 策略提供“环境输入”，支持环境自适应策略。
- **不负责**：
  - 不直接做个股选股决策；
  - 不管理资金仓位，只提供环境标签。

### 2.2 选股智能体（StockSelector）

- **代表模块**：
  - `strategies/stock_selector_moe.py::StockSelector`；
- **主要职责**：
  - 在给定股票池和市场数据的前提下，根据 Trader 类型输出候选股票列表；
  - 当前正式选股主链的基本面输入默认走本地 `daily_basic` 共享口径；
  - 技术指标与市场环境仍由 `TechnicalIndicatorCalculator`、`MarketEnvJudgeService` 等组件提供；
  - 若历史文档/历史类说明里仍出现 `FundamentalAnalyzer`，只应视为历史残留背景，不代表当前正式 `RL` 主链或正式选股主链仍默认通过它接入基本面。
- **不负责**：
  - 不直接决定最终仓位和下单，只负责“候选池 + 选股打分”层面的决策；
  - 不拉取原始数据（数据应从 `trad_data`/`unified_data_manager` 而来）。

### 2.3 对手盘分析官（OpponentAnalyzer）

- **代表模块**：
  - `strategies/opponent_analyzer_impl.py::OpponentAnalyzer`；
  - 契约：`share/contracts/opponent_analyzer_contract.py`。
- **主要职责**：
  - 从主力资金与行为模式（吸筹/洗盘/拉升/出货/诱多等）视角分析个股；
  - 结合资金行为分析（FundBehaviorAnalyzer）和价格/量信息，输出结构化的对手盘意图；
  - 生成业务建议：选股调权、仓位管理、风险预警、交易策略建议等。
- **不负责**：
  - 不独立维护数据下载，资金数据应由 Data Services 提供；
  - 不直接执行交易，只给出建议与风险提示。

### 2.4 AI Traders（稳健/趋势/机会/探索/遗传等）

- **代表模块**：
  - RL/AI Trader：`strategies/ai_traders/*`（`trader_stable` / `trader_trend` / `trader_opportunistic` / `trader_explorer` / `genetic_trader` 等）；
  - Trader 管理：`traders/trader_manager.py::TraderManager`（本身更偏系统组件，但管理的对象是核心 AI 角色）。
- **主要职责**：
  - 将候选股（StockSelector）、环境标签（MarketEnv）、对手盘与风险信息综合成**具体交易动作**（买入/卖出/持仓调整）；
  - 在训练/回测过程中，作为“智能体”，接受参数与结构更新，参与自进化流程；
  - 输出统一格式的交易决策轨迹供评估与自进化模块使用。
- **不负责**：
  - 不直接管理底层数据下载或目录结构；
  - 不独立进行环境判断或对手盘分析，但可以消费它们的结果。

> 说明：是否“具备自进化能力”，以 `strategies.ai_role_registry` 中 `evolution_support=True` 为准。当前个别 Trader 角色可能尚未完全接入统一进化框架，相关落地由 P3 系列任务逐步补齐。

---

## 3. 系统组件与基础服务（非 AI 角色）

> 本节描述的是“为 AI 角色提供支撑能力的系统组件”，它们通常不会直接作出股票分析/交易决策，但对整体系统至关重要。

### 3.1 数据管家（Data Services）

- **代表模块**：
  - `zservices/data/*`（统一下载服务、任务管理、缺口分析）；
  - `zservices/services/unified_data_downloader.py`（外部 HTTP/新闻/通用金融数据下载）；
  - `trad_data/*`（统一数据目录、标准字段、缓存、质量验证）。
- **主要职责**：
  - 与外部数据源对接（Tushare、HTTP API 等），按统一目录与标准字段存储原始/加工数据；
  - 通过缺口分析、下载任务、断点续传等机制，保证数据完整性与可用性；
  - 为上层特征工程和策略提供统一的数据访问接口（如 `unified_data_manager`）。
- **不负责**：
  - 不直接做策略逻辑（选股、交易规则）；
  - 不直接决定资金仓位或发出交易信号。

### 3.2 训练/评估引擎

- **代表模块**：
  - 正式 `RL` 训练主链：`zservices/training/rl_training_runtime.py`；
  - 周期性训练编排外壳：`tools/run_rl_training_from_schedule.py`；
  - 训练与协调：正式入口以 `README.md` 与 `docs/architecture/PROJECT_CONTRACTS.md` 点名的 runtime / shadow training service 为准；
  - 回测：`backtest/engine/real_daily_backtest.py`（逐日回测，T+1 开盘成交，强防 lookahead）；
  - 评估：`zcore/evaluation/*`（RewardFactory、TraderEvaluator、ModelComparator 等）。
- **边界提醒**：
  - `TrainingManager / UnifiedTrainingCoordinator / role_training / TrainingOrchestrator / TrainingService / ModelSelector` 已退役，不代表正式 `RL` 夜跑入口。
- **主要职责**：
  - 提供统一的训练/回测/评估流水线，把不同 Trader/策略接入同一套评估框架；
  - 产生用于指标计算和自进化决策的“唯一事实源”——回测/实盘执行结果；
  - 为自进化监控和参数调整提供原始输入。
- **不负责**：
  - 不直接进行股票分析或交易决策；
  - 不与外部数据源直接交互（通常通过数据管家获取数据）。

### 3.3 指标服务与自进化监控

- **代表模块**：
  - 指标服务：`zservices.metrics.performance_metrics_service.PerformanceMetricsService`；
  - 自进化监控：`zcore/evaluation/evolution_monitor.py`；
  - 契约：`share/contracts/evolution_monitoring_contracts.py`。
- **主要职责**：
  - 指标服务：
    - 基于回测/评估结果统一计算绩效指标（如 total_return、sharpe_ratio、max_drawdown 等）；
    - 在 SSOT 模式与 Backtest 模式下统一 Sharpe + risk_free_rate 等关键计算方式（以 `PerformanceMetricsService`、`PROJECT_CONTRACTS.md` 与当前测试治理记录为准）。
  - 自进化监控：
    - 从统一评估结果中提取代际表现（fitness、收敛性、多样性等），为可视化与参数调整提供输入；
    - 遵守 `EvolutionGenerationRecord` / `EvolutionSummaryStats` 等契约。
- **不负责**：
  - 不直接训练模型或执行交易；
  - 不单独引入新的“事实源”，所有输入必须来自统一回测/评估结果。

---

## 3. 典型协作场景

### 3.1 新策略从设计到上线（缩略版）

- **步骤概览**：
  - 1）需求与角色定位：
    - 明确该策略的交易风格（中短线/长线、趋势/博弈/套利等）；
    - 确定该策略主要依赖的角色：选股 AI / 环境判断 / 对手盘 / AI Trader 等。
  - 2）数据与契约设计：
    - 确认数据来源（通过 `trad_data` + `unified_data_manager`）；
    - 若需新增字段/接口，在 `fix-shuli-1.md` + 附录 A 中补充规划；
    - 若需新增输入/输出契约，在 `share/contracts` 中补充对应 TypedDict/Protocol。
  - 3）实现选股/决策逻辑：
    - 尽量通过 StockSelector 或 OpponentAnalyzer 的契约接入，不直接绕过；
    - 新策略若需要选股输入，优先消费 `StockSelectionRequest/Result` 契约。
  - 4）接入 AI Trader 与回测：
    - 在 Trader 层为该策略接入统一训练与回测引擎；
    - 确保输出的决策轨迹符合评估框架的输入格式。
  - 5）评估与自进化：
    - 通过已有的评估器/回测引擎跑多环境、多周期测试；
    - 如需自进化/优化，必须先接入 README / PROJECT_CONTRACTS 点名的正式训练、离线评估、promotion evidence 和 review 证据链；不得恢复旧 `OptimizationLoop` 参数调整支线。

### 3.2 新评价指标/奖励函数引入

- **步骤概览**：
  - 1）在业务层定义指标含义（如盈亏比、回撤控制、资金利用效率等）；
  - 2）在 `zcore/evaluation`（或 `reward_function_contracts.py`）中新增指标/奖励函数定义；
  - 3）确保这些指标基于统一回测/实盘结果计算，不单独读写原始数据；
  - 4）在评估报告/进化监控契约中增加字段映射（如 `EvolutionGenerationRecord` 中的指标）；
  - 5）在 RewardMechanism 或自进化逻辑里使用这些指标，调整奖励权重。

### 3.3 风控与对手盘协同（风险控制场景）

- **典型链路**：
  - 入场/加仓前：
    - StockSelector 提供“候选股 + 打分”；
    - OpponentAnalyzer 对候选股做对手盘与风险分析，输出风险提示与建议仓位范围；
    - RiskManager 根据策略配置和风险提示，做最终仓位与杠杆决策。
  - 持仓中：
    - 定期/事件驱动触发 OpponentAnalyzer 对当前持仓进行复盘；
    - 对异常模式（如 distribution/false_breakout）发出风险预警；
    - RiskManager 决定减仓/止损/对冲动作。

---

## 4. 角色改动流程模板（最小指引）

- **当需要新增一个 AI 角色时**：
  - 1）在 `fix-shuli-1.md` 中补充调研与任务项（说明背景/目标/上下游）；
  - 2）在本指南中增加该角色的职责与边界描述；
  - 3）在 `share/contracts` 或 `share/interfaces` 中定义输入输出契约；
  - 4）在实现代码前，通过 AGENT 规范走一遍 Step 1–4 的需求/方案/反脑裂调研；
  - 5）实现代码并补充测试，最后更新相关文档链接。

- **当需要修改现有 AI 角色行为时**：
  - 1）在 `fix-shuli-1.md` 中记录变更动机与预期影响（特别是对“赚钱逻辑”的影响）；
  - 2）检查是否影响下游契约（如选股输出、环境标签、风险建议等），如有，先更新契约与协同文档；
  - 3）根据 AGENT Step 4 进行全局搜查，避免出现双实现/旧实现未清理；
  - 4）实施变更后，确保回测/评估结果可以与历史版本对比，确保性能不退化。

本指南为第一版草案，后续在新增角色或协同模式时，应同步更新本文件，使其始终反映系统的“真实协同关系”。***
