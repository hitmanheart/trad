# 工具脚本瘦身专题索引

## 文件职责

- 文件路径：`docs/tech_debt/tool_script_thinning.md`
- 文件名：`tool_script_thinning.md`
- 文件职责：记录厚工具脚本瘦身的当前状态、可继续下沉的低风险壳、必须冻结的业务边界和验证纪律。

## 结论小结

- 工具脚本承载过多业务逻辑的问题真实存在，但不能为了变薄改变训练、selector、registry、manifest/latest/history 或正式业务语义。
- 当前适合继续治理的是 report、progress、context、参数解析、只读路径解析等薄壳。
- 本专题只整理治理索引，不改 CLI、训练命令、selector 产物、模型产物或调度行为。

## SSOT 与历史入口

- 完整历史归档：`docs/tech_debt/archive/tech_debt_governance_full_2026_06_21.md`
- 主技术债入口：`docs/tech_debt_governance.md`
- 相关脚本：
  - `tools/run_stock_selector_quality_repair.py`
  - `tools/run_rl_manual_compat_training.py`
  - `tools/rl_manual_compat_runtime_helpers.py`
  - `tools/stock_selector_quality_repair_flow_helpers.py`

## 已完成状态

- `run_stock_selector_quality_repair.py` 已完成多批 report、路径、context、CLI kwargs、factor matrix 只读 helper 和 flow helper 下沉。
- `run_rl_manual_compat_training.py` 已完成多批 report、progress、screening、paired diagnostic、runtime hooks、schedule、command 组装等薄壳下沉。
- 旧入口多数保留为兼容转发，便于测试和 monkeypatch 面继续工作。
- 完整批次、验证命令、回滚说明见完整历史归档。

## 可继续治理的低风险对象

- CLI 参数解析与 kwargs 组装。
- stdout / report 文案组装。
- progress detail payload。
- 只读路径解析。
- 无状态 context / metadata 拆包。
- 单调用 wrapper，且能证明旧 monkeypatch/import surface 不变。

## 必须冻结的边界

- selector factor matrix rebuild / retrain / adopt。
- registry 写入。
- manifest/latest/history。
- 模型产物。
- RL training subprocess。
- reward / observation / action / 训练参数。
- 正式调度入口。
- 任何会改变训练结果、推荐状态、selector 产物或历史记录的逻辑。

## 业务不受影响边界

- 瘦身只能改变代码组织，不改变命令参数、默认值、返回码、写盘路径或产物字段。
- 下沉 helper 必须保持旧 CLI/API 入口可用。
- 若需要迁移 monkeypatch 面，必须同步测试并说明兼容方式。
- 不能为了减少脚本行数提前加载训练服务或 selector 服务。

## 后续建议

- 不再按“脚本还很长”机械拆。
- 只处理能被单元测试锁住的薄壳。
- 靠近训练/selector 产物写入的部分必须转为高风险任务单独评估。
