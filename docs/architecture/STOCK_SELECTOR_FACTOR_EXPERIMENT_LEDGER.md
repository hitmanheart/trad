文件路径：docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md
文件名：STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md
文件职责：记录 LGBM selector 共享因子 / trader 个性因子 / 标签实验的当前结论、禁止重复规则和机器矩阵入口。

# Stock Selector 因子实验账本

## 1. 当前目标

- 目标：把 LGBM 选股能力沉淀为`共享底座 + trader 个性覆盖`。
- 赚钱收益：不同 trader 的赚钱风格不同；把所有 trader 强行喂同一套因子或标签，容易让某些 trader 吃错题，拖累前排股票质量。
- 验收口径：每轮 selector 实验必须落到 `shared_scope / per_trader_scope / per_trader_label_version / rejected / negative_for_trader / observe_not_primary_candidate` 之一，并同步机器矩阵。
- 文档边界：
  - 本文件只保留当前可执行结论、关键历史红线和不重复测试规则。
  - 单次训练长日志、换票明细、完整数值流水以 runtime history、report、Git 历史为准。
  - `README.md`、`PROJECT_CONTRACTS.md`、`MODEL_VERSION_REGISTRY.md` 只保留入口和当前正式摘要。

## 2. 固定晋级规则

- `shared_scope`：同一因子改动对 `stable / trend / opportunistic / explorer` 全部有益，才能进入共享因子。
- `per_trader_scope`：同一因子改动只对 `1~3` 个 trader 有益，只进入这些 trader 的个性因子。
- `per_trader_label_version`：标签语义只对某个 trader 有益时，只替换该 trader 标签版本。
- `negative_for_trader`：对某个 trader 负面，禁止给该 trader 使用。
- `rejected`：无明显改善或材料性负向，记录为已测无效，短期不重复跑同 preset。
- `observe_not_primary_candidate`：有小幅或噪音带正向，但不足以正式 adopt。
- `profitability_gate`：只做整体股票池健康提示；不一票否决已通过正式配对验证的 per-trader 个性因子。
- `registry_action`：已验证的共享因子或个性覆盖，通过 `runtime_data/stock_selector_registry__global.json` 小步进入生产；后续退化时用 registry history 回滚。

## 3. 固定实验流程

- 入口：`tools/run_stock_selector_quality_repair.py`
- 公平验证：使用 paired-control，同一批考题只改一个因子范围或标签语义。标签 A/B 必须继承当前正式的 trader-specific feature scope；`baseline_shared` 仅是配对基线角色名，不得把 v11.1 正式 scope 静默降回共享输入。若基线需要 formal current scope，request 必须显式声明 `scope_delta_base=formal_current`。
- 判断指标：看 `final_score_layer.by_trader[*].weighted_total_score`、top10 多周期收益、正收益率、回撤和换票方向。
- 机器矩阵：实验结论必须写入 `runtime_data/stock_selector_factor_matrix.json`。
- 生产动作：只有 `shared_scope / per_trader_scope / per_trader_label_version` 且证据足够时，才允许写正式 selector registry。
- 人话：本文给人看，机器矩阵给系统和后续 AI 恢复当前因子设计用。

## 3.1 独立机器矩阵

- 固定路径：`runtime_data/stock_selector_factor_matrix.json`
- 更新入口：`tools/run_stock_selector_quality_repair.py`
- 历史回填入口：`tools/run_stock_selector_quality_repair.py --rebuild-factor-matrix-from-history`
- 边界：
  - 只重建机器账本，不重新训练、不自动 adopt、不删除正式 registry。
  - 不与 `stock_selector_quality_repair_last.json` 混用。
  - 不替代 `runtime_data/stock_selector_registry__global.json`，但必须能解释 registry 当前设计来自哪轮证据。
- 最小字段：
  - `current_production`
  - `current_production.shared_selector_base`
  - `current_production.per_trader_overrides`
  - `current_production.selector_model_matrix_by_trader`
  - `active_scopes_by_trader`
  - `experiment_records`
  - `negative_factors_by_trader`
  - `rejected_experiments`
  - `pending_review_experiments`
- `pending_review_experiments` 只保留材料性正向但尚未人工 adopt 的候选；已进入当前生产、`do_not_adopt`、`old_pending_evidence_insufficient`、`label_domain_evidence_weak_observe` 不得继续挂在这里。

## 4. 当前正式因子 / 标签状态

- 共享底座：`shared_scope_all_traders`
  - 当前职责：所有 trader 默认共享的基础因子范围。
  - 当前状态：已作为历史底座保留；当前正式输入不再是纯 `shared_scope_all_traders`，而是 `v6` 底座上叠加结构共享字段与 trader 个性字段。
- `stock_selection_features_v11_structure_stable_heat`
  - 类型：历史正式 feature set。
  - 共享改动：四个 trader 共享 `structure_pullback_quality / structure_distribution_risk_score`。
  - 个性改动：仅 `stable` 启用 `relative_strength_20d / volume_ratio_10d`，其他 trader 默认排除。
  - 当前状态：已被 v11.1 trader-specific 正式特征集取代，保留为历史对照和回滚参照。
- `stock_selection_features_v11_1_energy_profile_trader_specific`
  - 类型：当前正式 feature set。
  - 共享改动：沿用 v11 的 `structure_pullback_quality / structure_distribution_risk_score` 共享结构底座。
  - 个性改动：`stable` 继续启用 `relative_strength_20d / volume_ratio_10d` 并排除 5 个 energy profile 字段；`trend/opportunistic/explorer` 启用 `amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend / energy_stall_risk / quiet_pullback_quality`，并排除 stable 专用热度字段。
  - 当前状态：已进入代码契约、训练默认、供给 registry 与 serving 识别；运行时 current 仍以 selector registry manifest 为准，需正式训练/adopt 后才算线上模型吃到。
- `trend_minus_legacy_noise_keep_core_v1`
  - 类型：`trend` 个性 feature scope。
  - 核心改动：排除 `gap_up_freq_20d / long_upper_shadow_freq_20d / long_lower_shadow_freq_20d / turnover_spike_freq_20d / return_skew_20d`，保留趋势骨架。
  - 当前状态：历史阶段性正向结论；已被 `2026-05-21` 的 `trend L2 targeted adopt` 正式 current 替代，不再单独作为当前 formal scope 口径。
- `label_v7_trend_retention_v2_h10` + `shared_scope_all_traders`（`L2 industry_neutral_off_all`）
  - 类型：`trend` selector-scope targeted adopt。
  - 核心改动：对 `trend` 取消行业中性标签约束，并把 `trend` 当前 formal scope 切回共享底座读法，用更干净的趋势续航样本替代过强的右侧确认偏移。
  - 当前状态：已于 `2026-05-21` targeted adopt 到 `trend` 正式生产。
- `label_v7_industry_neutral_stable_return_first_compounding_v1_h12`
  - 类型：`stable` 个性标签版本。
  - 当前状态：S7 paired-control 材料性正向，已 targeted adopt 到 `stable` 生产。
  - 边界：S8 只作保守备选；S9 工程未完成，不计业务结论。
- `label_v7_industry_neutral_stable_compounding_quality_floor_v1_h12` + `shared_scope_all_traders`
  - 类型：`stable` selector-scope targeted adopt。
  - 核心改动：把 `stable` formal scope 切到共享底座读法，并用无 override 的 candidate model 直接承接 `profit-first` 口径。
  - 当前状态：已于 `2026-05-21` targeted adopt 到 `stable` 正式生产；同日第二段代码退役已完成，`stable_selector_rerank_v4` 仅保留历史证据，不再属于运行时正式能力。
- `label_v7_industry_neutral_opportunistic_style_horizon_weighting_v1_h5`
  - 类型：`opportunistic` 个性标签版本。
  - 当前状态：已验证强正向，已 targeted adopt 到 `opportunistic` 生产。
- `label_v7_industry_neutral_explorer_repair_horizon_confirmation_v1_h5`
  - 类型：`explorer` 个性标签版本。
  - 当前状态：现行 registry `current` 与 2026-07-20 正式 manifest 一致，explorer 已 targeted adopt 本标签；旧 `structural_repair_v1` 不再是正式 current。
  - 边界：该标签族本身已使用 5/10/20/60d 多周期结果，尾缀 `h5` 不构成单独的时域差异；后续候选必须显式改变多周期收益/回撤权重或风险约束，并作 research-only paired-control，且不得自动触发 RL challenger 或覆盖 registry。
- `selector_explorer_repair_short_confirmation_v1`
  - 类型：`explorer` research-only 标签 A/B 候选。
  - 唯一变量：收益权重由正式 `5d/10d/20d/60d = 5/35/45/15` 改为 `15/35/35/15`；回撤惩罚、终点亏损惩罚、硬风险线、特征、数据窗口、训练 profile 均保持不变。
  - 旧结论（已退休）：`pair_20260721_explorer_short_confirmation_20260720_r3_split42` 只有一个成熟 test 切片（5 个信号日），其 60d 恶化不能再作为当前判断依据。
  - 最新研究结论：`explorer_short_confirmation_prequential_20260722_v3_wide_cache` 用同一冻结事实、6m 训练窗、双 embargo 与四个相邻历史考试周（2026-03-23 至 2026-04-17，共 19 个成熟信号日）复现。候选相对正式 current 标签在 5d/10d/20d/60d 的平均后验收益增量分别约 `+0.23/+0.33/+1.02/+2.12` 个百分点；Top10 的 60d 平均最大回撤约从 `47.93%` 降至 `39.72%`，最坏回撤约从 `97.64%` 降至 `64.88%`。四折共享一次宽事实扫描，后续均命中精确日期切片；candidate 标签已重新编码，未继承 baseline rank 标签。
  - 当前状态：`research_evidence_positive_not_adopted`。该结果推翻“短标签必然伤害 60d 尾部”的旧判断，但仍只是 selector research evidence，不能 `auto_adopt`、写 registry 或直接构成生产晋级。其后 explorer RL 研究的训练阶段已具备完整 25d 计划覆盖与有效决策证据，排除了“短标签只有5个成熟日所以不能训”的旧说法；但其 formal sidecar 错回退到旧 selector 历史，不能据此宣称 3 个 scratch challenger 已公平输给 incumbent。修复同源 sidecar 后，仍须保持 selector 与 RL 单变量：先以冻结 current-selector 重跑最小 paired evidence，再归因候选池到正式选入/入场的损耗并决定下一轮。
  - 2026-07-23 当前日期短确认 r2：`explorer_short_confirmation_current_20260723_r2` 的 baseline 与 candidate 都被研究编排错误强制为 `shared_scope_all_traders`，使 explorer 错读 `relative_strength_20d / volume_ratio_10d`。其 `-2.19pct` Top10 差值只可保留为非正式范围下的历史诊断，状态为 `invalid_nonformal_feature_scope`，不得否定四折 prequential 正向证据、不得作为不 adopt 或不启动后续同源验证的依据。
  - 2026-07-23 正确口径 r3：`explorer_short_confirmation_current_20260723_r3` 在 `as_of=2026-07-17`、相同 6m/1m/1m 切分、42d 衰减、LGBM 参数和 68 个实际特征列下完成配对。两侧均为 `explorer_v11_1_structure_plus_energy_v1`，且均排除 stable 专用热度字段；唯一变量为标签版本。candidate 的加权 Top10 后验从 `-0.53%` 升至 `+0.43%`，增量 `+0.96pct`；加权综合分从 `-0.47%` 升至 `-0.04%`，增量 `+0.42pct`，均超过材料性阈值。
  - 2026-07-23 r3 同源计划层反证：两侧各用自己的冻结 manifest 重建 `2026-06-12` 至 `2026-07-17` 25 个交易日快照，并用同一冻结 RL registry、20 万研究种子账户、`equal_seat` 和 formal-current 计划链回放。candidate 虽把非 HOLD 活跃日从 baseline 的 `15` 增至 `20`，但双方其余 HOLD 日仍是有效策略决策；费后计划收益为 `-1.53%`、最大回撤 `-1.78%`，差于 baseline 的 `-1.22%`、`-1.44%`，因此 baseline 可作为同窗正式对照，足以否定 candidate 的正向传导。机会边界同样反对 candidate：oracle 仅作不可交易上界，candidate/baseline 为 `45.31%/48.79%`；formal selected fixed-hold 为 `-11.41%/-6.93%`；formal signal clone 为 `-7.02%/-3.83%`；capture rate 为 `-15.49%/-7.84%`。这表明候选集合本身已变弱，不是单纯下游压制。状态改为 `rejected_same_window_plan_layer`：不得 adopt、写 registry、据此启动 explorer RL 或原样重跑；未来仅在新市场窗口或出现不同机制性假设时，才可再做新的单变量对照。
- `selector_explorer_repair_max20_confirmation_v1`
  - 类型：`explorer` research-only 最大20日标签候选；不属于旧短标签的原样重跑。
  - 唯一机制变化：正式标签的 5d/10d/20d 收益、10d/20d 回撤、终点亏损和硬风险项按原相对比例保留，60d 的全部组成项退出；特征、6个月滚动窗、42交易日衰减、LGBM 参数和候选池口径不变，最长标签 horizon 为20日。
  - 先行 no-write 线索：同一批18个成熟交易日、3,547条 explorer 真实候选上，移除60日语义后标签对 H5/H20 的日内排序相关性与前排 H5 正收益率明显改善；该结果只支持进入四折 prequential paired-control，不构成 adopt、registry 写入或 RL 启动证据。
  - 当前状态：`research_hypothesis_pending_prequential_oos`。必须使用现有 research-only preset 入口，`auto_adopt=false`；只有 selector OOS 结构性通过后，才允许冻结双方各自同源候选池进入 formal 计划层传导验证。
- `cg_opportunistic_lowvol_momentum_research_20260726`
  - 类型：`opportunistic` 候选池 research-only 对照。
  - 唯一变量：候选生成中的 `return_20d` 与 `volatility_20d` 权重均由正式值改为 `0`；LGBM、特征集、冻结日期和其余候选规则不变。
  - 证据：以 `2026-07-24` 当前 LGBM、同一 `2026-06-18` 至 `2026-07-16` 的 20 个成熟信号日、相同 25 个候选容量重放。Top10 5 日后验由 current 的 `+4.69% / 59.8%`（平均收益/正收益率）降至 `-3.07% / 36.5%`；10 日为 `-9.79% / 26.7%`，20 日为 `-27.01% / 6.0%`，尾部回撤同步恶化。
  - 当前状态：`rejected_same_window_selector_quality`。不得进入 fair25d、RL challenger 或正式 `current`；除非提出新的、不同于"同时移除短期动量和波动约束"的机制性假设，不得重复该 preset。
- 当前正式 registry：`runtime_data/stock_selector_registry__global.json`
- 当前正式矩阵：`runtime_data/stock_selector_factor_matrix.json`
- 当前正式版本读法：以 registry 的 `current` 和 metadata 为准，不以旧 manifest 文件存在状态为准。

## 5. 实验结论索引

| 实验ID | 对象 | 当前结论 | 生产动作 |
|---|---|---|---|
| `pair_20260416_fscope_t_retry_20260416_1958` | `trend` 删除 5 个历史高噪声旧股性因子 | `per_trader_scope` | 已进入 `trend` 生产 |
| `FScope-E` | `explorer` 在 current formal scope 上仅删除 `amplitude_mean_20d` | `current_retest_negative_do_not_repeat_as_default` | 历史拒绝后已按当前市场线索完成一次严格四折 prequential 复测（`explorer_fscope_e_prequential_20260723_cachefix_v7`）。四折同窗下，候选平均 5d 后验收益与相对等权超额均比 incumbent 低约 0.019 个百分点；仅一折改善，未形成结构性正向。候选保留 explorer 对 stable 专用热度字段的正式排除，实际特征差集仅为 amplitude。不得 adopt、不得据此启动 RL；只有提出不同业务假设和不同最小变量时才可重新立题。 |
| `FScope-O` | `opportunistic` 简单删除 `amplitude_mean_20d` | `rejected_do_not_adopt` | 不 adopt；不得重复简单删 amplitude |
| `pair_20260423_fscope_s_priority_repair` | `stable` 删除 `crash_tail_ratio_20d` | `rejected_do_not_adopt` | 不 adopt；不得重复同 preset |
| `label_e_repair_tail_guard_008` | `explorer` 修复尾部阈值标签 | `rejected_do_not_adopt` | 不 adopt；不得作为轻量修法重复跑 |
| `label_o_tail_guard_007` | `opportunistic` 尾部风险阈值标签 | `rejected_do_not_adopt` | 不 adopt；不得作为轻量修法重复跑 |
| `selector_opportunistic_executable_quality_breakout_v1` | `opportunistic` 可执行突破质量标签 | `rejected_do_not_adopt` | 不 adopt；不得按同标签域重复跑 |
| `selector_opportunistic_front_row_drawdown_guard_v1` | `opportunistic` 前排回撤防守标签 | `rejected_do_not_adopt` | 不 adopt；不作为默认下一假设 |
| `pair_20260423_selector_opportunistic_style_horizon_weighting_v1_research` | `opportunistic` 多周期风格标签权重 | `per_trader_label_version` | 已 targeted adopt 到 `opportunistic` |
| `pair_20260423_selector_explorer_repair_horizon_confirmation_v1_priority_repair` | `explorer` 多周期修复确认标签 | `per_trader_label_version` | 历史候选证据；2026-07-21 已核验 h5 进入正式 current，历史“未对齐”仅按当时语境理解 |
| `pair_20260702_explorer_repair_horizon_confirmation_goal` | `explorer` 多周期修复确认标签运行时补证 | `targeted_adopted_h5` | 当前多周期标签已进入正式 current；历史 fixed-pool 结果仍不能替代带真实权重或风险约束差异的标签 A/B |
| `pair_20260716_explorer_horizon_label_current_asof20260715` | `explorer` 多周期修复确认标签运行时补证 | `invalid_no_effective_label_delta` | baseline 与 candidate 的最终标签 family、industry neutral、epsilon、tail threshold 完全一致；差异只能视为训练方差，不得作正向证据或启动 RL |
| `selector_explorer_repair_short_confirmation_v1` | `explorer` 更早修复确认 | `research_evidence_positive_not_adopted` | 四折 prequential 显示短中长期后验与 60d 回撤均优于正式标签；仅作为 selector research evidence，未 adopt、未启动生产 RL |
| `explorer_short_confirmation_current_20260723_r2` | `explorer` 当前日期短确认标签 A/B | `invalid_nonformal_feature_scope` | 两侧错误使用共享 scope；保留追溯，不得用于 adopt、RL 启动或反证 |
| `explorer_short_confirmation_current_20260723_r3` | `explorer` 当前日期短确认标签 A/B | `rejected_same_window_plan_layer` | Top10 `+0.96pct`、综合分 `+0.42pct` 未传导；同源 formal 25d 与机会边界均差于 baseline，禁止 adopt/RL |
| `cg_opportunistic_lowvol_momentum_research_20260726` | `opportunistic` 同时移除 `return_20d / volatility_20d` 候选权重 | `rejected_same_window_selector_quality` | 同窗 Top10 5d `+4.69% -> -3.07%`，10d/20d 和尾部也变差；不 adopt、不跑 fair25d/RL |
| `pair_20260423_selector_stable_compounding_quality_floor_v1_priority_repair` | `stable` 多周期复利收益地板标签 | `per_trader_label_version` | 历史正向；当前正式 stable 已由 S7 替换 |
| `selector_stable_compounding_consistency_v1` | `stable` 中长复利一致性标签 | `rejected_do_not_adopt` | 不 adopt；不得重复同 preset |
| `selector_stable_drawdown_aware_compounding_quality_v2` | `stable` 回撤感知复利质量复测 | `mixed_negative_do_not_adopt` | 不 adopt |
| `selector_stable_short_mid_confirmation_floor_v1` | `stable` 短中期确认地板标签 | `superseded_do_not_repeat_as_default` | 不作为默认候选 |
| `pair_20260425_selector_stable_s5_high_certainty_v1` | `stable` 高确定性交易质量标签 | `rejected_do_not_adopt` | 不 adopt；不作为默认候选 |
| `pair_20260425_selector_stable_s6_positive_rate_return_floor_v1` | `stable` 正收益率 + 收益地板 + 风险约束标签 | `rejected_do_not_adopt` | 不 adopt；加速链路有效但不是 adopt 证据 |
| `pair_20260426_selector_stable_s7_return_first_compounding_v1` | `stable` 收益优先复利标签 | `targeted_adopted` | 已 targeted adopt 到 `stable` |
| `pair_20260520_stable_label_domain_compare / selector_stable_drawdown_aware_compounding_quality_v2` | `stable` candidate model + override off 正式切换 | `targeted_adopted_to_stable_current` | 已于 `2026-05-21` targeted adopt 到 `stable` 正式 current，且正式 override 已关闭 |
| `pair_20260426_selector_stable_s8_mid_short_return_confirmation_v1` | `stable` 10d/20d 中短期确认标签 | `observe_not_primary_candidate` | 不 adopt；可作 S7 风险对照 |
| `pair_20260426_selector_stable_s9_profit_capture_no_cap_v1` | `stable` 不封顶收益捕获标签 | `engineering_incomplete_not_business_negative` | 暂停；未形成业务结论 |
| `v7_sector_resonance_candidate` | 共享 feature set 候选 | `tested_no_material_improvement_do_not_adopt` | 不 adopt；当前正式为 v11，v6 仅作历史底座 |
| `selector_quality_repair__20260515T180157Z` | A 组 `relative_strength_20d / volume_ratio_10d` | `per_trader_scope_stable_only` | 只进入 `stable` 个性因子；其他 trader 禁用 |
| `selector_quality_repair__20260515T203719Z` | B 组 `structure_pullback_quality / structure_distribution_risk_score` | `shared_scope` | 进入 v11 正式共享因子 |
| `pair_20260520_trend_label_domain_compare / l2_industry_neutral_off_all` | `trend` L2 趋势续航修题 | `targeted_adopted_to_trend_current` | 已于 `2026-05-21` targeted adopt 到 `trend` 正式 current |
| `pair_s4_large_order_flow_stable_only_v1_20260423` | `stable` S4 大单资金流候选 | `positive_but_impure_factor_adopt_blocked` | 不 adopt；manifest 会回退 stable 标签 |
| `pair_s4_large_order_flow_stable_s7_pure_v1_20260423` | `stable` S4 pure-factor 复验 | `long_horizon_positive_short_mid_negative_do_not_adopt` | 不 adopt；不得继续包装 S4 材料/UI/门禁 |

## 6. 不重复测试规则

- 已 adopt 的生产覆盖：
  - `trend_minus_legacy_noise_keep_core_v1`
  - `selector_stable_return_first_compounding_v1`
  - `selector_opportunistic_style_horizon_weighting_v1`
  - `selector_explorer_repair_horizon_confirmation_v1`：已进入 explorer 正式 current；旧 `structural_repair_v1` 仅保留历史证据，不得当作线上模型。
- 已证伪或不得默认重复的路线：
  - `FScope-S / stable_minus_crash_tail_v2`
  - `FScope-O / FScope-E` 简单删 `amplitude_mean_20d`；FScope-E 已在当前市场严格复测仍未通过，除非有不同业务假设，不得重复
  - `label_e_repair_tail_guard_008`
  - `label_o_tail_guard_007`
  - `selector_opportunistic_executable_quality_breakout_v1`
  - `selector_opportunistic_front_row_drawdown_guard_v1`
  - `cg_opportunistic_lowvol_momentum_research_20260726`：不得以同时清零 `return_20d / volatility_20d` 权重的方式重复
  - `selector_stable_compounding_consistency_v1`
  - `selector_stable_drawdown_aware_compounding_quality_v2`
  - `selector_stable_short_mid_confirmation_floor_v1`
  - `selector_stable_high_certainty_trade_quality_v1`
  - `selector_stable_positive_rate_return_floor_v1`
  - `selector_explorer_repair_short_confirmation_v1`
  - `v7_sector_resonance_candidate`
  - `pair_s4_large_order_flow_stable_s7_pure_v1_20260423`
- 工程未完成不等于业务证伪：
  - `selector_stable_profit_capture_no_cap_v1` 未补出有效 baseline 前，不参与方案排序。
- S4 大单资金流当前边界：
  - stable-only 旧结果不是纯因子 adopt 证据，因为 manifest 会把 stable 标签回退。
  - S7 pure-factor 复验显示长周期有研究信号，但短中期收益和回撤代价不支持正式 adopt。
  - 若未来继续 S4，只能先提出`如何避免短中期变差`的新假设，再用独立 run_id 做只读 paired-control。
- paired-control baseline 保护：
  - candidate 重训或 manifest-only adopt 前，必须检查同组 `baseline_shared` 是否成功、manifest/quality 是否可读、final score 是否为空。
  - 不满足则 fail-fast，不继续消耗长跑资源。
- 复测边界：
  - 复测只能用于确认`生产效果是否继续成立`或`是否升级共享因子`。
  - 不得把已证伪 preset 当成从零开始的新实验重复包装。

## 7. 阶段化评价与平台期

- 修复阶段：目标 trader 明显偏弱时，先把主要弱点从明显负面修到可接受区间。
- 增强阶段：目标 trader 已脱离明显弱组后，再看是否还有稳定、超过噪音的边际改善。
- 维护阶段：连续数轮新增修法只有很小改善，或收益接近噪音，就转入维护，不再要求继续抬高同一个分数。
- 统一通过标准：
  - 是否修复当前主要弱点；
  - 是否超过噪音；
  - 是否在独立确认里仍成立；
  - 是否没有带来新的前排收益、回撤或标签回退伤害。
- 停止条件：
  - 目标 trader 已脱离当前弱组；
  - 新修法连续接近噪音；
  - 或继续投入该线的收益低于推进其他主线工作。
