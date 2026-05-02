文件路径：docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md
文件名：STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md
文件职责：记录 LGBM 选股共享因子 / trader 个性因子的对比规则、晋级规则与历史实验结论，避免重复做已经验证过的因子实验。

# Stock Selector 因子实验账本

## 1. 当前目标

- 我们想做什么：把 LGBM 选股因子沉淀成“共享因子 + trader 个性因子”的组合。
- 为什么要做：不同 trader 的赚钱方式不同；只用一套共享因子容易让某些 trader 吃错题，影响真实炒股赚钱。
- 怎么判断有没有用：每轮实验必须输出 4 个 trader 分别分数，并把结论落到 `shared_scope / per_trader_scope / rejected / negative_for_trader`。
- 文档归属纪律：
  - 本文件是 selector 详细实验历史 SSOT（统一事实来源，人话：以后详细历史只看这里）。
  - `README.md` 只保留当前状态摘要和本文件入口。
  - `PROJECT_CONTRACTS.md` 只保留 selector 契约、红线、材料性阈值、禁止重复原则和本文件入口。
  - `MODEL_VERSION_REGISTRY.md` 只保留当前生产版本、当前 registry/manifest、版本治理入口和本文件入口。
  - 人话：不要再把一轮 trader 选股实验的完整流水同时写进三四个文件；详细证据进账本，入口文件只告诉读者去哪看。

## 2. 固定晋级规则

- `shared_scope`：同一因子改动对 `stable / trend / opportunistic / explorer` 全部有益，才能进入共享因子。
- `per_trader_scope`：同一因子改动只对 `1~3` 个 trader 有益，就进入这些 trader 的个性因子。
- `negative_for_trader`：对某个 trader 负面，就禁止把这组因子给该 trader 使用。
- `rejected`：无明显改善，记录为已测试无效，短期不重复跑同一实验。
- `profitability_gate`：只做整体股票池健康提示；不再一票否决已经通过正式配对验证的 per-trader 个性因子。
- `registry_action`：已验证的共享因子或个性因子，应通过 `stock_selector_registry__global.json` 小步进入生产；如后续退化，再用 registry history 回滚。

## 3. 固定实验流程

- 第一步：根据 `ICIR`、真钱分层、回撤、已有账本记录，挑选待验证因子。
- 第二步：使用 `tools/run_stock_selector_quality_repair.py` 的统一入口跑公平配对实验。
- 第三步：按 `final_score_layer.by_trader[*].weighted_total_score` 和 5d/10d/20d/60d topk 收益分别判断 4 个 trader。
- 第四步：把结论写入独立机器矩阵 `runtime_data/stock_selector_factor_matrix.json`，避免以后重复测试同一结论。
- 第五步：若结论为 `shared_scope` 或 `per_trader_scope`，用对应 manifest 写入正式 selector registry。
- 第六步：把关键业务结论同步浓缩到本文档；本文档给人看，独立矩阵给代码 / AI / 恢复生产设计使用。

## 3.1 独立机器矩阵

- 固定路径：`runtime_data/stock_selector_factor_matrix.json`
- 文件职责：长期记录 LGBM 选股因子的共享 / 个性 / 负面 / 无效 / 待复核状态。
- 更新入口：`tools/run_stock_selector_quality_repair.py`
- 历史回填入口：`tools/run_stock_selector_quality_repair.py --rebuild-factor-matrix-from-history`
  - 用途：当独立矩阵是在若干实验之后才建立，或某次中断导致矩阵缺少历史实验记录时，从 `runtime_data/stock_selector_quality_repair_history/*.json` 重建矩阵。
  - 边界：只重建机器账本，不重新训练、不自动 adopt、不删除正式 registry。
- 独立性要求：
  - 不与 `stock_selector_quality_repair_last.json` 混用；
  - 不依赖会被覆盖的 `last.json` 恢复当前因子设计；
  - 不替代 `stock_selector_registry__global.json`，但必须能说明 registry 当前设计来自哪轮证据；
  - 即便某轮测试后忘记手工改文档，矩阵也应留下机器可读记录。
- 最小字段：
  - `current_production`：当前正式 registry 里每个 trader 吃什么 scope；
  - `current_production.shared_selector_base`：共享底座（人话：所有 trader 默认继承的训练/特征/标签基础版本）；
  - `current_production.per_trader_overrides`：个性覆盖（人话：只记录某个 trader 已验证后和共享底座不同的地方）；
  - `current_production.selector_model_matrix_by_trader`：逐 trader 模型矩阵，必须写清 `model_path / feature_scope_id / label_version / override_kinds`；
  - `active_scopes_by_trader`：当前每个 trader 生效的共享 / 个性 scope；
  - `experiment_records`：每轮实验的时间、run id、manifest、quality 证据、改动对象、生产动作；
  - `negative_factors_by_trader`：明确不适合某 trader 的因子；
  - `rejected_experiments`：已测但无明显改善、材料性负向、旧证据不足或只适合观察的实验，短期不重复跑。
  - `pending_review_experiments`：只保留材料性正向但尚未人工 adopt 的候选；已进入当前生产、`do_not_adopt`、`old_pending_evidence_insufficient`、`label_domain_evidence_weak_observe` 不得继续挂在这里。
- 人话：这是“因子设计账本”，不是“最近一次测试成绩单”；项目丢失或某次 adopt 中断时，应优先用它恢复 LGBM trader 因子设计。

## 4. 当前正式因子状态

- `shared_scope_all_traders`
  - 当前职责：所有 trader 默认共享的基础因子范围。
  - 当前状态：继续作为 `stable / opportunistic / explorer` 默认 feature scope；其中 `opportunistic` 仍继承共享 feature scope，但已使用自己的 `opportunistic_style_horizon_weighting_v1` 标签版本。
- `trend_minus_legacy_noise_keep_core_v1`
  - 当前职责：`trend` 个性因子范围。
  - 因子改动：排除 `gap_up_freq_20d / long_upper_shadow_freq_20d / long_lower_shadow_freq_20d / turnover_spike_freq_20d / return_skew_20d`。
  - 业务解释：保留趋势骨架因子，降低跳空、长影线、换手尖峰、偏度噪声对 trend 的干扰。
  - 当前状态：已验证改善，已进入 `trend` 个性因子，并继续保留在当前正式 selector registry。
  - 当前正式版本：`lgbm_ranker__2026-04-23__selector_explorer_repair_horizon_confirmation_v1_targeted_adopt_20260424_091051`。
  - 当前正式 registry：`runtime_data/stock_selector_registry__global.json`。
  - 当前正式 manifest：`runtime_data/stock_selection_lgbm_ranker/2026-04-23_lgbm_ranker_manifest__selector_quality_repair__moe_train_20260424_081520.json`。
- `opportunistic_style_horizon_weighting_v1`
  - 当前职责：`opportunistic` 个性标签版本。
  - 标签改动：按机会型 trader 的 `5d / 10d / 20d / 60d` 风格权重重定义收益与回撤惩罚。
  - 业务解释：保留短中期弹性，但避免把 20d/60d 深回撤或终点大亏的高波动票推到真钱前排。
  - 当前状态：已有同窗口 paired control 强正向，已通过 targeted adopt 接入 `opportunistic` 生产；当前正式状态下 `stable` 已切到 S7 `stable_return_first_compounding_v1` 个性标签版本，`explorer` 已切到 `explorer_repair_horizon_confirmation_v1` 个性标签版本，`trend` 保持既有配置。
  - 当前正式版本：`lgbm_ranker__2026-04-23__selector_explorer_repair_horizon_confirmation_v1_targeted_adopt_20260424_091051`。
  - 当前正式 registry：`runtime_data/stock_selector_registry__global.json`。
  - 当前正式 manifest：`runtime_data/stock_selection_lgbm_ranker/2026-04-23_lgbm_ranker_manifest__selector_quality_repair__moe_train_20260424_081520.json`。
- `explorer_repair_horizon_confirmation_v1`
  - 当前职责：`explorer` 个性标签版本。
  - 标签改动：按修复探索型 trader 的 `10d / 20d / 60d` 连续确认逻辑重定义收益与风险惩罚，弱化纯 `5d` 弹一下的假修复。
  - 业务解释：优先把“错杀后开始修复、并且后续能跟随”的票推到真钱前排，减少追逐纯短期波动反弹。
  - 当前状态：已完成同窗口 paired control 强正向，并于 `2026-04-24` 通过 targeted adopt 接入 `explorer` 生产；本次只替换 `explorer`，`stable / trend / opportunistic` 继续继承 adopt 前生产模型与配置。
  - 当前正式版本：`lgbm_ranker__2026-04-23__selector_explorer_repair_horizon_confirmation_v1_targeted_adopt_20260424_091051`。
  - 当前正式 registry：`runtime_data/stock_selector_registry__global.json`。
  - 当前正式 manifest：`runtime_data/stock_selection_lgbm_ranker/2026-04-23_lgbm_ranker_manifest__selector_quality_repair__moe_train_20260424_081520.json`。
  - 前排复盘摘要：最近 `20` 个 val 日里，candidate 与 baseline 前 `10` 平均重合 `0/10`；新增前排股票平均 `10d/20d/60d` 收益为 `+0.0649 / +0.0975 / +0.2490`，明显优于 baseline 被挤出票的 `-0.0592 / -0.1312 / -0.1690`，且 `20d/60d` 平均最大回撤从 `0.2129 / 0.3042` 明显降到 `0.0991 / 0.1797`。
  - 高频换入：`600549.SH / 600362.SH / 601899.SH / 000807.SZ / 603993.SH / 600522.SH`。
  - 高频换出：`300391.SZ / 300029.SZ / 601390.SH / 605081.SH / 601868.SH / 688184.SH / 920305.BJ`。
  - 成功模板：`explorer` 更适合“多周期连续修复确认 + 中期回撤更浅”的排序方向，不适合继续围绕单一 `5d` 反弹或简单删因子反复重跑。

## 5. 实验记录

| 实验ID | 日期 | 改动 | 受益 trader | 无变化 trader | 负面 trader | 结论 | 生产动作 |
|---|---:|---|---|---|---|---|---|
| `pair_20260416_fscope_t_retry_20260416_1958` | 2026-04-16 | `FScope-T`: `trend` 排除 5 个历史高噪声旧股性因子，保留趋势骨架因子 | `trend`：综合总分 `-0.0187 -> +0.0102`，加权 top10 `-0.0540 -> +0.0429`，5d/10d/20d/60d 全部改善 | `stable / opportunistic / explorer` 分数完全不变 | 无 | `per_trader_scope`：纳入 `trend` 个性因子 | 已写入正式 selector registry，其他 trader 继续共享 scope |
| `FScope-E` | 2026-04-21 | `explorer` 删除 `amplitude_mean_20d` | 无 | 无 | `explorer`：paired control 为负，旧 pending 若缺 baseline/final_score/frozen quality delta 统一视为旧证据不足 | `old_pending_evidence_insufficient / rejected_do_not_adopt` | 不 adopt；不再重复“简单删 amplitude” |
| `FScope-O` | 2026-04-21 | `opportunistic` 删除 `amplitude_mean_20d` | 无 | 无 | `opportunistic`：paired control 为负 | `rejected_do_not_adopt` | 不 adopt；不再重复“简单删 amplitude” |
| `label_e_repair_tail_guard_008` | 2026-04-22 | `explorer` 修复尾部阈值标签 | 无 | 无 | `explorer`：最新复核口径未形成改善 | `rejected_do_not_adopt` | 不 adopt；不得继续作为轻量修法重复跑 |
| `label_o_tail_guard_007` | 2026-04-22 | `opportunistic` 尾部风险阈值标签 | 无 | 无 | `opportunistic`：加权 top10 `-0.0241 -> -0.0383`，delta=`-0.0142` | `rejected_do_not_adopt` | 不 adopt；不得继续作为轻量修法重复跑 |
| `selector_opportunistic_executable_quality_breakout_v1` | 2026-04-22 | `opportunistic` 可执行突破质量标签 | 无 | 无 | `opportunistic`：加权 top10 `-0.0241 -> -0.0459`，delta=`-0.0218`；综合分 `-0.0074 -> -0.0175`，delta=`-0.0101` | `rejected_do_not_adopt` | 不 adopt；不得继续按同标签域思路重复跑 |
| `selector_opportunistic_front_row_drawdown_guard_v1` | 2026-04-23 | `opportunistic` 前排回撤防守标签 | 无 | 无 | `opportunistic`：加权 top10 `-0.0241 -> -0.0662`，综合分 `-0.0074 -> -0.0317`；新增票 `20d=-0.1709 / 60d=-0.2843` 明显差于被挤出票 | `rejected_do_not_adopt` | 不 adopt；不再作为默认下一假设 |
| `pair_20260423_selector_opportunistic_style_horizon_weighting_v1_research` | 2026-04-23 | `opportunistic` 多周期风格标签权重 | `opportunistic`：加权 top10 `-0.0241 -> +0.1027`，综合分 `-0.0074 -> +0.0535` | `stable / trend / explorer` 不作为本轮目标 | 无 | `per_trader_label_version`：纳入 `opportunistic` 个性标签版本 | 已 targeted adopt 到正式 registry，只替换 `opportunistic`，保留其他 trader 生产模型 |
| `pair_20260423_selector_stable_compounding_quality_floor_v1_priority_repair` | 2026-04-23 | `stable` 多周期复利收益地板标签 | `stable`：加权 top10 `0.0405 -> 0.0545`，综合分 `0.0020 -> 0.0383`，两项都属材料性正向 | `trend / opportunistic / explorer` 保持既有生产模型与配置 | 无 | `per_trader_label_version`：纳入 `stable` 个性标签版本 | 已 targeted adopt 到正式 registry，只替换 `stable`，保留其他 trader 生产模型 |
| `selector_stable_compounding_consistency_v1` | 2026-04-23 | `stable` 中长复利一致性标签 | 无 | 无 | `stable`：`delta_weighted_top10_avg_return=-0.0259`、`delta_weighted_total_score=+0.0094`；新增票 `20d=-0.0058 / 60d=+0.0505` 弱于被挤出票 `20d=+0.0210 / 60d=+0.0759` | `rejected_do_not_adopt` | 不 adopt；不得重复跑同 preset |
| `selector_stable_drawdown_aware_compounding_quality_v2` | 2026-04-24 | `stable` 回撤感知复利质量复测 | 无 | 混合信号：综合分改善 | `stable`：加权 top10 `0.0581 -> 0.0545`，delta=`-0.0036`；5d/10d/20d 前排收益变差，仅 60d 与回撤侧改善 | `mixed_negative_do_not_adopt` | 不 adopt；视为复测证据，不新增正式标签 |
| `selector_stable_short_mid_confirmation_floor_v1` | 2026-04-25 | `stable` 短中期确认地板标签 | 无 | 无 | 未作为最终默认候选继续推进；被后续 S5/S6 语义替代，旧设计不得再占用下一轮默认训练入口 | `superseded_do_not_repeat_as_default` | 保留为历史设计/工程候选，不再作为默认下一候选 |
| `pair_20260425_selector_stable_s5_high_certainty_v1` | 2026-04-25 | `stable` 高确定性交易质量标签 | 无 | 无 | `stable`：加权 top10 `0.0405 -> -0.0121`，综合分 `0.0020 -> -0.0053`，top10 正收益率在 5d/10d/20d/60d 均下降 | `rejected_do_not_adopt`：少亏但不赚钱，未做成高确定性小赚 | 不 adopt；不再作为默认下一候选；该结论仍有效，正式 stable 后续已由 S7 替换 |
| `pair_20260425_selector_stable_s6_positive_rate_return_floor_v1` | 2026-04-25 | `stable` 正收益率 + 收益地板 + 风险约束标签 | 无 | 无 | `stable`：加权 top10 `0.0716 -> -0.0280`，综合分 `0.0113 -> -0.0134`；新增前排票 5d/10d/20d/60d 平均收益均为负 | `rejected_do_not_adopt`：把 baseline 赚钱票换成弱票；加速链路有效但不是 adopt 证据 | 不 adopt；不再作为默认下一候选；后续 stable 标签题进入维护/观察，除非先有非同质化新证据 |
| `pair_20260426_selector_stable_s7_return_first_compounding_v1` | 2026-04-26 | `stable` 收益优先复利标签，取消 S5/S6 收益封顶并降低风险惩罚 | `stable`：加权 top10 `0.0726 -> 0.2029`，delta=`+0.1303`；综合分 `0.0115 -> 0.0783`，delta=`+0.0669` | 无 | 风险代价：新增票 5d/10d 平均收益弱于被挤出票，20d/60d 明显更强；5d/10d/20d 最大回撤略变深，60d 回撤略改善 | `targeted_adopted`：已人工显式 targeted adopt 到正式 `stable`，只替换 stable，非目标 trader 继承 adopt 前生产模型 | 已 adopt；下一步看 post-adopt stock_selection / promotion_evidence 是否读到新 registry，replay 仍只是可选降风险复核，不是硬前置 |
| `pair_20260426_selector_stable_s8_mid_short_return_confirmation_v1` | 2026-04-26 | `stable` 10d/20d 中短期确认标签 | `stable`：综合分 `0.0115 -> 0.0189`，delta=`+0.0074` | 加权 top10 `0.0726 -> 0.0740`，delta=`+0.0013`，属于噪音带 | 无 | `observe_not_primary_candidate`：换票后 5d/20d 小幅更好、10d/60d 小幅更弱，但回撤全周期变浅 | 不 adopt；可作为保守备选或 S7 风险对照，不作为第一候选 |
| `pair_20260426_selector_stable_s9_profit_capture_no_cap_v1` | 2026-04-26 | `stable` 不封顶收益捕获标签 | 无 | 无 | 本轮没有形成有效 paired-control：baseline 首次 `shared_dataset_build_incomplete`，补跑 `stock_behavior_preflight_failed`，candidate 报 `paired_control_baseline_missing` | `engineering_incomplete_not_business_negative`：不能把它记成参数证伪 | 暂停 S9；等数据 preflight 恢复后如仍需要，再用新独立 run_id 重跑 |
| `v7_sector_resonance_candidate` | 2026-05-01 | 共享 feature set 候选：在正式 V6 基础上追加 `sector_heat_resonance_*` 候选列，只通过 `--retrain-feature-set-experiment v7_sector_resonance_candidate` 进入 paired-control；本轮锁 `max_date=20260423`，run_id=`pair_20260501_selector_v7_sector_resonance_candidate_mx20260423_v1` | 4 个 trader 未形成材料性正向：`stable/trend/opportunistic` 加权 top10 delta=`0`；`explorer` 加权 top10 `-0.05729451 -> -0.05738069`，delta=`-0.00008618` | `stable/trend/opportunistic` top10 完全不换票；`explorer` 70 个验证日仅 1 次换票，新增票 `603056.SH` 的 5d/10d/20d/60d 全弱于被挤出票 `600193.SH` | 综合分只有微小噪音：`stable +0.00000022`、`trend -0.00000669`、`opportunistic -0.00004090`、`explorer +0.00001243`；不足以证明更会赚钱 | `tested_no_material_improvement_do_not_adopt`：paired-control 已跑通，但没有改善 selector 前排赚钱质量，且 explorer 换票方向偏弱 | 不 adopt；不写 selector registry；默认正式特征集仍是 `stock_selection_features_v6_sector_top3`；除非出现新假设或新数据窗口反证，否则不作为默认下一候选 |
| `pair_s4_large_order_flow_stable_only_v1_20260423` | 2026-05-01 | S4 大单资金流候选：`stock_selection_features_v8_large_order_flow_candidate`，只让 `stable` 使用 `stable_large_order_flow_candidate_v1`，非目标 trader 强制共享 scope 做公平对照 | `stable`：同窗口 paired-control 显示 5d/10d/20d/60d Top10 平均收益、正收益率与回撤侧均改善，风格加权 top10 `-0.0971 -> -0.0561` | `trend / opportunistic / explorer` 不作为本轮目标 | 2026-05-02 人工尝试 targeted adopt 时发现 candidate manifest 会同时把 `stable` 标签从 S7 `stable_return_first_compounding_v1` 回退到旧 `quality_guard_v2_h12`，不是“只加 S4 个性因子”的纯变更 | `positive_but_impure_factor_adopt_blocked`：S4 因子方向可继续研究，但当前 manifest 不允许直接正式 adopt | 已用 S7 manifest 立即恢复正式 stable；当前正式 registry 仍是 `lgbm_ranker__2026-04-26__selector_quality_repair__lgbm_train_20260426_023300`。若要 adopt S4，必须在 S7 stable 标签口径下重训/复验新的 pure-factor manifest |
| `pair_20260423_selector_explorer_repair_horizon_confirmation_v1_priority_repair` | 2026-04-23 | `explorer` 多周期修复确认标签 | `explorer`：加权 top10 `-0.0650 -> +0.1129`，综合分 `-0.0163 -> +0.0520`，两项都属材料性正向 | `stable / trend / opportunistic` 保持 adopt 前生产模型与配置 | 无 | `per_trader_label_version`：纳入 `explorer` 个性标签版本 | 已 targeted adopt 到正式 registry，只替换 `explorer`，保留其他 trader 生产模型 |
| `pair_20260423_fscope_s_priority_repair` | 2026-04-23 | `FScope-S`: `stable` 排除 `crash_tail_ratio_20d` | 无 | 无 | `stable`：加权 top10 `+0.0414 -> -0.1101`，综合分 `+0.0075 -> -0.0296`，且两项都属材料性负向 | `rejected_do_not_adopt`：修复数据完整性并锁同窗口后，正式证伪 | 不 adopt；不再重复跑同 preset；下一步改做更贴合 `stable` 复利/稳回撤的标签假设 |

## 5.1 当前待修优先级（2026-04-22）

- 我们想做什么：继续修 `explorer / opportunistic` 的上游选股题目，但不再重复旧的“直接删 amplitude”方案，也不把已证伪的标签阈值方案继续当候选。
- 为什么要做：门禁现在已经改成按 trader 风格加权看真钱层，但如果股票池本身给错题，门禁放宽也只是“更公平地看到弱点”，不会自动让 trader 更会赚钱。
- 怎么判断有没有用：看 `formal_evidence_summary.responsibility_layer_1_capability_handoff.tested_selector_repair_pair_reviews` 是否能写清“哪条路线已测、能不能 adopt、下一步是否需要换新假设”。
- 当前固定结论：
  - `trend`：`FScope-T` 已证实有效，已进入正式个性因子。
  - `explorer`：旧 `FScope-E`（删除 `amplitude_mean_20d`）在 paired control 下为负，不 adopt。
  - `opportunistic`：旧 `FScope-O`（删除 `amplitude_mean_20d`）在 paired control 下为负，不 adopt。
  - `stable`：`FScope-S / stable_minus_crash_tail_v2` 在修复 `shared_dataset_build_incomplete` 后按同窗口公平复跑，`weighted_top10_avg_return / weighted_total_score` 都材料性转负，正式记为已证伪，不 adopt，不再重复跑同 preset。
  - 人话：说明 `amplitude_mean_20d` 对 `explorer / opportunistic` 不是“简单删掉就更好”，它大概率仍有识别机会票/修复票的价值。
- 当前标签路线复核：
  - `explorer`：`label_e_repair_tail_guard_008` 已完成 paired control；最新复核口径下 `explorer` 加权 top10 未改善，不 adopt。
  - `opportunistic`：`label_o_tail_guard_007` 已完成 paired control；`opportunistic` 加权 top10 从 `-0.0241` 变为 `-0.0383`，delta=`-0.0142`，不 adopt。
  - 统一纪律：这些 `label_domain`（老师信号实验，人话：先改“模型学什么题”，不改“它看到哪些原料”）结果只作为证据留痕，不得静默接入正式 selector registry。
- 已用统一入口：
  - `tools/run_stock_selector_quality_repair.py --retrain-trader-label-domain-experiment label_e_repair_tail_guard_008`
  - `tools/run_stock_selector_quality_repair.py --retrain-trader-label-domain-experiment label_o_tail_guard_007`
  - 人话：以后 `explorer / opportunistic` 再看到“旧删 amplitude 为负”，不能再直接重复这两条标签阈值实验；应先提出新的风格题假设，再走 paired control。
- 下一组假设（按当前证据分层）：
  - `explorer`：`selector_explorer_repair_horizon_confirmation_v1`
    - 我们想做什么：让 `explorer` 更会找“错杀后开始修复、但还没过热”的票。
    - 为什么要做：旧 `selector_explorer_repair_confirmation_v1` 只在前排收益上出现很弱改善，综合分没有材料性提升，说明继续只调单周期 `structural_repair_v1` 的尾部阈值和 epsilon 收益有限；下一步要改成多周期修复确认，弱化纯 5d 弹一下的假修复。
    - 怎么判断有没有用：paired control 下 `explorer` 的 `weighted_top10_avg_return / weighted_total_score` 至少明显少负，且新增前排股票的 `20d / 60d` 平均收益不弱于 baseline 被挤出票。
    - 当前实现与证据状态：`tools/run_stock_selector_quality_repair.py --retrain-trader-label-domain-experiment selector_explorer_repair_horizon_confirmation_v1` 已落成 formal preset 草案；旧 `selector_explorer_repair_confirmation_v1` 仅保留为弱证据复盘入口，不再作为默认下一题。旧 `FScope-E` pending 若缺 baseline/final_score/frozen quality delta，报告必须标 `old_pending_evidence_insufficient`，不得继续卡在泛化的 `pending_review`。
  - `opportunistic` 已证伪路线：`selector_opportunistic_front_row_drawdown_guard_v1`
    - 我们想做什么：原本想让 `opportunistic` 少把“短期像突破、后面深回撤或终点大亏”的票排进前 10。
    - 为什么没通过：paired control 下 `weighted_top10_avg_return` 从 `-0.0241` 变到 `-0.0662`，`weighted_total_score` 从 `-0.0074` 变到 `-0.0317`；最新 20 个 val 日里 candidate 前 10 平均只和 baseline 重合 `1.05/10`，新增票平均 `20d=-0.1709 / 60d=-0.2843`，明显差于 baseline 被挤出票的 `20d=-0.0966 / 60d=-0.0598`。
    - 怎么判断有没有用：本轮已经判断“没有用”，证据固定看 `runtime_data/tmp/opportunistic_pair_top10_diff_sample_20260422_front_row.json` 与 paired control frozen quality history。
    - 当前状态：保留为历史可复盘 preset，但不得再作为下一条默认训练入口。
  - `opportunistic` 已 adopt 个性标签：`selector_opportunistic_style_horizon_weighting_v1`
    - 我们想做什么：按机会型 trader 的 `5d / 10d / 20d / 60d` 风格权重重做标签，让短中期弹性有奖励，但对 20d/60d 深回撤、终点大亏、北交所/小票高波动轮动做显式约束。
    - 为什么要做：前两条已证伪路线都说明，光靠“更像突破”或“前排深回撤惩罚”都可能把真钱前排带向错误的高波动小票；机会型 trader 真正要的是贴合风格的时间维度收益结构。
    - 怎么判断有没有用：当前已用 paired control 证明强正向；后续看正式 registry 是否只替换 `opportunistic`，以及回放/周度读板中该 trader 的前排收益是否继续不退化。
    - 设计权重：收益权重暂定 `5d=0.30 / 10d=0.35 / 20d=0.25 / 60d=0.10`；回撤惩罚暂定 `20d=0.45 / 60d=0.55`；终点大亏惩罚暂定 `20d=0.40 / 60d=0.60`。
    - 硬风险线：`20d_return < -0.12`、`60d_return < -0.20`、`20d_max_drawdown > 0.25` 或 `60d_max_drawdown > 0.35` 时，不允许被高 `5d/10d` 弹性完全抵消。
    - 实现边界：已从研究态推进为正式 preset 并 targeted adopt；后续不得重复跑同口径 formal paired control，除非训练代码、样本窗口或数据源发生实质变化。
  - `stable` 已证伪标签：`selector_stable_compounding_consistency_v1`
    - 我们想做什么：原本想把 `stable` 的老师标签改成更偏“20d/60d 持续为正、回撤较浅、终点不大亏、收益更平滑”的复利型题目，而不是继续靠简单删单个因子。
    - 为什么要做：`stable` 真正想赚的是中长稳收益；如果只是删一个 `crash_tail_ratio_20d`，很容易把该赚的稳健票也一起删掉，最后真钱前排反而更差。
    - 怎么判断有没有用：本轮已经判断“没有用”，固定看 `runtime_data/stock_selector_quality_repair_history/2026-04-23__selector_quality_repair__20260423T140759Z.json` 与 `runtime_data/tmp/stable_pair_top10_diff_sample_20260423.json`。
    - 当前状态：paired control 已完成，但 `stable weighted_top10_avg_return=-0.0259`、`weighted_total_score=+0.0094`，且最近 20 个 val 日前 10 平均只重合 `0.05/10`；candidate 新增前排股票平均 `20d=-0.0058 / 60d=+0.0505`，弱于 baseline 被挤出票的 `20d=+0.0210 / 60d=+0.0759`。人话：这条题把前排几乎整排换成了“更平但更弱”的票，只能 `do_not_adopt`，且不得重复跑同 preset。
  - `stable` 已证伪标签：`selector_stable_high_certainty_trade_quality_v1`
    - 我们想做什么：原本想让 `stable` 更像“高确定性、小赚、少亏、尾部风险小”的交易风格。
    - 为什么没通过：paired control 下 `weighted_top10_avg_return=0.0405 -> -0.0121`、`weighted_total_score=0.0020 -> -0.0053`，且 `5d/10d/20d/60d` 前排正收益率全部下降。
    - 怎么判断有没有用：本轮已经判断“没有用”，固定看 `runtime_data/stock_selection_quality_history/2026-04-25_stock_selection_quality__selector_quality_repair__moe_train_20260425_082642.json` 与 paired-control repair history。
    - 当前状态：`negative / do_not_adopt / do_not_repeat_as_default_candidate`；不得再作为默认下一候选。
  - `stable` 已证伪标签：`selector_stable_positive_rate_return_floor_v1`
    - 我们想做什么：原本想把“正收益率 / 收益地板 / 尾部风险”三者同时写进 stable 标签，避免 S5 只学会少亏。
    - 为什么没通过：paired control 下 `weighted_top10_avg_return=0.0716 -> -0.0280`、`weighted_total_score=0.0113 -> -0.0134`；换票诊断显示 candidate 新增前排票 `5d/10d/20d/60d` 平均收益均为负，明显弱于 baseline 被挤出票。
    - 怎么判断有没有用：本轮已经判断“没有用”，固定看 `runtime_data/stock_selection_quality_history/2026-04-25_stock_selection_quality__selector_quality_repair__lgbm_train_20260425_121736.json` 与 `temp/stable_s6_pair_top10_symbol_diff.json`。
    - 当前状态：`negative / do_not_adopt / do_not_repeat_as_default_candidate`；加速链路有效，但只能作为后续 paired-control 基础设施，不是 S6 adopt 证据。

## 6. 不重复测试规则

- `FScope-T / trend_minus_legacy_noise_keep_core_v1` 已证明对 `trend` 有益，后续不再重复问“是否只是候选”。
- `FScope-S / stable_minus_crash_tail_v2` 已在修复完整性并锁同窗口后正式证伪；除非先改业务假设或标签语义，否则不得继续重复跑同 preset。
- `selector_stable_compounding_consistency_v1` 已完成 paired control 且证明会把 `stable` 前排几乎整排换成更弱的票；除非先改收益地板语义或标签结构，否则不得重复跑同 preset。
- `selector_stable_high_certainty_trade_quality_v1` 已完成 paired control 且证明会降低 stable 前排赚钱概率和平均收益；不得继续作为默认下一候选。
- `selector_stable_positive_rate_return_floor_v1` 已完成 paired control 且证明会把 baseline 赚钱票换成弱票；不得继续作为默认下一候选。加速命中只能证明工程效率改善，不能抵消业务负向。
- `selector_stable_return_first_compounding_v1` 已取得材料性正向，并已人工显式 targeted adopt 到正式 `stable`；本次只替换 `stable`，非目标 trader 继续继承 adopt 前生产模型。若人工担心 5d/10d 早期风险，可选补隔离 replay（回放，人话：用历史计划模拟真实交易结果），但 replay 不是 paired-control 正向后的硬前置。
- `selector_stable_mid_short_return_confirmation_v1` 只作为 S7 的保守风险对照；因加权 top10 改善接近噪音，不应优先 adopt。
- `selector_stable_profit_capture_no_cap_v1` 当前是工程未完成，不是业务证伪；未补出有效 baseline 前，不得参与方案排序。
- `v7_sector_resonance_candidate` 已完成一次锁 `20260423` 的独立 paired-control，小窗口没有材料性正向，且 `explorer` 唯一换票方向偏弱；不得作为正式特征集、不得写 registry、不得和 label / feature scope preset 混跑，除非先提出新假设或新窗口反证。
- `pair_s4_large_order_flow_stable_only_v1_20260423` 虽然在 stable-only paired-control 中出现正向，但 2026-05-02 的人工 adopt 尝试证明现有 manifest 会把 stable 标签回退到旧 `quality_guard_v2_h12`；因此它不能当作“纯 S4 stable 个性因子”直接 adopt。下一步只能重训 S7 标签 + S4 因子的 pure-factor manifest，再重新看 paired-control。
- paired-control baseline 保护已补：candidate 重训或 manifest-only adopt 前会检查同组 `baseline_shared` 是否成功、manifest/quality 是否可读、final score 是否为空；不满足则 fail-fast，不再让候选在缺基线时继续消耗长跑资源。
- `stable` 下一组只允许跑非同质化 paired-control：
  - `selector_stable_return_first_compounding_v1`：收益优先复利标签，取消 S5/S6 的收益封顶，降低回撤 / 终点亏损惩罚，只阻断明显亏损或深回撤路径。
  - `selector_stable_mid_short_return_confirmation_v1`：中短期确认标签，把 10d/20d 放在主位，避免只靠 60d 后验好看但短中期已经走弱的票。
  - `selector_stable_profit_capture_no_cap_v1`：不封顶收益捕获标签，允许回撤可控的大赢家胜过过度平滑的小收益票。
  - 验收：三组必须各自使用独立 `paired_control_run_id`，跑完记录 baseline / candidate manifest、`weighted_top10_avg_return`、`weighted_total_score`、top10 正收益率、换票诊断；任何一组负向不得拿“更安全”包装成赚钱改善。
- `FScope-O / FScope-E` 的“直接删 `amplitude_mean_20d`”已被 paired control 证伪，后续不再重复跑同 preset；除非先出现新的反证，否则默认转去对应 `label_domain` 实验。
- `label_e_repair_tail_guard_008 / label_o_tail_guard_007` 已被当前 paired control 证实不能直接 adopt；除非先改假设或补更强反证，否则不得把它们继续当“下一条轻量修法”重复跑。
- `selector_opportunistic_executable_quality_breakout_v1` 已被当前 paired control 证实不能直接 adopt；除非先补强反证，否则不得重复作为 `opportunistic` 下一假设。
- 若要复测，只能用于确认“是否继续保持生产效果”或“是否升级共享因子”，不能当成从零开始的重复实验。
- 若未来发现该 scope 在生产或回放中退化，应记录新实验，不直接覆盖本结论。

## 7. 阶段化评价与平台期

- 我们想做什么：把 selector 因子/标签实验的评价标准，从“每轮都要把分数继续抬高”改成“先修弱点，再看稳定，最后允许进入平台期”。
- 为什么要做：真实炒股里，模型和因子不可能无限提高同一个分数；若硬要求每轮继续创新高，最容易把实验做成历史窗口刷分，而不是提高未来赚钱能力。
- 怎么判断有没有用：每轮实验都必须说明当前属于 `修复阶段 / 增强阶段 / 维护阶段` 哪一档，并说明是否已经接近平台期。
- 当前固定标准：
  - `修复阶段`：目标 trader 还明显偏弱时，首要目标是把 `weighted_top10_avg_return / weighted_total_score` 从明显负面修到可接受区间。
  - `增强阶段`：目标 trader 已脱离明显弱组后，再看是否还有稳定、可重复、超过噪音的边际改善。
  - `维护阶段`：若连续数轮新增修法只带来很小改善，或改善幅度接近噪音，就转入维护，不再要求继续抬高同一个分数。
- 当前统一通过标准：
  - 不是“必须永远提高某个数值”；
  - 而是“是否修复当前主要弱点 + 是否超过噪音 + 是否在独立确认里仍成立 + 是否没有带来新伤害”。
- 当前平台期停止条件：
  - 目标 trader 已脱离当前 tail weakest group，且 `weighted_top10_avg_return` 不再明显为负；
  - 连续两轮新增修法只有很小改善，接近噪音；
  - 或继续投入该线的收益，已经不如推进别的主线工作项。
- 人话：以后这张账本不鼓励“为了把分数再抬一点点而无限做实验”，而是鼓励“修到够用、修到稳定、到了平台期就先停”。
