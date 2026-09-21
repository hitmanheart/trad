文件路径：docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md
文件名：STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md
文件职责：记录 LGBM selector 共享因子 / trader 个性因子 / 标签实验的当前结论、禁止重复规则和机器矩阵入口。

# Stock Selector 因子实验账本

## 1. 当前目标

- 目标：把 LGBM 选股能力沉淀为`共享底座 + trader 个性覆盖`。
- 赚钱收益：不同 trader 的赚钱风格不同；把所有 trader 强行喂同一套因子或标签，容易让某些 trader 吃错题，拖累前排股票质量。
- 验收口径：每轮 LGBM 因子/标签实验必须落到 `shared_scope / per_trader_scope / per_trader_label_version / rejected / negative_for_trader / observe_not_primary_candidate` 之一，并同步机器矩阵；跨层 research-only 记录沿用其自身研究状态和隔离产物，不得伪装成矩阵中的 selector 因子结论。
- 文档边界：
  - 本文件只保留当前可执行结论、关键历史红线和不重复测试规则。
  - 单次训练长日志、换票明细、完整数值流水以 runtime history、report、Git 历史为准。
  - 本文件也可收录与 selector 决策直接相关的跨层 research-only 证据（例如 style-fit、候选供给或路径归因），但这类记录不等于 LGBM 因子/标签实验，不能据此触发 selector 晋级。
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
- 公平验证：使用 paired-control，同一批考题只改一个因子范围或标签语义。标签 A/B 和基于当前正式模型做全局因子增删的 A/B 必须继承当前正式的 trader-specific feature scope；`baseline_shared` 仅是配对基线角色名，不得把 v11.1 正式 scope 静默降回共享输入。若基线或 `shared_feature_set_delta` 候选需要 formal current scope，request 必须显式声明 `scope_delta_base=formal_current`。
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
  - 历史状态：`2026-04-23` 曾以 `18m + 84d + v6` 口径 targeted adopt；后续正式训练已替换为 `asymmetric_offense_v2_h5`，当前 registry、manifest、模型与 serving 均未使用本标签。旧证据不能直接支持恢复；正式 preset 与优先采用入口已退役，只保留锁定当前 `6m + 42d + v11.1` 的 research-only 同窗单变量 OOS 入口。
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
  - 四折 OOS：`explorer_max20_prequential_20260801_v1` 为 `passed`，四折 3 胜 1 负；candidate 前20%平均 5d 后验收益 `1.70%`，baseline `1.48%`，增量约 `+0.22pct`，最新折增量约 `+0.47pct`。该幅度只支持继续做当前同窗验证，不足以单独 adopt。
  - 当前日期 paired-control：首次 `20260801_214106` baseline 错用 `baseline_shared`，包含 explorer 正式排除的 stable 专用字段，状态固定为 `invalid_nonformal_feature_scope`，不得消费。修正为 `scope_delta_base=formal_current` 后，candidate 的 Top10 后验比 baseline 低约 `4.92pct`，综合分低约 `0.23pct`，机器矩阵已记为拒绝。
  - 同源 formal 25d：双方冻结各自 selector manifest、同一 explorer RL incumbent、同一 20 万研究账户、`equal_seat` 与 `2026-06-29` 至 `2026-07-31` 正式链路。candidate 费后收益/rolling20 p50/MDD 为 `+0.18%/+0.15%/-0.008%`，优于 baseline 的 `-1.03%/-0.95%/-1.14%`；但 candidate 仅 3 笔成交、平均投入约 `0.31%`，主要是低暴露防守，不能单独证明 selector 变强。
  - 机会边界反证：19 个成熟信号日中，candidate/baseline 的 selector H5 可实现边界为 `25.78%/37.22%`，RL 可达边界为 `4.20%/19.31%`，projection capture 为 `16.28%/51.88%`；candidate 的题库机会与进入 RL 槽位后的机会均明显变弱。
  - 当前状态：`rejected_same_window_selector_quality_and_opportunity`。不 adopt、不写 registry、不据此启动 explorer RL，也不得原样重跑；formal 正收益只保留为“低暴露防守”诊断。后续优先解释正式 explorer selector 机会到 RL 可达槽位及 RL 正目标选股的损耗，而不是继续删除标签时域或改8槽数量。
- `cg_explorer_volatility_cap_035_research_20260801`
  - 类型：`explorer` CandidateGeneration 单变量 research-only 对照；固定 v11/485维/8槽，不改变 selector 模型、RL 冠军、reward、仓位或正式下游规则。
  - 唯一变量：在完整复制当前正式 explorer CandidateGeneration 配置后，仅将 `max_volatility_20d` 从 `0.055` 收紧至 `0.035`；baseline 与 candidate 均冻结 2026-07-20 explorer selector、同一真实点时 StockPool 和 `2026-06-29` 至 `2026-07-31` 的25个交易日。
  - Top8 成熟后验：19个可成熟信号日中，H5 平均费后收益由 `-4.58%` 改善至 `-0.96%`，正收益率由 `33.55%` 升至 `48.68%`，平均最大回撤由 `15.17%` 降至 `8.81%`；H10/H20 由 `-12.21%/-18.91%` 改善至 `-2.86%/-4.19%`。候选日均数量由 `29.37` 降至 `13.37`，最低9只，25日均可填满8槽。H5 同窗沪深300均值约 `-1.50%`，candidate Top8 由显著跑输转为略跑赢。
  - 同源 formal 25d：双方使用同一 explorer v11 incumbent、同一20万元研究账户种子、`equal_seat`、同一费用/滑点/风控与连续账户。candidate/baseline 的费后收益为 `-0.04%/-1.03%`，rolling20 p50 为 `-0.04%/-0.95%`，MDD 为 `-0.14%/-1.14%`；交易数 `22/23`，平均投入 `2.16%/1.79%`。candidate 的改善不是靠减少到极少成交或更低暴露。
  - 机会边界：19个成熟日中，selector H5 边界由 `37.22%` 降至 `18.48%`，但 RL 8槽可达边界仍有 `14.33%`（baseline `19.31%`），projection capture 由 `51.88%` 升至 `77.56%`；当前 RL 固定H5选入结果由 `-3.47%` 改善至 `+0.38%`。结论是删减了大量高波动坏题，同时保留了足够的可学习机会，和 max20 将 RL 可达边界压至 `4.20%` 的失败不同。
  - 持有时域诊断：在同一冻结 candidate 计划根、selector 快照、v11/485维/8槽与5万元独立席位口径下，RL 已选股票固定持有 H1/H2/H3/H5 的费后收益分别为 `-3.43%/+0.62%/+1.21%/+0.38%`，Sharpe 分别为 `-3.56/0.85/1.39/0.37`，MDD 分别为 `-3.70%/-2.84%/-2.15%/-3.20%`。formal 连续账户11个已闭合持仓批次的持有期 p50 为1个交易日，8/11仅1日、全部不超过2日；该结果曾形成“检查持有持续性”的线索，但后续严格 OOS `2026-08-05~2026-08-19` 对10次首次归零逐笔延迟一天仅 `2利8弊`，金额加权约 `-1.2213%`，且持仓年龄、MarketEnv、板块、趋势和浮盈亏均不能稳定区分正确/错误退出。该线索现已关闭：H2/H3/H5 只作后验诊断，不支持固定持有、短时域 reward、持仓年龄 observation 或 `gamma / GAE` 调参。
  - 语义审计：T+1 当日不可卖且 RL 目标已降为0的持仓会输出 `signal_action=hold / seat_action_mode=held_keep`，但正式订单仍按目标仓位0生成下一交易日卖单。该标签会把“待执行退出”误读为“继续持有”，须与收益优化分开治理；它不是本窗口短持的根因，短持根因仍是 RL 次日目标归零。
  - 下游单变量反证：在 candidate 计划根上保持 selector、RL、v11/485维/8槽、连续账户和正式执行不变，仅将 `max_orders_per_trader` 从 `3` 放至 `8`。25日选中买入从 `25` 墠至 `33`，成交从 `22` 增至 `27`，平均投入从 `2.16%` 增至 `2.83%`；费后总收益仅由 `-0.0411%` 微升至 `-0.0272%`，主指标 rolling20 p50 反而由 `-0.0422%` 降至 `-0.0644%`，MDD 均为 `-0.1421%`。状态为 `rejected_simple_buy_cap_8_no_structural_gain`：预算缩放后再截断确有闲置，但粗放增加买入数只增加交易和费用，不应进入正式配置，也不否定上游 `0.035` 候选池证据。
  - 2026-08-02 同源复验：CandidateGeneration 永久退出同日不可用 structure 字段并更新配置身份后，以同一 2026-07-20 explorer selector、同一点时 StockPool 和同一 25d 重建。Top8 H5 仍为 baseline/candidate `-4.58%/-0.96%`，正收益率 `33.55%/48.68%`，平均最大回撤 `15.17%/8.81%`。formal 25d 的费后收益、rolling20 p50、MDD 为 `-0.77%/-0.91%/-1.02%` 对 `-0.23%/-0.04%/-0.29%`；candidate 平均投入 `2.41%` 高于 baseline `1.95%`，成交 `22/23` 接近，改善不是低暴露或少成交假象。
  - 当前状态：`targeted_adopted_20260802`。正式 CandidateGeneration current 仅把 explorer `max_volatility_20d` 收紧为 `0.035` 并更新配置身份；selector、RL、其他 trader、订单上限和正式历史计划均未改变。
- `cg_opportunistic_lowvol_momentum_research_20260726`
  - 类型：`opportunistic` 候选池 research-only 对照。
  - 唯一变量：候选生成中的 `return_20d` 与 `volatility_20d` 权重均由正式值改为 `0`；LGBM、特征集、冻结日期和其余候选规则不变。
  - 证据：以 `2026-07-24` 当前 LGBM、同一 `2026-06-18` 至 `2026-07-16` 的 20 个成熟信号日、相同 25 个候选容量重放。Top10 5 日后验由 current 的 `+4.69% / 59.8%`（平均收益/正收益率）降至 `-3.07% / 36.5%`；10 日为 `-9.79% / 26.7%`，20 日为 `-27.01% / 6.0%`，尾部回撤同步恶化。
  - 当前状态：`rejected_same_window_selector_quality`。不得进入 fair25d、RL challenger 或正式 `current`；除非提出新的、不同于"同时移除短期动量和波动约束"的机制性假设，不得重复该 preset。
- `research_trend_selector_capacity_200_vs_400_20260805`
  - 类型：`trend` selector 输出容量 research-only 对照；固定同一 selector/RL 冠军、8槽、20万元 equal-seat 账户、费用和 policy RAW 执行，只将 selector 输出上限由正式 `200` 放宽到 `400`。
  - 双窗证据：当前窗 `2026-07-01` 至 `2026-08-04` 的 cap200/cap400 RAW 收益为 `-9.03%/-5.63%`、MDD 为 `-17.13%/-11.83%`，cap400 改善约 `+3.40pct`；独立上一窗 `2026-05-25` 至 `2026-06-29` 的 RAW 收益为 `+4.36%/-3.07%`、MDD 为 `-16.45%/-9.54%`，cap400 反而落后约 `-7.43pct`。两窗 Top20、8槽和 RL 正目标成员的日均 Jaccard 仅约 `0.29~0.36 / 0.22~0.24 / 0.14~0.15`，说明放宽容量引起大范围成员与动态路径变化，当前窗改善不具备跨窗稳定性。
  - 当前状态：`rejected_cross_window_direction_reversal`。保持正式 `trend=200`，不 adopt、不据此训练 RL、不原样重跑；只有新机制假设能够解释成员路径为何会稳定改善时才允许重新立题。
- `research_trend_style_fit_off_prequential_20260824`
  - 类型：`trend` selector/style-fit research-only 四折 prequential 对照；唯一变量为正式 style-fit blend `0.10 -> 0.00`，固定每折 point-in-time selector manifest、Top20、H10 open-to-open、同日复权因子、费用和候选池等权基准。
  - 四折证据：candidate 相对 incumbent 的未来收益增量为 `-0.4879/-0.5615/-0.0739/+0.2143pct`，仅 `1/4` 折胜，均值 `-0.2273pct`，最新折虽微正但不足以抵消前三折；状态为 `failed/close_trend_style_fit_off_hypothesis`。该研究支持保留正式 `style-fit=0.10`，不支持关闭 style-fit、调中间权重或由 fair25d 联合 replay 结果反推 selector 变强。
  - 独立 current-selector fullrank（`2026-07-17~2026-08-06`，其中 deployment OOS `2026-08-03~2026-08-06`）进一步显示 Top20 相对候选池超额为 `-0.9199pct`，deployment OOS 为 `-2.4795pct`，RankIC 均值分别为 `+0.0331` 与 `-0.0671`。该产物 `research_only=true`、`promotion_eligible=false`、`no_registry_write=true`；fair25d trend `+8.39%` 仍是 selector+RL 联合 policy RAW 结果，不构成 selector-only 证据。
  - 当前状态：`rejected_selector_only_no_stable_gain`。不启动 trend selector challenger、不启动 RL、不修改 registry；除非有新的独立机制假设和不重叠考试窗口，否则不重复 style-fit off 或同类配方。
- `research_trend_selector_model_identity_20260825`
  - 类型：`trend` selector model identity research-only 对照；固定正式候选生成、v11.1 特征、style-fit `0.10`、同一 MarketEnv 绑定和同一 200 候选上限，只比较 `2026-07-27` 旧模型与 `2026-07-31` 当前模型。
  - 已完成输入接线：在隔离目录生成 `2026-08-11` 至 `2026-08-21` 共 9 个交易日的两套 selector snapshot，双方每日 Top20 交集均值仅 `2.11/20`；未写正式 `stock_selection_history`、registry 或 latest/history/manifest。
  - 成熟性边界：trend 正式主收益时域为 H10；截至数据截止日 `2026-08-25`，该窗口尚未完成 H10 成熟，既有 `candidate_opportunity_boundary_v3_0` 正确返回 `insufficient_mature_signal_days`，因此当前没有 selector 收益、回撤或 opportunity capture 结论。
  - 前置线索：`trend_selector_20260727_vs_current_20260731_oos4_20260824` 的 2026-08-03 至 2026-08-06 四日 OOS 中旧模型方向性胜出，但状态拆分显示 `neutral+high_volatility` 两日旧/当前平均候选池超额约 `+1.1pct/-7.3pct`，`trend_up+high_volatility` 两日约 `-1.2pct/+2.5pct`；样本短且尾部混合，只能保留为“中性高波条件性退化”机制线索，不能全局回滚。
  - 同一批次的换票核验显示，中性高波两日 Top20 交集为 `2/20`、`0/20`；当前独有票 H10 平均后验约 `0.0%/-2.0%`，旧模型独有票约 `+9.0%/+6.0%`，而趋势上行高波两日当前独有票反而更好。该结果只说明状态条件下换票方向线索，不构成逐票或全局回滚证据。
  - 已追加同口径 2026-08-11 至 2026-08-21 的 9 日双臂 snapshot（`runtime_data/research/trend_selector_model_compare_20260811_0821_20260825`）；该批只完成 selector 输入重放，当前数据截止日尚未让整批 H10 成熟，不能把 snapshot 数量当作收益样本。
  - 对已成熟的 15 个 H10 信号日按 selector 绑定 MarketEnv 切片：`neutral+high_volatility` 11 日 Top20 相对候选池平均超额约 `-2.0pct`，`trend_down+high_volatility` 2 日约 `+1.0pct`、`trend_up+high_volatility` 2 日约 `+2.0pct`；该样本不足以改配置，只把“中性高波环境下排序失效”保留为待证伪机制线索。
  - 状态可信度反例：这 15 日的 `market_env_axis_uncertain_flag` 均为 `1`，组合状态置信度约 `0.34~0.39`；因此上述切片不能当作稳定的因果 regime，不能据此新增状态门控、改 MarketEnv 或重训 selector。
  - 当前状态：`pending_h10_maturity`。不得回滚当前 selector、不得 adopt、不得启动 RL；待 H10 成熟后在同一入口读取两臂 selector-only 后验、尾损和候选池超额，再决定关闭假设或设计下一步 challenger。
- `research_trend_exit_delay_1d_path_consistent_fair25d_20260820`
  - 类型：`trend` research-only 动态退出反事实；固定同一 selector、RL incumbent、买入意图、费用、滑点、T+1 执行和 5 万元席位账户，仅把卖出意图延迟 1 个交易日，并从连续账户重算。
  - 同窗结果：原 policy RAW 费后收益/MDD/Sharpe 为 `-5.7974%/-15.1305%/-1.1428`；延迟退出为 `-13.4674%/-21.6677%/-2.8349`，交易数 `72 -> 62`。延迟卖出没有改善收益、回撤或风险调整收益。
  - 与此前 `2026-08-05~2026-08-19` 首次归零逐笔延迟一天的 `2利8弊`、金额加权约 `-1.2213%` 方向一致；该反事实仍为研究诊断，不写正式 registry、serving、reward 或执行规则。
  - 当前状态：`closed_no_mechanical_exit_delay`。H2/H3/H5 仅保留为后验归因窗口；若未来重开，必须提出新的状态条件机制，并使用不重叠 paired RAW 窗口验证，禁止固定持有或机械延长退出。
- `research_trend_policy_raw_after_budget_path_consistency_20260825`
  - 类型：`trend` 同 selector、同 RL artifact、同 25 日窗口的 policy RAW / after-budget / formal-current 路径一致性只读审计；不改变输入模型，只检查 after-budget 是否真的是静态预算反事实。
  - 结果：policy RAW 费后收益/MDD 为 `-5.7974%/-15.1305%`，after-budget 为 `+2.8873%/-4.3921%`，formal-current 为 `+3.5359%/-3.1513%`。但 26 个计划日（含 preroll）中，RAW target 数值有 `21` 天变化，正目标股票集合有 `20` 天变化；两侧平均 seat-local target 分别为 `1.1009` 与 `0.6111`，账户 target 分别为 `0.2477` 与 `0.1375`。
  - 结论：after-budget replay 会改变 current position、后续 observation 和 RL 路径，不是“固定 RAW 计划只套预算”的单变量反事实；`+8.6846pct` 的收益差不能归因给预算层或下游修复。若要回答预算层因果问题，必须使用冻结计划的 in-memory 同执行器对照，并逐日核对 target、current position、订单和账户状态只发生预期字段变化。
  - 当前状态：`blocked_as_static_budget_counterfactual; keep_diagnostic_only`。不改 reward、PPO、持有期、正式预算或 registry；该结果只用于阻止错误归因并指导下一次最小反事实设计。
- `research_stylefit_v3_mixed_current_oos_20260825`
  - 类型：四席 style-fit research-only OOS 对照；固定同一 selector、同一 RL incumbent、同一账户/费用/执行语义，仅替换 style-fit shadow model 为 `style_fit_shadow_supervised_v3`，blend weight 保持 `0.10`。候选 manifest 的训练截止为 `2026-08-07`，评价窗口为 `2026-08-11` 至 `2026-08-24`，共 `10` 个评价日；正式 `production_current` 与 research challenger 均未写 registry/latest/history/manifest。
  - policy RAW 结果（candidate - production current）：`stable +3.6717pct`（MDD `-2.085%` 对 `-5.240%`）、`trend +6.6589pct`（MDD `-8.263%` 对 `-13.147%`）、`opportunistic -2.9408pct`（MDD `-6.095%` 对 `-5.397%`）、`explorer +0.3057pct`（MDD `-3.893%` 对 `-3.462%`）。这说明候选可能改善 stable/trend，但对 opportunistic 有明确伤害，explorer 没有材料性改善。
  - 逐日配对重抽样仅作描述性区间：四席收益差 95% 区间均跨 0（stable `[-0.78,+7.98]pct`、trend `[-5.16,+19.64]pct`、opportunistic `[-10.16,+3.52]pct`、explorer `[-4.65,+5.83]pct`）；样本只有 10 日，不能替代 block-bootstrap、selector-only 成熟后验或正式晋级证据。
  - 反例与职责边界：这是 style-fit 与 policy RAW 的联合路径证据，不是 selector-only alpha 证明；不能把 trend 的改善归因给 RL，也不能用四席混合平均掩盖 opportunistic 的退化。当前没有足够成熟 H5/H10 独立窗口支持采用。
  - 当前状态：`pending_oos_maturity`。不 adopt、不改正式 style-fit/selector registry、不启动 RL；待新增不重叠 OOS 且 H5/H10 成熟后，先做逐席 selector-only 与机会边界核验，再决定关闭、分 trader 继续，或另立单变量 challenger。
- `research_stylefit_v3_fair25d_preroll26_20260825`
  - 审计纠正：该批 25 日 policy RAW 回放（评价窗口 `2026-07-17..2026-08-20`）不得作为 OOS 或晋级证据。挑战者 manifest `stylefit_v3_mixed_current_asof_20260820_20260821T124725Z` 明确 `training_as_of_date=2026-08-20`、`deployment_refit_policy=all_mature_rows_after_internal_time_validation_v1`，并使用截至评价窗口末日的全部成熟标签；因此模型训练信息覆盖了评价窗口后半段，存在时间穿越/样本内污染。该批的收益、回撤、Sharpe 和逐日 bootstrap 结果全部降级为 `invalid_in_sample_training_as_of`，不得用于 adopt、RL 实验或与 incumbent 的 OOS 比较。
  - 真正可用的复核必须在模型训练截止日前冻结模型，并使用其后的不重叠交易日作为评价窗口；当前只保留 2026-08-07 截止的 10 日批次作为待成熟研究线索，不得把 2026-08-20 refit 批次与其混用。
- `research_four_seat_profit_path_boundary_20260826`
  - 类型：四席统一窗口的 selector -> RL 可达机会 -> fixed-hold 后验边界定位；使用 `2026-07-17..2026-08-20` 信号窗、同一 frozen selector/RL serving、同一费用与一手可执行约束，数据截止 `2026-08-24`。机会边界是同日候选内事后最高收益排序，只作损失定位，不是可交易策略、正式收益或晋级证据；成熟日为 stable `14/25`、trend `16/25`、opportunistic `21/25`、explorer `21/25`。当前 SSOT 为 `runtime_data/candidate_opportunity_boundary_reports_fair25d_20260820_frozenidentity/*/summary.json`，生成时间约 `2026-08-24 10:07`（各席以各自 summary 为准）。
  - production-current 边界（selector / RL-reachable / fixed-hold 费后后验）：stable `+5.3379% / +4.4360% / -2.3955%`，trend `+14.0854% / +8.1576% / -3.4624%`，opportunistic `+33.4740% / +17.4412% / +2.4780%`，explorer `+10.4856% / +11.5661% / +1.9523%`。这说明四席候选池均有可观测后验机会；trend 与 opportunistic 的主要损失先出现在 RL 可达选择和动态持有路径，不能先归因 selector 配方。旧的 `+6.13% / +1.67% / -3.22%` 等数值不再作为当前读板口径。
  - 逐日接线反例核验：26 个计划日内，四席新候选 active symbols 均落在当日 selector Top20；排除既有持仓后，新买订单落在 selector Top20 的比例均为 `100%`（stable `37/37`、trend `31/31`、opportunistic `42/42`、explorer `26/26`）。因此当前窗口没有“selector 没供给机会”或候选越界的证据；后续应把 RL 选入/退出与持有质量作为主变量，而不是先改 selector。
  - 已成交闭合批次的持有期仅作反例诊断：median hold 为 stable `2`、trend `1`、opportunistic `1`、explorer `2` 个交易日；trend H2 批次均值高于 H1 但 H3+转弱，opportunistic H1/H2 均小幅正，stable H2 优于 H1，explorer H1 反而优于 H2。该样本受 RL 选入和提前退出选择偏差影响，不能推导统一 H2/H3、reward 惩罚或机械延迟退出。
  - FIFO 逐笔成交与最终账户值核对闭合（重算差异约 `0.03~0.05` 元）：trend 已实现 `-2344` 元（零目标退出 `-1611`、正目标减仓 `-733`），期末未实现约 `-555`；opportunistic 已实现 `-926` 元（零目标退出 `-1473`、正目标减仓 `+548`），期末未实现约 `+166`；stable 已实现 `+1951`、期末未实现 `-1108`；explorer 已实现 `+2144`、期末未实现约 `-24`。这支持先研究 opportunistic 的状态条件零目标退出质量，trend 同时保留退出与持仓路径诊断；仍不把事后分组直接改成规则或 reward。
  - 退出后续行后验线索（执行日收盘到未来复权收盘，仅作事后诊断）：opportunistic `neutral+high_volatility` 零目标退出 `n=13` 的 H5 均值约 `+3.79%`，`neutral+low_volatility` `n=4` 约 `-8.21%`；trend `neutral+high_volatility` `n=7` 约 `-3.53%`，构成反例。各组状态置信度约 `0.36~0.41`，且 H5 有成熟覆盖限制；该线索暂记 `pending_state_conditioned_exit_validation`，不得接入 MarketEnv、observation、reward 或正式执行规则。
  - 同窗 policy RAW -> formal-current 费后收益差为 stable `-0.03pct`、trend `+9.33pct`、opportunistic `-2.11pct`、explorer `-1.83pct`；trend 的下游投影具有保护作用，opportunistic/explorer 则有兑现损耗。该差异不能与事后边界直接相减，也不能证明预算层单独因果。
  - 当前状态：`diagnostic_only_rl_selection_exit_path_loss`。不训练、不改 reward/持有期、不改 selector/RL registry；下一最小动作是同一成熟窗口内逐日对齐 selector rank、RL 正目标/退出、实际成交和后验收益，单独判断“选入损失”还是“退出/持有损失”，证据不足则关闭假设。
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
| `pair_20260423_selector_opportunistic_style_horizon_weighting_v1_research` | `opportunistic` 多周期风格标签权重 | `historical_adopt_superseded` | 2026-04-23 历史采用，后续正式训练已替换；当前不是 production current，不得直接恢复旧模型 |
| `pair_20260423_selector_explorer_repair_horizon_confirmation_v1_priority_repair` | `explorer` 多周期修复确认标签 | `per_trader_label_version` | 历史候选证据；2026-07-21 已核验 h5 进入正式 current，历史“未对齐”仅按当时语境理解 |
| `pair_20260702_explorer_repair_horizon_confirmation_goal` | `explorer` 多周期修复确认标签运行时补证 | `targeted_adopted_h5` | 当前多周期标签已进入正式 current；历史 fixed-pool 结果仍不能替代带真实权重或风险约束差异的标签 A/B |
| `pair_20260716_explorer_horizon_label_current_asof20260715` | `explorer` 多周期修复确认标签运行时补证 | `invalid_no_effective_label_delta` | baseline 与 candidate 的最终标签 family、industry neutral、epsilon、tail threshold 完全一致；差异只能视为训练方差，不得作正向证据或启动 RL |
| `selector_explorer_repair_short_confirmation_v1` | `explorer` 更早修复确认 | `research_evidence_positive_not_adopted` | 四折 prequential 显示短中长期后验与 60d 回撤均优于正式标签；仅作为 selector research evidence，未 adopt、未启动生产 RL |
| `explorer_short_confirmation_current_20260723_r2` | `explorer` 当前日期短确认标签 A/B | `invalid_nonformal_feature_scope` | 两侧错误使用共享 scope；保留追溯，不得用于 adopt、RL 启动或反证 |
| `explorer_short_confirmation_current_20260723_r3` | `explorer` 当前日期短确认标签 A/B | `rejected_same_window_plan_layer` | Top10 `+0.96pct`、综合分 `+0.42pct` 未传导；同源 formal 25d 与机会边界均差于 baseline，禁止 adopt/RL |
| `selector_explorer_repair_max20_confirmation_v1` | `explorer` 完整移除60日标签语义 | `rejected_same_window_selector_quality_and_opportunity` | 四折 OOS 小幅正向，但当前 Top10、selector H5 边界与 RL 可达边界均明显变弱；formal 正收益来自极低暴露，不 adopt、不启动 RL、不原样重跑 |
| `cg_explorer_volatility_cap_035_research_20260801` | `explorer` 候选池20日波动率上限 `0.055 -> 0.035` | `targeted_adopted_20260802` | 结构字段退役后的同源 Top8 与 formal 25d 复验仍胜出；只更新 explorer CandidateGeneration current，不改 selector/RL |
| `cg_opportunistic_lowvol_momentum_research_20260726` | `opportunistic` 同时移除 `return_20d / volatility_20d` 候选权重 | `rejected_same_window_selector_quality` | 同窗 Top10 5d `+4.69% -> -3.07%`，10d/20d 和尾部也变差；不 adopt、不跑 fair25d/RL |
| `research_trend_selector_capacity_200_vs_400_20260805` | `trend` selector 输出上限 `200 -> 400` | `rejected_cross_window_direction_reversal` | 当前窗改善 `+3.40pct`，上一独立窗恶化 `-7.43pct`；保持正式 `200`，不 adopt、不训练 RL、不原样重跑 |
| `research_trend_style_fit_off_prequential_20260824` | `trend` style-fit blend `0.10 -> 0.00` | `rejected_selector_only_no_stable_gain` | 四折仅 `1/4` 胜、均值 `-0.2273pct`；current-selector deployment OOS Top20 超额 `-2.4795pct`；保留 `0.10`，不启动 challenger/RL |
| `research_stylefit_v3_mixed_current_oos_20260825` | 四席 style-fit v3 替换、同窗 policy RAW OOS | `pending_oos_maturity` | 10 日仅 stable/trend 有方向性改善，opportunistic 退化，四席逐日配对区间均跨0；不 adopt、不启动 RL，等待不重叠成熟 OOS |
| `research_stylefit_v3_fair25d_preroll26_20260825` | 四席 style-fit v3 25 日回放审计 | `invalid_in_sample_training_as_of` | 挑战者 training_as_of=2026-08-20 且 deployment refit 使用全部成熟标签，覆盖评价窗口后半段；该批收益/回撤/Sharpe 全部不得作 OOS、adopt 或 RL 证据 |
| `research_opportunistic_selector_td42_vs_nodecay_20260804T2129` | `opportunistic` 42日时间衰减对关闭衰减 | `mixed_keep_formal_no_positive_claim` | 四折 Top20 H5 平均改善 `+1.71pct`，但仅2胜2负且最新折退化 `-3.09pct`；不据此改正式42日配置，也不得宣称时间衰减已形成稳定增益或据此启动 RL |
| `research_opportunistic_selector_marketstate_vs_off_20260804T2200` | `opportunistic` `market_state_soft_v1` 对关闭市场状态权重 | `positive_keep_formal` | 同窗四折 Top20 H5 平均收益及候选池超额均改善 `+2.30pct`，3胜1负、最新折 `+1.05pct`；保留当前正式市场状态权重，不新增配方、不单独触发 RL |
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
  - `selector_explorer_repair_horizon_confirmation_v1`：已进入 explorer 正式 current；旧 `structural_repair_v1` 仅保留历史证据，不得当作线上模型。
- 历史曾 adopt、当前已被替换：
  - `selector_opportunistic_style_horizon_weighting_v1`：当前正式标签为 `asymmetric_offense_v2_h5`；旧 `18m + 84d + v6` 模型与证据只保留追溯价值。
- 已证伪或不得默认重复的路线：
  - `FScope-S / stable_minus_crash_tail_v2`
  - `FScope-O / FScope-E` 简单删 `amplitude_mean_20d`；FScope-E 已在当前市场严格复测仍未通过，除非有不同业务假设，不得重复
  - `label_e_repair_tail_guard_008`
  - `label_o_tail_guard_007`
  - `selector_opportunistic_executable_quality_breakout_v1`
  - `selector_opportunistic_front_row_drawdown_guard_v1`
  - `cg_opportunistic_lowvol_momentum_research_20260726`：不得以同时清零 `return_20d / volatility_20d` 权重的方式重复
  - `research_trend_selector_capacity_200_vs_400_20260805`：不得把 selector 输出上限从 `200` 放宽到 `400` 原样重跑或据此启动 RL；双窗方向相反且成员路径大幅变化
  - `research_trend_style_fit_off_prequential_20260824`：不得重复关闭 trend style-fit 或把 fair25d 联合 replay 的收益当作 selector-only 证据；需新的机制假设和独立窗口才可重新立题
  - `research_stylefit_selector_order_control_20260825`：同一候选集合仅改变前 8 个 RL slot 顺序的 `preserve_selector_candidate_order_v1` 在 opportunistic 11 日 horizon-10 对照中收益落后 `off`；不得把顺序保留 flag 接入正式链、训练或晋级。若重开，必须提出新的机制假设并使用非重叠 paired fair25d 窗口
  - `selector_stable_compounding_consistency_v1`
  - `selector_stable_drawdown_aware_compounding_quality_v2`
  - `selector_stable_short_mid_confirmation_floor_v1`
  - `selector_stable_high_certainty_trade_quality_v1`
  - `selector_stable_positive_rate_return_floor_v1`
  - `selector_explorer_repair_short_confirmation_v1`
  - `selector_explorer_repair_max20_confirmation_v1`：不得以完整删除60日标签语义的方式重复
  - `cg_explorer_volatility_cap_035_research_20260801` 下的 `max_orders_per_trader=8`：不得把简单放宽买入数包装成资金利用修复；下一步应研究 RL 对可达机会的选择、动作尺度或持有质量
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
