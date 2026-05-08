<!--
文件路径：docs/architecture/PROFIT_PATH_DIAGNOSTICS_ARCHIVE.md
文件名：PROFIT_PATH_DIAGNOSTICS_ARCHIVE.md
文件职责：归档赚钱链条诊断主线的收口结论，只保留当前定位、冻结边界、正式入口与追溯说明，避免再次长出第二套评估中心。
-->

# 赚钱链条诊断归档

## 1）当前状态

- `profit_path_diagnostics` 已是正式只读诊断能力，不再是施工中方案。
- 当前主目标不是重建第二套收益结论，而是稳定回答：
  - `team` 是否真增益；
  - 哪一层在吃利润；
  - seat / sizing / execution 是否挤压 trader 赚钱空间。
- 当前正式入口以 `README.md` 点名路径和 runtime 只读资产为准。

## 2）冻结边界

- 本能力是只读诊断层，不得冒充正式交易裁决层。
- 不得用本文重新定义另一套离线评估、另一套 promotion 结论或另一套收益真相。
- 不得在归档文档里继续堆运行流水、单次窗口数字和阶段待办。
- 若未来要扩大范围，必须先证明：
  - 不会重算第二套正式收益；
  - 不会覆盖现有 `offline_eval / promotion_evidence / context_hub` 口径。

## 3）正式入口

- 文档入口：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
- 运行态入口：
  - `runtime_data/profit_path_diagnostics_last.json`
  - 相关 scene latest
- 工具 / 页面入口：
  - `tools/diagnostics/build_profit_path_diagnostics.py`
  - Web 只读诊断页面

## 4）追溯说明

- 本文只保留“为什么需要赚钱链条诊断”与“当前已经收口到哪”的追溯说明。
- 如果只是想知道今天该看什么，不应先读本文，应先读：
  - `README.md`
  - 当前 runtime 读板
  - `PROJECT_CONTRACTS.md`
