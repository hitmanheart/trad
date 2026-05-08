<!--
文件路径：docs/howto/rl_bucket_experiment.md
文件名：rl_bucket_experiment.md
文件职责：统一说明 RL 目标仓位桶位实验的正式研究入口，收口 stable 与 trend 两类挡位实验的执行方法、结果位置与判定口径。
-->

# RL 桶位实验

## 当前定位

- 本文是 RL 目标仓位桶位实验的统一研究入口。
- 只回答“当前 trader 的更细桶位值不值得继续观察”，不是正式默认训练方案，也不是第二套 RL 主线。
- 正式阅读顺序不变：先看 `stock_selection_quality / position_sizing_posterior / Team Gate / profit_path_diagnostics`，最后才判断桶位实验是否有额外价值。

## 与正式主线的关系

- 本文负责什么
  - 统一记录 `stable` 与 `trend` 桶位实验的配置、命令、结果位置和判定口径。
- 本文不负责什么
  - 不替代 `README.md`、`docs/architecture/PROJECT_CONTRACTS.md`、`docs/architecture/RL_MAINLINE_GUIDE.md`。
  - 不因为 smoke 或单次 formal 看起来更好，就直接改正式默认桶位。

## 通用规则

- 不改 reward 主逻辑，不改 observation profile，不新开第二套训练入口。
- 推荐顺序固定为：
  - 先跑 `smoke`
  - 再跑 `formal`
  - 先看是不是别层已经把利润吃掉，再看更细桶位是否真提供额外价值
- 通用结果位置：
  - 批次结果：`runtime_data/tmp/rl_training_batch_last.json`
  - 单组训练清单：`runtime_data/training_runs/<run_id>/manifest.json`
  - 影子学习字段：`runtime_data/training_runs/<run_id>/learning_fields_shadow.json`

## stable 桶位实验

- 目标
  - 只回答当前 `stable` 席位的目标仓位挡位，`5 挡 / 6 挡 / 7 挡 / 8 挡` 哪组更合适。
- 配置文件
  - `config/training_schedule_bucket_experiment_stable.json`
- 4 组实验
  - `stable_b5`：`[0.0, 0.25, 0.5, 0.75, 1.0]`
  - `stable_b6`：`[0.0, 0.2, 0.4, 0.6, 0.8, 1.0]`
  - `stable_b7`：`[0.0, 0.15, 0.3, 0.5, 0.7, 0.85, 1.0]`
  - `stable_b8_probe`：`[0.0, 0.1, 0.15, 0.3, 0.5, 0.7, 0.85, 1.0]`
- 固定读板顺序
  - `runtime_data/stock_selection_quality_last.json`
  - `runtime_data/position_sizing_posterior_last.json`
  - `runtime_data/profit_path_diagnostics_last.json`
  - 最后再看本实验自己的 `rl_training_batch_last.json` 与 `manifest.json`
- 正式命令
  - `smoke`：
    - `docker compose exec -T scheduler sh -lc "python tools/run_rl_training_from_schedule.py --schedule-path config/training_schedule_bucket_experiment_stable.json --trader-types stable_b5,stable_b6,stable_b7,stable_b8_probe --mode smoke --device cpu"`
  - `formal`：
    - `docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_training_from_schedule.py --schedule-path config/training_schedule_bucket_experiment_stable.json --trader-types stable_b5,stable_b6,stable_b7,stable_b8_probe --mode formal --device cpu"`
- 判定口径
  - 第一优先：扣费后收益不能明显更差
  - 第二优先：最大回撤不能明显恶化
  - 第三优先：换手不能明显放大
  - 第四优先：训练质量门禁与证据门禁不能变差
  - 第五优先：不能和 `promotion_evidence / profit_path_diagnostics` 的正式结论相冲突

## trend 桶位实验

- 目标
  - 只回答当前 `trend` 席位的目标仓位挡位，`5 挡 / 6 挡 / 7 挡 / 8 挡` 哪组更合适。
- 为什么先做 trend
  - `stable` 已有同类正式实验入口，当前 formal 结果仍支持默认 `5` 挡。
  - `trend` 已进入最小 `held_add / held_reduce / held_exit` 主链，更适合先验证更细桶位是否真能提升真钱动作表达。
  - `opportunistic / explorer` 仍有自己的 compare 证据缺口，当前不混做。
- 配置文件
  - `config/training_schedule_bucket_experiment_trend.json`
- 4 组实验
  - `trend_b5`：`[0.0, 0.25, 0.5, 0.75, 1.0]`
  - `trend_b6`：`[0.0, 0.2, 0.4, 0.6, 0.8, 1.0]`
  - `trend_b7`：`[0.0, 0.15, 0.3, 0.5, 0.7, 0.85, 1.0]`
  - `trend_b8_probe`：`[0.0, 0.1, 0.15, 0.3, 0.5, 0.7, 0.85, 1.0]`
- 固定读板顺序
  - `runtime_data/stock_selection_quality_last.json`
  - `runtime_data/position_sizing_posterior_last.json`
  - Team Gate 与 `runtime_data/profit_path_diagnostics_last.json`
  - 最后再看 `bucket_action_usage`、`rl_training_batch_last.json`、`manifest.json`
- 正式命令
  - `smoke`：
    - `docker compose exec -T scheduler sh -lc "python tools/run_rl_training_from_schedule.py --schedule-path config/training_schedule_bucket_experiment_trend.json --trader-types trend_b5,trend_b6,trend_b7,trend_b8_probe --mode smoke --device cpu"`
  - `formal`：
    - `docker compose exec -T scheduler_iofast sh -lc "python tools/run_rl_training_from_schedule.py --schedule-path config/training_schedule_bucket_experiment_trend.json --trader-types trend_b5,trend_b6,trend_b7,trend_b8_probe --mode formal --device cpu"`
- 判定口径
  - 第一优先：扣费后收益不能明显更差
  - 第二优先：最大回撤不能明显恶化
  - 第三优先：换手不能明显放大
  - 第四优先：`bucket_action_usage` 里的 `edge_bucket_rate / distinct_bucket_count / bucket_saturation_suspected` 要有正向改善
  - 第五优先：训练质量门禁与证据门禁不能变差
  - 第六优先：不能和 `promotion_evidence / profit_path_diagnostics` 的正式层级归因相冲突

## 人话解释

- 这组实验不是为了证明“桶位越多越高级”。
- 真正要回答的是：更细的动作档位，能不能在扣费后更赚钱、回撤别太大、换手别乱跳。
- 如果只是动作看起来更细，但真钱证据没改善，就继续保留当前默认桶位。
