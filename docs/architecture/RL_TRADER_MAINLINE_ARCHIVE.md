# 文件路径：docs/architecture/RL_TRADER_MAINLINE_ARCHIVE.md
# 文件名：RL_TRADER_MAINLINE_ARCHIVE.md
# 文件职责：保留 4 个 trader 主脑切到 RL incumbent 的收口结论，只保留当前状态、冻结边界、正式入口与追溯说明。

# RL Trader 主线归档

## 1）当前状态

- `stable / trend / opportunistic / explorer` 的正式主脑已统一收口到 `RL incumbent basket serving`。
- 本文只保留“规则主脑退出正式主链、RL incumbent 成为默认”的追溯说明。
- 当前正式主线应优先看：
  - `README.md`
  - `docs/architecture/RL_MAINLINE_GUIDE.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`

## 2）冻结边界

- 正式链路不能静默回退到规则。
- 不恢复旧 adapter、旧规则主脑或“RL 出错自动回规则”的隐性路径。
- 若未来重开 trader 主脑级大迁移，必须基于新的正式证据重新立项。

## 3）正式入口

- `README.md`
- `docs/architecture/RL_MAINLINE_GUIDE.md`
- `docs/architecture/PROJECT_CONTRACTS.md`
- `docs/architecture/MODEL_VERSION_REGISTRY.md`

## 4）追溯说明

- 本文保留的价值，是说明为什么今天的 trader 主脑默认只认 RL incumbent，而不再认旧规则路线。
