# 文件路径：docs/architecture/RL_GENERALIZATION_AND_ENV_ARCHIVE.md
# 文件名：RL_GENERALIZATION_AND_ENV_ARCHIVE.md
# 文件职责：保留 RL 泛化与环境输入阶段结论的追溯说明，只保留当前状态、冻结边界、正式入口与历史定位。

# RL 泛化与环境输入归档

## 1）当前状态

- 本文记录 `same_pool / new_pool` 与环境输入健康收口的阶段结论。
- 当前不再作为独立活跃主线。
- 今天要看环境输入与 RL 主线，应优先看：
  - `docs/architecture/RL_MAINLINE_GUIDE.md`
  - `docs/architecture/MARKET_SECTOR_ENV_MAINLINE_ARCHIVE.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`

## 2）冻结边界

- 不再围绕同一批 `same_pool / new_pool` 老问题重复开长文。
- 不把 `market_env` 内部问题与 RL 最终正式 observation 混成一件事。
- 若未来重开，必须基于新的对照证据或新的环境输入问题。

## 3）正式入口

- `README.md`
- `docs/architecture/RL_MAINLINE_GUIDE.md`
- `docs/architecture/MARKET_SECTOR_ENV_MAINLINE_ARCHIVE.md`
- `docs/architecture/PROJECT_CONTRACTS.md`

## 4）追溯说明

- 本文保留的价值，是解释：
  - 为什么换股票池后更容易暴露泛化问题；
  - 为什么环境输入稳定性会直接影响 RL 赚钱能力。
