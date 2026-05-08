# 文件路径：docs/architecture/TRADER_STYLE_REFACTOR_BACKLOG.md
# 文件名：TRADER_STYLE_REFACTOR_BACKLOG.md
# 文件职责：保留 4-trader 风格重构 backlog 的核心边界，只保留当前状态、冻结边界、正式入口与追溯说明。

# 4-Trader 风格重构 Backlog

## 1）当前状态

- 这条线的目标，是把 `stable / trend / opportunistic / explorer` 的赚钱定位重新拉开。
- 当前仍是 backlog，不是现役整包实施单。
- 部分风格治理结果已经被当前主线吸收，剩余条目只保留方向，不保留旧施工清单。

## 2）冻结边界

- 不为“看起来更不同”而牺牲最终赚钱能力。
- 不先验证就硬切大规模配额或整体替换候选池框架。
- 若未来重开，先统一风格定义，再看候选池差异，再看 LGBM / RL 配套是否需要微调。

## 3）正式入口

- `docs/architecture/RL_MAINLINE_GUIDE.md`
- `docs/architecture/LGBM_FORMAL_MAINLINE_ARCHIVE.md`
- `docs/architecture/RL_REPEAT_POOL_AND_CANDIDATE_ARCHIVE.md`

## 4）追溯说明

- 本文保留的意义，是告诉后续协作者：
  - 风格重构的目标不是“差异越大越好”；
  - 而是“风格有业务意义、最终能赚钱、资源成本可控”。
