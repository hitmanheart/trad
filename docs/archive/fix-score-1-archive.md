# 文件路径：docs/archive/fix-score-1-archive.md
# 文件名：fix-score-1-archive.md
# 文件职责：归档 `fix-score-1.md` 的关键结论、踩坑、边界和后续维护读法；不作为继续扩权授权。

# fix-score-1 归档摘要

## 1. 最终状态

- 状态：已完成并归档。
- 收口日期：2026-05-27。
- 根目录原文档：`fix-score-1.md` 已压缩归档，不再作为当前阶段推进入口。
- 当前正式吸纳内容：
  - 正式 selector 分数口径为 `selector_score_return_blend_v1`。
  - 接线点：`zservices/jobs/data_update_scheduler/scheduler_stock_selection.py` 写入 `runtime_data/stock_selection_history/*_stock_selection_by_trader.json` 前。
  - 公式：`scores = 95% raw_score + 5% normalized rolling_score_return_expected_score`。
  - 主 horizon：`5d`。
  - 最小校准样本：`2000`。
  - bucket 数：`10`。
  - 完整 4 trader 正式快照必须 4 个 trader 全部可校准才原子生效。
  - blend 不可用时完整正式快照 fail-fast，不允许静默回退原始 `scores`。

## 2. 最终决策

- 已吸纳：
  - 用小权重 score-return overlay 改善原始 selector 分数饱和和跨日强弱不可比问题。
  - 保留原始 `scores` 作为主要排序骨架和审计来源。
  - 新生成正式快照写 `score_policy_version=selector_score_return_blend_v1`。
  - per-trader 写 `score_schema_version=selector_score_return_blend_v1` 与 `diagnostics.score_return_blend`。
- 未吸纳：
  - 不用纯 `selector_score_return_calibrated_v1` 替换正式 `scores`。
  - 不扩大 score-return 权重。
  - 不主动修改 `horizon / min_samples / bucket`。
  - 不迁移历史 `stock_selection_history`。
  - 不改 TradingPolicy、PositionSizing、Team Gate、订单、仓位。
  - 不改 LGBM 训练、selector registry、RL reward / observation / action / training label、模型 latest/history/manifest。
  - 不把隔离研究链结果包装成继续正式改分许可。

## 3. 后续开发必须记住的坑

- 原始 `scores` 不是绝对收益预测，只是 selector 内部相对排序分。
- `1.0` 满分不代表股票绝对完美；历史问题是顶部饱和和微小分差让候选难以区分。
- 同日 rank / 同日 z-score 只能解决当天分布压缩，不能解决跨日强弱可比。
- 纯 `rolling_score_return_expected_score` 分桶较粗，曾导致候选池同分和代码倒序 tie-break 风险。
- 隔离 diff 不能用空账户上下文；曾经空 `account_config` 导致假 `rl_serving_no_actionable_signals`。
- 隔离计划 diff 必须只读加载同日 `runtime_data/accounting` 快照，且不得写正式账本。
- `raw_rank_tiebreak` 能缓解同分，但 10 日抽样仍有较多计划扰动，不能作为正式替换。
- `raw_score_blend` 明显更稳，但最近 5 日复核仍出现 1/5 default 计划扰动；这属于可观察扰动，不支持继续扩权。
- `score_return_blend_unavailable_for_complete_snapshot` 是完整正式快照硬失败，不得被状态快照、shadow 刷新或其他观测增强兜底降级成 warning。

## 4. 正式边界

- 允许：
  - 新生成完整正式快照使用 `selector_score_return_blend_v1`。
  - partial snapshot 保持 `v2_float_aligned` 并带 partial suffix 留档。
  - 诊断工具继续只读输出 `candidate_lane_preview / formal_score_change_review / trading_plan_candidate_diff_precheck`。
  - 隔离 diff 输出 top10 Jaccard、top10 顺序错位、top10 成员变化和权重边界检查。
- 禁止：
  - 禁止覆盖 `reports/trader_plans`。
  - 禁止覆盖正式 `runtime_data/stock_selection_history`。
  - 禁止写正式账本。
  - 禁止接 scheduler 主循环。
  - 禁止写 selector registry 或模型 latest/history/manifest。
  - 禁止把隔离 candidate lane 的分数直接当正式分数。
  - 禁止将 score-return 权重调出 `[0.03, 0.07]` 后仍按小改处理。

## 5. 关键证据摘要

- 只读 score-return 研究覆盖过全量候选收益对照，5/10/20 日多窗口整体优于原始 baseline；1 日口径噪音高，不作为单独放行或阻断依据。
- `expected_score_raw_score_blend` 5% 权重在最近 20 个可用日期隔离抽样中曾出现计划扰动为 0 的结果。
- 收口前复跑最近 5 个样本：
  - `ready_sample_count=5`
  - `samples_with_plan_diff_count=1`
  - `samples_with_missing_plan_count=0`
  - `samples_with_new_candidate_no_actionable_signal_count=0`
  - `samples_outside_contract_weight_bounds_count=0`
  - `min_candidate_top10_jaccard_with_raw=1.0`
  - `samples_with_candidate_top10_membership_change=0`
  - `samples_with_candidate_top10_order_change=0`
- 业务判断：
  - 当前 5% blend 已吸纳主要收益。
  - 少量计划扰动说明不应继续强推扩权或调参。

## 6. 维护入口

- 正式契约：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
- 正式实现：
  - `zservices/jobs/data_update_scheduler/scheduler_stock_selection.py`
- 诊断 / 隔离研究入口：
  - `tools/diagnostics/build_selection_score_saturation_diagnostics.py`
- 相关测试：
  - `tests/unit/zservices/jobs/test_scheduler_stock_selection_style_fit_refresh.py`
  - `tests/tools/test_build_selection_score_saturation_diagnostics.py`

## 7. 推荐只读复核命令

- Docker/app 口径：
  - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_selection_score_saturation_diagnostics.py --evaluate-score-returns --write-isolated-candidate-plan-diff --candidate-plan-horizon 5 --candidate-plan-sample-days 5 --candidate-plan-score-policy expected_score_raw_score_blend --candidate-plan-raw-score-blend-weight 0.05"`
- 输出：
  - `runtime_data/tmp/selector_score_return_candidate_plan_diff/candidate_plan_bounded_diff_sample_last.json`
- 重点看：
  - `samples_with_plan_diff_count`
  - `samples_with_missing_plan_count`
  - `samples_with_new_candidate_no_actionable_signal_count`
  - `samples_outside_contract_weight_bounds_count`
  - `score_shape_observation.min_candidate_top10_jaccard_with_raw`
  - `score_shape_observation.samples_with_candidate_top10_membership_change`
  - `score_shape_observation.samples_with_candidate_top10_order_change`

## 8. 后续处理原则

- 默认停止推进，不再强行优化。
- 后续只允许按需观察，不自动触发调参、扩权或正式行为改动。
- 若未来连续样本明显退化，优先评估冻结或回滚到上一稳定口径，而不是继续叠加规则。
- 若未来确有新证据支持继续改分，必须另起新方案、新契约和新 bounded diff；不得复用本文档作为继续推进授权。
