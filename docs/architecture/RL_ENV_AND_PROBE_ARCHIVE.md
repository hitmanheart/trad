# 文件路径：docs/architecture/RL_ENV_AND_PROBE_ARCHIVE.md
# 文件名：RL_ENV_AND_PROBE_ARCHIVE.md
# 文件职责：统一归档 RL 环境输入、泛化诊断与 probe 路线的最终结论，作为这条历史线的唯一追溯入口。

# RL 环境与 Probe 归档

## 结论小结

- 目标：把 RL 环境输入、`same_pool/new_pool` 泛化诊断、`market12/market4_probe` 等历史路线收口成一个归档入口。
- 为什么要做：环境输入和 probe 路线若分散在多篇文档里，最容易把已冻结路线误当成当前正式主线，影响训练和选股判断。
- 做完如何判断有没有用：后续协作者只看本文，就能知道`当前正式环境输入是什么、哪些 probe 已冻结、为什么冻结、何时才值得重开`。

## 1）当前正式范围

- RL 正式环境输入边界
- `same_pool / new_pool` 泛化诊断结论
- `market12 / market4_probe` 冻结结论

## 2）正式入口

- `README.md`
- `docs/architecture/PROJECT_CONTRACTS.md`
- `docs/architecture/RL_MAINLINE_GUIDE.md`
- `docs/architecture/MODEL_VERSION_REGISTRY.md`

## 3）固定边界

- 不把已冻结的 probe 路线重新包装成当前正式 observation 候选。
- 不再围绕同一批环境输入历史问题继续拆第二套归档。
- 若未来要重开，必须基于新的 compare 证据与新的正式问题。

## 4）吸收范围

- 本文已吸收并替代：
  - RL 泛化与环境输入归档
  - market probe 冻结归档
  - market / sector env 主线归档

## 5）追溯说明

- 被吸收文档中的单次 probe 背景、阶段性版本说明和长解释，不再分别保留为追溯入口。
