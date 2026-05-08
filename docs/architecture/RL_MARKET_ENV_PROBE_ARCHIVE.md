# 文件路径：docs/architecture/RL_MARKET_ENV_PROBE_ARCHIVE.md
# 文件名：RL_MARKET_ENV_PROBE_ARCHIVE.md
# 文件职责：保留 market12 / market4_probe 的最终冻结结论，只保留当前状态、冻结边界、正式入口与追溯说明。

# RL 市场环境 Probe 归档

## 1）当前状态

- 当前正式结论不变：
  - `market12` 不接入 RL 正式训练；
  - `market4_probe` 不接入 RL 正式训练，也不进入选股正式主线。
- 本文只保留研究冻结说明，不再是活跃实验路线。

## 2）冻结边界

- 不把 `market12` 或 `market4_probe` 重新包装成当前默认 observation 候选。
- 不继续沿旧 probe 路线扩张正式主线。
- 若未来必须重开，必须重新立项并补新的 compare 证据。

## 3）正式入口

- `README.md`
- `docs/architecture/MODEL_VERSION_REGISTRY.md`
- `docs/architecture/PROJECT_CONTRACTS.md`
- `docs/research/market12_probe/market12_factor_probe_last.md`

## 4）追溯说明

- 本文保留的意义，是防止后续协作者再次把已冻结 probe 当成当前正式入口。
