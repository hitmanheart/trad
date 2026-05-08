# 文件路径：docs/architecture/RL_TRAINING_PARAMETER_GOVERNANCE.md
# 文件名：RL_TRAINING_PARAMETER_GOVERNANCE.md
# 文件职责：收口 RL 训练参数治理口径，只保留当前治理分级、冻结边界、正式入口与追溯说明。

# RL 训练参数治理清单

## 1）当前状态

- 本文定义 RL 正式训练参数的治理分级。
- 当前只回答：
  - 哪些参数必须硬校验；
  - 哪些参数必须留痕；
  - 哪些参数暂不纳入机制化治理。
- 正式训练主链仍固定在：
  - `zservices/training/rl_training_runtime.py`
  - `tools/run_rl_training_from_schedule.py`

## 2）冻结边界

- 不新增第二训练主链。
- 不把所有小参数都拖进硬阻断。
- 不把历史兼容骨架重新接回正式 scheduler / CLI。
- 任何新的训练语义变化，先更新 `README.md` 与 `PROJECT_CONTRACTS.md`，再改代码。

## 3）治理分级

- A 类：必须硬校验
  - 会改变模型“学什么”的参数。
- B 类：必须留痕
  - 会影响结果解释，但不一定需要当场阻断的参数。
- C 类：暂不纳入机制化治理
  - 变化频繁、主语义影响较小的预算/调度参数。
- 晋级分数门参数单列为 B 类治理。

## 4）正式入口

- `README.md`
- `docs/architecture/PROJECT_CONTRACTS.md`
- `docs/architecture/MODEL_VERSION_REGISTRY.md`
- `zservices/training/rl_training_runtime.py`

## 5）追溯说明

- 本文只保留“RL 训练参数该怎么看”的规则，不继续记录批次化修复流水。
- 若要看某次训练的实际参数值，应看 manifest 与 runtime 读板，不应回到本文找数值。
