# fix-wenti-1：异常捕获治理工作台

## 0. 文档定位

- 本文件只记录 `except Exception` 治理的当前工作口径、保留边界、最新统计和阶段里程碑。
- 历史逐批流水已压缩，不再保留每批完整验证命令、重复的“未触碰正式交易”声明和中间统计表。
- 本文件不是项目契约；稳定契约仍以 `README.md`、`docs/architecture/PROJECT_CONTRACTS.md`、`docs/architecture/EXCEPTION_HANDLING_GOVERNANCE.md` 为准。
- 本治理路径固定归类为 `readonly_or_zero_behavior`：只做只读、诊断、转换、格式化、best-effort 边界收窄，不改变交易行为。

## 1. 当前结论

- 原则：不追求机械清零，只治理能证明低风险的点。
- 当前优先级：先梳理并执行剩余可治理候选池，而不是继续零散捡点。
- 候选池目标：先锁定 100 个低风险治理项，再锁定 100 个中风险但收益高、能力可控的治理项；后续围绕这 200 项分批执行。
- 最新 Docker/app 统计（2026-05-20，第 221 批后）：

| 范围 | 剩余数量 |
|------|----------|
| `zservices/` | 735 |
| `zcore/` | 106 |
| `zinfra/` | 175 |
| 合计 | 1016 |

- 阶段达成：
  - 相对 P1 分类基线 2306，已减少 1290 处。
  - `zservices < 800` 已达成。
  - `zservices < 780` 曾在第 196 批达成；后续容器统计因工作区并行变化回到 782，后续按当前 Docker/app 事实继续治理。
  - `zinfra < 180` 已达成。

## 2. 治理边界

### 2.1 可继续治理

- 纯数值转换：`TypeError / ValueError / OverflowError`。
- 日期解析：`ValueError / TypeError`。
- JSON 解析：`json.JSONDecodeError / TypeError / ValueError`。
- 文件读写辅助：`OSError / UnicodeDecodeError / json.JSONDecodeError`。
- 字典 / 列表读取：`KeyError / IndexError / TypeError / AttributeError`。
- pandas / numpy 辅助转换：`TypeError / ValueError / AttributeError`，必要时保留宽兜底。
- 只读诊断、报告、统计、格式化、facts-only 汇总。
- best-effort 输出、缓存读取、runtime-only 回执、治理证据写入。
- 回调隔离仅在回调来源和异常契约明确时收窄；用户注入函数默认谨慎保留。

### 2.2 暂不机械收窄

- 正式交易主链、资金、订单、仓位、Team Gate 正式裁决。
- scheduler 主循环、长跑任务边界、线程 / 异步生命周期。
- training 主流程、模型训练、模型 serving、模型产物 `latest/history/manifest`。
- 数据下载主链、真实数据加载主链、持久化主链、数据库 / MongoDB 驱动边界。
- 初始化 / 启动 / 停止 / restart 生命周期。
- 外部 SDK、外部插件、用户 patch/mock、用户注入回调。
- rollback 实际恢复、删除、替换、验证、清理等行为边界。

## 3. 已确认保留的宽兜底

- `get_config_manager()` patch 可抛基础 `Exception`，相关 visualization factory 边界保留。
- 外部图表插件 `render_evolution_timeline` 可抛基础 `Exception`，保留。
- `chart_data.write_image` 可抛基础 `Exception`，保留。
- `stock_basic_info_service.py` unified cache 读取内层可抛基础 `Exception`，测试确认应保留。
- `unified_symbol_service.py` factory / health_check mock 可抛基础 `Exception`，测试确认保留。
- offline compare batch `continue_on_error` 单窗口失败隔离保留。
- `trading_plan_backfill_service.py` `generate_trading_plan_for_date()` 单日补链失败隔离保留。
- `rollback_manager.py` 实际恢复 / 删除 / 替换 / 验证 / 清理类兜底保留。
- `market_env/training_runtime.py` 训练外层失败、CUDA seed best-effort、正式 manifest / daily facts 相关兜底保留。
- `zinfra` 中 MongoDB persistence、DI/bootstrap、unified data manager 加载主链、service registry 生命周期、manager start/stop/restart 生命周期保留。
- `atomic_file_writer.py` 真实原子写入、提交、备份恢复主链保留宽兜底；只治理辅助清理、校验、JSON 包装。
- `error_handler.py` 装饰器目标函数捕获、retry 目标函数捕获、用户注册 recovery 回调隔离保留宽兜底。

## 4. 历史里程碑摘要

| 批次范围 | 主要治理方向 | 结果摘要 |
|----------|--------------|----------|
| 1-14 | P0 起步，数值 / 日期 / JSON 解析低风险点 | 建立小批治理口径，确认不做全局替换。 |
| 15-43 | offline eval、trading plan generation、training 辅助转换 | 大量纯转换点收窄；训练 / 产物 / 正式计划主链保留。 |
| 44-66 | 下载状态、MarketEnv facts、portfolio、rebalance、queue、data loader | 只读诊断和辅助 I/O 点收窄；下载主链保留。 |
| 67-95 | evidence / review / held / context hub / import audit | JSON 读取、mtime、日期解析类治理；读板与研究产物不改正式行为。 |
| 96-123 | validation、data integrity、web performance、UDM、visualization | 配置、缓存、性能监控、可视化工具层治理；生命周期边界保留。 |
| 124-157 | preflight、offline compare、MarketEnv、cloud review、sector | facts-only 报告和只读诊断大批收窄；模型、交易、scheduler 不动。 |
| 158-162 | stock basic、weekly governance、visualization、posterior、calibration | 最近确认多处外部 / patch / cache 宽兜底应保留。 |
| 163-192 | offline report、production replay、calendar、data coverage、metadata、gap、MarketEnv training | 继续压 `zservices` 到 800 以下；训练与产物主链保留。 |
| 193-196 | validation cache、alert SSOT、service registry、catalog adapter | `zservices` 阶段压到 779，曾达成 `<780`。 |
| 197-204 | zinfra run receipts、cache strategy、fallback evidence、config/audit、atomic writer、error handler、data type mapping、external data implementation | `zinfra` 从 190 压到 178，达成 `<180`。 |

## 5. 最近精确批次记录

### 5.1 第 193-196 批：zservices 收口到 `<780`

- 第 193 批：`zservices/adapters/validation_cache_manager_impl.py`，减少 6。
- 第 194 批：`zservices/governance/alerting/alert_ssot.py`，减少 4。
- 第 195 批：`zservices/services/unified_service_registry.py`，减少 2。
- 第 196 批：`zservices/adapters/catalog_service_impl.py`，减少 5。
- 当时统计：`zservices=779 / zcore=121 / zinfra=190`，合计 1090。
- 保留重点：服务注册外层、用户健康检查回调、删除/清理类目录操作不机械收窄。

### 5.2 第 197-200 批：zinfra 先降到 184

- 第 197 批：`zinfra/utils/run_receipts.py`，runtime-only 回执写入兜底收窄，减少 1。
- 第 198 批：`zinfra/persistence/cache_strategy_manager.py`，cache `set()` 包装兜底收窄，减少 1。
- 第 199 批：`zinfra/utils/fallback_evidence.py`，治理证据 best-effort 写入兜底收窄，减少 1。
- 第 200 批：`zinfra/config/app_config_manager.py`、`zinfra/adapters/audit_service_adapter.py`，配置 / 审计 JSON IO 包装收窄，减少 3。
- 当时统计：`zservices=779 / zcore=121 / zinfra=184`，合计 1084。
- 保留重点：缓存删除 / 清理、DI/bootstrap、配置结构、审计 schema 不改变。

### 5.3 第 201-204 批：zinfra 达成 `<180`

- 第 201 批：`zinfra/utils/atomic_file_writer.py`，辅助 IO / JSON 包装兜底收窄，减少 4。
- 第 202 批：`zinfra/utils/error_handler.py`，内部包装 / 配置校验兜底收窄，减少 2。
- 第 203 批：`zinfra/config/data_type_config_manager.py`，只读映射一致性验证兜底收窄，减少 1。
- 第 204 批：`zinfra/external/implementations/data.py`，受控数据处理 / 格式转换包装兜底收窄，减少 2。
- 最新统计：`zservices=782 / zcore=121 / zinfra=178`，合计 1081。
- 保留重点：原子写入主链、用户回调隔离、CSV 加载/保存行为、正式交易 / scheduler / 模型产物均不改变。

### 5.4 第 205 批：Fingerprint cache 文件辅助兜底收窄

- 范围：`zservices/events/fingerprint_manager.py`。
- 治理内容：将 cache 保存、hash 计算、fingerprint 生成、cache 有效性校验、cache 加载 5 处辅助兜底从基础 `Exception` 收窄到 IO / JSON / 类型 / 数值 / 属性相关异常。
- 保留范围：`__del__()` 析构期 `save_cache()` 兜底保留基础 `Exception`，避免析构期异常外溢。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q tests/unit/test_imports.py` passed，统计 passed。
- 最新统计：`zservices=777 / zcore=121 / zinfra=178`，合计 1076。
- 候选池同步：低风险候选池中 `fingerprint_manager.py` 的 195/212/217/248/296 已标记完成，308 标记为保留。

### 5.5 第 206 批：错误状态诊断与选股质量周度汇总兜底收窄

- 范围：`zservices/data/error_status_handler.py`、`zservices/training/stock_selection_quality_weekly_rollup_service.py`。
- 治理内容：将 ERROR 状态 UI/诊断失败包装收窄到运行时 / IO / 类型 / 取值 / 属性 / 键访问类可恢复异常；将周度汇总 JSON 读取、日期解析、加权均值数值转换 4 处兜底收窄到对应 JSON / IO / 日期 / 数值转换异常。
- 保留范围：本批无新增宽兜底保留；未改变周度汇总输出路径、history 写入、模型产物 `latest/history/manifest` 或正式交易行为。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q tests/unit/zservices/training/test_stock_selection_quality_weekly_rollup_service.py tests/unit/test_imports.py` passed，`git diff --check` passed。
- 最新统计：`zservices=774 / zcore=121 / zinfra=178`，合计 1073。
- 候选池同步：低风险候选池中 `error_status_handler.py` 的 115/151/202 与 `stock_selection_quality_weekly_rollup_service.py` 的 43/53/91/103 已标记完成。

### 5.6 第 207 批：训练活动 runtime 只读事实文件兜底收窄

- 范围：`zservices/training/training_activity_runtime.py`。
- 治理内容：将 active training tasks runtime JSON 读取、结果状态读取、UTC 时间解析、临时文件清理和进程锁释放 5 处兜底收窄到 IO / JSON / 类型 / 取值 / 锁释放相关异常。
- 保留范围：本批无新增宽兜底保留；只处理 `runtime_data/tmp/active_training_tasks.json` 运行期事实文件，不改变训练语义、调度入口或模型产物 `latest/history/manifest`。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q tests/unit/zservices/test_training_activity_runtime.py` passed，`git diff --check` passed。
- 最新统计：`zservices=772 / zcore=121 / zinfra=178`，合计 1071。
- 候选池同步：低风险候选池中 `training_activity_runtime.py` 的 41/55/65/78/113 已标记完成。

### 5.7 第 208 批：训练侧 serving snapshot 与 ICIR 市场环境切片辅助兜底收窄

- 范围：`zservices/training/serving_model_snapshots.py`、`zservices/training/stock_selection_quality_regime_slice_service.py`。
- 治理内容：将 serving snapshot 的 JSON index / registry 读取、路径归属判断 2 处兜底收窄；将 ICIR 市场环境切片的 JSON 读取、加权均值、概率分布 JSON/数值解析 5 处兜底收窄。
- 保留范围：不改变模型快照复制、删除、index 写入、保留代数，不改变 `stock_selection_quality_regime_slice_last/history` 输出路径或报告 schema。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q tests/unit/test_serving_model_snapshots.py tests/unit/zservices/training/test_stock_selection_quality_regime_slice_service.py` passed，`git diff --check` passed。
- 最新统计：`zservices=765 / zcore=121 / zinfra=178`，合计 1064。
- 候选池同步：低风险候选池中 `serving_model_snapshots.py` 的 34/151 与 `stock_selection_quality_regime_slice_service.py` 的 48/62/74/179/187 已标记完成。

### 5.8 第 209 批：统一数据状态 UI/诊断失败包装收窄

- 范围：`zservices/data/unified_data_status_service.py`。
- 治理内容：将数据状态分析、快速状态、覆盖率验证、快速文件状态检查 4 处“返回错误状态”的 UI/诊断兜底收窄到运行时 / IO / 类型 / 取值 / 属性 / 键访问类可恢复异常。
- 保留范围：未改变缺口分析算法、数据源、缓存键、返回 schema、下载链路或数据快照刷新链路；`trad_data_snapshot_runtime.py` 的真实快照刷新失败外层继续暂不机械收窄。
- 验证：Docker/app `ruff` exited 0，`py_compile` passed，`pytest -q tests/integration/test_service_integration.py` passed，`git diff --check` passed。
- 最新统计：`zservices=761 / zcore=121 / zinfra=178`，合计 1060。
- 候选池同步：低风险候选池中 `unified_data_status_service.py` 的 487/569/760/823 已标记完成；`visualization_service.py` 的 289/579 与 `visualization_service_factory.py` 的 119 已标记为已确认保留。

### 5.9 第 210 批：Evolution 监控 adapter 辅助兜底收窄

- 范围：`zservices/adapters/evolution_data_adapter.py`。
- 治理内容：将 generation records、performance data、fitness trend、refresh trigger 4 处监控 adapter 容错从基础 `Exception` 收窄到运行时 / 类型 / 取值 / 属性 / 键访问类异常。
- 保留范围：`get_summary_stats()` 外层宽兜底经 `tests/unit/test_evolution_data_adapter.py` 确认保留，mock / 外部 monitor 可直接抛基础 `Exception`，应返回默认 summary；`metadata_manager.py` 的 `save()` 属于真实元数据原子写入主链，本批不机械收窄。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q tests/unit/test_evolution_data_adapter.py` passed，`git diff --check` passed。
- 最新统计：`zservices=757 / zcore=121 / zinfra=178`，合计 1056。
- 候选池同步：低风险候选池中 `evolution_data_adapter.py` 的 98/208/241/263 已标记完成，135 标记为测试确认保留。

### 5.10 第 211 批：zcore 只读内省与业务规则数值校验兜底收窄

- 范围：`zcore/introspection/system_introspector.py`、`zcore/kernel/contracts_validation/business_rule_validator.py`。
- 治理内容：将系统内省中 AI 角色、数据消费、数据覆盖、健康组件检查等只读诊断兜底收窄到导入 / 运行时 / 类型 / 取值 / 属性 / 键访问类异常；将业务规则 `range_check` 的 `float()` 兜底收窄到类型 / 取值 / 溢出异常。
- 保留范围：`zcore/kernel/validation_decorators.py` 的契约对象 `validate_data()` 外部回调隔离暂不机械收窄；本批不改变正式交易、训练、调度、模型产物或数据写入。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q tests/core/kernel/test_auto_validation.py tests/core/kernel/test_validation_decorators.py` passed，smoke passed，`git diff --check` passed；`tests/test_rl_mainline_boundary_guard.py` 失败在 README/CONFIG_INVENTORY 既有文档状态，与本批 zcore 改动无关。
- 最新统计：`zservices=757 / zcore=114 / zinfra=178`，合计 1049。
- 候选池同步：低风险候选池中 `system_introspector.py` 的 83/108/153/163/191/221 与 `business_rule_validator.py` 的 52 已标记完成。

### 5.11 第 212 批：zcore 指标缓存辅助兜底收窄

- 范围：`zcore/indicators/cached_indicator_calculator.py`。
- 治理内容：将多指标 best-effort 计算、缓存读取、缓存写入、缓存预热失败隔离 5 处兜底收窄到 IO / pickle / 运行时 / 类型 / 取值 / 属性 / 键访问类可恢复异常。
- 保留范围：`calculate_single_indicator()` 中“统计 errors 后原样抛出”的主计算兜底暂不机械收窄，避免改变底层指标计算异常透传语义；本批不改变指标算法、缓存键、缓存 TTL、数据源或正式交易行为。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q tests/core/interfaces/test_i_indicator_calculator.py tests/contracts/test_indicator_service_contract.py` passed，`git diff --check` passed。
- 最新统计：`zservices=757 / zcore=109 / zinfra=178`，合计 1044。
- 候选池同步：低风险候选池中 `cached_indicator_calculator.py` 的 278/402/540/559/680 已标记完成，253 标记为主计算异常透传暂缓。

### 5.12 第 213 批：zinfra 缓存策略删除/清理辅助兜底收窄

- 范围：`zinfra/persistence/cache_strategy_manager.py`。
- 治理内容：将缓存删除、缓存清理、移除缓存策略 3 处受控失败返回兜底收窄到运行时 / IO / 键访问 / 类型 / 取值 / 属性类异常。
- 保留范围：不改变缓存策略创建、缓存键、TTL、磁盘缓存路径或全局 cache manager 单例；`unified_data_validation_service_impl.py` 整体验证失败返回错误报告契约本批暂不机械收窄。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q tests/contracts/test_cache_unification_contract.py tests/core/test_app_config.py tests/unit/test_cache_governance_inventory_service.py` passed，`git diff --check` passed。
- 最新统计：`zservices=757 / zcore=109 / zinfra=175`，合计 1041。
- 候选池同步：低风险候选池中 `cache_strategy_manager.py` 的 196/231/604 已标记完成。

### 5.13 第 214 批：TradeGate 离线对照指标转换兜底收窄

- 范围：`zservices/trading/trade_gate_offline_compare_service.py`。
- 治理内容：将 `compute_basic_metrics()` 中 contract metrics 转普通 dict 失败后回退 legacy payload 的兜底收窄到属性 / 键访问 / 类型 / 取值 / 溢出异常。
- 保留范围：统一回测执行失败报告边界、offline compare batch `continue_on_error` 单窗口失败隔离继续保留；本批不改变 TradeGate 决策、计划生成、订单、仓位或 scheduler 入口。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q tests/unit/zservices/test_evidence_metrics_prefer_contract.py tests/unit/zservices/test_trade_gate_offline_compare_service.py tests/zservices/trading/test_trade_gate_offline_compare_join.py` passed，`git diff --check` passed。
- 最新统计：`zservices=756 / zcore=109 / zinfra=175`，合计 1040。
- 候选池同步：低风险候选池中 `trade_gate_offline_compare_service.py` 的 180 已标记完成，805 标记为统一回测失败报告边界保留。

### 5.14 第 215 批：选股质量快照只读文件读取兜底收窄

- 范围：`zservices/training/stock_selection_quality_service.py`。
- 治理内容：将 open 价 CSV 读取失败跳过、latest 质量摘要 JSON 读取失败返回 error 2 处兜底收窄到 IO / JSON / 编码 / 类型 / 取值异常。
- 保留范围：不改变质量快照生成、训练 manifest 消费、last/history 落盘路径或 LGBM 训练产物；本批只处理只读输入文件读取失败。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q tests/unit/zservices/training/test_stock_selection_quality_service.py` passed，`git diff --check` passed。
- 最新统计：`zservices=754 / zcore=109 / zinfra=175`，合计 1038。
- 候选池同步：低风险候选池中 `stock_selection_quality_service.py` 的 281/982 已标记完成。

### 5.15 第 216 批：zcore 指标预设配置读取兜底收窄

- 范围：`zcore/indicators/indicator_provider.py`。
- 治理内容：将指标预设 JSON 加载失败隔离 1 处兜底收窄到 IO / JSON / 编码 / 键访问 / 类型 / 取值异常。
- 保留范围：不改变指标计算算法、预设保存格式或调用方接口；`state_provider.py` MarketEnvJudge 接线与市场状态 no_data 回退、`audit_container.py` DI 实例创建失败透传、`account_snapshot_service.py` 账户快照导入失败均暂不作为低风险清扫。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/core/interfaces/test_i_indicator_calculator.py tests/contracts/test_indicator_service_contract.py` 17 passed（常规 coverage run 因 coverage SQLite 数据损坏 internal error，测试断言本身已跑完），`git diff --check` passed。
- 最新统计：`zservices=754 / zcore=108 / zinfra=175`，合计 1037。
- 候选池同步：中风险候选池中 `indicator_provider.py` 的 259 已标记完成；`state_provider.py` 40/112/133/199 标记为 MarketEnvJudge 接线 / 状态回退暂缓。

### 5.16 第 217 批：zcore 批量指标单标的失败隔离兜底收窄

- 范围：`zcore/indicators/technical_indicator_calculator.py`。
- 治理内容：将批量指标 future 收集阶段的单标的失败隔离 1 处兜底收窄到运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：`calculate_single_indicator()`、`calculate_indicator()`、`calculate_indicators()` 中底层指标异常统一包装为 `ValueError` 的主接口契约暂不机械收窄。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/core/interfaces/test_i_indicator_calculator.py tests/contracts/test_indicator_service_contract.py` passed，`git diff --check` passed。
- 最新统计：`zservices=754 / zcore=107 / zinfra=175`，合计 1036。
- 候选池同步：中风险候选池中 `technical_indicator_calculator.py` 的 174 已标记完成，98/211/242 标记为主接口异常包装暂缓。

### 5.17 第 218 批：preflight Redis readout 短 TTL 缓存兜底收窄

- 范围：`zservices/preflight/redis_readout_cache_service.py`。
- 治理内容：将 Redis client 创建、JSON get/set/delete、scan 探测、TTL/get 探测、payload JSON 解析 7 处 best-effort 兜底收窄到 Redis / IO / JSON / 类型 / 取值异常。
- 保留范围：Redis 仍是只读摘要短 TTL 小对象缓存，不承载正式事实源、训练数据、模型产物或 latest/history/manifest；Redis 不可用仍返回 miss / unavailable，不阻断原始 Mongo / 文件 SSOT。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/unit/test_redis_readout_cache_service.py tests/unit/test_read_redis_readout_cache_status_cli.py tests/ui/services/test_catalog_cache.py` passed，`git diff --check` passed。
- 最新统计：`zservices=747 / zcore=107 / zinfra=175`，合计 1029。
- 候选池同步：preflight 剩余 `redis_readout_cache_service.py` 的 45/59/75/86/121/131/141 已标记完成，`zservices/preflight` 当前该项清零。

### 5.18 第 219 批：catalog adapter 删除/清理快照兜底收窄

- 范围：`zservices/adapters/catalog_service_impl.py`。
- 治理内容：将删除目录快照、清理旧快照 2 处受控失败返回兜底收窄到运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：`create_snapshot()` 主接口失败后原样抛出暂不机械收窄；不改变目录扫描、快照格式、底层 catalog service 语义或数据落盘路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/unit/test_imports.py tests/contracts/test_data_migration_contract.py` passed，`git diff --check` passed。
- 最新统计：`zservices=745 / zcore=107 / zinfra=175`，合计 1027。
- 候选池同步：`catalog_service_impl.py` 的删除/清理受控返回点已标记完成；`data_integrity_service_impl.py` 主接口 fail-fast 透传暂缓。

### 5.19 第 220 批：market data provider 只读兼容方法兜底收窄

- 范围：`zservices/adapters/market_data_provider_impl.py`。
- 治理内容：将交易日历、标的信息、标的验证、latest 空 DataFrame、数据可用性、支持频率 6 个简单兼容返回方法的兜底收窄到运行时 / 类型 / 取值 / 属性异常。
- 保留范围：`get_data()`、`get_stock_data()`、`get_index_data()`、`get_all_data()` 真实数据获取接口失败后原样透传，不作为低风险清扫。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/unit/test_imports.py tests/contracts/test_data_migration_contract.py` passed，`git diff --check` passed。
- 最新统计：`zservices=739 / zcore=107 / zinfra=175`，合计 1021。
- 候选池同步：中风险候选池中 `market_data_provider_impl.py` 的 155/173/190/208/228/254 已标记完成，72/100/126/270 标记为真实数据获取 / 主接口透传暂缓。

### 5.20 第 221 批：指标包装、metadata 与 held shadow 辅助兜底收窄

- 范围：`zcore/indicators/technical_indicators.py`、`zservices/data/core/metadata_manager.py`、`zservices/training/held_action_shadow_shared.py`。
- 治理内容：将指标包装函数失败回退、metadata 原子写入 / 加载 / 日期 / 版本转换、held shadow runtime 路径相对化 / manifest 清理读取 / 只读 OHLCV 加载兜底收窄到运行时 / IO / JSON / 类型 / 取值 / 属性类异常。
- 保留范围：不改变指标算法、metadata 文件路径、held action shadow 模型产物 latest/history/manifest 指针或正式持仓裁决；训练主流程与产物写入行为未改。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/core/interfaces/test_i_indicator_calculator.py tests/contracts/test_indicator_service_contract.py tests/unit/zservices/training/test_held_action_shadow_training_service.py tests/unit/test_held_action_score_report_service.py` 42 passed。
- 最新统计：`zservices=735 / zcore=106 / zinfra=175`，合计 1016。
- 候选池同步：低风险候选池中 `metadata_manager.py` 的 240、`held_action_shadow_shared.py` 的 153 已标记完成；中风险候选池中 `technical_indicators.py` 的 52 已标记完成。

## 6. 验证口径

- 正式验证统一使用 Docker/app：
  - `docker compose exec -T app sh -lc "cd /app && <cmd>"`
- 每批代码治理至少覆盖：
  - `ruff check <files>`
  - `python -m py_compile <files>`
  - `pytest -q <related tests>`
  - `git diff --check`
  - Docker/app 统计 `except Exception`
- 宿主机只用于只读检索、文档编辑、静态文本排查。
- `git diff --check` 当前常见既有 CRLF warning；只要无 whitespace error，即按 passed 记录，不处理非本轮换行警告。

## 7. 当前 200 项候选治理池

- 使用方式：
  - 本节是候选池，不是免复核执行清单。
  - 后续每批仍必须先读上下文，确认不触碰正式交易、资金、订单、仓位、scheduler 主循环、训练主流程和模型产物。
  - 每批只改 1-3 个文件，并按 Docker/app 口径验证。

### 7.1 低风险候选 100 项

- 定位：只读报告、状态诊断、缓存/metadata 辅助、展示层、runtime-only / facts-only 输出、纯转换和文件辅助点。
- 预期收益：继续压缩 `except Exception` 数量，同时降低诊断失真、报告假通过和只读读板吞错风险。

- `zservices/accounting/account_snapshot_service.py`：493
- `zservices/adapters/evolution_data_adapter.py`：98 ✅210, 135（测试确认保留）, 208 ✅210, 241 ✅210, 263 ✅210
- `zservices/data/data_baseline_service.py`：326, 385
- `zservices/data/error_status_handler.py`：115 ✅206, 151 ✅206, 202 ✅206
- `zservices/data/trad_data_snapshot_runtime.py`：382
- `zservices/data/unified_data_status_service.py`：487 ✅209, 569 ✅209, 760 ✅209, 823 ✅209
- `zservices/events/fingerprint_manager.py`：195 ✅205, 212 ✅205, 217 ✅205, 248 ✅205, 296 ✅205, 308（析构期兜底保留）
- `zservices/trading/exit_policy_offline_compare_service.py`：910
- `zservices/trading/max_position_size_offline_compare_service.py`：1348
- `zservices/trading/position_sizing_mode_offline_compare_service.py`：1557
- `zservices/trading/production_aligned_replay_service.py`：770, 1211, 1280
- `zservices/trading/team_gate_long_window_compare_service.py`：364, 485, 858, 3026
- `zservices/trading/trade_gate_offline_compare_service.py`：180 ✅214, 805（统一回测失败报告边界保留）
- `zservices/training/serving_model_snapshots.py`：34 ✅208, 151 ✅208
- `zservices/training/stock_selection_quality_regime_slice_service.py`：48 ✅208, 62 ✅208, 74 ✅208, 179 ✅208, 187 ✅208
- `zservices/training/stock_selection_quality_service.py`：281 ✅215, 982 ✅215
- `zservices/training/stock_selection_quality_weekly_rollup_service.py`：43 ✅206, 53 ✅206, 91 ✅206, 103 ✅206
- `zservices/training/training_activity_runtime.py`：41 ✅207, 55 ✅207, 65 ✅207, 78 ✅207, 113 ✅207
- `zservices/visualization/visualization_service.py`：289（外部图表插件兜底保留）, 579（`write_image` 外部导出兜底保留）
- `zservices/visualization/visualization_service_factory.py`：119（`get_config_manager()` patch 兜底保留）
- `zservices/data/core/metadata_manager.py`：240 ✅221
- `zcore/indicators/cached_indicator_calculator.py`：253（主计算异常透传暂缓）, 278 ✅212, 402 ✅212, 540 ✅212, 559 ✅212, 680 ✅212
- `zcore/introspection/system_introspector.py`：83 ✅211, 108 ✅211, 153 ✅211, 163 ✅211, 191 ✅211, 221 ✅211
- `zcore/kernel/validation_decorators.py`：196
- `zcore/kernel/contracts_validation/business_rule_validator.py`：52 ✅211
- `zinfra/di/audit_container.py`：260, 298
- `zinfra/persistence/cache_strategy_manager.py`：196 ✅213, 231 ✅213, 604 ✅213
- `zinfra/persistence/unified_data_validation_service_impl.py`：253
- `zinfra/web_performance/core_engine/web_performance_manager.py`：105, 147, 195, 215, 239, 345
- `zinfra/web_performance/core_engine/web_performance_monitor.py`：121, 141, 180, 209, 283
- `zinfra/web_performance/optimization_engine/unified_optimization_engine.py`：164, 186, 230, 905
- `zinfra/web_performance/unified_performance_engine/performance_monitor.py`：402
- `zinfra/web_performance/unified_performance_engine/unified_performance_engine.py`：226, 286, 331, 567, 606
- `zservices/training/held_action_shadow_shared.py`：153 ✅221
- `zservices/training/held_action_shadow_training_service.py`：95, 125

### 7.2 中风险高收益候选 100 项

- 定位：adapter、governance、service 基类 / factory、指标与市场状态辅助、数据操作适配层。
- 预期收益：减少跨层适配和治理服务吞掉真实接线问题的风险，提升故障定位质量。
- 执行条件：每批必须复核消费者、失败语义和测试契约；若发现生命周期、外部驱动、正式主链或用户回调契约，立即降级为保留。

- `zservices/adapters/data_integrity_service_impl.py`：85, 146, 208, 243
- `zservices/adapters/market_data_provider_impl.py`：72（真实数据获取透传暂缓）, 100（真实数据获取透传暂缓）, 126（真实数据获取透传暂缓）, 155 ✅220, 173 ✅220, 190 ✅220, 208 ✅220, 228 ✅220, 254 ✅220, 270（真实数据获取透传暂缓）
- `zservices/data/data_operation_service.py`：181, 213, 254, 311, 352, 365, 459, 517, 593
- `zservices/data/data_operation_service_orchestration_mixin.py`：197, 364, 410, 628, 710
- `zservices/governance/health_monitor.py`：215, 254, 308, 478, 515, 536, 556
- `zservices/governance/service_base.py`：77, 206, 238, 297, 336
- `zservices/governance/service_factory.py`：158, 174, 256, 395, 493
- `zservices/governance/adapters/data_operation_service_adapter.py`：110, 160, 237, 286, 343, 409, 455, 489, 505, 563, 581
- `zservices/governance/adapters/data_orchestrator_adapter.py`：95, 167, 250, 285, 310, 336, 369
- `zcore/indicators/cached_indicator_calculator.py`：253（主计算异常透传暂缓）, 278 ✅212, 402 ✅212, 540 ✅212, 559 ✅212, 680 ✅212
- `zcore/indicators/indicator_provider.py`：259 ✅216
- `zcore/indicators/technical_indicators.py`：52 ✅221
- `zcore/indicators/technical_indicator_calculator.py`：98（主接口异常包装暂缓）, 174 ✅217, 211（主接口异常包装暂缓）, 242（主接口异常包装暂缓）
- `zcore/market_state/state_provider.py`：40/112/133/199（MarketEnvJudge 接线 / 市场状态 no_data 回退暂缓）
- `zcore/rules/governance/health_monitor.py`：235, 266, 322, 495, 527, 547, 566
- `zcore/rules/governance/service_base.py`：126, 252, 283, 339, 378
- `zcore/rules/governance/service_factory.py`：94, 139, 146, 160, 203, 254, 270, 293, 318

## 8. 当前下一步

- 推荐先执行低风险候选池，目标仍是小批量、可回滚、Docker/app 可验证。
- 第一批建议优先从低风险池中选：
  - `zservices/events/fingerprint_manager.py`
  - `zservices/data/error_status_handler.py`
  - `zservices/training/stock_selection_quality_weekly_rollup_service.py`
  - `zservices/training/training_activity_runtime.py`
- `zcore` 和 `zinfra` 可以继续治理，但只选规则辅助、只读诊断、配置解析、工具包装点。
- 谨慎或暂不碰：
  - `trading_plan_generation_service*` 正式主链
  - `order_builder`、`position_sizing` 正式行为链路
  - scheduler 主循环
  - training 主流程
  - 下载主链
  - 资金 / 订单 / 仓位正式行为

## 9. 延迟导入 / 内部暗循环专项（未开始）

- 当前状态：
  - 该专项还没有正式治理。
  - 历史文档中曾提出该方向，压缩本文档时已移除逐条旧清单；为避免丢失后续工作方法，保留本节作为待办入口。
- 问题定义：
  - 关注 `import_module`、`importlib.import_module`、函数内部 import、try/import fallback、动态字符串导入等可能隐藏依赖方向问题的位置。
  - 目标不是机械清理延迟导入，而是识别是否存在内部暗循环、历史兼容残留、插件式加载、懒加载公开入口或架构绕行。
- 分类方法：
  - 插件式 / 动态加载：可保留，但要确认模块存在、失败路径清晰、不会吞掉真实接线问题。
  - 懒加载公开入口：可保留，但要说明启动成本、import surface 或可选依赖原因。
  - 架构违规 / 循环依赖绕行：进入治理候选，但必须先画依赖链，不能直接移动 import。
  - 历史兼容 / 疑似死分支：先查消费者，再决定删除、迁移、shim 或保留。
- 初始检索建议：
  - `rg -n "import_module|importlib|__import__|try:.*import|except ImportError|except ModuleNotFoundError" zservices zcore zinfra`
  - 对命中点逐个记录：生产者、消费者、失败语义、是否正式主链、是否可用静态 import 替代。
- 初始高风险边界：
  - 不先动 `trading_plan_generation_service_generate.py`、订单构建、仓位、scheduler、training、下载主链、模型产物 `latest/history/manifest`。
  - 不为了减少延迟导入引入新的 contracts/types 模块，除非已证明当前依赖方向确实错误且有最小迁移方案。
- 验收口径：
  - 第一阶段只产出分类清单和少量低风险修复，不追求清零。
  - 每处治理必须能说明：为何不是插件/懒加载正当用法、谁消费、如何回退、Docker/app 如何验证。

## 10. 压缩说明

- 2026-05-20 对本文档做可读性治理：删除第 1-204 批逐批模板化流水，只保留阶段摘要、最新统计、保留边界和最近关键批次。
- 被压缩的信息主要是重复验证命令、中间统计表、每批重复的“未改变正式交易 / latest/history/manifest”声明。
- 若需要追溯具体代码变化，以 Git diff / commit 历史 / 测试记录为准；本文档只承担后续治理导航职责。
