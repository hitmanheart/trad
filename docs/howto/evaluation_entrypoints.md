# docs/howto/evaluation_entrypoints.md
#
# 文件路径：docs/howto/evaluation_entrypoints.md
# 文件名：evaluation_entrypoints.md
# 文件职责：评估/回测/治理入口索引；RL 晋级资格以
# `docs/architecture/RL_TRAINING_GOVERNANCE.md` 为唯一 SSOT，用于防止新人或其他 AI 再造一套评估体系（脑裂）。
#
# 约束：
# - 这里只记录"稳定入口 + 产物路径 + 口径边界"，不复制 RL 晋级门禁，不引入新概念/新框架。
# - 任何新增评估产物，必须在这里加一条索引（或复用现有条目），否则视为脑裂风险。

> 2026-07-27 退役声明：`runtime_data/trading_plan_offline_eval_last.json`、
> `runtime_data/trading_plan_offline_eval_history/` 及其周末/回填/周度重放工具已经物理退役。
> 它们不能恢复为当前冠军、资金、席位、RL 晋级或正式收益证据。本文后续旧路径文字仅为
> 迁移前背景。current-incumbents policy RAW fair25d / formal-current downstream fair25d
> 分别回答近期模型适应性与正式下游兑现，不能互相替代。
> 当前 incumbents 的 policy RAW fair25d 只回答近期适应性，formal-current fair25d
> 只回答下游兑现。当前首次 RL 晋级口径以
> `docs/architecture/RL_TRAINING_GOVERNANCE.md` 的“当前资格决策表”为唯一来源：
> 合格的 `recent_fair25d` paired policy RAW 加双 seed 可作为首次晋级依据；
> `post_training_oos` 只用于晋级后的监测与回退，不是首次晋级前置条件。
> 本文中的较早 OOS-only 文字仅保留作历史迁移记录，不得作为当前规则。

## 0. 评估口径总约束（先看）

- **执行口径 SSOT**：T+1 开盘执行，参考 `backtest/engine/real_daily_backtest.py`
  - 复权口径：`adj_factor` 中的 `YYYYMMDD` 必须按日历日期解析，再按同一标的的最后可用因子进行前复权；禁止把纯数字日期当作 Unix 纳秒时间戳，否则会把整段价格静默退化为近似未复权。
  - 退市估值口径：若本地 `stock_basic` 生命周期快照存在明确 `delist_date`，且回测持仓在 `delist_date` 当日或之后仍未退出，`RealDailyBacktestEngine` 仅在收盘估值层按 0 计价并输出 `engine_facts.delisting_valuation`；不伪造卖出成交、不改写订单历史。无明确 `delist_date` 的非上市/异常状态只输出 facts/manual review，不自动归零。
  - 停牌估值口径：order-based replay 的持仓当日缺有效 close 时，仅当正式当日 `suspend_snapshot` 明确包含该标的，才使用严格早于估值日的最近有效 close；只改变收盘估值，不伪造成交、不放宽停牌订单拒绝。快照缺失/未命中、没有更早有效 close、普通行情缺口或仅有未来价格时继续 fail-closed。
  - 生命周期快照供应：`stock_basic_refresh` 在每个交易日 `18:10`（Asia/Shanghai）归档，回放只取 `as_of` 当日或更早快照；若历史快照不存在，禁止用未来快照补写历史。涉及 Layer-1 候选池或 fair25d 的回放应直接标记为数据不足，不得将 `unknown` 包装成可用于收益、权重或晋级的证据；本地日版本至少保留 60 个自然日。
- **统一评估契约 SSOT**：`share/contracts/evaluation_contracts.py`
- **统一评估器（训练域）**：`strategies/ai_traders/unified_training_evaluator.py`
- **禁止静默降级**：缺依赖/缺数据必须显式失败或输出 facts-only diagnostics（见 `docs/architecture/PROJECT_CONTRACTS.md`）
- **current-incumbents fair25d 解析入口**是 `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py::resolve_current_research_fair25d_evidence`。模型能力必须显式读取 `policy_raw_seat_local + current incumbents + 25d + equal_seat + 20万连续账户` 的已配对研究 replay/offline_eval。`formal_current` 只用于下游兑现归因，其等额研究估值身份独立于 policy RAW 现金校验版本。旧 `trading_plan_offline_eval_last/history` 已退出当前冠军、资金和晋级证据链。
- **formal-current downstream fair25d resolver**：仍使用上述 resolver，并显式传入 `evaluation_target_source="formal_current"`；它只读取正式组合/下游兑现证据，不得被当作 policy RAW 模型能力或晋级证据。
- `tools/run_production_aligned_replay.py` 通过 `--evaluation-target-source` 显式区分同源证据：`policy_raw_seat_local` 只评估 RL 模型自身目标仓位，报告标记 `replay_mode=policy_raw_order_based_v1`；`formal_current` 评估下游正式链兑现效果，报告标记 `replay_mode=formal_current_order_based_v1`。`policy_raw_seat_local_after_budget` 只用于预算缩放单变量的动态 research-only 归因，复用 policy RAW 订单回放引擎但不属于模型冠军证据；在滚动重建模式下它不是纯预算层 static counterfactual，纯预算对照必须另用冻结 baseline 计划的 no-write/in-memory 同执行器比较。三者复用同一 T+1、费用、滑点订单执行引擎，但输入订单业务语义不同，不得混称；不传参数时保持 `formal_current`，模型能力研究必须显式传 `policy_raw_seat_local`。只有在非 `official` runtime channel 且使用 policy RAW 时，才可额外传 `--preserve-selector-candidate-order`；若验证一手预算预过滤，则再显式传 `--research-candidate-budget-prelimit`，它按隔离 override registry 的席位预算和最新收盘价执行候选过滤。这些开关只作用于 research-only，不改变正式 selector、registry、latest/history 或订单仓位链。

## 0.1 评估产物目录（避免重建旧根目录）

- 当前正式评估事实、latest/history 和运行态落在 `runtime_data/`；正式计划及其可审阅报告落在 `reports/`。每个稳定入口在本文相应条目中列出具体子路径。
- 仓库根目录 `evaluation_results/` 已退役，不是当前评估器的读写目标；不得为新工具、脚本或任务重新创建该目录。
- 历史 schema 中出现的 `data_cache/evaluation_results` 仅是旧配置默认值，不是正式评估产物入口；新增正式消费者必须使用本文登记的 `runtime_data/` 或 `reports/` 路径。

## 0.2 现状 -> 目标（避免把"统一评估器"误解为又一套评估体系）

- 现状（Current）
  - `share/contracts/evaluation_contracts.py`：**唯一 I/O 契约**（EvaluationRequest/Result/Response）
  - `strategies/ai_traders/unified_training_evaluator.py`：**统一评估路由器（Router）** + 少量历史兼容（legacy_ssot_adapter）
    - 重要说明（facts-only）：legacy_ssot_adapter 仅用于兼容旧调用 `evaluate(performance_dict, EvaluationConfig)`，
      只读取输入 dict 里的 `fitness/overall_fitness` 作为 overall_fitness；未提供则为 0.0（避免隐藏评分规则导致脑裂）
  - `backtest/engine/real_daily_backtest.py`：真实回测执行口径（T+1 open）
  - `backtest/engine/real_daily_backtest.py`：唯一回测执行内核；`UnifiedTrainingEvaluator` 在其 Backtest 分支中直接委托该内核，不保留历史兼容门面。
  - AutoGen 专用评估器链路：已退出当前正式入口；如历史文档仍提到 `zservices/autogen/evaluator.py`，应视为旧链留痕；当前正式边界以 `README.md + docs/architecture/PROJECT_CONTRACTS.md` 为准
  - `zcore/evaluation/ssot_evaluator.py`：因果/反馈分析（与"回测执行"不同职责；不要混用为 backtest）
- **B-line fitness 口径**：`zcore/evaluation/fitness_policy.py::compute_trading_fitness` 仅用于已有证据的排序/对照，不替代 RL `model_gate`。当输入为指标 dict 时，所有当前启用权重所需字段必须显式存在；字段缺失返回 `no_data`，字段显式为 `0` 仍是有效事实。该规则不改变训练、晋级、registry 写入或正式交易语义。
- 目标（Target）
  - **对外只有一个评估入口语义**：调用方只面向 `UnifiedTrainingEvaluator.evaluate(EvaluationRequest)` + 契约字段
  - **内部可多实现，但不允许多口径**：Backtest/SSOT/增强评估都必须回填到同一份 EvaluationResult 指标结构
  - **SSOT evaluator 不允许"默认假装可用"**：未注入就 fail-fast（当前实现已满足）

- 常见混淆（必须避免）
  - `share/contracts/unified_evaluator_schema.py::EvaluationConfig` **不是**对外业务契约（历史/示例 schema），不要在业务/证据模块中使用。
  - 业务/证据模块的唯一配置契约：`share/contracts/evaluation_contracts.py::EvaluationConfig`（含 commission/slippage/metadata 等，且与 UnifiedTrainingEvaluator 对齐）。
  - 正式调用方仍应面向 `UnifiedTrainingEvaluator.evaluate(EvaluationRequest)`；真实执行事实仍以 `RealDailyBacktestEngine` 为准。

## 0.3 常见误区（脑裂高发点）

- 误区 1：以为 `UnifiedTrainingEvaluator` 会自动把所有历史兼容路由都"自己初始化好"
  - 事实：当前正式入口只要求 SSOT / Backtest / 增强评估口径可用；历史 AutoGen 路由已退出，不应再被当成现行能力
- 误区 2：把 `zcore.evaluation.SSOTEvaluator` 当作回测引擎
  - 事实：它是"反馈/因果分析"组件；执行口径以 `RealDailyBacktestEngine` 为准

## 0.4 DoD（可执行验收条款）：Backtest vs UnifiedEvaluator 不矛盾

- DoD-Convergence-1（核心一致性）：同一份 `EvaluationRequest`（同 market_data/同成本/同策略）下：
  - direct engine：`RealDailyBacktestEngine.run_backtest(request)` 的 `daily_returns/trade_history` 为事实源
  - unified 路由：`UnifiedTrainingEvaluator.evaluate(request, model_or_engine=engine)`
  - 要求：unified 的 `PerformanceMetrics.total_return/volatility/sharpe_ratio/total_trades` 必须可从 engine facts 推导且与期望一致（禁止"success=True 但指标全 0"）
  - 回归测试：`tests/backtest/test_unified_backtest_metrics_convergence.py`

- DoD-Convergence-2（证据字段稳定性）：Unified(backtest) 必须携带可回放的最小 facts（用于证据报告/门禁审计）：
  - 路径：`EvaluationResponse.result.metadata.engine_facts`
  - 必含字段（key 必须存在；值可为空列表，但禁止缺 key）：
    - `start_date: str`
    - `end_date: str`
    - `universe: list[str]`
    - `daily_returns: list`（可为空；但若 engine 产出则必须透传）
    - `order_history: list`（可为空；但若 engine 产出则必须透传）
  - 回归测试：`tests/backtest/test_unified_backtest_engine_facts_contract.py`

## 0.5 白名单（迁移期）：允许 direct backtest 的模块（必须显式登记，防止入口扩散）

- 原则（强约束）
  - **允许 direct backtest 的目的**只能是"生成 SSOT 评估证据产物"（reports/runtime_data），而不是在业务流程里偷偷走另一套口径。
  - 除以下白名单外，新增任何 `RealDailyBacktestEngine` 的 direct 调用，视为脑裂风险：必须改走 `UnifiedTrainingEvaluator.evaluate(EvaluationRequest)` 或先更新本文档再实施。

- 白名单列表（当前代码事实）
  - 运行时代码白名单：
    - `strategies/ai_traders/unified_training_evaluator.py`：统一评估路由器内部允许 direct import 执行内核，但对外仍必须维持 `UnifiedTrainingEvaluator.evaluate(EvaluationRequest)` 语义。
  - 测试代码（回归语义）：`tests/backtest/*`、`tests/e2e/test_unified_evaluation_pipeline.py`

- 迁移方向（Target，先 A 后 B）
  - Phase A（已做）：先确保 unified(backtest) 指标可从 engine facts 推导（DoD-Convergence-1）。
  - Phase B（后做）：逐步把白名单中的 direct backtest 调用，统一收敛到 `UnifiedTrainingEvaluator(BACKTEST)` 作为对外入口；engine 仅作为执行事实实现。

- 已迁移（不再属于 direct backtest 白名单）
  - Autogen 评估器/冠军刷新/门禁校准：已统一通过 `UnifiedTrainingEvaluator(BACKTEST)` 路由回测。
  - TradeGate 离线对照报告：已统一通过 `UnifiedTrainingEvaluator(BACKTEST)` 路由回测（不再 direct import `RealDailyBacktestEngine`）。
  - TradingPlan 离线评估/纸面交易/策略调参报告：已统一通过 `UnifiedTrainingEvaluator(BACKTEST)` 路由回测（不再 direct import `RealDailyBacktestEngine`）。
  - 选股周对比（deep backtest 证据）：已统一通过 `UnifiedTrainingEvaluator(BACKTEST)` 路由回测（不再 direct import `RealDailyBacktestEngine`）。

- 静态门禁（必须记住）
  - 测试：`tests/unit/test_no_new_direct_backtest_entrypoints.py`
  - 人话：以后谁再偷偷在业务代码里 direct import `RealDailyBacktestEngine`，测试会直接拦下。

## 0.5B 回测 / 回放工具地图（防拿错工具）

- AI 业务效果使用 `tools/show_ai_trading_decision_forward_evaluation.py` 读取生产侧 F/A 同窗账户事实与 R RAW 目标/订单事实，由 `performance-retro` 分别做账户结果和动作差异的只读归因；R 不形成账户收益，完整 AI 历史交易回放已退役。下列传统 selector/RL 与生产对齐回放入口不受影响。
- 当前正式语义：
  - 正式证据、生产对齐回放、周度重放、纸面回放、RL 训练环境是不同工具，不得混成同一种赚钱证据。
  - 训练快验、历史计划回放、正式赚钱证据混用，会把"研究里看起来强"误判成"真钱里更会赚钱"。
- 固定验收：
  - 看 current-incumbents policy RAW fair25d：从 `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights` 调用 `resolve_current_research_fair25d_evidence(..., evaluation_target_source="policy_raw_seat_local")`，它返回已配对的 policy RAW、当前冠军、25d、equal-seat、20 万连续研究账户证据。
  - 重放历史生产链：进入 `production_aligned_replay_service.py` / `tools/run_production_aligned_replay.py`。
  - 快速观察 RL 策略表现：进入 `zservices/training/rl_training_runtime.py`。

- **current-incumbents policy RAW fair25d 证据**
  - 入口：`zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py::resolve_current_research_fair25d_evidence`
  - 代表产物：由 resolver 返回的、带 request fingerprint 的 `runtime_data/production_aligned_replay_history__<runtime_channel>/offline_eval_reports/*.json`
  - 适用场景：回答现任 RL incumbent 在同源 25d 隔离账户中的模型能力、收益、回撤和证据完整性，以及是否需要训练或诊断；下游兑现效果另读 `formal-current downstream fair25d`。
  - Pandera 读法：若怀疑评估摘要表口径漂移，可看 `inputs.pandera_readonly_alerts_path` 指向的 `runtime_data/tmp/pandera_readonly_alerts.jsonl`；它是只读告警，不会新开第二套 latest/history。想快速汇总最近是谁在报、报了哪些契约，可直接跑 `python tools/diagnostics/show_pandera_alert_summary.py --json`。
  - 可插拔能力总入口：若不确定 `Pandera / Optuna / QuantStats` 当前是否已接线、默认开关和边界是什么，先看 `docs/howto/optional_capabilities_entrypoints.md`，再跑 `python tools/diagnostics/show_capability_status.py --json`。人话：先分清"正式评估入口"和"外挂能力入口"，别把研究外挂误当正式赚钱证据。

- **生产对齐回放外壳**
  - 入口：
    - 服务：`zservices/trading/production_aligned_replay_service.py`
    - CLI：`tools/run_production_aligned_replay.py`
    - 研究 fair25d 的资金条件：当用途是 RL/Trader 模型能力 compare，CLI/request 必须显式传 `evaluation_seat_allocation_mode=equal_seat`。它固定隔离 20 万账户四席各自拥有独立 5 万元权益、90% 席位敞口上限，并同时约束 Team Signals 与 seat budget；生产正式计划当前也固定等权，但按真实账户净值和共享现金计算预算。不得将同 universe `equal_weight` 股票组合基线与该字段混读。
    - `default` 是团队正式计划目标，不是可按单席 5 万元解释的 named trader。`trader_types` 含 `default` 时，回放必须使用 `evaluation_seat_allocation_mode=production`；与研究 `equal_seat` 组合会被 fail-closed。production 回放中的现金不足、部分成交或有效 25d 证据不足仍是真实下游兑现事实，不能通过切换为 equal-seat 或放宽门禁消除。
    - 原因：模型 compare 的目标是消除“资金多所以收益多”的噪音；研究账户不读取生产资产，也不允许席位间借款或转移盈亏。生产与研究即使都等权，账户、产物和消费者仍严格隔离。
    - 历史 `weekly_buy_day_throttle_v1` 已按研究结论退出 CLI 和 replay 服务，不得复用旧参数或旧报告启动新实验。当前 CLI 不提供 research flag 入口，服务收到非空 `research_experiment_flags` 会 fail-closed。若要定位同源连续账户中入场、持有、减仓与风险退出的贡献，可在非 `official` 研究通道显式传 `--trajectory-output-dir <isolated_dir>`；它只写隔离轨迹，official 通道会拒绝，不能覆盖正式账户或用作晋级证据。
  - 适用场景：
    - 指定历史区间，按生产交易日历检查计划覆盖；
    - 必要时先用正式计划主链补齐缺失计划；
    - 再复用正式 `offline_eval` 语义做最新窗口或周度重放。
  - 关键边界：
    - 旧全局 offline-eval writer 已退役；只写本次 runtime channel 的隔离报告；
    - 研究通道若显式关闭正式 offline_eval history，仍必须将完整评分卡写入 `runtime_data/production_aligned_replay_history__<runtime_channel>/offline_eval_reports/`，并由本次 replay 的 `results.offline_eval_replay.items[].artifacts.research_snapshot` 精确指向。它是研究证据，不得被正式权重或晋级消费者当作官方 history。
    - 默认不伪造缺件；
    - `alignment_mode` 当前不要依赖隐含默认值理解业务语义：
      - service `ProductionAlignedReplayRequest` 默认 `alignment_mode=historical-baseline`；普通历史证据回放可直接读取历史真实计划证据
      - CLI `tools/run_production_aligned_replay.py` 默认已显式收口到 `formal-current`。当使用 `rebuild_all_with_current_incumbents` 时，`snapshot_root` 必须指向用当前 selector 在目标日期逐日重放得到的隔离快照根；运行前会核验每个交易日、每个席位的模型路径，禁止把记录当日历史模型的 canonical `runtime_data/stock_selection_history` 直接当作 current-selector 输入。
    - 当前执行纪律：
      - 普通历史证据回放，显式写 `alignment_mode=historical-baseline`
      - 任何要表达“按当前正式主链公平 compare / confirm”的回放，显式写 `alignment_mode=formal-current`
      - 单次 `formal-current` 回放只会生成一条 lane（F 或 policy RAW 的 R），结果中的 `lane_comparability_evidence` 是该 lane 的事实；`results.fra_comparability_qualification.status=not_available` 表示尚未汇总 F/R/A，不能把 lane-local `fairness_window_qualification` 解读为三轨可比。只有收集三份同窗 evidence 后，才调用 `build_fra_comparability_qualification()` 得出 `comparable/not_comparable`。
    - 只有显式要求 `alignment_mode=formal-current` 时，`historical_artifacts_only` 才会被拦下；人话：普通历史证据回放默认可以直接读，但如果你说"我要按当前正式主链对齐重放"，那就必须改走 current-formal 的重建模式。
    - `rebuild_missing_artifacts` 也只允许复用正式计划生成主链补缺口。
    - `rebuild_all_with_current_incumbents` 的研究/runtime 证据必须写在回放自己的隔离 `runtime_data/` 下；历史日生成计划固定按隔离账户四席等权，不读取正式全局 runtime 证据改变 Team Gate 资金。
    - offline-eval 的 `window_end` 晚于当前回放 `as_of_date` 时必须视为未来证据并拒绝，不得按 `staleness=0` 使用。
  - 固定模式说明（很重要）：
    - `historical_artifacts_only`：只读取历史真实计划证据；如果区间内缺计划，直接报错，不偷偷补。
    - `rebuild_missing_artifacts`：仍以历史计划为主，只对缺口日期用正式计划主链补齐。
    - `rebuild_all_with_current_incumbents`：整段区间都用"今天最新正式主链"重建计划，再做回放；它会写入独立回放目录，不能覆盖 `reports/trader_plans/` 里的真实历史证据。
      - 续跑会复用同请求目录中的完整日计划。订单构建等生成逻辑有变时，请为新对照记录 runner 镜像摘要，指定独立的 `--runtime-channel` 和新的 `--generated-plan-root-base`，首次执行加 `--no-resume`。请求指纹没有覆盖全部计划生成源码，两版代码可能命中同一批计划。
  - 运行态 / 唯一进程：
    - 运行态文件：`runtime_data/production_aligned_replay_runtime.json`
    - 锁文件：`runtime_data/locks/production_aligned_replay.lock`
    - 人话：以后判断"有没有人在跑、跑到哪了、还剩多少"，统一先看这两个，不要自己猜。
  - 运行通道：
    - 默认通道：`official`，继续使用上面的正式运行态与锁文件；
    - 研究通道示例：`research_demo`，使用独立运行态 / 独立锁 / 独立 last / 独立 history；
    - 人话：正式回放和研究回放不能再抢同一条车道，避免把"研究任务占锁"误判成"正式任务异常"。
  - 重研究交接：由 `scheduler` 创建的 `research_iofast` job 只能由显式 runner 领取；命令、领取方式与重跑规则见 `docs/architecture/TRAINING_CONTAINER_ROUTING.md`。不得直接写入 `runtime_data/research_runner/jobs/`，也不得让 `scheduler_iofast` 消费正式 request inbox。
  - 研究 override（仅非 `official` 通道允许）：
    - `--current-incumbents-snapshot-override-path <json>`：显式指定 frozen current-incumbents snapshot；也可直接指向已完成 replay 报告，入口只读取其 `results.current_incumbents_snapshot`，并记录 `snapshot_source=replay_results`。这样旧/新 selector A/B 可复用同一份已冻结身份，不需要人工复制快照；显式 override 仍必须具备完整模型/manifest 内容指纹，并可跨 registry 激活日前的历史窗口复用；未显式 override 时仍严格执行 registry 激活日边界。不得用于 `official` 通道。
    - `--trader-rl-serving-registry-override-path <json>`：显式指定 RL serving registry；
    - 适用场景：做“污染前 vs 污染后”“旧冠军 vs 当前冠军”的同窗 research replay，不改正式 registry。
  - Trace 追踪：
    - 每次回放允许传 `trace_id / parent_trace_id`；
    - 人话：以后看到一份回放结果，能追到它属于哪次外层研究、哪次 baseline / experiment，不靠猜。
  - Web 入口：
    - 页面：`生产对齐回放`
    - 人话：以后如果只是想选时间、发起后台回放、看 ETA 和历史记录，优先用这个页面，不必手敲命令。
  - 账户与账本边界：
    - 这条入口是研究 / 诊断回放，不是正式账户重置入口；
    - 研究运行必须显式使用解析后不指向 `runtime_data/accounting` 的隔离账户根，并在该根内由隔离 epoch/events 确定性生成内嵌 `seats` 的 snapshot；不得读取正式 current snapshot 作为研究账户起点，也不得使用 paper、旧 snapshot 或独立 seat ledger 补齐状态；
    - 不得覆盖正式 `reports/trader_plans/*`、`runtime_data/accounting/*`、`runtime_data/paper_trading_last.json` 或交易计划页里的正式账户摘要。
    - 人话：研究钱包和正式钱包从输入根到输出根都分开，研究结果不能反向改正式钱包。
  - 推荐命令（安全默认口径）：
    - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/run_production_aligned_replay.py --start-date 2026-03-31 --end-date 2026-04-03 --trader-types default,stable,trend,opportunistic,explorer --replay-mode historical_artifacts_only --window-sampling latest_only --dry-run"`
  - 推荐命令（用当前正式主链重建整段历史）：
    - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/run_production_aligned_replay.py --start-date 2026-03-01 --end-date 2026-03-31 --trader-types default,stable,trend,opportunistic,explorer --replay-mode rebuild_all_with_current_incumbents --window-sampling latest_only"`

- **本地学习意图影子 vs formal 归因（研究专用）**
  - 入口：
    - 唯一入口：`tools/run_fair25d_local_intent_shadow_attribution.py`
  - 适用场景：
    - 只在已完成的 fair25d 冻结证据内，观察独立本地学习意图影子与 formal 结果的行为差异。
  - 关键边界：
    - 标准入口的当前唯一有效模式是 `fair25d_reference`：必须显式传入一份已完成、`alignment_mode=formal-current`、`fairness_window_qualification.status=ok` 的 fair25d replay 报告。它直接复用该报告冻结的 `effective_plan_root`、`research_accounting` 20 万滚动账户种子、每席 `trading_plan_<trader>.json`、selector 与 RL incumbent 指纹；任一评估日、指纹、账户起点或覆盖率不一致即拒绝生成。计划根可额外含唯一一个与账户种子同日的初始化计划目录；它不属于 25 个 offline_eval 评估日，归因入口必须按 frozen offline_eval 的 `window_start/window_end` 精确过滤，禁止把该种子日误判为第 26 个评估日或接受其他窗口外目录。
    - formal 指标直接读取该 fair25d 的 offline_eval，因此必须与交易计划页同一证据文件逐项一致；`local_intent_shadow` 只观察独立本地学习意图，不是 RL RAW 动作，也不能解释为 formal 下游损耗、冠军晋级、资金权重或正式收益证据。
    - fair25d 必须显式具备 `days_with_valid_decision` 与 `valid_decision_ratio`；全 HOLD 是有效决策。旧报告缺字段时拒绝生成，不用 `days_with_any_signal` 回退。
    - 已退役的 direct 长窗、旧 RAW/formal 包装和独立 smoke 不再提供 CLI、参数或可读取的长期收益/回撤产物。历史相关产物可由当前入口重建，完成消费者核验后物理删除；Git 历史只保留迁移审计。
    - 唯一入口写入用户显式指定的 `temp/<run_id>/`；
    - 新 compare 不读取 live registry、不重建 selector 候选池、不执行 round1/round2 分段回放；它只接受 fair25d replay 已冻结的输入，并对每个 trader 的 25 个计划日核验 selector/RL/账户指纹。
    - `--sandbox-parent` 只能落在 `temp/` 下，禁止传 `reports/trader_plans`、`runtime_data/accounting` 或任何越界路径。
  - 新人最简用法：
    - 默认只用 `tools/run_fair25d_local_intent_shadow_attribution.py` 开新归因；
    - 启动后先核对输出中的 `fair25d_reference`：replay 报告路径、request_fingerprint、offline_eval 路径、20 万 seed、plan root、selector 与四个 RL artifact 必须齐全。
  - 固定读法：
    - formal 收益、回撤、交易次数必须直接引用 reference offline_eval，并可与交易计划页逐项核对；影子侧只读作独立本地意图行为观察。
    - fair25d 的 25 天指隔离账户的 25 个实际执行日；冻结计划根可额外包含首日 20 万元初始化计划。该种子日必须与账户种子快照同日且没有执行成交，归因工具会校验这一点，不能把任意 26 天计划误读为 fair25d。
    - 影子侧仅接受 source 明确为 `learning_intent_independent_producer_shadow_v1` 的 `local_intended_target_position_before_position_sizing`；不得回退到 `policy_original_target_position` 或 formal `target_position`。`trading_plan.orders` 仅是方向预览，不能当成可执行订单。
    - 归因细节直接读取 `fair25d_local_intent_shadow_attribution_last.json::by_trader.<trader>.local_intent_shadow_adapter`、`formal`、`local_intent_shadow` 与 `delta`；不再存在独立二次加工脚本。
  - 人话：这个入口只服务隔离研究 compare，不能把研究产物写回正式交易计划或正式钱包。

- **候选机会边界（研究专用）**
  - 标准入口：`tools/run_candidate_opportunity_boundary.py`；领域实现：`zservices/preflight/candidate_opportunity_boundary_service.py`。
  - 适用场景：在冻结的某日真实 selector 候选池内，以后验收益构造受单席账户份额、仓位、持有期、费用和滑点约束的理论上界，并与同一日实际 formal 入选股票的同限额固定持有做只读对照。它用于区分“候选池没有足够机会”与“候选机会存在但尚未被策略链抓住”。
  - 固定边界：入口只允许写带运行标识的 research 输出目录，且必须显式传入与冻结计划同源的 `candidate_snapshot_root` 和 `data_cutoff_date`；current fair25d 聚合固定从来源报告的 `execution_window_end` 传入数据截止日，截止日之后新增的本地行情不得改变历史成熟样本，截止日以内缺少必要复权仍须 fail-closed。启动时在 CLI 边界装配既有 DI 组合根，再复用正式 offline evaluator。领域服务不得自行 bootstrap；不得写正式计划、账户、offline_eval latest/history、冠军 registry 或任何资金/订单/仓位决策。
  - 固定读法：单席报告只读取 `schema_version=candidate_opportunity_boundary_v3_1`，current fair25d 聚合只读取 `schema_version=current_fair25d_opportunity_boundary_bundle_v8`。offline evaluator 的 25 日窗口是 T+1 执行日窗口；聚合入口必须用 `inputs.available_days` 映射到前一交易日计划，分别记录 25 日 `signal_window` 与 25 日 `execution_window`，不得把执行窗直接当 selector 信号窗或要求未来行情。入口从正确的 25 日信号窗冻结 selector 快照逐席读取 `diagnostics.label_version`，校验版本一致并解析 stable H12、trend H10、opportunistic H5、explorer H5；成熟门槛按 `25-H` 分别为 13/15/20/20 日。`selector_opportunity_boundary` 在该 trader 每日真实 selector 排名输出中构造对应风格期的可执行事后机会边界；`rl_reachable_opportunity_boundary` 只在同日 `rl_serving_summary.active_symbols` 中构造相同边界；`rl_selected_fixed_hold` 读取计划中由正式 RL serving 产生的正目标股票，用相同风格期、费用和仓位约束衡量 RL 选股捕获。后验和 oracle 排序使用与正式回测一致的前复权 T+1/退出日开盘价，一手可买性仍按当日原始开盘价；复权快照缺失则拒绝生成。三者必须来自同一冻结 selector、formal plan、交易日、价格与账户证据。该边界使用未来真实收益排序，不证明 selector 当时可识别赢家，也不是 RL 可学习收益目标；`rl_selected_fixed_hold` 不等同 RAW 动态策略或 formal 动态执行。归因给 selector 或 RL 前，仍须读取同窗 rank IC、TopK 后验和跨窗稳定性。
  - 资金语义：每个 trader 使用独立 5 万元标准席位账户，保留该席正式单票上限、总敞口、最多下单数、一手、费用和滑点约束，收益以该席净值为分母。来源 fair25d 仍是 20 万元 `equal_seat` 连续账户，但其 22.5% 整户贡献尺度只用于核验同源席位身份，不进入机会收益分母；不得读取历史生产动态仲裁权重，也不得把机会边界解释成 trader 实际盈利能力。候选边界与市场比较时必须使用边界自身的实际投入比例；formal-current 收益与市场比较时使用 formal 自身投入比例，禁止混用。
  - 捕获语义：`projection_capture_rate = RL可达事后边界 / selector事后机会边界`，页面称为“槽位/候选边界收益比”，不能叫覆盖概率、排序质量或槽位保留率。候选边界读取冻结 selector 的 selected_symbols；实际槽位优先保留已有持仓，可能包含当天候选之外的股票，两个集合不保证包含关系，比率可能超过 100%。低值必须再看同窗 rank IC、TopK 和排名分段收益，禁止直接推导扩槽、改投影或启动 RL。`rl_selection_capture_rate = RL正目标选股固定持有 / RL可达事后边界`；`total_capture_rate = RL正目标选股固定持有 / selector事后机会边界`。任一分母非正、评估失败或部署证据不足时对应比率不可读，不得伪装为 0。UI 默认直接展示 `rl_selected_fixed_hold.total_return`，不展示跨零后无直观上限的 `rl_selection_capture_rate`，避免把负比率误读成正式收益或能力百分位。该固定持有收益为负时不能单独触发训练提醒；当前提醒按 RAW 收益与同窗敞口调整市场基准的比较，提示继续观察、分层归因或证据不足，不自动把问题归给 selector、RL 或下游。
  - 页面冠军时间：`当前冠军晋级时间` 追溯正式 incumbent registry 指向的能力冠军原始训练 manifest；确定性 observation 迁移和故障恢复时间不算新的能力晋级。
  - 执行约束：新开股票必须按共享 `get_buy_quantity_rule(symbol).minimum` 满足最低买入量（科创200股、其他沿原100股），且不得突破同一冻结计划的单票上限和总敞口；一手不可执行时继续检查下一候选。独立 5 万元标准席位不读取信号或生产计划中的 `seat_to_account_position_scale`，该字段属于全账户资金映射，不参与候选机会质量；缺少 selector 快照、RL 可达槽位、成熟价格或必要评估指标时 fail-closed。
  - 边界：该工具不生成伪正式动态策略，不替代连续账户 formal fair25d，也不作为模型晋级、资金调整或正式下单依据。旧 v1-v3.0 及 bundle v7 只作历史诊断，不自动重算，UI 不读取旧 bundle；这些报告不得继续作为当前训练优先级或能力结论。
  - 人话：先看选股有没有提供好题，再看好题有没有进入 RL，最后看 RL 有没有选中；真正的 trader 成绩仍看动态 formal fair25d。

- **research local-intent cap（研究专用）**
  - 复用入口：`zservices/trading/position_sizing_mode_offline_compare_service.py` 的 `research_local_intent_cap_v1`。
  - 适用场景：已由 fair25d 同源归因确认 formal 目标经常高于有效的独立本地学习意图影子 `local_intended_target_position_before_position_sizing` 时，验证这种放大是否伤害费后收益或回撤。
  - 行为：从 source formal 计划的既有目标、风险硬线和账户约束开始，只在 formal target 高于同一行有效 local intent 时截回 local intent，然后重建订单。
  - 边界：不放松止损、总敞口、单票上限、成交、T+1 或 Team Gate；调用方必须把计划根、report last/history 与缓存显式路由到带 run ID 的 `temp/` 目录。该意图不是 RL RAW 动作，本 compare 也不能代表完整下游损耗；它不是生产配置、调度开关或晋级证据。必须在同窗和独立非重叠窗口都改善后，才可讨论正式契约调整。

- **纸面回放**
  - 入口：`generate_paper_trading_last_report(...)`
  - 代表产物：`runtime_data/paper_trading_last.json`
  - 适用场景：观察近实时 / 近期窗口执行健康度与反馈
  - 账户职责边界：这是正式计划的 T+1 执行/回放监控报告，但报告末态不是当前正式账户；当前正式现金、持仓、lots 与席位状态只能读取由 `runtime_data/accounting/account_epoch.json + account_events.jsonl` 确定性派生的 `account_snapshot_last.json`（含 `seats`）。只有 official team current formal 受控执行产生的成功 `fill`，显式写入账本后才成为正式成交；不得把研究/compare 结果、信号、目标仓位、拒单、paper 报告末态、旧 snapshot 或独立 seat ledger 反向当作正式成交/持仓事实。
  - 关键边界：paper report 永久只读，不替代正式晋级证据，也不把 `trade_history` 回写 `runtime_data/accounting/account_events.jsonl`。正式写账的唯一入口是 `formal_daily_execution_service`：在 D+1 读取 `reports/trader_plans/D/trading_plan_final.json` 和 D 日正式账户快照，执行成功的 `fill` 才能进入正式事件账本。`trading_plan_default.json` 若出现在历史目录，只表示已退役物理文件事实，不再是 official 运行时读回能力。交易计划 current formal / workflow-visible / research-only 的文件边界统一看 `docs/architecture/TRADING_PLAN_RUNTIME_ENTRY_MATRIX.md`；所有 paper/replay/compare/per-trader 目录只生成证据，不写官方账本。

- **RL 训练环境**
  - 入口：`zservices/training/rl_training_runtime.py`
  - 适用场景：训练、快速试验、策略归因
  - 关键边界：不直接代表最终真实赚钱结论
  - 固定读法：训练后 `compare_summary` 当前必须显式带上 `evaluation_engine_family=sb3_rollout_env`、`production_reference_engine_family=unified_training_evaluator_real_daily_backtest`；若 `formal_reference_eval.status=not_run`，只能读成“训练尺与正式参考尺尚未桥接完成”，不得把训练 compare score 直接当正式真钱等价分数。
  - Sidecar 契约：当训练 run 已完成 artifact 保存后，研究链会在对应 `run_dir/formal_reference_eval/` 下生成 `formal_reference_eval_request.json` 与 registry override；paired challenger / incumbent 还会各自生成与本 lane registry 一致的 `current_incumbents` 身份快照。两边仍共享同一 selector、25d 窗口与研究账户；快照只用于让计划身份校验对应本 lane，不写正式 registry 或 latest。它们只表示“后续如何用 production_aligned_replay 跑一份 research-only formal reference”，不是已经跑完的正式证据。
  - 分席 selector 身份：当四席 selector 来自不同模型版本时，paired 身份校验必须优先比较冻结计划 snapshot 内该 trader 的 `diagnostics.model_path`；顶层聚合 `stock_selector_version_id` 只作为旧快照缺少分席路径时的兼容回退。不得因其他席位更新聚合版本而误判目标 trader 漂移。recovery attempt 的 challenger 身份始终引用原训练 run manifest，不得按嵌套输出目录反推 manifest。
  - Sidecar 结果：执行器完成或失败后，会在同目录写入 `formal_reference_eval_result.json`，其中带请求摘要、状态、原因、指标摘要和轨迹路径。批次汇总只在该结果与当前请求的 SHA-256 匹配且状态为 `executed` 时读取它；训练 manifest 保持训练完成时的记录，不被后续研究回放覆盖。
  - 批次摘要从同一份配对结果读取双方费后收益和共同窗口。缺少绑定的 policy RAW 配对结果时显示 `comparison=unavailable`。单边历史回放和 current-incumbents 报告继续沿各自入口读取。
  - `policy_raw.<trader>` 仅展示绑定的 policy RAW 结果或该比较的不可用状态。旧正式参考研究 sidecar 及其已登记的恢复结果仍可在 `formal_reference.<trader>` 查看，各自显示候选与现任的评价窗口，并标记 `promotion_input=no`。
  - 中断恢复：恢复 attempt 必须在 `formal_reference_eval/recovery_attempts/<attempt_id>/` 保留自己的 request、result、计划根和轨迹。CLI 可把通过完整性校验的恢复结果显示为 `recovery_readonly`：其 request SHA、trader / artifact、25 个计划文件、candidate / incumbent 同窗资格都必须匹配；当批次因中断未登记该 repeat 时，CLI 仅可按同一 batch trace ID 增加独立 `recovery_repeat` 行。若 manifest / progress 仍为 running、但恢复证据更新时间已更晚，行状态固定显示 `stale_running_recovery_evidence_newer`，不得伪装为正常运行。它只用于诊断和人工复核，绝不写回 canonical sidecar、manifest、registry 或晋级输入。任一项缺失即 fail-closed，不显示恢复收益。
  - 当前默认收口：该 sidecar request 现在固定走 `alignment_mode=formal-current + horizons=[25]`，用于“单一近期公平窗”的 research formal reference；不要再把它读成 `5/20/60` 多窗 bundle。

- **选股弱组修复 / 对照重训**
  - 入口：
    - 编排：`tools/run_stock_selector_quality_repair.py`
    - 训练：`tools/train_stock_selection_lgbm_ranker_ssot_p0.py`
  - 适用场景：
    - 已确认某个特征组更像拖后腿；
    - 想做 one-out / shrink（人话：排除整组或局部特征做对照）；
    - 观察新 selector 是否比当前正式题库更强。
  - 关键边界：
    - 这是"对照重训入口"，不是第二套 selector 主链；
    - 只有 `stock_selection_quality + promotion_evidence` 双证据一起改善，才允许 adopt。
  - 推荐命令（示例：先做 `stock_behavior_daily_frame` one-out）：
    - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/run_stock_selector_quality_repair.py --run-retrain --retrain-exclude-feature-groups stock_behavior_daily_frame --note stock_behavior_one_out"`
  - 固定结果入口（新增，防夜里做多轮后找不到）：
    - 当前编排结论：`runtime_data/stock_selector_quality_repair_last.json`
    - 历史逐轮报告：`runtime_data/stock_selector_quality_repair_history/*.json`
    - 最近 3 次成功 LGBM 对照索引：`runtime_data/stock_selector_quality_repair_recent_success_last.json`
    - 人话：如果你只想快速看"最近成功的是哪三轮、各改了什么、结果文件在哪"，优先打开这个轻量索引，不用手翻整目录。

## 0.6 新人固定入口索引（5 分钟版）

- 当前正式语义：
  - 本节是最小入口地图，用于区分训练成绩、正式赚钱证据、风格差异和解释性报告。
  - 正式业务判断必须先看赚钱证据和晋级证据，训练 episode 只能作为研究解释。
- 固定验收：
  - 能判断这轮训练有没有变强；
  - 能判断当前计划相对基线是否更赚钱；
  - 能判断 4 个 trader 有没有越来越像；
  - 能解释 `opportunistic / trend / stable / explorer` 为什么表现成这样。

- 先看顺序（强推荐）
  - **第 1 看：训练批量结论**
    - 命令：`docker compose exec -T scheduler_iofast sh -lc "python tools/show_rl_training_batch_summary.py --auto-mode formal"`
    - 回答什么：这轮 `quality_gate / evidence_gate / promo / profitability / profitability_after_fee / max_drawdown / turnover_cost_ratio` 怎么样。
    - 人话：先判断"训练成绩单"是否像样，尤其要看手续费后收益和回撤，别只看表面收益。
  - **第 2 看：current-incumbents policy RAW fair25d**
    - 文件：由 `resolve_current_research_fair25d_evidence(...)` 返回的指纹化 research report。
    - 回答什么：当前 4 个 trader 在最新 fair25d 窗口里的自身收益、回撤、换手和有效证据是否足够；`equal_weight` 只在人工显式诊断时作为参照，不是默认主锚点。
    - 人话：这是离"真实赚钱"最近的一层，正式业务结论优先看这里，不要先看训练 episode。
  - **第 3 看：是否允许晋级**
    - 文件：`runtime_data/promotion_evidence_last.json`
    - 回答什么：系统为什么建议晋级、延后、继续观察，缺的是收益证据、样本窗口，还是治理证据。
    - 人话：这层回答"能不能上正式线"，不是回答"训练时开心不开心"。
  - **第 4 看：风格/同质化**
    - 文件：`runtime_data/tmp/rl_training_homogeneity_last.json`
    - 参考治理入口：`docs/architecture/RL_TRAINING_GOVERNANCE.md`
    - 回答什么：不同 trader 的候选前排、动作分布、风险响应是否越来越像。
    - 人话：正式同窗证据中如果大家越练越像，就谈不上风格互补；但 smoke 可能只是在共同 holdout 上跑一条轨迹，必须先按 `insufficient_sample` 读，不能把该结果当模型塌缩或独立赚钱腿证据。
  - **第 5 看：候选风格适配影子证据**
    - 文件：`runtime_data/tmp/style_fit_shadow_report_last.json`
    - 命令：`docker compose exec -T scheduler_iofast sh -lc "python tools/diagnostics/build_style_fit_shadow_report.py"`
    - 回答什么：最新正式选股快照里，前排候选到底有多像对应 trader 应该赚的钱；4 个 trader 的风格差异有没有开始拉开。
    - 人话：这层最适合回答"票是不是分对人了"，避免把所有 trader 都喂成差不多的股票池。
  - **第 6 看：已持仓动作解释影子证据**
    - 文件：`runtime_data/tmp/held_action_score_report_last.json`
    - 命令：`docker compose exec -T scheduler_iofast sh -lc "python tools/diagnostics/build_held_action_score_report.py"`
    - 自动刷新：正式 `trader_plan_export` 成功写出计划文件后会 best-effort 自动刷新一次；手工命令只用于补跑或排查
    - 回答什么：最近正式交易计划里，已持仓票更像继续拿、减仓、退出还是候选加仓；这些判断来自哪些 `held_reasoning_snapshot` 原始证据。
    - 人话：这层最适合回答"老仓该不该继续占座"，但它只解释，不直接下单。
  - **第 7 看：为什么会这样（解释性）**
    - 文件：`runtime_data/tmp/rl_learning_fields_shadow_report_last.json`
    - 命令：`docker compose exec -T scheduler_iofast sh -lc "python tools/write_rl_learning_fields_shadow_report.py"`
    - 回答什么：覆盖了多少 symbol、动作是否塌缩、止损/止盈时是在降风险还是反而加风险、目标仓位是否乱跳。
    - 人话：这层最适合回答"为什么不赚钱"，尤其是 `opportunistic` 这种看起来会动、但可能越动越亏的角色。

- 问题 -> 入口速查
  - **这轮训练是不是比上轮更强？**
    - 先看：`tools/show_rl_training_batch_summary.py`
    - 再看：`traders.<trader>.evaluation_p1`、`evalp1.<trader>`
  - **当前正式计划相对基线是不是更赚钱？**
    - 先看：resolver 以 `evaluation_target_source="formal_current"` 返回的 formal-current downstream fair25d report；不要用 policy RAW 能力报告回答下游兑现问题。
    - 旧 `trading_plan_offline_eval_last/history` 已退役，不得读取。
  - **这轮结果为什么不能晋级？**
    - 先看：`promotion_decision.reason`
    - 再看：`runtime_data/promotion_evidence_last.json`
  - **这个 trader 为什么会学成这样？**
    - 先看：`runtime_data/stock_selection_quality_last.json`
    - 再看：`runtime_data/tmp/style_fit_shadow_report_last.json`
    - `position_sizing_posterior_last.json` 已退出正式 SSOT；如需研究仓位模式，只读取显式隔离 compare 产物，不读取或恢复全局 latest/history。
    - 再看：`runtime_data/tmp/rl_learning_fields_shadow_report_last.json`
    - 最后才看：`action_diagnostics / risk_response_diagnostics / turnover_cost_ratio`
  - **4 个 trader 有没有跑成一个样？**
    - 先看：`runtime_data/tmp/rl_training_homogeneity_last.json`
    - 再看：`docs/architecture/RL_TRAINING_GOVERNANCE.md`
  - **到底是谁在赚钱、谁在吃利润？**
    - 先看：`runtime_data/profit_path_diagnostics_last.json`
    - 若要分清"正式 latest"和"回放 latest"，改看：`runtime_data/profit_path_diagnostics_scene_last/<scene>.json`
    - 再看：`aggregate.upstream_selection_loss / posterior_sizing_loss / team_gate_loss / execution_constraint_loss`
    - 最后再下钻：`team_value_add / buy_path_dilution / seat_capacity_pressure`

- 统一纪律（必须记住）
  - **新人 / AI 默认入口**：若还不知道系统里到底有哪些正式资料、入口分几类、该去哪个目录找，先读 `runtime_data/context_hub/manifest/context_hub_last.json`，再按主题进入对应 `runtime_data/context_hub/<topic>/<topic>_index_last.json`。
  - **正式赚钱结论**：优先看 `offline_eval + promotion_evidence + phase25`，不要拿训练分数直接替代正式赚钱证据。
  - **训练解释性结论**：优先看 `batch_summary + homogeneity + learning_fields_shadow`，不要靠肉眼翻单个 manifest 拼故事。
  - **新增评估/解释入口**：必须把稳定入口补到本文档，否则视为脑裂风险。
  - **统一入口地图**：若新人或 AI 容易混淆三层资产，先跑 `tools/diagnostics/build_evaluation_asset_manifest.py`；它只做索引，不重算任何指标。
  - **赚钱链条诊断**：若你已经知道"最近不够赚钱"，但还分不清是 team、仓位、执行还是 seat 挤占在吃利润，先跑 `tools/diagnostics/build_profit_path_diagnostics.py`；它只汇总正式事实，不重算第二套收益。
  - **RL 职责迁移阶段卡**：已退役，不再生成或作为评估输入；需要判断近期适应性和模型训练方向时，查看 paired policy RAW fair25d、selector quality 与 RL promotion evidence；正式晋级资格只按 `RL_TRAINING_GOVERNANCE.md` 的当前资格决策表判断（合格 recent F25D + 双 seed）；`post_training_oos` 只用于晋级后的监测与回退；需要判断下游损耗时再独立查看 formal fair25d 与 profit-path。
  - **S5 板块内部广度 dry-run**：若你只想用最近 1-2 个交易日观察"板块上涨是不是多数成分股一起涨"，先跑 `tools/diagnostics/build_s5_sector_breadth_ind_dry_run.py --dates <YYYYMMDD,YYYYMMDD> --output runtime_data/tmp/s5_sector_breadth_ind_dry_run_sample.json`；它只读 `ths_member / ths_index / ths_daily / stock_daily`，只输出 research-only 样例，不写正式 latest/history，不接 selector、RL、cap_factor、订单或仓位。人话：这是看板块内部是不是真有合力的小体检，不是新的正式选股因子。
  - **资料总目录**：若后续云端 AI 或人工需要统一收集"训练 / paper / review / 治理 / 账户 / 市场"入口，先跑 `tools/diagnostics/build_context_hub_manifest.py`；它只做统一目录与元数据汇总，不复制正文，也不负责分析。
  - **阅读顺序纪律**：看问题卡片时，先按卡片给出的"先看什么 / 再看什么 / 为什么这样看"走，先确认正式赚钱证据，再看案卷与长期记忆，最后才把训练解释附录当研究线索。

## 0.6B `style_fit` 正式评估口径（固定读板，不再保留专用 compare 总分）

- 当前正式语义：
  - `style_fit` 只回答"票有没有分给更适合的 trader"，不得再保留专用 compare 总分或第二套 selector 裁判。
  - 该读板必须同时确认风格分配有效，并且没有把正式 selector 的真钱成绩带坏。
- 固定验收：
  - `style_fit_source_mode` 在正式 registry 与最新 `style_fit_shadow_report_last.json` 里都为 `supervised`；
  - 4 个 trader 都有可读 `style_fit_bucket / top_candidates[*].style_fit_bucket`；
  - 正式 `selector_money_first_v2` 下，`stock_selection_quality_last.json` 的 `weighted_total_score / weighted_top10_avg_return / breadth / pool_health` 没有明显恶化；
  - 任一前置缺失时，只能记为研究线索，不得申请正式晋级。
  - 人话：这套检查是在回答"票有没有分对 trader、有没有把真钱层带坏"，不是在直接回答"现在就能把它当下单主脑"。

- 关键边界（强约束）
  - 不再保留 `style_fit` 专用 compare 总分服务；
  - 不得为 `style_fit` 再新建第二套 selector 评分口径；
  - 不得把缺失、非监督式或来源冲突的 `style_fit_shadow_report_last.json` 伪装成监督式正式证据；
  - 不得再把任何交易计划层专项复核入口当作第一证据链。

- 固定读取入口
  - 来源校验：`runtime_data/stock_selector_registry__global.json`
  - 风格证据：`runtime_data/tmp/style_fit_shadow_report_last.json`
  - 正式真钱辅助：`runtime_data/stock_selection_quality_last.json`

- 固定阅读顺序
  - 第 1 看：`runtime_data/stock_selector_registry__global.json.current.metadata.style_fit_source_mode`
  - 第 2 看：`runtime_data/tmp/style_fit_shadow_report_last.json.style_fit_source_mode`
  - 第 3 看：`runtime_data/tmp/style_fit_shadow_report_last.json.per_trader[*].style_fit_bucket`
  - 第 4 看：`runtime_data/tmp/style_fit_shadow_report_last.json.per_trader[*].top_candidates[*].style_fit_bucket`
  - 第 5 看：`runtime_data/stock_selection_quality_last.json.acceptance_summary.final_score_layer.by_trader[*].weighted_total_score`
  - 第 6 看：`runtime_data/stock_selection_quality_last.json.acceptance_summary.weighted_money_layer.by_trader[*].weighted_top10_avg_return`
  - 第 7 看：`runtime_data/stock_selection_quality_last.json.acceptance_summary.weighted_money_layer.by_trader[*].breadth_layer / pool_health_layer`

- 当前判定纪律
  - 只要 `style_fit_source_mode` 不是 `supervised`，或 registry / report / artifact 三者来源不一致，就算某次研究对比看起来赚钱，也不得进入正式生产；
  - 只有当"来源正确（supervised）+ 风格匹配成立 + 正式 money-first 辅助读板不恶化"同时满足，才允许申请 `apply_candidate`；
  - 人话：先确认是监督学习版、票也分对人了、真钱层也没变差，才有资格谈晋级。
  - 当前额外边界：即使上述条件满足，`style_fit` 也仍先按影子证据治理，不直接替代 LGBM 收益预测主分。
  - 若要诊断生产冠军、研究挑战者和关闭 style-fit 三臂，只使用 `tools/replay_weekly_stock_selection_history.py` 的 `--alignment-mode research-compare`、四个正式 trader 和三份隔离 snapshot 根；实验臂统一为 `production_current / research_challenger / off`，不再把模型版本号写进角色名称。三臂 selector 都取 registry 当前 4-trader mixed 快照；selector manifest 可不传，传入时只作为与 registry current 严格一致的证明。`production_current` 必须显式传当前生产 style-fit manifest，`research_challenger` 必须显式传隔离研究 style-fit manifest，`off` 只将同一 selector 配置的 style-fit 权重置为 0。冻结 selector manifest 消费 `market_env_*` 但缺历史绑定时，必须通过 `--selector-market-env-model-version-ids-json` 逐席补齐训练时版本；入口会把该绑定与 LGBM/style-fit 四席模型及权重一起写入请求身份和指纹，禁止静默读取当前 MarketEnv active，也禁止覆盖正式 `runtime_data/stock_selection_history`。
  - 历史研究挑战者的旧评估入口必须先用同一 selector manifest、显式 `training_as_of_date` 和隔离 model/artifact 目录重训；评估从训练日后的首个交易日开始。若不足 25 个成熟交易日，只能作为同窗诊断，不得称为 fair25d 或 OOS 晋级证据。当前首次晋级不再使用该历史 OOS-only 口径，统一按 `RL_TRAINING_GOVERNANCE.md` 的合格 `recent_fair25d` + 双 seed；`post_training_oos` 仅用于晋级后监测和回退。

## 0.7 统一评价主链 vs 解释性资产 vs 认知层（必须区分）

- 当前正式语义：
  - 正式业务评估、训练/研究解释数据、复盘长期记忆是三类不同资产。
  - 训练里的好看数字、正式赚钱证据、长期复盘提醒不能混用；否则会把研究表现误判成真钱可靠性。
- 固定验收：
  - 对任何一份报告或 JSON，先判断它是在回答"更赚钱吗""为什么会这样"，还是"最近重复错什么"。

- 第 1 层：统一评价主链（正式业务结论）
  - 作用：
    - 回答"当前计划/策略相对基线是否更赚钱、是否值得晋级、治理是否建议继续投入"
  - 代表入口：
    - formal-current downstream fair25d resolver 返回的 fingerprinted research report；需要判断模型自身能力时另读 current-incumbents policy RAW fair25d
    - `runtime_data/promotion_evidence_last.json`
    - `runtime_data/weekly_governance_review_last.json`
    - `runtime_data/governance/walk_forward_governance_report_last.json`
  - 强约束：
    - 正式赚钱结论优先只认这层
    - 对应 fair25d 必须同时覆盖 `stable + trend + opportunistic + explorer`，并通过同源计划、当前冠军指纹、25d、equal-seat 和 20 万连续账户契约校验；`policy_raw_seat_local` 用于模型能力，`formal_current` 用于下游兑现，二者不互替；不通过时只报告证据不足。
    - UI / AI 禁止拿训练期 episode 指标替代这层

- 第 2 层：训练 / 研究解释资产（帮助开发调参，不直接给正式结论）
  - 作用：
    - 回答"为什么这个 trader 练成这样""4 个 trader 有没有越来越像""参数/特征/动作有没有塌缩"
  - 代表入口：
    - `tools/show_rl_training_batch_summary.py`
    - `runtime_data/tmp/rl_training_homogeneity_last.json`
    - `runtime_data/tmp/rl_learning_fields_shadow_report_last.json`
    - `runtime_data/score_return_calibration_last.json`（历史遗留示例；已退役，不得作为当前输入）
    - `runtime_data/stock_selection_quality_last.json`
    - `runtime_data/paper_trading_last.json`
    - `runtime_data/paper_trading_feedback_last.json`
    - `runtime_data/profit_path_diagnostics_last.json`
  - 当前定位：
    - 它们是"研究/解释资产"，不是"正式赚钱结论"
    - 可以帮助人和 AI 做开发判断，但不能直接替代 `offline_eval / promotion_evidence`

- 第 2.6 层：赚钱链条诊断层（只读）
  - 作用：
    - 回答"team 有没有真增益""哪一层在吃掉利润""seat 是否把 trader 的机会挤没了"
  - 代表入口：
    - `runtime_data/profit_path_diagnostics_last.json`
    - `runtime_data/profit_path_diagnostics_scene_last/official_offline_eval_latest.json`
    - `runtime_data/profit_path_diagnostics_scene_last/production_aligned_replay.json`
    - `runtime_data/profit_path_diagnostics_history/*.json`
    - `tools/diagnostics/build_profit_path_diagnostics.py`
    - Web 页面：`诊断 -> 赚钱诊断`
  - 当前边界：
    - 只复用正式 `offline_eval / promotion_evidence / trader_plans / production_aligned_replay`
    - 手工指定场景文件、回放场景或非正式输入目录时，须用 `--output-root` 指定独立目录，例如 `runtime_data/tmp/profit_path_research`。
    - 兼容 latest `runtime_data/profit_path_diagnostics_last.json` 继续保留，但正式展示应优先按场景读取，避免正式/回放互相覆盖
    - `equal_weight_committee` 当前若未生成研究对照器，必须显式显示缺失，不得伪造
    - 成交归因需要绑定同一份计划、执行日和执行输入。仅同日同标的的 `paper_trading_last` 记录不参与计划成交归因。计划侧保留 `missing_execution_fact`，正式 F 的逐日成交与拒单沿 `tools/diagnostics/audit_formal_daily_execution.py` 核对。
    - 有订单的 V2 执行槽先用账户账本复核计划日快照的席位现金和买入批次。输入有差异时审计结果为 `unverifiable`。正式回执保存拒单总数。审计匹配后，逐笔拒因在 `replayed_rejections` 中展示，来源为同一冻结输入的撮合复算。
    - 当前正式已落地四层只读总结：`aggregate.upstream_selection_loss / posterior_sizing_loss / team_gate_loss / execution_constraint_loss`，以及 `results.loss_layer_summary`
    - 这层用于回答"下一步该改哪里"，不自动改正式交易行为
    - 页面阅读纪律：先看 `generated_at`（文件什么时候生成），再看 `window_end`（它评估的是哪天为止的业务窗口）；两者不同不代表 UI 读错文件

- 第 2.5 层：选股质量证据层（ICIR）
  - 作用：
    - 回答"候选股排序本身有没有真实信息含量""当前问题更像上游选股弱，还是下游执行弱"
    - real-lane 的候选历史与冻结 TopK 后验统一使用测量日同日 `adj_factor` 调整后的 OHLC；因子日快照或标的因子缺失时排除样本，不使用前值或 raw 价格兜底。weekly/regime 只聚合显式新复权身份且覆盖完整的快照，旧 real/replay 质量证据仅作历史审计。
    - LGBM 训练/serving 双视图修复必须作为一个显式 recipe-delta candidate 运行同源四折 OOS。运行前先检查 `adj_factor` 对所有 warmup/train/val/test/label-maturity 交易日的 exact coverage；任一整日或单票缺口都先返回 `data_not_ready`，不得通过删日、缩短既定折叠、前填或 raw fallback 绕过。OOS receipt 必须同时列出 candidate/incumbent 的 `price_adjustment_semantics`、feature/label 身份和输入 fingerprint，缺字段即不可部署。
  - 代表入口：
    - `runtime_data/stock_selection_quality_last.json`
    - `runtime_data/stock_selection_quality_history/*.json`
    - `runtime_data/stock_selection_quality_weekly_rollup_last.json`
    - `runtime_data/stock_selection_quality_weekly_rollup_history/*.json`
    - `runtime_data/stock_selection_quality_regime_slice_last.json`
    - `runtime_data/stock_selection_quality_regime_slice_history/*.json`
    - `runtime_data/stock_selection_factor_governance_last.json`
    - `runtime_data/stock_selection_factor_governance_history/*.json`
    - `runtime_data/stock_selector_quality_repair_last.json`
    - `runtime_data/stock_selector_quality_repair_history/*.json`
    - `tools/build_stock_selection_quality_snapshot.py`
    - `tools/run_stock_selector_quality_repair.py`
    - `tools/build_stock_selection_quality_weekly_rollup.py`
    - `tools/build_stock_selection_quality_regime_slice.py`
    - `tools/build_stock_selection_factor_governance.py`
    - `tools/show_stock_selection_quality_summary.py`
    - Web 页面：`ICIR选股质量`
  - 当前正式命令：
    - live 快照（最快）：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/build_stock_selection_quality_snapshot.py --source stock_selection_history_live"`
    - 冻结 fair25d 当前 selector 的 TopK 后验（只读、不会刷新 latest）：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/build_stock_selection_quality_snapshot.py --source frozen_selector_snapshot --frozen-selector-snapshot-root <fair25d冻结selector目录> --history-only --recent-mature-signal-days 20 --short-mature-signal-days 0"`
    - 训练域全特征快照（更完整）：
      - 按训练 manifest 的窗口截止日[检查快盘](trad_data_snapshot_runner.md)，只有覆盖不足时才按该日刷新。
      - 再生成：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/build_stock_selection_quality_snapshot.py --source training_manifest"`
    - 选股修复诊断（推荐先跑只读）：
      - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/run_stock_selector_quality_repair.py"`
      - 若需要补训练域诊断：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/run_stock_selector_quality_repair.py --refresh-training-manifest-snapshot"`
      - 若需要做 `per-trader feature_scope_by_trader` 正式对照（人话：只改一个 trader 的股票题目，其他 trader 强制回 shared baseline）：
        - `FScope-S`：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/run_stock_selector_quality_repair.py --run-retrain --retrain-paired-control-run-id pair_demo_fscope_s --retrain-feature-scope-experiment fscope_s"`
        - `FScope-T`：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/run_stock_selector_quality_repair.py --run-retrain --retrain-paired-control-run-id pair_demo_fscope_t --retrain-feature-scope-experiment fscope_t"`
        - `FScope-O`：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/run_stock_selector_quality_repair.py --run-retrain --retrain-paired-control-run-id pair_demo_fscope_o --retrain-feature-scope-experiment fscope_o"`
        - `FScope-E`：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/run_stock_selector_quality_repair.py --run-retrain --retrain-paired-control-run-id pair_demo_fscope_e --retrain-feature-scope-experiment fscope_e"`
        - 说明：这 4 个预设已经把"改哪个 trader、为什么改、希望改善什么、最怕什么副作用"写进统一外壳，后续不要再手工反复拼 JSON。FScope 预设的 `scope_delta_base=formal_current` 表示候选必须保留当期正式 trader scope 的既有排除项，再追加本实验排除项；缺少该标识或实际特征差集不符合实验声明的旧产物只能作为历史诊断，不可作 adopt 或 RL 训练方向证据。
      - 若需要做共享基线"老师信号"公平配对实验（人话：先查标签/中性化/时间衰减是不是教偏了）：
        - `L1 raw_return_v1`：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/run_stock_selector_quality_repair.py --run-retrain --retrain-paired-control-run-id pair_demo_label_l1 --retrain-shared-label-domain-experiment l1_raw_return_all"`
        - `L2 关闭行业中性化`：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/run_stock_selector_quality_repair.py --run-retrain --retrain-paired-control-run-id pair_demo_label_l2 --retrain-shared-label-domain-experiment l2_industry_neutral_off_all"`
        - `L3 半衰期 42 天`：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/run_stock_selector_quality_repair.py --run-retrain --retrain-paired-control-run-id pair_demo_label_l3 --retrain-shared-label-domain-experiment l3_time_decay_half_life_42"`
        - `L4 raw_return_v1 + 关闭行业中性化`：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/run_stock_selector_quality_repair.py --run-retrain --retrain-paired-control-run-id pair_demo_label_l4 --retrain-shared-label-domain-experiment l4_raw_return_plus_no_industry_neutral"`
      - 自 `2026-04-14 18:00` 起，`L1~L4` 跑完新增重点读法：
        - `manifest::label_distribution_by_trader`
          - 看 `p01 / p50 / p99 / positive_rate / extreme_tail_share_p01_p99`
          - 人话：看这轮老师标签是不是特别躁、是不是被少数极端样本带偏
        - `manifest::market_state_slice_diagnostics_by_trader`
          - 先看 `val -> 20d / 60d -> by_market_env_probability_top1`
          - 再看 `val -> 20d / 60d -> by_market_env_probability_confidence_bucket`
          - 人话：看排序改善是不是只集中在某个方向/波动两轴组合、两轴组合置信桶或五标签 Top1 兼容摘要里，避免把旧标签市场当正式切片。
        - `stock_selector_quality_repair_last.json::retrain_result`
          - 也会透传上述两类字段，方便直接在 repair 总表里比对同批实验
    - 周度汇总：`docker compose exec -T app sh -lc "cd /app && python tools/build_stock_selection_quality_weekly_rollup.py"`
    - 因子治理只读层：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/build_stock_selection_factor_governance.py"`
    - 查看 latest：`docker compose exec -T app sh -lc "cd /app && python tools/show_stock_selection_quality_summary.py"`
  - 当前正式指标：
    - `Rank IC / IC IR`
    - `decile spread`
    - `TopK avg_return / q10_return / max_loss / positive_rate`
    - `TopK avg_max_drawdown / worst_max_drawdown`（人话：持有窗口里平均最大回撤 / 最差最大回撤；低权重辅助项，越小越好）
    - `feature_group_ic`
    - `ic_decay_summary`
  - 什么时候应主动使用：
    - 新增/替换 `LGBM` 因子、标签、持有期后
    - 怀疑 `RL` 退化，但还分不清"上游候选池弱"还是"下游执行弱"时
    - 做因子保留/删除/候选晋级判断时
    - 需要判断"什么盘面里排序更灵"时（配合 `stock_selection_quality_regime_slice_last.json`）
  - 推荐起步顺序：
    - 先跑 `stock_selection_history_live`（人话：先看最近正式 selector 实际选出的 TopK 后验）
    - 若需要更完整解释，再跑 `training_manifest`（人话：再看训练域里哪组特征更有解释力）
    - 若要继续做特征组治理，再看 `factor_governance`
  - 当前挂接位置：
    - `LGBM manifest.metadata.ic_ir_summary`
    - `RL manifest.metadata.upstream_candidate_quality_summary`
    - `promotion_evidence_last.json::stock_selection_quality_reference`
  - 当前补充读法：
    - `stock_selection_quality_weekly_rollup_last.json` 用来回答"最近几周真实周度 vs 回放周度的 ICIR 有没有一起漂移"
      - 若怀疑周度汇总 DataFrame 契约异常，可再看 `summary.pandera_readonly_alerts_path` 指向的 `runtime_data/tmp/pandera_readonly_alerts.jsonl`；人话：这里会统一记 Pandera 只读告警，不会新开第二套 latest/history。
    - `stock_selection_quality_regime_slice_last.json` 用来回答"什么市场环境下 ICIR 更灵 / 更弱"
      - 若怀疑 DataFrame 契约脏数据，可再看 `summary.pandera_readonly_alerts_path` 指向的 `runtime_data/tmp/pandera_readonly_alerts.jsonl`；人话：这里会统一记 Pandera 只读告警，不会新开第二套 latest/history。
    - `stock_selection_factor_governance_last.json` 用来回答"哪些特征组近期更值得继续保留观察"
    - `stock_selector_quality_repair_last.json` 用来回答"现在是否该人工介入修 selector、下一步是补诊断 / 重训 / adopt 哪一步"
    - `--history-only` 生成的质量快照只供单次诊断与追溯，必须写入 `metadata.derived_readout_eligible=false`；周度汇总、市场环境切片和因子治理读板必须忽略该类快照，不能因一次诊断改变正式 latest 的长期读数。
  - 当前边界：
    - 它是训练解释证据层，不替代 `offline_eval / promotion_evidence`
    - 它不会自动晋级、自动停用因子、自动改交易行为
    - 因子治理只读层只给研究和开发线索，不是自动删组或自动切正式特征的裁决器
    - `stock_selector_quality_repair_last.json` 默认是编排报告（人话：把现有证据串起来告诉你"该不该人工介入"），不是第二套正式裁决器
    - 当前 horizon 固定为 `5d / 10d / 20d / 60d`
    - latest 若来自 `stock_selection_history_live`，最近一版可能暂时缺少部分席位或 horizon；这通常表示当前 selector 版本的未来收益窗口还没走满，不表示该席位或 horizon 被废弃。人话：先看成熟窗口，再判断是不是能力缺失。
    - 周度汇总必须区分 `real_weekly` 与 `replay_weekly`，不能混成一个总分
    - `stock_selection_history_live` 只回答“当前正式 selector 实际选出的 TopK 后来如何”；它严格筛选 current selector 版本并核对逐席 label。`candidate_history` 保存的是 CandidateGeneration 策略分，不是 LGBM selector 分数，禁止再用来评价 selector 排名。
    - 固定配方周训刚切换后，`stock_selection_history_live` 可能尚未积累四席同版本成熟样本；这时只能明确显示证据不足，禁止跨席使用不同窗口横向排名。固定配方的裸时效刷新不允许自动更新；只有周训自动生成的同窗四折 OOS receipt 才能证明新 selector 可晋级。
    - 若正式 current selector 尚未积累同版本 live history，可显式读取与 fair25d 同源的冻结 selector 快照，生成 `frozen_selector_snapshot` 的 history-only 后验。它必须核验每个快照的 selector 与逐席 label 血缘均和 current manifest 一致，并留存快照根、文件数、SHA256 指纹、日期范围和成熟日数；只回答冻结 selector 的历史排序后验，不得把该周期解释为交易持有风格，也不得刷新 quality latest、周度汇总、因子治理或晋级输入。传入 `--trader-types` 时结果只能包含指定席位，避免诊断批次混入无关席位。旧快照若没有完整排序，`Rank IC/IR`、分位 spread、特征组 IC 与相对候选池超额必须显式不可用；自 `2026-08-30` 起新快照可读取 `ranked_symbols/ranked_scores` 完整排序，质量服务仅在该字段逐日齐备时计算这些指标。未成熟 horizon 直接缺席，不得显示为 0 收益。
    - `training_manifest` 来源更适合回答"训练域哪组特征更有解释力"。固定 validation 是版本回归基线；近期成熟后验以最近 20 个成熟信号日为主窗，并在同一快照嵌入最近 12 个成熟信号日短窗预警；二者不得混成一个收益结论。
    - 选股质量主读法分三层：全候选池 IC/IR 只用于发现整体排序反向；可交易候选池上的 IC/IR 是主要排序健康指标；Top10% 与 TopK 的收益、胜率、回撤、相对候选池超额和换手才回答候选是否具有可交易价值。TopK 样本过小，不得单独计算或解释 IC/IR。
    - `stock_selection_history_live` 仍没有特征矩阵，因此 `feature_group_ic` 为空是正常边界；若新快照含完整排序，可读取 `Rank IC/IR`、分位 spread 与候选池超额，否则应改看同窗 OOS 或 `training_manifest` 来源。

- 第 3 层：认知层复盘资产（帮助长期积累与复盘）
  - 作用：
    - 回答"这次发生了什么""最近重复错什么""哪类经验只是候选、哪类经验更值得长期提醒"
  - 代表入口：
    - `runtime_data/review/review_case_pack_last.json`
    - `runtime_data/review/review_memory_last.json`
    - `runtime_data/review/strategy_quality_last.json`
  - 当前定位：
    - 这层是"复盘与长期记忆"，不是"重新做一套评估器"
    - 正式上游固定只允许来自统一案卷与现有 SSOT
    - 旧 `runtime_data/review/cloud_review_last.json` 及 history 仅作历史追溯，不是当前入口或默认读序

- 三层之间的关系（固定，不要脑裂）
  - 正式主链：
    - `plan / eval / evidence / paper_feedback / governance facts -> review_case_pack -> review_memory / strategy_quality`
  - 训练解释层：
    - 可以补"为什么会这样"的研究线索
    - 但默认不直接进入正式长期记忆，除非后续通过统一案卷口径收口
  - 云端只读归因：
    - 只能基于本地正式事实与认知资产做只读总结
    - 不能反向改写正式结论
  - RL 职责迁移阶段新增纪律：
    - 若问题同时涉及 `stock_selection_quality / posterior / Team Gate / RL`，默认先按"上游选股 -> 中游可信度与仓位 -> 团队调权 -> RL 局部动作"顺序看
    - 人话：先分层找根因，再看 RL，不要一上来就把所有问题都归到 RL
    - 若需要确认"字段名应该叫什么、谁来读、能不能回给 RL"，优先回看：
      - `docs/architecture/RL_MAINLINE_GUIDE.md` 的 `RL 职责迁移当前唯一读法`
      - `docs/architecture/PROJECT_CONTRACTS.md` 的 `RL 职责收口后的跨模块交互契约`
    - 若需要确认"这条链改完后先跑什么验收"，优先回看：
      - `docs/architecture/RL_MAINLINE_GUIDE.md` 的 `后续开发入口与停止条件`

- 当前不是无意义重复的部分（应保留）
  - `offline_eval` vs `promotion_evidence`
    - 前者回答"赚不赚钱"
    - 后者回答"能不能晋级/放行"
  - `review_memory / strategy_quality`
    - 不是重新评估赚钱能力
    - 而是回答"最近重复错什么、该先修什么"
  - `rl_training_homogeneity` / `learning_fields_shadow_report`
    - 不是正式业务评估
    - 而是训练解释资产，帮助开发调参和风格分化分析
  - `stock_selection_quality / position_sizing_posterior / profit_path_diagnostics`
    - 不是替 RL 找借口
    - 而是帮助判断"问题到底在上游票池、中游证据治理、团队调权，还是 RL 局部动作"

- 当前值得后续收口的部分（高价值，但不要乱并）
  - 训练解释资产目前偏散：
    - 有的在 `runtime_data/tmp/*`
    - 有的是 CLI 摘要
    - 有的是单独 JSON
  - 推荐后续只做"统一索引"，不做"强行合并成一个大 JSON"
    - 推荐方向：
      - 固定一份 `evaluation_asset_manifest`（人话：统一评价/解释资产地图）
      - 只负责告诉人和 AI：
        - 正式赚钱结论看哪几份
        - 训练解释看哪几份
        - 长期记忆看哪几份
      - 不负责重算任何指标
      - 若要把 training / paper / governance / accounting / market 也集中到一个大目录，固定走 `context_hub`
        - 主入口：`runtime_data/context_hub/manifest/context_hub_last.json`
        - 子入口：`runtime_data/context_hub/<topic>/<topic>_index_last.json`
        - 固定规则：
          - 只登记路径、主题、时间、标签、阅读优先级
          - 不复制正式正文
          - 不新增第二套评估 / 复盘 / 晋级结论
          - 不在本地目录层输出优化建议或调参结论
        - 当前推荐至少覆盖这些主题：
          - `evaluation`：正式离线评估、晋级证据
          - `governance`：周度治理、周度证据推进
          - `policy`：调参、权重策略、仓位模式策略
          - `review`：复盘案卷、长期记忆
          - `training`：训练历史、冠军登记、同质化、学习影子
          - `paper`：纸面交易事实与反馈
          - `selector`：选股注册表、自动晋升、候选生成
          - `accounting`：账户、席位、预算、暴露
          - `market`：盘面环境、简报、日级事实
          - `data_quality`：预检、覆盖率、执行门禁、一致性校验

- 明确不建议的收口方式
  - 把 `offline_eval / promotion_evidence / review_memory / rl_training_homogeneity` 强行揉成一个"大而全报告"
  - 让 `review_memory` 自己重新解释训练同质化
  - 让训练解释工具自己输出"正式可晋级"结论
  - 人话：
    - 可以统一入口
    - 不能统一成一锅

## 1. 选股：旧周对比产物已归档

- 历史 `runtime_data/stock_selection_moe_weekly_compare*.json` 若仍存在，只作只读归档，不再作为任何正式入口、门禁或晋级证据。
- 历史 `runtime_data/moe_training_history.json`、`runtime_data/stock_selection_moe_weekly_compare_last.json`、`runtime_data/stock_selection_moe_weekly_compare_history/`、`runtime_data/stock_selection_moe_shadow_history/` 只作旧证据归档，不得重新接回 current 读板；没有消费者、测试锚点或当前复现价值，且长期有效结论已迁入正式契约后，可按保留期清理。
- 当前正式口径：
  - 正式主线为 `LGBM ranker`；周度候选配方使用按 trader 标签成熟日对齐的最近 `6m` 学习窗，并以最近 4 个周度预序 OOS 与当前 registry incumbent 对比后才允许逐席晋级。最终部署模型以完整 6m 成熟样本重训。`18m LGBM` 仅指现任 incumbent 的历史训练配方，不得误读为当前周训默认。
  - 正式 `6m/1m/1m` 训练额外读取前置 `80` 个交易日计算滚动特征；这些 warmup 日不进入 train / val / test 标签。旧 `18m` manifest 仅可读，不得重新训练或重建其 OOS 控制组。正式细则以 `docs/architecture/STOCK_SELECTION_TRAINING_GOVERNANCE.md` 和 `docs/architecture/PROJECT_CONTRACTS.md` 为准。
  - 手工训练与 Optuna 研究入口也复用同一配方校验；传入旧 `18m/4m/4m/84d` 会在构建标签前拒绝，避免研究脚本重新引入已经退役的标签窗口。
  - 正式训练/正式 selector 的当前版本都以 `runtime_data/stock_selector_registry__global.json::current` 为准，当前已 adopt 最新 4 trader manifest
  - 不再保留 `SL vs LGBM` 自动 compare 脚本、自动调度入口或同名研究服务

## 2. 交易计划：离线评估（Offline Eval）与治理报告

- 稳定入口：
  - current fair25d 解析：`resolve_current_research_fair25d_evidence(...)`；底层计算复用 `zservices/trading/trading_plan_offline_evaluation_service.py`，但不得直接把结果写入旧 global latest/history。
  - 成本敏感性与流动性诊断（facts-only、stdout JSON）：`tools/diagnostics/trading_plan_cost_sensitivity.py`
  - 周治理聚合：`tools/diagnostics/weekly_governance_review.py`
  - Walk-forward 摘要：`tools/diagnostics/walk_forward_governance_report.py`
- 产物（示例；以服务内常量/README 为准）：
  - current-incumbents policy RAW 或 formal-current downstream fair25d：由 resolver 按显式 `evaluation_target_source` 选中的 `runtime_data/production_aligned_replay_history__<runtime_channel>/offline_eval_reports/*.json`
  - `runtime_data/governance/walk_forward_governance_report_last.json`（+ history）
- 口径边界：
  - 可复现入口：`docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/trading_plan_cost_sensitivity.py --window-end <YYYY-MM-DD>"`。该命令只读 `--plan-root` 指定的 canonical 计划根、交易日历与日线行情；`default` 读取日期目录下的 `trading_plan_final.json`，其他席位读取对应的 `trading_plan_<trader>.json`，不得把缺少 final 文件的研究席位误报为无订单。结果只写 stdout，调用方需要留档时自行重定向到隔离位置，不得写入正式 `runtime_data` latest/history。
  - 成本敏感性与流动性诊断固定复用正式 offline evaluator，调用时必须为 `write=False`、`pandera_enabled=False`，且不请求 trajectory 输出；因此不写 `trading_plan_offline_eval_last.json`、offline_eval history 或 Pandera 告警文件。它只在 stdout 输出当前假设（2 bps）、保守压力（5 bps）与数据不足压力（10 bps）的可比结果，以及计划订单相对 T+1 日线成交量/成交额的覆盖与分层事实。顶层 `status=ok` 只适用于所有请求席位、窗口和情景均有成功且有限的收益/回撤指标；部分可用为 `partial`，全无可用结果为 `unavailable`，原始失败原因保留在既有 `cost_scenarios.offline_eval.results.metrics`。只有全部情景通过且至少两种不同滑点值时，结论才允许声明滑点敏感度已由数据支持；流动性事实仍独立保留，不升级为交易或晋级门禁。
  - 该诊断不是成交校准：日线 OHLCV 只能说明订单相对日线流动性的量级，不能证明真实成交偏差、盘口深度或冲击成本；5/10 bps 是压力情景，不得作为已校准滑点接入正式 offline_eval。
  - 省略 `--window-end` 时，诊断用现有计划窗口读口一次确定最新交易日，写入 `inputs.window_end`。流动性统计和所有滑点情景共用这个截止日。情景报告的 `window_end` 缺失或不一致时，该情景退出可比范围，原报告仍可查阅。
  - 各滑点情景读取同一批计划的目标信号，由普通离线评估按目标仓位重新模拟撮合。滑点会改变成交价，现金约束也可能改变成交数量和拒单结果。前一项的流动性统计读取计划生成时的订单。评估纯费用影响时，固定账本成交并使用对应日终净值做反事实。
  - 离线执行诊断的滑点成本按逐笔模拟成交的每股滑点与数量汇总。成交记录或任一成交的滑点与数量无有效值时，汇总为 null。明确的零滑点或完整的零成交记录可汇总为零。
  - 显式指定 `--window-end` 时，流动性统计只读截止日及此前的计划，仍使用各计划对应的 T+1 行情。压力回放按 `--horizons` 取评估窗口，可能包含开盘后补出的计划，只能用于反事实诊断。正式 F/A 前瞻比较以绑定账本回执和开盘前可用的计划为准。
  - `zcore.execution.realistic_slippage_model.VolumeBasedSlippageModel` 是遗留名称的可选 PaperTrading 订单名义金额平方根压力模型：实现不读取 `market_data` 的成交量或成交额，不能称为成交量/流动性滑点模型，也不是当前正式 offline_eval 的成本实现。不得用它的名称或参数宣称已完成成交量校准。
  - "off vs shadow/apply"的对照应从 SSOT 报告读取，而不是手工截图/口头结论
  - team gate 的 diagnostics：resolved current formal team plan 的 `diagnostics.team_gate`（current 只读 `trading_plan_final.json`；历史目录若仍看到 `default`，只表示已退役历史物理文件事实，不是可恢复入口）
  - current-incumbents policy RAW 模型能力的近期适应性诊断只认同源 policy RAW fair25d report 的 `total_return / sharpe_ratio / max_drawdown / volatility / trade_count / win_rate / profit_factor`，再配合 `execution_diagnostics.cost.turnover` 读代价；正式冠军首次晋级只认通过 freshness、完整身份和双 seed 的 `recent_fair25d` paired policy RAW；`post_training_oos` 只用于晋级后的监测与回退；formal-current downstream fair25d 只用于下游兑现归因。缺值允许透传为 `None`，禁止在证据/UI 层自己再算一份。
  - 同 universe `equal_weight` 默认不再自动生成；需要诊断时必须人工显式启用，产物中的 `baselines.equal_weight.diagnostic_only=true` 不得读成资金权重主证据。所有显式等权基线只能按每日计划信号的当日可见股票集合构造目标，禁止使用整个窗口的股票 union。对 `formal-current` / `policy_raw_seat_local` 的 named-seat order replay，还必须复用 candidate 的 `evaluation_initial_capital`（当前四席为每席 5 万）、显式使用 `target_gross_exposure=0.9`，并从窗口前一交易日产生首个 T+1 指令；cash baseline 仍使用调用方的团队本金。席位本金、90% 暴露或 preroll 任一缺失时必须 fail-closed，不能回退到 20 万。
  - 自 `2026-03-21` 起，若统一评估主链已提供 `profitability_after_fee / turnover_cost_ratio / profitable_month_ratio_20d` 等补充指标，可以作为"更贴真钱的人话读板"参考；但它们仍是对 `offline_eval + promotion_evidence + phase25` 的补强，不替代正式放行结论。
  - 自 `2026-11-03` 起，RL 模型冠军首次晋级比较读取通过冻结 freshness、完整身份和双 seed 的 paired policy RAW `recent_fair25d` `profitability_after_fee`；训练后 `post_training_oos` 只作晋级后监测与回退。更早的 OOS-only 规则属于历史口径。rolling20 已整体退役，不再生产、展示或参与 Optuna、门禁、双种子和晋级；formal/downstream 只作独立执行归因。
  - 自 `2026-05-28` 起，训练 compare/model gate 的正式辅助窗口口径改为"邻域聚合窗口（approx / band windows）"：
    - `band_5d = 4-6d`
    - `band_10d = 8-12d`
    - `band_20d = 18-22d`
    - `band_60d = 55-65d`
    - 人话：不是机械盯死 `5/10/20/60` 单点，而是看目标持有节奏附近一小段窗口的平均表现，更贴近真实交易不会刚好卡在某一天卖出。
    - 当前默认落点：
      - compare summary：`approx_window_profitability_after_fee_20d`
      - model gate 主/辅/三层窗口：`band_5d / band_10d / band_20d / band_60d`
    - 当前底层事实仍保留原始单点窗口：
      - `window_5d / window_10d / window_20d / window_60d`
      - 以及 band 计算所需的成员窗口，如 `window_4d / 6d`、`window_18d / 19d / 21d / 22d`
      - 这些字段继续保留为诊断事实，不再直接冒充正式 RL model gate 的现行辅助窗口口径。
  - `fixed_window_profitability_after_fee_20d` 已退出现行写链，只保留为旧产物兼容痕迹：
    - 语义：旧版"固定 20 日窗口收益"代理值；
    - 历史 manifest / history / replay 里可能仍能看到，但当前 compare / promotion / UI 主链不再新写出；
    - 当前 RL 近期适应性诊断与摘要可读取 paired policy RAW fair25d；正式 RL 首次冠军比较与晋级摘要必须读取合格 `recent_fair25d`；训练后 `post_training_oos` 只用于晋级后监测与回退：
      - `profitability_after_fee`
      - `max_drawdown`
      - `risk_adjusted_return`
    - 它不再承担 RL model gate 主收益、现行辅助窗口说明、`model_gate_metric_breakdown` 默认解释层、RL 训练总览读板或 compare summary 输出职责。
  - `avg_monthly_return_20d` 已退役：
    - 不再作为训练 compare/model gate 或 UI 摘要的现行字段名；
    - 如需表达 `offline_eval` 历史 20 交易日窗口均值，应使用更明确的人话名，避免与 RL 模型主收益混淆。
  - 自 `2026-03-21` 起，训练后统一读板还会补充 P1 facts-only 结论：
    - `baseline_delta`（相对业务基线 / incumbent 的差值）
    - `multi_window_consistency`（多窗口稳定性）
    - `cross_seed_consistency`（跨 seed 稳定性）
  - 当前首个落点：
    - `tools/run_rl_manual_compat_training.py` 产出的 `traders.<trader>.evaluation_p1`
    - 同一份 `traders.<trader>` 摘要里，正式主裁决默认读 `model_gate_*`；新产物不再继续生成 `release_gate_* / legacy_compare_*`，当前训练摘要也不再回灌 `legacy_release_gate`。若需核对旧历史 compare 字段，应通过历史回放/诊断工具按需读取，避免把旧 compare 口径误当成当前冠军替换结论
    - `tools/show_rl_training_batch_summary.py` 的 `evalp1.<trader>` 行
    - `tools/rl_evaluation_p1_facts.py` 仅保留为 `research-only helper`（人话：训练解释辅助），不是正式赚钱结论默认入口，也不替代 `offline_eval / promotion_evidence / profit_path_diagnostics`
    - 默认的 `current_fair25d` 由统一读口解析，使用当前在位模型的 policy RAW 结果。显式传入的旧报告只用于该报告窗口的等权基线诊断。
    - 当前补充说明：`run_rl_manual_compat_training.py` 是唯一手工正式训练入口。实现内部仍有历史 `high_budget` 函数名，但不形成独立 CLI、任务身份或产物读写路径。
  - 历史 UI 指标工具 `advanced_metrics_calculator` / `model_specific_metrics_calculator` 已删除；如果未来要补新指标，必须从 `PerformanceMetrics` 契约一路透传到 `offline_eval`，不能绕主链。
  - Phase 0（组合持仓落地）新增 diagnostics（facts-only；用于"是否生效/为何降级/为何分批"的可读证据）：
    - resolved current formal team plan 的 `diagnostics.position_sizing`（canonical 常见文件为 `trading_plan_final.json`；历史目录若仍看到 `default`，只表示已退役历史物理文件事实。仓位上限层：正式只做 `cap / shrink / fail-closed`；默认 enforce 生效；如需先观测可设为 shadow）
      - 当前读法补充（2026-06-04）：优先看 `formal_boundary.target_owner_effective=upstream_target_position`、`formal_boundary.behavior_scope_effective=cap_shrink_fail_closed_only`；若显式请求了 `learning_intent_successor_v1` 候选读数，还应继续看到 `formal_boundary.successor_target_candidate_used_for_behavior=false`。人话：仓位层可以压上限、缩仓、证据不足时保守回退，但不再接管正式 target owner。
    - resolved current formal team plan 的 `diagnostics.rebalance_scheduler`（分批执行器：今日推进多少；默认 enforce 生效；如需先观测可设为 shadow）
      - 当前读法补充（2026-06-10）：即使显式请求 `learning_intent_successor_v1` 做隔离 compare / diagnostics，`per_symbol[*].target_position_source` 也应继续读成 `upstream_final_target_position`；历史 `upstream_final_target_position_fallback` 只作旧产物兼容。人话：调度层今天推进的是上游已治理后的安全目标，successor 在这里最多只负责 `local_urgency_before_rebalance_scheduler` 的推进速度，不再接管正式 target owner。
      - 来源命名补充（2026-06-08）：正式新计划里若看到 `local_intended_target_position_source / local_urgency_source / learning_intent_behavior_source = learning_intent_independent_producer_shadow_v1`，应读成"正式当前使用的本地学习意图主读口"；旧 `learning_intent_successor_v1` 主要留给历史计划兼容或隔离候选模式。人话：正式计划现在读的是独立影子生产者给出的学习意图，不是 successor 在主链里直接接管。
    - resolved current formal team plan 的 `diagnostics.degradation_events`（降级事件汇总，人话：哪些能力没生效/为何；禁止悄悄降级）
    - resolved current formal team plan 的 `diagnostics.trading_policy.thresholds.entry_threshold_behavior` 当前只允许作为 diagnostics/readback 预览；正式 `apply_trading_policy` 可以继续记录"按旧规则本会挡掉哪些新买入"，但不得再据此把 upstream 已给出的新开仓 `target_position` 直接清零。人话：这条入场门槛现在只旁观留痕，不再直接替正式计划卡买入。
    - resolved current formal team plan 的 `diagnostics.trading_policy.thresholds.take_profit_ladder_behavior` 当前只允许作为 diagnostics/readback 预览；正式 `apply_trading_policy` 可以继续记录"按旧规则本会对哪些浮盈持仓做统一减仓"，但不得再据此改写 held winner 的正式 `target_position`。人话：这条统一止盈分批卖现在只旁观留痕，不再直接替正式计划提前卖赢家。
    - resolved current formal team plan 的 `diagnostics.trading_policy.budgets.gross_exposure_cap_strategy` 当前应读成"总暴露硬上限怎么中性裁剪"，不是"账户层按分数重新挑票"。优先看 `mode=within_cap | proportional_buy_delta_compress | proportional_rescale_after_sells_base`；人话：先尊重已签字卖出/减仓，再按比例压缩买入增量；如果连卖后底座都超限，就统一比例缩仓。
    - resolved current formal team plan 的 `diagnostics.trading_policy.budgets.reserve_release` 当前只允许作为 diagnostics/readback 预览；即使研究配置里还带历史 `reserve_release_extra_gross_exposure_by_risk`，正式 `apply_trading_policy` 也不得再用它抬高正式 `target_gross_exposure_after_policy_cash`。人话：最后一档现金缓冲释放现在只允许旁观留痕，不再直接替正式计划加仓。
    - resolved current formal team plan 的 `diagnostics.trading_policy.budgets.exposure_entry_score_curve` 当前只允许作为 diagnostics/readback 预览；即使配置里还带历史 `exposure_entry_score_curve_by_risk`，正式 `apply_trading_policy` 也不得再用它改写 `target_position`。人话：这条高仓位买入门槛曲线现在只允许旁观留痕，不再直接卡正式买入。
    - 离线对照（facts-only；不改生产配置）：`tools/submit_phase0_offline_compare_request.py`（经 scheduler canonical task 生成）
      - 你要看的"数字化原因"：`reason` / `reason_metrics.window_start|window_end|window_trading_days` + `metrics.delta.*`
      - 你要看的"模块是否真的触发"：`artifacts.phase0_effects_on_window_end_plan.position_sizing|rebalance_scheduler`
      - RebalanceScheduler 隔离 A/B：允许显式固定 `position_sizing_mode_off/on=market_regime_position_overlay_v1`，再只切换 `rebalance_scheduler_mode_off/on=static_urgency_v1|learning_intent_successor_v1`；其中 `static_urgency_v1` 是当前正式默认主路径，`learning_intent_successor_v1` 仅用于隔离 compare/diagnostics。2026-06-04 起，independent shadow sample 内的 trader-style profile 也只允许改 urgency，不再改 candidate target。报告同时透传 `metrics.*.turnover / fees_total / slippage_cost_abs / avg_invested_ratio`。人话：只比较"今天推进多少"的执行节奏，不把仓位上限变化混进结论，也不要把候选模式误读成当前正式默认。
      - 总暴露预算隔离 A/B：显式传 `target_gross_exposure_off/on` 时，两侧必须传入相同的 PositionSizing 与 RebalanceScheduler mode/apply_mode；入口会拒绝混合对照。报告额外记录两侧请求/生效预算和 `gross_exposure_cap_strategy`。人话：只回答“同一批已签字信号在不同总暴露上限下会怎样”，不回答“换了选股、席位或仓位模块会怎样”。
      - 账户输入：默认只读正式账户快照；研究扩窗可显式传 `--account-snapshot-root` 指向隔离账户快照根。快照必须有有效资金或持仓上下文，`status=ok` 但现金/总资产/持仓全 0 的空快照不得用于生成研究计划。
  - Phase 1（卖出/减仓证据，先诊断版；不直接影响订单）：
    - resolved current formal team plan 的 `diagnostics.exit_policy`（人话：把"建议卖/不卖"的数字化证据先落盘；真正影响交易前必须先做离线对照验证）
    - 离线对照（facts-only；不改生产配置）：`tools/submit_exit_policy_offline_compare_request.py`（经 scheduler canonical task 生成）
      - 当结论要回答当前正式链时，必须显式传同源隔离 `account_snapshot_root` 和两侧相同的 `position_sizing_mode_requested`；它们会写入请求、指纹、报告和隔离计划。旧默认 `kelly_cap_only` 只能解释历史对照，不得与当前 `market_regime_position_overlay_v1` 混读。
      - 你要看的"数字化原因"：`reason` / `reason_metrics.window_start|window_end|window_trading_days` + `metrics.delta.*`
      - 你要看的"实际是否动过仓位"：`artifacts.exit_policy_effects_on_window_end_plan.exit_policy_flags_on_plan`
      - 批量跑（提速 + 可复跑/可续跑；不会改变生产语义）：
        - 入口：`--window-ends-file runtime_data/window_ends_position_sizing_last12.txt --resume --continue-on-error`
        - 注意：`--window-ends` 支持空格分隔多个日期，例如：`--window-ends 2026-03-02 2026-02-23`
        - 汇总 SSOT：`runtime_data/exit_policy_offline_compare_batch_last.json`（+ `runtime_data/exit_policy_offline_compare_batch_history/*.json`）
  - Phase 1.5（仓位模式 A/B 对照，SSOT；用于决定 `kelly_cap_only` vs `bayes_kelly`）：
    - canonical service：`zservices/trading/position_sizing_mode_offline_compare_service.py`
    - 统一提交入口（研究对照任务）：`tools/submit_position_sizing_mode_offline_compare_request.py`
    - 人话：统一生成"bayes_kelly 到底有没有更赚钱、会不会更不稳"的数字化证据，不再直接跑旧诊断脚本；它不是正式交易计划生成入口，也不直接改生产配置。
    - 汇总 SSOT：`runtime_data/position_sizing_mode_offline_compare_batch_last.json`（+ history）
    - 收口补充（2026-06-04）：当前只有这类隔离 compare/诊断入口会显式打开 `position_sizing_candidate_behavior_allowed_override=true`，允许 `bayes_kelly / bayes_kelly_sizing_overlay_v0` 真正改动候选目标仓位；`market_regime_position_overlay_4state_candidate_v1` 也只允许在这种隔离入口里被请求。正式主链默认不放行：若误请求 Bayes 候选会 fail-closed 回到 `kelly_cap_only`，若误请求四态 candidate 会显式回到 `market_regime_position_overlay_v1`。
    - 研究扩窗入口（只读；不得冒充 governed-safe）：允许显式传入 `account_snapshot_root`/`--account-snapshot-root`，让 compare 读取隔离 `account_snapshot_history`；默认仍读取正式 `runtime_data/accounting`，不得覆盖正式账本。
    - calibration/posterior 证据必须显式传入隔离路径：`--calibration-path <isolated-score-return.json> --posterior-path <isolated-posterior.json>`（提交脚本和 scheduler request 同样支持 `calibration_path`/`posterior_path`）。不传路径时不得读取已退役的 `runtime_data/score_return_calibration_last.json` 或 `position_sizing_posterior_last.json`，Bayes 研究会 fail-closed。历史反事实 compare 可在内存中使用 ready 的 paper 分支，但必须让 A/B 两臂按同日同证据身份生成，并标记只限 offline compare；不得把桥接结果写成 governed 产物或接入正式计划。
    - overlay 只读诊断：`tools/diagnostics/evaluate_bayes_kelly_sizing_overlay_v0.py`；默认 `--overlay-profile baseline`，允许显式传 `--overlay-profile gentle_restore_v1` 做"强势窗口下对 Bayes 缩仓做受控部分恢复"的只读实验，或传 `--overlay-profile regime_realign_v1` 做"把弱市跌破 MA20 等更可信负信号保留、把过热/反弹/高波动从硬缩仓降级为趋势延续观察"的只读实验。以上实验只写临时诊断，不得当成正式接线结论；即使只读结果显示 `scale_up` 或 posterior 很强，当前正式 PositionSizing 也不得据此把 baseline target 往上放大。
    - 你要看的"数字化原因"：`reason_metrics.delta_total_return / delta_max_drawdown / delta_trade_count`
    - 你要看的"是否真的生效"：`artifacts.phase0_effects_on_window_end_plan.position_sizing` 与 `mode_effective / apply_mode_effective / status / reason`
  - Phase 1.6（单票仓位上限多档对照，SSOT；用于决定 `max_position_size` 是否应从 `0.10` 提到 `0.15/0.20/0.25/0.30`）：
    - canonical service：`zservices/trading/max_position_size_offline_compare_service.py`
    - 统一提交入口（研究对照任务）：`tools/submit_max_position_size_offline_compare_request.py`
    - 人话：统一生成"单票上限从 10% 提到更高，到底是更赚钱，还是只是把回撤放大"的数字化证据，不再靠口头判断；它不是正式交易计划生成入口，也不直接改生产配置。
    - 汇总 SSOT：`runtime_data/max_position_size_offline_compare_batch_last.json`（+ history）
    - 账户输入：默认按 `AccountSnapshotService` 读取当天账户/席位资金；研究扩窗可显式传 `--account-snapshot-root` 指向隔离账户快照根，避免可用资金被空配置误判为 0。
      - calibration/posterior 研究证据同样必须显式传入隔离路径；max-position compare 不再隐式读取旧全局 latest。
      - 若历史正式账户快照本身是 0 资金，可显式传 `--research-initial-cash 200000`，服务会在 `runtime_data/max_position_size_compare_research_accounts/...` 下生成隔离研究账户快照，再用于计划生成；该路径不得覆盖 `runtime_data/accounting`，也不得冒充 governed-safe。
      - 研究账户固定使用 20 万元隔离口径。仅当当前 request 已逐项核验窗口、初始资金、快照 schema、账户指纹和计划身份一致时，才允许复用其绑定的 `account_snapshot_root`；否则必须在新的隔离根重建，禁止复用旧 direct RAW/formal 长窗账户或 10 万元历史账户。
      - 若已确认隔离计划根完整，可显式传 `--skip-plan-generation` 只复用已有 plan root 做离线评估；不得与 `--overwrite-plans` 同时使用。
      - 加速边界：计划生成仍走正式 RL incumbent serving；同一进程内会复用未变化的 serving bundle，避免多窗口/多档研究回放反复从磁盘加载同一模型。该缓存只减少 I/O，不改变模型版本、交易语义、plan root 或 offline-eval 口径。
      - 批量研究加速：可显式传 `--plan-generation-workers 3` 或 `4`，只并行预生成隔离 plan root；默认 `1` 保持旧串行语义，不改变 fingerprint、仓位比较口径或正式计划根。
    - 你要看的"数字化原因"：
      - 单窗：`reason_metrics.best_total_return_position_size / best_sharpe_position_size / lowest_max_drawdown_position_size`
      - 批量：`summary.by_position_size.<cap>.avg_total_return / avg_max_drawdown / avg_turnover / best_total_return_win_count`
      - 有效性底线：只有 `status=ok` 且 `reason_metrics.all_position_sizes_effective=true` 的窗口才允许进入排名；若窗口标记为 `invalid_no_effective_trades`，表示该窗口没有真实交易绩效样本，不能用于判断 10%/15%/20%/25%/30% 谁更好。
    - 你要看的"是否真的生效"：
      - `artifacts.plan_effects_on_window_end_plan.<cap>.max_target_position`
      - `artifacts.plan_effects_on_window_end_plan.<cap>.top_target_positions`
      - `metrics.by_position_size.<cap>.delta_vs_baseline`
  - Phase 0.5（校准层，研究证据；用于后续自动切换/退出策略的数字化证据）：
    - 服务：`zservices/trading/score_return_calibration_service.py`（facts-only；只接受显式隔离 offline-eval 输入，不能把旧全局 latest 当当前 SSOT）
    - 工具脚本：`tools/calibrate_score_return_once.py`（显式只读研究入口。旧 `--write-legacy-global` 请求会报错。）
    - posterior 工具 `tools/update_position_sizing_posterior_once.py` 读取隔离历史并打印报告。旧 `--write-legacy-global` 请求会报错。仓位研究读口也拒绝显式指定旧全局 calibration 或 posterior history。
    - 推荐 howto：`docs/howto/bayes_evidence_maintenance.md`
    - Bayes 自动维护及旧一键闭环入口均已退役。若重新研究 Bayes 是否值得恢复，只允许显式运行有独立输入的仓位模式 compare；不得重建旧 closure 脚本或历史生产计划证据链。
    - 一行摘要：必须显式传入隔离报告路径，例如 `docker compose exec -T scheduler sh -lc "python tools/show_score_return_calibration.py --path <isolated-report.json>"`；工具不再默认读取已退役全局 latest。
    - 产物：仅读取调用方指定的隔离报告；旧 `runtime_data/score_return_calibration_last.json`（+ history）不是当前正式 SSOT。
    - 判定是否可用于 governed/enforce（生产发布级）：看 `diagnostics.ready_for_governed_enforce`（fail-closed；且要求 evidence_mode==real_weekly）
    - 判定是否可用于 paper/dev 对照：看 `diagnostics.ready_for_paper_enforce`（样本/过期足够即可；不要求 real_weekly）

## 3. AutoGen：已退出当前正式入口

- 当前口径：
  - AutoGen champions / warm-start / 门禁校准 / 进度读板 已从当前正式主链删除。
  - 若本地仍有历史运行期文件，应按 `docs/architecture/PROJECT_CONTRACTS.md` 的删除标准清理，不再作为系统能力说明。

## 4. RL 训练：产物/门禁/加载（训练地基）

- 稳定入口：
  - scheduler：`DataUpdateScheduler -> scheduler_training_mixin_rl_training._execute_rl_training_task()`
  - runtime：`zservices/training/rl_training_runtime.py`
- 产物：
  - 模型：由 `ModelArtifactStore` 落盘（SSOT）
  - 正式冠军：`runtime_data/trader_rl_incumbent_registry.json`
  - 训练历史：`runtime_data/training_history.json`（审计追溯；非加载 SSOT；`current baseline reset` 后默认只保留当前冠军链所需记录与最近必要运行记录）
  - `R轨` 隔离训练规格 / 结果旧读板：实现与手动 runner 已删除；`runtime_data/research/distribution_r_track/*` 仅允许历史追溯。
  - `D轨` 正式化前复核旧读板：实现已删除；`runtime_data/research/distribution_d_track/*` 仅允许历史追溯。
- 口径边界：
  - 必须带 `quality_gate` 元数据；不通过也要留痕（训练记录不能丢）
  - 当前正式冠军选择口径：只从 `trader_rl_incumbent_registry.json -> 逐席 completed manifest` 加载；registry 缺失、席位缺失、manifest 不完整或 artifact identity 不一致时必须 fail-closed，保留 incumbent/报告阻断，不得从历史 artifact、目录 mtime 或“最优模型”自动兜底。历史 artifact 只能在显式 research/审计读取中使用，不能恢复正式冠军身份。
  - `distribution_r_track_isolated_training_spec_review_last.json` 只作为历史追溯；当前没有 R轨训练规格生成入口，不得读成训练已启动、candidate manifest 已写、runtime profile 已注册或正式 observation 已切换
  - 旧 `tools/run_distribution_r_track_isolated_training.py` 已删除；未来若要重开 R轨 隔离训练，必须重新立题、重新定义隔离写路径、验证指标和 rollback，不得恢复旧 runner 作为当前入口
  - `distribution_r_track_isolated_training_result_readout_last.json` 只作为历史追溯；不得读成当前 training_post_eval 提示、正式 RL promotion、serving cutover 或正式 observation adopt
  - `distribution_d_track_formal_pre_review_last.json` 只作为历史追溯；不得读成当前人工审核待办、正式减仓/退出策略已接线、正式执行已放行或 held 动作已被自动覆盖
  - 当前常规正式训练模式：`scratch / self_bootstrap_continue`
  - 当前正式训练安排：`config/training_schedule.json` 允许按 trader 写 `formal_repeat_runs / smoke_repeat_runs / repeat_seed_stride`
    - runner 编排外壳：`tools/run_rl_training_from_schedule.py`
    - scheduler 入口：`scheduler_training_mixin_rl_training._execute_rl_training_task()`
    - 两者必须共用同一 repeat 语义；若只改其中一侧，视为训练口径脑裂
    - 当前默认训练入口速记：
      - 自动正式周训：默认 cron 已停止；如需运行，必须人工/任务请求显式触发 `tools/run_rl_training_from_schedule.py`
      - 手工兼容长训：`1000000 + 400000`，`formal_repeat_runs=2`，默认 `disable_incumbent_continue=true`
      - 单 seed 仅允许显式诊断且必须禁用 registry 写入，不能作为正式晋级证据
      - 人工 scratch challenger 兼容入口：`1000000 + 400000`，沿用 base schedule 的 `formal_repeat_runs`（当前正式 schedule 为 `2`；若 base schedule 未配，脚本才兜底为 `1`），默认从零训练；默认 cron 已退休
    - 人话：当前不再靠后台周期周训或 6 周 challenger 维护冠军；需要训练时必须显式发起，并继续由统一冠军替换门决定是否替换 incumbent。
    - 常规 formal repeats 不加载前一轮 challenger 权重，也不把 batch 内 best-so-far 变成下一轮 incumbent；第一个 repeat 与第二个 repeat 都从同一批次开始时冻结的 incumbent 起步。允许复用的是同一候选池身份（若契约要求），不是模型权重或冠军身份。
    - 截至 `2026-03-23`，repeat 还允许显式区分 `formal_repeat_selection_mode / smoke_repeat_selection_mode`
      - `new_pool`：每轮独立采样候选池，更像泛化验证
      - `same_pool`：复用上一轮 `selection_symbols.json`，更像续训机制诊断
      - 读板要同时看：`repeat_results[].repeat_selection_mode` 与 `repeat_summary.best_repeat_* / latest_repeat_*`
      - 当前正式纪律：这两种只保留为诊断工具；默认正式周训 / 手工兼容长训不要求 `same_pool + new_pool` 双跑，常规主线仍按单一正式训练口径执行
    - 截至 `2026-03-23`，若 `--schedule-path` 指向 `runtime_data/tmp/` 下的临时/诊断 schedule，`tools/run_rl_training_from_schedule.py` 必须显式加 `--allow-diagnostic-schedule`
      - 人话：防止把 `same_pool/new_pool` 诊断配置误当成正式周训练入口，导致夜跑口径脑裂
  - 当前正式优化身份证：`optimization_context / optimization_lane / optimization_pack_id / compare_baseline_run_id / compare_baseline_as_of_date`
    - 正式 `registry_write_gate` 只允许把同一当前窗口 paired replay 的 challenger 与 baseline 比较写入冠军表。incumbent 的训练日期可以更早；若 baseline 仍是旧窗口 summary、sidecar 未执行或 replay 日期不一致，必须阻断并留痕 `compare_baseline_as_of_date_mismatch`
  - Optuna 研究赢家进入正式 challenger 时，必须用 `--frozen-optuna-summary-path`。入口会读取赢家自己的 training manifest，冻结仍受当前合同支持的算法、训练预算、候选池规模、observation/action/env 契约和 selector 身份；若源 manifest 缺失或不完整则 fail-closed。旧 manifest 中的 `reward_shaping_config` 不得复制到新 schedule，任何旧 future-shaping pack 请求均由 CLI、scheduler 和 runtime 明确拒绝；manifest 会记录源路径与 SHA-256，保证研究结果与正式复现可核对。
  - 当前正式同池对照身份证：`selection_reuse_run_id / selection_reuse_required / selection_reuse_summary_line`
    - 人话：以后看正式训练结果，不只知道"这轮是续训还是冷启动"，还要知道"这轮到底属于哪组优化实验、拿谁做对照、是否与 control 复用了同一批候选股票"
  - `shadow_reset_candidate` 只做观察 challenger，不直接覆盖 incumbent registry，且自 `2026-03-24` 起仅允许通过显式诊断工具触发；正式 `config/training_schedule.json` 不再保留 `shadow_reset_*` 开关族
  - `stable / trend / opportunistic / explorer` 当前正式默认：只要存在兼容 incumbent，就优先按历史冠军继续训练；若要做 `shadow_reset_candidate`，必须显式使用 `tools/run_rl_shadow_reset_diagnostic.py`
  - 历史专家链加载只用于 shadow 诊断（正式选股 recommendation 不接历史专家链）
  - 运行治理入口：`docs/architecture/RL_TRAINING_GOVERNANCE.md`

## 5. 如何运行（容器标准命令）

- 单测（示例，按需挑关键链路）：
  - `docker compose exec -T app sh -lc "cd /app && pytest -q tests/unit/zservices/jobs/test_daily_workflow_stock_price_gap_repair_hook.py"`（正式默认口径）
  - `docker compose exec -T app sh -lc "cd /app && pytest -q tests/unit/zservices/test_trading_plan_team_gate_policy_modes.py"`（正式默认口径）
