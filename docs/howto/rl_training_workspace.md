文件路径：docs/howto/rl_training_workspace.md
文件名：rl_training_workspace.md
文件职责：
- 说明 Web `RL训练总览` 页的正式职责、事实来源与适用场景；
- 帮助新人和 AI 快速区分"系统概览 / RL训练总览"的边界，避免 UI 脑裂。

# RL训练总览页

## 0）当前定位

- Web `RL训练总览` 页只聚合已有 RL 正式事实，不新增第二套训练评估中心。
- 固定读法：当前正式冠军 -> 最近训练 -> 正式赚钱证据 -> 分层辅助证据 -> RL 归因。
- 训练结果窗口读法：训练内指标只作研究筛选；判断当前模型是否值得替换冠军，唯一读取训练 run 内冻结的近期连续 `25d` paired policy RAW compare。formal-current 只服务下游兑现归因和未来资金公式研究，不决定 RL 模型强弱，也不驱动当前生产固定等权。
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
  - RL 当前更像卡在上游选股、Bayes/Kelly 可信度、Team Gate / 仓位治理、执行约束，还是市场环境失配。

- 这页不回答什么
  - 不负责修改训练参数；
  - 不负责晋升/切换正式冠军；
  - 不重算第二套收益、回撤、胜率、换手指标。

## 2）与现有页面的关系

- `系统概览`
  - 定位：全系统综合只读摘要；
  - 口径：只保留 RL 的简版摘要与入口提示，不承担 RL 全链路阅读职责。

- 旧 `云端归因设置`
  - provider、HTTP transport、设置页和手工触发入口已退役；
  - 历史 JSON 仅作追溯，不得读成当前复盘、训练门禁或 AI 决策输入。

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
  - 当前系统概览 / RL 训练总览只把 `mode=formal` 的批次作为正式训练读板；显式 `mode=smoke` / research-only 指针不冒充正式最近批次，研究结果仍从其 run-scoped 隔离目录读取。

- 当前活动训练任务
  - `runtime_data/tmp/active_training_tasks.json`
  - schedule CLI 收到 `SIGINT` / `SIGTERM` 后会把已启动批次标为 `interrupted`、写中断原因并移除此活动任务；不可把中断前的 `running` 批次误读为仍在训练。

- RL 归因
  - `runtime_data/rl_attribution_last.json`
  - `evidence_channels.formal_current` 与 `evidence_channels.policy_raw_seat_local` 分开记录 current fair25d resolver 的状态、原因和路径。前者是正式下游/风控兑现通道，后者是模型能力 RAW 通道；任一通道缺失都不能用另一通道的结果冒充。
  - 当前执行质量直接读取已解析 formal-current 同窗报告的 `candidate.execution_diagnostics`；formal 与 RAW 的收益差只作同窗兑现事实。旧 promotion blocker 不得覆盖当前归因；选股质量按 selector 身份、席位自身成熟度和可读 ICIR 判断。四席共享 latest 的 `derived_readout_eligible=false` 仅阻断四席完整 weekly/regime 派生读板，RL 归因可复用已有 history 中成熟席位的直接快照；不要求标签成熟日追平 fair25d 末日。证据不齐时固定输出“证据仍不完整”。

- 当前冠军赚钱证据
  - 通过 `resolve_current_research_fair25d_evidence(...)` 解析 current-incumbents fair25d。
  - challenger 使用训练批次内冻结的 paired policy RAW compare，不读取根目录全局 offline-eval latest；现行门禁细则只链接 `RL_TRAINING_GOVERNANCE.md`，本页不复制。

- 历史训练后云端复盘
  - 旧 `runtime_data/review/cloud_review_scene_last/training_post_eval.json` 仅作历史追溯，不是当前页面事实来源。
  - 旧 R轨 隔离训练读板和 `training_post_eval` 均不得作为正式 RL promotion、serving cutover 或 AI 决策输入。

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
  - 默认 repeat：`formal_repeat_runs=2`
  - 单 seed 仅用于显式诊断，必须禁用 registry 写入，不能作为正式晋级证据
  - 默认行为：`disable_incumbent_continue=true`
  - 当前对外课程读法：`80+45+25`；`80` 为 OHLCV loader 的 80 自然日取数范围，`45` 为最后 45 行近期适应课程（其中 20 行是 observation warmup、25 行是决策），`25` 为最新 F25D 的 25 交易日同窗比较。实际行数和交易日对齐必须在本轮预检确认。
  - 兼容说明：`current_market_window_days=30` 仍存在于旧 manifest、运行时和测试契约中，当前只服务训练内 current-eval/最小样本兼容，不是第三段训练，也不是新的业务窗口。不得围绕它新增调度、晋级或报告逻辑；物理删除需另行完成全消费者迁移。
  - F25D 冻结：手动训练开始时解析最新完整共同数据日 `E`，固定最近连续 25 个交易日并写入 run manifest。训练期间新数据不改写本轮输入、不触发重训；“超过 3 个交易日”只表示下一次人工运行必须刷新窗口，不是自动任务。
  - 当前不启用每日或每周自动 RL 训练。建议每周只读检查 F25D，约每 20--25 个交易日且存在明确假设时，四个 trader 使用同一 `E` 同步形成 challenger。
  - 当前默认观测与最小样本：`window_size=20`、`min_rows_required=30`
  - 缩窗注意：`25d` 是公平确认窗，不是训练课程窗；当前对外课程固定按 `80+45+25` 解释。observation warmup 和近期适应分别按 20 行、45 行计算；`current_market_window_days=30` 仅保留给旧运行时的 current-eval/最小样本兼容，不得被解释为新的训练或晋级窗口。
  - 人话：默认从 0 起训，集中预算冲更强 challenger。`run_rl_manual_compat_training.py` 是唯一手工正式训练入口，不维护第二条正式训练主链。

- 冻结 Optuna formal challenger
  - 唯一入口：`tools/run_rl_training_from_schedule.py --mode formal --frozen-optuna-summary-path <summary.json>`
  - 默认调度：无；不会被 cron 自动唤醒
  - 训练量与 repeat：沿用 `config/training_schedule.json`；不由 Optuna summary 偷改课程或 repeat
  - 入口行为：从零训练、冻结当前 incumbent、固定 Optuna 的 selection artifact 与候选池指纹
  - 仅接受已完成的单 trader summary；日期、selector、候选池、最佳参数和 incumbent 基线有任一不一致会拒绝启动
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

## 5）固定验收观察点

- 固定读板只看 3 类事实：
  - formal repeat 第 2 轮是否按 `same_pool` 跑；
  - 晋级比较是否优先按费后收益；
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
  - 正式期望值：`promotion_decision.policy_raw_compare` 指向带运行前冻结 freshness facts 的 paired policy RAW `recent_fair25d`；主指标为 `profitability_after_fee`，首次晋级还必须满足双 seed、同一冻结 incumbent/selector/账户/费用与执行身份及 PIT 条件。训练后 `post_training_oos` 仅用于晋级后的持续监测与回退，不能替代或阻断合格 recent F25D 的首次晋级。
  - 缺失 RAW 轨迹、身份或费后收益时直接视为缺证，不得回退 formal、训练均值或旧窗口指标。

- 观察点 3：无订单根因拆分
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
