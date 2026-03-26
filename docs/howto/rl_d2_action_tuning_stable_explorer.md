<!--
文件路径：docs/howto/rl_d2_action_tuning_stable_explorer.md
文件名：rl_d2_action_tuning_stable_explorer.md
文件职责：说明 D2-action 在 stable / explorer 上的最小连续动作调优入口、执行顺序与正式验证口径
-->

# D2-action stable / explorer 调优入口

## 目标

- 只回答一个问题：在“默认已经切到连续动作”的前提下，`stable / explorer` 还有没有低风险、低复杂度的第一轮可调空间。
- 不改默认 `config/training_schedule.json`，也不把 `SAC` 提前拉进今天主线。
- 正式对外输出仍只认 `trader_intended_target_position + urgency`。
- 当前定位：这是“人工研究入口”，不是系统自动调优能力，也不是正式默认训练主链的硬门槛。
  - 人话：只有当我们想确认“这一刀 PPO 小调值不值”时，才手工跑它；不跑，不影响主链继续推进。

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
    - 人话：让它在连续仓位里多试一点点，同时每轮多看长一点，减少“老缩在边上不敢动”的概率
  - `explorer_d2_cont_control`：`explorer` 默认连续动作控制组
    - 身份：`optimization_lane=baseline`
  - `explorer_d2_cont_tune_v1`：`explorer` 第一轮调优组
    - 身份：`optimization_lane=algo_tune`
    - 调整：`algo_overrides.ent_coef=0.02`、`algo_overrides.n_steps=4096`
    - 人话：让它探索时别太散，同时每轮多看长一点；仍然围绕同一套赚钱目标学习，不额外改 reward 权重

## 推荐执行顺序

- 若当前主线优先级不在“验证 PPO 小调是否值得升默认”，可以直接冻结本 howto 对应动作，后续再恢复；冻结不会影响连续动作主链。

- 第 1 步：先跑 `smoke`，确认 4 个入口都能正式起跑、留痕、读板不坏。
- 第 2 步：先跑 `stable` 控制组 `formal`，记录 `run_id`。
- 第 3 步：跑 `stable` 调优组 `formal`，并复用控制组同一份选股结果，减少“股票池变了”的干扰。
- 第 4 步：按同样方式跑 `explorer` 控制组 / 调优组。
- 第 5 步：每跑完一轮 `formal`，都走一次正式 `plan export -> offline_eval`，只认正式赚钱链路。
- 第 6 步：若今晚直接执行，优先用配套脚本 `tools/dev/run_d2_action_tuning_stable_explorer_pair.sh`，避免手工漏掉 selection reuse 或正式读板步骤。
- 第 7 步：调优组除 `reuse selection` 外，还要显式把控制组 `run_id` 记成 `compare_baseline_run_id`。
  - 人话：以后看结果时，不只知道“股票池一样”，还要知道“这轮正式拿谁当基线比较”，避免对照身份含糊。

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
  - `docker compose exec -T app sh -lc "python tools/run_weekend_offline_eval_once.py"`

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
  - 人话：不是只看赚没赚钱，还要看它是不是终于开始认真用“中间仓位”，而不是老缩空仓或者老顶满仓

## 禁止误读

- 禁止把本 howto 误读成“系统会自动持续调 PPO 参数”。
- 禁止把本 howto 误读成“当前正式主链必须跑完这一步才能继续推进”。
- 禁止把第一轮调优结果写成“reward 已经定型”。
- 禁止把 `stable / explorer` 的单次窗口表现写成“长期稳定更赚钱”。
- 禁止因为 `SAC` 以后可能有价值，就把今天的 PPO 连续动作优化入口跳过不做。
- 禁止把这轮 `explorer` 纯算法调优误读成“已经证明 reward 不需要再优化”；它只是先把 reward 变量冻结，便于看清楚算法侧还有多少空间。

## 人话解释

- 我们想做什么：先把 `stable / explorer` 的第一轮连续动作调优入口固定下来，而且先只动算法超参，不先动 reward 目标。
- 为什么做：这样能先看清“学法没调好”是不是当前赚钱不足的主因，避免把 reward 改动和算法改动搅在一起，最后看不懂哪一刀真的有助于炒股赚钱。
- 做完如何判断有没有用：只看正式 `offline_eval`、手续费后收益、回撤、`phase25` 里的动作空间读板，再配合 `repeats / q_ok / e_ok / promo` 判断是不是稳定改善；如果赚钱没更好、扣费更差，或者 `2` 轮里只有 1 轮碰巧好，就不升默认。
