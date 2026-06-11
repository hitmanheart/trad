# 文件路径：docs/howto/bayes_evidence_maintenance.md
# 文件名：bayes_evidence_maintenance.md
# 文件职责：Bayes 仓位证据维护最小闭环说明书，统一正式入口、产物与验收口径。

## 1. 当前正式语义

- Bayes/Kelly 是中游证据治理层，负责可信度、调仓证据与仓位缩放。
- Bayes/Kelly 不替代上游选股，不替代 RL 在 trader 内的局部动作决策，也不是第二套 trader 主脑。
- 正式维护入口：`tools/refresh_bayes_evidence_closure.py`
- 正式闭环产物：
  - `runtime_data/weekly_evidence_progress_last.json`
  - `runtime_data/score_return_calibration_last.json`
  - `runtime_data/position_sizing_posterior_last.json`
  - `runtime_data/position_sizing_mode_policy_last.json`
- 当前正式默认边界：
  - 当前正式默认 `PositionSizing` 仍以 `config/config.json::trading_plan_generation.position_sizing.mode_requested=market_regime_position_overlay_v1` 为准；
  - `position_sizing_mode_policy_last.json` 主要服务治理读板、周评审与显式 `mode_requested=auto` 请求，不应误读成“今天正式默认已经切到 auto/Bayes”。
- 业务收益：让仓位在有证据时可为 `auto/Bayes` 提供可审计放行依据，证据不足时能明确降级原因，避免长期误退回 `kelly_cap_only` 或把噪声放大成真钱仓位。

## 2. 固定验收口径

- 看 `runtime_data/score_return_calibration_last.json`
  - `diagnostics.ready_for_governed_enforce == true`
  - `diagnostics.samples_by_horizon.60 > 0`（或至少不再长期为 0）
- 看 `runtime_data/position_sizing_posterior_last.json`
  - `diagnostics.ready_for_governed_enforce == true`
  - `governed.window_end_latest` 足够新
- 看 `runtime_data/position_sizing_mode_policy_last.json`
  - `decision.mode_selected` 有明确值
  - `diagnostics.ready_for_governed_enforce == true`
- 看交易计划诊断
  - `diagnostics.position_sizing.auto_mode_resolution`
  - `diagnostics.position_sizing.bayes_gate`
  - 人话：若当天显式请求了 `mode_requested=auto`，这里能直接看出为什么用了 Bayes，或者为什么没用。

## 3. 只读历史背景

- RL 职责迁移阶段曾重点澄清 Bayes/Kelly 的边界：它只解释“该不该信、该不该放大、为什么保守”。
- 判断赚钱链条时，仍按 `stock_selection_quality`、`position_sizing_posterior`、`profit_path_diagnostics` 三层串起来看：先区分是票选错、仓位放错，还是团队调权把利润吃掉。
- Bayes/Kelly 的治理输出优先给项目读板、周评审和显式 `auto` 请求使用；如需给 RL 做只读参考，必须遵守 `docs/architecture/PROJECT_CONTRACTS.md` 的字段边界。

## 4. 当前 Bayes 常见降级原因

- **原因 1：样本被污染**
  - 历史 `default` 计划里会混入 `policy_hold_carry_forward` 这类“政策续持、但没有 score”的记录；当前 canonical 新计划已不再继续生产这类行。
  - 这类记录不是模型打分，不该拿来做 `score -> return` 校准。
- **原因 2：governed-safe 周窗不够**
  - 只靠最近少量 `offline_eval_history`，很容易不够 `governed` 口径。
  - 人话：不是没有历史计划，而是“正式可用”的证据还没按统一标准补出来。
- **原因 3：60 日窗口天然要等时间成熟**
  - 如果 `window_end` 很新，`60d` 未来收益还没走完，就会出现 `samples_by_horizon.60 == 0`。
  - 这不是 bug，而是时间边界（人话：60 天后的价格还没发生，系统不能假装知道）。

## 5. governed-safe / backfill / real_weekly 的区别

- **`real_weekly`**
  - 正常周末任务产生的真实周度证据。
  - 可以进入 governed（生产可用）证据。
- **`replay_weekly`**
  - 用历史计划做“连续周严格重放”的证据。
  - 必须连续周、不能挑好看的周。
  - 也属于 governed-safe（生产可用）证据。
- **`backfill`**
  - 只适合 dev / paper / 排障 / 阈值调试。
  - 不能直接拿来声称“生产证据已成熟”。
- **人话结论**
  - 以后想补正式 Bayes 证据，优先用 `replay_weekly`，不要拿 `backfill` 冒充正式成熟度。

## 6. 正式推荐入口（一键闭环）

- **推荐容器**
  - 长跑统一用：`scheduler_iofast`
- **正式命令**
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/refresh_bayes_evidence_closure.py --start-day <YYYY-MM-DD> --end-day <YYYY-MM-DD> --plan-root reports/trader_plans"`
- **这条命令实际会做 5 件事**
  - 用 `replay_weekly_offline_eval_history` 补 governed-safe 周度 history
  - 刷 `weekly_evidence_progress_last.json`
  - 刷 `score_return_calibration_last.json`
  - 刷 `position_sizing_posterior_last.json`
  - 尝试刷新 `position_sizing_mode_policy_last.json`

## 6.1 统一门槛来源（以后别再分叉）

- **正式默认契约**
  - `zservices/trading/position_sizing_mode_governance_contract.py`
- **默认晋级门槛**
  - `min_valid_windows = 8`
  - `min_delta_total_return = 0.001`
  - `max_drawdown_worsen_allowed = 0.0`
  - `max_age_days = 21`
- **固定门槛语义**
  - 只有当 Bayes 相比 `kelly_cap_only` 在统一窗口里平均多赚至少 `0.1%`，并且平均回撤没有更差，才允许自动晋级。
  - 该门槛用于避免“收益只多一点点，但回撤先变差”的假晋级，减少真钱仓位被噪声放大的风险。
- **固定一致性检查**
  - `weekly_governance_review` 和 `refresh_bayes_evidence_closure` 产出的 `position_sizing_mode_policy_last.json`，在同一份 compare 证据下必须给出同一结论。

## 6.2 现在自动复评怎么跑

- **频率**
  - 每周一次，挂在 `weekly_governance_review`
- **默认 compare 窗口**
  - `runtime_data/window_ends_position_sizing_52.txt`
- **窗口维护方式**
  - 周评审会把最新 `window_end` 滚入该文件，再按 `resume` 口径重跑 compare
- **人话**
  - 以后不用再靠人记得“这周要不要再测一次 Bayes/Kelly”；系统会自己复评，看它有没有资格晋级。
- **UI 通知**
  - 复评完成后会写入统一告警事实（Alert SSOT）
  - 你可以在“告警中心”或“交易计划页的仓位原因解释”里看到结果

## 7. 什么时候该跑这条闭环

- **场景 1：Bayes 经常降级**
  - 看到 `missing_score_return_calibration`
  - 或 `insufficient_calibration_data:*`
  - 或 `insufficient_posterior_data:*`
- **场景 2：新补了一批历史计划**
  - 需要把旧计划转成 governed-safe 周度证据。
- **场景 3：新人 / 新 AI 接手后不确定证据是否过期**
  - 先跑一次，再读 `*_last.json` 状态，比猜更可靠。

## 8. 什么时候不用急着修

- **最近几周 `60d` 还是 0**
  - 只要旧连续周证据足够，这不代表系统坏了。
  - 人话：最新那几周本来就没法马上知道 60 天后的结果。
- **`position_sizing_mode_policy_last.json` 仍未 ready**
  - 先检查 `runtime_data/position_sizing_mode_offline_compare_batch_last.json` 是否存在、是否足够新。
  - 如果原因是 `compare_batch_mode_mismatch`，人话是：这次 compare 的 A/B 模式口径对不上，当前自动选模证据无效；不能据此把正式默认从 `market_regime_position_overlay_v1` 切回 `auto` 或 `bayes_kelly`。
  - 人话：Bayes 证据成熟，不等于自动模式选择证据也一定成熟；两条证据要分别看。

## 9. 闭环后的验收顺序（推荐）

- **第 1 看**
  - `runtime_data/weekly_evidence_progress_last.json`
  - 看 governed-safe 周度样本是不是变多了。
- **第 2 看**
  - `runtime_data/score_return_calibration_last.json`
  - 重点看：
    - `diagnostics.status`
    - `diagnostics.reason`
    - `diagnostics.ready_for_governed_enforce`
    - `diagnostics.samples_by_horizon`
- **第 3 看**
  - `runtime_data/position_sizing_posterior_last.json`
  - 重点看：
    - `diagnostics.status`
    - `diagnostics.reason`
    - `diagnostics.ready_for_governed_enforce`
    - `governed.window_end_latest`
- **第 4 看**
  - `runtime_data/position_sizing_mode_policy_last.json`
  - 重点看：
    - `decision.mode_selected`
    - `decision.reason_human / reason`
    - `diagnostics.ready_for_governed_enforce`
- **第 5 看**
  - 重新生成的计划诊断里：
    - `diagnostics.position_sizing.auto_mode_resolution`
    - `diagnostics.position_sizing.bayes_gate`

## 9.1 配套影响面别漏掉（实施时必须同步）

- 如果这次只是在补周度证据
  - 以上 `*_last.json` 验收就够了。
- 如果这次改了后验字段、理由字段或 ready 口径
  - 还要同步检查：
    - `cloud_review`（云端只读复盘，人话：发给云端 AI 的综合说明）
    - `review_case_pack / review_memory`
    - `evaluation_asset_manifest`
    - `profit_path_diagnostics`
- 推荐最小 smoke
  - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_cloud_review_payload.py"`
  - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_evaluation_asset_manifest.py"`
  - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_profit_path_diagnostics.py"`
- 人话
  - 不能只让 Bayes 自己变聪明，却让复盘、记忆、赚钱诊断还读旧字段；那样后面的人会看不懂到底哪里真的提升了。

## 10. 未来是否还会再次出现

- **governed 样本不足**
  - 未来仍可能出现，但现在有了正式闭环入口，属于“可机械修复”，不是再靠人临时拼命令。
- **60d 时间边界**
  - 未来在最新几周仍会自然出现。
  - 这不是故障，也不应该被“硬修成假成熟”。
- **机制上的改进结论**
  - 以后要做的是：
    - 正常周度持续积累 `real_weekly`
    - 需要加速时用 `replay_weekly`
    - 不用 `backfill` 冒充 governed
  - 人话：时间边界不能消灭，但证据维护可以做成稳定流程，不再长期卡住业务。
