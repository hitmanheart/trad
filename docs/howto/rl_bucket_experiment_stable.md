<!--
文件路径：docs/howto/rl_bucket_experiment_stable.md
文件名：rl_bucket_experiment_stable.md
文件职责：说明 stable 席位目标仓位挡位 4 组最小正式实验的执行方法与判定口径
-->

# stable 挡位实验（最小正式方案）

## 目标

- 只回答一个问题：当前 `stable` 席位的目标仓位挡位，`5 挡 / 6 挡 / 7 挡 / 8 挡` 哪组更合适。
- 不改 reward 主逻辑，不改 observation profile，不新开第二套训练入口。

## 实验配置

- 配置文件：`config/training_schedule_bucket_experiment_stable.json`
- 4 组实验：
  - `stable_b5`：`[0.0, 0.25, 0.5, 0.75, 1.0]`
  - `stable_b6`：`[0.0, 0.2, 0.4, 0.6, 0.8, 1.0]`
  - `stable_b7`：`[0.0, 0.15, 0.3, 0.5, 0.7, 0.85, 1.0]`
  - `stable_b8_probe`：`[0.0, 0.1, 0.15, 0.3, 0.5, 0.7, 0.85, 1.0]`

## 推荐执行顺序

- 先做 `smoke`：确认 4 组都能正式起跑、证据落盘正常。
- 再做 `formal`：只在 `scheduler_iofast` 容器里跑，减少长跑对其他任务的影响。

## 正式命令

- `smoke`（推荐先跑）
  - `docker compose exec -T scheduler sh -lc "python tools/run_rl_training_from_schedule.py --schedule-path config/training_schedule_bucket_experiment_stable.json --trader-types stable_b5,stable_b6,stable_b7,stable_b8_probe --mode smoke --device cpu"`

- `formal`（长跑 / 长测 / 重 I/O 推荐用 `scheduler_iofast`）
  - `docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_training_from_schedule.py --schedule-path config/training_schedule_bucket_experiment_stable.json --trader-types stable_b5,stable_b6,stable_b7,stable_b8_probe --mode formal --device cpu"`

## 结果查看

- 批次结果：
  - `runtime_data/tmp/rl_training_batch_last.json`
- 单组训练清单：
  - `runtime_data/training_runs/<run_id>/manifest.json`
- 影子学习字段：
  - `runtime_data/training_runs/<run_id>/learning_fields_shadow.json`

## 判定口径

- 第一优先：扣费后收益不能明显更差
- 第二优先：最大回撤不能明显恶化
- 第三优先：换手不能明显放大
- 第四优先：训练质量门禁与证据门禁不能变差

## 人话解释

- 这组实验不是为了证明“挡位越多越高级”。
- 目标是找出“当前最能赚钱、回撤不过分、换手不乱来、训练也稳定”的那一组。
