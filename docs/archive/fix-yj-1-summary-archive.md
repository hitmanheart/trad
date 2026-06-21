# 文件路径：docs/archive/fix-yj-1-summary-archive.md
# 文件名：fix-yj-1-summary-archive.md
# 文件职责：作为 `fix-yj-1` 的阶段归档总结，保留出货风险四轨与 L2 候选的最终结论、关键产物入口、正式边界与后续开发注意事项；不再作为活跃实施主文档。

# fix-yj-1 阶段归档总结

## 0. 文档定位

- 本文档是 `fix-yj-1` 的阶段归档版。
- 旧根目录文件 `fix-yj-1.md` 已退役，不再保留为活跃总方案。
- 后续若继续开发：
  - 以各轨独立实施卡和当前代码/产物为准；
  - 不再回到“大一统主方案文档”继续扩写。

## 1. 阶段结论

- `T轨`：
  - 已从研究态进入实际生产使用；
  - 当前真实路径是 `09:00 scheduler-only formal_active` 自动盘前修订；
  - 手动入口仍保留，但只是受控补充入口。
- `S轨`：
  - 已完成 `120` 窗长窗研究；
  - 当前 authoritative 结论是 `negative_or_no_gain`；
  - 保持 `research-only`，不进正式。
- `R轨`：
  - 已完成修复后 `4 trader` 真实隔离训练；
  - 四个 trader 全部 `keep_incumbent`；
  - 当前 authoritative 结论是冻结在 `research-only`。
- `D轨`：
  - 已具备长窗正向解释证据；
  - 当前收口为“只读解释层”，不接正式 held / exit 执行链。
- `L2 第二阶段候选`：
  - 已补齐覆盖；
  - 但稳定性弱、误报偏高；
  - 当前保持 `research-only`。

## 2. 当前真正落地了什么

- 已有 research-only 共享事实层：
  - `distribution_risk_daily_snapshot`
  - `distribution_risk_fact`
- 已有 `T轨` 正式生产修订链：
  - 保留 `17:30` 基础计划；
  - `09:00` 自动做盘前修订；
  - pre-review 不满足时自动降级，不误切正式入口。
- 已有双计划与差异展示能力：
  - `baseline / final / default` 读法已收口；
  - 交易计划页、研究页、人工审核中心都能读到对应只读卡。
- 已有四轨研究产物与 Phase 5 分轨读板。
- 已做一轮性能收口：
  - `distribution_risk_fact` 逐窗阶段支持跳过每窗 `L2` 证据重算，结束后只补 `1` 次；
  - `stock_daily` 与 future-return 读取已补共享缓存，服务 `S轨 / D轨 / T轨`。

## 3. 各轨最终口径

### 3.1 T轨

- 做什么：
  - 利用前一交易日补齐的出货风险事实，在 `09:00` 前后修订当天正式交易计划。
- 最终口径：
  - 已经不是纯研究态；
  - 已在生产链发挥作用；
  - 自动入口是主路径，手动入口不是主路径。
- 关键研究结果：
  - `Phase 5` 最新读板口径：
    - `replayed_window_count = 197`
    - `evaluated_window_count = 16`
    - `actionable_window_count = 16`
    - `delta_plan_return_5d_proxy_mean = 0.0002132464`
    - `negative_return_improved_rate = 1.0`
- 关键边界：
  - `formal pre-review` 只服务手动受控入口；
  - 不得把它读成“09:00 自动入口还没生效”；
  - 自动入口若预检不满足，执行端必须 fail-closed 到 `formal_candidate`。

### 3.2 S轨

- 做什么：
  - 研究“高风险候选是否应从 selector 候选池里删掉或降权”。
- 已验证模式：
  - `hard drop`：直接剔除高风险票；
  - `soft downweight`：不删，只降低其候选权重。
- 长窗结果（`120` 窗）：
  - `hard drop`
    - `actionable_window_count = 57`
    - `improved_window_count = 38`
    - `improved_window_rate = 0.6667`
    - `delta_future_return_5d_mean = +0.0001099347`
  - `soft downweight`
    - `downweighted_actionable_window_count = 110`
    - `downweighted_improved_window_count = 59`
    - `downweighted_improved_window_rate = 0.5364`
    - `delta_downweighted_vs_baseline_future_return_5d_mean = -0.0001583502`
- 结论：
  - 不是完全没信号；
  - 但整体收益改善不成立；
  - 当前不值得推进 `formal_candidate`。

### 3.3 R轨

- 做什么：
  - 研究 `distribution_risk_fact` 的低维候选特征，是否值得进入 RL observation 候选包。
- 本轮真实候选特征包：
  - `distribution_risk_score`
  - `confidence_score`
  - `rolling_3d_distribution_risk_score_mean`
  - `rolling_3d_distribution_risk_score_max`
  - `rolling_3d_confidence_score_mean`
  - `rolling_3d_high_or_critical_days`
- 修复后真实隔离训练结果（`as_of_date = 2026-05-29`，`800K+320K`）：
  - `stable = -7.34%`
  - `trend = -2.62%`
  - `opportunistic = -7.26%`
  - `explorer = -3.42%`
  - 四个 trader 均：
    - 真实挂上 `drisk6`
    - `quality_gate_passed = true`
    - `promotion_decision = keep_incumbent`
- 结论：
  - 接线问题已查清并修复；
  - 但信号本身在真实窗口里没有证成可上线价值；
  - 当前冻结在 `research-only`；
  - 不再推进 `stable-only formal candidate`；
  - 不再推进四 trader 统一 observation 候选包。

### 3.4 D轨

- 做什么：
  - 研究出货风险是否能帮助解释 held / reduce / exit 候选，提升下游读法。
- 长窗结果（`120` 窗）：
  - `actionable_window_count = 59`
  - `improved_window_count = 42`
  - `improved_window_rate = 0.7119`
  - `held_reduce_candidate_count = 125`
  - `delta_future_return_5d_mean = -0.0264764744`
- 结论：
  - 被标成 `exit/reduce` 的票，后续 `5日` 表现整体更差；
  - 研究解释价值成立；
  - 当前只保留解释层，不进正式执行链。

### 3.5 L2 第二阶段候选

- 做什么：
  - 给 `distribution_risk_fact` 增加“30分钟指数风格 / 日内确认”这类高置信环境确认输入。
- 当前结果：
  - `history_day_count = 120`
  - 覆盖率：
    - `full_coverage_day_count = 120 / 120`
  - 稳定性：
    - `state_same_rate_mean = 0.5021`
    - `state_flip_rate_mean = 0.4979`
    - `confirmed_next_day_same_rate_mean = 0.1389`
    - `confirmed_next_day_reversal_rate_mean = 0.8611`
  - 误报代理：
    - `intraday_confirmed_day_count = 74`
    - `aligned_day_count = 21`
    - `alignment_rate = 0.2838`
    - `false_positive_proxy_rate = 0.7162`
- 结论：
  - 覆盖已经够；
  - 但信号持续性弱，且太容易“盘中喊早了”；
  - 暂不建议进入正式链。

## 4. 正式边界与不要重复犯的错

- `distribution_risk_fact` 当前仍只允许作为 `fix-yj-1` 的 research-only 共享契约。
- `T轨` 的 `formal pre-review`：
  - 不是正式放行结论；
  - 不是给 `09:00` 自动入口签字的页面；
  - 只服务手动受控入口。
- `R轨` 未来若重开：
  - 必须视为一个新的研究课题；
  - 不能沿用本轮“已经证明会进正式”的假设继续推进。
- `S轨 / L2` 已退役归档；未来若重新立题：
  - 目标应是“更少但更准”；
  - 不是把噪音信号做得更多。
- `D轨` 当前不能读成：
  - 已授权直接减仓；
  - 已进入正式 held / exit 裁决。

## 5. 后续开发最有用的入口

- 共享事实层：
  - `runtime_data/distribution_risk_fact_last.json`
  - `runtime_data/distribution_risk_fact_history/`
- T轨：
  - `runtime_data/research/distribution_t_track/distribution_t_track_formal_pre_review_last.json`
  - `runtime_data/research/distribution_t_track/distribution_t_track_long_window_eval_last.json`
- S轨：
  - `runtime_data/research/distribution_s_track/distribution_s_track_selector_compare_last.json`
  - `runtime_data/research/distribution_s_track/distribution_s_track_backfill_last.json`
- R轨：
  - `runtime_data/research/distribution_r_track/distribution_r_track_isolated_training_result_readout_last.json`
  - `runtime_data/research/distribution_r_track/distribution_r_track_baseline_compare_readout_last.json`
- D轨：
  - `runtime_data/research/distribution_d_track/distribution_d_track_formal_pre_review_last.json`
  - `runtime_data/research/distribution_d_track/distribution_d_track_backfill_last.json`
- 分轨总读板：
  - `runtime_data/research/distribution_phase5/distribution_phase5_gate_review_last.json`

## 6. 后续建议

- 默认建议：
  - `fix-yj-1` 到此按阶段收口；
  - 后续开发不再围绕本总文档推进。
- 若仍继续，只建议两类动作：
  - `T轨`：
    - 继续做 UI / 读板文案的人话化收口；
    - 不再把“是否接生产”当待决问题。
  - `S轨 / L2`（历史追溯，不是当前入口）：
    - 只有在明确批准新一轮研究时，才继续补更窄、更严的证据；
    - 默认不新增正式消费者。
- 当前不建议继续的方向：
  - `R轨` 正式化
  - `R轨 stable-only` 路径
  - `D轨` 正式执行链
  - 围绕 `fix-yj-1` 再扩写新的主流程文档

## 7. 对应独立实施卡

- `docs/research/distribution_risk_snapshot_implementation_card_2026_05.md`
- `docs/research/distribution_risk_t_track_implementation_card_2026_05.md`
- `docs/archive/distribution_risk_s_track_implementation_card_2026_05.md`
- `docs/research/distribution_risk_r_track_implementation_card_2026_05.md`
- `docs/research/distribution_risk_d_track_implementation_card_2026_05.md`
