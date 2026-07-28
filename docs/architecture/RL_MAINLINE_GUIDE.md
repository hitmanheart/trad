# 文件路径：docs/architecture/RL_MAINLINE_GUIDE.md
# 文件名：RL_MAINLINE_GUIDE.md
# 文件职责：统一承接原 `fix-rl-3.md` 与 `fix-rl-4.md` 的当前 RL 主线说明，作为新人与 AI 的单一正式入口。

# RL 当前主线总文档

> 2026-07-27：旧周末 `trading_plan_offline_eval` 及其历史产物已退役。RL 冠军验收只使用冻结同窗 paired formal compare，不得再引用 `run_weekend_offline_eval_once.py`。

## 1）结论小结
- 目标：收口 RL 当前正式主线为单一入口。
- 收益：减少把历史阶段、训练治理和正式验收看混的风险。
- 验收：`README.md`、`PROJECT_CONTRACTS.md`、howto 与归档文档都指向本文档。

## 2）当前正式主线
- 当前正式训练大脑：只有 `trader RL`，不恢复 AutoGen 交易指挥，不新增第二个训练大脑。
- 当前正式训练主链：`zservices/training/rl_training_runtime.py`，默认 `seat_portfolio_v1`、`continuous_target_position`，并按 trader 读取正式默认训练配方：`stable -> reward_candidate + stable_reward_regression_v2`、`trend -> reward_candidate + trend_reward_regression_v1_1`、`opportunistic -> reward_candidate + opportunistic_reward_regression_v2a1`、`explorer -> reward_candidate + explorer_reward_regression_v1_2`。
- 训练日期解析：未显式传 `as_of_date` 时，训练入口继续优先读取真实 unified snapshot 刷新回执，再回退最新选股历史；带 `unit_test_refresh` 或 `pytest` 路径的测试回执不得参与自动日期解析，避免测试临时文件污染正式或研究训练窗口。
- 动作空间研究边界：`bucketed_target_position` 只能通过现有 `tools/run_rl_training_from_schedule.py` 的显式 research-only 覆盖发起，用于验证连续动作边界饱和或种子方差；该覆盖会强制 `training_release_lane=research_only`、`registry_write_enabled=false`、`disable_incumbent_continue=true`，可使用 smoke 或 formal 长度的研究预算，必须在 manifest 写明 `action_space_family_source=cli_research_override`。普通 formal 默认入口不接收该覆盖；研究产物不写入冠军 registry、正式 latest 或资金/订单/仓位链；若有正向结果，仍须另走成对 formal-current compare 和正式晋级。
- 当前正式生产接管：第二阶段默认由 `RL incumbent basket serving` 生成 4 个 trader 的正式建议；第一阶段 learning-fields 继续优先接管已持仓调仓动作。
- 当前正式赚钱验收链：`formal training -> plan export -> offline_eval -> promotion_evidence / phase25`。
- 当前正式 `model_gate` 入口仍在 `zservices/training/rl_training_runtime_promotion.py`，默认 `model_gate_version=rl_model_gate_v2`；自 `2026-05-26` 起，该实现已吸收 `V3-card-1`：
  - trader-aware `window_score_ranges`
  - `max_drawdown / win_rate / RAR / turnover_cost` 也按 trader `primary window` 读取
  - `soft_tol + hard_cap + compensation` 回撤联动门
  - 旧 `120d recent market window` 已退役为历史口径，只允许按 `business_advisory` 只读提示理解，不再作为正式硬门
  - 当前训练课程统一按 `window_days=80`、`recent_adaptation_window_days=30`、`current_market_window_days=30`；`25d` 同窗公平确认单独属于 compare / formal reference，且默认取最近可获得的连续交易日 `25d` 窗口
  - 历史 `730d long horizon` 只允许按旧 run 的 manifest metadata 追溯理解，不得再当成当前训练课程 reference
  - 对历史 run 的只读重判统一走 `tools/replay_model_gate_v3.py`

## 3）当前结构与边界
- 现状：RL 已具备 self-bootstrap、shadow reset、incumbent/challenger 对照与晋升留痕。
- 边界：不恢复 AutoGen 建议，不新增第二交易大脑，不把桶位动作拉回正式默认主路；当前 4 个 trader 都只允许读取已批准并已接入正式默认入口的 reward pack，后续新的 `algo_tune / reward_candidate` 仍不得在没有正式证据时升成默认主线。
- 关系：本文档同时回答`今天正式 RL 主线是什么`和`RL 职责如何有界减负`；根目录专项施工文档不再作为当前入口。

## 3.1）RL 职责迁移当前唯一读法

- 当前唯一主入口：`responsibility_layers_completion_overview`。
- 读取时只看 `responsibility_layers_completion_overview`、其内嵌的 `rl_responsibility_migration_progress_summary` 和 `step_c_field_matrix`。
- 不再新增 H2/RL 冲突读板、Step C 新表、Step D 新表或人工 checklist。
- 人话：以后判断 RL 职责迁移，看一个总览入口即可。

### 五层矩阵

- 第 1 层：`selection_scores_raw` 已清零行为输入，`effective_scores / ranked_symbols` 仍保留。
- 第 2 层：H2 只做同方向辅助，H3 接 held 主裁决 owner；缺候选字段时 no-op。
- 第 3 层：`position_sizing / bayes_kelly` 默认 auto + fail-safe，证据不足退回 safe baseline/no-op。
- 第 4 层：Team Gate 只做团队协调、默认权重、席位和风险边界说明；当前正式默认和 Team Gate 长窗研究都不再 apply MarketEnv->Trader policy，`market_env_weight_policy_mode` 不再进入正式配置；席位预算和风险硬线继续受边界保护。
- 第 5 层：`learning_intent_independent_producer_shadow_v1` 已成为 `position_sizing / rebalance_scheduler` 的默认 governed 行为源。

### 第 5 层学习意图主读口

- 当前正式主读字段是 `local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / local_action_intent_before_h3_team_gate_orders`。
- 旧字段 `trader_intended_target_position / urgency / trader_local_action_intent` 只做历史事实留痕，不再作为正式 runtime 输出或读板 fallback。
- 历史计划若只有旧字段，必须显示为 `legacy_learning_intent_unsupported` 或等价缺口。
- 不得恢复 legacy fallback。
- 人话：学习意图已经换成 `local_*`，旧字段不能再当兜底答案。

### H1-H3 状态

- H1：只读 / formal_candidate 证据用于准备职责接班。
- H2：只做同方向辅助，不覆盖正式 held 主裁决，不改订单、仓位或训练面。
- H3：已接 held 主裁决 owner，但当前固定为 `no_behavior_delta_owner_handoff`：只保留责任归属、候选动作和 dry-run 留痕，不改正式 `target_position / action_hint / signal_action / seat_action_mode / orders / positions`。
- 历史订单生成后伪 apply 及其 contract 已退役并进入物理清理；不得再以 `all_held_signals`、单席或其他模式启用 H3 行为改写。未来如需 H3 真正改变 held 动作，必须另立订单生成前的单一行为源、全消费者迁移、同源隔离验证与正式签出，不能复用当前 owner handoff。

### Step A-D 状态

- Step A：边界和职责切分完成。
- Step B：第 1-4 层只读 / 有界承接地基完成。
- Step C：字段矩阵收口到 `step_c_field_matrix`；`selection_scores_raw` 只允许零行为清理。
- Step D：证据包只作历史只读评审准备，不再新增第二张读板或正式接线开关。

### 阶段 1-7 状态

- 阶段 1-4：根因复核、分流、posterior/Bayes-Kelly、Team Gate 证据化已成为后续地基。
- 阶段 5-6：文档、边界、门槛、契约已完成，但不等于允许无边界真钱发布。
- 阶段 7：当前阶段已归档；后续只允许在明确新目标下另开独立工作流。

### 冻结字段和禁止误读

- 不删除或停输：`effective_scores`、`ranked_symbols`、`target_position`、`action_hint`、`signal_action`、`held_keep / held_reduce / held_exit / held_add`。
- 不改变：`orders`、`positions`、`reward`、`observation`、`action_space`、`training_label`、`serving_default_inputs`。
- 不允许把下游最终结果回灌成 RL 局部意图：`position_sizing_final_target_position`、`scheduled_target_today`、`desired_delta_position`、`orders / positions`、H3 final decision、Team Gate final weight。
- 人话：职责接班不等于所有旧字段都能拔，也不等于把仓位器、订单、Team Gate 的最终答案倒灌回 RL。

### 后续开发入口与停止条件

- 推荐方案：把当前阶段归档为完成；后续若要提升真钱能力，单独看 `upstream_selection_loss / team_gate_loss`。
- 字段删除只能按`单字段组 replacement contract + 全消费者迁移 + 同轮测试和文档更新`推进。
- 改 `reward / observation / action_space / training_label / serving` 必须走 `model_contract_first_workflow`。
- H3 扩大行为和 Team Gate 席位 / 风险硬线，都只能另开独立真钱工作流。
- 旧流水追溯看 Git 历史、runtime JSON、正式 brief/review 和已落盘 reports；本文档不保存逐轮 Docker 命令和单次窗口数字。
- 若说不清`谁生产、谁消费、谁受影响`，停止高影响编码。
- 当前唯一允许探索的 observation 结构候选是 `d1_observation_v11_global_market_env_candidate`：它只压缩 v10.3 在 8 个 slot 重复的同日 16 个 raw MarketEnv facts，固定从第一个非补位 active slot 读取一次，维度由 597 降至 485。真实冻结 trend 输入已完成同日对齐审计与共同特征等价验证。v11 是 research-only，必须带 manifest/contract 位置与缺失留痕；schedule 必须位于 `runtime_data/tmp/`，显式传 `--allow-diagnostic-schedule`，并在 `__schedule_meta__` 同时声明 `diagnostic_only=true`、`research_only=true`，运行时才允许非正式 schema 训练。隔离 `formal-current` sidecar 仅在显式 research-only 请求、临时 registry override、以及 manifest 同时证明 research-only candidate 身份时才可加载 v11。正式 serving 继续只接纳 v10.3，任何正式 schema 晋级都须另行完成同窗双 seed formal compare 和独立迁移任务。
- v11 的前提不是“字段来自同一市场表”，而是每个 active slot 在同一 `current_step` 真正处于同一交易日。训练侧现已在 MarketEnv 接合点按真实市场日历统一各 slot：停牌/缺失日只前填过去已知价格用于估值，强制 `volume=0` 并复用既有可交易性检查阻断成交；不得后填、伪造价格或用未来缺失筛股。每次变更后须以冻结真实输入及确定性 seat 抽样复验同日一致。该独立 observation 等价验证现已完成，v11 可用于 research-only 训练和隔离 sidecar；它仍不得影响正式 serving 或冠军，直到另行完成正式 schema 迁移。
- 若只是在补说明、补清单、补读板，却不能产生代码行为、消费者迁移、输入输出调整、配置契约切换或测试验证，停止扩写材料。
- 若要删除共享字段，必须先证明所有正式消费者已迁移，且 `target_position / action_hint / orders / positions` 等无差异 fixture 通过。

## 4）当前正式契约（最小必记版）
- 核心语义：`incumbent`、`challenger`、`training_mode=scratch / self_bootstrap_continue / shadow_reset_candidate`。
- 硬约束：续训只允许同 trader 内部；`model_compatibility_signature` 不兼容时必须显式降级为 `scratch` 或影子候选；observation / env / action 语义变化后不允许硬续旧模型。
- 优化身份证：`optimization_lane=baseline / algo_tune / reward_candidate`，只做 facts-only 留痕与读板解释。
- 正式验收字段：`total_return / max_drawdown / win_rate / profit_factor / execution_diagnostics.cost.turnover / promote / keep_incumbent`。
- 生产接管阶段：第一阶段保留 learning-fields 优先接管持仓后的 `held_add / held_reduce / held_exit`；第二阶段默认在 `trader snapshot` 层接入 `per-trader RL incumbent basket serving`，正式路径只认冠军注册表。

## 5）reward 边界
- 可优先进入候选白名单：多周期收益项、防大亏轻量代理项、真实成本代理项。
- 明确不进 reward：固定买卖节奏、固定持有天数、目标仓位桶、分批买卖、市况阶段、选股提示/显式仓位建议、直接把整体统计值硬塞进 step reward。
- 升级条件：正式默认主链稳定、`algo_tune` 已冻结或降级、`reward_candidate` 的 regression 纪律已接好，且学法新增价值明显变弱或大亏控制问题持续存在。当前该条件已支持把 `stable_reward_regression_v2`、`trend_reward_regression_v1_1`、`opportunistic_reward_regression_v2a1`、`explorer_reward_regression_v1_2` 吸收为对应 trader 的正式默认训练配方。

## 6）当前入口与历史关系
- 当前入口：`README.md`、`docs/architecture/PROJECT_CONTRACTS.md`、本文档及相关 howto。
- challenger 研究 / 挑战阶段的方法入口：`docs/architecture/RL_CHALLENGER_TRAINING_PLAYBOOK.md`。
- 正式训练与验收入口：`tools/run_rl_training_from_schedule.py`、`tools/run_trader_plan_export_once.py`；冠军比较使用冻结同窗 paired formal compare。
- 历史文档：`fix-rl-3.md / fix-rl-4.md` 只作历史背景，不再作为根目录活跃主线。

## 6.1）恢复 `/goal` 的当前统一口径

- 可以恢复 `/goal` 推进，但不应原样沿用旧提示词。
- 当前恢复 `/goal` 时，至少要同步 6 条事实：
  - 主研究目标先收口到“先做出同窗、同语义、相对 incumbent 结构性更优、可晋级的 challenger”，`3.5%` 仍保留为中期 research 目标，不再压过 challenger-first 主目标。
  - 现任冠军与 challenger 的公平 compare，统一使用最近连续交易日 `25d`、`alignment_mode=formal-current`。
  - 当前正式主收益门只认 `rolling_20d_profitability_after_fee_p50`，且研究链与正式链统一按最近连续交易日 `40d` 内滚动 `20d` 费后收益分布的 `p50` 计算。
  - `rolling_20d_profitability_after_fee.mean` 已退役，不再作为主读法、常规读板或默认 compare 指标。
  - `20d total_return` 已退出主读法，不再把 incumbent 历史 `20d` 结果当永久公平基线。
  - `explorer` 是当前 4 个 trader 里的最弱项，恢复 `/goal` 时默认优先聚焦 `explorer challenger-first` 研究。
- 当前 active run 若已处于 `stale_running_without_active_task` 或等价悬挂状态，只能作为中断事实，不得再当作有效进行中的 active evidence。
- 训练运行已创建 manifest 后，如收到 Python 可处理的 `KeyboardInterrupt` 或 `SystemExit`，runtime 必须先将该 manifest 收敛为 `failed`，写明 `training_interrupted:<interrupt_type>`，随后继续向调用方抛出原中断；`SIGKILL`、宿主机断电等不可处理终止仍可能留下 `running` 残留，只能按上述中断事实处置，不能作为可晋级产物。
- 恢复 `/goal` 时，若仍要开长跑，开跑前必须先说明：
  - 本轮目的；
  - 为什么现在跑；
  - 训练量为何合适；
  - 通过标准；
  - 失败标准。
- 人话：
  - 现在可以继续 `/goal`，但要先把目标词从“直接冲 3.5%”改成“先做出能在当前同窗公平 compare 下打赢 incumbent 的 challenger，再看它能不能继续逼近 3.5%”。

## 7）停止条件
- 若 README / PROJECT_CONTRACTS / howto / 归档文档都已指向本文档，则视为接班完成。
- 若后续要重开更大 RL 方案，必须先说明改什么、为什么更贴近赚钱、正式怎么验收，再进入当前主线。
