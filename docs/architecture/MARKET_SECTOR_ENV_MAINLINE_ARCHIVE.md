# 文件路径：docs/architecture/MARKET_SECTOR_ENV_MAINLINE_ARCHIVE.md
# 文件名：MARKET_SECTOR_ENV_MAINLINE_ARCHIVE.md
# 文件职责：归档 Market / Sector 环境输入主线的收口结论，只保留当前正式语义、冻结边界、正式入口与追溯说明。

# Market / Sector Env 当前主线归档

## 1）当前状态

- MarketEnv / SectorEnv 当前正式定位是 `facts-only` 输入层。
- 它们只负责描述市场与板块事实，不负责给出买卖答案。
- 正式 RL 主线仍只有：
  - `zservices/training/rl_training_runtime.py`
- 本文已归档，不再承担环境输入演进长文职责。

## 2）冻结边界

- MarketEnv / SectorEnv 不得成为第二个交易大脑。
- 不得把历史 observation 版本、旧字段组合、旧 probe 路线重新包装成当前正式默认。
- 不得在本文持续累积阶段实验流水、单次验证数字、旧版本背景长说明。
- 若未来要新增正式环境字段，必须先更新：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - 必要的版本/契约文档

## 3）正式入口

- 当前正式入口：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `docs/architecture/MODEL_VERSION_REGISTRY.md`
  - 相关 diagnostics 与 runtime 只读验证资产
- 若要看当前 observation / 环境版本，以正式版本登记和代码事实为准，不以本文历史表述为准。

## 4）追溯说明

- 本文保留的价值，是告诉后续协作者：
  - 环境输入主线已经收口；
  - 它只提供 facts，不提供交易答案；
  - 历史 probe 与旧 observation 只用于追溯，不是今天的默认入口。
