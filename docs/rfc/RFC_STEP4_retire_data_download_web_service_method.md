# RFC: Retire unused method in data_download_web_service (Step 4)

状态
- 提交：Draft（当前批次提交文档，不做删除动作）
- 适用范围：zservices/data/data_download_web_service.py 内未使用方法的退休与删除窗口管控

背景与目标
- 背景：存在与 UnifiedSymbolService 重叠功能的 web_service 内部方法，存在重复逻辑与潜在脑裂风险。
- 目标：收敛调用到统一服务（UnifiedSymbolService），完成契约与 I/O 对齐，进入安全删除窗口；全程保持向后兼容与回滚能力。

范围与对象
- 对象：data_download_web_service 中未使用或应收敛的方法（例如 `_get_symbols_for_data_type`）。
- 影响模块：zservices/data（web_service、unified_symbol_service）、zui/services/shared_resources（如存在调用）以及 tests（相关调用与断言）。

Anti-Split 调研与调用收敛
- 计划：
  - 全局检索调用点：确认所有直接/间接调用未使用方法的代码路径与测试路径。
  - 分类：生产路径 vs 测试路径；对生产路径优先替换为 UnifiedSymbolService。
  - DI 与路由：通过容器解析统一服务，避免直接实例化与循环依赖；禁止适配层长期存在。
- 约束：当前批次不执行命令，调研与替换在下一批次统一进行（一次性最小 CI 子集验证）。

契约与 I/O 对齐矩阵
- 输入契约：
  - DataType（股票/指数等）；可选配置 config（包含 symbol_cache 路径与 TTL 等）。
- 输出契约：
  - 统一返回结构：SymbolResult（symbols: list[str], symbol_type, total_count, source, cached）。
  - source 字段统一标注来源：StockPoolManager/UniverseResolver/Cache(memory)/Cache(fallback)/Default。
- 异常与降级：
  - 文件缓存 TTL 生效（默认 24h）；过期回退到内存或默认集合；不阻断主流程。
  - 英文提示一致性：日志提示使用英文，避免混合语言。

迁移路径（分阶段）
- 阶段 A（弃用标注）：
  - 在目标方法顶部加注释：Deprecated: Use UnifiedSymbolService directly.
  - 明确禁止新增依赖与调用，引导调用方迁移到统一服务。
- 阶段 B（调用替换与验证）：
  - 将生产路径调用统一替换为 UnifiedSymbolService（通过 DI 注入或统一入口）。
  - 更新测试：异常路径与降级路径断言对齐统一服务的行为；固定随机种子与容差断言一致。
  - 验证：一次性最小 CI 子集（compileall、ruff、mypy、pytest 安全子集）全部门槛为绿。
- 阶段 C（删除窗口）：
  - 全局确认无 import/调用残留；生成 ZIP 备份。
  - 经 RFC 通过后删除目标方法/文件；记录 trace_id 并保留回滚路径。

质量闸门与验收标准
- ruff check --select E,F,B,I,UP 通过（禁止 --unsafe-fixes）。
- mypy --strict 通过；禁止循环依赖与延迟导入。
- pytest -q 子集通过，覆盖率 ≥85%，分支 ≥70%，变异击杀 ≥60%（mutants 暂不阻断 fix-8 批次）。
- import-linter 契约检查通过；跨模块接口一致性无异常。

风险与回滚
- 风险：
  - 误删导致调用方断裂、循环依赖或脑裂实现。
  - 缓存与降级路径错误，影响生产稳定性。
- 回滚：
  - 保留 ZIP 备份与提交记录；必要时回滚变更并恢复方法/文件。
  - 审计：提交说明“四问”与 stage=rebalance_signals 的 before/after+参数+trace_id 记录。

变更说明“四问”
- 契约/字段变更？无（统一返回结构，不改契约，仅来源标注统一）。
- 新增测试覆盖？是（替换后补充正常/异常/边界三类断言，固定随机种子与容差断言）。
- 回滚路径与配置？是（备份 ZIP、提交可回滚、配置键移除回到默认；必要时 TTL 设为 0 禁用文件缓存）。
- 影响其他链路或审计字段？低（统一来源标注，审计按 stage=rebalance_signals 记录）。

时间线与负责人
- 时间线：
  - 本批次：提交 RFC 文档，标注弃用与迁移策略；不执行删除。
  - 下批次：统一执行一次性最小 CI 子集与迁移替换；验证通过后进入删除窗口。
- 负责人：由模块维护者与 CI 负责人共同签署；记录审批与 trace_id。

附录（配置与兼容）
- 已落地配置：
  - pytest.safe.ini：--ignore=mutants（最小 CI 子集不执行 mutants）。
  - CI：单元与覆盖率任务使用 pytest -c pytest.safe.ini。
- UnifiedSymbolService 配置透出：
  - 环境变量：SYMBOL_CACHE_PATH、SYMBOL_CACHE_TTL_HOURS（默认 24，最小 1）。
  - 代码配置：config["symbol_cache"] = {"path": "runtime_data/symbol_cache", "ttl_hours": 24}。
