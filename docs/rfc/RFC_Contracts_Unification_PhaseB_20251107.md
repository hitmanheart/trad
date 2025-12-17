# RFC: 方案B契约统一（Phase B）

摘要
- 以 share/contracts 为唯一契约源，统一 EvaluationConfig/EvaluationResult/TrainingResult/ModelInfo。
- 分阶段迁移、保持向后兼容；严禁脑裂；容器内执行与 CI 质量闸门为强制。

动机
- 多处重复定义与多版本契约导致 Any 扩散、类型不一致、跨模块接口不一致、维护成本高。

范围
- 模块：zcore/evaluation、zcore/training、strategies、indicators。
- 类型：EvaluationConfig、EvaluationResult、TrainingResult、ModelInfo。

契约规范
- 统一从 share/contracts 与 share/types 导入；禁止跨模块自定义副本。
- metrics 统一为 PerformanceMetrics；非数值类进入 metadata。

迁移计划（分阶段）
- Phase 1：统一 EvaluationResult 成功/失败路径输出（model_comparator），使用 contract_adapter。
- Phase 2：在训练入口层构造 TrainingResult（Pydantic BaseModel），补审计字段与时间。
- Phase 3：沉淀 ModelInfo 到 share/types 并替换重复定义，保留过渡 to_dict 兼容。

风险与缓解
- 风险：测试期望与业务语义不一致；类型严格模式误报。
- 缓解：先对齐契约边界与测试；严禁直接改生产逻辑以“迎合测试”。

回滚路径
- 逐文件回滚；仅类型与风格修复，不改变运行行为；保留只读映射。

CI 阈值与审计
- 质量闸门：ruff（E,F,B,I,UP），mypy --strict，pytest -q --cov --cov-branch。
- 覆盖率：总覆盖率 ≥85%，分支 ≥70%，变异击杀 ≥60%。
- 审计：产物落盘需含 trace_id；提交说明“四问”。

治理原则
- 单一可信源（SSOT），禁止脑裂；重命名/移动/删除走 RFC；分批推进（3 文件 → 8 文件）。

验收标准
- 统一契约路径、字段与类型；容器内检查通过；I/O 对齐矩阵完成并落盘。
