# 文件路径：docs/architecture/CLOUD_REVIEW_AUTOMATION_ARCHIVE.md
# 文件名：CLOUD_REVIEW_AUTOMATION_ARCHIVE.md
# 文件职责：归档云端只读归因自动化的阶段结论，只保留当前能力边界、正式入口与冻结说明，避免历史实施细节继续扩张。

# 云端只读归因自动化归档

## 1）当前状态

- `P3-Lite Auto` 已形成正式只读自动闭环。
- 当前定位是：
  - 自动整理正式只读事实；
  - 自动提交云端只读归因；
  - 自动接收结构化结果；
  - 自动落盘到固定位置供后续复用。
- 本文已归档，不再作为活跃实施单。

## 2）冻结边界

- 当前只允许“只读归因自动化”这条能力继续存在。
- 以下内容仍冻结，不得从本文直接推导为可上线能力：
  - 多 provider fallback；
  - 多模型 A/B；
  - 借云端归因自动改变正式交易行为。
- 不得把本文扩写成新的综合评审中心或新的策略决策入口。

## 3）正式入口

- 当前正式入口：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `runtime_data/review/cloud_review_last.json`
  - 相关 review / context hub 只读资产
- 本能力只服务归因、复盘与后续 AI 接手，不服务自动下单或自动切换正式配置。

## 4）追溯说明

- 本文只保留“云端只读归因为什么存在、今天允许做到哪一步”的追溯说明。
- 若只是想看当前结论，应优先看 runtime 读板与正式 review 资产，不应先读历史实施细节。
