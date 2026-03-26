# 文件路径：fix-xunlian-1.md
# 文件名：fix-xunlian-1.md
# 文件职责：记录 RL 训练统一编排核心收口工作的业务目标、关键事实、阶段计划、工作项与状态，避免后续脑裂推进。

## 1. 业务目标

- 目标
  - 把 RL 训练入口收口为“周期性正式训练 + 人工高预算训练”两类正式入口，共用同一套训练编排核心，只区分预算档位。
- 为什么做
  - 现在项目里虽然底层训练 runtime 大体共用，但不同入口在并行方式、单 trader 运行方式、repeat / pass 续训语义、seed 步进、固定报告与进度上仍有分叉。
  - 这会直接造成：同样叫 RL 训练，实际训练方法不一样；训练结果难比较；后续参数优化容易漏同步；长期不利于稳定提高策略赚钱能力。
- 做完怎么验收
  - 任一训练入口，如果不看预算参数，只看“训练方法”，应满足：
    - 并行规则统一：外层默认 `max_parallel_traders=2`
    - 单 trader 内核统一：每个 child batch 只跑一个 trader
    - repeat / continue 规则统一：后一轮优先续当前 batch 内 `best-so-far challenger`
    - seed 规则统一：repeat/pass 都有明确步进与落盘
    - 固定报告与进度字段统一：至少能共用同一批次结果、同一重复搜索诊断字段

## 2. 当前关键事实

- 已确认
  - `tools/run_rl_training_from_schedule.py` 是正式训练主入口。
  - `tools/run_rl_high_budget_training.py` 已改成只负责编排预算 / pass / 护栏，真实 batch 统一回到 `tools/run_rl_training_from_schedule.py`。
  - 调度器自动周训走 `scheduler_training_mixin_rl_training.py`，当前仍直接调用 runtime，但 repeat / best-so-far 语义已对齐常规 formal。
  - `formal` 当前默认 `formal_repeat_runs=2`，`repeat_seed_stride=1`。
  - 高预算当前默认 `max_parallel_traders=2`、`sequential_passes` 可放大、`pass_seed_stride=1000`。
- 本轮已额外验证
  - Docker 口径 `py_compile + 定向单测` 已通过。
  - 小型 smoke 验证已证明：父批次会拆成单 trader child，child 命令明确带 `--inner-child-run --max-parallel-traders 1`。
  - 排查中发现一条历史 `formal` 进程残留在 `scheduler_iofast` 容器并长期占用 trader 锁；已停掉，锁已复原。

## 3. 推荐目标结构

- 核心原则
  - 只保留一个统一训练编排核心。
  - 各训练入口只允许调：
    - 预算（`stage1/2_timesteps`）
    - 轮次（`formal_repeat_runs` / `sequential_passes`）
    - 并行度（`max_parallel_traders`）
    - 前置护栏（如 continue source required、index_daily ready）
- 不应再分叉的部分
  - 并行外壳
  - 单 trader 运行语义
  - repeat / continue 规则
  - seed 步进规则
  - 重复搜索诊断字段
  - 基础 batch 结果结构

## 4. 阶段计划

### Phase A：收口训练编排核心

- 状态：已完成
- 工作项
  - [x] 停止当前旧口径正式训练，避免混入口径结果
  - [x] 常规 formal repeat 已支持 `best-so-far + repeat_search_reuse_diagnostics`
  - [x] 自动周训 repeat 已同步同样逻辑
  - [x] `run_rl_training_from_schedule.py` 成为统一外层批次编排核心（并行 2 / 单 trader child）
  - [x] `bootstrap / high_budget` 改成只调用统一主入口，不再各自实现另一套并行内核

### Phase B：统一进度与固定报告契约

- 状态：已完成
- 工作项
  - [x] 统一 batch 级执行元数据：`requested/effective_max_parallel_traders`、`waves`、`child_batches`
  - [x] 统一 repeat/pass 级重复搜索诊断字段
  - [x] 评估后决定保留现有固定报告脚本，只统一“数据生产契约”而不重写展示脚本
  - [x] 统一高预算 / formal / bootstrap 的 handoff 关键字段

### Phase C：统一预算档位与入口边界

- 状态：已完成
- 工作项
  - [x] 明确 formal / high_budget / bootstrap 的 profile（人话：训练档位）差异只剩预算和护栏
  - [x] 文档回填：README / howto / fix 文档
  - [x] scheduler 周训进一步收口到批次级统一入口

### Phase D：测试与清理

- 状态：已完成
- 工作项
  - [x] 单测覆盖新的统一编排 helper 和主入口关键逻辑
  - [x] Docker 口径编译 / 定向测试
  - [x] 删除已废弃的并行外壳逻辑与不再需要的兼容分支

### Phase E：运行可见性与两代服务快照

- 状态：已完成（2026-03-22 晚补稳定性收口）
- 工作项
  - [x] 周期工作台补“当前运行中训练”只读事实，不再只能靠撞锁才知道后台在跑
  - [x] formal / high_budget 统一写 `runtime_data/tmp/active_training_tasks.json`
  - [x] formal 活动状态收口为“仅批次开始写 + 结束时清理”，不再在 child/progress/trader 级中途频繁改写
  - [x] RL serving 模型新增最近 2 代快照层：本地 `runtime_data/model_snapshots/rl_trader/` + Git 导出 `serving_model_snapshots/rl_trader/`
  - [x] 两类快照目录都只保留最近 2 代，超出即删除，避免无限膨胀

## 5. 当前实施约束

- 必须使用 Docker 正式口径验证，不拿宿主机直跑当验收结论。
- 当前工作区已有若干非本次任务产生的修改，实施时必须避免误覆盖。
- 当前固定报告脚本已经存在，优先复用，不轻易重写展示层；若要改，应优先统一底层结果契约。

## 6. 本轮建议的停止条件

- `formal`、`high_budget`、`bootstrap` 三类入口都改为：
  - 统一通过 `run_rl_training_from_schedule.py` 执行真实 batch
  - 默认 `max_parallel_traders=2`
  - 单 child batch 只处理 1 个 trader
  - repeat / continue / seed / 重复搜索诊断语义一致
- Docker 编译通过
- 定向测试通过
- 文档已回填

## 7. 当前结论

- 已满足
  - 本轮“统一训练编排核心 + 周训收口 + 运行可见性 + 两代服务快照”的目标已达成。
  - 当前 `系统概览 -> 周期工作台` 已能直接看到“现在谁在训练、什么时候开始、训练对象是谁”；formal 中途 ETA 允许为空，以换取更稳定的长跑训练。
  - 当前 serving 备份层已限制为最近 2 代：本地快照与 Git 导出目录都不会无限增长。
