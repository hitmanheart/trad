文件路径：fix-jiaqiang-1.md
文件名：fix-jiaqiang-1.md
文件职责：记录交易能力增强与 RL 职责迁移的当前有效状态、后续开发入口、禁止越界边界和少量重要历史原因；不再承载逐轮施工流水账。
创建日期：2026-04-15
最近修订：2026-05-02
状态：RL 五层职责承接当前阶段已完成并归档；后续若要删共享字段、放开无边界真钱行为或改训练面，必须另开独立契约工作流。

# fix-jiaqiang-1：交易能力增强与 RL 职责收口当前说明

## 1）当前唯一读法

- 当前唯一主入口：`responsibility_layers_completion_overview`。
- 读取时只看 `responsibility_layers_completion_overview`、其内嵌的 `rl_responsibility_migration_progress_summary` 和 `step_c_field_matrix`。
- 不再新增 H2/RL 冲突读板、Step C 新表、Step D 新表或人工 checklist。
- 人话：以后判断 RL 职责迁移，看一个总览入口即可。

## 2）当前完成状态

### 五层矩阵

- 第 1 层：`selection_scores_raw` 已清零行为输入，`effective_scores / ranked_symbols` 仍保留。
- 第 2 层：H2 只做同方向辅助，H3 接 held 主裁决 owner；缺候选字段时 no-op。
- 第 3 层：`position_sizing / bayes_kelly` 默认 auto + fail-safe，证据不足退回 safe baseline/no-op。
- 第 4 层：Team Gate 只做团队协调、默认权重、席位和风险边界说明；`market_env_weight_policy_mode=apply` 只按 fail-safe 发布，席位预算和风险硬线仍冻结。
- 第 5 层：`learning_intent_independent_producer_shadow_v1` 已成为 `position_sizing / rebalance_scheduler` 的默认 governed 行为源。

### 第 5 层学习意图主读口

- 当前正式主读字段是 `local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / local_action_intent_before_h3_team_gate_orders`。
- 旧字段 `trader_intended_target_position / urgency / trader_local_action_intent` 只做历史事实留痕，不再作为正式 runtime 输出或读板 fallback。
- 历史计划若只有旧字段，必须显示为 `legacy_learning_intent_unsupported` 或等价缺口。
- 人话：学习意图已经换成 `local_*`，旧字段不能再当兜底答案。

### H1-H3 状态

- H1：只读 / formal_candidate 证据用于准备职责接班。
- H2：只做同方向辅助，不覆盖正式 held 主裁决，不改订单、仓位或训练面。
- H3：已接 held 主裁决 owner，但只在有护栏范围内接管 eligible held signal。

### Step A-D 状态

- Step A：边界和职责切分完成。
- Step B：第 1-4 层只读 / 有界承接地基完成。
- Step C：字段矩阵收口到 `step_c_field_matrix`；`selection_scores_raw` 只允许零行为清理。
- Step D：证据包只作历史只读评审准备，不再新增第二张读板或正式接线开关。

### 阶段 1-7 状态

- 阶段 1-4：根因复核、分流、posterior/Bayes-Kelly、Team Gate 证据化已成为后续地基。
- 阶段 5-6：文档、边界、门槛、契约已完成，但不等于允许无边界真钱发布。
- 阶段 7：当前阶段已归档；后续只允许在明确新目标下另开独立工作流。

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

- 推荐方案：把当前阶段归档为完成；后续若要提升真钱能力，单独看 `upstream_selection_loss / team_gate_loss`。
- 字段删除只能按“单字段组 replacement contract + 全消费者迁移 + 同轮测试和文档更新”推进。
- 改 `reward / observation / action_space / training_label / serving` 必须走 `model_contract_first_workflow`。
- H3 扩大行为和 Team Gate 席位 / 风险硬线，都只能另开独立真钱工作流。

## 5）重要历史说明（压缩版）

- 旧 learning-intent fallback 已停用，避免旧 `trader_* / urgency` 再被当 fallback。
- Step C/Step D 只保留结论：`selection_scores_raw` 可清零行为输入，`effective_scores / ranked_symbols` 不可删除。
- `effective_scores_rank_based` 已完成最小 wiring，但不允许借此改订单、仓位或删 `effective_scores`。
- H3 `all_held_signals`、Team Gate 默认权重 apply、learning-intent 默认 governed apply 都是有护栏发布，不是无边界真钱放开。
- 旧流水追溯看 Git 历史、runtime JSON、正式 brief/review 和已落盘 reports；本文档不保存逐轮 Docker 命令和单次窗口数字。

## 6）停止条件

- 若说不清“谁生产、谁消费、谁受影响”，停止高影响编码。
- 若影响正式订单、仓位、Team Gate 权重、H3 held 主裁决、RL reward、observation、action space、serving 或 training label，必须另开正式行为或模型契约工作流。
- 若只是在补说明、补清单、补读板，却不能产生代码行为、消费者迁移、输入输出调整、配置契约切换或测试验证，停止扩写材料。
- 若要删除共享字段，必须先证明所有正式消费者已迁移，且 `target_position / action_hint / orders / positions` 等无差异 fixture 通过。
- 若历史计划只有旧 learning-intent 字段，读板必须显示不支持当前学习意图，不得恢复 legacy fallback。
