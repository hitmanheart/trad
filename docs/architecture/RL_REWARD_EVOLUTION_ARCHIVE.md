# 文件路径：docs/architecture/RL_REWARD_EVOLUTION_ARCHIVE.md
# 文件名：RL_REWARD_EVOLUTION_ARCHIVE.md
# 文件职责：保留 RL 奖励函数治理的收口结论，只保留当前状态、冻结边界、正式入口与追溯说明。

# RL 奖励函数演进归档

## 1）当前状态

- 当前正式默认奖励口径已经收口到更贴近赚钱的 `log_return_net_fee`。
- 本文只保留“为什么奖励函数曾经要重构”与“今天默认为什么这样”的追溯说明。
- 当前不再作为活跃 reward 大改路线图。

## 2）冻结边界

- 不继续把旧 reward 长清单当现役主线。
- 不在训练主线稳定性不足时，优先靠大改 reward 解决所有问题。
- 若未来重开 reward 大改，必须先证明问题主要来自 reward，而不是输入层、训练编排或其他边界。

## 3）正式入口

- `README.md`
- `docs/architecture/PROJECT_CONTRACTS.md`
- `docs/architecture/RL_MAINLINE_GUIDE.md`

## 4）追溯说明

- 本文保留的价值，是提醒后续协作者：
  - RL 曾经会学成几乎全 HOLD；
  - 当前奖励口径是为真实交易与费后收益服务，不是继续无限调参的借口。
