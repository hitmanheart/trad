# 文件路径：docs/architecture/RL_REPEAT_POOL_AND_CANDIDATE_ARCHIVE.md
# 文件名：RL_REPEAT_POOL_AND_CANDIDATE_ARCHIVE.md
# 文件职责：保留 repeat2、训练池/生产池边界与候选池差异化治理的阶段结论，只保留当前状态、冻结边界、正式入口与追溯说明。

# RL Repeat / 股票池诊断归档

## 1）当前状态

- 本文记录 `repeat2 same_pool / new_pool` 与训练池 / 生产池边界的阶段收口。
- 当前不再作为独立活跃主线。
- 今天要看这条线，应优先回到 RL 主线与风格治理入口。

## 2）冻结边界

- 不再把旧清单整包重跑。
- 不把候选池差异、行为同质化、续训回落混成同一个问题。
- 若未来重开，必须基于新的 repeat 证据或新的候选池问题。

## 3）正式入口

- `docs/architecture/RL_MAINLINE_GUIDE.md`
- `docs/architecture/TRADER_STYLE_REFACTOR_BACKLOG.md`
- `docs/architecture/RL_GENERALIZATION_AND_ENV_ARCHIVE.md`

## 4）追溯说明

- 本文保留的意义，是告诉后续协作者：
  - `same_pool` 更像精修验证；
  - `new_pool` 更像泛化验证；
  - 训练池与生产池分层已经是既定边界。
