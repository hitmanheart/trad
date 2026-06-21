# 文件路径：docs/research/distribution_risk_r_track_implementation_card_2026_05.md
# 文件名：distribution_risk_r_track_implementation_card_2026_05.md
# 文件职责：作为 `fix-yj-1 -> P2-R1` 的独立实施卡，定义出货风险进入 RL 研究链的低维事实特征设计、评估口径与正式冻结边界。

# 出货风险 R轨 实施卡（P2-R1）

## 结论小结（北京时间 2026-05-31 00:39）

1. `R轨` 必须单独开卡，因为它会触碰 RL 输入研究，天然属于高风险边界。
2. 本卡只允许低维事实特征进入研究链，不允许原始龙虎榜明细直接进入 RL 正式主链。
3. 即便研究有正结果，也不能自动代表 selector、交易计划、下游策略都可正式接线。

## 历史状态（北京时间 2026-05-31 06:23）

> 2026-06-21 更新：`R轨` 已退役归档，不再进入 Phase 5 活跃门槛、RL research 主页面、人工审核待办、cloud review training_post_eval 提示或 offline_eval_compare canonical dispatcher。R轨 producer / runner / readout 实现、手动 runner 与专属测试已删除；本文仅保留历史实现来路，不能作为当前活跃推进入口解读。下文“已新增 / 已接入 / 已落地”均为历史记录，不代表当前仓库仍有可调用入口。

1. 最小 research-only observation candidate 导出已落地。
2. 已补 `R轨` 长窗 backfill / coverage 聚合，能按历史选股日批量回放特征覆盖率与样本厚度。
3. `Phase 5` 已支持 `R轨` 优先读取 backfill 长窗证据，而不是只看最新一次 observation candidate。
4. `2026-05-31` 已补 `R轨 isolated ablation pre-review`：
   - 输出：
     - `runtime_data/research/distribution_r_track/distribution_r_track_isolated_ablation_pre_review_last.json`
   - 作用：
     - 统一读取 `observation_candidate + backfill + phase5`
     - 明确当前是否已具备进入 `isolated / no-write ablation` 的只读条件
     - 给出推荐特征包与暂缓特征
5. 当前真实结论：
   - `review_status = ready_for_isolated_ablation_design`
   - 推荐第一版特征包：
     - `distribution_risk_score`
     - `confidence_score`
     - `rolling_3d_distribution_risk_score_mean`
     - `rolling_3d_distribution_risk_score_max`
     - `rolling_3d_confidence_score_mean`
     - `rolling_3d_high_or_critical_days`
   - 当前暂缓特征：
     - `dragon_tiger_sell_pressure_score`
     - `market_confirmation_score`
6. `2026-05-31` 已补 `R轨 no-write ablation 代理读板`：
   - 已新增 `zservices/preflight/distribution_r_track_no_write_ablation_readout_service.py`
   - 输出：
     - `runtime_data/research/distribution_r_track/distribution_r_track_no_write_ablation_readout_last.json`
     - `runtime_data/research/distribution_r_track/distribution_r_track_no_write_ablation_readout_history/*.json`
   - 当前最小动作：
     - 复用 `observation_candidate + backfill + isolated_ablation_pre_review`
     - 比较当前正式 RL 不含出货风险特征的 baseline contract 与 `distribution_risk_low_dim_v1_candidate`
     - 输出推荐特征包覆盖率、样本厚度、no-write verdict 与 safety floor
   - 当前固定边界：
     - 不是正式 ablation 结果
     - 不写训练数据
     - 不注册 runtime profile
     - 不启动训练
     - 不改正式 `observation / reward / action / label / serving`
   - 已接入：
     - `distribution_r_track_backfill_service.py` 串联刷新
     - `distribution_phase5_gate_review_service.py` 优先读法
     - `RL研究专项` 只读白名单与页面展示
7. `2026-05-31` 已补 `R轨 isolated training spec review`：
   - 已新增 `zservices/preflight/distribution_r_track_isolated_training_spec_review_service.py`
   - 输出：
     - `runtime_data/research/distribution_r_track/distribution_r_track_isolated_training_spec_review_last.json`
     - `runtime_data/research/distribution_r_track/distribution_r_track_isolated_training_spec_review_history/*.json`
   - 当前最小动作：
     - 复用 `distribution_r_track_isolated_ablation_pre_review + distribution_r_track_no_write_ablation_readout`
     - 固定首轮 compare 范围、候选 observation 草案、隔离写路径、验证指标与 rollback 边界
   - 当前固定边界：
     - 不是训练执行入口
     - 不写 candidate manifest / model
     - 不注册 runtime profile
     - 不改正式 `observation / reward / action / label / serving`
     - 不改正式 `latest / history / manifest / incumbent registry`
8. `2026-06-02` 已完成修复后 4 trader 并行真实隔离训练（`as_of_date=2026-05-29`，`800K+320K`）：
   - 4 个 trader 均已确认真实挂上 `drisk6`
   - `stable / trend / opportunistic / explorer` 全部 `quality_gate_passed=true`
   - 但最终 4 个 trader 统一得到：
     - `promotion_decision = keep_incumbent`
     - `reason = profitability_after_fee_negative_without_incumbent`
   - 本轮手续费后收益：
     - `stable = -0.0734`
     - `trend = -0.0262`
     - `opportunistic = -0.0726`
     - `explorer = -0.0342`
   - 当前 authoritative 结论：
     - `R轨` 保留 `research-only`
     - 不推进 `stable-only formal candidate`
     - 不推进四个 trader 统一 observation 候选包
     - 本卡后续只保留历史证据、读板与冻结边界
9. 已落地产物与冻结后保留边界：
   - `2026-05-31` 已补 isolated runtime / writer 最小 research-only 骨架：
     - `zservices/preflight/distribution_r_track_isolated_training_runtime_service.py`
   - `2026-05-31` 已补手动隔离训练 launcher：
     - `tools/run_distribution_r_track_isolated_training.py`
   - `2026-05-31` 已补隔离训练结果读板：
     - `zservices/preflight/distribution_r_track_isolated_training_result_readout_service.py`
     - 已接入 `RL研究专项` 只读白名单与页面展示
   - 当前 runtime / writer 只允许写：
     - `runtime_data/tmp/rl_distribution_risk_isolated_training/distribution_r_track_observation_runtime_last.json`
     - `runtime_data/tmp/rl_distribution_risk_isolated_training/distribution_r_track_observation_runtime_history/*.json`
     - `runtime_data/tmp/rl_distribution_risk_isolated_training/distribution_r_track_isolated_training_manifest_last.json`
     - `runtime_data/tmp/rl_distribution_risk_isolated_training/distribution_r_track_isolated_training_manifest_history/*.json`
   - 当前手动隔离训练 launcher 只允许写：
     - `runtime_data/tmp/rl_distribution_risk_isolated_training/distribution_r_track_isolated_training_run_last.json`
     - `runtime_data/tmp/rl_distribution_risk_isolated_training/distribution_r_track_isolated_training_run_history/*.json`
     - `runtime_data/tmp/rl_distribution_risk_isolated_training/training_runs/<run_id>/manifest.json`
     - `runtime_data/tmp/rl_distribution_risk_isolated_training/training_history.json`
     - `runtime_data/tmp/rl_distribution_risk_isolated_training/tmp/rl_training_progress/*.json`
     - `runtime_data/tmp/rl_distribution_risk_isolated_training/tmp/run_receipts/*.json`
     - `runtime_data/tmp/rl_distribution_risk_isolated_training/model_artifacts/models/*`
     - `runtime_data/tmp/rl_distribution_risk_isolated_training/model_artifacts/metadata/*`
   - 当前隔离训练结果读板只允许写：
     - `runtime_data/research/distribution_r_track/distribution_r_track_isolated_training_result_readout_last.json`
     - `runtime_data/research/distribution_r_track/distribution_r_track_isolated_training_result_readout_history/*.json`
   - 当 `ready_for_manual_result_review=true` 时，已接入人工审核中心 pending 提示，避免只在 `RL研究专项` 页面里人工盯结果
   - runtime / writer 最小字段必须包含：
     - `baseline_observation_schema_version`
     - `candidate_observation_schema_version_draft`
     - `candidate_feature_set_id_draft`
     - `recommended_feature_names`
     - `rollback_observation_schema_version`
     - `validation_scope_traders`
     - `source_no_write_readout_path`
     - `source_spec_review_path`
     - `source_observation_candidate_path`
   - 即使 runtime / writer 已落地，也只代表 research-only 隔离运行骨架已齐；
     - `ready_for_runtime_profile=false`
     - `ready_for_training_run=false`
     - `ready_for_formal_promotion=false`
   - 手动隔离训练 launcher 固定边界：
     - 首轮默认只跑 `stable + trend`
     - 只有在首轮结果已具备扩圈条件时，才允许受控扩到 `4 trader`
     - 固定 `registry_write_enabled=false`
     - 固定 `disable_incumbent_resolution=true`
     - 固定把模型 artifact 与 run receipt 都锁进隔离根
     - 不允许写正式 `training_history / rl_training_batch_last / incumbent registry / serving snapshot`
   - 隔离训练结果读板固定边界：
     - 只回答“结果是否齐、隔离边界是否仍成立、当前是否值得进入人工结果复核/扩圈讨论”
     - 不得读成正式 RL promotion / cutover
   - `2026-05-31` 已在 `scheduler_iofast` 完成首轮 `stable + trend` 真实隔离训练；
     - `distribution_r_track_isolated_training_run_last.status = completed`
     - `distribution_r_track_isolated_training_result_readout_last.review_summary.review_status = ready_for_manual_expansion_discussion`
     - `ready_for_manual_result_review = true`
     - `isolation_breach_traders = []`
     - `stable / trend` 均已达到 `quality_gate_passed=true` 与 `compare_quality_gate_passed=true`
   - 当前最终收口动作已收束为：
     - 保留这轮修复后的真实对照证据
     - 在主文档里标记 `R轨` 冻结
     - 不再把 `R轨` 当成当前推荐推进主线
   - 不直接改正式 `observation / reward / action / label / serving`
   - 当前已经完成“是否值得继续推进”的验证；结论是冻结在 `research-only`，不进入版本化 RL observation 正式候选设计。

## 0. 文档关系

- 总方案：
  - `docs/archive/fix-yj-1-summary-archive.md`
- 对应工作项：
  - `P2-R1`
- 上游依赖：
  - `distribution_risk_daily_snapshot`
  - `distribution_risk_fact`
- 相关背景：
  - `fix-rl-5.md`

## 1. 目标

- 研究出货风险低维事实特征，是否能帮助 RL 更好理解“该减仓/退出”的风险环境。
- 只做研究态候选特征，不改正式 `observation / reward / action / label / serving`。

## 2. 推荐特征范围

- `distribution_risk_score`
- `confidence_score`
- `dragon_tiger_sell_pressure_score`
- `market_confirmation_score`
- 必要时加：
  - 近几日滚动聚合特征
- 第一阶段样本范围：
  - 先围绕 `watch_list` 命中样本与对应历史窗口做研究；
  - 不因为研究 `R轨` 就额外扩成全市场明细特征工程。

## 3. 实施边界

- 允许：
  - 研究态 observation 候选特征；
  - 隔离训练或只读离线分析；
  - 与基线 RL 做独立对照。
- 禁止：
  - 改正式 RL 训练入口默认配置；
  - 改正式 serving；
  - 改 reward / action / label；
  - 直接喂原始席位明细。

## 4. 评估口径

- 研究组 vs 对照组分开比较；
- 至少看：
  - Sharpe 或等价主指标
  - 回撤
  - 稳定性
  - 是否减少明显错误持有/追高
- 结论必须独立写清：
  - 哪些指标变好；
  - 哪些指标无变化；
  - 是否仅是噪音。

## 5. 验证口径

- Docker/app：
  - `ruff check <files>`
  - `python -m py_compile <files>`
  - `pytest <targeted tests>`
  - `git diff --check -- <files>`
- 研究验证：
  - 隔离训练或隔离回放
  - 与不含该特征的基线模型独立对照

## 6. 停止条件

- 若样本不足；
- 若方向不一致；
- 若特征只能以高噪音原始明细形式进入；
- 则冻结在研究层，不进入正式 RL 主链。
- `2026-06-02` 最新冻结结论补充：
  - 即便接线与隔离训练都已真实跑通，只要修复后真实对照窗口里 `4 trader` 全部出现 `profitability_after_fee_negative_without_incumbent`，
  - 也视为当前候选包不具备继续推进 `formal_candidate` 的价值，
  - 应冻结在 `research-only`，保留历史证据，不再继续扩大训练预算。

## 7. 完成后回写

- 回写 `docs/archive/fix-yj-1-summary-archive.md` 的：
  - `P2-R1`
  - `Phase 2`
  - `Phase 5`
