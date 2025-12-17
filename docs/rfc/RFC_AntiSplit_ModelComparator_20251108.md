# RFC: Anti-Split 合并重复 ModelComparator（高优先级）

摘要
- 统一 ModelComparator 的唯一实现到 zcore/evaluation/model_comparator.py（SSOT）。
- 分阶段迁移并保持向后兼容；严禁脑裂开发与重复逻辑继续扩散。

背景与问题
- 重复位置：
  - zcore/evaluation/model_comparator.py（契约化实现，已统一成功/失败路径输出 EvaluationResult）
  - zcore/algorithms/evaluation/model_comparator.py（动态 Any 实现，返回 dict[str, Any]，存在契约不一致与维护风险）
- 风险：
  - 跨模块接口不一致（Evaluator I/O 契约与返回类型不统一）。
  - 维护成本与测试复杂度提升（两处代码需同步修改，易脑裂）。
  - 类型治理阻力（Any 扩散、mypy 严格模式难以通过）。

目标与范围
- 目标：以 zcore/evaluation/model_comparator.py 为单一可信源（SSOT），统一调用方导入与 I/O 契约。
- 范围：ModelComparator 类、compare_models / rank_models / get_evaluation_summary / get_detailed_comparison 方法；evaluator_func 回传契约统一为 EvaluationResult。

契约与 I/O 对齐矩阵（调用方 × 实现方）
- 输入：
  - models: list[tuple[str, Any]] | list[Any]（保持向后兼容）
  - test_data: Any（保持向后兼容）
  - config: EvaluationConfig（统一契约）
  - evaluator_func: Callable[[Any, Any, EvaluationConfig], EvaluationResult]（统一契约）
- 输出：
  - dict[str, EvaluationResult]（成功/失败路径统一，失败时由 make_contract_result 构造，metrics 为 PerformanceMetrics 空对象，error_message 透传）

迁移方案（分阶段）
1) Phase A（适配过渡，1-2天）
   - 在 zcore/algorithms/evaluation/model_comparator.py 增加轻量转发层：从 zcore.evaluation.model_comparator 导入并透传（保持旧导入路径可用）。
   - 所有新代码禁止导入 algorithms 版本（CI import-linter 强约束）。
   - 变更不影响外部调用方行为；仅统一返回类型契约。
2) Phase B（调用方收敛，1-2天）
   - 代码搜索并逐步改造所有调用方统一导入 zcore.evaluation.model_comparator。
   - 生成 I/O 契约校验用例（tests/contracts），覆盖正常/异常/边界三类断言，固定随机种子与容差断言。
3) Phase C（退休冗余，经批准后执行）
   - 删除 algorithms 版本文件（需通过RFC与审批后执行）；提交前产物落盘含 trace_id；保留变更日志与回滚路径。

风险与缓解
- 向后兼容风险：转发层保持旧导入路径可用；失败结果统一不会改变调用方行为（错误提示字符串统一英文）。
- 测试与类型风险：在 CI 中强制 ruff/mypy/pytest；通过契约适配器统一结果类型，消除 Any 扩散与 union-attr。

回滚路径
- 每阶段变更均可逐文件回滚；不改变外部行为的前提下优先回滚转发层。
- 如发现调用方因期望错误导致失败，先回到 Anti-Split 调研与契约对齐，不直接改生产逻辑。

CI 阻断与验收标准
- 阻断条件：任一质量闸门失败（ruff、mypy --strict、pytest 覆盖率 ≥85%、分支 ≥70%、变异 ≥60%）。
- 验收：
  - 统一导入路径：所有调用方仅引用 zcore/evaluation/model_comparator。
  - I/O 契约对齐矩阵落盘并通过 tests/contracts 覆盖。
  - 产物落库/落盘含 trace_id；提交说明“四问”完整。

实施清单（容器内执行）
- 分支前检查：
  - docker compose exec app sh -lc "ruff check --select E,F,B,I,UP zcore/evaluation/model_comparator.py"
  - docker compose exec app sh -lc "mypy --strict zcore/evaluation/model_comparator.py"
- 适配过渡层上线后：
  - docker compose exec app sh -lc "ruff check --select E,F,B,I,UP zcore/algorithms/evaluation/model_comparator.py"
  - docker compose exec app sh -lc "mypy --strict zcore/algorithms/evaluation/model_comparator.py"
- 合并前总验收：
  - docker compose exec app sh -lc "pytest -q --cov=. --cov-branch"

审计与追踪
- trace_id: RFC_MS_20251108_01
- stage=rebalance_signals，记录 before/after + 参数 + trace_id；保留 I/O 矩阵与契约字段变更说明。

批准后行动项
- 创建轻量转发层（Phase A）；标注“迁移过渡期适配器，非长期方案”。
- 扫描并统一调用路径（Phase B）；生成并完善契约测试用例。
- 退休冗余文件（Phase C），提交 RFC 删除批准后执行。
