# 文件路径：docs/architecture/LGBM_TRAINING_ROUTING_SPLIT_PLAN.md
# 文件名：LGBM_TRAINING_ROUTING_SPLIT_PLAN.md
# 文件职责：记录 LGBM 正式训练从“前置写数据 + 后续纯训练耦合”演进为两阶段容器路由的立项方案。

# LGBM 训练路由拆分立项方案

## 1. 结论小结

- 我们想做什么
  - 把当前 LGBM 正式训练拆成两段：`scheduler` 负责补齐 `stock_behavior` 等正式派生数据，`scheduler_iofast` 负责只读纯训练。
- 为什么要做
  - 对炒股赚钱来说，训练慢不是唯一问题；更危险的是训练时读到半旧半新的数据，导致 selector 收益、胜率、回撤证据失真。
  - 两阶段拆分能保留正式数据真相，同时让纯训练吃稳定快照，减少长跑 I/O 成本。
- 做完如何判断有没有用
  - `stock_behavior` 准备阶段有明确 receipt（执行回执，人话：这次准备了哪些数据、是否完整）。
  - 纯训练阶段 manifest（产物清单，人话：训练结果留痕）明确绑定同一批快照、参数、版本和 preflight receipt。
  - 正式 `stock_selector_registry__global.json` 仍只在训练成功且门禁通过后更新。

## 2. 当前结构 -> 目标结构

- 当前结构
  - `tools/train_stock_selection_lgbm_ranker_ssot_p0.py` 直接调用 `zservices/training/lgbm_training_runtime.py`。
  - 训练 runtime 内部会执行 `stock_behavior` 区间 preflight。
  - preflight 会写正式派生层：
    - `trad_data/unified/derived/stock_behavior/daily/`
    - `trad_data/unified/derived/stock_behavior/manifest/`
    - `runtime_data/stock_behavior_last.json`
  - 因此完整正式训练当前必须走 `scheduler`。

- 目标结构
  - 阶段 A：`scheduler` 执行 `stock_behavior` 周训准备和数据完整性检查。
  - 阶段 B：生成或确认只读快照可用于训练。
  - 阶段 C：`scheduler_iofast` 读取快照执行 LGBM 纯训练。
  - 阶段 D：训练成功后按现有门禁更新 manifest/history/registry，不把 `scheduler_iofast` 改成正式写数据容器。

## 3. 生产者与消费者

- 数据源
  - A 股日线与派生数据：`trad_data/unified/`
  - 股性派生层：`trad_data/unified/derived/stock_behavior/`
  - LGBM 训练参数：CLI 参数、`share.contracts.model_version_contracts`
  - runtime 证据：`runtime_data/stock_behavior_last.json`、`runtime_data/stock_selection_lgbm_ranker/*`

- 生产者
  - `scheduler`：正式数据准备、`stock_behavior` preflight、正式派生层写入。
  - `scheduler_iofast`：目标态只读纯训练 runner，不负责正式派生层写入。
  - `zservices/training/lgbm_training_runtime.py`：LGBM 训练产物与 manifest 生产者。

- 消费者
  - 正式 selector registry：`runtime_data/stock_selector_registry__global.json`
  - 正式选股：`stock_selection_by_trader` 相关运行链
  - 正式读板：README、模型版本登记、选股质量报告、promotion evidence
  - 测试：LGBM runtime、scheduler 周训、系统概览周期任务测试

## 4. 影响面与同步修订范围

- 直接受影响模块
  - `tools/train_stock_selection_lgbm_ranker_ssot_p0.py`
  - `zservices/training/lgbm_training_runtime.py`
  - scheduler 周训入口与任务元数据
  - `docs/architecture/TRAINING_CONTAINER_ROUTING.md`
  - LGBM runtime / scheduler 相关测试

- 间接受影响模块
  - `runtime_data/stock_selector_registry__global.json` 消费链
  - stock selection 正式 smoke
  - 选股质量和 promotion evidence 读板

- 当前确认不受影响
  - RL 正式训练主链：不读取 LGBM 训练两阶段 receipt。
  - 交易计划生成主链：只消费已生效 selector registry，不直接消费训练中间过程。
  - UI 页面：只读最终 registry、manifest、读板摘要；不应直接依赖两阶段内部临时文件。

## 5. 推荐实施路线

- 推荐方案（最省心）
  - 第 1 批：新增只读 preflight receipt，先不改变训练容器。
  - 第 2 批：让训练入口可选择 `--skip-stock-behavior-preflight --stock-behavior-preflight-receipt <path>`。
  - 第 3 批：用 `scheduler` 生成 receipt，再用 `scheduler_iofast` 跑纯训练 smoke。
  - 第 4 批：确认 manifest/history/registry 字段完整后，再迁移正式周训编排。

- 备选方案（更强但更复杂）
  - 新增明确的两阶段调度任务：`lgbm_weekly_prepare` + `lgbm_weekly_fit`.
  - 好处是调度语义更清楚。
  - 代价是需要同步 UI 周期任务、scheduler 状态、失败重试和告警读板。

## 6. 门禁与停止条件

- 必须保留的硬边界
  - 不把 `scheduler_iofast` 改成正式可写数据容器。
  - 不允许纯训练阶段补写 `trad_data/unified/derived/stock_behavior/`。
  - 不允许缺少 preflight receipt 时继续声明“正式训练成功”。
  - 不允许训练失败清空上一版可用 selector registry。

- 停止条件
  - 如果说不清楚纯训练使用的是哪一批快照、哪一份 preflight receipt，暂停。
  - 如果 manifest 无法追踪 `stock_behavior` 准备状态，暂停。
  - 如果 registry 更新时无法证明模型来自完整两阶段链路，暂停。
  - 如果 Docker 中 `scheduler_iofast` 无法加载 lightgbm 或读取快照，暂停，不得用宿主机结果替代正式验收。

## 7. 最小验证清单

- 阶段 A 验证
  - `scheduler` 内执行 stock_behavior prepare。
  - 检查 `runtime_data/stock_behavior_last.json` 与派生层 manifest 覆盖目标窗口。

- 阶段 C 验证
  - `scheduler_iofast` 内执行 LGBM 纯训练 smoke。
  - 检查训练 manifest 写入 `stock_behavior_preflight_receipt_path` 或等价字段。
  - 检查模型产物、质量快照、auto promotion 摘要不缺字段。

- 回归测试
  - `tests/unit/test_scheduler_lgbm_weekly_training.py`
  - `tests/unit/zservices/training/test_lgbm_fix_lgbm_2_runtime.py`
  - 正式选股 smoke / registry 命中验证

