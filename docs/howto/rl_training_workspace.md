文件路径：docs/howto/rl_training_workspace.md
文件名：rl_training_workspace.md
文件职责：
- 说明 Web `RL训练总览` 页的正式职责、事实来源与适用场景；
- 帮助新人和 AI 快速区分"系统概览 / 云端归因设置 / RL训练总览"的边界，避免 UI 脑裂。

# RL训练总览页

## 0）当前定位

- Web `RL训练总览` 页只聚合已有 RL 正式事实，不新增第二套训练评估中心。
- 固定读法：当前正式冠军 -> 最近训练 -> 正式赚钱证据 -> 分层辅助证据 -> RL 归因 -> 云端训练后复盘。
- 训练结果窗口读法：主结果只看最近连续交易日 `40d` 内的 `滚动20日真钱能力（中位）`；若要判断当前模型是否值得替换正式冠军，必须继续去看近期连续交易日 `25d` 同窗的 `formal-current` 公平 compare，不再把 `最近20交易日正式离线收益` 当主读法。
- 本页用于判断"最近 RL 是否更强、问题更像在哪层"，不负责触发训练、晋升冠军或重算赚钱指标。

## 0.1）与 `RL_MAINLINE_GUIDE.md` 的关系（当前必须记住）

- 本文负责什么
  - 只负责说明 Web `RL训练总览` 页怎么读、读哪些正式事实、按什么顺序看。
- 本文不负责什么
  - 不负责重新定义"项目以后先做哪层"，也不负责把监督学习、Bayes-Kelly、Team Gate 的职责重新并回 RL。
- 当前固定原则
  - 这页虽然叫 `RL训练总览`，但并不代表"所有问题先怪 RL"。
  - 当前正式读法必须沿 `docs/architecture/RL_MAINLINE_GUIDE.md` 的分层顺序：先看选股、再看仓位可信度、再看 Team Gate 与赚钱链条，最后才回到 RL。

## 1）页面边界

- 这页回答什么
  - 当前正式冠军是谁；
  - 最近训练有没有在跑、最近一轮训练结果如何；
  - 正式赚钱证据最近对 4 个 trader 是正是负；
  - RL 当前更像卡在上游选股、Bayes/Kelly 可信度、Team Gate / 仓位治理、执行约束，还是市场环境失配；
  - 最近一次 `training_post_eval`（训练后复盘）云端归因说了什么。

- 这页不回答什么
  - 不负责手动触发云端归因；
  - 不负责修改训练参数；
  - 不负责晋升/切换正式冠军；
  - 不重算第二套收益、回撤、胜率、换手指标。

## 2）与现有页面的关系

- `系统概览`
  - 定位：全系统综合只读摘要；
  - 口径：只保留 RL 的简版摘要与入口提示，不承担 RL 全链路阅读职责。

- `云端归因设置`
  - 定位：云端归因操作台；
  - 口径：负责配置 provider、看场景、手动触发、看最近云端结果；
  - 不承担 RL 训练总览职责。

- `RL训练总览`
  - 定位：RL 主看板；
  - 口径：只聚合已有 RL 正式事实，不新增第二套评估逻辑。

- 与研究文档的关系
  - `docs/howto/rl_bucket_experiment.md`
    - 定位：研究入口；回答"某个动作空间 / 桶位实验值不值得继续观察"
  - `docs/howto/rl_d2_action_tuning_stable_explorer.md`
    - 定位：研究入口；同时回答"D2-action 调优怎么跑"和"pair-run 对照怎么统一收口"
  - 这些文档能帮助做研究，但不能替代本页对正式主线的阅读顺序。

## 3）固定事实来源（SSOT）

- 当前正式冠军
  - `runtime_data/trader_rl_incumbent_registry.json`

- 最近 per-trader 训练事实
  - `runtime_data/training_history.json`
  - 当前说明：`current baseline reset` 后这里默认只保留当前冠军链与最近必要运行记录，服务于读板、审计追溯与最近诊断，不再默认承担"保留越多越好"的全历史索引角色。

- 最近训练批次摘要
  - `runtime_data/tmp/rl_training_batch_last.json`
  - 当前系统概览 / RL 训练总览已优先按这份正式批次摘要读取

- 当前活动训练任务
  - `runtime_data/tmp/active_training_tasks.json`
  - schedule CLI 收到 `SIGINT` / `SIGTERM` 后会把已启动批次标为 `interrupted`、写中断原因并移除此活动任务；不可把中断前的 `running` 批次误读为仍在训练。

- RL 归因
  - `runtime_data/rl_attribution_last.json`

- 正式赚钱证据
  - `runtime_data/trading_plan_offline_eval_last.json`
  - `runtime_data/promotion_evidence_last.json`

- 云端训练后复盘
  - `runtime_data/review/cloud_review_scene_last/training_post_eval.json`
  - 默认复盘对象：`runtime_data/tmp/rl_training_batch_last.json` 这条正式训练批次 latest。
  - 旧 R轨 隔离训练读板仅允许作为历史追溯；R轨 实现入口已删除，不能作为旁路提示自动并入 `training_post_eval` 的正式结论。

## 3.1）当前 3 条正式 RL 训练入口默认读法

- 正式周训 `baseline`
  - 默认来源：`config/training_schedule.json`
  - 默认训练量：`400000 + 160000`
  - 默认 repeat：`formal_repeat_runs=2`
  - 人话：每周维护正式冠军的主线，偏持续刷新，不是极限冲冠军。

- 手工正式训练（兼容入口）
  - 正式主入口：`tools/run_rl_training_from_schedule.py`
  - 兼容外壳：`tools/run_rl_manual_compat_training.py`
  - 默认训练量：`1000000 + 400000`
  - 默认 repeat：`formal_repeat_runs=1`
  - 默认行为：`disable_incumbent_continue=true`
  - 当前课程默认值：`window_days=80`、`recent_adaptation_window_days=30`、`current_market_window_days=30`
  - 当前正式读法：这是 `80+30` 两阶段训练主课程；`current_market_window_days=30` 只用于训练内 current-eval/current-market 切片，不单独算第三段训练
  - 当前默认观测与最小样本：`window_size=20`、`min_rows_required=30`
  - 缩窗注意：`25d` 是公平确认窗，不是训练课程窗；当前 formal / research 共用基线已经按 `20d` observation + `30d` recent/current 收口，若再缩课程，`recent/current` 仍必须大于 `window_size`
  - 人话：默认从 0 起训，集中预算冲更强 challenger。`run_rl_manual_compat_training.py` 是当前规范入口；`run_rl_high_budget_training.py` 与 `rl_high_budget_training_last.json` 仅继续保留为兼容别名，不代表第二条正式训练主链。

- 人工 scratch challenger（默认周期已退休）
  - 人工兼容入口：`tools/run_rl_periodic_scratch_challenger.py`
  - 默认调度：无；不会被 cron 自动唤醒
  - 人工入口训练量：`1000000 + 400000`
  - 人工入口 repeat：沿用 `config/training_schedule.json` 的 `formal_repeat_runs`（当前 4 个正式 trader 都是 `2`；只有 base schedule 未配时，脚本才兜底为 `1`）
  - 人工入口行为：`disable_incumbent_continue=true`
  - 若前一步刚完成 RL Optuna batch，可二选一：
    - 把 `runtime_data/experiments/optuna_batch/<batch_id>/algo_overrides_by_trader.json` 传给 `--algo-overrides-json`
    - 或直接传 `--optuna-batch-summary-path runtime_data/experiments/optuna_batch/<batch_id>/summary.json`
  - 跑完后先读：`python tools/show_rl_training_batch_summary.py`
  - 需要换人 / 换窗口交接时，再补：`python tools/write_rl_training_handoff.py`
  - 人话：这是保留下来的人工零启动挑战者能力，适合在明确需要时专项挑战当前冠军；它已经不是每 6 周自动跑的后台任务。

## 4）阅读顺序（人类 / AI 都一样）

- 第 1 看：当前正式冠军
  - 确认生产当前到底在用谁，避免"训练的是 A，生产用的是 B"。

- 第 2 看：最近训练状态
  - 确认最近有没有训练、是否正在跑、正式训练批次或手工兼容长训有没有形成新结果。

- 第 3 看：正式赚钱证据
  - 重点看 `offline_eval / promotion_evidence`，因为这层最贴近"到底赚没赚钱"。

- 第 4 看：分层辅助证据
  - 先补看 `stock_selection_quality / position_sizing_posterior / profit_path_diagnostics`
  - 先确认问题更像出在票池、可信度/仓位、团队调权与执行，还是 RL 自己的局部动作。

- 第 5 看：RL 归因
  - 它只回答"更像哪里出问题"，不替代正式赚钱结论。

- 第 6 看：云端训练后复盘
  - 它只作为补充解释，不替代本地正式证据。

## 5）固定验收观察点

- 固定读板只看 4 类事实：
  - formal repeat 第 2 轮是否按 `same_pool` 跑；
  - 晋级比较是否优先按费后收益；
  - 手工正式训练结束后是否自动补 `training_post_eval`；
  - 无订单时是否能区分"模型没信号"和"风控/资金视图先卡住了"。

- 观察点 1：formal repeat 口径
  - 看 `config/training_schedule.json`
    - 当前正式口径：4 个 trader 都应配置 `formal_repeat_selection_mode = same_pool`
  - 看 `runtime_data/tmp/rl_training_batch_last.json`
    - 当前正式口径：`repeat_results[0].repeat_selection_mode = new_pool`
    - 当前正式口径：`repeat_results[1].repeat_selection_mode = same_pool`
  - 第 1 轮看泛化，第 2 轮拆模型真进步还是抽样抖动。

- 观察点 2：晋级比较是否优先看费后收益
  - 看 `runtime_data/tmp/rl_training_batch_last.json`
    - 当前允许留痕：`promotion_decision.challenger_profitability_metric_used`
    - 当前允许留痕：`promotion_decision.incumbent_profitability_metric_used`
  - 正式期望值
    - 优先应看到：`rolling_20d_profitability_after_fee_p50`
    - 若缺失，应直接视为缺证，不再回退 `rolling_20d_profitability_after_fee.mean`
    - 也不再回退：`profitability_after_fee`
    - 也不再回退：`profitability_mean`
  - 人话：正式主门和 compare 解释层都应先看"20 个交易日滚动后的费后收益"，避免被整窗总收益掩盖掉近期真实晋级质量。

- 观察点 3：训练后复盘闭环
  - 看 `runtime_data/tmp/rl_training_batch_last.json`
    - 当前允许新增：`cloud_review_training_post_eval.generated / status / review_scene`
  - 看正式云端结果
    - `runtime_data/review/cloud_review_scene_last/training_post_eval.json`
  - 固定阅读顺序
    - 先看 `stock_selection_quality`
    - 再看 `position_sizing_posterior / profit_path_diagnostics`
    - 最后才看 `training_post_eval`
  - 手工正式长训跑完后，必须能自动接上训练后复盘，不再少一截云端反馈。

- 观察点 4：无订单根因拆分
  - 看 `runtime_data/review/review_case_pack_last.json`
    - 若 `orders_count=0` 且确有风控硬阻断证据，当前期望 code：`risk_hard_limits_blocked_no_order`
    - 只有没有这类证据时，才应继续看到：`low_conviction_or_no_valid_order`
  - 看计划证据
    - 交易计划 current formal / workflow-visible / research-only 文件边界统一看 `docs/architecture/TRADING_PLAN_RUNTIME_ENTRY_MATRIX.md`
    - 重点看：`diagnostics.risk_hard_limits`、`trader_evidence.seat_state_snapshot_summary_by_trader`
  - 不得把"正确的风控停手"误说成"模型没用"。

- 观察点 5：seat 现金视图兜底只在缺位时生效
  - 看交易计划正式 current 计划（文件边界统一看 `docs/architecture/TRADING_PLAN_RUNTIME_ENTRY_MATRIX.md`）
    - 重点看：`trader_evidence.seat_state_snapshot_summary_by_trader.<seat>.evidence_source_summary.deployable_cash_source`
  - 当前只允许在 named seat 缺失 ledger 行时，回退到：
    - `team_seat_budget.deployable_cash_limit_value`
  - 不允许覆盖已有 named seat 的真实 `deployable_cash=0`
  - 这是补"视图缺位"兜底，不是绕开真实没钱或真实风控。
