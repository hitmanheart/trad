文件路径：fix-jiaqiang-1.md
文件名：fix-jiaqiang-1.md
文件职责：记录交易能力增强与 RL 职责迁移的当前有效状态、后续开发入口、禁止越界边界和少量重要历史原因；不再承载逐轮施工流水账。
创建日期：2026-04-15
最近修订：2026-05-02
状态：RL 五层职责承接当前阶段已完成并归档；后续若要删共享字段、放开无边界真钱行为或改训练面，必须另开独立契约工作流。

# fix-jiaqiang-1：交易能力增强与 RL 职责收口当前说明

## 1）当前唯一读法

- 当前唯一主入口：`responsibility_layers_completion_overview`。
- 读取顺序：
  - 先读 `responsibility_layers_completion_overview`。
  - 再读其内嵌的 `rl_responsibility_migration_progress_summary`。
  - 字段边界只读 `step_c_field_matrix`。
- 不再新增：
  - H2/RL 冲突读板。
  - Step C 新表。
  - Step D 新表。
  - 人工 checklist。
- 人话：以后判断 RL 职责迁移，不要翻旧流水；看一个总览入口即可，避免同一件事在多张表里互相打架。

## 2）当前完成状态

### 五层矩阵

- 第 1 层 selector owner：当前阶段完成。`selection_scores_raw` 已做零行为 runtime 入参清理；`effective_scores / ranked_symbols` 属共享契约保留，不能借职责迁移直接删除。
- 第 2 层 held 线：当前阶段完成。H2 只做 held 同方向辅助；H3 接 held 主裁决 owner，并按 `h3_formal_apply_mode=all_held_signals` 覆盖 `stable / trend / opportunistic / explorer` 四个正式 trader 的 eligible held signal。缺候选字段时 no-op。
- 第 3 层 posterior / position sizing：当前阶段完成。`position_sizing / bayes_kelly` 已进入默认 auto + fail-safe；证据不足时退回 safe baseline/no-op。既有 cache 暂无订单层 `bayes_kelly` 非未来合格样本，因此不放开无护栏订单层行为。
- 第 4 层 Team Gate：当前阶段完成。Team Gate 已接团队协调、默认权重、席位和风险边界说明；`market_env_weight_policy_mode=apply` 只按 fail-safe 发布，证据缺失、过期或样本不足必须 no-op。席位预算行为和风险硬线行为仍冻结。
- 第 5 层 RL 保留层：当前阶段完成。`learning_intent_independent_producer_shadow_v1` 已发布为 `position_sizing.learning_intent_successor_v1 / rebalance_scheduler.learning_intent_successor_v1` 的默认 governed 行为源。

### 第 5 层学习意图主读口

- 当前正式主读字段：
  - `local_intended_target_position_before_position_sizing`
  - `local_urgency_before_rebalance_scheduler`
  - `local_action_intent_before_h3_team_gate_orders`
- 旧字段状态：
  - `trader_intended_target_position`
  - `urgency`
  - `trader_local_action_intent`
- 旧字段只作为历史事实留痕，不再作为正式 runtime 输出、正式读板 fallback 或当前学习意图主读口。
- 历史计划若只有旧字段，必须显示为 `legacy_learning_intent_unsupported` 或等价缺口，不能再读成当前学习意图。
- 人话：仓位意图、调仓紧迫度和 H3 前局部动作已经换成 `local_*` 主口径；旧字段不能再当“模型今天真正想怎么调仓”的兜底答案。

### H1-H3 状态

- H1：只读 / formal_candidate 阶段的 held 证据曾用于准备职责接班。
- H2：已按同方向辅助完成当前阶段接线；只加辅助证据，不覆盖正式 held 主裁决，不改订单、仓位、target_position 或训练面。
- H3：已接 held 主裁决 owner，并在 `all_held_signals` 范围内按护栏接管 eligible held signal；不放开非 held 动作、无边界订单/仓位或训练面变化。
- 人话：H2 是“帮忙解释同方向”，H3 才是“接 held 主动作 owner”；但 H3 也只在有护栏范围内接，不是任意改钱。

### Step A-D 状态

- Step A：边界和职责切分已完成。
- Step B：第 1-4 层只读 / 有界承接地基已完成。
- Step C：字段矩阵已收口到 `step_c_field_matrix`；`selection_scores_raw` 只允许零行为 runtime 输入清理；`effective_scores / ranked_symbols` 不允许借 Step C 删除。
- Step D：证据包只作为历史只读评审准备，不再新增第二张读板、不新增正式接线开关。
- 人话：A-D 是施工顺序，不是新的长期主入口；当前只保留能解释边界的结论。

### 阶段 1-7 状态

- 阶段 1-4：根因复核、分流、posterior/Bayes-Kelly、Team Gate 证据化已成为后续 RL 迁移地基。
- 阶段 5-6：文档、边界、门槛、契约已完成到当前阶段，不等于允许无边界真钱发布。
- 阶段 7：当前阶段归档完成；后续只允许在明确新目标下另开独立工作流。
- 人话：阶段号只保留历史路线价值，不再用来驱动新的施工流水。

## 3）当前冻结和禁止误读

- 不删除或停输：
  - `effective_scores`
  - `ranked_symbols`
  - `target_position`
  - `action_hint`
  - `signal_action`
  - `held_keep / held_reduce / held_exit / held_add`
- 不改变：
  - `orders`
  - `positions`
  - `reward`
  - `observation`
  - `action_space`
  - `training_label`
  - `serving_default_inputs`
- 不允许把下游最终结果回灌成 RL 局部意图：
  - `position_sizing_final_target_position`
  - `scheduled_target_today`
  - `desired_delta_position`
  - `orders / positions`
  - H3 final decision
  - Team Gate final weight
- 人话：职责接班不等于所有旧字段都能拔，也不等于把仓位器、订单、Team Gate 的最终答案倒灌回 RL。

## 4）后续开发入口

- 推荐方案（最省心）：把当前阶段归档为完成；后续若要提升真钱能力，单独看 `upstream_selection_loss / team_gate_loss`，不要再扩 Step C/Step D 材料。
- 字段删除工作：只能按“单字段组 replacement contract + 全消费者迁移 + 同轮测试和文档更新”推进，不能从本文档直接推导为可删。
- 训练契约工作：若要改 `reward / observation / action_space / training_label / serving`，必须走 `model_contract_first_workflow`，先写清模型职责、训练目标、正式评估目标、latest/history/manifest、消费者和失败回退。
- H3 扩大行为：只能在明确 `apply_path=capital_behavior_change`、可回滚、订单/仓位护栏和四 trader 一致制度都清楚后推进。
- Team Gate 席位 / 风险硬线：只能作为独立真钱行为发布评估，不得并回当前 RL 职责迁移收口。

## 5）重要历史说明（压缩版）

- 旧 learning-intent fallback 曾用于过渡；现在已停用。保留这条历史原因是避免后续把旧 `trader_* / urgency` 字段重新当 fallback。
- Step C/Step D 曾用于审查 `selection_scores_raw / effective_scores / ranked_symbols`；现在只保留结论：`selection_scores_raw` 可做零行为输入清理，`effective_scores / ranked_symbols` 不可删除。
- `effective_scores_rank_based` 已完成强弱解释最小正式 wiring，并补 Team/default 行为隔离护栏；这不等于允许改变订单、仓位或删除 `effective_scores`。
- H3 `all_held_signals`、Team Gate 默认权重 apply、learning-intent 默认 governed apply 都是有护栏发布；不是无边界真钱全量放开。
- 旧流水如需追溯，以 Git 历史、runtime JSON、正式 brief/review 读板和已落盘 reports 为准；本文档不再保存逐轮 Docker 命令、单次窗口数字和过程记录。

## 6）停止条件

- 若说不清“谁生产、谁消费、谁受影响”，停止高影响编码。
- 若影响正式订单、仓位、Team Gate 权重、H3 held 主裁决、RL reward、observation、action space、serving 或 training label，必须另开正式行为或模型契约工作流。
- 若只是在补说明、补清单、补读板，却不能产生代码行为、消费者迁移、输入输出调整、配置契约切换或测试验证，停止扩写材料。
- 若要删除共享字段，必须先证明所有正式消费者已迁移，且 `target_position / action_hint / orders / positions` 等无差异 fixture 通过。
- 若历史计划只有旧 learning-intent 字段，读板必须显示不支持当前学习意图，不得恢复 legacy fallback。
