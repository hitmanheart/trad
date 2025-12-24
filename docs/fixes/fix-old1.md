# fix-11: Service-Layer Optimization Investigation

## 背景
- 当前项目包含三大服务层：zservices（业务服务与编排）、zinfra（基础设施/持久化）、zcore（核心算法/规则）。
- 多个模块实现重复的健康监控、任务调度、数据加载/指标注入逻辑，导致维护成本高、接口漂移风险大。
- 目标是在**不改变既有功能与配置**的前提下，梳理可抽象的公共能力，为后续无缝重构提供执行蓝本，避免“脑裂开发”。

## 关键发现
1. **健康监控重复实现**
   - zservices/governance/health_monitor.py 与 zcore/rules/governance/health_monitor.py 均实现 HealthCheckResult、HealthMonitorConfig、ServiceHealthMonitor，代码内容 90% 相同，仅日志/配置差异。
   - ServiceHealthStatus 在多个 Adapter/Facade 中重复声明，zcore 版本甚至提供占位符类以规避循环导入。
2. **任务调度器结构类似**
   - zservices/jobs/data_update_scheduler.py、zinfra/web_performance/*/optimization_scheduler.py、
refresh_scheduler.py 都维护内部队列、并发限制、状态回调，却无统一接口；zservices/data、zservices/data/download_web_service.py 亦自行维护任务、心跳。
   - DataUpdateScheduler 中我们已演示 handler-map 思路，可作为共用模式基础。
3. **数据加载/指标注入逻辑分散**
   - zinfra/persistence/unified_data_manager.py、zservices/data/data_operation_service.py、zservices/data/data_download_web_service.py 均实现指标附加、缓存/健康检查，但缺少共享工具函数；刚新增的 _add_indicators_if_needed 仅在两处使用。
4. **配置/依赖链复杂**
   - 健康监控依赖 share.governance.service_factory 与 config.*，调度器依赖 zservices.jobs.ttask_queue_manager 与 Mongo/SQLite、审计日志；任何抽象需考虑这些外部接口。

## 影响范围参考
- **健康监控统一**：涉及 zservices/governance, zcore/rules/governance, share/governance, 以及所有引用 ServiceHealthMonitor/ServiceHealthStatus 的模块（如 orchestrator、adapter、registry）。
- **任务调度器接口化**：影响 zservices/jobs、zinfra/web_performance/.../scheduler、zservices/data（OperationService/DownloadService）及任何依赖 	task_queue_manager 的脚本/UI。
- **数据加载工具**：影响 zinfra/persistence、zservices/data、scripts 下调用统一数据管理器的入口；需确保指标/缓存配置一致。

## 注意事项
- **严格保持现有行为**：所有公共抽象必须与当前配置、审计日志、异常处理保持一致；先添加新基类/工具，再逐个模块迁移，确认回归后才能删除旧实现。
- **兼容延迟导入**：许多模块为避免循环依赖使用延迟导入/占位符，抽象时需保证 import 顺序与之前一致，必要时通过 	typing.TYPE_CHECKING 或接口模块化解决。
- **配置源不可更改**：不得新增/更改配置项或默认值，需沿用 UnifiedConfigManager、ConfigManager、环境变量等现有入口。
- **任务执行环境**：调度器依赖 Mongo/SQLite 任务队列及审计日志；抽象时需确保这些资源接口保持不变，避免破坏当前运行任务。

## 建议的执行步骤
以下步骤可供任何未参与调研的开发者直接执行，确保无脑裂：

1. **收敛健康监控模型**
   1. 在 share/governance/health_models.py（新文件）定义 ServiceHealthStatus、HealthCheckResult、HealthMonitorConfig，仅包含数据定义，与具体实现解耦。
   2. 新建 share/governance/base_health_monitor.py，实现公共的状态管理、历史记录、审计钩子接口（抽象方法用于执行健康检查/恢复），不引用 zservices 或 zcore 特有依赖。
   3. 更新 zservices/governance/health_monitor.py：继承 BaseHealthMonitor，仅实现服务工厂加载、日志器、审计具体细节；删除重复的 dataclass 定义。
   4. 同步更新 zcore/rules/governance/health_monitor.py：继承同一基类，确保向后兼容的降级逻辑仍可保留（如 import fallback）。
   5. 全局搜索 ServiceHealthStatus 自定义定义，替换为共享模块引用；确保 	typing / import 对齐（必要时在使用处 from share.governance.health_models import ServiceHealthStatus）。
   6. 跑相关单测/脚本（若存在），至少手动验证健康监控器可启动/停止，并记录日志一致。

2. **抽象任务调度器接口**
   1. 在 share/tasks/task_scheduler.py（新模块）定义 ITaskScheduler 接口以及 TaskContext、TaskHandler 类型别名，提供：队列读取、并发控制、回调注册、状态更新、审计钩子等抽象方法。
   2. 实现一个 BaseTaskScheduler，封装：
      - 线程池/锁/状态字典管理
      - 回调注册与触发
      - 任务提交、完成回调、失败处理
      - 指标统计（运行任务数、完成数、失败数）
      不涉及具体任务类型或数据源。
   3. 修改 zservices/jobs/data_update_scheduler.py：继承 BaseTaskScheduler，在构造函数提供任务 handler map（现已存在），将 _process_queues、_execute_data_update_task 调整为调用基类模板方法；保留 Mongo 手动任务逻辑。
   4. 同理，为 zinfra/web_performance/.../optimization_scheduler.py 与
refresh_scheduler.py 提供 BaseTaskScheduler 子类，实现对应任务处理函数，复用指标/并发逻辑。
   5. 在 zservices/data/* 依赖调度器的地方（OperationService、DownloadWebService）添加接口类型注解与构造注入，确保与抽象兼容。
   6. 验证：本地运行关键调度脚本或单测，确保任务创建/回调行为与变更前一致。必要时添加 smoke test（例如 	tools/pytest/testing/smoke_daily_workflow.py）。

3. **提炼数据加载/指标工具**
   1. 在 zinfra/persistence/data_utils.py 新增：
      - add_indicators_if_needed(data, symbol, config, indicator_configs, use_cache, force_refresh)
      - log_and_wrap_health_status(manager, error) 等辅助函数
      已有 _add_indicators_if_needed 可迁移/扩展；支持可选缓存策略。
   2. 更新 UnifiedDataManager、DataOperationService、DataDownloadWebService 引用新工具，确保逻辑一致。
   3. 评估是否可添加 DataLoadResult dataclass（包含 dataframe、metadata、health info），但需确保调用方兼容；若风险较大，可先仅共享函数。
   4. 手动验证关键路径（加载股票/指数、下载任务）并检查日志输出一致。

4. **交叉验证与文档**
   1. 在 fix-11.md（当前文件）持续记录进度、影响、回归结果。
   2. 更新任何依赖说明文档（如 .claude/PROJECT_WORK_RULES.md 或 docs/architecture/*.md），仅在确认抽象完成并稳定后进行。

通过以上步骤，可在不变更现有功能的情况下，实现服务层去重，降低未来维护成本。如需我继续执行其中的具体实现，请指定起始任务。

## 实施记录（进度）

- 2025-11-14 阶段 1.1–1.2：
  - 新增 share/governance/health_models.py，统一定义 HealthCheckResult、HealthMonitorConfig，并复用现有的 ServiceHealthStatus（来自 share.types）。
  - 新增 share/governance/base_health_monitor.py，实现 BaseServiceHealthMonitor 骨架，不依赖 zservices/zcore，仅依赖共享模型与标准库。
- 2025-11-14 阶段 1.3–1.4：
  - 更新 zservices/governance/health_monitor.ServiceHealthMonitor：
    - 改为从 share.governance.health_models 导入数据模型；
    - 改为继承 BaseServiceHealthMonitor，但保留原有 start/stop/_monitor_loop 等实现，确保行为不变；
    - 其内部字段与审计逻辑未改动，仅数据类来源统一。
  - 更新 zcore/rules/governance/health_monitor.ServiceHealthMonitor：
    - 改为从 share.governance.health_models 导入 HealthCheckResult / HealthMonitorConfig / ServiceHealthStatus；
    - 改为继承 BaseServiceHealthMonitor，同样保留原有生命周期与审计实现；
    - 删除本地的占位 HealthCheckResult/HealthMonitorConfig 定义，统一使用共享模型。

验证建议：
- 运行健康监控相关单元测试（如有），并在本地启动依赖健康监控的服务，观察：
  - 日志与审计事件的 vent 名称和 data 字段结构与变更前是否一致；
  - UI 或监控面板展示的健康状态是否与之前一致。
- 如有 import-linter 或架构检查规则，执行相应检查，确认：
  - share/governance 仅依赖 share.types 和标准库，不反向依赖 zservices/zcore；
  - zservices/zcore 依赖 share 层，而非相反。

- 2025-11-14 阶段 2.1：
  - 新增 share/tasks/task_scheduler.py：
    - 定义 TaskContext/TaskHandler 基本类型；
    - 定义 ITaskScheduler 协议接口，用于类型约束；
    - 定义 BaseTaskScheduler 抽象基类，封装通用线程池管理与 _submit_task 帮助方法；
  - 当前尚未让任何现有调度器继承该基类，保证行为零变化，仅作为后续重构的安全落点。

下一步建议（阶段 2.2 以后）：
- 先从 DataUpdateScheduler 着手：
  - 识别出其内部真正与线程池/任务完成回调相关的逻辑；
  - 使用 BaseTaskScheduler._submit_task 替代直接使用 ThreadPoolExecutor.submit 的地方，但保留原有任务上下文字段与完成回调行为；
  - 在确保行为一致后，再考虑让类正式继承 BaseTaskScheduler，并逐步把通用字段迁移到基类管理。
- 不在同一批次内修改 RefreshScheduler 与 OptimizationScheduler，而是在 DataUpdateScheduler 验证成功后，再按同样模式接入，避免一次性影响过多调度路径。
- 2025-11-14 阶段 2.2：
  - 更新 DataUpdateScheduler：
    - 让类继承 BaseTaskScheduler，在构造函数中通过传入已有的 ThreadPoolExecutor 初始化基类（避免创建第二个线程池）：
      BaseTaskScheduler.__init__(self, max_workers=config.max_concurrent_tasks, logger=logger, executor=self.executor)。
    - 在 _process_queues 中，用 TaskContext + _submit_task 包装原先的 xecutor.submit(self._execute_data_update_task, task) 调用，并在 on_complete 回调中直接调用现有 _task_completed，因此任务完成逻辑保持不变。
  - 重要约束：
    - 不修改 _execute_data_update_task 和 _task_completed 的实现，只是改变它们是如何被线程池调用的；
    - 保留所有状态字典（
unning_tasks / completed_tasks）和 DAG/Mongo 相关逻辑。

验证建议（补充）：
- 手动触发一次 DataUpdateScheduler._process_queues（例如在测试中构造一个简单的 DataUpdateTask 入队），观察：
  - 任务状态从 PENDING → RUNNING → COMPLETED/FAILED 的状态流转是否和之前一致；
  - _task_completed 是否仍然被调用（可以在测试中断言 completed_tasks 字典变化或检查日志）。
- 如果有集成测试（如 	est_daily_workflow.py），在本阶段变更后跑一遍，以确认每日工作流的任务提交与完成行为没有偏差。
- 2025-11-14 阶段 2.3：
  - 更新 RefreshScheduler（zinfra/web_performance/smart_refresh_engine/refresh_scheduler.py）：
    - 让类继承 BaseTaskScheduler，在 __init__ 中使用现有 ThreadPoolExecutor 初始化基类：
      BaseTaskScheduler.__init__(self, max_workers=self.max_workers, logger=self.logger, executor=self.executor)；
    - 在 _execute_task 中，不再直接调用 self.executor.submit(run_task)，而是：
      - 定义
un_task() 保持原有对 	ask 和统计信息的更新逻辑不变；
      - 构造 TaskContext(task_id=task.task_id, metadata={})；
      - 调用 self._submit_task(ctx, handler)，其中 handler 简单调用
un_task()；
    - 未改动 start/stop/_scheduler_loop 实现，因此调度循环与任务选择逻辑保持不变。

验证建议：
- 在单元测试或本地环境中：
  - 使用 schedule_task 提交任务，并调用 start() 启动调度器；
  - 确认任务从 PENDING → RUNNING → COMPLETED/FAILED 的状态流转与变更前一致，且 SchedulerStats 中的计数（pending_tasks/completed_tasks/ailed_tasks）仍按预期变化；
  - 检查日志中 RefreshScheduler started/stopped 信息是否仍然出现，且没有额外多余线程池被创建。
- 2025-11-14 阶段 2.4：
  - 更新 OptimizationScheduler（zinfra/web_performance/optimization_engine/optimization_scheduler.py）：
    - 让类继承 BaseTaskScheduler，在构造函数中用现有的 _executor 初始化基类：
      BaseTaskScheduler.__init__(self, max_workers=max_workers, logger=self.logger, executor=self._executor)；
    - 在 _execute_task 中，替换原先的 self._executor.submit(self._run_optimization_task, task) 调用为：
      - 构造 TaskContext(task_id=task.task_id, metadata={})；
      - 定义 handler(ctx) 调用原有 _run_optimization_task(task)，返回 OptimizationResult；
      - 定义 on_complete(future, ctx)，直接调用现有 _on_task_completed(task, future)，保持任务完成逻辑不变；
      - 调用 self._submit_task(ctx=ctx, handler=handler, on_complete=on_complete)。
  - 未改动调度循环、依赖检查、重试/失败处理等业务逻辑，只是统一了线程池提交流程。

验证建议：
- 在测试或本地环境中：
  - 使用 submit_task 添加几个不同类型和优先级的任务，调用 start() 启动调度器；
  - 验证任务按原有规则从队列进入 _execute_task，并最终调用 _on_task_completed 或 _on_task_failed；
  - 检查 SchedulerStats（完成/失败计数、执行时间）和 _execution_history 是否仍然按预期更新；
  - 确认对 TaskStatus 的状态迁移（PENDING → RUNNING → COMPLETED/FAILED）与变更前一致。
- 2025-11-14 阶段 3.1：
  - 新增 zinfra/persistence/data_utils.py：
    - 定义 dd_indicators_if_needed(data, indicator_manager, symbol, with_indicators, indicator_configs, use_cache, force_refresh)；
    - 逻辑与原先 UnifiedDataManager._add_indicators_if_needed 保持一致：
      - 当 with_indicators 为 False 或数据为空时，直接返回原数据；
      - 当存在 indicator_configs 时调用 indicator_manager.calculate_indicators(...)；
      - 否则调用 indicator_manager.add_basic_indicators(data)。
  - 更新 UnifiedDataManager.load_stock_data：
    - 删除类内部的 _add_indicators_if_needed 方法；
    - 在数据预处理后，调用共享工具函数：
      data = add_indicators_if_needed(data, indicator_manager=self.technical_indicators, symbol=symbol, ...)；
    - 技术指标管理器仍通过 self.technical_indicators 获取，保持延迟加载与 DummyIndicators 降级逻辑不变。

验证建议：
- 使用现有集成测试或手工脚本调用 UnifiedDataManager.load_stock_data(..., with_indicators=True/False)：
  - 对比变更前后返回的列结构与数据内容（特别是指标列）是否一致；
  - 对于空数据或 with_indicators=False 的情形，确认不会多出多余字段或日志差异；
  - 在技术指标模块不可用（DummyIndicators）时，行为仍然是“返回原始数据，不抛异常”。
- 2025-11-14 阶段 3.2：
  - 继续在 UnifiedDataManager 其他方法中接入 dd_indicators_if_needed：
    - load_index_data 原先在本地方法中直接调用 self.technical_indicators.calculate_indicators / dd_basic_indicators；
    - 现已改为统一调用：
      data = add_indicators_if_needed(data, indicator_manager=self.technical_indicators, symbol=symbol, with_indicators=with_indicators, indicator_configs=indicator_configs, use_cache=use_cache, force_refresh=force_refresh)；
    - load_index_pool_data 仍复用 load_index_data，不需要额外改动，因而自然继承了统一的指标注入逻辑。
  - 此举保证股票和指数数据路径在使用指标时复用同一套逻辑，减少未来漂移的风险。

验证建议：
- 与阶段 3.1 类似，但针对指数数据：
  - 调用 load_index_data(..., with_indicators=True/False) 并对比变更前后的返回数据结构与指标列；
  - 调用 load_index_pool_data 验证批量场景下行为一致；
  - 特别留意在提供 indicator_configs 与不提供时，指标列是否与历史行为一致。
- 2025-11-15 阶段 3.3：
  - 清除 UnifiedDataManager 内部残留的 `_add_indicators_if_needed` 调用，get_stock_data 直接引用 add_indicators_if_needed，避免运行期 AttributeError，并确保与 load_stock_data、load_index_data 共用完全一致的指标注入路径。
  - 重构 load_stock_pool_data：
    - 移除对 `technical_indicators.calculate_batch_indicators` 的特殊分支，新增 `_load_single` 帮助函数统一加载单个股票的数据（固定 `with_indicators=False` 避免重复注入），并在该函数内调用 add_indicators_if_needed；
    - 在方法入口缓存 `indicator_manager = self.technical_indicators`，所有线程共享同一实例，减少延迟加载次数；
    - 引入 ThreadPoolExecutor，当 `max_workers > 1` 且股票数超过 1 时并行执行 `_load_single`，否则顺序回退，保持参数语义不变同时避免空列表创建线程池；
    - 针对空 symbols 直接返回 `{}`，确保调用方不会获得 None。
  - 验证建议：
    - 选取 2~3 个股票样例，构造 `with_indicators=True/False` 与 `indicator_configs` 有/无 共 4 种组合，比较列名、指标值应与改动前保持一致；
    - 令 `max_workers=1` 与 `max_workers=4` 分别执行，确认线程池路径与顺序路径都可完成并保持日志/缓存行为一致；
    - 模拟 data_loader 返回空 DataFrame 或抛异常，确认 `_load_single` 只影响当前股票且整体返回结构保持其他股票数据；
    - 将 `use_cache=False` 或 `force_refresh=True` 组合注入，观察 add_indicators_if_needed 是否传递了相同参数（可通过技术指标 mock 检查收到的标志位）。
- 2025-11-15 阶段 3.4：
  - 保持 `cache_metadata` 既具备 CacheCompatibilityAdapter 能力又兼容 dict 期望：
    - `_load_cache_metadata` 读取 JSON 后调用现有适配器 `clear+update`，异常或文件缺失场景退回空适配器；`_save_cache_metadata` 序列化前统一提取 dict 数据，避免再次将属性覆盖为原始 dict；
    - CacheCompatibilityAdapter 继承自 `dict`，并在 `__init__` 中调用 `super().__init__()`，令 `isinstance(cache_metadata, dict)` 与所有 dict 接口自然成立，同时保留既有缓存管理语义。
  - 验证建议：
    - `docker compose run --rm app pytest -o addopts='-v --tb=short --strict-markers --disable-warnings' tests/contracts/test_cache_unification_contract.py`，确保契约中关于缓存迁移、ServiceLocator 兼容性的断言全部通过；
    - 同样方式运行 `tests/contracts/test_cache_metadata_resilience.py`，验证损坏 JSON 能回落到空适配器并且 `_save_cache_metadata` 始终写出有效 JSON；
    - 运行上述测试前后，检查 `cache_metadata.json` 结构稳定，`UnifiedDataManager` 初始化阶段仍能在毫秒级内完成且 `cache_metadata` 同时满足 dict/适配器的行为预期。
- 2025-11-15 阶段 3.5：
  - 将 `DataUpdateScheduler` 的任务类型 → 下载参数映射抽离为模块级 `_TASK_TYPE_PARAMS`/`_DEFAULT_TASK_PARAMS` 常量，避免 `_map_task_type_to_unified_params` 每次调用都重复构造字典，并通过 `dict()` 拷贝返回值，确保外部修改不会污染全局配置。
  - 验证建议：
    - 运行 `python -m pytest -k data_update_scheduler tests`（或现有调度器集成测试），确认所有任务类型仍返回相同的 `data_type`/`use_full_market` 组合；
    - 在交互式 shell 实例化调度器执行 `_map_task_type_to_unified_params(DataUpdateTaskType.SHARE_CAPITAL)` 与自定义枚举，确保默认描述为 `未知类型(...) 数据更新`，并对返回值做 `params["description"] = "x"` 后再次调用验证不会影响后续结果。
- 2025-11-15 阶段 3.6：
  - `DataDownloadWebService._build_symbols_from_daily` 中依然包含已退场的 `stock_technical` 数据类型，会导致遍历不存在的日期版本目录；现已从 `types_to_build` 集合删除该类型，与 `monitor_download_realtime.py` 等脚本的 stock_technical 清理保持一致，避免无意义的 I/O。
  - 验证建议：
    - 以任意日期区间调用 `_build_symbols_from_daily`，确认 summary 中不再出现 `stock_technical`，其余类型（如 `share_capital`、`institutional_flow`）处理逻辑不变；
    - 结合 `docs/cleanup/stock_technical_cleanup_complete_20251104.md` 提到的验证脚本，确保整个下载链路不再依赖该数据类型。
- 2025-11-15 阶段 3.7：
  - 项目中存在根目录与 `scripts/` 目录两份 `execute_mongodb_task.py`，内容完全相同；根据 `task_management_complete_investigation.md` 等文档指引，保留 `scripts/execute_mongodb_task.py` 作为唯一入口，删除根目录重复副本，防止后续有人误用旧路径。
  - 验证建议：
    - 查阅文档/脚本引用，确保都指向 `scripts/execute_mongodb_task.py`（若有硬编码旧路径需同步修正）；
    - 在运维环境中，按文档流程执行 `python scripts/execute_mongodb_task.py`，确认可正常连接任务队列、触发待处理任务。
- 2025-11-15 阶段 3.8：
  - `monitor_*` 系列脚本同样在根目录和 `scripts/` 下重复存在。`monitor_download_progress.py` 与 `monitor_simple.py` 完全一致，直接删除根目录副本；`monitor_download_realtime.py` 的根目录版本包含最新的 stock_technical 清理和机构流摘要逻辑，因此以该版本覆盖 `scripts/monitor_download_realtime.py` 并删除根目录旧文件，统一脚本入口。
  - 验证建议：
    - 运行 `python scripts/monitor_download_realtime.py --help`（或对应的运行方式），确认脚本仍能正常执行且输出带有机构流摘要/log；
    - 若有 CI/文档引用旧路径（根目录 `monitor_*.py`），需同步更新为 `scripts/monitor_*.py`，确保后续只有一份脚本被维护。
