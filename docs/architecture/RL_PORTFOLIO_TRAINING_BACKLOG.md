# 文件路径：docs/architecture/RL_PORTFOLIO_TRAINING_BACKLOG.md
# 文件名：RL_PORTFOLIO_TRAINING_BACKLOG.md
# 文件职责：收口 RL 组合级训练 backlog，只保留当前状态、冻结边界、正式入口与追溯说明。

# RL 组合级训练 Backlog

## 1）当前状态

- 这条线的目标是把 RL 从单票训练逐步推进到更接近生产的组合级能力。
- 当前结论：它仍是长期 backlog，不是当前正式主线。
- 当前已完成的最小闭环是“敢交易”的基础能力与成交/拦截留痕。

## 2）冻结边界

- 不在现阶段直接扩成组合级正式主线。
- 不在撮合、成本、仓位、评估口径未统一前强推多标的动作空间。
- 不把本 backlog 误读成当前活跃待办。
- 若未来重开，必须先说明为什么现在值得做、收益是否大于复杂度。

## 3）未来重开前必须满足

- 统一训练 / 回测 / 生产的撮合与成本口径。
- 明确组合级动作空间与仓位语义。
- 明确新的门禁：必须有成交，不能靠刷交易量制造假提升，必须看成本后收益与回撤。

## 4）正式入口

- `README.md`
- `docs/architecture/PROJECT_CONTRACTS.md`
- `docs/architecture/RL_MAINLINE_GUIDE.md`
- `tools/run_rl_training_from_schedule.py`
- `zservices/training/rl_training_runtime.py`

## 5）追溯说明

- 本文保留的意义，是告诉后续协作者：组合级能力是长期目标，不是今天就要落地的正式主线。
- 真要重开时，先看当前 RL 主线与训练入口，再决定是否单独立项。
