# 合约统一 I/O 对齐矩阵（方案B）

结论与范围：
- 统一契约源为 share/contracts（SSOT）。本矩阵覆盖 EvaluationConfig、EvaluationResult、TrainingResult、ModelInfo 以及受影响模块：zcore/evaluation、zcore/training、strategies、indicators。
- 分阶段迁移，保持向后兼容；严禁脑裂开发；容器内执行与 CI 质量闸门为强制要求。

一、EvaluationConfig（配置统一）
- 现状差异：
  - share/contracts/evaluation_contracts.py vs share/contracts/unified_evaluator_schema.py
  - 字段语义不一（字符串日期 vs datetime、统计参数定义不同）。
- 统一策略：
  - 对外统一使用 evaluation_contracts.EvaluationConfig。
  - 在入口层使用 to_contract_config 进行轻量映射与别名过渡，设定弃用时间表。
- 兼容性：
  - 保留旧字段只读映射；不改变运行行为。

二、EvaluationResult（评估结果统一）
- 目标契约：share/contracts/evaluation_contracts.EvaluationResult。
- 字段映射：
  - success: bool 保持不变。
  - metrics: 从 dict[str, float] 统一为 PerformanceMetrics（字段：accuracy、sharpe_ratio、max_drawdown、total_return、overall_fitness 等）。
  - portfolio_history/trade_history：结构化并按契约规范输出。
  - overall_fitness：从 PerformanceMetrics.overall_fitness 获取或置 0.0。
  - metadata/debug_info：透传并补默认值。
- 模块落点：zcore/evaluation/model_comparator.py 使用 contract_adapter.make_contract_result 统一成功/失败路径的 I/O 契约。

三、TrainingResult（训练结果统一）
- 目标契约：share/contracts/training_contracts.TrainingResult。
- 入口识别：
  - strategies/ai_traders/unified_training_engine.py
  - strategies/training_manager.py
  - indicators/training_utils_adapter.py
- 构造规范（Pydantic BaseModel）：
  - success/model/model_path/metrics/history/metadata/error_message/training_time/trace_id/completed_at 映射。
  - metrics 保留数值型，非数值进入 metadata。
  - 审计字段统一生成（trace_id、datetime.utcnow）。
- 约束：
  - 禁止为迎合测试修改生产逻辑；测试期望错误先改测试；业务语义不符走 RFC 与最小改动清单。

四、ModelInfo（模型信息统一）
- 新增类型：share/types/model_types.ModelInfo。
- 字段集：model_id、model_name、model_type、version、performance_metrics、hyperparameters、feature_names、is_trained、is_active、created_at、last_updated、trace_id。
- 替换范围：zcore/training 与 strategies/moe 改为导入新类型；保留过渡期 to_dict 字段对齐。

五、I/O 对齐矩阵（模块 × 契约）
- zcore/evaluation:
  - 输入：EvaluationConfig
  - 输出：EvaluationResult
  - 兼容：旧 dict[str, float] → PerformanceMetrics（只读映射）
- zcore/training:
  - 输入：训练配置（按模块自定义）
  - 输出：TrainingResult
  - 审计：trace_id、completed_at 统一生成
- strategies/*:
  - 输入：策略配置 + 统一契约
  - 输出：TrainingResult / EvaluationResult
  - 过渡：只读别名允许，设定弃用时间表
- indicators/*:
  - 输入：指标参数
  - 输出：TrainingResult（如适用）
  - 兼容：非数值指标进入 metadata

六、治理与验证
- 容器内检查：ruff、mypy、pytest（严格模式），确保 CI 绿线。
- import-linter：对跨模块契约导入路径建立规则，强制从 share/contracts 导入。
- 回滚路径：逐文件回滚，不改变运行行为；新增只读映射不影响旧逻辑。

七、阶段与里程碑
- 阶段一（评估统一）：完成 model_comparator 成功/失败路径统一与单文件验证。
- 阶段二（训练统一）：入口层构造 TrainingResult 契约对象并验证。
- 阶段三（ModelInfo 统一）：类型落库于 share/types 并替换重复定义。

附：文件与规则
- 全部文件 UTF-8（无 BOM）、LF 结尾。
- 禁止脚本全量修复；分批推进，连续 3 批无问题后扩大批量。
