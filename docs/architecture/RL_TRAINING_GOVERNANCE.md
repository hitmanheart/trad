# 文件路径：docs/architecture/RL_TRAINING_GOVERNANCE.md
# 文件名：RL_TRAINING_GOVERNANCE.md
# 文件职责：统一收口 RL 训练参数治理、训练加速、高预算训练、shadow reset、指标扩展、角色契约与归因治理，作为 RL 训练治理的唯一母文档。

# RL 训练治理

## 结论小结

- 目标：把 RL 怎么训、怎么留痕、怎么加速、怎么做高预算长训、怎么处理 shadow reset、怎么解释 trader 角色和训练归因，收口成一个治理母文档。
- 为什么要做：如果 RL 训练治理散在多篇文档里，最直接的后果就是训练参数、角色边界、加速规则和归因解释各说各话，影响训练证据和后续赚钱判断。
- 做完如何判断有没有用：后续协作者只看本文，就能知道 RL 训练的正式治理边界、允许的外壳、必须的留痕和不能越过的职责边界。

## 1）当前正式范围

- RL 训练参数治理
- RL 训练归因与报告治理
- 高预算训练外壳
- 核心训练加速规范
- shadow reset 与 self-bootstrap 诊断
- 训练指标扩展与成本口径
- trader 角色契约与去同质化训练边界

## 2）正式入口

- `README.md`
- `docs/architecture/PROJECT_CONTRACTS.md`
- `docs/architecture/RL_MAINLINE_GUIDE.md`
- `zservices/training/rl_training_runtime.py`
- `tools/run_rl_training_from_schedule.py`

## 3）固定边界

- 不新增第二条正式训练主链。
- 不把运行期外壳、研究入口、诊断 howto 再各自写成独立治理主文档。
- RL 训练参数、归因、角色边界若未来变动，先更新本文和正式契约，再改代码。
- 当前正式并发默认值：
  - 周期性正式 RL 训练：默认 `4 trader` 并发。
  - 人工高预算 RL 训练：默认 `4 trader` 并发。
  - 推荐执行容器：`scheduler_iofast`。
  - 容器边界：`scheduler_iofast` 负责 RL 长任务，`scheduler` 继续负责正式下载与常规写盘型调度。
  - 人话：以后 RL 正式/高预算长训默认都按 4 人一起跑理解，但不要把“快训练容器”和“正式下载容器”混用。

## 4）吸收范围

- 本文已吸收并替代：
  - RL 训练参数治理
  - RL 训练归因与报告治理
  - 高预算训练 howto
  - 核心训练加速规范
  - shadow reset / self-bootstrap 诊断
  - 指标扩展与成本对齐说明
  - trader 角色契约与去同质化说明
  - RL 组合级训练 backlog
  - RL 奖励函数演进归档

## 5）追溯说明

- 被吸收文档中的操作细节、单次例子和阶段说明，不再分别保留为阅读入口。
- 真要追历史，优先看 Git 历史、runtime 训练证据和正式契约，而不是回到多篇分散 howto。
