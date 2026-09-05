# 文件路径：docs/howto/bayes_evidence_maintenance.md
# 文件名：bayes_evidence_maintenance.md
# 文件职责：说明 Bayes 仓位证据的退役边界、保留产物与显式研究口径。
## 1. 当前正式语义
- Bayes/Kelly 是中游证据治理层，负责可信度、调仓证据与仓位缩放。
- Bayes/Kelly 不替代上游选股，不替代 RL 在 trader 内的局部动作决策，也不是第二套 trader 主脑。
- 当前默认状态：Bayes/Kelly 自动维护已退役。其历史生产计划 offline-eval 输入与 `refresh_bayes_evidence_closure.py` 已同步退役，不能再被重建为仓位证据。
- 当前可保留的显式研究入口仅限有独立、可审计输入的仓位模式 compare；`update_position_sizing_posterior_once.py` 不得以已退役历史目录作为默认输入。
- `tools/calibrate_score_return_once.py` 默认只读；若要兼容写入旧全局 calibration latest/history，必须显式传 `--write-legacy-global`，且该产物仍不是当前正式 SSOT。
- `tools/update_position_sizing_posterior_once.py` 同样默认只读打印；只有显式 `--write-legacy-global` 才写入已退役 posterior latest/history。两个底层生成服务的 `write` 默认值均为 `False`，防止调用方遗漏参数时重建脑裂产物。
- 研究 compare 的证据绑定由 `zservices/trading/research_evidence_resolver.py` 统一校验：调用方必须显式指定 run-scoped 路径；报告声明日期晚于当前 `window_end`、路径无效或误指旧全局 latest 时均 fail-closed。该解析只读，不扫描或恢复退役的全局 latest/history。
- 默认研究窗口跟随当前公平对比口径：25 个交易日；如需 5/20/60 等旧诊断窗口，必须在显式研究命令中手动传参。
- 历史/隔离研究产物（不是当前正式 SSOT）：
  - 由显式研究命令指定的隔离 score-return 校准报告（不得默认读取全局 latest）
  - `runtime_data/position_sizing_mode_policy_last.json`
- 当前正式默认边界：
  - 当前正式默认 `PositionSizing` 仍以 `config/config.json::trading_plan_generation.position_sizing.mode_requested=market_regime_position_overlay_v1` 为准；
  - `position_sizing_mode_policy_last.json` 只服务显式研究读板与显式 `mode_requested=auto` 请求；默认周评审不再读取或刷新它，不应误读成"今天正式默认已经切到 auto/Bayes"。
- 业务收益：保留 `auto/Bayes` 的可审计研究证据，同时避免默认周链继续维护一条当前正式默认不用的仓位缩放证据链，减少噪声和误读。
## 2. 固定验收口径
- 看显式研究命令传入的隔离 score-return 校准报告（不得使用已退役全局 latest）
  - `diagnostics.ready_for_governed_enforce == true`
  - `diagnostics.samples_by_horizon.25 > 0`（或至少不再长期为 0）
- 看 `runtime_data/position_sizing_mode_policy_last.json`
  - `decision.mode_selected` 有明确值
  - `diagnostics.ready_for_governed_enforce == true`
- 看交易计划诊断
  - `diagnostics.position_sizing.auto_mode_resolution`
  - `diagnostics.position_sizing.bayes_gate`
  - 人话：若当天显式请求了 `mode_requested=auto`，这里能直接看出为什么用了 Bayes，或者为什么没用。
## 3. 只读历史背景
- RL 职责迁移阶段曾重点澄清 Bayes/Kelly 的边界：它只解释"该不该信、该不该放大、为什么保守"。
- 判断赚钱链条时，仍按 `stock_selection_quality`、显式隔离仓位 compare、`profit_path_diagnostics` 三层串起来看：先区分是票选错、仓位放错，还是团队调权把利润吃掉。
- Bayes/Kelly 的治理输出只供显式研究读板和显式 `auto` 请求使用；默认周评审已退出该证据链。如需给 RL 做只读参考，必须遵守 `docs/architecture/PROJECT_CONTRACTS.md` 的字段边界。
## 4. 当前 Bayes 常见降级原因
- **原因 1：样本被污染**
  - 历史 `default` 计划里会混入 `policy_hold_carry_forward` 这类"政策续持、但没有 score"的记录；当前 canonical 新计划已不再继续生产这类行。
  - 这类记录不是模型打分，不该拿来做 `score -> return` 校准。
- **原因 2：governed-safe 周窗不够**
  - 只靠最近少量 `offline_eval_history`，很容易不够 `governed` 口径。
  - 人话：不是没有历史计划，而是"正式可用"的证据还没按统一标准补出来。
- **原因 3：长窗口天然要等时间成熟**
  - 如果显式研究传入 60d 等长窗口，而 `window_end` 很新，未来收益还没走完，就会出现对应 `samples_by_horizon` 为 0。
  - 这不是 bug，而是时间边界（人话：未来价格还没发生，系统不能假装知道）。
## 5. governed-safe / backfill / real_weekly 的区别
- **`real_weekly`**
  - 正常周末任务产生的真实周度证据。
  - 可以进入 governed（生产可用）证据。
- **`replay_weekly`**
  - 用历史计划做"连续周严格重放"的证据。
  - 必须连续周、不能挑好看的周。
  - 也属于 governed-safe（生产可用）证据。
- **`backfill`**
  - 只适合 dev / paper / 排障 / 阈值调试。
  - 不能直接拿来声称"生产证据已成熟"。
- **人话结论**
  - 以后想补正式 Bayes 证据，优先用 `replay_weekly`，不要拿 `backfill` 冒充正式成熟度。
- **按窗口绑定证据**
  - 批量 compare 的每个 `window_end` 独立校验 calibration/posterior；同一批次不能把最新窗口报告套到更早窗口。需要逐窗不同证据时，应按窗口分别提交显式研究任务，不引入自动目录扫描或第二套 manifest。
  - 报告 `inputs.evidence_resolution` 和 `preflight.resolution` 必须留存所选路径、证据日期和解析策略，便于审计未来数据泄漏。
  - 历史反事实 compare 可使用已满足 paper readiness 的 calibration/posterior；服务只在内存中将 paper 分支映射到消费者所需结构，并标记 `offline_compare_only_not_governed_enforce`。A/B 两臂必须按同一交易日解析同一证据身份；桥接结果不得写回 governed latest/history，也不得进入正式计划。Bayes 相关模式缺少有效 governed 或 paper 证据时，无论 `require_evidence` 参数为何值都必须拒绝运行，不能静默降级后继续比较。
## 6. 显式研究边界
- 旧 `refresh_bayes_evidence_closure.py` 已物理退役，不存在可恢复的一键闭环命令。
- 若重新评估 Bayes，只能从有独立、可审计输入的 position sizing mode compare 开始；结果保持 research-only，不自动刷新整套 Bayes latest/history，也不改变正式仓位模式。
- 长跑仍使用 `scheduler_iofast`；研究窗口优先使用当前 fair25d，旧 5/20/60 仅允许作为显式诊断参数。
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
  - 该门槛用于避免"收益只多一点点，但回撤先变差"的假晋级，减少真钱仓位被噪声放大的风险。
- **固定一致性检查**
  - 显式研究入口与 policy service 若读取同一份 compare 证据，必须调用同一 governance contract 并给出同一结论；默认 `weekly_governance_review` 不再读取 compare 或生成 policy，不得借周评审重建第二套 Bayes policy 算法。
## 6.2 当前自动复评状态
- **频率**
  - 默认自动复评已退役；周治理不再把 Bayes/Kelly 证据维护当成默认必跑链路。
- **默认 compare 窗口**
  - 默认周治理不再维护 compare 窗口；显式研究时仍可使用 `runtime_data/window_ends_position_sizing_52.txt`
- **窗口维护方式**
  - 显式研究入口按工具参数维护；周评审不再自动滚入最新 `window_end`
- **人话**
  - 现在默认不再为 Bayes/Kelly 自动消耗周度维护成本；只有明确要重新研究 `auto/Bayes` 是否值得恢复时，才显式运行本节研究入口。
- **UI 通知**
  - 默认周治理不再发送 Bayes/Kelly 自动复评告警
  - 显式研究若需要 UI 通知，必须单独设计并通过契约确认
## 7. 什么时候值得重新研究
- **场景 1：Bayes 经常降级**
  - 看到 `missing_score_return_calibration`
  - 或 `insufficient_calibration_data:*`
  - 或 `insufficient_posterior_data:*`
- **场景 2：新补了一批历史计划**
  - 需要把旧计划转成 governed-safe 周度证据。
- **场景 3：新人 / 新 AI 接手后不确定证据是否过期**
  - 先只读现有 `*_last.json` 的来源、窗口和新鲜度；证据不足时记录为不足，不得通过恢复旧 closure 脚本补齐。
## 8. 什么时候不用急着修
- **显式长窗口最近几周还是 0**
  - 只要 fair25d 证据足够，这不代表系统坏了。
  - 人话：长窗口未来收益本来就要等时间发生；它不能反推 fair25d Team Gate 证据无效。
- **`position_sizing_mode_policy_last.json` 仍未 ready**
  - 先检查 `runtime_data/position_sizing_mode_offline_compare_batch_last.json` 是否存在、是否足够新。
  - 如果原因是 `compare_batch_mode_mismatch`，人话是：这次 compare 的 A/B 模式口径对不上，当前自动选模证据无效；不能据此把正式默认从 `market_regime_position_overlay_v1` 切回 `auto` 或 `bayes_kelly`。
  - 人话：Bayes 证据成熟，不等于自动模式选择证据也一定成熟；两条证据要分别看。
## 9. 闭环后的验收顺序（推荐）
- **第 1 看**
  - 显式隔离的 score-return 校准报告路径
  - 重点看：
    - `diagnostics.status`
    - `diagnostics.reason`
    - `diagnostics.ready_for_governed_enforce`
    - `diagnostics.samples_by_horizon`
- **第 2 看**
  - `runtime_data/position_sizing_mode_policy_last.json`
  - 重点看：
    - `decision.mode_selected`
    - `decision.reason_human / reason`
    - `diagnostics.ready_for_governed_enforce`
- **第 3 看**
  - 重新生成的计划诊断里：
    - `diagnostics.position_sizing.auto_mode_resolution`
    - `diagnostics.position_sizing.bayes_gate`
## 9.1 配套影响面别漏掉（实施时必须同步）
- 如果这次只是在补周度证据
  - 以上 `*_last.json` 验收就够了。
- 如果这次改了后验字段、理由字段或 ready 口径
  - 还要同步检查：
    - `review_case_pack / review_memory`
    - `evaluation_asset_manifest`
    - `profit_path_diagnostics`
- 推荐最小 smoke
  - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_evaluation_asset_manifest.py"`
  - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_profit_path_diagnostics.py"`
- 人话
  - 不能只让 Bayes 自己变聪明，却让复盘、记忆、赚钱诊断还读旧字段；那样后面的人会看不懂到底哪里真的提升了。
## 10. 未来是否还会再次出现
- **governed 样本不足**
  - 未来仍可能出现，但现在有了正式闭环入口，属于"可机械修复"，不是再靠人临时拼命令。
- **长窗口时间边界**
  - 显式研究长窗口时，在最新几周仍会自然出现。
  - 这不是故障，也不应该被"硬修成假成熟"。
- **机制上的改进结论**
  - 以后要做的是：
    - 正常周度持续积累 `real_weekly`
    - 需要加速时用 `replay_weekly`
    - 不用 `backfill` 冒充 governed
  - 人话：时间边界不能消灭，但证据维护可以做成稳定流程，不再长期卡住业务。
