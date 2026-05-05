文件路径：docs/howto/rl_self_bootstrap_shadow_reset.md
文件名：rl_self_bootstrap_shadow_reset.md
文件职责：说明当前 Trader RL 正式训练的自举续训、影子重置、预算分配与夜间运行口径，避免后续继续按“每次从零训练”理解或误操作。

# RL 自举续训与影子重置运行说明

## 0. 先说结论

- 当前正式语义：4 个 trader 的 RL 训练默认站在自己历史最佳模型上继续学；排查“旧冠军是否锁死训练”时，才显式跑 `shadow reset` 专项诊断。
- 业务收益：续训能保留买卖节奏、仓位控制和回撤经验；专项 reset 用于识别旧冠军卡住的少数场景，避免常规训练反复从零浪费预算。
- 固定验收：训练完成后看 `manifest.json` 的 `training_mode / shadow_reset_policy / training_budget_effective / curriculum_window_plan / promotion_decision`，要能判断这轮训练方式、预算来源和是否替换冠军。
- 当前补充纪律：`stable / trend / opportunistic / explorer` 的常规 formal / 高预算主线，都不再允许自动进入 `shadow_reset_candidate`；正式 `config/training_schedule.json` 不再保留 `shadow_reset_*` 开关族。若真要做 reset，只能显式发起专项诊断工具，由诊断工具临时生成 reset schedule。`stable` 还额外要求 `allow_stable_shadow_reset=true`。

## 1. 当前正式训练模式（常规正式主线只认“续训”或“scratch 等价冷启动”）

- `scratch`
  - 人话：这轮没有沿兼容 incumbent 继续学，按冷启动口径开新 run。
  - 何时出现：
    - 当前没有可用 incumbent（当前冠军模型）；
    - 当前冠军和这轮训练签名不兼容；
    - 续训加载失败后显式回退。
  - 补充提醒：
    - 它更接近“scratch 等价语义”，不是字面意义上的“仓库里从来没有旧模型”。
    - 人话：可能只是这轮找不到能直接接着学的兼容冠军，所以训练 runtime 只能按冷启动处理。

- `scratch_no_continue`
  - 人话：也是冷启动语义，但会额外明确留痕“这轮没有尝试继续沿 incumbent 续训”。
  - 何时出现：
    - 调度或实验口径明确关闭 continue；
    - 本轮要刻意做“不续冠军”的对照。
  - 当前验收口径：
    - 正式读板时应与 `scratch` 一起理解成“scratch 等价冷启动”，而不是分裂成第二套训练主链。

- `self_bootstrap_continue`
  - 人话：站在自己历史最佳模型上继续学。
  - 当前正式默认主线：如果 registry 里有兼容 incumbent，就优先走这条。

- `shadow_reset_candidate`
  - 人话：低频派一个从零 challenger 出来观察它能不能学出新打法。
  - 当前正式边界：它只做观察和比较，不直接替换 incumbent，且只能由专项诊断入口显式触发。

## 2. 当前正式读取顺序

- 先读 `runtime_data/trader_rl_incumbent_registry.json`
- 如果 registry 没有兼容 incumbent，再从历史 artifact 中兜底挑一个合格旧冠军
- 如果历史兼容冠军也没有，就显式走 `scratch` / `scratch_no_continue`

- 人话：
  - 先认“上轮正式冠军”；
  - 没冠军再去历史里找；
  - 历史正式冠军也没有时，就按 scratch 等价冷启动去学；
  - 禁止静默假装自己在续训。

## 3. 什么时候允许触发 shadow reset

- 当前常规正式主线：
  - 不再自动触发 `shadow reset`
  - 人话：周训、高预算、bootstrap 都只认“续冠军”或“明确冷启动”，不会再偷偷从中间岔出一个 reset 候选

- 当前专项诊断触发因子：
  - `no_promotion_streak`：连续多轮没晋升
  - `regression_streak`：连续多轮退化
  - `quality_fail_streak`：连续多轮质量门禁失败
  - `fine_symbol_overlap_ratio`：当前候选池与 incumbent 当期候选池重合度太低

- 当前正式节流：
  - 常规正式 schedule 不再承载 reset 节流开关，因此常规周训不会自动进入 `shadow_reset_candidate`
  - 诊断工具生成的临时 schedule 可以写入 `shadow_reset_min_spacing_runs` 等参数，用于一次性排查旧冠军是否锁死训练

- 人话：
  - 不是随便哪轮都能从零重训；
  - 只有显式发起专项诊断时，才放一个新挑战者出来试试。

- 当前 `stable` 特别口径：
  - 默认 schedule 不再保留 `stable.shadow_reset_enabled`
  - 人话：`stable` 常规训练和高预算主线，不再因为股票池重合度低就自动切到从零 challenger
  - 若要对 `stable` 做 shadow reset：
    - 必须显式使用 `tools/run_rl_shadow_reset_diagnostic.py`
    - 运行 metadata 里必须显式给 `allow_stable_shadow_reset=true`
    - 不得与“要求继续历史冠军”的正式续训任务混跑

## 4. 训练预算怎么分

- 当前正式预算不是一刀切固定 7 万步了，而是按训练模式分

- `scratch`
  - 用 `cold_start_stage1_timesteps / cold_start_stage2_timesteps`
  - 人话：第一次学，给更高预算

- `self_bootstrap_continue`
  - 用 `continue_stage1_scale / continue_stage2_scale / continue_lr_scale`
  - 人话：已经学过了，重点是沿着旧经验微调，不用完全复制从零预算

- `shadow_reset_candidate`
  - 用诊断工具临时生成的 `shadow_reset_stage1_timesteps / shadow_reset_stage2_timesteps`
  - 人话：它是显式诊断新挑战者，预算由诊断命令指定，不再摆在正式周训 schedule 里

## 5. 课程窗口怎么理解

- `long_cycle_window_days`
  - 人话：长周期基础窗口，用来学更大框架的市场行为

- `recent_adaptation_window_days`
  - 人话：近期适应窗口，用来学最近一段时间更贴近当前风格/节奏的行为

- `current_market_window_days`
  - 人话：当前市场窗口，用来更贴近眼前市场地做评估

- 当前正式阶段分工：
  - `stage1`：长周期基础
  - `stage2`：近期适应
  - `eval`：当前市场

## 6. 正式看哪里

- 训练运行目录：`runtime_data/training_runs/<run_id>/`
- 训练清单：`runtime_data/training_runs/<run_id>/manifest.json`
- 冠军登记：`runtime_data/trader_rl_incumbent_registry.json`
- 训练历史：`runtime_data/training_history.json`
- 正式训练 runtime：`zservices/training/rl_training_runtime.py`
- 外壳入口：
  - `tools/run_rl_training_from_schedule.py`
  - `tools/run_rl_high_budget_training.py`

- 人话：
  - 真正决定“这轮是不是续训、是不是冷启动、冠军怎么登记”的，是 `rl_training_runtime.py`。
  - `tools/` 里的命令更像正式编排外壳，不应被误读成第二套训练业务实现。

- 正式读取顺序（当前口径）
  - `trader_rl_incumbent_registry.json` → 历史兼容兜底 `find_best_incumbent_model(...)` → 无兼容冠军则显式 `scratch` / `scratch_no_continue`
  - 人话：先认正式冠军；没有正式冠军时，再去找历史兼容冠军；再找不到就按 scratch 等价冷启动训练，并把首轮成功结果直接写成正式冠军。

- 本轮最该看的字段：
  - `metadata.training_mode`
  - `metadata.parent_artifact_id`
  - `metadata.incumbent_artifact_id_before_run`
  - `metadata.shadow_reset_policy`
  - `metadata.training_budget_effective`
  - `metadata.curriculum_window_plan`
  - `metadata.promotion_decision`
  - `metadata.bootstrap_incumbent_decision`（兼容留痕；不再决定正式续训来源）
  - `metrics.compare.promotion_decision`

## 7. 正式命令

- 单次按 schedule 运行 4 trader：
  - `docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_training_from_schedule.py"`

- 指定固定日期回归 / 夜间运行更稳妥：
  - `docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_training_from_schedule.py --as-of-date 2026-03-01"`

- 显式 `shadow reset` 诊断：
  - `docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_shadow_reset_diagnostic.py --trader-type trend --observation-schema-version d1_observation_v9_sector13"`
  - 当前正式提醒：`d1_observation_v8_sector10` 已降级为上一正式历史版本，只用于历史回放/对照解释，不再作为默认诊断入口。

- 看训练进度（一行）：
  - `docker compose exec -T scheduler sh -lc "python tools/show_rl_training_progress.py"`

- 持续看板：
  - `docker compose exec -T scheduler sh -lc "python tools/show_rl_training_progress.py --watch 60"`

## 8. 夜间推荐口径（最省心）

- 推荐环境：
  - 长跑 / 长测优先用 `scheduler_iofast`
  - 人话：减少 I/O 慢导致的白白等待

- 推荐做法：
  - 固定 `--as-of-date`
  - 只跑 `tools/run_rl_training_from_schedule.py`
  - 跑前先确认快照日期足够新（见 `docs/howto/trad_data_snapshot_runner.md`）

- 不推荐做法：
  - 不要手工东改一点 metadata、西改一点 metadata，再直接调 runtime
  - 不要把 `shadow_reset_candidate` 当成“可自动替换真钱冠军”
  - 不要再在常规 formal / 高预算入口里手工打开 `shadow_reset_enabled`
  - 不要再按“每次都从零训练”理解当前主线

## 9. 最小验收清单

- 这轮是不是续训：
  - 看 `metadata.training_mode`

- 续的是谁：
  - 看 `metadata.parent_artifact_id`

- 为什么会从零：
  - 看 `metadata.self_bootstrap.disabled_reason`
  - 或 `metadata.shadow_reset_policy.reasons`
  - 若 `metadata.training_mode` 是 `scratch_no_continue`，也按“scratch 等价冷启动”解读

- 为什么这轮会不会继续冷启动：
  - 先看 `metrics.compare.promotion_decision.decision`
  - 再看 `metadata.incumbent_artifact_id_before_run`

- 为什么没替换冠军：
  - 看 `metadata.promotion_decision.reason`

- 影子挑战者是不是只观察没替换：
  - 看 `training_mode=shadow_reset_candidate`
  - 同时看 `promotion_decision.reason=shadow_reset_candidate_observation_only`
  - 再看 `runtime_data/trader_rl_incumbent_registry.json` 是否仍保留旧冠军
