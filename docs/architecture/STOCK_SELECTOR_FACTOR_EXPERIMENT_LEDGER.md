文件路径：docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md
文件名：STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md
文件职责：记录 LGBM 选股共享因子 / trader 个性因子的对比规则、晋级规则与历史实验结论，避免重复做已经验证过的因子实验。

# Stock Selector 因子实验账本

## 1. 当前目标

- 我们想做什么：把 LGBM 选股因子沉淀成“共享因子 + trader 个性因子”的组合。
- 为什么要做：不同 trader 的赚钱方式不同；只用一套共享因子容易让某些 trader 吃错题，影响真实炒股赚钱。
- 怎么判断有没有用：每轮实验必须输出 4 个 trader 分别分数，并把结论落到 `shared_scope / per_trader_scope / rejected / negative_for_trader`。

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
  - `active_scopes_by_trader`：当前每个 trader 生效的共享 / 个性 scope；
  - `experiment_records`：每轮实验的时间、run id、manifest、quality 证据、改动对象、生产动作；
  - `negative_factors_by_trader`：明确不适合某 trader 的因子；
  - `rejected_experiments`：已测但无明显改善的实验，短期不重复跑。
- 人话：这是“因子设计账本”，不是“最近一次测试成绩单”；项目丢失或某次 adopt 中断时，应优先用它恢复 LGBM trader 因子设计。

## 4. 当前正式因子状态

- `shared_scope_all_traders`
  - 当前职责：所有 trader 默认共享的基础因子范围。
  - 当前状态：继续作为 `stable / opportunistic / explorer` 默认 scope。
- `trend_minus_legacy_noise_keep_core_v1`
  - 当前职责：`trend` 个性因子范围。
  - 因子改动：排除 `gap_up_freq_20d / long_upper_shadow_freq_20d / long_lower_shadow_freq_20d / turnover_spike_freq_20d / return_skew_20d`。
  - 业务解释：保留趋势骨架因子，降低跳空、长影线、换手尖峰、偏度噪声对 trend 的干扰。
  - 当前状态：已验证改善，已进入 `trend` 个性因子，并已写入正式 selector registry。
  - 当前正式版本：`lgbm_ranker__2026-04-13__selector_quality_repair__moe_train_20260416_210150`。
  - 当前正式 registry：`runtime_data/stock_selector_registry__global.json`。
  - 当前正式 manifest：`runtime_data/stock_selection_lgbm_ranker/2026-04-13_lgbm_ranker_manifest__selector_quality_repair__moe_train_20260416_210150.json`。

## 5. 实验记录

| 实验ID | 日期 | 改动 | 受益 trader | 无变化 trader | 负面 trader | 结论 | 生产动作 |
|---|---:|---|---|---|---|---|---|
| `pair_20260416_fscope_t_retry_20260416_1958` | 2026-04-16 | `FScope-T`: `trend` 排除 5 个历史高噪声旧股性因子，保留趋势骨架因子 | `trend`：综合总分 `-0.0187 -> +0.0102`，加权 top10 `-0.0540 -> +0.0429`，5d/10d/20d/60d 全部改善 | `stable / opportunistic / explorer` 分数完全不变 | 无 | `per_trader_scope`：纳入 `trend` 个性因子 | 已写入正式 selector registry，其他 trader 继续共享 scope |

## 6. 不重复测试规则

- `FScope-T / trend_minus_legacy_noise_keep_core_v1` 已证明对 `trend` 有益，后续不再重复问“是否只是候选”。
- 若要复测，只能用于确认“是否继续保持生产效果”或“是否升级共享因子”，不能当成从零开始的重复实验。
- 若未来发现该 scope 在生产或回放中退化，应记录新实验，不直接覆盖本结论。
