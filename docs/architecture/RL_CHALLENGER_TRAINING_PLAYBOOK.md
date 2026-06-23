# 文件路径：docs/architecture/RL_CHALLENGER_TRAINING_PLAYBOOK.md
# 文件名：RL_CHALLENGER_TRAINING_PLAYBOOK.md
# 文件职责：沉淀 RL challenger 研究/挑战阶段的方法、规则、经验教训与更新纪律，帮助新窗口 AI 复用已验证经验，减少重复试错。
#
# 开头注释：
# - 后续每次 RL 研究，只在“方法结论真的变了”时更新本文。
# - 不要把普通 batch 日志、单次漂亮 trial 数值或还没复现的直觉继续灌进本文。

# RL Challenger 训练方法手册

## 结论小结

- 目标：沉淀会改变训练方法选择的稳定经验，帮助新窗口 / 新 AI 先做出可晋级 challenger，而不是重复追逐单次漂亮数值。
- 为什么要做：如果这些经验只存在于聊天上下文、handoff 或零散 runtime 产物里，新窗口很容易重复走弯路，尤其会反复忘记 same-window 公平对比、relative incumbent 主逻辑、以及 explorer 当前真正的主矛盾。
- 做完如何判断有没有用：后续 AI 进入 RL 研究 / Optuna / challenger / promotion 相关任务时，能按本文先做 fair baseline、识别重点 trader、继承已验证有效的搜索结构，并在方法判断变化时持续更新本文。

## 1）定位与边界

- 本文只负责：
  - challenger 研究 / 挑战阶段的方法、规则、经验教训；
  - 4 trader 共享训练骨架与 trader 个性参数的读法；
  - research gate 和 formal promotion gate 如何对齐业务语义；
  - 什么时候该继续跑，什么时候该止损改结构。
- 本文不替代：
  - `docs/architecture/RL_TRAINING_GOVERNANCE.md` 的正式治理与红线；
  - `docs/architecture/RL_MAINLINE_GUIDE.md` 的正式主线入口；
  - `docs/architecture/PROJECT_CONTRACTS.md` 的发布级契约。
- 人话：
  - 本文是“怎么更容易训出可晋级 challenger”的方法手册，不是第二份治理母文档。

## 2）新窗口 / 新 AI 固定读法

本节路径是截至 `2026-06-23` 的当前证据样本；进入实际调试前，必须先查 current / latest 事实，再把下列路径作为方法证据或历史对照，不得把它们默认当成永久最新结果。

1. 先看当前 incumbent 事实：
   - `runtime_data/trader_rl_incumbent_registry.json`
2. 再看 current-formal same-window 公平基线：
   - `runtime_data/production_aligned_replay_last__fair25d_roll20_formal_current_20260623c.json`
   - `runtime_data/trading_plan_offline_eval_history/2026-06-22_c872741db37a_trading_plan_offline_eval.json`
3. 再判断当前应该优先挑战哪个 trader：
   - 优先选近窗最弱、最有望先做出可晋级 challenger 的 trader；
   - 不默认 4 个 trader 一起重训。
4. 再看最近失败 batch 和最近强冠军 manifest：
   - 先继承有效结构，再决定下一轮 search space。

### 2.1）公平基线字段口径

- `window_end`、plan root、history 路径与 replay 运行上下文：
  - 先读 `runtime_data/production_aligned_replay_last__fair25d_roll20_formal_current_20260623c.json`
- 4 trader 同窗公平结果：
  - 读 `runtime_data/trading_plan_offline_eval_history/2026-06-22_c872741db37a_trading_plan_offline_eval.json`
  - 当前 4 个 trader 的固定读法是：
    - `results.stable__20.candidate.metrics.total_return = 10.4343%`
    - `results.trend__20.candidate.metrics.total_return = 8.5763%`
    - `results.opportunistic__20.candidate.metrics.total_return = 15.3152%`
    - `results.explorer__20.candidate.metrics.total_return = 0.9933%`
- 不要误读：
  - 当前 same-window 公平结果直接看 `candidate.metrics.total_return`
  - 不要把顶层空字段、baseline 字段或别的历史窗口字段误当当前公平基线

## 3）固定方法规则

- 规则 1：研究阶段先做“可晋级 challenger”，不是先追绝对 `3.5%`。
  - 正确问题：在 same-window、same-semantic、relative-incumbent 下，是否有结构性更优 challenger。
- 规则 2：所有公平对比先同窗。
  - 当前推荐公平基线：近期 `25` 交易日 current-formal replay，再读其中 rolling20。
  - 不允许拿新模型的近期市场表现去对比 incumbent 的历史市场表现。
- 规则 3：research objective 默认先贴真钱 after-fee 语义。
  - 默认优先 `formal_money_primary_v1`。
  - `formal_money_hold_primary_v1` 只在“已经有 viable challenger，且要专项修 holding 风格”时再上。
- 规则 4：quality guard 要保护真钱质量，但不要过早把非主矛盾写成第一排序目标。
  - 默认优先 `formal_quality_guard_v2_wide_v1`。
  - 若 fill / after-fee / lot-blocked 持续塌陷，再收紧或改结构。
- 规则 5：若 batch 出现系统性 execution / fill collapse，不机械扩 trial。
  - 先改 objective、param section、selection reuse、trader focus，再决定是否继续。
- 规则 6：正式晋级继续看 relative incumbent 的结构性改进。
  - 如果 challenger 在同窗、同语义下已经结构性打赢 incumbent，不应被“没达到某个绝对数值目标”机械卡死。

## 4）4 trader 共享骨架与个性化参数的读法

### 4.1 该共享的

- 共享 observation / env / action 家族：当前正式仍以 `seat_portfolio_v1` + `continuous_target_position` 为主。
- 共享课程主框架：
  - `window_days=80`
  - `recent_adaptation_window_days=30`
  - `current_market_window_days=30`
  - `window_size=20`
- 共享 formal repeat 语义：`formal_repeat_selection_mode=same_pool`，减少 compare 噪音。
- 共享 challenger 验收思路：after-fee、recent、rolling20、drawdown、execution friction 都要看，不能只盯单个漂亮指标。

### 4.2 不该强行共享的

- `preferred_holding_count_*`
- `holding_count_penalty_coef`
- `turnover_penalty_coef`
- `fine_selection_priority_ratio`
- `fine_selection_min_ordered_count`
- `fine_selection_backfill_shuffle`
- `ent_coef` / continuation scales
- trader 风格目标
- 人话：
  - 4 个 trader 可以共用训练骨架，但不能用一把尺子把 4 个性格抹平。

## 5）当前已验证的经验

### 5.1 共享经验

- `2026-06-16 ~ 2026-06-19` 当前 4 个 incumbent 都沿正式主链晋级，且当前冠军 manifest 普遍保留 `selection_mode=reused_artifact` 与 same-pool 语义，说明“固定候选池、减少票池抖动”对公平 compare 和晋级是有帮助的。
- 近窗公平基线（`window_end=2026-06-22`，rolling20 窗口 `2026-05-25 ~ 2026-06-22`）显示：
  - `stable = 10.4343%`
  - `trend = 8.5763%`
  - `opportunistic = 15.3152%`
  - `explorer = 0.9933%`
- 方法结论：
  - 当前主矛盾在 `explorer`，不是 4 个 trader 都需要同等强度重训。

### 5.2 stable / trend / opportunistic

- 这 3 个 trader 当前近窗 rolling20 明显强于中期目标，说明“共享课程 + trader-aware reward shaping + 个性参数分流”这条总体设计是成立的。
- 对这 3 个 trader，优先策略不是频繁重写正式 schedule，而是用 same-window challenger-first 方式看有没有新 challenger 真能打赢 incumbent。

### 5.3 explorer 专项

- 强 explorer 冠军证据：
  - `runtime_data/training_runs/rl_explorer_20260619_094003_130/manifest.json`
- 这次强冠军的可借鉴结构：
  - `selection_mode=reused_artifact`
  - 可把候选池结构简记为 `24 / 48 / 4`：
    - `broad_symbol_count=24`
    - `fine_symbol_count=48`
    - `holdout_count=4`
  - 这个 `4` 指的是 holdout 数，不是 preferred holding
  - `fine_selection_priority_ratio=0.3`
  - `fine_selection_min_ordered_count=48`
  - `turnover_penalty_coef=0.00018`
  - `holding_count_penalty_coef=0.006`
  - `risk_pressure_reward_scale=0.0`
  - `buy_fill_ratio_total_mean=0.8424`
  - `trade_win_rate_mean=0.5657`
  - `profitability_after_fee=1.2535`
  - `rolling_20d_profitability_after_fee_p50=8.4293%`
- 当前正式 explorer base schedule 与这组强冠军存在明显偏移：
  - 当前 base schedule 更像：
    - `preferred_holding_count_min/max = 4/6`
    - `holding_count_penalty_coef = 0.004`
    - `turnover_penalty_coef = 0.00009`
    - `risk_pressure_reward_scale = 0.30`
    - `fine_selection_priority_ratio = 0.2`
    - `fine_selection_min_ordered_count = 48`
- 方法结论：
  - explorer 当前更像“研究结构失配”，不是“explorer 天生训不出来”。
  - explorer 先该回到更接近强冠军的 execution / fill 友好结构，再谈 holding 修形。

## 6）最近失败样本给出的稳定教训

- 失败 batch：
  - `runtime_data/experiments/optuna_batch/optuna_batch_rl2trader_phase1_execfocus_traderaware_20260623c_20260623_034200/summary.json`
  - `runtime_data/experiments/optuna/optuna_explorer_rl2trader_phase1_execfocus_traderaware_20260623c_20260623_034204/summary.json`
- 关键事实：
  - explorer 被显式覆盖为：
    - `objective_mode = formal_money_hold_primary_v1`
    - `secondary_acceptance_mode = formal_quality_guard_v2`
    - `selection_artifact_path = ""`
  - 结果：
    - `completed_trial_count = 0`
    - `pruned_trial_count = 6`
    - `6/6` 全部落在 `persistent_after_fee_roll20_fill_collapse_hard_pruned`
  - 首个 trial 的典型塌陷读法：
    - `buy_fill_ratio_total_mean = 0.2457`
    - `lot_blocked_ratio = 0.6216`
    - `preferred_holding_count_min/max = 4/5`
    - `fine_selection_priority_ratio = 0.45`
    - `fine_selection_min_ordered_count = 64`
- 方法结论：
  - 对 explorer，holding-first 在当前窗口下会过早放大非主矛盾。
  - 当 `after_fee`、`rolling20`、`fill_ratio`、`lot_blocked_ratio` 同时塌陷时，应先修 research structure，不应继续把 holding 罚则前置。

### 6.1）“接近 3.5%”但不能晋级的典型误判样本

- 代表样本：
  - `runtime_data/experiments/optuna/optuna_explorer_explorer_moneyprimary_phase1_manual_20260621_1602_20260621_084118/summary.json`
- 为什么它容易误判：
  - 这组 study 是 `formal_money_primary_v1 + formal_quality_guard_v2_wide_v1`
  - `completed_trial_count = 10`
  - 有 trial 的 `rolling_20d_profitability_after_fee` 可以到 `0.0236819203`（约 `2.3682%`），肉眼看会误以为“已经快接近目标了”
  - 但当前不应把某个 `1.95% / 2.13% / 2.37%` 的单点数值固定包装成阶段里程碑；真正该看的仍是 same-window 下 `after_fee / fill / blocked / relative incumbent` 是否一起成立
- 但它为什么仍然不能当可晋级 challenger：
  - 真钱语义仍明显不成立：
    - 即使 rolling20 最高那条，`profitability_after_fee` 仍只有 `-0.3282696894`
  - execution 质量也没恢复到健康状态：
    - rolling20 最高那条的 `buy_fill_ratio_total_mean = 0.3308015387`
    - 即便较常被引用的那条 `2.1316%` 样本，`buy_fill_ratio_total_mean = 0.4363236717`
    - 这两条都仍低于当前最小补证通过线 `0.45`
  - `selection_reason` 也不是“通过”，而是 `drawdown_guard_missing` / `profitability_after_fee_too_low`
- 和 explorer 历史强冠军相比，它更像哪类反模式：
  - 两者 `window_days` 都是 `365`，所以问题不只是课程长短
  - 真正差异更集中在：
    - 强冠军：`selection_mode=reused_artifact`
    - 近目标无效样本：`selection_artifact_path=""`
    - 强冠军：`fine_selection_min_ordered_count=48`
    - 近目标无效样本：`fine_selection_min_ordered_count=120`
    - 强冠军：`risk_pressure_reward_scale=0.0`
    - 近目标无效样本：`risk_pressure_reward_scale=0.1 ~ 0.3`
    - 强冠军：`buy_fill_ratio_total_mean=0.8424`
    - 近目标无效样本：`buy_fill_ratio_total_mean=0.4363 ~ 0.4697`
    - 强冠军：`profitability_after_fee=1.2535`
    - 近目标无效样本：`profitability_after_fee=-0.3378 ~ -0.3646`
- 方法结论：
  - “rolling20 数值接近”不等于“可晋级 challenger”
  - 若不同时满足 same-window、after-fee、fill 和 relative-incumbent 语义，不能把这类样本包装成 ready 候选
  - 对 explorer 来说，当前更该优先避开的反模式是：
    - 空 `selection_artifact_path`
    - `min_ordered` 过宽到 `120`
    - `risk_pressure_reward_scale` 偏高
    - fill 只在 `0.43 ~ 0.47` 附近徘徊

### 6.2）当前对外统一口径

- 若后续需要一句话概括这组 research-only 样本，推荐固定写法：
  - `2026-06-21` 这组 `formal_money_primary_v1 + formal_quality_guard_v2_wide_v1` 的 explorer study，单点最高 `rolling20` 可到 `2.3682%`，但 `after_fee` 仍为负、fill 仍不足，因此它不是可晋级 challenger。
- 不推荐的说法：
  - 把某个 `1.95% / 2.13% / 2.37%` 单点数值单独拿出来，包装成“已经接近目标”
  - 只报 rolling20，不同时交代 `after_fee / fill / blocked`

## 7）当前推荐的 challenger-first 研究顺序

1. 先跑 fair baseline，确认 current winner 和 weakest trader。
2. 若 3 个 trader 近窗已显著强于中期目标，而 1 个 trader 明显落后，优先 trader-first，不默认 4-trader 并行。
3. 优先沿最近强冠军附近开局：
   - reused selection artifact
   - same-pool repeat
   - money-primary objective
   - wide quality guard
   - 保 execution / fill 不塌
4. 出现 below-zero after-fee + low fill + high lot-blocked 的组合时，直接当结构问题，不当“多跑几次就会好”。
5. 只有当 challenger 已经能稳定超过 incumbent 同窗基线后，再进入 confirm 或更细的 holding / 风格专项优化。

## 8）研究门禁与正式门禁如何对齐

- research gate 的任务：
  - 更快找出有希望的 challenger；
  - 尽早淘汰 execution / fill 崩坏的方向；
  - 不把研究阶段变成第二套正式发布门。
- formal gate 的任务：
  - 在 same-window、same-semantic 下判断是否能替换 incumbent；
  - 防止把 research-only 漂亮数值直接误晋级。
- 当前协调判断：
  - 正式晋级门 `relative incumbent` 主逻辑应保持；
  - 研究阶段默认也应尽量贴近同一业务语义，所以默认 `formal_money_primary_v1 + formal_quality_guard_v2_wide_v1` 比 `holding-first` 更协调；
  - 真正失配的不是 formal gate，而是 explorer 某些 research override 把 holding 过早前置。

## 8.1）当前整体设计协调性判断

- 共享骨架：总体协调
  - 4 trader 当前正式课程仍统一在 `80/30/30/20` 语义上；
  - `formal_repeat_selection_mode=same_pool` 统一保留；
  - `seat_portfolio_v1 + continuous_target_position` 没有脑裂出第二套主训练骨架。
- trader 个性参数：总体协调
  - `stable / trend / opportunistic` 的当前正式 schedule 已体现不同换手、持有、选池优先级与风险偏好；
  - 这说明“共享训练骨架 + trader 个性参数分流”这条总设计本身是成立的。
- research gate 默认值：基本协调
  - `tools/run_optuna_research_batch.py` 与 `tools/run_optuna_research_once.py` 当前默认就是
    - `formal_money_primary_v1`
    - `formal_quality_guard_v2_wide_v1`
  - 这和“先找可晋级 challenger”的业务目标是一致的。
- formal gate：当前协调，不建议先动
  - 正式晋级仍看同窗、同语义、relative incumbent 的结构性改进；
  - 这和当前业务目标一致，不是 explorer 当前主矛盾。
- explorer 当前失配点：research override 层
  - 当前 explorer 正式 base schedule 是：
    - `turnover_penalty_coef=0.00009`
    - `holding_count_penalty_coef=0.004`
    - `risk_pressure_reward_scale=0.30`
    - `fine_selection_priority_ratio=0.2`
    - `fine_selection_min_ordered_count=48`
  - explorer 历史强冠军更接近：
    - `selection_mode=reused_artifact`
    - `turnover_penalty_coef=0.00018`
    - `holding_count_penalty_coef=0.006`
    - `risk_pressure_reward_scale=0.0`
    - `fine_selection_priority_ratio=0.3`
    - `fine_selection_min_ordered_count=48`
  - explorer 最近失败的 `exec_focus` 搜索空间更偏向：
    - `preferred_holding=4~5`
    - `fine_selection_priority_ratio=0.3~0.45`
    - `fine_selection_min_ordered_count=64/80`
    - 再叠加 `formal_money_hold_primary_v1 + formal_quality_guard_v2`
  - 结果就是：research search space 离 explorer 最近强证据更远，离“holding 更像”更近。
- 当前最值得优化的层次顺序：
  1. explorer research objective / search space
  2. explorer execution / fill / lot-blocked 恢复
  3. explorer confirm 候选筛选
  4. 最后才考虑 formal gate 是否要改

## 8.2）当前 explorer-first 最小研究起点

- 若下一轮只做最小补证，优先从以下结构起跑：
  - `trader = explorer`
  - `selection_mode = reused_artifact`
  - `objective_mode = formal_money_primary_v1`
  - `secondary_acceptance_mode = formal_quality_guard_v2_wide_v1`
  - `param_section = schedule_overrides_explorer_reconfirm_v1`
- 当前已核到的 `schedule_overrides_explorer_reconfirm_v1` 关键显式值：
  - `turnover_penalty_coef = 0.00018`
  - `holding_count_penalty_coef = 0.006`
  - `risk_pressure_reward_scale = 0.0`
  - `fine_selection_priority_ratio = 0.3`
  - `fine_selection_min_ordered_count = 48`
  - `fine_selection_backfill_shuffle = true`
  - `preferred_holding_count_min = 3~4`
  - `preferred_holding_count_max = 6`
- 选择这个起点的原因：
  - 它比 `exec_focus_v1 / v2` 更接近 explorer 历史强冠军；
  - 它保留 holding 软约束，但不把 holding 放到真钱能力前面；
  - 它把 `turnover / risk_pressure / priority_ratio / min_ordered` 拉回更有历史证据的区间。
- 但要明确：
  - 这不是对 explorer 历史强冠军的 1:1 复刻；
  - 它更像“先把最关键的真钱能力相关参数拉回成功带，再保留一部分更宽松的 holding 空间”；
  - 尤其 holding 目标仍比历史强冠军更松：历史强冠军更接近 `6~7`，而 `reconfirm_v1` 仍在 `3~4 / 6`。

## 8.3）当前 canonical explorer-only research 命令模板

- 用途：
  - 只做 explorer 的 challenger-first 最小补证；
  - 先验证能否恢复 `after_fee / fill / rolling20`，不直接冒充 confirm 或 formal challenger。
- 当前入口支持：
  - `tools/run_optuna_research_batch.py --help` 已确认支持：
    - `--trader-types`
    - `--max-parallel-traders`
    - `--param-section-by-trader`
    - `--selection-artifact-path-by-trader`
    - `--objective-mode-by-trader`
    - `--secondary-acceptance-mode-by-trader`
    - `--schedule-mode`
    - `--window-days`
    - `--stage1-timesteps`
    - `--stage2-timesteps`
    - `--eval-episodes`
    - `--n-trials`
    - `--study-tag`
- explorer-only 读取注意：
  - `python tools/diagnostics/check_rl_optuna_batch_readiness.py --json` 当前主要服务“较重 4-trader batch readiness”；
  - 若最近成功完成的 batch 不是完整 `stable,trend,opportunistic,explorer`，它会因为 `trader_set_mismatch` 报 `not_ready`；
  - 对当前 `explorer-only` 最小补证，这个结果不能直接当成 explorer 方案本身不可开跑，只能当成“它不是完整 4-trader batch readiness 绿灯”来理解。
- 当前可直接复用的命令模板：

```bash
docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/run_optuna_research_batch.py --trader-types explorer --max-parallel-traders 1 --param-section-by-trader explorer:schedule_overrides_explorer_reconfirm_v1 --selection-artifact-path-by-trader explorer:runtime_data/training_runs/rl_explorer_20260619_094003_130/selection_symbols.json --objective-mode-by-trader explorer:formal_money_primary_v1 --secondary-acceptance-mode-by-trader explorer:formal_quality_guard_v2_wide_v1 --schedule-mode formal --window-days 80 --stage1-timesteps 200000 --stage2-timesteps 80000 --eval-episodes 12 --max-broad-symbols 240 --max-fine-symbols 360 --n-trials 6 --study-tag explorer_challenger_first_reconfirm_v1 --json"
```

- 开跑前固定汇报口径：
  - 本轮目的：只做 explorer，先做出 same-window / same-semantic 下有机会结构性打赢 incumbent 的 challenger
  - 为什么现在跑：explorer 当前主矛盾已收敛到 research 结构失配，继续原样跑只会重复 prune
  - 使用容器：`scheduler_iofast`
  - 训练量：`stage1=200000`、`stage2=80000`、`eval_episodes=12`、`n_trials=6`
  - 通过标准：
    1. 不再 `6/6 hard prune`
    2. `profitability_after_fee >= 0`
    3. `buy_fill_ratio_total_mean >= 0.45`
    4. `rolling20 > 0.9933%`
    5. 再判断是否值得进 confirm
  - 失败标准：
    1. 再次持续 fill / lot_blocked collapse
    2. `after_fee` 继续整体为负
    3. `rolling20` 仍回不到 incumbent 同窗以上
    4. 若方向不对，不机械扩 trial，直接重写下一轮设计

## 8.4）开跑前设计说明模板

- 用途：
  - 在真正开跑前，把本轮 research 的目的、依据、训练量、通过标准、失败标准写成固定口径；
  - 避免又回到“先跑再解释”的混乱状态。
- 当前 explorer-only challenger-first 推荐写法：
  - 本轮目的：
    - 只做 explorer，先做出 same-window / same-semantic 下有机会结构性打赢 incumbent 的 challenger
  - 为什么现在跑：
    - 近窗 formal 公平基线里 explorer 只有 `0.9933%`
    - 最近 `exec_focus + hold_primary + v2` 已经 `6/6 hard prune`
    - 当前 blocker 已收敛为 research 结构失配 + execution/fill/friction collapse
  - 为什么不是继续原样跑：
    - 原样跑只会继续把 holding 前置到真钱能力前面
    - 最近失败批次已证明空 `selection_artifact_path`、低 fill、高 blocked 会系统性把 explorer 推进 hard prune
  - 本轮固定结构：
    - `trader = explorer`
    - `selection_mode = reused_artifact`
    - `objective_mode = formal_money_primary_v1`
    - `secondary_acceptance_mode = formal_quality_guard_v2_wide_v1`
    - `param_section = schedule_overrides_explorer_reconfirm_v1`
  - 训练量：
    - `stage1=200000`
    - `stage2=80000`
    - `eval_episodes=12`
    - `n_trials=6`
  - 通过标准：
    1. 不再 `6/6 hard prune`
    2. `profitability_after_fee >= 0`
    3. `buy_fill_ratio_total_mean >= 0.45`
    4. `rolling20 > 0.9933%`
    5. 再判断是否值得进 confirm
  - 失败标准：
    1. 再次持续 fill / lot_blocked collapse
    2. `after_fee` 继续整体为负
    3. `rolling20` 仍回不到 incumbent 同窗以上
    4. evidence 若继续指向错误方向，不机械扩 trial，直接重写下一轮设计

## 8.5）当前 ready-to-send 决策卡（2026-06-23）

- 当前主问题：
  - 不是“4 个 trader 一起怎么追 `3.5%`”
  - 而是“explorer 能不能先做出 same-window / same-semantic 下可晋级的 challenger”
- 当前 formal 基线：
  - `window_end = 2026-06-22`
  - 当前公平 rolling20 窗口 = `2026-05-25 ~ 2026-06-22`
  - explorer incumbent 同窗结果 = `0.9933%`
- 当前 research 结论：
  - 最近 `formal_money_primary_v1 + formal_quality_guard_v2_wide_v1` 的 explorer study 里，单点最高 `rolling20` 可到 `2.3682%`
  - 但同一条样本仍是：
    - `profitability_after_fee = -0.3283`
    - `buy_fill_ratio_total_mean = 0.3308`
  - 所以它不是可晋级 challenger，只能算“说明 rolling20 可能上探过，但真钱语义仍未成立”
- 当前行动判断：
  - research：可以开，但只建议按 explorer-only challenger-first 最小补证口径开
  - confirm：暂不建议
  - formal challenger：暂不建议
- 当前最该先改什么：
  - explorer research 的 objective + search structure
- 为什么这比继续原样跑更重要：
  - 最近 `exec_focus + hold_primary + v2` 已经 `6/6 hard prune`
  - evidence 已明确指向 research 结构失配 + execution/fill/friction collapse
- 当前推荐动作：
  - 只做 explorer
  - 用 reused artifact
  - 用 `formal_money_primary_v1 + formal_quality_guard_v2_wide_v1`
  - 优先恢复 `after_fee / fill / blocked / trade_win_rate`
  - 不机械扩 trial

## 8.6）可直接发送的开跑汇报词

- 用途：
  - 用户已同意进入第一轮最小补证 research 时，可直接复用这段汇报词，再执行 8.3 的 explorer-only 命令模板。
- 推荐文案：

```text
结论小结（北京时间 YYYY-MM-DD HH:MM）

- 本轮目的：
  - 只做 explorer，先做出 same-window / same-semantic 下有机会结构性打赢 incumbent 的 challenger。
- 为什么现在跑：
  - 当前 formal 公平基线里，explorer 近窗同窗结果只有 0.9933%，是 4 个 trader 里最弱的。
  - 最近 `exec_focus + hold_primary + v2` 已经让 explorer `6/6 hard prune`，继续原样跑大概率只会重复失败。
  - 当前 blocker 已收敛为 research 结构失配 + execution/fill/friction collapse，不是 formal gate 本身。
- 使用容器：
  - `scheduler_iofast`
- 训练量：
  - `stage1=200000`
  - `stage2=80000`
  - `eval_episodes=12`
  - `n_trials=6`
- 本轮固定结构：
  - `trader = explorer`
  - `selection_mode = reused_artifact`
  - `objective_mode = formal_money_primary_v1`
  - `secondary_acceptance_mode = formal_quality_guard_v2_wide_v1`
  - `param_section = schedule_overrides_explorer_reconfirm_v1`
- 通过标准：
  1. 不再 `6/6 hard prune`
  2. `profitability_after_fee >= 0`
  3. `buy_fill_ratio_total_mean >= 0.45`
  4. `rolling20 > 0.9933%`
  5. 再判断是否值得进 confirm
- 失败标准：
  1. 再次持续 fill / lot_blocked collapse
  2. `after_fee` 继续整体为负
  3. `rolling20` 仍回不到 incumbent 同窗以上
  4. evidence 若继续指向错误方向，不机械扩 trial，直接重写下一轮设计
```

## 9）何时更新本文

- 只在以下情况更新：
  - 新冠军正式晋级，且方法判断发生变化；
  - 同窗公平基线改变了“当前主矛盾是谁”；
  - 某类失败连续重复，已经形成稳定教训；
  - 某个 search structure 连续多次有效，已可上升为方法规则。
- 不要为了以下内容更新：
  - 单次 trial 漂亮数值；
  - 没改变方法判断的普通 batch 日志；
  - 还没复现的直觉。
- 每次更新至少写清：
  - 日期；
  - 适用范围（`shared / stable / trend / opportunistic / explorer / gate`）；
  - 结论；
  - 证据路径；
  - 是 `formal` 还是 `research-only`。

## 10）最近已沉淀的方法级笔记

- `2026-06-23 | shared | formal`
  - 结论：当前 same-window fair baseline 下，真正优先级是 `explorer-first`，不是 4 个 trader 平推重训。
  - 证据：
    - `runtime_data/production_aligned_replay_last__fair25d_roll20_formal_current_20260623c.json`
    - `runtime_data/trading_plan_offline_eval_history/2026-06-22_c872741db37a_trading_plan_offline_eval.json`
- `2026-06-23 | explorer | research-only`
  - 结论：`exec_focus + hold_primary + v2` 组合在当前窗口会把 explorer 直接推入 execution / fill collapse，不能再当默认起手式。
  - 证据：
    - `runtime_data/experiments/optuna_batch/optuna_batch_rl2trader_phase1_execfocus_traderaware_20260623c_20260623_034200/summary.json`
    - `runtime_data/experiments/optuna/optuna_explorer_rl2trader_phase1_execfocus_traderaware_20260623c_20260623_034204/summary.json`
- `2026-06-23 | explorer | research-only`
  - 结论：单点 `rolling20` 接近中期目标，不等于已经有 ready challenger；必须同时交代 `after_fee / fill / blocked / relative incumbent`。
  - 证据：
    - `runtime_data/experiments/optuna/optuna_explorer_explorer_moneyprimary_phase1_manual_20260621_1602_20260621_084118/summary.json`
- `2026-06-19 | explorer | formal`
  - 结论：explorer 强冠军不是靠“更长 holding”赢的，更像是靠 reused-artifact、较稳 execution、较高 fill 和较高 trade win rate 赢的。
  - 证据：
    - `runtime_data/training_runs/rl_explorer_20260619_094003_130/manifest.json`
