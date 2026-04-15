<!--
文件路径：docs/howto/rl_bucket_experiment_trend.md
文件名：rl_bucket_experiment_trend.md
文件职责：说明 trend 席位目标仓位挡位 4 组最小正式实验的执行方法与判定口径
-->

# trend 挡位实验（D1-V2 第 1 刀）

## 结论小结

- 我们想做什么（目标）
  - 只回答 `trend` 席位在更细桶位下，是否更贴近真实赚钱节奏。
- 为什么要做（贴近炒股赚钱）
  - 如果更细桶位只是让动作看起来更精细，却没有带来更好的费后收益或更稳的回撤控制，那就不值得进主线。
- 做完如何判断有没有用（验收）
  - 至少要同时看训练实验结果、正式赚钱证据，以及 `profit_path_diagnostics` 对“哪层在吃利润”的解释是否一致。

## 与正式主线的关系（必须记住）

- 本文定位
  - 这是研究入口，不是正式默认桶位或正式 RL 主线说明。
- 当前边界
  - 它只负责回答 `trend` 细桶位实验有没有继续观察价值。
  - 它不替代 `fix-jiaqiang-1.md` 的分层职责边界。
  - 它不能因为 smoke 看起来更好，就直接越过正式赚钱验收闭环。
- 固定读板顺序
  - 先看 `runtime_data/stock_selection_quality_last.json`
  - 再看 `runtime_data/position_sizing_posterior_last.json`
  - 再看 Team Gate 与 `runtime_data/profit_path_diagnostics_last.json`
  - 最后再看 `bucket_action_usage`、`rl_training_batch_last.json`、`manifest.json`
  - 人话：先分清是不是别层没配合好，再看细桶位本身值不值得继续投入。

## 目标

- 只回答一个问题：当前 `trend` 席位的目标仓位挡位，`5 挡 / 6 挡 / 7 挡 / 8 挡` 哪组更合适。
- 不改 reward 主逻辑，不改 observation profile，不新开第二套训练入口。
- 这一步的业务定位是：给 `trend` 这类已进入最小 `held_add / held_reduce / held_exit` 主链的 trader，补一套正式可回放的更细动作空间实验入口。

## 为什么先做 trend

- `stable` 已有同类正式实验入口，且当前 formal 结果仍支持默认 `5` 挡。
- `trend` 已有正式最小 `held_add` 主链和正式读板链，比 `opportunistic / explorer` 更适合先验证“更细桶位是否真能提升真钱动作表达”。
- `opportunistic / explorer` 当前仍有自己的 `held_add` compare 证据缺口；现在先不把 D1-V2 和它们的 compare 缺口搅在一起。

## 实验配置

- 配置文件：`config/training_schedule_bucket_experiment_trend.json`
- 4 组实验：
  - `trend_b5`：`[0.0, 0.25, 0.5, 0.75, 1.0]`
  - `trend_b6`：`[0.0, 0.2, 0.4, 0.6, 0.8, 1.0]`
  - `trend_b7`：`[0.0, 0.15, 0.3, 0.5, 0.7, 0.85, 1.0]`
  - `trend_b8_probe`：`[0.0, 0.1, 0.15, 0.3, 0.5, 0.7, 0.85, 1.0]`

## 推荐执行顺序

- 先做 `smoke`：确认 4 组都能正式起跑、证据落盘正常。
- 再做 `formal`：只在 `scheduler_iofast` 容器里跑，减少长跑对其他任务的影响；但当前 `trend` 这轮已明确先不继续补 formal，避免为过渡桶位 profile 额外消耗约 `1.5–2` 小时长跑。
- 做完先看 `bucket_action_usage` 有没有缓解“贴边”，再看收益 / 回撤 / 换手，不要只因为桶位更细就默认更高级。

## 正式命令

- `smoke`（推荐先跑）
  - `docker compose exec -T scheduler sh -lc "python tools/run_rl_training_from_schedule.py --schedule-path config/training_schedule_bucket_experiment_trend.json --trader-types trend_b5,trend_b6,trend_b7,trend_b8_probe --mode smoke --device cpu"`

- `formal`（长跑 / 长测 / 重 I/O 推荐用 `scheduler_iofast`）
  - `docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_training_from_schedule.py --schedule-path config/training_schedule_bucket_experiment_trend.json --trader-types trend_b5,trend_b6,trend_b7,trend_b8_probe --mode formal --device cpu"`

## 结果查看

- 批次结果：
  - `runtime_data/tmp/rl_training_batch_last.json`
- 单组训练清单：
  - `runtime_data/training_runs/<run_id>/manifest.json`
- 影子学习字段：
  - `runtime_data/training_runs/<run_id>/learning_fields_shadow.json`

## 当前已完成结果（2026-03-16）

- 已完成命令：
  - `docker compose exec -T scheduler sh -lc "cd /app && python tools/run_rl_training_from_schedule.py --schedule-path config/training_schedule_bucket_experiment_trend.json --trader-types trend_b5,trend_b6,trend_b7,trend_b8_probe --mode smoke --device cpu"`
- 4 组 `smoke` run：
  - `trend_b5` → `rl_trend_20260316_084401_2296`
  - `trend_b6` → `rl_trend_20260316_085109_2296`
  - `trend_b7` → `rl_trend_20260316_085717_2296`
  - `trend_b8_probe` → `rl_trend_20260316_090352_2296`
- 当前 smoke 观察：
  - `trend_b5`：after-fee realistic ≈ `0.0604`，MDD ≈ `-0.2586`，edge_bucket_rate ≈ `0.6983`
  - `trend_b6`：after-fee realistic ≈ `0.4311`，MDD ≈ `-0.2214`，edge_bucket_rate ≈ `0.6657`
  - `trend_b7`：after-fee realistic ≈ `0.4715`，MDD ≈ `-0.2629`，edge_bucket_rate ≈ `0.6220`
  - `trend_b8_probe`：after-fee realistic ≈ `0.5565`，MDD ≈ `-0.2437`，edge_bucket_rate ≈ `0.6282`
  - 4 组 `bucket_saturation_suspected=False`
- 当前结论：
  - `trend` 的更细桶位实验入口已经打通，且 smoke 足够证明“值得保留 D1-V2 观察价值”。
  - 但这批结果还不足以支持“立刻把默认 5 桶升掉”，因为更细桶位虽然收益有改善迹象，却还没形成正式赚钱验收闭环。
  - 因此当前先不继续跑 `formal`；后续只有在需要正式比较默认桶位升级时，再回到长跑验证。

## 判定口径

- 第一优先：扣费后收益不能明显更差
- 第二优先：最大回撤不能明显恶化
- 第三优先：换手不能明显放大
- 第四优先：`bucket_action_usage` 里的 `edge_bucket_rate / distinct_bucket_count / bucket_saturation_suspected` 要有正向改善
- 第五优先：训练质量门禁与证据门禁不能变差
- 第六优先：不能和 `promotion_evidence / profit_path_diagnostics` 的正式层级归因相冲突

## 人话解释

- 这组实验不是为了证明“桶位越多越高级”。
- 目标是找出“当前更贴近 trend 真实赚钱节奏、回撤不过分、换手不乱来、训练也稳定”的那一组。
- 如果更细桶位只带来更高换手、却没有带来正式赚钱证据改善，就继续保留默认 `5` 挡。
