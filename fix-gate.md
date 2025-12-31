# fix-gate.md
## 本次落地（门禁预览）
- SIGNAL_GENERATION 直连 canonical
- 落盘 trade_gate_post_signal（gate_v1_preview）
- 注：文内部分“现状调研”描述为历史截面，以本节为准


## 风控现状（要点）
- 风控：Planner/RiskManager/仲裁器
- TradeGate v0：仅事实输出（PASS）
# 文件路径：fix-gate.md
# 主要职责：沉淀 TradeGate（交易门禁）长期统一治理方案（调研证据 + 契约 + 分阶段实施清单），用于后续无歧义落地。

## 结论小结（可直接执行的“最终口径”）

- TradeGate 当前固定 `PASS` **不是代码 bug**，而是符合 `DESIGN.md` 的阶段性约束：先输出“可回放的门禁决策事实”，默认不改变生产交易行为。
- 从业务角度看，“固定 PASS”**仍然是问题**：它意味着“交易允许/禁止”的业务门禁尚未具备真实风险治理能力；应当“修复”，但修复方式必须遵守 `DESIGN.md`：
  - 先做 **facts + evidence + offline 对照验证（W10 类）**；
  - 再做 **渐进式启用（preview → 只写 governed artifacts → 小流量 enforce）**；
  - 全程禁止静默降级，必须 fail-fast / 可审计 / 可回放。
- 当前仓内存在 **多套“门禁/风控/治理”实现并行**（TradeGate / Planner 风控 / DoubleLayerArbitrator gate / GapAnalysis gate），术语与职责存在脑裂风险；本修复以“统一契约 + 单一事实源 + 单一入口服务”为目标。
- 当前每日工作流闭环存在 **两个硬阻塞**（与 TradeGate 直接相关的上下游链路风险）：
  - `strategies.opponent_signal_generator` 被引用但文件不存在（信号生成步骤会失败）。
  - `scripts.ai.generate_trading_plan_from_trader` 被引用但模块不存在（Trader 计划导出步骤会失败）。

## 范围与边界（本文件固化的“不再讨论项”）

- 最高约束：`DESIGN.md`（本文件只是落地方案与实施清单）。
- 本次目标是方案 B（长期、统一、干净），**不追求最小可用**；但必须能分阶段落地，每阶段都有验收命令与回滚策略。
- 本文件仅定义“TradeGate（交易门禁）”：
  - 不讨论数据下载/GapAnalysis 的 GateDecision（它是“数据可用性门禁”，与交易门禁不同）。
  - 不在本文件中引入新的业务目标；所有新增规则/模块在编码前必须先更新 `DESIGN.md`。

## 背景：为什么要做 TradeGate（业务语义）

- 业务上需要把“是否允许交易 / 为何允许 / 证据是什么”变成可回放事实（SSOT），用于：
  - 回测复盘：同样输入 → 同样门禁输出，可对照解释盈亏。
  - 审计追责：可以回答“为什么今天不交易/减仓/限仓”。
  - 进化：门禁规则的变更必须基于历史结果，而不是凭直觉。

## 现状调研（Anti-Split 证据）

### 关键词（≤10）

- TradeGateService
- trade_gate
- gate_version_id
- trade_enabled
- risk_blocked
- gate_decision
- gate_v0
- SIGNAL_GENERATION
- TRADER_PLAN_EXPORT
- opponent_signal_generator

### 关键命中（≤10，路径/符号）

- `zservices/trading/trade_gate_service.py`：`TradeGateService.decide()` 固定输出 PASS + evidence（facts-only）。
- `zservices/jobs/data_update_scheduler/scheduler_stock_selection.py`：选股完成后调用 `TradeGateService.decide()`，把结果写入 `task.metadata["trade_gate"]` 并进入选股快照。
- `zservices/jobs/data_update_scheduler/scheduler_selection_mixin.py`：信号生成阶段硬依赖 `strategies.opponent_signal_generator.OpponentSignalGenerator`（模块缺失）。
- `zservices/jobs/data_update_scheduler/scheduler_core_mixin.py`：每日工作流包含 `TRADER_PLAN_EXPORT`，依赖信号生成完成。
- `zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py`：导入 `scripts.ai.generate_trading_plan_from_trader.generate_trading_plan_for_date`（模块缺失）。
- `strategies/double_layer_arbitration.py`：内部实现一套 gate（PASS/WARN/BLOCK），并可能对 signals 进行缩放/清空；异常时“返回原 signals”存在静默降级风险。
- `strategies/planner.py`：`risk_blocked` 状态来自 Planner 的风险检查（属于计划生成阶段的风控，不等同 TradeGate）。
- `zservices/data/*`：大量 `gate_decision` 命中来自 GapAnalysis（数据门禁），术语重名风险高。

## 事实核验：评估文档中的“TradeGate 固定 PASS”到底是不是问题？

- 事实层（是/否）：
  - 是：`TradeGateService.decide()` 当前固定 PASS（见 `zservices/trading/trade_gate_service.py`）。
- 设计层（是否违背架构约束）：
  - 否：reason 明确写了 “facts only (no behavior change)”，与 `DESIGN.md` 的 TradeGate 门禁边界一致。
- 业务层（是否应该修复）：
  - 是：如果系统要从“研究/回放”走向“可交易/可控风险”，TradeGate 必须从 v0（只写事实）演进到 v1+（可计算证据/可输出治理建议/可离线对照验证/可渐进启用 enforce）。
  - 但“修复”的正确含义是：**先补齐事实/证据/对照验证链路，再逐步启用行为影响**；而不是立刻在生产链路硬拦截。

## 当前主要风险（必须避免并在后续实施中逐项消除）

- 风险R1：术语脑裂（多个“Gate”混用）
  - 现状：GapAnalysis GateDecision / DoubleLayerArbitrator gate / Planner risk_blocked / TradeGate 同时存在。
  - 风险：开发者误把数据门禁当交易门禁，或把策略内部 guard 当系统门禁，导致行为不可解释、不可回放。
  - 治理：统一命名与边界（见“目标架构与契约”），并在文档/代码层显式区分。

- 风险R2：多处风控逻辑并行，输出口径不一致
  - 现状：TradeGate 输出 PASS；DoubleLayerArbitrator 内部可能 BLOCK；Planner 可能 risk_blocked。
  - 风险：同一交易日出现“门禁说 PASS，但计划说 risk_blocked/或策略内部清空信号”的矛盾。
  - 治理：把“系统层门禁事实”收敛为一个 SSOT；其他模块只能作为输入 evidence 或局部 guard（不可替代门禁决策事实）。

- 风险R3：静默降级
  - 现状：`strategies/double_layer_arbitration.py` gate 逻辑异常时返回原 signals（会掩盖门禁失效）。
  - 治理：关键链路必须 fail-fast；至少通过健康检查/测试捕获“门禁依赖缺失/导入失败/规则异常”。

- 风险R4：每日工作流闭环硬阻塞（会导致“门禁方案无法被最小验证闭环验证”）
  - `strategies.opponent_signal_generator` 缺失 → `SIGNAL_GENERATION` 失败。
  - `scripts.ai.generate_trading_plan_from_trader` 缺失 → `TRADER_PLAN_EXPORT` 失败。
  - 治理：这两项应作为 Gate 改造的并行阻塞项纳入阶段计划，否则“Gate 事实/证据”无法在完整链路中被验证与回放。

- 风险R5：回放落盘路径不一致/拼写错误导致“以为写了 SSOT，实际没人读到”
  - 现状：选股快照实现里存在 `cache/runtime_dataa`（疑似拼写错误）与仓内实际目录 `cache/runtime_data/` 不一致的风险。
  - 治理：后续实施阶段必须把“gate facts 的双写镜像目录”固化为 `cache/runtime_data/`，并清理/禁止 `runtime_dataa` 这类漂移。

## 目标架构（方案B：长期、统一、干净）

### 目标一：TradeGate 的“唯一职责”

- 只负责输出稳定契约的“门禁决策事实”（SSOT）：`trade_enabled/decision/reason/evidence/gate_version_id`。
- 输出必须可回放、可审计、可离线对照；默认不改变生产交易行为（直到对照证据充分）。

### 目标二：统一入口 + 统一落盘事实（SSOT）

- 统一入口：`TradeGateService.decide(...)`（接口可扩展，但对外契约稳定）。
- 统一落盘事实（本方案固化的路径口径：后续实现不得另起炉灶）：
  - 最新（latest）：
    - `runtime_data/trade_gate_by_trader.json`
    - `cache/runtime_data/trade_gate_by_trader.json`（镜像，用于挂载/只读兜底）
  - 历史（history）：
    - `runtime_data/trade_gate_history/{as_of_date}_trade_gate_by_trader.json`
    - `cache/runtime_data/trade_gate_history/{as_of_date}_trade_gate_by_trader.json`
  - 约束：
    - payload 必须 JSON-safe（`ensure_ascii=False`，UTF-8，LF）。
    - “latest 必须可被覆盖更新；history 只追加不覆盖”。
    - 落盘失败必须 fail-fast（不得静默吞错），否则会造成“门禁缺失但流程继续”。

### 目标三：只允许“薄 shim”修复遗留 import 面

- 如果历史代码/测试依赖旧 import 路径，可用 migration shim 模块恢复；
- shim 必须薄（re-export / alias / delegation），禁止新增业务规则、禁止吞错；
- 每个 shim 必须记录移除窗口与验证命令。

## Contract-First（拟定契约，供后续实现直接照抄）

> 说明：以下契约是“本文件固化的决定”，后续实施不得再发明另一套字段或口径。

### TradeGateDecision（稳定输出）

- 字段（v1 起保持向后兼容）：
  - `trade_enabled: bool`：是否允许进入“可执行域”（v0 固定 true；v1 允许 false，但默认仍 true，直到启用 enforce）。
  - `decision: str`：枚举建议：`PASS | WARN | BLOCK`（大写，便于日志搜索）。
  - `reason: str`：短原因码（例如 `gate_v0_facts_only` / `warn_gross_exposure` / `block_missing_inputs`）。
  - `evidence: dict`：结构化证据（必须 JSON-safe、可回放）。
  - `gate_version_id: str`：例如 `gate_v0` / `gate_v1_preview` / `gate_v1_enforce`。

### TradeGateInput（调用方必须提供）

- 最小必需输入：
  - `as_of_date: str`（ISO date）
  - `trader_type: str`
  - `selected_symbols: list[str]`
- 可选输入（用于 v1 证据，但不作为 v0 的硬依赖）：
  - `signals_summary`：例如 `symbols`, `gross_exposure`, `max_target_position` 等聚合指标
  - `portfolio_snapshot_ref`：只引用，不直接传巨大对象
  - `market_env_snapshot_ref`：只引用

### I/O 对齐矩阵（调用点 → 输入 → 输出落盘）

- 调用点A：`STOCK_SELECTION` 结束后（现状已存在）
  - 输入：`as_of_date + trader_type + selected_symbols`
  - 输出：`trade_gate` facts（按 trader_type）
  - 落盘：
    - 仍可保留进入 `stock_selection_by_trader` 快照（便于串联回放）
    - 同时必须写入独立 SSOT 文件：`runtime_data/trade_gate_by_trader.json`（以及 cache 镜像）
- 调用点B：`SIGNAL_GENERATION` 结束后（未来应补齐）
  - 输入：在 A 的基础上增加 `signals_summary`
  - 输出：`trade_gate_post_signal` facts（与 A 分开，避免覆盖）
  - 落盘：写入当日信号产物旁的 gate facts（便于回放对照）
    - `runtime_data/daily_signals/{workflow_id}_trade_gate_post_signal.json`（并行产物，默认不被消费者读取）
    - 同时在 `trade_gate_by_trader.json` 的 `evidence` 中记录该产物路径（引用即可）
- 调用点C：计划生成/执行前（未来可选）
  - 输入：plan/portfolio 的摘要引用
  - 输出：`trade_gate_pre_execution` facts（用于最终解释“为何下单/不下单”）

## 分阶段实施计划（每阶段可独立交付；带验收与回滚）

### 阶段0：设计固化（必须先完成）

- [x] 更新 `DESIGN.md`：明确 TradeGate v1 的“preview → governed artifacts → enforce”渐进启用纪律与默认策略（不改行为），并固化“信号/计划”统一入口与 shim 纪律。
- [ ] 新增/更新相关架构文档（可选）：给出 TradeGate 与 Planner/策略内部 guard 的边界定义。
- 验收：
  - 文档评审通过（本阶段无代码变更）。
- 回滚：
  - `git revert` 回滚该次文档提交。

### 阶段1：清除闭环阻塞（Gate 改造的前置依赖）

- [x] 修复 `SIGNAL_GENERATION` 的硬依赖缺失：
  - 决定：以“统一信号生成服务”为长期唯一入口，避免 scheduler 直接 hard import 某个 `strategies/*` 文件。
  - 实施落点（后续编码按此落地）：
    - canonical：`zservices/trading/signal_generation_service.py`（统一入口，契约先写入 `DESIGN.md`）
    - migration shim：`strategies/opponent_signal_generator.py`（仅委托/重导出，禁止新增业务规则、禁止吞错）
    - 迁移：`zservices/jobs/data_update_scheduler/scheduler_selection_mixin.py` 从导入 shim 迁移为直接调用 canonical（保留 shim 作为兼容窗口并记录移除期）
- [x] 修复 `TRADER_PLAN_EXPORT` 的硬依赖缺失：
  - 决定：把“计划生成”下沉为 `zservices` 的稳定入口，`scripts` 仅保留为 shim/CLI（避免 `zservices` 反向依赖 `scripts.*`）。
  - 实施落点（后续编码按此落地）：
    - canonical：`zservices/trading/trading_plan_generation_service.py`（提供 `generate_trading_plan_for_date`）
    - migration shim：`scripts/ai/generate_trading_plan_from_trader.py`（只 re-export/委托到 canonical）
    - 迁移：`zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py` 改为 import canonical，不再 import `scripts.*`
- [x] 更新冒烟验证脚本覆盖真实 DAG：
  - `tools/pytest/testing/smoke_daily_workflow.py` 当前 required_types 未包含 `TRADER_PLAN_EXPORT`，与实际 DAG 不一致。
- 验收（建议命令，后续实施时执行）：
  - `docker compose exec -T app sh -lc "cd /app && python tools/pytest/testing/smoke_daily_workflow.py"`
- 回滚：
  - `git revert` 回滚阶段1提交。

### 阶段2：TradeGate v1（preview）——输出证据，不改变行为

- [x] 扩展 `TradeGateService`：支持可选 `signals_summary`/`plan_summary`，输出 `gate_v1_preview` 的 evidence（不拦截）。
- [x] 在 `SIGNAL_GENERATION` 追加 gate 调用，落盘 `trade_gate_post_signal` facts（与现有 `trade_gate` 区分）。
- [x] 在 `TRADER_PLAN_EXPORT` 追加 gate 调用，落盘 `trade_gate_pre_execution` facts（最终 SSOT，不改变行为）。
- [x] 统一审计：所有 gate facts 包含 `trace_id`/`workflow_id`（若可得）以便串联回放。
- [x] 风险处理（离线对照 join 兜底）：当 A/B 的 workflow_id 无法 exact 对齐时，仅在同一 as_of_date 下 A 与 B 都各自唯一（且该日无任何 exact join）时，允许按日期兜底 join；否则不 join（避免误关联）。
- [x] 风险处理（A/B 对齐）：当 TRADER_PLAN_EXPORT 的 workflow_id 缺失时，安全推断并绑定到同一调度器实例内、同一 as_of_date 的唯一 workflow_id，降低离线对照 join 不上的风险。
- [x] 为信号 CSV 写入带日期的历史快照（`signals_history/`），确保离线对照可回放（不影响默认消费者路径）。
- 验收：
  - Gate facts 可被回放读取（路径固定、格式稳定）。
  - 不影响现有交易行为（默认仍 PASS/或 trade_enabled=true）。

### 阶段3：治理产物（governed artifacts）——“可选消费”，不破坏默认消费者

- [x] 基于 gate evidence 产出 governed 信号/计划（例如 cap_factor 限仓、降频建议）：
  - 保留原始产物不变；
  - governed 产物写入并行路径，并在 metadata 中标注。
- [x] 消费者切换策略（禁止运行时开关）：
  - 默认消费者继续读取原始产物路径；
  - 切换到 governed 产物只能通过代码发布级变更（或 gate_version_id 版本演进），并记录对照验证命令与移除窗口。
- 验收：
  - governed 产物与原始产物可同时生成，且字段契约一致。

### 阶段4：enforce 能力准备（可影响行为，但默认不启用）

- [x] 实现 gate_v1_enforce 的最小拦截能力（代码已具备，但默认不在生产链路启用）。
- [x] enforce 不依赖开关级回滚/回灌（已在 DESIGN.md 固化为禁止项）。
- 验收：
  - gate_v1_enforce 可复现为何拦截/为何限仓，并能被回测对照；
  - 回滚后（revert 或版本回退）行为恢复到阶段3（governed artifacts 并行产物，不破坏默认消费者）。

### 阶段5：发布级切换默认消费者到 governed artifacts（行为变更：限仓/降权）

- [x] 发布级决策：本次选择 A（只切换默认消费者到 governed artifacts，不做 BLOCK 拦截）。
- [x] 全 trader 一致性：当同一工作流存在 cap_factor 治理建议时，所有 trader 采用一致的治理口径（缺失 per-trader governance 时回退到 default）。
- [x] 计划文件契约（SSOT 行为口径）：
  - 默认消费（会被 paper/执行侧读取）：	rading_plan_{trader_type}.json 写入 governed 计划（plan_metadata.governed=true）。
  - baseline 证据备份：	rading_plan_baseline_{trader_type}.json（仅在 prefer_governed_output 且 cap_factor 生效时写入）。
- [ ] 验收（人工/可回放）：同一天同一 trader 同时存在 canonical(governed) 与 baseline 备份文件，且 orders/total_value 显著按 cap_factor 缩放。

### 阶段6：发布级推进到 enforce（真正禁止交易）
- [ ] 启用策略（代码发布级）：
  - 通过 gate_version_id 从 gate_v1_governed_artifacts 推进到 gate_v1_enforce；
  - 严格要求离线对照证据充分，否则禁止推进。
- [ ] 启用门槛（你已确认，A+B 业务表现目标；无歧义口径）：
  - 证据输入（唯一口径）：
    - 以离线对照报告 SSOT 为准：`runtime_data/trade_gate_offline_compare_last.json`（+ history）
    - 报告必须可回放（能追溯到 A/B 历史事实与信号输入），禁止用“日志推测”替代
  - 评估窗口（硬条件）：
    - 证据窗口改为：**上一个自然月（完整月）**（例如 2025-12-01 ~ 2025-12-31）
    - 运行频率：每周周末固定跑一次（但窗口仍是“上一个完整月”，同月内重复运行只会刷新同一窗口报告）
  - 对照线路（报告同时输出，用于人工审核对比；不自动切换）：
    - baseline：照常交易（使用 `signals_history` 回放）
    - governed：按 `cap_factor` 降权交易（来自 A/post-signal 的治理建议）
    - block：当 B/pre-execution 的 preview recommendation=BLOCK 时，当天不交易
  - 候选选择（仅用于提示，最终必须人工审核确认）：
    - 若 governed 在硬条件内且收益更优：优先推进“阶段3 的 governed artifacts 消费者发布级切换”
    - 若 block 在硬条件内且收益更优：再考虑发布级推进 `gate_v1_enforce`
  - 硬条件（必须全满足；对每条候选线路分别判断）：
    - 回撤改善：`baseline.max_drawdown - candidate.max_drawdown >= 0.03`（≥ 3% 绝对值改善）
    - 收益不崩：`candidate.total_return >= baseline.total_return - 0.03`（收益损失预算 3%）
  - 软条件（尽量满足，用于人工审核倾向）：
    - `candidate.sharpe_ratio >= baseline.sharpe_ratio`（或下降幅度非常小且有解释）
    - `candidate.trade_count` 不应“异常锐减”（例如骤降导致“几乎不交易”带来假改善），否则必须写明原因
  - 停止条件（任一触发即禁止推进）：
    - 离线对照无法回放（A/B 历史事实缺失、signals_history 缺失、workflow_id 无法对齐）
    - 改善主要来自“数据缺失/异常导致少交易”，而不是门禁规则的可解释治理效果
- [ ] 回滚策略（默认）：
  - 代码回滚：git revert；
  - 或将 gate_version_id 回退到上一版本（发布级回退）。

## 高价值顺手优化（纳入计划，但不与 Gate 主线耦合）

- [ ] 术语治理：把“数据门禁 GateDecision”与“交易门禁 TradeGateDecision”在文档与代码层显式区分（避免 grep 命中误判）。
- [x] 观测治理（第一步）：为信号与门禁事实建立 `*_history` 落盘（`signals_history/`、`trade_gate_*_history/`），便于回放与离线对照。
- [ ] Fail-fast 治理：关键链路的导入缺失/依赖缺失必须被最小金丝雀捕获（避免运行到生产才发现）。

## 工作项状态（本文件生成时刻）

- [x] 完成对 TradeGate/选股/信号/计划链路的全局调研与证据定位（本文件“现状调研”章节）。
- [x] 明确“TradeGate 固定 PASS”的定性：设计上允许、业务上需要演进修复。
- [x] 阶段0/阶段1：已落地（DESIGN 约束固化 + 闭环硬依赖缺失修复）。
- [x] 阶段2：TradeGate v1 preview（A/B 两个证据点）已落地（不改变行为）。
- [x] 阶段3：governed artifacts 并行产物已落地（不切换默认消费者）。
- [x] 阶段4：enforce 能力准备已落地（默认不启用生产行为变更）。
- [ ] 阶段5：enforce 启用（行为变更）尚未推进（必须以离线对照证据充分为前置）。

## 职责边界与契约（无歧义，Contract-First）

### 总原则（必须遵守）

- 单一事实源（SSOT）
  - TradeGate 是系统级

## SSOT 口径（你已确认的最终决策）

- A（中间证据点）：post-signal
  - 产物：
    - `runtime_data/daily_signals/{workflow_id}_trade_gate_post_signal.json`（latest）
    - `runtime_data/daily_signals/trade_gate_post_signal_history/{as_of_date}_{workflow_id}_trade_gate_post_signal.json`（history）
  - 相关信号产物（为离线对照提供“可回放输入”）：
    - `runtime_data/daily_signals/{workflow_id}_signals.csv`（latest，默认消费者读取）
    - `runtime_data/daily_signals/signals_history/{as_of_date}_{workflow_id}_signals.csv`（history，离线对照/回放使用）
  - 目的：把信号规模/暴露/治理建议（cap_factor）固化为可回放事实，供离线对照。
  - 约束：默认不改变交易行为（preview）。

- B（最终 SSOT）：pre-execution（最终解释口径）
  - 产物：
    - `runtime_data/trade_gate_pre_execution.json`（latest）
    - `runtime_data/trade_gate_pre_execution_history/{as_of_date}_{workflow_id}_trade_gate_pre_execution.json`（history）
  - 内容要点：
    - 包含 `plan_summary`（每个 Trader 计划状态/原因/订单数等）；
    - 在 preview 阶段可给出 `recommendation`（例如建议 BLOCK），但不改变生产行为。

- C（离线对照报告 SSOT）：offline compare（人工审核输入）
  - 产物：
    - `runtime_data/trade_gate_offline_compare_last.json`（latest）
    - `runtime_data/trade_gate_offline_compare_history/{window_end}_{run_id}_trade_gate_offline_compare.json`（history）
  - 生成方式（二选一，均不自动切换/不自动晋升）：
    - Web: `人工审核中心` -> `TradeGate 审核详情` -> “生成/刷新离线对照报告”
    - CLI:
      - `docker compose exec -T app sh -lc "cd /app && python tools/trade_gate/offline_compare.py --window-mode calendar_month_last_full"`
      - `docker compose exec -T app sh -lc "cd /app && python tools/trade_gate/offline_compare.py --window-mode trading_days --window-days 45"`
  - 人工确认（避免忘记介入）：
    - `runtime_data/manual_review_ack.json`（由 UI 写入 ack，不影响生产交易行为）

## Web 人工审核（提示页 + 详情页）

- 目标：把“需要人工决策/审核”的事项集中提示，降低遗漏概率（不在 UI 内做行为切换）。
- 页面：
  - `manual_review`：人工审核中心（聚合提示页）
  - `trade_gate_review`：TradeGate 审核详情（离线对照报告 + ack）
  - `market_env_review`：MarketEnv 回滚审批详情（pending 事件 + ack）
