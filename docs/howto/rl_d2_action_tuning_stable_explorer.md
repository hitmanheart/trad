<!--
文件路径：docs/howto/rl_d2_action_tuning_stable_explorer.md
文件名：rl_d2_action_tuning_stable_explorer.md
文件职责：统一说明 D2-action 在 stable / explorer 上的最小连续动作调优入口、pair-run 收口模板、执行顺序与正式验证口径
-->

# D2-action stable / explorer 调优入口

## 目标

- 只回答一个问题：在"默认已经切到连续动作"的前提下，`stable / explorer` 还有没有低风险、低复杂度的第一轮可调空间。
- 不改默认 `config/training_schedule.json`，也不引入新的算法候选主线。
- 正式对外输出只认 `local_intended_target_position_before_position_sizing + local_urgency_before_rebalance_scheduler`，旧 `trader_intended_target_position / urgency` 只保留在 legacy/unsupported 说明里。
- 当前定位：这是"人工研究入口"，不是系统自动调优能力，也不是正式默认训练主链的硬门槛。
  - 人话：只有当我们想确认"这一刀 PPO 小调值不值"时，才手工跑它；不跑，不影响主链继续推进。

## 与正式主线的关系（必须记住）

- 本文定位
  - 这是 D2-action 的统一研究入口，不是正式主线说明书。
- 当前边界
  - 它不能替代 `README.md`、`RL_MAINLINE_GUIDE.md`、`PROJECT_CONTRACTS.md`。
  - 它不能单独作为"该不该继续给 RL 加职责"的证据。
  - 若研究结论和 `stock_selection_quality / position_sizing_posterior / Team Gate / profit_path_diagnostics` 冲突，优先先查这些正式层级证据。
- 固定读板顺序
  - 先看 `stock_selection_quality`
  - 再看 `position_sizing_posterior`
  - 再看 Team Gate 与 `profit_path_diagnostics`
  - 最后才看 `closure_report.md`
  - 人话：D2 调优报告只是辅助判断，不是项目级真相。

## 配置

- 配置文件：`config/training_schedule_d2_action_tuning_stable_explorer.json`
- 触发方式：`manual`
  - 人话：当前由人决定什么时候跑、跑哪组、怎么解读；系统不会自己定期发起这类 PPO 小步调优。
- 当前重复轮默认：control / tune 都先固定 `formal_repeat_runs=2`
  - 人话：先练 `2` 轮，是为了补最小重复性证据，不是为了无休止加时长；如果 `2` 轮都看不出稳定改善，优先怀疑调优刀法不值钱，而不是继续盲目加到 `3`、`4` 轮。
- 四个入口：
  - `stable_d2_cont_control`：`stable` 默认连续动作控制组
    - 身份：`optimization_lane=baseline`
  - `stable_d2_cont_tune_v1`：`stable` 第一轮调优组
    - 身份：`optimization_lane=algo_tune`
    - 调整：`algo_overrides.ent_coef=0.01`、`algo_overrides.n_steps=4096`
    - 人话：让它在连续仓位里多试一点点，同时每轮多看长一点，减少"老缩在边上不敢动"的概率
  - `explorer_d2_cont_control`：`explorer` 默认连续动作控制组
    - 身份：`optimization_lane=baseline`
  - `explorer_d2_cont_tune_v1`：`explorer` 第一轮调优组
    - 身份：`optimization_lane=algo_tune`
    - 调整：`algo_overrides.ent_coef=0.02`、`algo_overrides.n_steps=4096`
    - 人话：让它探索时别太散，同时每轮多看长一点；仍然围绕同一套赚钱目标学习，不额外改 reward 权重

## 推荐执行顺序

- 若当前主线优先级不在"验证 PPO 小调是否值得升默认"，可以直接冻结本 howto 对应动作，后续再恢复；冻结不会影响连续动作主链。
- 先跑 `smoke`，确认 4 个入口都能起跑、留痕、读板不坏。
- 再按 `stable`、`explorer` 分别跑控制组和调优组 `formal`。
- 调优组必须复用控制组选股结果，并写入 `compare_baseline_run_id`。
- 每轮 `formal` 之后都走正式 `plan export -> offline_eval`，只认正式赚钱链路。
- 若直接执行，优先用配套脚本 `tools/dev/run_d2_action_tuning_stable_explorer_pair.sh`，避免手工漏掉 selection reuse 或正式读板步骤。

## Pair-run 收口模板

- 当前定位
  - 本节统一吸收原来的 D2 pair-run 收口模板说明。
  - 模板服务人工研究入口，不是生产主链报告，也不能替代 `offline_eval / promotion_evidence / profit_path_diagnostics`。
- 产物结构
  - 批跑目录：`runtime_data/tmp/d2_action_tuning_pair_<tag>/`
  - 固定收口文件：
    - `summary.txt`
    - `state.env`
    - `pair.log`
    - `closure_report.md`
  - 每轮正式读板快照：
    - `<label>.offline_eval_last.json`
    - `<label>.promotion_evidence_last.json`
- 生成方式
  - 夜间 pair-run 结束后自动生成：
    - `bash tools/dev/run_d2_action_tuning_stable_explorer_pair.sh`
  - 手工重生报告：
    - `python3 tools/write_d2_action_pair_closure_report.py --pair-dir runtime_data/tmp/d2_action_tuning_pair_<tag>`
- 报告里重点看什么
  - 训练层：
    - `net5`
    - `mdd`
    - `quality_gate / evidence_gate`
    - `贴0边占比 / 贴1边占比 / 中间仓位占比`
  - 正式读板层：
    - `preferred_horizon`
    - `total_return`
    - `max_drawdown`
    - `win_rate`
    - `profit_factor`
    - `fees_total`
    - `promotion reason`

## 正式命令

- `smoke`
  - `docker compose exec -T scheduler sh -lc "python tools/run_rl_training_from_schedule.py --schedule-path config/training_schedule_d2_action_tuning_stable_explorer.json --trader-types stable_d2_cont_control,stable_d2_cont_tune_v1,explorer_d2_cont_control,explorer_d2_cont_tune_v1 --mode smoke --device cpu --as-of-date 2026-03-13"`

- `stable` 控制组 `formal`
  - `docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_training_from_schedule.py --schedule-path config/training_schedule_d2_action_tuning_stable_explorer.json --trader-types stable_d2_cont_control --mode formal --device cpu --as-of-date 2026-03-13"`

- `stable` 调优组 `formal`
  - `docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_training_from_schedule.py --schedule-path config/training_schedule_d2_action_tuning_stable_explorer.json --trader-types stable_d2_cont_tune_v1 --mode formal --device cpu --as-of-date 2026-03-13 --reuse-selection-from-run-id stable_d2_cont_tune_v1=<STABLE_CONTROL_RUN_ID> --compare-baseline-run-id stable_d2_cont_tune_v1=<STABLE_CONTROL_RUN_ID>"`

- `explorer` 控制组 `formal`
  - `docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_training_from_schedule.py --schedule-path config/training_schedule_d2_action_tuning_stable_explorer.json --trader-types explorer_d2_cont_control --mode formal --device cpu --as-of-date 2026-03-13"`

- `explorer` 调优组 `formal`
  - `docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_training_from_schedule.py --schedule-path config/training_schedule_d2_action_tuning_stable_explorer.json --trader-types explorer_d2_cont_tune_v1 --mode formal --device cpu --as-of-date 2026-03-13 --reuse-selection-from-run-id explorer_d2_cont_tune_v1=<EXPLORER_CONTROL_RUN_ID> --compare-baseline-run-id explorer_d2_cont_tune_v1=<EXPLORER_CONTROL_RUN_ID>"`

- 每轮 `formal` 之后都走正式验收链
  - `docker compose exec -T app sh -lc "python tools/run_trader_plan_export_once.py --as-of-date 2026-03-13 --plan-mode force_regenerate"`
  - 旧周末 offline-eval 已退役；需要判断 RL 模型强弱时使用冻结 fair25d 的 paired policy RAW compare，formal/downstream 只作独立归因。

- 今晚一键执行
  - `bash tools/dev/run_d2_action_tuning_stable_explorer_pair.sh`

## 重点观察

- `offline_eval`
  - 看收益、最大回撤、扣费后收益有没有更值钱
- `show_rl_training_batch_summary`
  - 看 `repeats / q_ok / e_ok / promo`，以及新增的 `context.<trader>` 行里是否明确写出 `opt=...` 与 `selection=...`
  - 人话：如果 tune 组只是某一轮碰巧好、另一轮马上塌掉，或者根本不是同池同基线对照，就不值得升默认
- `execution_diagnostics`
  - 看换手、执行次数、手续费占比有没有变坏
- `promotion_evidence / phase25`
  - 看动作空间身份证有没有明确写出这是连续动作
- `action_space_summary`
  - 重点看 `贴0边占比 / 贴1边占比 / 中间仓位占比`
  - 人话：不是只看赚没赚钱，还要看它是不是终于开始认真用"中间仓位"，而不是老缩空仓或者老顶满仓

## 禁止误读

- 禁止把本 howto 误读成"系统会自动持续调 PPO 参数"。
- 禁止把本 howto 误读成"当前正式主链必须跑完这一步才能继续推进"。
- 禁止把第一轮调优结果写成"reward 已经定型"。
- 禁止把 `stable / explorer` 的单次窗口表现写成"长期稳定更赚钱"。
- 禁止因为"以后也许还会尝试别的算法"，就把今天的 PPO 连续动作优化入口跳过不做。
- 禁止把这轮 `explorer` 纯算法调优误读成"已经证明 reward 不需要再优化"；它只是先把 reward 变量冻结，便于看清楚算法侧还有多少空间。

## 当前判定

- 只看正式 `offline_eval`、手续费后收益、回撤、`phase25` 动作空间读板，以及 `repeats / q_ok / e_ok / promo`。
- 如果赚钱没更好、扣费更差，或者 `2` 轮里只有 1 轮碰巧好，就不升默认。

## 使用边界

- 这是开发 / 验证阶段的正式研究入口，不是生产发布报告。
- 只要还在复盘 D2 pair-run 或沿同一结构做人审研究，本文就继续保留。
- 禁止把模板里自动生成的事实表，直接包装成"已经可生产赚钱"的结论；最终仍要回到 `offline_eval + execution_diagnostics + promotion_evidence/phase25`。
- 若后续 D2 pair-run 研究入口被正式删除，本文也应同步收缩或删除对应章节，禁止留下只会误导人的死文档。
- 若后续字段扩展影响长期记忆，也必须同步检查 `review_case_pack / review_memory / evaluation_entrypoints`，避免研究模板与正式读板继续分叉；旧 `cloud_review` 已退役，不再同步维护。
