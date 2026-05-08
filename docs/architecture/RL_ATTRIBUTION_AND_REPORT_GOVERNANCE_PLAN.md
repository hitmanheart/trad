# 文件路径：docs/architecture/RL_ATTRIBUTION_AND_REPORT_GOVERNANCE_PLAN.md
# 文件名：RL_ATTRIBUTION_AND_REPORT_GOVERNANCE_PLAN.md
# 文件职责：收口 RL 归因与报告治理的当前边界，只保留当前状态、冻结边界、正式入口与追溯说明。

# RL 归因与报告治理方案

## 1）当前状态

- 目标是给 RL 增加一份更短的只读归因摘要，减少在多份报告间来回找的成本。
- 本文已从施工方案收口为治理说明，不再承担活跃实施单职责。
- 当前正式入口仍是：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - 现有 `offline_eval / promotion_evidence / ICIR / review / context_hub` 读板链

## 2）冻结边界

- 不得把本文扩写成第二套评估中心。
- 不得重算正式收益结论来包装归因摘要。
- 不得让 `context_hub` 变成新的主分析器。
- 若未来要新增归因资产，必须先确认不会重复已有正式证据链。

## 3）正式入口

- 文档入口：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
- 运行态入口：
  - `runtime_data/rl_attribution_last.json`（如已落地）
  - 相关 review / context hub 只读资产
- 页面与目录入口：
  - `tools/readme-tools.md`
  - 现有只读页面

## 4）追溯说明

- 本文只回答“为什么需要归因摘要”和“归因摘要不能越过什么边界”。
- 需要更细实施细节时，应去看 runtime 读板与正式证据资产，而不是把本文继续写长。
