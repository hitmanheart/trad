# fix-liucheng-1.md：炒股业务流程 Runbook v1

- 结论小结
  - 本文是“可执行 Runbook”：以 SSOT（事实落盘）为中心，描述每日自动链路 + 允许的人工触发 + 排障入口。
  - 生产唯一主线：scheduler 容器执行 `daily_workflow`；UI 只做观测与“跨进程 task_requests inbox”写入（白名单 4 类）。
  - 交易行为由 SSOT 参数驱动：`config/system/trading_policy_config.json`（TradingPolicy）+ 当日落盘计划 `reports/trader_plans/{YYYY-MM-DD}/trading_plan_*.json`。
  - 离线评估/调参属于 evidence lane：产物落盘为事实报告（facts-only）。其中“仲裁权重”等证据会被计划生成链路自动消费（仍然可回放/可追溯）；但不会直接改写 git 跟踪的生产配置。仅 paper lane 允许在有闸门/可回滚前提下写入 `runtime_data/paper_active/*`。
  - 资金利用率/敞口解释口径已固化到计划 SSOT：`diagnostics.generation_limits`（有效目标总仓位/目标现金比例/订单上限来源）与 `diagnostics.position_budget`（仓位预算分配与闲置预算）。即使缺少 `paper_active` 覆盖配置，也会基于 SSOT TradingPolicy 计算（不会 silent skipped）。
  - 模拟盘（Paper Trading）是资金/持仓 SSOT：`runtime_data/paper_trading_last.json` → 派生 `runtime_data/accounting/account_snapshot_last.json`，资金不再固定 100000。

- 适用读者
  - 运营/使用者：优先看 “3/4/7/8”
  - 开发：再看 “2/5/6/9”，并以代码为准

## 1) 本文定位与硬约束（以 DESIGN.md/Agents.md 为准）

- 分工边界
  - scheduler（唯一执行者）：负责数据采集、选股快照、计划落盘、离线评估（周末）、模拟盘回放与账户快照派生。
  - UI（观测 + 请求）：不内嵌 scheduler；只展示 SSOT 派生事实；需要执行任务时只写入 `runtime_data/task_requests/inbox/*.json`。

- SSOT 优先（Single Source of Truth）
  - 任何“会影响后续交易/评估结果”的信息，必须落盘成 SSOT 文件；UI 只读展示。
  - 禁止把 UI 的瞬时状态当成事实来源（防止重启/跨进程脑裂）。

- 数据完整性口径（已决策，避免过度开发）
  - “交易日完整性”只看 `DAILY_UPDATE_DATA_TYPES` 里是否有失败项（不是逐股票逐日期强对齐）。
  - 非交易日（周末/节假日）日常下载应 `skipped`，不计入失败。

## 2) SSOT 与关键契约（从哪里读/写）

- 交易日历（决定“今天/上一交易日”）
  - `trad_data/unified/trading_calendar.csv`

- 数据下载状态（完整性与回执）
  - `runtime_data/download_status.db`：按交易日记录 `DAILY_UPDATE_DATA_TYPES` 的成功/失败统计
  - `runtime_data/task_requests/`：跨进程请求 SSOT
    - `inbox/`：UI/CLI 写入请求
    - `receipts/`：scheduler 消费后写回执（成功/失败/metadata）

- Universe / 选股快照
  - `runtime_data/stock_pool_last.json`：最新 stock pool（universe）
  - `runtime_data/stock_selection_history/{YYYY-MM-DD}_stock_selection_by_trader.json`

- 交易计划（当日计划 SSOT）
  - `reports/trader_plans/{YYYY-MM-DD}/trading_plan_default.json`
  - `reports/trader_plans/{YYYY-MM-DD}/trading_plan_{trader_type}.json`
  - `reports/trader_plans/{YYYY-MM-DD}/trading_plan_autogen_preview_{trader_type}.json`（shadow lane：只用于离线对照/晋升证据，不影响生产交易语义）

- 交易策略约束（TradingPolicy SSOT）
  - `config/system/trading_policy_config.json`

- 离线评估/调参（evidence lane 产物 SSOT）
  - `runtime_data/trading_plan_offline_eval_last.json`（+ history）
  - `runtime_data/trading_policy_tuning_last.json`（+ history，网格扫综合评分，facts-only）

- Paper（模拟盘）自动进化（paper_active SSOT）
  - `config/system/paper_auto_evolution_config.json`（开关/闸门/阈值；git 跟踪）
  - `runtime_data/paper_active/trading_policy_config.json`（paper-active TradingPolicy，计划生成优先使用）
  - `runtime_data/paper_active/paper_auto_evolution_last.json`（回执 + history）

- 模拟盘与账户口径
  - `runtime_data/paper_trading_last.json`（+ history，回放计划信号得到净值/持仓）
  - `runtime_data/accounting/account_snapshot_last.json`（从 paper_trading 派生，给计划生成的 account_config 使用）
  - `runtime_data/accounting/account_epoch.json`（可选：重置/出入金事件的 epoch/ledger 入口）
## 3) 每日工作流（scheduler: daily_workflow，默认 17:30，mon-fri）

- 入口与实现
  - cron 默认定义：`zservices/jobs/data_update_scheduler/defaults.py`
  - DAG/编排：`zservices/jobs/data_update_scheduler/scheduler_core_mixin.py:_create_daily_workflow`
  - 数据采集 handler：`zservices/jobs/data_update_scheduler/scheduler_handlers_mixin.py`（含“上一交易日补拉/两日不完整应急回填”）

- 目标
  - 每个交易日只产生 1 份“可回放事实链”：数据采集 → 选股快照 → 计划落盘 →（可选）evidence/模拟盘派生。

- 前置条件（必须满足，否则 UI 会看到“无回执/状态不更新”）
  - scheduler 容器在运行（UI 不会代替启动 scheduler）
  - 本地存在交易日历 SSOT（`trad_data/unified/trading_calendar.csv`）

- 执行步骤（概念版，细节以代码为准）
  - Step 0：确定 as_of_date（交易日）与 prev_trading_day（上一交易日）
  - Step 1：数据采集（incremental）
    - 默认只拉“今天”（保持不变）
    - 若上一交易日 `DAILY_UPDATE_DATA_TYPES` 曾失败：先 `force=True` 补拉上一交易日，再拉今天（兜底）
    - 若连续两天上一交易日都不完整：触发一次“应急回填”（近 5 个交易日 `force=True`），无 cron
  - Step 2：生成 stock pool（universe）并落盘：`runtime_data/stock_pool_last.json`
  - Step 3：生成选股快照并落盘：`runtime_data/stock_selection_history/{YYYY-MM-DD}_stock_selection_by_trader.json`
    - 关键：在生成快照前先剔除“停牌/不可交易”标的（volume<=0 或无 bar），并把剔除统计写入 facts-only 证据
      - 入口：`zservices/jobs/data_update_scheduler/scheduler_stock_selection.py`（metadata: `stock_selection_universe_exclusions`）
  - Step 4：生成交易计划并落盘：`reports/trader_plans/{YYYY-MM-DD}/trading_plan_*.json`
    - 计划生成入口：`zservices/trading/trading_plan_generation_service.py`
    - TradingPolicy 应用：默认读 `config/system/trading_policy_config.json`；若存在 `runtime_data/paper_active/trading_policy_config.json` 则优先 override（并在 `diagnostics.trading_policy_active_source` 标注来源）
  - Step 5：可选证据（不改变交易行为）
    - TradeGate v1 preview facts（只做“证据输出”，不做自动切换/晋升）
  - Step 6：模拟盘回放与账户快照派生（monitoring-only）
    - 计划信号回放：`runtime_data/paper_trading_last.json`
    - 账户快照派生：`runtime_data/accounting/account_snapshot_last.json`

- 失败处理（最小闭环优先）
  - 若当日某一步失败：优先保证 SSOT/契约一致，不做“静默降级”。
  - 排障时优先看：`runtime_data/task_requests/receipts/`、scheduler 日志、`runtime_data/download_status.db`。
## 4) 手工触发（UI/跨进程请求）白名单：只写 inbox，不直接跑业务

- 为什么要“跨进程请求”（业务价值，非形式主义）
  - 防止双主线：UI 内嵌 scheduler 会导致重复下载/重复落盘/重复评估，最终 SSOT 污染。
  - 可审计/可回放：inbox/receipts 是事实链；出问题可以追溯“谁在什么时候触发了什么”。
  - 让 UI 轻量：UI 崩溃/重启不影响后台任务；scheduler 才是稳定执行者。

- 允许的 request_type（白名单 4 类）
  - `data_download`：初始下载/补拉范围下载（走同一套下载与存储规范，避免“临时脚本脑裂下载”）
  - `trader_plan_export`：生成某日交易计划（落盘到 `reports/trader_plans/{YYYY-MM-DD}/`）
  - `trading_plan_offline_eval`：离线评估（通常周末自动跑；必要时可手动补跑）
  - `trade_gate_offline_compare`：离线对比（证据输出，不改生产行为）
  - 白名单定义位置：`zservices/jobs/data_update_scheduler/task_request_inbox.py:_ALLOWED_REQUEST_TYPES`

- 幂等与“是否会和每日自动生成冲突”
  - 默认模式不会覆盖已存在的当日计划文件（避免无意重算污染历史）。
    - 逻辑：`scheduler_trader_plan_export.py:_collect_plan_files`（仅当 `mode == force_regenerate` 才会重算覆盖）
  - 推荐实践
    - 日常只依赖 `daily_workflow` 自动生成计划
    - 手动触发只用于：修复数据缺口/补跑某一天/紧急重算（明确接受“事实被重写”的风险）

## 5) 离线评估与调参（facts-only evidence lane）

- “离线评估”与“生成今日计划”的关系
  - 生成计划：面向“今天该怎么买/卖”，产物是当日 `trading_plan_*.json`
  - 离线评估：面向“过去一段时间这个计划/策略表现如何”，产物是 `trading_plan_offline_eval_last.json`
  - 评估产物默认不改“生产参数”；paper-only 场景可由 paper_auto_evolution 在周末 scheduled 评估后自动写入 `runtime_data/paper_active/`（见第 11 节）

- 默认调度（周末）
  - `trading_plan_offline_eval` cron 默认存在（见 `zservices/jobs/data_update_scheduler/defaults.py`），用于周末统一产出证据。

- TradingPolicy 调参（网格扫综合评分）
  - 产物：`runtime_data/trading_policy_tuning_last.json`
  - 作用：给“参数如何选更赚钱/更稳健”提供事实依据；不自动写回生产参数（避免过拟合/误触发）。
## 6) Paper Trading（模拟盘）与 Accounting（资金/持仓口径）

- 目标（以赚钱为目标，但先把口径做“可用+可回放”）
  - 让系统的“资金/持仓”不再是固定常量，而是由模拟盘净值驱动
  - 让换仓/再平衡/资金占用等约束有真实落点（否则所有风控/仓位规则都不可信）

- SSOT 链路
  - 输入：`reports/trader_plans/{YYYY-MM-DD}/trading_plan_*.json`（每日计划信号）
  - 回放执行：`generate_paper_trading_last_report()`（T+1 open 执行，close 估值）
    - 位置：`zservices/trading/trading_plan_offline_evaluation_service.py:generate_paper_trading_last_report`
  - 输出：`runtime_data/paper_trading_last.json`（+ history）
  - 账户快照派生：`AccountSnapshotService._try_build_snapshot_from_paper_trading()`
    - 位置：`zservices/accounting/account_snapshot_service.py`
    - 输出：`runtime_data/accounting/account_snapshot_last.json`

- 资金重置/出入金（运营需要）
  - 通过 `runtime_data/accounting/account_epoch.json` 记录 epoch/ledger 事件（重置、注入、取出）
  - 原则：重置/出入金是“事实事件”，必须落盘可追溯；不要在 UI session 里做隐式改值

## 7) 常见异常与排障（最小可用版）

- 现象：系统总览显示“部分异常”，但你看不出哪里异常
  - 先看 `runtime_data/task_requests/receipts/` 是否有失败回执
  - 再看 `runtime_data/download_status.db` 当日/上一交易日是否存在 failed_types > 0
  - 再看 scheduler 日志里对应 workflow_id 的 metadata（是否触发 prev_day_retry / emergency_backfill）

- 现象：交易计划页里“市场环境”一直显示“震荡（neutral）”
  - neutral 是合法状态：表示“震荡/无明显趋势”，不是“没数据”。
  - UI 显示口径：`zui/pages/trading_plan_page.py:_market_env_display_from_diagnostics`
  - 如果你怀疑是缺数据：优先检查指数/大盘相关数据是否在本地 SSOT 中可用，以及当日计划的 `diagnostics.market_env.reason`

- 现象：计划生成/选股/评估突然报“缺数据”
  - 优先用系统内置的 `data_download` 初始化/补拉机制补齐（避免临时脚本脑裂下载）
  - 若连续两天失败：系统会自动触发一次“近 5 交易日应急回填”（无 cron）

- 现象：手动点击“生成计划”会不会污染纸面交易（paper trading）
  - 默认不覆盖已存在的当日计划文件（除非显式 `force_regenerate`）
  - 纸面交易回放只读取落盘计划信号；因此“是否污染”取决于你是否重写了历史计划文件
## 8) 端到端炒股业务流程（以赚钱为目标）

- 这条链路要解决的核心问题
  - “今天怎么买卖”必须可执行（可交易、成本口径一致、资金/仓位约束真实）
  - “长期怎么变强”必须有证据闭环（评估→归因→调参/权重/晋升→再评估），且避免过拟合

- 日内主链（每天自动）
  - 数据层：交易日增量下载（只拉今天）+ 上一交易日失败补拉（兜底）
  - Universe 层：生成 stock pool（剔除明显不可用标的）
  - 选股层：各 trader 产出候选/评分，并落盘为可回放快照
  - 计划层：仲裁/合成 team plan，并应用 TradingPolicy（换手率/现金比例/止盈分批等）
  - 证据层：记录 diagnostics（market_env、policy 应用、成本假设、剔除统计等）
  - 模拟盘层：用当日计划信号更新净值/持仓（Paper Trading），派生账户快照给下一次计划生成使用

- 周内/周末证据链（每周自动 + 必要时手动）
  - 离线评估：回放历史计划信号，计算收益/回撤/稳定性等指标，落盘为 SSOT 报告
  - 调参建议：基于离线评估窗口做网格扫描，输出“更优候选参数”但不自动写回生产 SSOT
  - 目的：把“拍脑袋改参数”升级成“有事实的改参数”，并可回滚

- 人工参与点（尽量少、但必须可控）
  - 数据补齐：只通过 `data_download` 请求（统一下载/存储规范）
  - 计划重算：默认不做；确需重算必须明确 `force_regenerate` 并接受“事实重写”
  - 资金操作：通过 epoch/ledger 事件（重置/注入/取出）落盘

## 9) 流程评审：当前设计对“赚钱目标”的支持度与高价值优化项

- 支持点（对赚钱有直接贡献）
  - 单一主线（scheduler）+ SSOT：减少重复任务/重复落盘导致的“口径漂移”，让结果可复盘
  - TradingPolicy SSOT：把换手率/现金比例/止盈分批等风险控制从“代码散落”统一成可调参数
  - evidence lane：离线评估/调参默认不自动改“生产交易行为”；paper-only 可自动落地到 `runtime_data/paper_active/`（有闸门+可回滚）

- 主要风险（按严重度，越靠前越优先治理）
  - 风险 1：事实被重写导致回放污染
    - 触发：对历史日期 `force_regenerate` 重算计划
    - 影响：paper trading 与离线评估会被“改写后的计划”重算，历史表现不可比
    - 运营建议：把 `force_regenerate` 视为“发布级动作”，做完要记录原因与范围
  - 风险 2：数据缺口/停牌标的混入导致模型误判
    - 影响：市场环境/选股评分可能被噪声影响，进而影响权重/计划
    - 已有缓解：上一交易日补拉 + 两日不完整应急回填；停牌/不可交易上移剔除
  - 风险 3：过拟合（调参把历史“拟合到极致”，未来失效）
    - 已有缓解：生产链路调参只出报告不自动落地；paper-only 自动落地也有闸门阈值与可回滚开关

- 高价值优化项（优先做“高收益/低风险/低复杂度”）
  - 优化 1：把“历史事实重写”显式化
    - 做法：在 receipts/metadata 里强标记 `force_regenerate=true`，并在 UI 明确提示“将影响回放/评估”
    - 价值：显著降低误操作造成的“历史污染”
  - 优化 2：market_env 词汇与分类全局一致（避免用户误读）
    - 做法：统一状态集合与中文解释（neutral=震荡），并在 diagnostics.reason 里明确缺数据 vs 震荡
    - 价值：减少误判“系统坏了/没数据”，提升可运营性
  - 优化 3：对换手率/现金比例做“证据驱动的阈值迭代”
    - 做法：用周末离线评估/调参报告对 `trading_policy_config.json` 做小步迭代（每次只改少量参数）
    - 价值：从拍脑袋变成事实迭代，且可回滚

- 停止条件（避免过度开发）
  - 当 SSOT 与流程已经稳定跑通、且能定位异常来源时：优先转向“策略质量/信号质量”的改进，而不是继续堆流程。

- 下一步建议（最小行动）
  - 先稳定运行 2~4 周：保持参数不频繁改动，让 paper trading 有连续净值曲线
  - 每周只做 1 次“调参建议→人工落地→下周观察”的节奏，避免频繁切换造成不可归因

## 10) 系统核心能力：从“选股快照”到“团队交易计划”（AI 角色协作/模块协作）

- 先澄清一句：选股快照之后“不是直接计划落盘”，中间有一条团队协作主链
  - 选股快照的职责：把各 Trader 的候选/打分/证据固化成可回放事实（跨模块契约边界）
  - 计划生成的职责：把多 Trader 的信号变成“可执行且成本口径一致”的订单，并把仲裁/风控/理由写进 diagnostics

- 核心输入（来自 SSOT 与快照）
  - universe / stock_pool：`runtime_data/stock_pool_last.json`
  - 选股快照（按 trader）：`runtime_data/stock_selection_history/{YYYY-MM-DD}_stock_selection_by_trader.json`
  - 账户快照（资金/持仓）：`runtime_data/accounting/account_snapshot_last.json`
  - 成本模型（commission/slippage）：计划 metadata.cost_model（由配置派生，落盘在计划里）

- 核心处理（团队协作链路，赚钱语义的关键）
  - Trader 层（多角色并行）
    - 趋势 trader / 稳健 trader / 激进 trader / explorer：各自产出信号与证据
    - 约束：每个 trader 的输出必须可回放（落盘），避免 UI 即时状态/日志当事实
  - 仲裁层（团队融合）
    - 目标：把多 Trader 的信号融合成 team signals（权重、冲突消解、去重、预算分配）
    - SSOT：`runtime_data/trading_plan_arbitration_weights_last.json`
    - 说明：权重本身可以被证据更新，但必须落盘可追溯
  - 风控/交易纪律层（TradingPolicy）
    - 目标：控制换手率、现金比例、止盈分批等“赚钱语义基线”，避免机械清仓/过度换仓
    - SSOT：`config/system/trading_policy_config.json`
  - 可执行性层（orders）
    - 目标：把 signals→orders（含交易成本估计、lot_size/quantity、买卖与换仓资金回笼逻辑）

- 核心输出（计划落盘 + 证据齐全）
  - 当日计划 SSOT：`reports/trader_plans/{YYYY-MM-DD}/trading_plan_*.json`
  - 必须包含（至少）
    - `signals`：可回放信号（证据）
    - `diagnostics`：仲裁/TradingPolicy/market_env/可执行性检查/数据新鲜度等原因链
    - `trading_plan.orders`：最终订单（执行口径）

## 11) 自进化：可以更自动，但要“隔离+有闸门+可回滚”（以模拟盘为验证场）

- 目标（与你的偏好一致）
  - 在“真实数据的模拟盘”上，让部分参数/权重自动进化；生产链路保持稳健与可解释（赚钱优先）。

- 关键风险（必须显式控制）
  - 过拟合：短窗口调到极致 → 未来失效，迁移真实盘易大亏
  - 抖动（thrash）：频繁改参数 → 无法归因，收益不稳定
  - 事实污染：重写历史计划/输入 → 评估与回放不可比，证据链失真

- 当前已落地实现（长期最优但保持简单）
  - 静态配置（git 跟踪，开关/阈值/闸门）：`config/system/paper_auto_evolution_config.json`
  - 输入（facts-only 调参证据）：`runtime_data/trading_policy_tuning_last.json`（+ history）
  - 输出（paper-active SSOT，仅影响 paper，不动生产）：`runtime_data/paper_active/trading_policy_config.json`
  - 回执（可审计 + 可回滚索引）：`runtime_data/paper_active/paper_auto_evolution_last.json`（+ history）
  - 闸门摘要：min_portfolio_days>=20；early(<60) 更严格；要求综合评分相对提升、换手率不显著上升、最大回撤不显著恶化（见配置文件字段）

- 触发时机与隔离策略（防误触）
  - 仅对 scheduler 的“周末 scheduled trading_plan_offline_eval”自动 apply（写入 paper_active）
  - UI/CLI 手工补跑 offline_eval 默认不 apply（避免你点按钮就改了 active policy）

- 回滚方式（保持简单）
  - 最快：把 `config/system/paper_auto_evolution_config.json` 里 `enabled=false`
  - 立即回到生产口径：删除 `runtime_data/paper_active/trading_policy_config.json`（计划生成会回落到 `config/system/trading_policy_config.json`）


## 10) 端到端炒股赚钱流程（核心能力链路）

- 结论（业务视角）
  - “选股快照 →（各 Trader 信号生成/仲裁/约束）→ 次日交易计划落盘” 才是系统核心能力；快照不是直接变成计划，中间存在完整的 AI 角色协作链路（且必须可回放/可审计）。
  - “周末离线评估/调参/晋升证据链”是二级火箭：它不直接改写生产配置，但会产出可消费的证据（权重/参数建议），被计划生成链路以“事实输入”方式消费（仍可回放）。

- 日常（交易日）主线：scheduler → SSOT → 可回放
  - 数据更新（SSOT）
    - 入口：`zservices/jobs/data_update_scheduler/`（daily_workflow）
    - SSOT：本地数据目录（`trad_data/unified/raw/*`）+ 下载完整性状态（`runtime_data/*`）
    - 约束：禁止隐式下载影响计划可回放；缺口补救遵循“次日补拉上一交易日”语义。
  - Universe（可交易候选池）
    - 入口：`zservices/trading/universe_resolver.py`、`zservices/trading/trader_universe_policy.py`
    - 产物：`runtime_data/stock_pool_last.json`
    - 约束：停牌/不可交易标的应在尽可能上游被剔除，避免无效分析。
  - 市场环境（MarketEnv）
    - 入口：`zcore/market_state/` + `zservices/trading/market_env_trader_weight_calibration_service.py`
    - 产物：以 facts-only 证据形式落盘（供计划生成/TradingPolicy 读取）。
  - 选股快照（按 Trader）
    - 入口：`zservices/trading/stock_selection_service.py`、`zservices/trading/signal_generation_service.py`
    - 产物：`runtime_data/stock_selection_history/{YYYY-MM-DD}_stock_selection_by_trader.json`
    - 约束：快照是“候选 + 分数/证据”，不是订单。
  - 交易计划生成（Team Plan / Default）
    - 入口（canonical）：`zservices/trading/trading_plan_generation_service.py`
    - 输入：选股快照 + AccountSnapshot/PaperSnapshot（如有）+ MarketEnv 证据 +（可选）离线评估证据
    - 输出（SSOT）：`reports/trader_plans/{YYYY-MM-DD}/trading_plan_*.json`
    - 关键约束：
      - 可执行性：一手规则/最大订单数/最大仓位等硬约束必须在这里统一执行。
      - 口径一致性：成本模型/换手率口径在计划与离线评估中必须一致。
      - 本地数据预检：短股/数据落后/停牌等在生成链路里 fail-fast 或剔除并写 facts-only diagnostics。
  - Paper Trading（模拟盘，资金/持仓 SSOT）
    - 入口：`zservices/trading/paper_auto_evolution_service.py`（paper lane）+ 模拟盘组件
    - 目标：让资金/持仓随计划执行与行情演化，而不是固定 100000。

- 周末/证据 lane（不直接改写生产配置）
  - 离线评估（复盘/回测口径）
    - 入口：`zservices/trading/trading_plan_offline_evaluation_service.py`（底层：`backtest/engine/real_daily_backtest.py`）
    - 产物：`runtime_data/trading_plan_offline_eval_last.json`（+ history）
  - 闸门对照（facts-only）
    - 入口：`zservices/trading/trade_gate_offline_compare_service.py`
  - 晋升证据（facts-only）
    - 入口：`zservices/trading/promotion_evidence_service.py`
  - paper 自动进化（允许落地到 runtime_data/paper_active/*，可回滚）
    - 入口：`zservices/trading/paper_auto_evolution_service.py` / `paper_autogen_promotion_service.py` / `paper_risk_management_promotion_service.py`

- 流程评审（以“炒股赚钱”为目标）
  - 设计合理性（支持点）
    - 强 SSOT：关键产物落盘可回放，避免“UI 状态/内存状态”导致复盘失真。
    - 证据驱动：离线评估→证据→计划消费，可逐步逼近“更赚钱”的参数/权重（而不是拍脑袋）。
    - 风险可控：生产语义不允许 UI 开关直接改变交易行为；paper lane 才允许自动落地。
  - 主要风险（需要持续治理）
    - 质量基线：当前全量 pytest 并非全绿（大量训练编排器相关合同用例失败/报错），这会降低后续迭代的可靠性与回归信心。
    - 自进化边界：任何自动调整（权重/参数/策略替换）必须有证据窗口与回滚记录，否则会变成“越改越乱”。
  - 高价值优化项（按收益/必要性排序，避免过度开发）
    - 优先修复“训练编排器/合同测试”这类基础可靠性问题，恢复可回归基线。
    - 把 UI 的信息展示进一步 facts-only 化：把关键诊断字段（为什么中性、为什么资金利用率低、为什么剔除）在 UI 统一展示为可读中文。
    - 持续统一口径：成本模型/交易日历/市场状态分类要全项目一致（否则“评估≠生产”，赚钱闭环会失真）。
