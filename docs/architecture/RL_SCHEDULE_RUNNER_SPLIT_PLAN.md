# 文件路径：docs/architecture/RL_SCHEDULE_RUNNER_SPLIT_PLAN.md
# 文件名：RL_SCHEDULE_RUNNER_SPLIT_PLAN.md
# 文件职责：为 `tools/run_rl_training_from_schedule.py` 提供低风险治理分解稿，明确当前结构、目标结构、迁移动线、允许先动的壳层与停止条件。

# RL Schedule Runner 拆分设计稿

## 结论小结

- 目标：把 `tools/run_rl_training_from_schedule.py` 里哪些是可安全治理的编排壳层，哪些是当前不能轻拆的正式训练语义，先写清楚。
- 为什么要做：这个文件是 RL 正式训练外壳。若只为了缩短文件就直接乱拆，最坏后果不是“脚本不好看”，而是 schedule 口径、preflight 阻断、batch 留痕和训练结果解释分家，影响后续真钱冠军链判断。
- 做完如何判断有没有用：
  - 协作者能明确知道这轮只能先收 `args / payload / report` 壳层；
  - 后续治理不会把训练编排误升级成训练语义重构；
  - 可按阶段推进，并有明确停止条件。

## 1）当前结构

### 1.1 当前角色

- 当前正式宿主：`tools/run_rl_training_from_schedule.py`
- 当前正式职责：
  - 读取 `config/training_schedule.json`
  - 解析 trader 子集、mode、schedule 安全约束
  - 执行 training preflight
  - 串行或并行跑 trader batch
  - 写训练回执、batch 结果、style divergence、regression 报告
  - 更新 active training task

### 1.2 谁生产、谁消费

- 生产者
  - CLI：`tools/run_rl_training_from_schedule.py`
  - scheduler 训练入口
- 消费者
  - `README.md`
  - `tools/readme-tools.md`
  - `docs/howto/evaluation_entrypoints.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - RL 训练相关 latest/history/receipt 读板工具

### 1.3 当前职责分组

- A. 参数与 schedule 入口
  - `_add_training_schedule_*`
  - `_build_parser`
  - `_load_schedule_and_selected_traders`

- B. preflight 与输入准备
  - `_build_training_preflight_or_blocked`
  - `_resolve_batch_input_context`
  - `_ensure_latest_trading_plan_input_consistency`
  - `_prewarm_ohlcv_cache_for_batch`

- C. batch 执行编排
  - `_run_serial_trader_training_batches`
  - `_run_regression_mode`
  - `main`

- D. 回执 / payload / 状态摘要
  - `_build_*payload`
  - `_write_finish_receipt_for_batch`
  - `_build_batch_execution_record`

- E. 报告与只读诊断
  - `_build_style_divergence_*`
  - `_persist_style_divergence_report`
  - `_build_regression_*`

## 2）目标结构

### 2.1 推荐目标结构（最小入侵方案）

- 对外入口保持不变：
  - `tools/run_rl_training_from_schedule.py` 继续作为正式 CLI 入口
- 内部按职责收口成三块优先层：
  - `args`：参数装配与 parser
  - `payload/report`：状态 payload、receipt payload、只读报告 builder
  - `orchestration`：preflight + batch 编排 + main

### 2.2 当前允许先动的层

- 允许：
  - `args`
  - `payload`
  - `receipt`
  - `style divergence / regression` 的只读报告层
- 暂不允许：
  - `preflight` 阻断语义
  - `parallel / serial batch` 主流程
  - `run_scheduled_trader_rl_training_job` 调用参数语义
  - `mode=formal/smoke/regression` 的真实行为差异

## 3）迁移动线

### 阶段 0：只读盘点

- 盘清当前函数块和正式消费者。
- 当前文档承担该阶段产物。

### 阶段 1：同文件内 A 类收口

- 只动：
  - `_add_training_schedule_*`
  - `_build_*payload`
  - `_write_*`
  - `_build_style_divergence_*`
  - `_build_regression_*`
- 禁止：
  - 改训练结果
  - 改 preflight 阻断条件
  - 改 batch 调度顺序

### 阶段 2：薄 support 外提（可选）

- 仅当阶段 1 稳定后，再考虑把纯 payload / 纯 report helper 外提到 support 模块。
- 主文件仍保留正式入口。

### 阶段 3：继续评估 preflight / orchestration（当前不是默认）

- 只有当 A 类收口完成且验证稳定后，才重新评估 B 类。
- 若开始碰训练语义或阻断语义，必须停止轻量治理。

## 4）推荐优先级

### 推荐方案（最省心）

1. 先收 `payload / receipt` 层
2. 再收 `args / parser` 层
3. 再收 `style divergence / regression report` 只读层
4. 暂停，不继续碰 `preflight / batch / main`

### 备选方案（更强但更复杂）

- 继续朝 support 模块外提推进
- 代价：
  - import 面更大
  - Docker 验证面更大
  - 更容易误碰训练语义

## 5）停止条件

- 如果某次改动需要改变：
  - `formal / smoke / regression` 真实行为
  - preflight block 条件
  - batch 并行/串行执行顺序
  - manifest / receipt / latest/history 契约
  - `run_scheduled_trader_rl_training_job` 调用入参语义
- 则停止当前轻量治理，回退到“只评估不施工”。

## 6）一句话版

- `tools/run_rl_training_from_schedule.py` 值得治理，但当前只应先收 `args / payload / report` 壳层；不要把训练编排治理误做成训练语义重构。
