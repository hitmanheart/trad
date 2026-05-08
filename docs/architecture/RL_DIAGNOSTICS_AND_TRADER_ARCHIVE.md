# 文件路径：docs/architecture/RL_DIAGNOSTICS_AND_TRADER_ARCHIVE.md
# 文件名：RL_DIAGNOSTICS_AND_TRADER_ARCHIVE.md
# 文件职责：统一归档 RL 诊断、云端归因、ICIR、trader 主脑切换与风格重构 backlog 的历史结论，作为这条线的唯一追溯入口。

# RL 诊断与 Trader 归档

## 结论小结

- 目标：把赚钱链条诊断、云端只读归因、ICIR、trader 主脑切到 RL incumbent、风格重构 backlog 统一收口成一个归档入口。
- 为什么要做：这些文档虽然都很短，但主题都围绕“RL 证据、诊断、主脑切换和风格边界”，分散存在会增加入口数。
- 做完如何判断有没有用：后续协作者只看本文，就能知道当前 RL 诊断与 trader 相关历史边界是什么，不必在多篇短归档里跳转。

## 1）当前正式范围

- `profit_path_diagnostics` 只读诊断边界
- 云端只读归因自动化边界
- ICIR 作为选股质量证据层的边界
- 4 个 trader 主脑切到 RL incumbent 的收口结论
- 风格重构 backlog 的长期边界

## 2）正式入口

- `README.md`
- `docs/architecture/PROJECT_CONTRACTS.md`
- `docs/architecture/RL_MAINLINE_GUIDE.md`
- 相关 runtime 只读证据与页面

## 3）固定边界

- 不把这条线再拆成多篇并行短归档。
- 不把只读诊断层重新写成第二套交易决策中心。
- 不把风格 backlog 误当成当前整包实施单。

## 4）吸收范围

- 本文已吸收并替代：
  - 赚钱链条诊断归档
  - 云端只读归因自动化归档
  - ICIR 选股质量归档
  - RL trader 主线归档
  - trader 风格重构 backlog

## 5）追溯说明

- 被吸收文档中的阶段流水、长背景和单项提醒，不再分别占入口。
