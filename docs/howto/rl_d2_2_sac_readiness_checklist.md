<!--
文件路径：docs/howto/rl_d2_2_sac_readiness_checklist.md
文件名：rl_d2_2_sac_readiness_checklist.md
文件职责：把历史 `my/fix-rl-2.md` 中 D2-2 / SAC 的后续准备动作收成防遗忘清单
-->

# D2-2 / SAC 防遗忘清单

## 目标

- 我们想做什么：把 `SAC` 这条后续路线收成一份很短、可执行的清单，避免后面忙着优化 PPO 连续动作时忘掉。
- 为什么做：如果以后真的要提升连续动作下的赚钱能力，`SAC` 可能是有业务价值的候选算法；但如果现在不把落地边界写清楚，很容易一忙就忘，或者到时一上来就变量太多，结果看不懂。
- 做完如何判断有没有用：后面要开 `SAC` 时，只要对着这份清单做，就知道先测谁、固定什么、看哪些指标。

## 当前定位

- 当前状态：`🟥 待开始`
- 当前边界：不是今天主线，不和今晚 `stable / explorer` 纯算法对照混做
- 当前推荐 trader：
  - 首选：`opportunistic`
  - 备选：`explorer`

## 为什么不是现在就做

- 现在主线还是 `D2-action`：先回答连续动作 PPO 主链还有没有可挖空间
- 如果现在直接上 `SAC`，会把下面几件事混在一起：
  - 算法变化
  - 动作空间变化
  - reward 变化
  - schedule 变化
- 人话：最后即使结果变好了，也不容易知道到底是哪一刀真的帮我们更赚钱

## 最小落地前提

- 保持 `canonical runtime` 不变
- 保持正式读板链不变：
  - `offline_eval`
  - `execution_diagnostics`
  - `promotion_evidence/phase25`
- 先补最小留痕，不改主业务语义：
  - `algo_family`
  - `algo_version`
  - `algo_cfg_effective`

## 推荐实施顺序

- 第 1 步：只选 `1` 个 trader，不 4 个一起铺
- 第 2 步：优先 `opportunistic` 做 `PPO vs SAC`
- 第 3 步：动作空间、reward、窗口、正式读板都保持不变
- 第 4 步：只回答“`SAC` 有没有比 PPO 更值钱”，不回答“长期最终算法已定型”

## 验收口径

- 只认：
  - `offline_eval`
  - `execution_diagnostics`
  - `promotion_evidence/phase25`
- 重点看：
  - 扣费后收益
  - 最大回撤
  - 胜率
  - `profit_factor`
  - 手续费 / 换手是否失控

## 禁止事项

- 禁止同时改 reward
- 禁止同时改 observation
- 禁止同时改动作空间
- 禁止 4 个 trader 一起上 `SAC`
- 禁止另起第二套结论报告
