# Local Import 治理专题索引

## 文件职责

- 文件路径：`docs/tech_debt/local_import_governance.md`
- 文件名：`local_import_governance.md`
- 文件职责：记录 local import inventory 的当前治理口径、保留边界、已完成批次索引和后续停止条件。

## 结论小结

- `local import` 是函数或方法内部的 `import`。它不是天然问题，常用于 DI/bootstrap、可选重依赖、UI 懒加载和历史循环依赖隔离。
- 当前不建议继续机械清零。剩余项大多靠近交易、训练、调度、风控、UI 懒加载或重依赖边界，继续治理必须按领域测试单独复核。
- 本专题只整理治理事实和索引，不改变任何业务代码、导入路径、运行入口、数据、schema、模型产物或调度行为。

## SSOT 与验证入口

- 盘点工具：`tools/checks/local_import_inventory.py --summary-only`
- 完整历史归档：`docs/tech_debt/archive/tech_debt_governance_full_2026_06_21.md`
- 主技术债入口：`docs/tech_debt_governance.md`
- 推荐验证：
  - `docker compose exec -T app sh -lc "cd /app && python tools/checks/local_import_inventory.py --summary-only"`
  - 针对实际触碰文件运行 `ruff check` 与相关 pytest。

## 当前治理口径

- 允许保留：
  - bootstrap / DI composition 里的运行时装配 import；
  - pandas / sklearn / torch / lightgbm 等 optional 或 heavy dependency；
  - UI 页面工厂和 shared resources 的懒加载边界；
  - 交易、训练、调度、资金、订单、仓位、风控主链附近的领域边界；
  - 为避免循环依赖而暂时保留、且已有领域测试覆盖的历史边界。
- 优先治理：
  - UI / readout / tools 中低风险、无状态、无写盘语义的普通业务 local import；
  - 标准库重复 local import；
  - 已证明顶层化不会提前加载重依赖、不会改变 fallback 语义的 import。
- 禁止治理：
  - 为了降数量而移动交易主链、训练、调度、资金、订单、仓位、risk hard limits 相关 import；
  - 为了通过静态检查改变 fallback、可选依赖、懒加载或 monkeypatch 语义；
  - 未复核消费者和测试就批量顶层化。

## 已完成状态

- 已新增 `local_import_inventory.py` 作为只读盘点工具。
- 已完成多批 UI / tools / readout 低风险 local import 顶层化。
- 已补多处 AST 防回流测试，避免已治理文件重新引入低价值 local import。
- 2026-06-21 追加低风险批次：仅顶层化标准库 local import，不改业务 import、fallback、参数、返回值、写盘路径或调度入口；覆盖 `tools/rl_training_schedule_audit_helpers.py`、`zservices/preflight/paper_trading_feedback_service.py`、`zservices/visualization/visualization_service.py`、`zservices/data/gap_analysis/mixins/detection_mixin.py`、`zservices/data/data_operation_service_orchestration_mixin.py`、`zservices/data/unified_data_status_service.py`。`tools/rl_evaluation_p1_facts.py` 因相关单测暴露 plan window 语义风险，本批已回退，不纳入本轮治理。
- 完整批次、文件清单、验证命令与回滚说明见完整历史归档。

## 剩余项读法

- 剩余数量不是“都要治理”的待办列表。
- 剩余项应先分类：
  - 必须保留运行边界；
  - 可选/重依赖边界；
  - 普通业务 local import；
  - legacy / circular debt；
  - UI 懒加载工厂；
  - 需要领域测试确认的高风险边界。
- 只有普通业务 local import 且能证明顶层化不改变语义时，才进入低风险治理。

## 业务不受影响边界

- 本专题文件只是文档索引，不会影响业务运行。
- 后续若继续治理 local import，每批必须证明：
  - 不改函数参数和返回值；
  - 不改写盘路径；
  - 不改 schema、latest/history/manifest；
  - 不改正式调度入口；
  - 不改交易、训练、资金、订单、仓位语义；
  - fallback 和可选依赖不可用时的行为保持一致。

## 后续建议

- 下一批 local import 不应按数量推进，应按“低风险 UI/tools 单点”推进。
- 交易、训练、调度、风控相关 local import 先冻结，除非有明确业务故障或领域测试覆盖。
