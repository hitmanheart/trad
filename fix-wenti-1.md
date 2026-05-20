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
- 最新 Docker/app 统计（2026-05-20，第 249 批后）：

| 范围 | 剩余数量 |
|------|----------|
| `zservices/` | 717 |
| `zcore/` | 67 |
| `zinfra/` | 167 |
| 合计 | 951 |

- 阶段达成：
  - 相对 P1 分类基线 2306，已减少 1355 处。
  - 合计 `<1000` 已达成。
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

### 5.21 第 222 批：held action shadow 训练只读样本与统计辅助兜底收窄

- 范围：`zservices/training/held_action_shadow_training_service.py`。
- 治理内容：将上一版训练摘要 JSON 读取、样本日期目录解析、特征数值安全转换、验证集相关系数统计 4 处兜底收窄到 IO / JSON / 类型 / 取值 / 溢出 / 浮点 / 索引类异常。
- 保留范围：`sklearn` 可选依赖导入失败保留宽兜底；训练主流程、上一版 artifact 保留策略、模型产物 latest/history/manifest 指针和正式持仓裁决不改。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/unit/zservices/training/test_held_action_shadow_training_service.py tests/unit/test_held_action_score_report_service.py` 25 passed。
- 最新统计：`zservices=731 / zcore=106 / zinfra=175`，合计 1012。
- 候选池同步：低风险候选池中 `held_action_shadow_training_service.py` 的 95/125 已标记完成；额外完成同文件统计辅助点 327/554，389 标记为 `sklearn` 可选依赖导入保留。

### 5.22 第 223 批：DataOperationService 任务状态只读汇总兜底收窄

- 范围：`zservices/data/data_operation_service.py`。
- 治理内容：将 `check_task_status()` 任务队列状态只读汇总失败回退 1 处兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性类异常。
- 保留范围：数据状态检查、股票列表获取、下载触发、增量/全量任务启动、任务停止、析构清理和服务编排主流程兜底继续保留；不改变数据下载主链或任务调度行为。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/contracts/test_data_migration_contract.py tests/zservices/governance/test_data_operation_service_adapter.py tests/integration/test_data_operation_service_unified.py` 17 passed。
- 最新统计：`zservices=730 / zcore=106 / zinfra=175`，合计 1011。
- 候选池同步：中风险候选池中 `data_operation_service.py` 的 352 已标记完成，181/213/254/311/365/459/517/593 继续按主链、生命周期或析构边界保留/暂缓。

### 5.23 第 224 批：service factory 健康摘要兜底收窄

- 范围：`zservices/governance/service_factory.py`。
- 治理内容：将 `ServiceRegistry.get_service_health_summary()` 中单服务健康检查失败后的 unhealthy 摘要隔离 1 处兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性类异常。
- 保留范围：`shutdown_all_services()` 服务关闭生命周期、`create_service()` 服务实例创建 fail-fast、`perform_health_checks()` 工厂健康检查外层、`shutdown()` 工厂关闭边界继续保留；不改变服务注册、创建或关闭行为。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/core/di/test_service_factory.py tests/contracts/test_share_governance.py tests/zservices/governance/test_data_operation_service_adapter.py` 27 passed。
- 最新统计：`zservices=729 / zcore=106 / zinfra=175`，合计 1010。
- 候选池同步：中风险候选池中 `service_factory.py` 的 158 已标记完成，174/256/395/493 按生命周期或 fail-fast 边界暂缓。

### 5.24 第 225 批：service base 配置读取兜底收窄

- 范围：`zservices/governance/service_base.py`。
- 治理内容：将 `get_config_value()` 服务专用配置 / 通用配置读取失败后返回默认值 1 处兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性类异常。
- 保留范围：`with_monitoring()` 装饰器目标函数捕获、`check_health()` 子类健康回调、`initialize()` 初始化、`shutdown()` 关闭生命周期继续保留；不改变服务生命周期或子类回调语义。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/contracts/test_share_governance.py tests/core/di/test_service_factory.py` 25 passed。
- 最新统计：`zservices=728 / zcore=106 / zinfra=175`，合计 1009。
- 候选池同步：中风险候选池中 `service_base.py` 的 77 已标记完成，206/238/297/336 按回调或生命周期边界暂缓。

### 5.25 第 226 批：data orchestrator adapter 只读查询兜底收窄

- 范围：`zservices/governance/adapters/data_orchestrator_adapter.py`。
- 治理内容：将 `get_supported_data_types()` 与 `get_orchestrator_status()` 2 个只读查询失败回退兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性类异常；顺手删除同文件既有未使用导入。
- 保留范围：初始化、健康检查外层、下载编排、配置重载、停止服务和 `_perform_shutdown()` 生命周期边界继续保留；不改变数据下载编排行为。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/core/di/test_service_factory.py tests/contracts/test_share_governance.py tests/zservices/governance/test_data_operation_service_adapter.py` 27 passed。
- 最新统计：`zservices=726 / zcore=106 / zinfra=175`，合计 1007。
- 候选池同步：中风险候选池中 `data_orchestrator_adapter.py` 的 285/310 已标记完成，95/167/250/336/369 按初始化、主流程或生命周期边界暂缓。

### 5.26 第 227 批：data operation adapter 健康/状态只读兜底收窄

- 范围：`zservices/governance/adapters/data_operation_service_adapter.py`。
- 治理内容：将 `_perform_health_check()`、`check_data_status()`、`check_task_status()` 3 个健康/状态只读查询失败边界收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性类异常；顺手删除同文件既有未使用导入。
- 保留范围：`_get_service()` 延迟导入与初始化 fail-fast、全量/增量/统一下载触发、任务停止、`shutdown()` 与 `_perform_shutdown()` 生命周期边界继续保留；不改变下载或任务控制行为。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/zservices/governance/test_data_operation_service_adapter.py tests/core/di/test_service_factory.py tests/contracts/test_share_governance.py` 27 passed。
- 最新统计：`zservices=723 / zcore=106 / zinfra=175`，合计 1004。
- 候选池同步：中风险候选池中 `data_operation_service_adapter.py` 的 237/455/489 已标记完成，110/160/286/343/409/505/563/581 按初始化、下载/任务主流程或生命周期边界暂缓。

### 5.27 第 228 批：health monitor 附加指标读取兜底收窄

- 范围：`zservices/governance/health_monitor.py`。
- 治理内容：将详细/综合健康检查中 `service.get_metrics()` 附加指标读取失败隔离 1 处兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性类异常。
- 保留范围：监控主循环、单服务健康检查外层、自动恢复、restart/reset/custom recovery 等生命周期或外部回调边界继续保留；不改变服务恢复行为。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/core/di/test_service_factory.py tests/contracts/test_share_governance.py tests/migration/integration/test_core_services_migration_integration.py::TestCoreServicesMigrationIntegration::test_service_health_monitoring_integration` 26 passed。
- 最新统计：`zservices=722 / zcore=106 / zinfra=175`，合计 1003。
- 候选池同步：中风险候选池中 `health_monitor.py` 的 308 已标记完成，215/254/478/515/536/556 按监控主循环、健康检查外层、恢复或外部回调边界暂缓。

### 5.28 第 229 批：zcore rules service base 配置读取兜底收窄

- 范围：`zcore/rules/governance/service_base.py`。
- 治理内容：将历史治理基类 `get_config_value()` 服务专用配置 / 通用配置读取失败回退 1 处兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性类异常；顺手修正同文件导入排序。
- 保留范围：`with_monitoring()` 装饰器目标函数捕获、`check_health()` 子类健康回调、`initialize()` 初始化、`shutdown()` 生命周期继续保留。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/unit/zservices/visualization/test_visualization_service.py tests/contracts/test_share_governance.py` 35 passed。
- 最新统计：`zservices=722 / zcore=105 / zinfra=175`，合计 1002。
- 候选池同步：中风险候选池中 `zcore/rules/governance/service_base.py` 的 126 已标记完成，252/283/339/378 按回调或生命周期边界暂缓。

### 5.29 第 230 批：zcore rules service factory 注册表查询兜底收窄

- 范围：`zcore/rules/governance/service_factory.py`。
- 治理内容：将历史治理工厂中配置合并、获取服务、列服务、健康摘要、健康检查 5 处注册表/配置查询兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性类异常；顺手修正同文件既有 `getattr(..., "check_health")` ruff 零行为问题。
- 保留范围：工厂初始化审计失败、服务创建 fail-fast、注册/注销、延迟导入适配器创建等生命周期或主流程边界继续保留。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/unit/zservices/visualization/test_visualization_service.py tests/contracts/test_share_governance.py` 35 passed。
- 最新统计：`zservices=722 / zcore=100 / zinfra=175`，合计 997。
- 候选池同步：中风险候选池中 `zcore/rules/governance/service_factory.py` 的 254/270/293/318 已标记完成，94/139/146/160/203/408 按审计、创建、注册或延迟导入主流程边界暂缓。

### 5.30 第 231 批：zcore rules health monitor 附加指标读取兜底收窄

- 范围：`zcore/rules/governance/health_monitor.py`。
- 治理内容：将历史治理健康监控中 `service.get_metrics()` 附加指标读取失败隔离 1 处兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性类异常；顺手修正同文件既有导入排序。
- 保留范围：监控主循环、单服务健康检查外层、自动恢复、restart/reset/custom recovery 等生命周期或外部回调边界继续保留。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/contracts/test_data_migration_contract.py tests/zservices/governance/test_data_operation_service_adapter.py tests/integration/test_data_operation_service_unified.py tests/migration/integration/test_core_services_migration_integration.py::TestCoreServicesMigrationIntegration::test_service_health_monitoring_integration tests/contracts/test_share_governance.py` 34 passed。
- 最新统计：`zservices=717 / zcore=99 / zinfra=175`，合计 991。
- 候选池同步：中风险候选池中 `zcore/rules/governance/health_monitor.py` 的 322 已标记完成，235/266/495/527/547/566 按监控主循环、健康检查外层、恢复或外部回调边界暂缓。

### 5.31 第 232 批：DataOperationService 数据状态只读查询兜底收窄

- 范围：`zservices/data/data_operation_service.py`。
- 治理内容：将 `check_data_status()` 数据状态只读查询失败回退 1 处兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性类异常。
- 保留范围：股票列表获取、下载触发、增量/全量任务启动、任务停止、析构清理和服务编排主流程兜底继续保留；不改变数据下载主链或任务调度行为。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 34 passed。
- 最新统计：`zservices=717 / zcore=99 / zinfra=175`，合计 991。
- 候选池同步：中风险候选池中 `data_operation_service.py` 的 181 已标记完成，213/254/311/365/459/517/593 继续按主链、生命周期或析构边界保留/暂缓。

### 5.32 第 233 批：DataOperationService 操作历史只读查询兜底收窄

- 范围：`zservices/data/data_operation_service_orchestration_mixin.py`。
- 治理内容：将 `get_operation_history()` Mongo 审计日志只读查询失败返回空列表 1 处兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性类异常。
- 保留范围：统一下载触发和真实数据编排主流程不改；Mongo 审计日志不可用仍只影响历史 readout，不影响下载或正式数据源。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 34 passed。
- 最新统计：`zservices=717 / zcore=99 / zinfra=175`，合计 991。
- 候选池同步：中风险候选池中 `data_operation_service_orchestration_mixin.py` 的 710 已标记完成。

### 5.33 第 234 批：多数据类型缺口分析失败报告兜底收窄

- 范围：`zservices/data/data_operation_service_orchestration_mixin.py`。
- 治理内容：将多数据类型缺口分析中单数据类型失败隔离与外层错误报告 2 处兜底收窄到导入 / 运行时 / IO / 类型 / 取值 / 键访问 / 属性类异常。
- 保留范围：该入口只生成缺口分析与建议报告，不直接执行下载；真实下载触发和数据落盘主链不改。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 34 passed。
- 最新统计：`zservices=717 / zcore=99 / zinfra=175`，合计 991。
- 候选池同步：中风险候选池中 `data_operation_service_orchestration_mixin.py` 的 364/410 已标记完成。

### 5.34 第 235 批：统一数据编排兼容报告兜底收窄

- 范围：`zservices/data/data_operation_service_orchestration_mixin.py`。
- 治理内容：将 `orchestrate_unified_data_analysis_and_download()` 兼容分析入口外层失败报告 1 处兜底收窄到导入 / 运行时 / IO / 类型 / 取值 / 键访问 / 属性类异常。
- 保留范围：该兼容入口返回分析与下载需求摘要；不改变正式下载执行、数据源、schema、调度或 latest/history/manifest。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 34 passed。
- 最新统计：`zservices=717 / zcore=99 / zinfra=175`，合计 991。
- 候选池同步：中风险候选池中 `data_operation_service_orchestration_mixin.py` 的 628 已标记完成，197 按统一下载触发主流程失败报告边界暂缓。

### 5.35 第 236 批：AppConfig 依赖验证兜底收窄

- 范围：`zinfra/app_config.py`。
- 治理内容：将 `_validate_dependencies()` 回退依赖解析循环中单服务 resolve 失败统计 1 处兜底收窄到运行时 / 类型 / 取值 / 键访问 / 属性类异常。
- 保留范围：应用初始化外层、bootstrap 服务注册、服务获取 fail-fast 仍保持原语义；不改变 DI 注册、容器实例、服务创建或正式消费者。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/core/test_app_config.py tests/contracts/test_indicator_service_contract.py tests/unit/test_imports.py tests/core/test_circular_import.py tests/unit/test_bootstrap_seed_policy.py` 43 passed。
- 最新统计：`zservices=717 / zcore=92 / zinfra=173`，合计 982。
- 候选池同步：中风险候选池外完成工具层配置验证点；`app_config.py` 其余初始化 / 注册 / 获取服务 fail-fast 边界继续保留。

### 5.36 第 237 批：UnifiedMapper 批量映射与健康检查兜底收窄

- 范围：`zcore/mapping/unified_mapper.py`。
- 治理内容：将批量数据映射、批量市场状态映射、配置/字段/市场/阈值组件健康检查 6 处辅助兜底收窄到类型 / 取值 / 键访问 / 属性 / 运行时类异常。
- 保留范围：字段映射主接口、配置更新和具体映射器实现不改；该批只影响映射管理器的批量兼容返回与健康摘要。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 43 passed。
- 最新统计：`zservices=717 / zcore=92 / zinfra=173`，合计 982。
- 候选池同步：中风险候选池外完成 `unified_mapper.py` 工具辅助点；后续如继续治理映射层，需优先区分主映射 fail-fast 与批量 best-effort。

### 5.37 第 238 批：FeedbackAnalyzer 审计日志只读读取兜底收窄

- 范围：`zcore/evaluation/feedback_analyzer.py`。
- 治理内容：将审计日志文件只读加载失败隔离 1 处兜底收窄到 IO / 编码 / JSON 解析异常。
- 保留范围：只读日志分析不改变评估主链、交易行为、模型产物或正式读写路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 43 passed。
- 最新统计：`zservices=717 / zcore=92 / zinfra=173`，合计 982。
- 候选池同步：中风险候选池外完成评估辅助日志读取点；`model_comparator.py` 的外部 evaluator 回调失败隔离暂缓。

### 5.38 第 239 批：bootstrap seed 配置读取兜底收窄

- 范围：`zinfra/bootstrap_seed_policy.py`。
- 治理内容：将启动阶段从统一配置读取全局随机种子失败后回退 `42` 的兜底 1 处收窄到导入 / 运行时 / 类型 / 取值 / 属性类异常。
- 保留范围：环境变量 `TRAD_GLOBAL_SEED` 优先级不改；配置不可用仍显式 warning 后回退，不改变训练、模型产物或调度语义。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/unit/test_bootstrap_seed_policy.py` passed；汇总相关 pytest 43 passed。
- 最新统计：`zservices=717 / zcore=92 / zinfra=173`，合计 982。
- 候选池同步：中风险候选池外完成启动配置读取辅助点。

### 5.39 第 240 批：TribeManager 只读查询与统计兜底收窄

- 范围：`zcore/rules/governance/tribe_manager.py`。
- 治理内容：将健康检查、环境性能读取、性能排名、稳定性分数、部落信息读取、按类型列出、最佳部落查询等 8 处只读/统计辅助兜底收窄到运行时 / 类型 / 取值 / 键访问 / 属性 / 零除类异常。
- 保留范围：创建部落、注册策略、更新性能等会改变内部状态的主流程失败边界继续保留。
- 验证：Docker/app `ruff` passed，`py_compile` passed，`pytest -q -o addopts='' -p no:cov tests/contracts/test_tribe_manager_contract.py tests/unit/test_imports.py` passed；汇总相关 pytest 182 passed。
- 最新统计：`zservices=717 / zcore=67 / zinfra=167`，合计 951。
- 候选池同步：中风险候选池外完成 `tribe_manager.py` 只读/统计辅助点；其余状态写入点暂缓。

### 5.40 第 241 批：MarketEnv feature engineering 特征抽取回退兜底收窄

- 范围：`zcore/market_env/feature_engineering.py`。
- 治理内容：将技术指标、波动率、成交量、板块热度、宏观特征抽取默认回退 6 处兜底收窄到 pandas/numpy 常见运行时 / 类型 / 取值 / 键访问 / 索引 / 属性类异常。
- 保留范围：不改变特征字段、模型输入 schema、模型产物、MarketEnvJudge 正式接线；仅限制特征抽取失败后默认特征回退的异常类型。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 55 passed；`tests/unit/test_market_env_judge.py` 仍有既有失败，失败点在缺 `trade_date` 和旧私有方法契约，不属于本轮文件改动。
- 最新统计：`zservices=717 / zcore=67 / zinfra=167`，合计 951。
- 候选池同步：中风险候选池外完成 `feature_engineering.py` 特征抽取回退点。

### 5.41 第 242 批：MarketEnvTrader 适配器只读分析兜底收窄

- 范围：`zcore/adapters/market_env_trader_adapter.py`。
- 治理内容：将市场环境读取、趋势分析、趋势强度、波动率 4 处适配层只读回退兜底收窄到运行时 / 类型 / 取值 / 键访问 / 属性类异常。
- 保留范围：不改变 MarketStateProvider 接线、正式 MarketEnvJudge 语义或交易行为。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 55 passed；汇总相关 pytest 182 passed。
- 最新统计：`zservices=717 / zcore=67 / zinfra=167`，合计 951。
- 候选池同步：中风险候选池外完成 `market_env_trader_adapter.py` 适配层只读点。

### 5.42 第 243 批：reward_functions 纯数值转换兜底收窄

- 范围：`zcore/evaluation/reward_functions.py`。
- 治理内容：将 `_as_sequence()` 与 `_get_metric()` 中 3 处纯 `float()` 转换兜底收窄到类型 / 取值 / 溢出异常。
- 保留范围：不改变奖励函数接口、权重、聚合逻辑或训练主流程。
- 验证：Docker/app `ruff` passed，`py_compile` passed，reward 契约/单测 70 passed；汇总相关 pytest 182 passed。
- 最新统计：`zservices=717 / zcore=67 / zinfra=167`，合计 951。
- 候选池同步：中风险候选池外完成 reward 纯转换点。

### 5.43 第 244 批：reward_factory 配置解析兜底收窄

- 范围：`zcore/evaluation/reward_factory.py`。
- 治理内容：将 `_as_float()` 与 `_as_trader_types()` 中 2 处配置解析兜底收窄到类型 / 取值 / 溢出异常。
- 保留范围：不改变奖励函数创建策略、默认权重、preset 或 registry 语义。
- 验证：Docker/app `ruff` passed，`py_compile` passed，reward 契约/单测 70 passed。
- 最新统计：`zservices=717 / zcore=67 / zinfra=167`，合计 951。
- 候选池同步：中风险候选池外完成 reward_factory 配置解析点。

### 5.44 第 245 批：reward_factory registry 构建兜底收窄

- 范围：`zcore/evaluation/reward_factory.py`。
- 治理内容：将从 preset/configs 创建 reward registry 时单函数配置失败隔离 2 处兜底收窄到类型 / 取值 / 键访问 / 属性异常。
- 保留范围：只影响单项配置失败后的跳过记录；不改变成功函数注册和 reward 计算。
- 验证：Docker/app `ruff` passed，`py_compile` passed，reward 契约/单测 70 passed；汇总相关 pytest 182 passed。
- 最新统计：`zservices=717 / zcore=67 / zinfra=167`，合计 951。
- 候选池同步：中风险候选池外完成 reward_factory registry 构建隔离点。

### 5.45 第 246 批：AppConfig 跨层组合根 best-effort 注册兜底收窄

- 范围：`zinfra/app_config.py`。
- 治理内容：将 `register_market_env_judge` 与 `register_indicator_calculator` 两处 optional 组合根注册失败兜底收窄到导入 / 运行时 / 类型 / 取值 / 属性异常。
- 保留范围：应用初始化外层、bootstrap 主流程、服务获取 fail-fast 边界继续保留。
- 验证：Docker/app `ruff` passed，`py_compile` passed，AppConfig/DI 相关 pytest 32 passed；汇总相关 pytest 182 passed。
- 最新统计：`zservices=717 / zcore=67 / zinfra=167`，合计 951。
- 候选池同步：更新 `app_config.py` 79/205 为完成；91/220/266/291 继续按初始化、注册或服务获取 fail-fast 边界暂缓。

### 5.46 第 247 批：ServiceBootstrap 跨层服务注册 best-effort 兜底收窄

- 范围：`zinfra/di/service_bootstrap.py`。
- 治理内容：将跨层服务/技术指标注册 best-effort 入口 1 处兜底收窄到导入 / 运行时 / 类型 / 取值 / 属性异常。
- 保留范围：不改变 DI 容器、服务注册成功路径或正式消费者；失败仍按启动期兼容策略不阻断。
- 验证：Docker/app `ruff` passed，`py_compile` passed，AppConfig/DI 相关 pytest 32 passed。
- 最新统计：`zservices=717 / zcore=67 / zinfra=167`，合计 951。
- 候选池同步：中风险候选池外完成 service_bootstrap 跨层 optional 注册点。

### 5.47 第 248 批：ServiceBootstrap 指标占位注册兜底收窄

- 范围：`zinfra/di/service_bootstrap.py`。
- 治理内容：将指标计算器是否已注册探测与占位注册 best-effort 2 处兜底收窄到运行时 / 类型 / 取值 / 属性异常。
- 保留范围：不覆盖已注册真实实现的语义不变；占位注册失败仍不阻断 bootstrap。
- 验证：Docker/app `ruff` passed，`py_compile` passed，AppConfig/DI 相关 pytest 32 passed；汇总相关 pytest 182 passed。
- 最新统计：`zservices=717 / zcore=67 / zinfra=167`，合计 951。
- 候选池同步：中风险候选池外完成指标占位注册点。

### 5.48 第 249 批：ContainerScope dispose 资源释放兜底收窄

- 范围：`zinfra/di/container.py`。
- 治理内容：将 scoped instance `dispose()` 释放阶段 best-effort 隔离 1 处兜底收窄到运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：不改变 DI 注册、解析、实例创建、生命周期 scope 语义；只限制释放阶段忽略异常的范围。
- 验证：Docker/app `ruff` passed，`py_compile` passed，DI/AppConfig 相关 pytest 56 passed；汇总相关 pytest 182 passed。
- 最新统计：`zservices=717 / zcore=67 / zinfra=167`，合计 951。
- 候选池同步：中风险候选池外完成 DI scope 释放辅助点。
- `git diff --check`：本轮文件范围 passed；全局 `git diff --check` 当前被非本轮 `fix-jiaqiang-2.md:341` trailing whitespace 阻断，本轮未修改该文件。

### 5.49 第 250 批：Bayes posterior 纯数值转换兜底收窄

- 范围：`zcore/position_sizing/bayes_posterior.py`。
- 治理内容：将 `_try_float()` 的纯 `float()` 转换兜底收窄到类型 / 取值 / 溢出异常；同步修正既有 ruff 命名与 `Iterable` 导入问题。
- 保留范围：不改变 posterior 公式、输出字段、仓位行为或模型产物。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 85 passed / 4 skipped。
- 最新统计：`zservices=714 / zcore=53 / zinfra=166`，合计 933。
- 候选池同步：中风险候选池外完成 position_sizing 纯转换点。

### 5.50 第 251 批：Sizer engines 可选事件类导入兜底收窄

- 范围：`zcore/position_sizing/sizer_engines.py`。
- 治理内容：将 `_load_event_class()` 的可选模块导入失败兜底从 `Exception` 收窄到 `ImportError`。
- 保留范围：不改变事件适配、仓位 sizing 策略或正式交易行为。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 85 passed / 4 skipped。
- 最新统计：`zservices=714 / zcore=53 / zinfra=166`，合计 933。
- 候选池同步：中风险候选池外完成 sizer optional import 点。

### 5.51 第 252 批：RiskParity 波动率辅助转换兜底收窄

- 范围：`zcore/position_sizing/sizer_engines.py`。
- 治理内容：将波动率辅助计算失败回退收窄到运行时 / 类型 / 取值 / 键访问 / 下标 / 属性异常。
- 保留范围：仅影响单项辅助值无法计算时返回 `nan` 的隔离范围；不改变成功路径的权重计算。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 85 passed / 4 skipped。
- 最新统计：`zservices=714 / zcore=53 / zinfra=166`，合计 933。
- 候选池同步：中风险候选池外完成 RiskParity 辅助转换点。

### 5.52 第 253 批：SecretProvider 可选 dotenv 导入兜底收窄

- 范围：`zinfra/config/secret_provider.py`。
- 治理内容：将 optional `dotenv` 依赖导入失败兜底从 `Exception` 收窄到 `ImportError`。
- 保留范围：缺少可选依赖时仍使用空实现；不改变 secret 读取、校验或配置语义。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 85 passed / 4 skipped。
- 最新统计：`zservices=714 / zcore=53 / zinfra=166`，合计 933。
- 候选池同步：中风险候选池外完成 secret_provider optional import 点。

### 5.53 第 254 批：ServiceGovernanceFactory 审计日志降级兜底收窄

- 范围：`zcore/rules/governance/service_factory.py`。
- 治理内容：将工厂初始化、服务创建成功、服务创建失败 3 处审计日志 best-effort 降级兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：不改变服务创建主流程；审计日志失败仍降级到本地 warning。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 85 passed / 4 skipped。
- 最新统计：`zservices=714 / zcore=53 / zinfra=166`，合计 933。
- 候选池同步：更新 `zcore/rules/governance/service_factory.py` 94/139/160 为完成。

### 5.54 第 255 批：ServiceGovernanceFactory 注册注销隔离兜底收窄

- 范围：`zcore/rules/governance/service_factory.py`。
- 治理内容：将 auto_register、显式 register、unregister 3 处注册表操作失败隔离收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：不改变成功注册、实例创建或注销成功路径；失败仍返回原有降级语义。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 85 passed / 4 skipped。
- 最新统计：`zservices=714 / zcore=53 / zinfra=166`，合计 933。
- 候选池同步：更新 `zcore/rules/governance/service_factory.py` 203/254/270 为完成。

### 5.55 第 256 批：ServiceGovernanceFactory 配置与只读摘要兜底收窄

- 范围：`zcore/rules/governance/service_factory.py`。
- 治理内容：将服务配置读取、服务获取、服务列表、健康摘要、批量健康检查 5 处只读/配置回退兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：不改变 registry 数据结构、服务实例生命周期或健康检查成功路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 85 passed / 4 skipped。
- 最新统计：`zservices=714 / zcore=53 / zinfra=166`，合计 933。
- 候选池同步：更新 `zcore/rules/governance/service_factory.py` 408 附近只读辅助点为完成；创建统一数据下载适配器失败透传边界继续保留。

### 5.56 第 257 批：EnhancedRewardMechanism 只读上下文/分解兜底收窄

- 范围：`zcore/evaluation/enhanced_reward_mechanism.py`。
- 治理内容：将 `_build_context_from_args()` 参数解析回退与 legacy breakdown 诊断分解 2 处兜底收窄到类型 / 取值 / 键访问 / 下标 / 属性类异常。
- 保留范围：不改变 reward 函数执行、权重、聚合结果或训练主流程；legacy reward 函数调用隔离继续保留。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 85 passed / 4 skipped。
- 最新统计：`zservices=714 / zcore=53 / zinfra=166`，合计 933。
- 候选池同步：中风险候选池外完成 enhanced reward 只读诊断点。

### 5.57 第 258 批：RL environment factory 配置探测/向量化兜底收窄

- 范围：`zcore/evaluation/rl_environment_factory.py`。
- 治理内容：将 `allow_mock_data` 配置探测与 `DummyVecEnv` 向量化 best-effort 回退 2 处兜底收窄到类型 / 取值 / 属性 / 运行时异常。
- 保留范围：不改变 mock 数据 opt-in、真实环境 fail-fast 或训练入口；创建交易环境外层失败边界继续保留。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 85 passed / 4 skipped。
- 最新统计：`zservices=714 / zcore=53 / zinfra=166`，合计 933。
- 候选池同步：中风险候选池外完成 RL 环境辅助配置点。

### 5.58 第 259 批：契约/角色/provider 只读解析兜底收窄

- 范围：`zcore/kernel/contracts.py`、`zservices/ai/ai_role_manager.py`、`zservices/providers/stock_behavior_provider.py`。
- 治理内容：将 DataContract 约束校验错误收集、AI role 数据类型解析、stock_behavior provider 索引转换/恢复 4 处兜底收窄到对应的类型 / 取值 / 键访问 / 属性异常。
- 保留范围：不改变契约成功校验、AI role 默认配置、stock_behavior 派生层读取或正式数据刷新；`cyq_feature_provider.py` 经 pytest 暴露既有精度断言后未纳入本批。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 85 passed / 4 skipped；本轮文件范围 `git diff --check` passed。
- 最新统计：`zservices=714 / zcore=53 / zinfra=166`，合计 933。
- 候选池同步：中风险候选池外完成契约/角色/provider 只读解析点。

### 5.59 第 260 批：DataIntegrityServiceImpl 主完整性检查包装收窄

- 范围：`zservices/adapters/data_integrity_service_impl.py`。
- 治理内容：将 `check_integrity()` 薄适配 fail-fast 包装兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：底层完整性检查仍失败透传；不改变数据目录读取、报告转换或修复策略。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 30 passed。
- 最新统计：`zservices=704 / zcore=53 / zinfra=166`，合计 923。
- 候选池同步：更新 `data_integrity_service_impl.py` 85 为完成。

### 5.60 第 261 批：DataIntegrityServiceImpl 文件完整性包装收窄

- 范围：`zservices/adapters/data_integrity_service_impl.py`。
- 治理内容：将 `check_file_integrity()` 的本地文件检查报告构建兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：文件缺失、目录误传、空文件的报告语义不变。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 30 passed。
- 最新统计：`zservices=704 / zcore=53 / zinfra=166`，合计 923。
- 候选池同步：更新 `data_integrity_service_impl.py` 146 为完成。

### 5.61 第 262 批：DataIntegrityServiceImpl 目录完整性包装收窄

- 范围：`zservices/adapters/data_integrity_service_impl.py`。
- 治理内容：将 `check_directory_integrity()` 的目录扫描报告构建兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：不改变目录递归扫描、空文件识别或报告状态计算。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 30 passed。
- 最新统计：`zservices=704 / zcore=53 / zinfra=166`，合计 923。
- 候选池同步：更新 `data_integrity_service_impl.py` 208 为完成。

### 5.62 第 263 批：DataIntegrityServiceImpl schema 校验包装收窄

- 范围：`zservices/adapters/data_integrity_service_impl.py`。
- 治理内容：将 `validate_data_schema()` 的最小 schema 校验报告构建兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：底层无统一 schema API 的 fail-fast 口径不变；不新增业务规则。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 30 passed。
- 最新统计：`zservices=704 / zcore=53 / zinfra=166`，合计 923。
- 候选池同步：更新 `data_integrity_service_impl.py` 243 为完成。

### 5.63 第 264 批：CatalogServiceImpl 创建快照包装收窄

- 范围：`zservices/adapters/catalog_service_impl.py`。
- 治理内容：将 `create_snapshot()` 的目录服务薄适配包装兜底收窄到运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：底层目录快照创建仍失败透传；不改变目录扫描、快照字段或删除语义。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 30 passed。
- 最新统计：`zservices=704 / zcore=53 / zinfra=166`，合计 923。
- 候选池同步：中风险候选池外完成 catalog adapter 创建快照包装点。

### 5.64 第 265 批：ServiceRegistry 单服务关闭隔离收窄

- 范围：`zservices/governance/service_factory.py`。
- 治理内容：将 `shutdown_all_services()` 中单服务 `shutdown()` 失败隔离收窄到运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：仍按 best-effort 继续关闭其他服务；不改变工厂关闭入口或服务生命周期成功路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 30 passed。
- 最新统计：`zservices=704 / zcore=53 / zinfra=166`，合计 923。
- 候选池同步：中风险候选池外完成 service registry 单服务关闭隔离点。

### 5.65 第 266 批：DataOrchestratorAdapter 健康检查包装收窄

- 范围：`zservices/governance/adapters/data_orchestrator_adapter.py`。
- 治理内容：将 `_perform_health_check()` 中编排器状态探测兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：编排器依赖缺失时的 degraded/unhealthy 读法不变；不触发真实下载或调度。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 30 passed。
- 最新统计：`zservices=704 / zcore=53 / zinfra=166`，合计 923。
- 候选池同步：更新 `data_orchestrator_adapter.py` 167 附近健康检查辅助点为完成。

### 5.66 第 267 批：DataOrchestratorAdapter 配置重载兜底收窄

- 范围：`zservices/governance/adapters/data_orchestrator_adapter.py`。
- 治理内容：将 `reload_config()` 的本地配置字典更新 / 可选初始化回退兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：显式注入的 `service_config` 仍是 SSOT；不改变下载编排和停止服务语义。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 30 passed。
- 最新统计：`zservices=704 / zcore=53 / zinfra=166`，合计 923。
- 候选池同步：更新 `data_orchestrator_adapter.py` 335 附近配置重载辅助点为完成。

### 5.67 第 268 批：ServiceGovernanceFactory 健康检查摘要包装收窄

- 范围：`zservices/governance/service_factory.py`。
- 治理内容：将 `perform_health_checks()` 的健康摘要读取和审计包装兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍审计后透传；不改变服务注册、创建或真实健康检查成功路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 30 passed。
- 最新统计：`zservices=704 / zcore=53 / zinfra=166`，合计 923。
- 候选池同步：更新 `zservices/governance/service_factory.py` 395 为完成。

### 5.68 第 269 批：DataOperationService 本地任务清理兜底收窄

- 范围：`zservices/data/data_operation_service.py`。
- 治理内容：将 `stop_task_manager_interface()` 的本地 `_running_tasks` 状态清理兜底收窄到运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：只影响接口层本地任务字典清理失败返回 `False` 的范围；不触发下载、不停止 scheduler、不改任务主链。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 30 passed；本轮文件范围 `git diff --check` passed。
- 最新统计：`zservices=704 / zcore=53 / zinfra=166`，合计 923。
- 候选池同步：更新 `data_operation_service.py` 459 附近本地任务清理点为完成。

### 5.69 第 270 批：DataOperationService 符号读取回退收窄

- 范围：`zservices/data/data_operation_service.py`。
- 治理内容：将 `get_stock_symbols()` 的只读符号服务读取失败回退收窄到导入 / 运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：不改变符号服务成功路径；下载触发、任务停止、析构清理宽兜底继续保留。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 64 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=154`，合计 902。
- 候选池同步：更新 `data_operation_service.py` 213 附近为完成。

### 5.70 第 271 批：zservices HealthMonitor 单服务健康检查隔离收窄

- 范围：`zservices/governance/health_monitor.py`。
- 治理内容：将 `_perform_health_checks()` 中单服务健康检查失败转 unhealthy 结果的兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：监控主循环、自动恢复、重启、reset、自定义恢复动作仍保留宽兜底。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 64 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=154`，合计 902。
- 候选池同步：更新 `zservices/governance/health_monitor.py` 254 附近为完成。

### 5.71 第 272 批：zservices HealthMonitor metrics 读取兜底收窄

- 范围：`zservices/governance/health_monitor.py`。
- 治理内容：将 `_check_service_health()` 中 `get_metrics()` 只读指标读取失败兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：服务自身 `check_health()`、生命周期恢复动作不纳入本批。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 64 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=154`，合计 902。
- 候选池同步：更新 `zservices/governance/health_monitor.py` 308 附近为完成。

### 5.72 第 273 批：zcore HealthMonitor 单服务健康检查隔离收窄

- 范围：`zcore/rules/governance/health_monitor.py`。
- 治理内容：将 `_perform_health_checks()` 中单服务健康检查失败转 unhealthy 结果的兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：监控主循环、自动恢复、重启、reset、自定义恢复动作仍保留宽兜底。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 64 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=154`，合计 902。
- 候选池同步：更新 `zcore/rules/governance/health_monitor.py` 266 附近为完成。

### 5.73 第 274 批：DataOperationServiceAdapter 初始化状态读取收窄

- 范围：`zservices/governance/adapters/data_operation_service_adapter.py`。
- 治理内容：将 `_initialize_service()` 的服务实例初始化状态读取失败兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：真实初始化调用、下载触发、任务停止、shutdown / `_perform_shutdown()` 生命周期边界继续保留。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 64 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=154`，合计 902。
- 候选池同步：更新 `data_operation_service_adapter.py` 110 附近为完成。

### 5.74 第 275 批：UnifiedSymbolService 股票池读取回退收窄

- 范围：`zservices/data/unified_symbol_service.py`。
- 治理内容：将 `stock_pool_manager.get_stock_pool()` 只读股票池读取失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回离线默认股票列表；不触发下载、不改变正式股票池成功路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 64 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=154`，合计 902。
- 候选池同步：中风险候选池外完成 unified symbol 股票池读取点。

### 5.75 第 276 批：UnifiedSymbolService 股票符号总回退收窄

- 范围：`zservices/data/unified_symbol_service.py`。
- 治理内容：将 `get_stock_symbols()` 外层只读符号构建回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：字段缺失、空股票池、ST 过滤的既有返回语义不变。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 64 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=154`，合计 902。
- 候选池同步：中风险候选池外完成 unified symbol 股票符号总回退点。

### 5.76 第 277 批：UnifiedSymbolService 指数符号回退收窄

- 范围：`zservices/data/unified_symbol_service.py`。
- 治理内容：将 `get_index_symbols()` 指数符号读取失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回默认指数列表；UniverseResolver 成功路径不变。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 64 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=154`，合计 902。
- 候选池同步：中风险候选池外完成 unified symbol 指数符号回退点。

### 5.77 第 278 批：UnifiedSymbolService 全符号聚合包装收窄

- 范围：`zservices/data/unified_symbol_service.py`。
- 治理内容：将 `get_all_symbols()` 的股票 + 指数聚合包装兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍包装为 `SymbolServiceError`；不改变单类符号读取逻辑。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 64 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=154`，合计 902。
- 候选池同步：中风险候选池外完成 unified symbol 聚合包装点。

### 5.78 第 279 批：UnifiedSymbolService 状态摘要兜底收窄

- 范围：`zservices/data/unified_symbol_service.py`。
- 治理内容：将 `get_service_status()` 中股票 / 指数计数读取和外层状态摘要失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：`health_check()` 经测试确认会被 patch 抛基础 `Exception`，本批恢复并保留宽兜底。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 64 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=154`，合计 902。
- 候选池同步：中风险候选池外完成 unified symbol 状态摘要点；记录 `health_check()` 测试确认保留。

### 5.79 第 280 批：UnifiedDataAccessService 注册类型读取收窄

- 范围：`zinfra/persistence/unified_data_access_service.py`。
- 治理内容：将 `get_registered_data_types()` 的治理注册表只读读取失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：`ImportError` 模块不可用回退继续单独保留；不初始化下载或真实数据刷新。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 64 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=154`，合计 902。
- 候选池同步：中风险候选池外完成 unified data access 注册类型读取点。

### 5.80 第 281 批：UnifiedDataAccessService 覆盖/治理摘要收窄

- 范围：`zinfra/persistence/unified_data_access_service.py`。
- 治理内容：将 `get_data_coverage_info()` 与 `get_governance_summary()` 的只读覆盖和治理摘要失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：初始化治理系统 `initialize_governance_system()` 暂不收窄，避免改变初始化/注册主流程失败边界。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 64 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=154`，合计 902。
- 候选池同步：中风险候选池外完成 unified data access 覆盖/摘要读取点。

### 5.81 第 282 批：UnifiedDataAccessService 状态/哈希辅助收窄

- 范围：`zinfra/persistence/unified_data_access_service.py`。
- 治理内容：将 `get_symbol_data_status()` 状态对象构建失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常；将 `_calculate_file_hash()` 文件读取失败回退收窄到 IO / 类型 / 取值异常。
- 保留范围：不改变索引刷新 TODO、不写入数据、不改变质量评分。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 64 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=154`，合计 902。
- 候选池同步：中风险候选池外完成 unified data access 状态/哈希辅助点。

### 5.82 第 283 批：BaseDataLoader 加载/重试/初始化包装收窄

- 范围：`zinfra/base/base_data_loader.py`。
- 治理内容：将 `load()`、`load_data()` 重试记录、`initialize()` 的包装兜底收窄到运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：抽象 `_load_from_source()` 成功路径、重试次数、失败后抛出 `DataLoaderError` 语义不变。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 64 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=154`，合计 902。
- 候选池同步：中风险候选池外完成基础加载器包装点。

### 5.83 第 284 批：EnhancedDataLoader 加载/重试包装收窄

- 范围：`zinfra/base/enhanced_data_loader.py`。
- 治理内容：将 `load()` 与 `_load_with_retry()` 的加载失败包装/重试记录兜底收窄到运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：缓存命中、缓存写入、重试次数、失败后 `DataLoaderError` 语义不变。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 64 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=154`，合计 902。
- 候选池同步：中风险候选池外完成增强加载器包装点。

### 5.84 第 285 批：DataLoaderImpl 指数/股票读取回退收窄

- 范围：`zinfra/persistence/data_loader_impl.py`。
- 治理内容：将 `get_index_data()` 与 `get_stock_data()` 的数据加载器薄适配失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：`load_stock_data()` 经测试确认 patch 会抛基础 `Exception` 并要求返回 `None`，继续保留宽兜底。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 64 passed；本轮文件范围 `git diff --check` passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=154`，合计 902。
- 候选池同步：中风险候选池外完成 data loader impl 读取回退点；记录 `load_stock_data()` 测试确认保留。

### 5.85 第 286 批：EnhancedDataManagerImpl 可用代码列表回退收窄

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将 `get_available_symbols()` 的只读可用代码列表读取失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回既有默认测试符号列表；构造期 DI fallback 不纳入本批。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 enhanced data manager 可用代码列表点。

### 5.86 第 287 批：EnhancedDataManagerImpl 数据范围摘要收窄

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将 `get_data_range()` 的只读数据范围摘要失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：缺数据仍返回 `not_found`；不触发下载或刷新。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 enhanced data manager 数据范围点。

### 5.87 第 288 批：EnhancedDataManagerImpl 最新交易日辅助收窄

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将 `get_latest_trading_date()` 的本地日期格式化回退收窄到运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：失败仍返回空日期二元组；不访问外部交易日历。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 enhanced data manager 日期辅助点。

### 5.88 第 289 批：EnhancedDataManagerImpl 股票数据薄适配回退收窄

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将 `get_stock_data()` 的日期转换和底层 `load_stock_data()` 薄适配失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None`；不改变底层 UnifiedDataManager 成功路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 enhanced data manager 股票读取薄适配点。

### 5.89 第 290 批：EnhancedDataManagerImpl 指数数据薄适配回退收窄

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将 `get_index_data()` 的日期转换和底层 `load_index_data()` 薄适配失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None`；不改变底层指数数据读取成功路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 enhanced data manager 指数读取薄适配点。

### 5.90 第 291 批：EnhancedDataManagerImpl 财务数据薄适配回退收窄

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将 `get_financial_data()` 的资金数据兼容读取失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None`；不新增财务数据源。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 enhanced data manager 财务读取薄适配点。

### 5.91 第 292 批：EnhancedDataManagerImpl 批量股票读取回退收窄

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将 `get_multiple_stocks_data()` 的批量股票读取失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回空字典；不改变单票读取成功路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 enhanced data manager 批量股票读取点。

### 5.92 第 293 批：EnhancedDataManagerImpl 批量指数读取回退收窄

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将 `get_batch_index_data()` 的批量指数读取失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回空字典；不触发下载或调度。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 enhanced data manager 批量指数读取点。

### 5.93 第 294 批：EnhancedDataManagerImpl 数据验证包装收窄

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将 `validate_data()` 的统一验证服务调用失败回退收窄到运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：失败仍返回 `False`；不改变验证服务成功结果。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 enhanced data manager 数据验证包装点。

### 5.94 第 295 批：EnhancedDataManagerImpl DataFrame 完整性兜底收窄

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将 `_validate_dataframe_integrity()` 的最小 DataFrame 检查兜底收窄到类型 / 取值 / 属性异常。
- 保留范围：空值、空表仍返回 `False`；不新增校验规则。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 enhanced data manager DataFrame 完整性辅助点。

### 5.95 第 296 批：EnhancedDataManagerImpl 验证服务读取收窄

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将 `get_validation_service()` 的验证服务引用读取失败回退收窄到运行时 / 类型 / 取值 / 属性异常。
- 保留范围：失败仍返回 `None`；不创建新验证服务。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 enhanced data manager 验证服务读取点。

### 5.96 第 297 批：EnhancedDataManagerImpl 数据完整性报告收窄

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将 `validate_data_integrity()` 的只读完整性报告失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：验证服务未配置仍返回 warning；不触发修复。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 enhanced data manager 完整性报告点。

### 5.97 第 298 批：EnhancedDataManagerImpl 缓存统计读取收窄

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将 `get_cache_stats()` 的缓存统计只读读取失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：`clear_cache()` 涉及状态改变，本批不收窄。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 enhanced data manager 缓存统计读取点。

### 5.98 第 299 批：EnhancedDataManagerImpl 健康检查摘要收窄

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将 `health_check()` 的底层管理器健康摘要读取失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 unhealthy 摘要；不改变底层管理器生命周期。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 enhanced data manager 健康摘要点。

### 5.99 第 300 批：EnhancedDataManagerImpl 通用数据读取包装收窄

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将 `get_data()` 的通用数据读取包装失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回空 DataFrame；保存入口和落盘入口不纳入本批。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 enhanced data manager 通用读取包装点。

### 5.100 第 301 批：UnifiedDataManagerIndicators 股票/指数读取包装收窄

- 范围：`zinfra/persistence/unified_data_manager_indicators_mixin.py`。
- 治理内容：将 `get_stock_data()` 与 `get_index_data()` 的日期转换和底层读取包装失败回退收窄到运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：失败仍返回 `None`；底层真实加载成功路径不变。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 unified data manager indicators 股票/指数读取包装点。

### 5.101 第 302 批：UnifiedDataManagerIndicators 可用符号列表收窄

- 范围：`zinfra/persistence/unified_data_manager_indicators_mixin.py`。
- 治理内容：将 `get_available_symbols()` 的本地目录只读扫描失败回退收窄到 IO / 类型 / 取值 / 属性异常。
- 保留范围：目录不存在仍返回空列表；不创建目录、不写文件。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 unified data manager indicators 可用符号扫描点。

### 5.102 第 303 批：UnifiedDataManagerIndicators 数据详情读取收窄

- 范围：`zinfra/persistence/unified_data_manager_indicators_mixin.py`。
- 治理内容：将 `get_data_info()` 外层文件 metadata 读取失败和内层 CSV 预读失败回退收窄到 IO / Unicode / 类型 / 取值 / 属性异常。
- 保留范围：文件不存在仍返回空字典；不加载完整数据、不写缓存。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 unified data manager indicators 数据详情读取点。

### 5.103 第 304 批：UnifiedDataManagerIndicators 技术指标添加包装收窄

- 范围：`zinfra/persistence/unified_data_manager_indicators_mixin.py`。
- 治理内容：将 `add_technical_indicators()` 外层添加指标失败回退收窄到运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：容器内可选指标服务探测和 calculator fallback 的内部宽兜底暂保留，避免改变可选插件语义。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：中风险候选池外完成 unified data manager indicators 指标添加包装点。

### 5.104 第 305 批：UnifiedDataManagerIndicators 导入噪音清理

- 范围：`zinfra/persistence/unified_data_manager_indicators_mixin.py`。
- 治理内容：清理该拆分文件中未使用的历史导入，并按 ruff 整理 import block。
- 保留范围：只改静态导入；不改变运行逻辑、数据读取或指标计算。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：作为第 301-304 批的静态验证配套完成。

### 5.105 第 306 批：EnhancedDataManagerImpl 导入排序清理

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：按 ruff 要求调整导入顺序，消除本轮验证阻断。
- 保留范围：只改静态导入；不改变薄适配逻辑。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 71 passed；本轮文件范围 `git diff --check` passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=133`，合计 881。
- 候选池同步：作为第 286-300 批的静态验证配套完成。

### 5.106 第 307 批：UnifiedDataManagerConfig 数据源配置读取收窄

- 范围：`zinfra/persistence/unified_data_manager_config_mixin.py`。
- 治理内容：将 `_get_data_sources_config()` 的统一数据源配置只读读取失败回退收窄到导入 / 运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：失败仍返回空配置；不改变数据源优先级成功路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成 UnifiedDataManagerConfig 配置读取点。

### 5.107 第 308 批：UnifiedDataManagerConfig Tushare loader 创建回退收窄

- 范围：`zinfra/persistence/unified_data_manager_config_mixin.py`。
- 治理内容：将 `_create_tushare_loader()` 的配置转 loader 辅助创建失败回退收窄到导入 / 运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None`；不触发下载、不改变 token 或外部网络语义。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成 Tushare loader 辅助创建点。

### 5.108 第 309 批：UnifiedDataManagerConfig DataLoaderFactory fallback 收窄

- 范围：`zinfra/persistence/unified_data_manager_config_mixin.py`。
- 治理内容：将 `_initialize()` 内 DataLoaderFactory 创建加载器失败回退收窄到导入 / 运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：失败仍设 `data_loader=None`；递归防护和 cache manager fail-fast 不变。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成 DataLoaderFactory fallback 点。

### 5.109 第 310 批：UnifiedDataManagerConfig 健康检查摘要收窄

- 范围：`zinfra/persistence/unified_data_manager_config_mixin.py`。
- 治理内容：将 `_perform_health_check()` 的子类健康摘要失败回退收窄到运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：失败仍写入 `health_check_error` 并标记 error；不改变生命周期。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成 UnifiedDataManagerConfig 健康摘要点。

### 5.110 第 311 批：UnifiedDataManagerConfig 指标服务探测收窄

- 范围：`zinfra/persistence/unified_data_manager_config_mixin.py`。
- 治理内容：将 `_init_technical_indicators()` 内容器指标服务探测失败回退收窄到导入 / 运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：可选指标服务未注册仍回退 adapter；不引入 zcore 反向依赖。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成指标服务探测点。

### 5.111 第 312 批：UnifiedDataManagerConfig 指标初始化总回退收窄

- 范围：`zinfra/persistence/unified_data_manager_config_mixin.py`。
- 治理内容：将 `_init_technical_indicators()` 外层指标初始化失败回退收窄到运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：失败仍使用 DummyIndicators；不改变正式数据读取。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成指标初始化总回退点。

### 5.112 第 313 批：UnifiedDataManagerIndicators SMA 计算回退收窄

- 范围：`zinfra/persistence/unified_data_manager_indicators_mixin.py`。
- 治理内容：将 `calculate_sma()` 中 calculator 调用失败回退收窄到运行时 / IO / 取值 / 属性异常，保留 `TypeError` 参数名兼容分支。
- 保留范围：失败仍返回空 Series；不改变成功计算。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成 SMA 辅助计算点。

### 5.113 第 314 批：UnifiedDataManagerIndicators EMA 计算回退收窄

- 范围：`zinfra/persistence/unified_data_manager_indicators_mixin.py`。
- 治理内容：将 `calculate_ema()` 中 calculator 调用失败和 `ewm()` 最小回退失败兜底收窄到运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：失败仍返回空 Series；参数名兼容分支不变。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成 EMA 辅助计算点。

### 5.114 第 315 批：UnifiedDataManagerIndicators RSI 计算回退收窄

- 范围：`zinfra/persistence/unified_data_manager_indicators_mixin.py`。
- 治理内容：将 `calculate_rsi()` 中 calculator 调用失败和本地 RSI 最小实现失败兜底收窄到运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：失败仍返回空 Series；不改变本地计算公式。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成 RSI 辅助计算点。

### 5.115 第 316 批：UnifiedDataManagerLoadStock 指标计算器探测收窄

- 范围：`zinfra/persistence/unified_data_manager_load_stock_mixin.py`。
- 治理内容：将 `_get_indicator_calculator()` 中两个可选指标 adapter 导入/探测失败兜底收窄到导入 / 运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：两个 adapter 均不可用时仍返回 `None`；不引入新依赖。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成 stock mixin 指标 calculator 探测点。

### 5.116 第 317 批：UnifiedDataManagerLoadStock legacy loader 回退收窄

- 范围：`zinfra/persistence/unified_data_manager_load_stock_mixin.py`。
- 治理内容：将 `load_stock_data()` 内 legacy `StockDataLoader` 兼容读取失败回退收窄到导入 / 运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：失败仍回退 `_load_from_source()`；主加载外层兜底暂不收窄。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成 stock legacy loader 回退点。

### 5.117 第 318 批：UnifiedDataManagerLoadStock CYQ 文件读取收窄

- 范围：`zinfra/persistence/unified_data_manager_load_stock_mixin.py`。
- 治理内容：将 `load_cyq_perf()` 的本地 CSV 读取失败回退收窄到 IO / Unicode / 类型 / 取值 / 属性异常。
- 保留范围：文件缺失、日期非法仍返回空 DataFrame；不触发下载。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成 CYQ 本地文件读取点。

### 5.118 第 319 批：UnifiedDataManagerLoadStock metadata 更新占位收窄

- 范围：`zinfra/persistence/unified_data_manager_load_stock_mixin.py`。
- 治理内容：将 `update_metadata()` 的兼容占位失败回退收窄到运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：该函数仍只记录 debug 并返回 True；不写 metadata。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成 metadata 占位点。

### 5.119 第 320 批：UnifiedDataManagerLoadFundIndex 时间窗口 fallback 收窄

- 范围：`zinfra/persistence/unified_data_manager_load_fund_index_mixin.py`。
- 治理内容：将 `get_fund_data()` 中配置化时间窗口计算失败 fallback 收窄到导入 / 运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍使用旧默认 lookback；不改变资金数据获取主路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成资金数据时间窗口 fallback 点。

### 5.120 第 321 批：UnifiedDataManagerLoadFundIndex loader 调用回退收窄

- 范围：`zinfra/persistence/unified_data_manager_load_fund_index_mixin.py`。
- 治理内容：将 `get_fund_data()` 中 Tushare loader 创建/调用失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None`；不改变缓存命中和成功数据缓存。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成资金数据 loader 调用点。

### 5.121 第 322 批：UnifiedDataManagerLoadFundIndex 批量资金读取收窄

- 范围：`zinfra/persistence/unified_data_manager_load_fund_index_mixin.py`。
- 治理内容：将 `get_fund_data_batch()` 与 `load_fund_pool_data()` 中单 symbol 失败隔离收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍按单 symbol 写 `None`；不影响其他 symbol。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成批量资金读取隔离点。

### 5.122 第 323 批：UnifiedDataManagerLoadFundIndex legacy index loader 回退收窄

- 范围：`zinfra/persistence/unified_data_manager_load_fund_index_mixin.py`。
- 治理内容：将 `load_index_data()` 内 legacy `IndexDataLoader` 兼容读取失败回退收窄到导入 / 运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：失败仍回退 `_load_from_source()`；主加载外层兜底暂不收窄。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成 index legacy loader 回退点。

### 5.123 第 324 批：UnifiedDataManagerLoadFundIndex CSV/板块只读读取收窄

- 范围：`zinfra/persistence/unified_data_manager_load_fund_index_mixin.py`。
- 治理内容：将 `import_from_csv()`、`load_sector_index()`、`load_sector_member()` 的本地 CSV 读取失败回退收窄到 IO / Unicode / 类型 / 取值 / 属性异常。
- 保留范围：失败仍返回空 DataFrame；不写文件。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成 CSV/板块只读读取点。

### 5.124 第 325 批：UnifiedDataManagerLoadFundIndex 日期型板块快照收窄

- 范围：`zinfra/persistence/unified_data_manager_load_fund_index_mixin.py`。
- 治理内容：将 `load_sector_daily()` 与 `_load_sector_date_based_snapshots()` 的逐文件 CSV 读取失败隔离收窄到 IO / Unicode / 类型 / 取值 / 属性异常。
- 保留范围：不可读单文件仍跳过；不改变 concat 和过滤逻辑。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成日期型板块快照读取点。

### 5.125 第 326 批：UnifiedDataManagerLoadFundIndex stock-sector 反查收窄

- 范围：`zinfra/persistence/unified_data_manager_load_fund_index_mixin.py`。
- 治理内容：将 `get_stock_sectors()` 的 DataFrame 字段/类型读取失败回退收窄到键访问 / 类型 / 取值 / 属性异常。
- 保留范围：失败仍返回空列表；不改变本地 sector member 读取。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 51 passed；本轮文件范围 `git diff --check` passed。
- 最新统计：`zservices=696 / zcore=52 / zinfra=106`，合计 854。
- 候选池同步：中风险候选池外完成 stock-sector 反查点。

### 5.126 第 327 批：GPTAssistant API 调用重试收窄

- 范围：`zservices/utils/ai_assistant.py`。
- 治理内容：将 `_call_api()` 的调用/响应解析失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None`；外部 OpenAI SDK 可能抛出的常规调用异常仍覆盖在运行时/IO路径内，不改变无 key / 无依赖时 fail-fast 返回。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 25 passed，导入烟测 passed。
- 最新统计：`zservices=687 / zcore=50 / zinfra=101`，合计 838。
- 候选池同步：中风险候选池外完成工具层 API 调用辅助点。

### 5.127 第 328 批：GPTAssistant 股票分析提示构造收窄

- 范围：`zservices/utils/ai_assistant.py`。
- 治理内容：将 `stock_analysis()` 的提示读取 / JSON 构造 / 响应处理失败回退收窄到类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None`；不改变 API 调用入口。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 25 passed，导入烟测 passed。
- 最新统计：`zservices=687 / zcore=50 / zinfra=101`，合计 838。
- 候选池同步：中风险候选池外完成工具层分析提示辅助点。

### 5.128 第 329 批：GPTAssistant 代码补全提示构造收窄

- 范围：`zservices/utils/ai_assistant.py`。
- 治理内容：将 `code_completion()` 的提示读取 / 响应处理失败回退收窄到类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None`；不改变代码生成外部调用语义。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 25 passed，导入烟测 passed。
- 最新统计：`zservices=687 / zcore=50 / zinfra=101`，合计 838。
- 候选池同步：中风险候选池外完成工具层代码补全辅助点。

### 5.129 第 330 批：GPTAssistant 代码解释提示构造收窄

- 范围：`zservices/utils/ai_assistant.py`。
- 治理内容：将 `code_explanation()` 的提示读取 / 响应处理失败回退收窄到类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None`；不改变外部 API 调用入口。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 25 passed，导入烟测 passed。
- 最新统计：`zservices=687 / zcore=50 / zinfra=101`，合计 838。
- 候选池同步：中风险候选池外完成工具层代码解释辅助点。

### 5.130 第 331 批：GPTAssistant bug 修复提示构造收窄

- 范围：`zservices/utils/ai_assistant.py`。
- 治理内容：将 `bug_fix()` 的提示读取 / 响应处理失败回退收窄到类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None`；不改变代码修复外部调用语义。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 25 passed，导入烟测 passed。
- 最新统计：`zservices=687 / zcore=50 / zinfra=101`，合计 838。
- 候选池同步：中风险候选池外完成工具层 bug 修复辅助点。

### 5.131 第 332 批：GPTAssistant 文档生成提示构造收窄

- 范围：`zservices/utils/ai_assistant.py`。
- 治理内容：将 `documentation()` 的提示读取 / 响应处理失败回退收窄到类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None`；不改变文档生成外部调用语义。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 25 passed，导入烟测 passed。
- 最新统计：`zservices=687 / zcore=50 / zinfra=101`，合计 838。
- 候选池同步：中风险候选池外完成工具层文档生成辅助点。

### 5.132 第 333 批：GPTAssistant 策略优化提示构造收窄

- 范围：`zservices/utils/ai_assistant.py`。
- 治理内容：将 `strategy_optimization()` 的 JSON 构造 / 提示读取 / 响应处理失败回退收窄到类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None`；不改变策略分析工具的外部 API 调用入口。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 25 passed，导入烟测 passed。
- 最新统计：`zservices=687 / zcore=50 / zinfra=101`，合计 838。
- 候选池同步：中风险候选池外完成工具层策略优化辅助点。

### 5.133 第 334 批：GPTAssistant 市场趋势提示构造收窄

- 范围：`zservices/utils/ai_assistant.py`。
- 治理内容：将 `market_trend_analysis()` 的 JSON 构造 / 提示读取 / 响应处理失败回退收窄到类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None`；不改变市场趋势分析工具调用入口。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 25 passed，导入烟测 passed。
- 最新统计：`zservices=687 / zcore=50 / zinfra=101`，合计 838。
- 候选池同步：中风险候选池外完成工具层市场趋势辅助点。

### 5.134 第 335 批：DataFieldMapper 字段映射包装收窄

- 范围：`zcore/mapping/data_field_mapper.py`。
- 治理内容：将 `map_fields()` 的映射规则读取 / DataFrame 字段标准化失败包装收窄到运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍包装为 `MappingError`；不改变映射成功路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 25 passed，导入烟测 passed。
- 最新统计：`zservices=687 / zcore=50 / zinfra=101`，合计 838。
- 候选池同步：中风险候选池外完成字段映射辅助点。

### 5.135 第 336 批：AppConfig market env 注册 best-effort 收窄

- 范围：`zinfra/app_config.py`。
- 治理内容：将 `register_market_env_judge()` 组合根注册失败的 best-effort 跳过收窄到导入 / 运行时 / 类型 / 取值 / 属性异常。
- 保留范围：失败仍仅 warning 后继续；不改变正式 DI 初始化主流程。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 25 passed，导入烟测 passed。
- 最新统计：`zservices=687 / zcore=50 / zinfra=101`，合计 838。
- 候选池同步：中风险候选池外完成组合根可选注册点。

### 5.136 第 337 批：AppConfig 初始化外层包装收窄

- 范围：`zinfra/app_config.py`。
- 治理内容：将 `initialize()` 外层 fail-fast 包装收窄到导入 / 运行时 / 类型 / 取值 / 属性异常。
- 保留范围：失败仍记录后抛出；不吞掉初始化真实错误。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 25 passed，导入烟测 passed。
- 最新统计：`zservices=687 / zcore=50 / zinfra=101`，合计 838。
- 候选池同步：中风险候选池外完成 DI 初始化包装点。

### 5.137 第 338 批：AppConfig service_bootstrap 注册包装收窄

- 范围：`zinfra/app_config.py`。
- 治理内容：将 `_register_services_via_bootstrap()` 的 bootstrap 导入 / 注册失败包装收窄到导入 / 运行时 / 类型 / 取值 / 属性异常。
- 保留范围：失败仍记录后抛出；不改变服务注册 fail-fast 语义。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 25 passed，导入烟测 passed。
- 最新统计：`zservices=687 / zcore=50 / zinfra=101`，合计 838。
- 候选池同步：中风险候选池外完成 bootstrap 注册包装点。

### 5.138 第 339 批：AppConfig 依赖验证包装收窄

- 范围：`zinfra/app_config.py`。
- 治理内容：将 `_validate_dependencies()` 中容器 resolve fallback 与外层依赖验证包装收窄到运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：缺依赖仍 fail-fast；不改变容器依赖验证口径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 25 passed，导入烟测 passed。
- 最新统计：`zservices=687 / zcore=50 / zinfra=101`，合计 838。
- 候选池同步：中风险候选池外完成 DI 依赖诊断点。

### 5.139 第 340 批：UnifiedDataAccessService 治理摘要错误报告收窄

- 范围：`zinfra/persistence/unified_data_access_service.py`。
- 治理内容：将治理注册数据类型、覆盖信息、初始化摘要、治理概览、symbol 状态和文件哈希的错误报告收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回错误摘要或空结果；不改变数据治理真实写入或正式数据访问。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 25 passed，导入烟测 passed。
- 最新统计：`zservices=687 / zcore=50 / zinfra=101`，合计 838。
- 候选池同步：中风险候选池外完成数据治理只读摘要点。

### 5.140 第 341 批：DataOrchestratorAdapter 状态/配置诊断收窄

- 范围：`zservices/governance/adapters/data_orchestrator_adapter.py`。
- 治理内容：将初始化、健康检查、支持类型查询、状态读取和配置 reload 的失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：下载编排和停止服务的宽兜底保留，因其包裹业务编排和生命周期边界。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 25 passed，导入烟测 passed；本轮文件范围 `git diff --check` passed。
- 最新统计：`zservices=687 / zcore=50 / zinfra=101`，合计 838。
- 候选池同步：中风险候选池外完成治理适配器只读状态点。

### 5.141 第 342 批：UnifiedDataDownloaderAdapter 健康检查诊断收窄 ✅

- 范围：`zservices/governance/adapters/unified_data_downloader_adapter.py`。
- 治理内容：将 `_perform_health_check()` 的 facade 初始化 / metrics / config 诊断失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：下载执行、gap 分析、shutdown 等主流程 / 生命周期宽兜底继续保留。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 49 passed。
- 最新统计：`zservices=678 / zcore=50 / zinfra=95`，合计 823。
- 候选池同步：中风险候选池外完成治理适配器只读健康摘要点。

### 5.142 第 343 批：UnifiedDataDownloaderAdapter 数据状态读取收窄 ✅

- 范围：`zservices/governance/adapters/unified_data_downloader_adapter.py`。
- 治理内容：将 `get_data_status()` 的 DataStatusChecker 只读状态读取失败收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍审计后抛出；不改变数据下载或正式数据写入。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 49 passed。
- 最新统计：`zservices=678 / zcore=50 / zinfra=95`，合计 823。
- 候选池同步：中风险候选池外完成下载治理适配器状态读取点。

### 5.143 第 344 批：ServiceGovernanceFactory 健康汇总包装收窄 ✅

- 范围：`zservices/governance/service_factory.py`。
- 治理内容：将 `perform_health_checks()` 外层健康汇总包装收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：服务创建、shutdown_all_services 等实例生命周期宽兜底继续保留。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 49 passed。
- 最新统计：`zservices=678 / zcore=50 / zinfra=95`，合计 823。
- 候选池同步：中风险候选池外完成服务治理健康汇总点。

### 5.144 第 345 批：AtomicFileWriter 提交失败包装收窄 ✅

- 范围：`zinfra/utils/atomic_file_writer.py`。
- 治理内容：将 `_atomic_commit()` 的 rename / backup restore 失败包装收窄到 IO / 运行时 / 类型 / 取值 / 属性异常。
- 保留范围：`open()` 上下文管理器中用户写入块抛出的任意异常仍保留宽兜底，用于清理临时文件并原样抛出。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 49 passed。
- 最新统计：`zservices=678 / zcore=50 / zinfra=95`，合计 823。
- 候选池同步：中风险候选池外完成工具层原子提交点。

### 5.145 第 346 批：AtomicFileWriter 静态原子写入包装收窄 ✅

- 范围：`zinfra/utils/atomic_file_writer.py`。
- 治理内容：将 `write_atomic()` 的编码 / 路径 / 原子替换失败包装收窄到 IO / 类型 / 取值 / ValidationError。
- 保留范围：失败仍清理临时文件并包装为 `ValidationError`；不改变成功写入路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 49 passed。
- 最新统计：`zservices=678 / zcore=50 / zinfra=95`，合计 823。
- 候选池同步：中风险候选池外完成工具层写文件辅助点。

### 5.146 第 347 批：ModelPersistenceFactory 创建失败包装收窄 ✅

- 范围：`zinfra/persistence/model_persistence_factory.py`。
- 治理内容：将 `create_persistence()` 外层实例创建失败包装收窄到持久化错误 / 运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍包装为 `ModelPersistenceError`；不改变 filesystem / MongoDB 成功创建路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 49 passed。
- 最新统计：`zservices=678 / zcore=50 / zinfra=95`，合计 823。
- 候选池同步：中风险候选池外完成持久化工厂创建包装点。

### 5.147 第 348 批：ModelPersistenceFactory 自动类型检测收窄 ✅

- 范围：`zinfra/persistence/model_persistence_factory.py`。
- 治理内容：将 `_determine_persistence_type()` 中 MongoDB 自动可用性检测失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：MongoDB 不可用仍回退 filesystem；不改变配置优先级。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 49 passed。
- 最新统计：`zservices=678 / zcore=50 / zinfra=95`，合计 823。
- 候选池同步：中风险候选池外完成持久化类型只读检测点。

### 5.148 第 349 批：ModelPersistenceFactory Mongo 可用性检测收窄 ✅

- 范围：`zinfra/persistence/model_persistence_factory.py`。
- 治理内容：将 `_is_mongodb_available()` 的可选依赖导入、Mongo ping、配置读取失败回退收窄到 `ImportError` / `PyMongoError` / IO / 运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：MongoDB 不可用仍返回 `False`；不改变 filesystem fallback。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 49 passed。
- 最新统计：`zservices=678 / zcore=50 / zinfra=95`，合计 823。
- 候选池同步：中风险候选池外完成可选 Mongo 检测点。

### 5.149 第 350 批：ModelPersistenceFactory 缓存清理关闭失败收窄 ✅

- 范围：`zinfra/persistence/model_persistence_factory.py`。
- 治理内容：将 `clear_cache()` 中缓存实例 `close()` 失败日志收窄到运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：缓存仍会清空；单实例关闭失败只记录 warning。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 49 passed。
- 最新统计：`zservices=678 / zcore=50 / zinfra=95`，合计 823。
- 候选池同步：中风险候选池外完成持久化缓存清理辅助点。

### 5.150 第 351 批：ModelPersistenceFactory 可用类型检测收窄 ✅

- 范围：`zinfra/persistence/model_persistence_factory.py`。
- 治理内容：将 `get_available_types()` 的 MongoDB 可选类型检测失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：filesystem 仍始终可用；MongoDB 不可用只 debug 记录。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 49 passed。
- 最新统计：`zservices=678 / zcore=50 / zinfra=95`，合计 823。
- 候选池同步：中风险候选池外完成持久化能力只读查询点。

### 5.151 第 352 批：BackgroundServiceManager 配置读取兜底收窄 ✅

- 范围：`zservices/services/background_service_manager.py`。
- 治理内容：将 `get_config()` 中统一配置读取失败回退收窄到导入 / 运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回空配置；不改变后台服务启动/停止行为。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 49 passed。
- 最新统计：`zservices=678 / zcore=50 / zinfra=95`，合计 823。
- 候选池同步：中风险候选池外完成后台服务配置读取点。

### 5.152 第 353 批：BackgroundServiceManager 默认服务配置解析收窄 ✅

- 范围：`zservices/services/background_service_manager.py`。
- 治理内容：将 `_register_default_services()` 单项配置解析 / 类型转换失败回退收窄到运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：坏配置项仍只记录并跳过；不影响其他服务配置项注册。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 49 passed。
- 最新统计：`zservices=678 / zcore=50 / zinfra=95`，合计 823。
- 候选池同步：中风险候选池外完成后台服务默认配置解析点。

### 5.153 第 354 批：BackgroundServiceManager 单服务健康状态检查收窄 ✅

- 范围：`zservices/services/background_service_manager.py`。
- 治理内容：将 `_check_service_health()` 的线程状态读取 / restart 计数字段访问失败收窄到运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：监控主循环、restart、start/stop 生命周期宽兜底继续保留。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 49 passed。
- 最新统计：`zservices=678 / zcore=50 / zinfra=95`，合计 823。
- 候选池同步：中风险候选池外完成后台服务健康状态只读点。

### 5.154 第 355 批：BackgroundServiceManager 服务注册状态写入收窄 ✅

- 范围：`zservices/services/background_service_manager.py`。
- 治理内容：将 `register_service()` 的重复判断 / 内存注册表写入失败回退收窄到运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `False`；不改变已注册服务生命周期。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 49 passed。
- 最新统计：`zservices=678 / zcore=50 / zinfra=95`，合计 823。
- 候选池同步：中风险候选池外完成后台服务注册辅助点。

### 5.155 第 356 批：BackgroundServiceManager 状态查询汇总收窄 ✅

- 范围：`zservices/services/background_service_manager.py`。
- 治理内容：将 `get_service_status()` 与 `get_all_services_status()` 的只读状态汇总失败回退收窄到运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None` 或 `{}`；不改变启动、停止、重启、shutdown 行为。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 49 passed。
- 最新统计：`zservices=678 / zcore=50 / zinfra=95`，合计 823。
- 候选池同步：中风险候选池外完成后台服务状态读板点。

### 5.156 第 357 批：DataDownloadWebService CYQ 本地建档判断收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将 `_plan_cyq_history_bootstrap_symbols()` 中 metadata 读取失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍按未建档处理；不触发下载、不改变正式数据写入。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 16 passed。
- 最新统计：`zservices=662 / zcore=50 / zinfra=95`，合计 807。
- 候选池同步：中风险候选池外完成下载 UI 辅助建档判断点。

### 5.157 第 358 批：DataDownloadWebService 活跃下载状态读取收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将 `get_active_data_download_runtime_status()` 的 scheduler inbox 只读状态读取失败收窄到导入 / 运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 UI error 状态；不改变 scheduler 任务或正式 request 消费入口。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 16 passed。
- 最新统计：`zservices=662 / zcore=50 / zinfra=95`，合计 807。
- 候选池同步：中风险候选池外完成 UI 活跃下载状态读板点。

### 5.158 第 359 批：DataDownloadWebService 当日更新告警 best-effort 收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将 `trigger_daily_update()` 中 facts-only alert 写入失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：真实当日下载主流程外层宽兜底继续保留；告警写入失败不阻断下载结果返回。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 16 passed。
- 最新统计：`zservices=662 / zcore=50 / zinfra=95`，合计 807。
- 候选池同步：中风险候选池外完成 facts-only 告警辅助点。

### 5.159 第 360 批：DataDownloadWebService CYQ 单日历史补齐诊断收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将 `download_single_day()` 中 CYQ 历史补齐诊断失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：单日真实下载失败隔离仍保留宽兜底；这里只治理 history_bootstrap 诊断字段构造。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 16 passed。
- 最新统计：`zservices=662 / zcore=50 / zinfra=95`，合计 807。
- 候选池同步：中风险候选池外完成 CYQ 诊断辅助点。

### 5.160 第 361 批：DataDownloadWebService raw coverage audit 生成收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将每日下载后的 raw snapshot coverage facts-only 审计生成失败回退收窄到导入 / 运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：coverage audit 失败仍只写入诊断字段；不阻断每日下载结果。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 16 passed。
- 最新统计：`zservices=662 / zcore=50 / zinfra=95`，合计 807。
- 候选池同步：中风险候选池外完成 raw coverage facts-only 审计点。

### 5.161 第 362 批：DataDownloadWebService 交易日读取 fallback 收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将 `repair_recent_stock_daily_snapshot_gaps()` 中 calendar 交易日读取失败 fallback 收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍进入本地 index_daily 只读推导 fallback；不改变修复下载入口。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 16 passed。
- 最新统计：`zservices=662 / zcore=50 / zinfra=95`，合计 807。
- 候选池同步：中风险候选池外完成近期缺口诊断日历读取点。

### 5.162 第 363 批：DataDownloadWebService 缺口提醒告警 best-effort 收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将近期 stock_daily 缺口 warning alert 写入失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：告警失败仍不阻断 detect-only / repair 诊断；不改变下载或落盘路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 16 passed。
- 最新统计：`zservices=662 / zcore=50 / zinfra=95`，合计 807。
- 候选池同步：中风险候选池外完成缺口修复 facts-only 告警点。

### 5.163 第 364 批：DataDownloadWebService symbol store 同步诊断收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将 required open-day repair 中 date snapshot 转 symbol store 的 best-effort 诊断失败收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：单个 snapshot 修复失败隔离仍按原逻辑记录；symbol store 同步失败只进入 attempt 诊断字段。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 16 passed。
- 最新统计：`zservices=662 / zcore=50 / zinfra=95`，合计 807。
- 候选池同步：中风险候选池外完成修复诊断辅助点。

### 5.164 第 365 批：DataDownloadWebService 修复后二次审计收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将 required open-day repair 后 raw snapshot 二次审计生成失败回退收窄到导入 / 运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：审计失败仍记录 warning；不改变已完成的修复尝试结果。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 16 passed。
- 最新统计：`zservices=662 / zcore=50 / zinfra=95`，合计 807。
- 候选池同步：中风险候选池外完成修复后 facts-only 审计点。

### 5.165 第 366 批：DataDownloadWebService 诊断 SSOT 写入 fallback 收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将 required open-day repair 诊断 SSOT 写入中 `AtomicFileWriter.write_text()` fallback 收窄到 IO / 运行时 / 类型 / 取值 / 属性异常。
- 保留范围：原子写失败仍回退普通 `write_text`；不改变正式 latest/history/manifest。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 16 passed。
- 最新统计：`zservices=662 / zcore=50 / zinfra=95`，合计 807。
- 候选池同步：中风险候选池外完成诊断 SSOT best-effort 写入点。

### 5.166 第 367 批：DataDownloadWebService 诊断 SSOT 外层写入收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将 required open-day repair 诊断 SSOT 外层写入失败回退收窄到 IO / 运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：写入失败只记录 `ssot_write.error`；不影响 repair 诊断返回。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 16 passed。
- 最新统计：`zservices=662 / zcore=50 / zinfra=95`，合计 807。
- 候选池同步：中风险候选池外完成诊断 SSOT 外层保护点。

### 5.167 第 368 批：DataDownloadWebService 诊断错误字段记录收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将诊断 SSOT 写入失败后再写 `diag["ssot_write"]["error"]` 的兜底收窄到运行时 / 类型 / 取值 / 键访问异常。
- 保留范围：该内层兜底仅防止诊断结构异常；不改变业务返回。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 16 passed。
- 最新统计：`zservices=662 / zcore=50 / zinfra=95`，合计 807。
- 候选池同步：中风险候选池外完成诊断结构保护点。

### 5.168 第 369 批：DataDownloadWebService 尾端缺口 error alert 收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将 required open-day 尾端缺口 error alert 写入失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：告警失败不改变 `partial/success` 判定；不改变任何下载或修复动作。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 16 passed。
- 最新统计：`zservices=662 / zcore=50 / zinfra=95`，合计 807。
- 候选池同步：中风险候选池外完成尾端缺口 facts-only 告警点。

### 5.169 第 370 批：DataDownloadWebService 下载历史 UI 错误记录收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将 `get_download_history()` 的 UI 下载历史读取失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回单条 `status=error` 记录，避免 UI 误判为“暂无记录”。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 16 passed。
- 最新统计：`zservices=662 / zcore=50 / zinfra=95`，合计 807。
- 候选池同步：中风险候选池外完成下载历史 UI 读板点。

### 5.170 第 371 批：DataDownloadWebService 初始下载元数据解析收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将 `check_need_initial_download()` 中单个数据类型 metadata JSON 读取 / 解析失败回退收窄到 IO / JSONDecodeError / 运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：单类型失败仍记录并继续检查其他类型；不触发下载动作。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 16 passed。
- 最新统计：`zservices=662 / zcore=50 / zinfra=95`，合计 807。
- 候选池同步：中风险候选池外完成初始下载需求只读元数据解析点。

### 5.171 第 372 批：DataDownloadWebService 初始下载需求外层诊断收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将 `check_need_initial_download()` 外层 UI 诊断失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍保守返回 `need_download=True` 且显式 `status=error`；不执行下载。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 16 passed。
- 最新统计：`zservices=662 / zcore=50 / zinfra=95`，合计 807。
- 候选池同步：中风险候选池外完成初始下载需求 UI 诊断点。

### 5.172 第 373 批：FileSystemModelPersistence SB3 zip 头读取收窄 ✅

- 范围：`zinfra/persistence/filesystem_model_persistence.py`。
- 治理内容：将 `_load_compressed_model()` 中 SB3 兼容分支读取 payload 头失败回退收窄到 IO / 运行时 / 类型 / 取值异常。
- 保留范围：模型保存 / 加载外层包装仍保持原语义；不改变模型产物 latest/history/manifest。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 39 passed。
- 最新统计：`zservices=655 / zcore=50 / zinfra=87`，合计 792。
- 候选池同步：中风险候选池外完成模型兼容读取辅助点。

### 5.173 第 374 批：FileSystemModelPersistence SB3 metadata 探测收窄 ✅

- 范围：`zinfra/persistence/filesystem_model_persistence.py`。
- 治理内容：将 SB3 zip payload 分支读取 metadata.algo 失败回退收窄到模型持久化错误 / IO / JSON / 类型 / 取值 / 键访问异常。
- 保留范围：缺 metadata.algo 仍 fail-fast 抛 `ModelPersistenceError`；不吞掉真实模型加载失败。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 39 passed。
- 最新统计：`zservices=655 / zcore=50 / zinfra=87`，合计 792。
- 候选池同步：中风险候选池外完成模型 metadata 兼容探测点。

### 5.174 第 375 批：FileSystemModelPersistence 模型列表 metadata 读取收窄 ✅

- 范围：`zinfra/persistence/filesystem_model_persistence.py`。
- 治理内容：将 `list_models()` 中单个 metadata 文件读取失败隔离收窄到 IO / JSON / 运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：坏 metadata 仍 warning 后跳过；不改变模型文件或版本指针。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 39 passed。
- 最新统计：`zservices=655 / zcore=50 / zinfra=87`，合计 792。
- 候选池同步：中风险候选池外完成模型列表只读查询点。

### 5.175 第 376 批：FileSystemModelPersistence 版本 metadata 读取收窄 ✅

- 范围：`zinfra/persistence/filesystem_model_persistence.py`。
- 治理内容：将 `get_model_versions()` 中单个版本 metadata 读取失败隔离收窄到模型持久化错误 / IO / JSON / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：坏版本 metadata 仍跳过；不改变模型版本清单文件。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 39 passed。
- 最新统计：`zservices=655 / zcore=50 / zinfra=87`，合计 792。
- 候选池同步：中风险候选池外完成模型版本只读查询点。

### 5.176 第 377 批：FileSystemModelPersistence 旧版本清理单项失败收窄 ✅

- 范围：`zinfra/persistence/filesystem_model_persistence.py`。
- 治理内容：将 `cleanup_old_versions()` 中单个旧版本删除失败隔离收窄到 IO / 运行时 / 类型 / 取值 / 属性异常。
- 保留范围：清理动作本身语义不变；单个失败仍 warning 后继续。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 39 passed。
- 最新统计：`zservices=655 / zcore=50 / zinfra=87`，合计 792。
- 候选池同步：中风险候选池外完成模型版本清理辅助点。

### 5.177 第 378 批：UnifiedDataManagerIndicators DI 指标服务解析收窄 ✅

- 范围：`zinfra/persistence/unified_data_manager_indicators_mixin.py`。
- 治理内容：将 `add_technical_indicators()` 中 `technical_indicators_service` 可选 DI 解析失败回退收窄到导入 / 运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：解析失败仍继续尝试本地 calculator；不引入 zinfra -> zcore 反向导入。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 39 passed。
- 最新统计：`zservices=655 / zcore=50 / zinfra=87`，合计 792。
- 候选池同步：中风险候选池外完成指标服务可选 DI 点。

### 5.178 第 379 批：UnifiedDataManagerIndicators calculator fallback 收窄 ✅

- 范围：`zinfra/persistence/unified_data_manager_indicators_mixin.py`。
- 治理内容：将 `_get_indicator_calculator()` fallback 调用失败回退收窄到运行时 / 类型 / 取值 / 属性异常。
- 保留范围：失败仍返回原始数据；不改变正式数据读取。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 39 passed。
- 最新统计：`zservices=655 / zcore=50 / zinfra=87`，合计 792。
- 候选池同步：中风险候选池外完成指标计算器可选 fallback 点。

### 5.179 第 380 批：TradingCalendarService Tushare 交易日读取收窄 ✅

- 范围：`zservices/trading/calendar_service.py`。
- 治理内容：将 `_get_from_tushare()` 外层 Tushare 交易日读取失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None` 并交由上层 fallback；不改变交易日历文件或下载行为。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 39 passed。
- 最新统计：`zservices=655 / zcore=50 / zinfra=87`，合计 792。
- 候选池同步：中风险候选池外完成交易日历可选源读取点。

### 5.180 第 381 批：TradingCalendarService Tushare 初始化收窄 ✅

- 范围：`zservices/trading/calendar_service.py`。
- 治理内容：将 `_init_tushare()` 的可选依赖导入 / token 初始化失败回退收窄到导入 / 运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：失败仍降级为无 Tushare；不改变本地日历优先口径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 39 passed。
- 最新统计：`zservices=655 / zcore=50 / zinfra=87`，合计 792。
- 候选池同步：中风险候选池外完成交易日历可选依赖初始化点。

### 5.181 第 382 批：CyqFeatureProvider 只读 CYQ 加载收窄 ✅

- 范围：`zservices/providers/cyq_feature_provider.py`。
- 治理内容：将 `prepare_range()` 中 `load_cyq_perf()` 只读加载失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回空特征；不触发隐式下载。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 39 passed。
- 最新统计：`zservices=655 / zcore=50 / zinfra=87`，合计 792。
- 候选池同步：中风险候选池外完成 CYQ 只读特征加载点。

### 5.182 第 383 批：CyqFeatureProvider 输入索引转换收窄 ✅

- 范围：`zservices/providers/cyq_feature_provider.py`。
- 治理内容：将 `attach_cyq_features_to_stock_df()` 中 stock_df index 转 DatetimeIndex 失败回退收窄到运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回原始 DataFrame；不改变交易计划生成行为。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 39 passed。
- 最新统计：`zservices=655 / zcore=50 / zinfra=87`，合计 792。
- 候选池同步：中风险候选池外完成 CYQ 特征附加输入转换点。

### 5.183 第 384 批：CyqFeatureProvider 原索引恢复收窄 ✅

- 范围：`zservices/providers/cyq_feature_provider.py`。
- 治理内容：将 `attach_cyq_features_to_stock_df()` 中附加特征后的原索引恢复失败回退收窄到运行时 / 类型 / 取值 / 属性异常。
- 保留范围：失败仍保留规范化索引结果；不触发下载或写盘。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 39 passed。
- 最新统计：`zservices=655 / zcore=50 / zinfra=87`，合计 792。
- 候选池同步：中风险候选池外完成 CYQ 输出索引恢复点。

### 5.184 第 385 批：StockBehavior asset index best-effort 收窄 ✅

- 范围：`zservices/data/stock_behavior_runtime.py`。
- 治理内容：将 `_refresh_stock_behavior_asset_index_best_effort()` 可选 Mongo asset index 写入失败回退收窄到导入 / 运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 skipped 诊断；不改变 stock_behavior daily / manifest / last pointer 写入语义。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 39 passed。
- 最新统计：`zservices=655 / zcore=50 / zinfra=87`，合计 792。
- 候选池同步：中风险候选池外完成派生层 asset index 可选同步点。

### 5.185 第 386 批：ServiceFactoryAdapter 创建包装收窄 ✅

- 范围：`zinfra/adapters/service_factory_adapter.py`。
- 治理内容：将 `create_service()` 的服务类构造失败包装收窄到配置错误 / 运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍包装为 `ServiceCreationError`；不改变已注册服务实例缓存。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 39 passed。
- 最新统计：`zservices=655 / zcore=50 / zinfra=87`，合计 792。
- 候选池同步：中风险候选池外完成 zinfra 服务工厂辅助包装点。

### 5.186 第 387 批：MongoCheckpointStore 检查点列表查询收窄 ✅

- 范围：`zservices/data/extensions/breakpoint_resume.py`。
- 治理内容：将 `MongoCheckpointStore.list_checkpoints()` 的只读检查点列表查询失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：保存、加载、删除检查点主动作宽兜底继续保留；列表查询失败仍返回空列表。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 39 passed。
- 最新统计：`zservices=655 / zcore=50 / zinfra=87`，合计 792。
- 候选池同步：中风险候选池外完成断点续传只读列表查询点。

### 5.187 本轮测试确认保留：UnifiedSymbolService health_check 宽兜底

- 范围：`zservices/data/unified_symbol_service.py`。
- 结论：`health_check()` 中 `StockPoolManagerFactory.get_instance()` monkeypatch 可抛基础 `Exception`，相关测试确认宽兜底是兼容契约。
- 处理：本轮不治理该处；保留 `except Exception`，避免破坏健康检查错误摘要语义。
- 验证：Docker/app 相关 pytest 39 passed。

### 5.188 第 388 批：DataOperationServiceAdapter 初始化失败包装收窄 ✅

- 范围：`zservices/governance/adapters/data_operation_service_adapter.py`。
- 治理内容：将 `_get_service()` 中 DataOperationService 延迟加载 / 构造 / 初始化状态检查失败收窄到导入 / 运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍记录初始化错误并包装为 `RuntimeError`；不改变真实数据操作服务成功初始化路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 44 passed。
- 最新统计：`zservices=650 / zcore=50 / zinfra=74`，合计 774。
- 候选池同步：中风险候选池完成治理适配器初始化包装点。

### 5.189 第 389 批：DataOperationServiceAdapter 任务停止透传收窄 ✅

- 范围：`zservices/governance/adapters/data_operation_service_adapter.py`。
- 治理内容：将 `stop_task_manager()` 的服务解析 / stop 调用失败审计后透传收窄到运行时 / 类型 / 取值 / 属性异常。
- 保留范围：失败仍审计后抛出；不改变任务停止语义。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 44 passed。
- 最新统计：`zservices=650 / zcore=50 / zinfra=74`，合计 774。
- 候选池同步：中风险候选池完成治理适配器停止包装点。

### 5.190 第 390 批：DataOperationServiceAdapter shutdown 引用释放收窄 ✅

- 范围：`zservices/governance/adapters/data_operation_service_adapter.py`。
- 治理内容：将 `_perform_shutdown()` 的内部引用释放 / audit 失败兜底收窄到运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：这里只释放适配器持有引用；不调用下载、任务或正式数据写入主链。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 44 passed。
- 最新统计：`zservices=650 / zcore=50 / zinfra=74`，合计 774。
- 候选池同步：中风险候选池完成治理适配器关闭辅助点。

### 5.191 第 391 批：DataOrchestratorAdapter 下载编排失败报告收窄 ✅

- 范围：`zservices/governance/adapters/data_orchestrator_adapter.py`。
- 治理内容：将 `download_data()` 外层失败报告收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回错误结果；不改变真实编排器成功路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 44 passed。
- 最新统计：`zservices=650 / zcore=50 / zinfra=74`，合计 774。
- 候选池同步：中风险候选池完成编排器适配器错误报告点。

### 5.192 第 392 批：DataOrchestratorAdapter stop 状态清理收窄 ✅

- 范围：`zservices/governance/adapters/data_orchestrator_adapter.py`。
- 治理内容：将 `stop()` 的治理状态清理 / audit 失败回退收窄到运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：只清理适配器内存状态；不触碰 scheduler 或下载主链。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 44 passed。
- 最新统计：`zservices=650 / zcore=50 / zinfra=74`，合计 774。
- 候选池同步：中风险候选池完成编排器适配器停止辅助点。

### 5.193 第 393 批：MongoDBModelPersistence 索引创建收窄 ✅

- 范围：`zinfra/persistence/mongodb_model_persistence.py`。
- 治理内容：将 `_ensure_indexes()` 的 MongoDB 索引创建失败 warning 收窄到持久化 / PyMongo / 运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：索引创建失败仍只记录 warning；不改变模型保存 / 加载主链。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 44 passed。
- 最新统计：`zservices=650 / zcore=50 / zinfra=74`，合计 774。
- 候选池同步：中风险候选池外完成 Mongo metadata 索引辅助点。

### 5.194 第 394 批：MongoDBModelPersistence 覆盖保存旧 GridFS 清理收窄 ✅

- 范围：`zinfra/persistence/mongodb_model_persistence.py`。
- 治理内容：将重复模型保存时旧 GridFS 文件 best-effort 清理失败收窄到持久化 / PyMongo / 运行时 / 类型 / 取值 / 键访问异常。
- 保留范围：清理失败仍 warning，不阻断后续 metadata 更新；不改变模型保存成功路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 44 passed。
- 最新统计：`zservices=650 / zcore=50 / zinfra=74`，合计 774。
- 候选池同步：中风险候选池外完成 Mongo 旧文件清理辅助点。

### 5.195 第 395 批：MongoDBModelPersistence exists 查询收窄 ✅

- 范围：`zinfra/persistence/mongodb_model_persistence.py`。
- 治理内容：将 `exists()` 的只读存在性查询失败回退收窄到持久化 / PyMongo / 运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `False`；不改变真实模型读取或删除语义。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 44 passed。
- 最新统计：`zservices=650 / zcore=50 / zinfra=74`，合计 774。
- 候选池同步：中风险候选池外完成 Mongo metadata 只读查询点。

### 5.196 第 396 批：MongoDBModelPersistence 删除前 GridFS 清理收窄 ✅

- 范围：`zinfra/persistence/mongodb_model_persistence.py`。
- 治理内容：将 `delete_model()` 中删除文档前 GridFS best-effort 清理失败收窄到持久化 / PyMongo / 运行时 / 类型 / 取值 / 键访问异常。
- 保留范围：清理失败仍 warning；不改变删除文档结果判断。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 44 passed。
- 最新统计：`zservices=650 / zcore=50 / zinfra=74`，合计 774。
- 候选池同步：中风险候选池外完成 Mongo 删除辅助清理点。

### 5.197 第 397 批：MongoDBModelPersistence 旧版本单项清理收窄 ✅

- 范围：`zinfra/persistence/mongodb_model_persistence.py`。
- 治理内容：将 `cleanup_old_versions()` 中单个旧版本删除失败隔离收窄到持久化 / 未找到 / PyMongo / 运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：单项失败仍 warning 并继续清理其他版本；不改变版本枚举和排序口径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 44 passed。
- 最新统计：`zservices=650 / zcore=50 / zinfra=74`，合计 774。
- 候选池同步：中风险候选池外完成 Mongo 版本清理辅助点。

### 5.198 第 398 批：FileSystemModelPersistence 备份失败收窄 ✅

- 范围：`zinfra/persistence/filesystem_model_persistence.py`。
- 治理内容：将 `_create_backup()` 的文件复制 best-effort 失败 warning 收窄到 IO / 运行时 / 类型 / 取值 / 属性异常。
- 保留范围：备份失败仍不阻断后续保存；不改变模型保存主链。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 44 passed。
- 最新统计：`zservices=650 / zcore=50 / zinfra=74`，合计 774。
- 候选池同步：中风险候选池外完成文件模型备份辅助点。

### 5.199 第 399 批：FileSystemModelPersistence metadata 读取包装收窄 ✅

- 范围：`zinfra/persistence/filesystem_model_persistence.py`。
- 治理内容：将 `get_model_metadata()` 的 JSON 文件读取失败包装收窄到 IO / JSON / 运行时 / 类型 / 取值异常。
- 保留范围：缺 metadata 仍按 `ModelNotFoundError` 透传；读取失败仍包装为 `ModelPersistenceError`。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 44 passed。
- 最新统计：`zservices=650 / zcore=50 / zinfra=74`，合计 774。
- 候选池同步：中风险候选池外完成文件模型 metadata 读取点。

### 5.200 第 400 批：FileSystemModelPersistence metadata 更新包装收窄 ✅

- 范围：`zinfra/persistence/filesystem_model_persistence.py`。
- 治理内容：将 `update_metadata()` 的读取 / 合并 / 写回失败包装收窄到持久化 / IO / JSON / 运行时 / 类型 / 取值 / 属性异常。
- 保留范围：缺 metadata 仍按 `ModelNotFoundError` 透传；写回失败仍包装为 `ModelPersistenceError`。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 44 passed。
- 最新统计：`zservices=650 / zcore=50 / zinfra=74`，合计 774。
- 候选池同步：中风险候选池外完成文件模型 metadata 更新点。

### 5.201 第 401 批：UnifiedDataManager fund 单表加载收窄 ✅

- 范围：`zinfra/persistence/unified_data_manager_load_fund_index_mixin.py`。
- 治理内容：将 `load_fund_data()` 的只读资金数据加载 / legacy fallback 失败回退收窄到导入 / 运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None`；不触发下载或写盘。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 44 passed。
- 最新统计：`zservices=650 / zcore=50 / zinfra=74`，合计 774。
- 候选池同步：中风险候选池外完成资金数据只读加载点。

### 5.202 第 402 批：UnifiedDataManager fund 聚合读取收窄 ✅

- 范围：`zinfra/persistence/unified_data_manager_load_fund_index_mixin.py`。
- 治理内容：将 `get_fund_data()` 的资金数据聚合读取 / 缓存写入前处理失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None`；不改变缓存命中和成功返回结构。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 44 passed。
- 最新统计：`zservices=650 / zcore=50 / zinfra=74`，合计 774。
- 候选池同步：中风险候选池外完成资金聚合读取点。

### 5.203 第 403 批：UnifiedDataManager index 加载收窄 ✅

- 范围：`zinfra/persistence/unified_data_manager_load_fund_index_mixin.py`。
- 治理内容：将 `load_index_data()` 的指数只读加载 / 预处理 / 指标附加失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None`；不改变指数文件或下载行为。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 44 passed。
- 最新统计：`zservices=650 / zcore=50 / zinfra=74`，合计 774。
- 候选池同步：中风险候选池外完成指数只读加载点。

### 5.204 第 404 批：UnifiedDataManager save_data 文件辅助收窄 ✅

- 范围：`zinfra/persistence/unified_data_manager_load_fund_index_mixin.py`。
- 治理内容：将兼容 `save_data()` 的目录创建 / parquet 或 csv 写入失败回退收窄到 IO / 类型 / 取值 / 属性异常。
- 保留范围：失败仍返回 `False`；不改变成功落盘路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 44 passed。
- 最新统计：`zservices=650 / zcore=50 / zinfra=74`，合计 774。
- 候选池同步：中风险候选池外完成兼容文件写入辅助点。

### 5.205 第 405 批：UnifiedDataManager export_to_csv 收窄 ✅

- 范围：`zinfra/persistence/unified_data_manager_load_fund_index_mixin.py`。
- 治理内容：将兼容 `export_to_csv()` 的目录创建 / CSV 写入失败回退收窄到 IO / Unicode / 类型 / 取值 / 属性异常。
- 保留范围：失败仍返回 `False`；不改变 CSV 成功导出口径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 44 passed。
- 最新统计：`zservices=650 / zcore=50 / zinfra=74`，合计 774。
- 候选池同步：中风险候选池外完成 CSV 导出辅助点。

### 5.206 第 406 批：MongoDBModelPersistence metadata 读取包装收窄 ✅

- 范围：`zinfra/persistence/mongodb_model_persistence.py`。
- 治理内容：将 `get_metadata()` 的 Mongo metadata 只读查询 / ObjectId 和 datetime 转换失败包装收窄到持久化 / PyMongo / 运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：缺模型仍由 `exists()` 和 `ModelNotFoundError` 处理；不改变模型数据加载。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 45 passed。
- 最新统计：`zservices=647 / zcore=46 / zinfra=63`，合计 756。
- 候选池同步：中风险候选池外完成 Mongo metadata 只读读取点。

### 5.207 第 407 批：MongoDBModelPersistence metadata 更新包装收窄 ✅

- 范围：`zinfra/persistence/mongodb_model_persistence.py`。
- 治理内容：将 `update_metadata()` 的 Mongo metadata 更新失败包装收窄到持久化 / PyMongo / 运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：缺模型仍按 `ModelNotFoundError` 处理；不改变 metadata 成功更新口径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 45 passed。
- 最新统计：`zservices=647 / zcore=46 / zinfra=63`，合计 756。
- 候选池同步：中风险候选池外完成 Mongo metadata 更新点。

### 5.208 第 408 批：MongoDBModelPersistence 删除失败包装收窄 ✅

- 范围：`zinfra/persistence/mongodb_model_persistence.py`。
- 治理内容：将 `delete_model()` 外层删除失败回退收窄到持久化 / 未找到 / PyMongo / 运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `False`；不改变删除成功判断。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 45 passed。
- 最新统计：`zservices=647 / zcore=46 / zinfra=63`，合计 756。
- 候选池同步：中风险候选池外完成 Mongo 删除包装点。

### 5.209 第 409 批：MongoDBModelPersistence list_models 查询包装收窄 ✅

- 范围：`zinfra/persistence/mongodb_model_persistence.py`。
- 治理内容：将 `list_models()` 的 filter 构造 / metadata 查询 / 字段转换失败包装收窄到持久化 / PyMongo / 运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍包装为 `ModelPersistenceError`；不改变查询条件和排序口径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 45 passed。
- 最新统计：`zservices=647 / zcore=46 / zinfra=63`，合计 756。
- 候选池同步：中风险候选池外完成 Mongo 模型列表查询点。

### 5.210 第 410 批：MongoDBModelPersistence 版本查询包装收窄 ✅

- 范围：`zinfra/persistence/mongodb_model_persistence.py`。
- 治理内容：将 `get_model_versions()` 的版本 regex 查询 / 字段转换失败包装收窄到持久化 / PyMongo / 运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍包装为 `ModelPersistenceError`；不改变版本排序和返回结构。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 45 passed。
- 最新统计：`zservices=647 / zcore=46 / zinfra=63`，合计 756。
- 候选池同步：中风险候选池外完成 Mongo 版本只读查询点。

### 5.211 第 411 批：MongoDBModelPersistence 旧版本清理外层包装收窄 ✅

- 范围：`zinfra/persistence/mongodb_model_persistence.py`。
- 治理内容：将 `cleanup_old_versions()` 外层版本查询 / 排序 / 清理统计失败包装收窄到持久化 / PyMongo / 运行时 / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍包装为 `ModelPersistenceError`；单项删除失败隔离口径不变。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 45 passed。
- 最新统计：`zservices=647 / zcore=46 / zinfra=63`，合计 756。
- 候选池同步：中风险候选池外完成 Mongo 旧版本清理外层点。

### 5.212 第 412 批：EnhancedDataManagerImpl UDM DI fallback 收窄 ✅

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将构造期通过 DI 获取 `UnifiedDataManager` 失败 fallback 收窄到导入 / 运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍回退直接构造 `UnifiedDataManager`；不改变成功注入路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 45 passed。
- 最新统计：`zservices=647 / zcore=46 / zinfra=63`，合计 756。
- 候选池同步：中风险候选池外完成增强数据管理器 DI fallback 点。

### 5.213 第 413 批：EnhancedDataManagerImpl cache manager DI fallback 收窄 ✅

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将构造期通过 DI 获取缓存管理器失败 fallback 收窄到导入 / 运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍置为无缓存管理器；不改变数据读取或写入路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 45 passed。
- 最新统计：`zservices=647 / zcore=46 / zinfra=63`，合计 756。
- 候选池同步：中风险候选池外完成增强数据管理器缓存 DI 点。

### 5.214 第 414 批：EnhancedDataManagerImpl clear_cache 收窄 ✅

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将 `clear_cache()` 的可选底层缓存清理失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `False`；不改变无缓存支持时返回 `True` 的兼容语义。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 45 passed。
- 最新统计：`zservices=647 / zcore=46 / zinfra=63`，合计 756。
- 候选池同步：中风险候选池外完成增强数据管理器缓存清理辅助点。

### 5.215 第 415 批：EnhancedDataManagerImpl store_data 兼容落盘包装收窄 ✅

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将 `store_data()` 的兼容落盘失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `False`；不改变 `_store_to_backend()` 成功路径或落盘参数过滤。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 45 passed。
- 最新统计：`zservices=647 / zcore=46 / zinfra=63`，合计 756。
- 候选池同步：中风险候选池外完成增强数据管理器兼容落盘点。

### 5.216 第 416 批：EnhancedDataManagerImpl save_data 包装收窄 ✅

- 范围：`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：将 `save_data()` 的兼容保存失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `False`；不改变底层 `save_data` 委托路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 45 passed。
- 最新统计：`zservices=647 / zcore=46 / zinfra=63`，合计 756。
- 候选池同步：中风险候选池外完成增强数据管理器保存辅助点。

### 5.217 第 417 批：ServiceGovernanceBase 健康摘要失败收窄 ✅

- 范围：`zservices/governance/service_base.py`。
- 治理内容：将 `check_health()` 的服务健康摘要失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 unhealthy 摘要；不改变初始化或 shutdown 生命周期。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 45 passed。
- 最新统计：`zservices=647 / zcore=46 / zinfra=63`，合计 756。
- 候选池同步：中风险候选池完成 zservices 治理服务健康摘要点。

### 5.218 第 418 批：zcore ServiceGovernanceBase 健康摘要失败收窄 ✅

- 范围：`zcore/rules/governance/service_base.py`。
- 治理内容：将 `check_health()` 的规则层服务健康摘要失败回退收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 unhealthy 摘要；不改变初始化或 shutdown 生命周期。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 45 passed。
- 最新统计：`zservices=647 / zcore=46 / zinfra=63`，合计 756。
- 候选池同步：中风险候选池完成 zcore 治理服务健康摘要点。

### 5.219 第 419 批：service_registration 可选 evolution monitor 收窄 ✅

- 范围：`zservices/bootstrap/service_registration.py`。
- 治理内容：将 `create_evolution_monitor()` 的可选 UI/治理服务导入与构造失败回退收窄到导入 / 运行时 / 类型 / 取值 / 属性异常。
- 保留范围：失败仍返回 `None` 由 UI 空态处理；不新增或覆盖 MarketEnvJudge 等正式能力。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 45 passed。
- 最新统计：`zservices=647 / zcore=46 / zinfra=63`，合计 756。
- 候选池同步：中风险候选池外完成可选 UI 治理服务注册点。

### 5.220 第 420 批：UnifiedDataDownloadCore 目标目录预检查收窄 ✅

- 范围：`zservices/data/core/unified_download_core.py`。
- 治理内容：将 `_ensure_target_parent_writable()` 的目标父目录创建失败包装收窄到 IO / 运行时 / 类型 / 取值异常。
- 保留范围：失败仍 fail-fast 为 `RuntimeError`；不改变真实下载、保存路径或数据写入。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 45 passed。
- 最新统计：`zservices=647 / zcore=46 / zinfra=63`，合计 756。
- 候选池同步：中风险候选池外完成下载前文件系统预检查点。

### 5.221 第 421 批：本轮 zinfra persistence metadata 辅助复核 ✅

- 范围：`zinfra/persistence/mongodb_model_persistence.py`、`zinfra/persistence/enhanced_data_manager_impl.py`。
- 治理内容：复核本轮 Mongo metadata 查询 / 版本枚举 / 兼容保存点均只改变异常类型捕获范围。
- 保留范围：模型保存、加载、序列化、反序列化主链宽兜底未改。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 45 passed。
- 最新统计：`zservices=647 / zcore=46 / zinfra=63`，合计 756。
- 候选池同步：中风险候选池外完成 persistence 辅助层批量复核。

### 5.222 第 422 批：本轮治理服务健康摘要复核 ✅

- 范围：`zservices/governance/service_base.py`、`zcore/rules/governance/service_base.py`。
- 治理内容：复核两层 `check_health()` 均为只读健康摘要，不涉及服务初始化、shutdown、装饰器外部函数或恢复动作。
- 保留范围：`initialize()`、`shutdown()`、`audit_operation` 装饰器宽兜底仍保留。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 45 passed。
- 最新统计：`zservices=647 / zcore=46 / zinfra=63`，合计 756。
- 候选池同步：中风险候选池完成健康摘要类点位复核。

### 5.223 第 423 批：本轮下载前置检查与可选注册复核 ✅

- 范围：`zservices/bootstrap/service_registration.py`、`zservices/data/core/unified_download_core.py`。
- 治理内容：复核可选 evolution monitor 注册和下载前目标目录预检查均不触发正式下载或交易行为。
- 保留范围：真实下载执行、gap analysis、保存/双写、调度入口宽兜底继续保留。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 45 passed。
- 最新统计：`zservices=647 / zcore=46 / zinfra=63`，合计 756。
- 候选池同步：中风险候选池外完成可选注册与文件系统预检复核。

### 5.224 第 424 批：MongoCheckpointStorage 延迟连接收窄 ✅

- 范围：`zservices/data/extensions/breakpoint_resume.py`。
- 治理内容：将 `MongoCheckpointStorage.collection` 的统一数据管理器导入 / collection 获取失败收窄到导入 / 运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：save/load/delete/list 的 Mongo 操作宽兜底暂不机械收窄；不改变断点存储行为。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 28 passed。
- 最新统计：`zservices=631 / zcore=46 / zinfra=63`，合计 740。
- 候选池同步：中风险候选池外完成 checkpoint Mongo 延迟连接点。

### 5.225 第 425 批：TaskQueueManager Mongo 配置 fallback 收窄 ✅

- 范围：`zservices/jobs/task_queue_manager.py`。
- 治理内容：将 `_resolve_task_queue_mongo_settings()` 中统一配置读取失败 fallback 收窄到导入 / 运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍回退默认 Mongo 设置；不改变显式参数和环境变量优先级。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 28 passed。
- 最新统计：`zservices=631 / zcore=46 / zinfra=63`，合计 740。
- 候选池同步：中风险候选池外完成任务队列配置解析点。

### 5.226 第 426 批：TaskQueueManager stop 关闭兜底收窄 ✅

- 范围：`zservices/jobs/task_queue_manager.py`。
- 治理内容：将 `stop()` 的 Mongo client close 失败兜底收窄到 PyMongo / 运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：关闭失败仍不影响主流程；不改变任务队列读写。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 28 passed。
- 最新统计：`zservices=631 / zcore=46 / zinfra=63`，合计 740。
- 候选池同步：中风险候选池外完成任务队列资源关闭辅助点。

### 5.227 第 427 批：scheduler defaults history 目录解析收窄 ✅

- 范围：`zservices/jobs/data_update_scheduler/defaults.py`。
- 治理内容：将 `resolve_history_dir()` 的 PathManager 导入 / cache 目录解析失败回退收窄到导入 / 运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：失败仍返回原始 history dir；不改变 scheduler 主循环。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 28 passed。
- 最新统计：`zservices=631 / zcore=46 / zinfra=63`，合计 740。
- 候选池同步：中风险候选池外完成 scheduler UI 路径解析辅助点。

### 5.228 第 428 批：DataDownloadWebService global status 记录收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将 `_record_global_result()` 的 download_status best-effort 记录失败收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：记录失败仍不影响下载结果；不改变 global_versioned 下载执行。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 28 passed。
- 最新统计：`zservices=631 / zcore=46 / zinfra=63`，合计 740。
- 候选池同步：中风险候选池外完成下载状态可观测记录点。

### 5.229 第 429 批：DataDownloadWebService symbol-range status 记录收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将 `_record_symbol_range_result()` 的 symbol-based 范围补齐状态记录失败收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：记录失败仍不影响下载结果；不改变 symbol_range 下载执行。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 28 passed。
- 最新统计：`zservices=631 / zcore=46 / zinfra=63`，合计 740。
- 候选池同步：中风险候选池外完成 symbol_range 可观测记录点。

### 5.230 第 430 批：DataDownloadWebService initial global alert 收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将 initial global-only 失败告警写入 best-effort 兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：告警失败仍只 debug；不改变下载结果返回。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 28 passed。
- 最新统计：`zservices=631 / zcore=46 / zinfra=63`，合计 740。
- 候选池同步：中风险候选池外完成初始下载告警辅助点。

### 5.231 第 431 批：DataDownloadWebService stock gap repair last 读板写入收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将 recent stock_daily gap repair 的 `runtime_data/stock_daily_snapshot_gap_repair_last.json` best-effort 写入失败收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：写入失败仍不影响 repair 诊断返回；不改变修复下载行为。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 28 passed。
- 最新统计：`zservices=631 / zcore=46 / zinfra=63`，合计 740。
- 候选池同步：中风险候选池外完成缺口修复读板写入点。

### 5.232 第 432 批：DataDownloadWebService stock gap repair error alert 收窄 ✅

- 范围：`zservices/data/data_download_web_service.py`。
- 治理内容：将 recent stock_daily gap repair 未补齐错误告警写入兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：告警失败仍不影响诊断返回；不改变修复下载行为。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 28 passed。
- 最新统计：`zservices=631 / zcore=46 / zinfra=63`，合计 740。
- 候选池同步：中风险候选池外完成缺口修复告警辅助点。

### 5.233 第 433 批：UnifiedDataDownloadCore skipped metadata 更新收窄 ✅

- 范围：`zservices/data/core/unified_download_core.py`。
- 治理内容：将 global_versioned 已存在文件跳过路径的 metadata best-effort 更新失败收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：metadata 更新失败仍不影响 skipped 成功返回；不改变下载执行。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 28 passed。
- 最新统计：`zservices=631 / zcore=46 / zinfra=63`，合计 740。
- 候选池同步：中风险候选池外完成下载核心 metadata 辅助点。

### 5.234 第 434 批：UnifiedDataDownloadCore global 0-byte cleanup 收窄 ✅

- 范围：`zservices/data/core/unified_download_core.py`。
- 治理内容：将 global_versioned 空结果路径 0 字节残留清理失败收窄到运行时 / IO / 类型 / 取值异常。
- 保留范围：清理失败仍不改变失败结果；不改变 provider 空结果 fail-fast 口径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 28 passed。
- 最新统计：`zservices=631 / zcore=46 / zinfra=63`，合计 740。
- 候选池同步：中风险候选池外完成下载核心残留清理点。

### 5.235 第 435 批：UnifiedDataDownloadCore global metadata save 收窄 ✅

- 范围：`zservices/data/core/unified_download_core.py`。
- 治理内容：将 global_versioned 成功下载后的 metadata best-effort 更新失败收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：metadata 更新失败仍不影响下载成功返回；不改变 CSV 落盘。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 28 passed。
- 最新统计：`zservices=631 / zcore=46 / zinfra=63`，合计 740。
- 候选池同步：中风险候选池外完成下载核心 metadata 保存点。

### 5.236 第 436 批：UnifiedDataDownloadCore snapshot 0-byte cleanup 收窄 ✅

- 范围：`zservices/data/core/unified_download_core.py`。
- 治理内容：将 date snapshot 空结果路径 0 字节残留清理失败收窄到运行时 / IO / 类型 / 取值异常。
- 保留范围：清理失败仍不改变失败结果；不改变 snapshot 空结果 fail-fast 口径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 28 passed。
- 最新统计：`zservices=631 / zcore=46 / zinfra=63`，合计 740。
- 候选池同步：中风险候选池外完成 snapshot 残留清理点。

### 5.237 第 437 批：UnifiedDataDownloadCore normalized snapshot cleanup 收窄 ✅

- 范围：`zservices/data/core/unified_download_core.py`。
- 治理内容：将 snapshot 归一化后为空的 0 字节残留清理失败收窄到运行时 / IO / 类型 / 取值异常。
- 保留范围：清理失败仍不改变失败结果；不改变归一化失败判定。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 28 passed。
- 最新统计：`zservices=631 / zcore=46 / zinfra=63`，合计 740。
- 候选池同步：中风险候选池外完成 snapshot 归一化残留清理点。

### 5.238 第 438 批：UnifiedDataDownloadCore period force unlink 收窄 ✅

- 范围：`zservices/data/core/unified_download_core.py`。
- 治理内容：将 period snapshot force 覆盖前旧文件删除失败兜底收窄到运行时 / IO / 类型 / 取值异常。
- 保留范围：删除失败仍继续由后续写入/异常路径决定；不改变 period snapshot 下载语义。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 28 passed。
- 最新统计：`zservices=631 / zcore=46 / zinfra=63`，合计 740。
- 候选池同步：中风险候选池外完成 period 覆盖辅助点。

### 5.239 第 439 批：UnifiedDataDownloadCore period metadata save 收窄 ✅

- 范围：`zservices/data/core/unified_download_core.py`。
- 治理内容：将 period snapshot 成功下载后的 metadata best-effort 更新失败收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：metadata 更新失败仍不影响 period snapshot 成功返回；不改变文件落盘。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 28 passed。
- 最新统计：`zservices=631 / zcore=46 / zinfra=63`，合计 740。
- 候选池同步：中风险候选池外完成 period metadata 辅助点。

### 5.240 第 440 批：Scheduler runner lane guard history persist 收窄 ✅

- 范围：`zservices/jobs/data_update_scheduler/runner.py`。
- 治理内容：将 execution lane 不匹配时 `_persist_task_history()` best-effort 失败兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：持久化失败仍不影响任务延后；不改变 scheduler 主循环。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 63 passed。
- 最新统计：`zservices=622 / zcore=46 / zinfra=62`，合计 730。
- 候选池同步：中风险候选池外完成 scheduler 任务历史辅助点。

### 5.241 第 441 批：Scheduler runner task failure alert 收窄 ✅

- 范围：`zservices/jobs/data_update_scheduler/runner.py`。
- 治理内容：将任务失败 alert SSOT best-effort 写入失败兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：告警失败仍只 debug；不改变任务成功/失败判定。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 63 passed。
- 最新统计：`zservices=622 / zcore=46 / zinfra=62`，合计 730。
- 候选池同步：中风险候选池外完成 scheduler 失败告警辅助点。

### 5.242 第 442 批：Scheduler runner completed_at 赋值兜底收窄 ✅

- 范围：`zservices/jobs/data_update_scheduler/runner.py`。
- 治理内容：将最终失败路径中 `completed_at` best-effort 赋值失败兜底收窄到运行时 / 类型 / 取值 / 属性异常。
- 保留范围：赋值失败仍不阻断失败任务收尾；不改变 retry 和任务状态机。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 63 passed。
- 最新统计：`zservices=622 / zcore=46 / zinfra=62`，合计 730。
- 候选池同步：中风险候选池外完成 scheduler 失败收尾辅助点。

### 5.243 第 443 批：Scheduler runner final failure alert 收窄 ✅

- 范围：`zservices/jobs/data_update_scheduler/runner.py`。
- 治理内容：将最终失败路径 alert SSOT 写入失败兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：告警失败仍只 debug；不改变任务失败持久化。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 63 passed。
- 最新统计：`zservices=622 / zcore=46 / zinfra=62`，合计 730。
- 候选池同步：中风险候选池外完成 scheduler 最终失败告警辅助点。

### 5.244 第 444 批：Scheduler runner skip_downstream 读取收窄 ✅

- 范围：`zservices/jobs/data_update_scheduler/runner.py`。
- 治理内容：将 `_process_dependent_tasks()` 中 `skip_downstream` metadata 读取失败兜底收窄到运行时 / 类型 / 取值 / 属性异常。
- 保留范围：读取失败仍继续依赖任务处理；不改变依赖调度规则。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 63 passed。
- 最新统计：`zservices=622 / zcore=46 / zinfra=62`，合计 730。
- 候选池同步：中风险候选池外完成 scheduler metadata 读取辅助点。

### 5.245 第 445 批：UnifiedDataDownloadCore batch date value 收窄 ✅

- 范围：`zservices/data/core/unified_download_core.py`。
- 治理内容：将 symbol-store 转换批次中 `date_value_fn(td)` 日期集合记录失败兜底收窄到运行时 / 类型 / 取值异常。
- 保留范围：失败仍不影响后续 integrity check；不改变 symbol-store 转换主流程。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 63 passed。
- 最新统计：`zservices=622 / zcore=46 / zinfra=62`，合计 730。
- 候选池同步：中风险候选池外完成下载核心派生日期辅助点。

### 5.246 第 446 批：SchedulerTaskStateService persist history 收窄 ✅

- 范围：`zservices/jobs/data_update_scheduler/scheduler_task_state_service.py`。
- 治理内容：将 `persist_task_history()` 的任务历史 JSON 写入失败兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：写入失败仍只记录错误；不改变任务状态。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 63 passed。
- 最新统计：`zservices=622 / zcore=46 / zinfra=62`，合计 730。
- 候选池同步：中风险候选池外完成 scheduler 任务历史文件写入点。

### 5.247 第 447 批：SchedulerTaskStateService clear history 收窄 ✅

- 范围：`zservices/jobs/data_update_scheduler/scheduler_task_state_service.py`。
- 治理内容：将 `clear_task_history()` 的历史文件枚举 / 删除失败兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回已删除计数；不改变历史保留天数口径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 63 passed。
- 最新统计：`zservices=622 / zcore=46 / zinfra=62`，合计 730。
- 候选池同步：中风险候选池外完成 scheduler 任务历史清理点。

### 5.248 第 448 批：GapAnalysisService 工厂启动兜底收窄 ✅

- 范围：`zservices/data/gap_analysis_service.py`。
- 治理内容：将 `get_gap_analysis_service()` 工厂函数中 initialize/start 已启动或启动失败兜底收窄到运行时 / IO / 类型 / 取值 / 属性异常。
- 保留范围：失败仍返回服务实例；不改变 gap analysis 主流程。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 63 passed。
- 最新统计：`zservices=622 / zcore=46 / zinfra=62`，合计 730。
- 候选池同步：中风险候选池外完成 gap service 工厂启动辅助点。

### 5.249 第 449 批：DataLoaderImpl 兼容 stock load 收窄 ✅

- 范围：`zinfra/persistence/data_loader_impl.py`。
- 治理内容：将 `load_stock_data()` 兼容 wrapper 的 `_data_source` / `get_stock_data` 调用失败兜底收窄到运行时 / IO / 类型 / 取值 / 键访问 / 属性异常。
- 保留范围：失败仍返回 `None`；不改变真实数据源读取成功路径。
- 验证：Docker/app `ruff` passed，`py_compile` passed，相关 pytest 63 passed。
- 最新统计：`zservices=622 / zcore=46 / zinfra=62`，合计 730。
- 候选池同步：中风险候选池外完成 zinfra 数据加载兼容 wrapper 点。

### 5.250 本轮测试确认保留：UnifiedDataManager load_stock_data 宽兜底

- 范围：`zinfra/persistence/unified_data_manager_load_stock_mixin.py`。
- 结论：`load_stock_data()` 中 `_load_from_source` monkeypatch 可抛基础 `Exception("Data not found")`，`tests/core/test_unified_data_manager.py::TestUnifiedDataManager::test_error_handling` 确认该宽兜底是兼容契约。
- 处理：本轮已恢复 `except Exception`；不治理该处，避免破坏错误返回 `None` 语义。
- 验证：Docker/app 相关 pytest 63 passed。

### 5.251 第 450-471 批：只读 / 辅助异常兜底连续收窄 ✅

- 范围：
  - `zservices/services/stock_basic_info_service.py`
  - `zservices/training/stock_selection_factor_governance_service.py`
  - `zservices/trading/candidate_generation_governance_service.py`
  - `zservices/services/unified_service_registry.py`
  - `zinfra/registry/service_registry.py`
  - `zinfra/persistence/filesystem_model_persistence.py`
  - `zinfra/persistence/mongodb_model_persistence.py`
- 治理内容：
  - 第 450-454 批：收窄 stock basic 本地 / Tushare / Baostock 只读回退与旧 `_get_from_data_source()` fallback。
  - 第 455 批：收窄 stock selection factor governance 只读 JSON 读取失败兜底。
  - 第 456-457 批：收窄 candidate generation governance 只读收益评估行情读取与 return_eval 诊断兜底。
  - 第 458-459 批：收窄 unified service registry 注册状态更新与自定义健康检查异常隔离。
  - 第 460 批：收窄 zinfra service registry 初始化包装异常。
  - 第 461-466 批：收窄 filesystem model persistence 的 SB3 fallback、压缩保存 / 加载、模型保存 / 加载 / 删除辅助包装。
  - 第 467-471 批：收窄 MongoDB model persistence 的连接、序列化 / 反序列化、保存 / 加载包装异常。
- 保留范围：
  - `stock_basic_info_service.py` 的 unified cache 内层宽兜底继续按测试确认保留。
  - 不改模型 latest/history/manifest 行为；不改模型保存 / 加载成功路径；不改正式交易、资金、订单、仓位、scheduler、training 主流程。
- Docker 验证：
  - `ruff` passed。
  - `py_compile` passed。
  - 相关 pytest 31 passed。
  - `git diff --check` passed。
- 最新统计：`zservices=612 / zcore=46 / zinfra=50`，合计 708。
- 候选池同步：完成一组只读读取、诊断评估、注册表辅助与模型持久化内部 IO / 序列化包装点。

### 5.252 第 472-491 批：market_env / governance 辅助异常兜底连续收窄 ✅

- 范围：
  - `zservices/market_env/model_management.py`
  - `zservices/market_env/auto_rollback.py`
  - `zservices/market_env/rollback_manager.py`
  - `zservices/trading/paper_auto_evolution_service.py`
  - `zcore/market_env/ml_models.py`
  - `zcore/rules/governance/tribe_manager.py`
  - `zcore/evaluation/rl_model_manager.py`
  - `zinfra/governance/consumer_registry_initializer.py`
  - `zinfra/governance/tushare_data_initializer.py`
  - `zinfra/di/bootstrap.py`
- 治理内容：
  - 第 472-477 批：收窄 market_env model registry 的版本 / 训练任务 / 评估结果 JSON 读写兜底。
  - 第 478 批：收窄 auto rollback 人工审批 snapshot 落盘观测增强兜底。
  - 第 479 批：收窄 KMeans soft probability 计算失败后的 deterministic fallback。
  - 第 480-483 批：收窄 consumer / Tushare governance registry 初始化的单项失败隔离。
  - 第 484-486 批：收窄 tribe manager 内存性能统计、策略注册和性能更新回退。
  - 第 487 批：收窄 RL model metadata JSON 读取失败兜底。
  - 第 488 批：收窄 paper auto evolution 状态 JSON 原子写 fallback。
  - 第 489-490 批：收窄 rollback manager 只读回滚点加载与旧点清理包装。
  - 第 491 批：收窄 zinfra DI bootstrap 初始化包装异常。
- 保留范围：
  - 不改 market_env 训练、评估主流程、真实版本切换、真实回滚恢复 / 替换 / 删除动作。
  - 不改正式交易、资金、订单、仓位、scheduler、training 主流程。
  - `model_comparator` / `reward_registry` 外部评估和奖励函数回调隔离继续保留宽兜底。
  - `stock_selection_service` selector 外部对象兼容隔离继续保留宽兜底。
- Docker 验证：
  - `ruff` passed。
  - `py_compile` passed。
  - 精准相关 pytest 42 passed。
  - `git diff --check` passed。
  - 扩展候选 pytest 中 `tests/zservices/market_env/test_market_env_judge_service_fallback_evidence.py::test_market_env_judge_service_records_evidence_on_empty_index_data` 失败，失败点为未触及的 `market_env_judge_service_heavy_mixin.py` 空 `index_data` 直接 `ValueError`，不纳入本轮治理结论。
- 最新统计：`zservices=602 / zcore=41 / zinfra=45`，合计 688。
- 候选池同步：完成一组只读 / 辅助 JSON、观测快照、治理注册表、内存统计与 DI 初始化包装点。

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

### 7.1 低风险候选 100 项（已收口）

- 定位：只读报告、状态诊断、缓存/metadata 辅助、展示层、runtime-only / facts-only 输出、纯转换和文件辅助点。
- 预期收益：继续压缩 `except Exception` 数量，同时降低诊断失真、报告假通过和只读读板吞错风险。
- 收口状态（2026-05-20，第 225 批后）：
  - 本池不再保留未判定项。
  - 能证明低风险的点已按批次治理并打 ✅。
  - 复核后属于正式主链、生命周期、外部回调、可选依赖、批处理 `continue_on_error` 或 fail-fast 透传的点，已标明保留 / 暂缓，不再作为低风险池继续执行。

- `zservices/accounting/account_snapshot_service.py`：493（paper trading 类导入失败返回错误快照，正式账务/仓位快照边界，确认保留）
- `zservices/adapters/evolution_data_adapter.py`：98 ✅210, 135（测试确认保留）, 208 ✅210, 241 ✅210, 263 ✅210
- `zservices/data/data_baseline_service.py`：326（基准计算 fail-fast 后审计再抛出，确认保留）, 385（股票池缓存/真实数据源读取边界，确认保留）
- `zservices/data/error_status_handler.py`：115 ✅206, 151 ✅206, 202 ✅206
- `zservices/data/trad_data_snapshot_runtime.py`：382（统一快照刷新主链失败报告边界，确认保留）
- `zservices/data/unified_data_status_service.py`：487 ✅209, 569 ✅209, 760 ✅209, 823 ✅209
- `zservices/events/fingerprint_manager.py`：195 ✅205, 212 ✅205, 217 ✅205, 248 ✅205, 296 ✅205, 308（析构期兜底保留）
- `zservices/trading/exit_policy_offline_compare_service.py`：910（offline compare batch `continue_on_error` 单窗口失败隔离，确认保留）
- `zservices/trading/max_position_size_offline_compare_service.py`：1348（offline compare batch `continue_on_error` 单窗口失败隔离，确认保留）
- `zservices/trading/position_sizing_mode_offline_compare_service.py`：1557（offline compare batch `continue_on_error` 单窗口失败隔离，确认保留）
- `zservices/trading/production_aligned_replay_service.py`：770（计划重建单日失败隔离，确认保留）, 1211（离线评估单窗口失败隔离，确认保留）, 1280（整份 replay 报告失败返回错误报告边界，确认保留）
- `zservices/trading/team_gate_long_window_compare_service.py`：364（正式 SL 选股链调用失败返回候选错误，确认保留）, 485（按 trader/day 重放失败隔离，确认保留）, 858（按 trader/day 计划生成失败隔离，确认保留）, 3026（长窗口 compare 外层报告失败边界，确认保留）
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
- `zcore/kernel/validation_decorators.py`：196（契约对象 `validate_data()` 外部回调隔离，确认保留）
- `zcore/kernel/contracts_validation/business_rule_validator.py`：52 ✅211
- `zinfra/di/audit_container.py`：260（DI 实例创建 fail-fast 后透传，确认保留）, 298（DI 注入创建 fail-fast 后透传，确认保留）
- `zinfra/persistence/cache_strategy_manager.py`：196 ✅213, 231 ✅213, 604 ✅213
- `zinfra/persistence/unified_data_validation_service_impl.py`：253（整体验证失败返回错误报告契约，确认保留）
- `zinfra/web_performance/core_engine/web_performance_manager.py`：105/147/195/215/239/345（性能管理器初始化、启动、停止、循环、清理生命周期边界，低风险池确认保留）
- `zinfra/web_performance/core_engine/web_performance_monitor.py`：121/141/180/209/283（性能监控 start/stop/collect/alert 生命周期与回调边界，低风险池确认保留）
- `zinfra/web_performance/optimization_engine/unified_optimization_engine.py`：164/186/230/905（优化引擎生命周期、策略执行、外部优化动作边界，低风险池确认保留）
- `zinfra/web_performance/unified_performance_engine/performance_monitor.py`：402（统一性能监控采集/回调边界，低风险池确认保留）
- `zinfra/web_performance/unified_performance_engine/unified_performance_engine.py`：226/286/331/567/606（统一性能引擎初始化、启动、停止、循环、回调边界，低风险池确认保留）
- `zservices/training/held_action_shadow_shared.py`：153 ✅221
- `zservices/training/held_action_shadow_training_service.py`：95 ✅222, 125 ✅222, 327 ✅222, 389（`sklearn` 可选依赖导入保留）, 554 ✅222

### 7.2 中风险高收益候选 100 项

- 定位：adapter、governance、service 基类 / factory、指标与市场状态辅助、数据操作适配层。
- 预期收益：减少跨层适配和治理服务吞掉真实接线问题的风险，提升故障定位质量。
- 执行条件：每批必须复核消费者、失败语义和测试契约；若发现生命周期、外部驱动、正式主链或用户回调契约，立即降级为保留。

- `zservices/adapters/data_integrity_service_impl.py`：85 ✅260, 146 ✅261, 208 ✅262, 243 ✅263
- `zservices/adapters/market_data_provider_impl.py`：72（真实数据获取透传暂缓）, 100（真实数据获取透传暂缓）, 126（真实数据获取透传暂缓）, 155 ✅220, 173 ✅220, 190 ✅220, 208 ✅220, 228 ✅220, 254 ✅220, 270（真实数据获取透传暂缓）
- `zservices/data/data_operation_service.py`：181 ✅232, 213, 254, 311, 352 ✅223, 365, 459 ✅269, 517, 593
- `zservices/data/data_operation_service_orchestration_mixin.py`：197（统一下载触发主流程失败报告边界暂缓）, 364 ✅234, 410 ✅234, 628 ✅235, 710 ✅233
- `zservices/governance/health_monitor.py`：215, 254, 308 ✅228, 478, 515, 536, 556
- `zservices/governance/service_base.py`：77 ✅225, 206, 238, 297, 336
- `zservices/governance/service_factory.py`：158 ✅224, 174 ✅265, 256, 395 ✅268, 493
- `zservices/governance/adapters/data_operation_service_adapter.py`：110, 160, 237 ✅227, 286, 343, 409, 455 ✅227, 489 ✅227, 505, 563, 581
- `zservices/governance/adapters/data_orchestrator_adapter.py`：95, 167 ✅266, 250, 285 ✅226, 310 ✅226, 336 ✅267, 369
- `zcore/indicators/cached_indicator_calculator.py`：253（主计算异常透传暂缓）, 278 ✅212, 402 ✅212, 540 ✅212, 559 ✅212, 680 ✅212
- `zcore/indicators/indicator_provider.py`：259 ✅216
- `zcore/indicators/technical_indicators.py`：52 ✅221
- `zcore/indicators/technical_indicator_calculator.py`：98（主接口异常包装暂缓）, 174 ✅217, 211（主接口异常包装暂缓）, 242（主接口异常包装暂缓）
- `zcore/market_state/state_provider.py`：40/112/133/199（MarketEnvJudge 接线 / 市场状态 no_data 回退暂缓）
- `zcore/mapping/unified_mapper.py`：354/381/442/451/460/469 ✅237
- `zcore/evaluation/feedback_analyzer.py`：50 ✅238
- `zcore/rules/governance/health_monitor.py`：235, 266, 322 ✅231, 495, 527, 547, 566
- `zcore/rules/governance/tribe_manager.py`：93/283/434/462/564/685/708/758 ✅240，194/354/522/594/658 按状态写入或主流程暂缓
- `zcore/market_env/feature_engineering.py`：107/333/462/539/760/922 ✅241
- `zcore/adapters/market_env_trader_adapter.py`：52/88/108/120 ✅242
- `zcore/evaluation/reward_functions.py`：82/86/92 ✅243
- `zcore/evaluation/reward_factory.py`：34/62 ✅244，376/441 ✅245
- `zcore/rules/governance/service_base.py`：126 ✅229, 252, 283, 339, 378
- `zcore/rules/governance/service_factory.py`：94 ✅254, 139 ✅254, 146（创建失败包装透传，继续保留）, 160 ✅254, 203 ✅255, 254 ✅255, 270 ✅255，293 ✅230, 318 ✅230, 408（统一数据下载适配器创建失败透传，继续保留）
- `zinfra/app_config.py`：79/205 ✅246，257 ✅236，91/220/266/291 按初始化、注册或服务获取 fail-fast 边界暂缓
- `zinfra/bootstrap_seed_policy.py`：39 ✅239
- `zinfra/di/service_bootstrap.py`：48 ✅247，279/287 ✅248
- `zinfra/di/container.py`：549 ✅249

## 8. 当前下一步

- 推荐继续执行中风险高收益候选池，目标仍是小批量、可回滚、Docker/app 可验证。
- 下一批建议优先复核：
  - `zinfra` 配置 / DI / 工具层剩余 best-effort 点；
  - `zcore` 评估 / 映射 / 规则辅助层剩余纯转换和只读统计点；
  - `zservices` 只读报告 / preflight / visualization 剩余点。
- `zcore` 和 `zinfra` 可以继续治理，但只选规则辅助、只读诊断、配置解析、工具包装点。
- 谨慎或暂不碰：
  - `trading_plan_generation_service*` 正式主链
  - `order_builder`、`position_sizing` 正式行为链路
  - scheduler 主循环
  - training 主流程
  - 下载主链
  - 资金 / 订单 / 仓位正式行为

## 8A. 剩余 688 点二次候选池（2026-05-20）

- 使用方式：
  - 本节只做后续治理导航，不是免复核执行清单。
  - 行号会随治理变化漂移；每次执行前必须重新 `rg -n "except Exception" <file>` 并读上下文。
  - 候选命中若复核后属于正式交易、资金、订单、仓位、scheduler 主循环、training 主流程、下载主链、真实模型产物 latest/history/manifest、外部回调或生命周期边界，立即降级为保留 / 暂缓。
  - 目标不是清零；当前合理下一目标是合计压到 600 以下，长期合理区间暂定 450-550。

### 8A.1 低风险候选 100 项（待逐点复核）

- 定位：只读事实报告、证据刷新、metadata / JSON 读取、状态摘要、诊断汇总、UI / 观测增强、失败后仅写任务 metadata 的 best-effort 点。
- `zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_trading_plan_offline_eval.py`：132,168,186,362,385,417,438,461,484,525,554,593,647,668,704,727,749,774,786,843,901,996（22）
- `zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py`：120,203,476,813,953,1010,1063,1099,1169,1198,1216,1255,1399,1406,1490,1596（16）
- `zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`：254,305,1416,1511,1643,1663,1695,1710,1758,1773,1788,1806,1835,1866,2150,2197,2225,2429,2513,2531（20）
- `zservices/training/rl_training_runtime_metadata.py`：37,44（2）
- `zservices/training/rl_training_runtime_market_env.py`：67,78,101,272,281,289,403,703（8）
- `zservices/training/rl_training_runtime_data.py`：266,284,389,578,737,759（6）
- `zservices/training/rl_training_runtime_env.py`：30,43,59,73,90,128,158（7）
- `zservices/training/rl_serving_runtime_observation.py`：26,85,183（3）
- `zservices/training/rl_training_runtime_promotion.py`：24,85,127（3）
- `zservices/training/rl_training_runtime_schedule.py`：91,122（2）
- `zservices/training/sector_moneyflow_feature_research_service.py`：242（1）
- `zservices/training/style_fit_shadow_training_service.py`：467,509（2）
- `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate_plan_inputs.py`：628,661,717（3）
- `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_market_env.py`：146,161,210,261（4）
- `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py`：71（1）

### 8A.2 中风险高收益候选 100 项（待逐点复核）

- 定位：训练 runtime、调度任务、数据下载适配、交易计划生成辅助、market_env 历史运维链、service/governance 包装；收益是减少吞掉接线错误和诊断失真，但需要更强测试证明。
- `zservices/training/rl_training_runtime.py`：382,509,667,681,859,911,931,960,1217,1313,1620,1911,2219,2501,2505,2635,2656,2660,2696,2724,2776,4480,4485,4585,4812,4853,5496,5511,5550,5560,5570,5588,5615,6075,6206,6238,6262,6329,6360,6443（40）
- `zservices/training/lgbm_training_runtime.py`：273,317,576,607,947,1014,1018,1024,1041,1262,1898,1912,1991,2005,2255,2308,2337,2351,2377,2406（20）
- `zservices/data/data_download_web_service.py`：203,359,518,569,646,781,797,892,1084,1220,1301,1463,1556（13）
- `zservices/data/core/unified_download_core.py`：162,208,227,349,536,631,1551,1615,1659,1909（10）
- `zservices/data/extensions/tushare_download_handler.py`：92,172,231,327,380,540,560,584,602,622（10）
- `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py`：102,195,421,448,874,951,977（7）

### 8A.3 当前确认不宜作为压数主战场

- `trading_plan_generation_service_generate.py`、`order_builder.py`、`position_sizing.py`：正式计划、订单、仓位行为链路，除非有独立任务和强测试，不作为压数主战场。
- `scheduler_core_mixin.py`、`scheduler_handlers_mixin.py`、`scheduler_stock_selection.py`：scheduler 主循环 / 任务生命周期，优先标记保留或中风险，不按低风险处理。
- `zinfra/web_performance/*`、`zinfra/base/unified_base_manager.py`、`zinfra/exception_handlers.py`、`zinfra/utils/error_handler.py`：生命周期、统一异常处理或回调隔离，数量不应机械压低。
- `model_comparator.py`、`reward_registry.py`、`enhanced_reward_mechanism.py`：外部 evaluator / reward function 回调隔离，默认保留。
- `stock_selection_service.py`：selector 外部对象兼容隔离，默认保留。

## 9. 延迟导入 / 内部暗循环专项（已启动）

- 当前状态：
  - 已完成第一批 3 项：`news/loaders/__init__.py`、`news/analyzers/__init__.py`、`zservices/validation/validation_service_factory.py`。
  - 已完成第二批 5 项：`zcore/utils/__init__.py`、`zui/components/download_entry.py`、`zui/utils/__init__.py`、`zservices/data/__init__.py`、`zservices/jobs/__init__.py`。
  - 已完成第三批 4 项：`zui/components/progress_renderer.py`、`zui/components/evolution_visualization_enhanced.py`、`zinfra/logging/log_config.py`、`zservices/trading/trading_plan_backfill_service.py`。
  - 已完成第四批 4 项：`zcore.rules.governance.health_monitor` 去除 `zcore -> zservices` 反向动态导入；`zinfra.persistence.unified_data_manager` 去除同层字符串动态导入；`zservices.data.data_operation_service` 去除编排器字符串动态导入；`zservices.governance.adapters.data_operation_service_adapter` 改为可测试的本地加载 helper。
  - 已完成补充清理 1 项：`zui/components/download_entry.py` 的 Streamlit live-module 解析只兜底 `ImportError`，避免吞掉真实导入错误。
  - 本专项不追求清零；目标是拆分“真实问题”和“正当懒加载”，优先治理入口/工具层可回滚问题。
- 问题定义：
  - 关注 `import_module`、`importlib.import_module`、函数内部 import、try/import fallback、动态字符串导入等可能隐藏依赖方向问题的位置。
  - 目标不是机械清理延迟导入，而是识别是否存在内部暗循环、历史兼容残留、插件式加载、懒加载公开入口或架构绕行。
- 当前分类：
  - 容易解决：工具层函数内 import、UI helper 重复动态导入、包级公开入口失败信息不清、可选依赖 fallback 语义不清。
  - 延后解决：DI / persistence 返回 `None` 过宽、`zcore.rules.governance` 动态导入 zservices、`zinfra` 跨层动态导入。
  - 暂不解决且业务风险低：`zservices/jobs`、`zservices/data`、`zservices/data/core`、`zinfra/web_performance` 等包级懒加载入口；保留懒加载，只增强失败语义。
  - 高风险延后：交易计划生成、订单 / 仓位、scheduler 主循环、training、下载主链、模型产物 `latest/history/manifest`。
- 当前粗略判断：
  - 文本命中较多，但真实问题不是全部命中项。
  - 已确认低风险可治理 12 处已处理完成；明显正当保留约 20+ 处；高风险需延后约 10+ 处；其余继续按消费者和失败语义逐个判定。
  - 剩余命中中，`zui/page_factory.py` 属于页面插件式懒加载，`position_sizing`、scheduler、training、下载主链、交易计划生成属于高风险延后；`zcore.rules.governance` / `zinfra.persistence` 跨层动态导入需单独依赖链评估。
- 跨层动态导入评估（2026-05-20）：
  - 契约依据：`README.md` 与 `pyproject.toml` 的 Import Linter 口径均为 `zui -> zservices -> zcore -> zinfra`。
  - `zcore.rules.governance.health_monitor` 动态导入 `zservices.governance.service_base/service_factory`：已改为使用 `share.types.ServiceHealthStatus` 与本地工厂 Protocol，不再反向绑定 `zservices`；新增防回流测试。
  - `zcore.rules.governance.service_factory.create_unified_data_downloader_adapter()` 动态导入 `zservices.data_download_adapter`：真实分层风险且疑似历史兼容；同名正式能力已在 `zservices.governance.service_factory`，推荐后续以消费者确认为前提退役该历史方法，避免恢复旧下载适配器链。
  - `zinfra.persistence.unified_data_manager` 与 `unified_data_manager_factory`：已将字符串动态导入改为函数内普通导入；同层工厂递归保护仍保留，不属于跨层架构风险。
  - `zservices.data.data_operation_service` 与 `ServiceOrchestrator`：已将字符串动态导入改为函数内普通导入；保持按需初始化，不改变任务或下载行为。
  - `zservices.governance.adapters.data_operation_service_adapter` 与 `DataOperationService`：已改为 `_load_data_operation_service_class()` 本地 helper，测试 patch 点同步迁移，避免继续 patch `importlib.import_module`。
  - `zinfra.persistence.services.get_unified_data_download_service()`：已确认无代码消费者并退役；正式下载入口仍是 `zservices.data.unified_download_service.UnifiedDataDownloadService`，回滚方式为恢复该 Git 跟踪文件。
  - `zinfra.persistence.market_data_provider` 内部解析 `IMarketEnvJudge`：已剥离自动 DI 解析，改为仅接受上层显式注入；`zinfra.persistence` 不再主动上探市场环境判断能力，新增防回流测试。
  - `zcore.market_state.state_provider` 历史 `zservices` 实现注释与宽兜底：已清理为接口/DI 口径，并将解析与状态查询异常收窄到运行时 / 类型 / 取值 / 键访问 / 属性异常，新增防回流测试。
  - `zinfra.app_config` 组合根注册边界：已将技术指标与市场环境判断服务的跨层注册集中到 `_register_cross_layer_services()`；具体跨层实现仍只由仓库根 `bootstrap_app_services.py` 承担，保留 `_register_indicator_calculators()` 兼容入口，新增防回流测试。
  - `zinfra.di.service_bootstrap` 真实实现 / 占位符互相覆盖风险：已将完整 bootstrap 路径补齐 `register_market_env_judge()` 组合根注册，并让 `_register_market_env_services()` 在 `IMarketEnvJudge` 已注册时不再写入 `None` 占位符，新增防回流测试。
- 当前处置建议：
  - 容易解决批次停止。
  - 已确认并退役 `zcore.rules.governance.service_factory.create_unified_data_downloader_adapter()`：未发现正式消费者；同名正式能力在 `zservices.governance.service_factory`，本次只删除 `zcore` 历史反向导入面，并新增防回流测试。
  - 不直接改 `zinfra.persistence` 的同层工厂延迟导入，不碰下载主链、scheduler、training、订单、仓位。
  - 已完成“确认无消费者后退役历史入口”；后续只建议做“收窄 UI / package helper 失败语义”，不建议为了清零去动交易计划生成、position sizing、scheduler、training。
  - 已完成一批中风险可控清理：剥离 `zinfra.persistence.market_data_provider` 对市场环境判断服务的隐式 DI 上探，并收窄 `zcore.market_state.state_provider` 的历史依赖痕迹；仍不碰交易计划生成、position sizing、scheduler、training。
  - 已完成 `zinfra.app_config` 组合根边界治理：`initialize()` 不再散落具体跨层注册逻辑，而是统一进入 `_register_cross_layer_services()`；不改变正式服务实现、不改变 scheduler/training/下载主链。
  - 已完成 `ServiceBootstrap` 互相注入风险治理：完整 bootstrap 与 AppConfig 路径都能进入市场环境组合根；占位符不再覆盖已注册真实市场环境判断服务。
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
  - 当前验证记录：Docker/app 已通过 `py_compile` / `ruff` / 相关 pytest；第二批新增 `tests/unit/test_lazy_import_entrypoints_governance.py` 保护入口语义，第三批相关测试 33 passed。

## 10. 巨型文件治理试点

- 2026-05-20 已完成一个低风险 UI-only 试点：瘦身 `zui/pages/trading_plan_page_modules/trading_plan_page_evidence_renderers.py`。
- 处理方式：
  - 主入口 `render_plan_evidence()` 不迁移，外部调用路径保持不变。
  - 团队席位 / held 证据只读读板 helper 迁移到 `zui/pages/trading_plan_page_modules/trading_plan_page_seat_state_readouts.py`。
  - 旧 helper 名称继续从 `trading_plan_page_evidence_renderers.py` 导出，兼容 `zui/pages/trading_plan_page.py` 桥接函数与既有测试。
- 边界：
  - 不改变交易计划生成、订单、仓位、资金、scheduler、training、下载主链。
  - 不改变 latest/history/manifest，不改变数据源和模型产物。
- 验证：
  - Docker/app：`py_compile` passed。
  - Docker/app：聚焦 `ruff` passed。
  - Docker/app：交易计划证据读板相关 pytest `61 passed`。

## 11. 压缩说明

- 2026-05-20 对本文档做可读性治理：删除第 1-204 批逐批模板化流水，只保留阶段摘要、最新统计、保留边界和最近关键批次。
- 被压缩的信息主要是重复验证命令、中间统计表、每批重复的“未改变正式交易 / latest/history/manifest”声明。
- 若需要追溯具体代码变化，以 Git diff / commit 历史 / 测试记录为准；本文档只承担后续治理导航职责。
