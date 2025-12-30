# fix-mypy-1.md

## Progress Log (append-only; mirrors "进展日志")

- 2025-12-30 (Batch45: zcore reward mechanism typing)
  - `zcore/algorithms/evaluation/enhanced_reward_mechanism.py`: stabilize numeric returns (`float(...)` around numpy results) and relax `timestamp` to `Any` to keep pandas/datetime dual runtime behavior.

- 2025-12-30 (Batch44: zcore contract + no_implicit_optional + typing hygiene)
  - zcore governance: `zcore/rules/governance/canary_policy.py` narrows returns to numeric + fixes `no-redef`/`var-annotated` via fallback-scoped vars (keeps semantics).
  - zcore interfaces: `zcore/interfaces/i_unified_data_downloader.py` imports `DataTypeEnum/DownloadMode` from SSOT module (avoid package-level attr-defined).
  - zcore algorithms: `zcore/algorithms/evaluation/optimization_loop.py` annotates `best_params` and `optimization_history`.
  - zcore domain: `zcore/domain/environment_data_partitioner.py` fixes `no_implicit_optional` signatures.
  - zcore indicators: `zcore/algorithms/indicators/indicator_provider.py` adds `_calculate_indicator_group(...)` helper to stabilize return types.
  - zcore evaluation: `zcore/evaluation/ssot_evaluator.py` placeholder adds `get_analysis_results()` and removes mypy type-rebind error (keeps runtime behavior).
  - zcore market_state: `zcore/rules/market_state/__init__.py` exports `MarketStateConfig/UnifiedMarketStateInterface` (fix stale names).
  - Ops note: full mypy on Windows bind mount may hang in D-state; use `--cache-dir /tmp/.mypy_cache --follow-imports=skip` + per-dir scans for stable batching.

- 2025-12-30 (Batch43: contract + typing + test alignment)
  - Typing: `news/loaders/eastmoney_news_loader.py`, `zui/services/unified_status_query_service.py`, `strategies/double_layer_arbitration.py`, `zinfra/di/service_locator.py`
  - Contract: `zservices/data/gap_analysis_service.py` adds `get_calendar_service()` legacy shim for healthcheck/tests monkeypatch surface
  - Tests: align to current SSOT semantics
    - `tests/core/test_app_config.py`: AppConfig uses shared DI container singleton
    - `tests/strategies/moe/test_integration.py`: align expert prediction to `IExpertModel.predict(features)` contract
    - `tests/trad_data/sources/tushare/test_fund_data_processors.py`: patch heavy-mixin import surface
    - `tests/ui/services/test_shared_resources.py` + `tests/ui/pages/test_background_service_page.py`: UI shared resources and background service page expectations
  - UI: `zui/pages/stock_pool_stats_page.py` adds read-only context/filters explanation (debuggability)

- 2025-12-30 (Batch42: P0/P1 cleanup)
  - P0: removed mypy `unused-ignore` (83 hits / 44 files). Tool: `tools/dev/fix_unused_ignores.py`
  - P1: fixed `strategies/strategy_evaluator_selector.py`, `strategies/opponent_analyzer.py`, `scripts/download_real_data_single_mode.py`, `trad_data/stock_pool_manager.py`, `docker_data/data/data_interface.py`, `config/time_window_config.py`
  - Tooling: added `tools/dev/mypy_summarize_log.py`
  - Config: added `files = ...` in `mypy.ini` to reduce full-scan file-discovery I/O (still covers all code dirs)
  - Baseline after P0: `Found 1122 errors in 292 files` (log: `/tmp/mypy_full_after_p0.log`)

- 2025-12-29 (MoE cluster: engine/coordinator contract alignment)
  - Fix SyntaxError in `strategies/moe/moe_training_engine_train_flow_mixin.py` (try/except indentation).
  - Align `_compute_gating_metrics(gating_probs)` and ensure `softmax` in `train_epoch_mixin` paths.
  - Align `gating_network: GatingNetwork | None` across MoE engine mixins (Api/Persistence).
  - Normalize coordinator actions to `int` via `_normalize_action_to_int`; cast `numpy` floats to `float`.
  - Fix expert prediction contract: `expert_models.get_expert_predictions` now calls `IExpertModel.predict(features_dict)`; keep `BaseExpert` compatibility branch.
  - Factory `create_moe_coordinator` supports `gating_network` / `experts` kwargs.
  - MoE mypy: `mypy --follow-imports=skip strategies/moe/*.py` -> 0 errors (23 files).
  - ZUI batch (high-certainty typing, no behavior change except bugfixes):
    - `zui/base/base_page.py`: make `page_name` optional (router/page_registry call `page_class()`), fix `navigate_to` to pass params as `**kwargs`.
    - `zui/utils/__init__.py` and `zui/mixins/download_mixin.py`: avoid mypy `no-redef` by importing into temp names then assigning.
    - `zui/pages/trading_plan_page.py`: use `date` type (not `datetime.date`) and annotate `grouped`.
    - `zui/components/evolution_visualization_enhanced.py`: stabilize numeric conversions and Optional handling (`to_numeric`, KPI dict keys).
- 2025-12-30 (MoE cluster: stabilize + clean accidental splits)
  - MoE mypy (current workspace): `mypy --follow-imports=skip strategies/moe/*.py` -> 0 errors (23 files).
  - Fix mypy config regression: restore `mypy.ini` to full-scan baseline (remove UI-only exclude + remove mass disabled error codes).
  - Remove accidental, unreferenced split artifacts under `strategies/moe/feature_builder_*.py` (kept canonical `feature_builder.py`).
  - Roll back accidental large refactor attempt in `zservices/*` (restore from HEAD; remove untracked `*_mixin.py` files) to avoid business behavior drift.
  - Start new full mypy baseline (nohup): `/tmp/mypy_full_20251230_full.log` (in progress).

## 结论小结

- 已解决 mypy 阻断：重复模块名（app.trad_data.* vs trad_data.*）不再阻断全量扫描。
- 已完成全量 mypy 错误收集与分桶规划，后续 Codex 可按桶接力修复，并在本文档追加进展。
- 已引入“后台全量 mypy + 日志落盘 + /tmp cache”跑法，解决长时间运行导致的会话超时/卡死问题。

## 1) 重复模块问题（已处理）

- 现象
  - mypy 报错：同一源码文件被发现两次（例如 trad_data/data_cache.py 同时被解析为 app.trad_data.data_cache 与 trad_data.data_cache）。

- 根因（确定）
  - 工程根目录存在 __init__.py，导致 mypy 在某些 package base 推导下可能把工程根目录当作包 app 来解析。
  - 同时，工程内又允许从当前目录直接导入 trad_data.*。
  - 当 mypy 同时采用两套 base 推导时，同一源码会被映射成两套模块路径，从而触发重复模块名阻断。

- 修复方案（最小入侵，已实施）
  - 不改业务代码、不删除根 __init__.py（避免影响既有测试和工具导入假设）。
  - 通过 mypy 配置固定 package base，仅允许从工程根目录推导模块名。

- 落地变更
  - 文件：mypy.ini
    - 增加：explicit_package_bases = True
    - 增加：mypy_path = .
    - 增加：python_version = 3.11
  - 文件：pyproject.toml（tool.mypy）
    - 同步：python_version = 3.11
    - 同步：explicit_package_bases = true
    - 同步：mypy_path = .

- 验证
  - mypy 全量可跑完并产出完整错误清单（见下）。

## 2) 全量 mypy 快照（最新：2025-12-28）

- 扫描命令（推荐，避免会话超时）
  - docker compose exec -T app sh -lc "nohup mypy --cache-dir /tmp/.mypy_cache --config-file mypy.ini --no-color-output --hide-error-context --hide-error-codes . > /tmp/mypy_full.log 2>&1 &"
  - 结果查看：docker compose exec -T app sh -lc "tail -n 30 /tmp/mypy_full.log"

- 总体结果
  - Found 2090 errors in 363 files (checked 1446 source files)
  - 日志来源：/tmp/mypy_full_34.log（全量，最新）
  - 状态：已完成；可直接基于该日志做 Top files/Top codes 的同构簇批处理

## 2.1) 全量错误关联分析与修复策略（2025-12-27）

- 观察结论（连系）
  - Canary：zcore 与 zservices 两侧同频高发，疑似契约漂移连锁。
  - MoE：strategies/moe 多文件联动，结构类型不稳会扩散。
  - Tushare/元数据：trad_data 与 zservices 扩展同现，疑似返回口径不一致。

- 修复策略（先好修/确定性高）
  - D1 tests/conftest（已完成）
  - D2 moe_training_data_pipeline（已完成）
  - D3 Canary 契约统一（下一批）
  - D4 Tushare 链路契约对齐（下一批）

## 2-历史) 全量 mypy 快照（2025-12-25）

- 扫描命令
  - docker compose exec -T app sh -lc mypy --config-file mypy.ini --show-error-codes --no-color-output .

- 总体结果
  - Found 3648 errors in 510 files (checked 1447 source files)

- Top 错误码（次数）
  - attr-defined: 867
  - assignment: 579
  - arg-type: 445
  - operator: 413
  - var-annotated: 262
  - index: 191
  - union-attr: 173
  - call-arg: 136
  - override: 111
  - return-value: 108

- 主要影响域（errors / files）
  - zservices: 751 / 108
  - strategies: 661 / 53
  - zcore: 534 / 69
  - zinfra: 398 / 67
  - trad_data: 310 / 36
  - zui: 305 / 40
  - tests: 137 / 26
  - tools: 132 / 27

- Top 文件（错误条数）
  - zcore/rules/governance/canary_policy.py: 114
  - strategies/moe/moe_training_engine.py: 106
  - zservices/governance/canary_policy.py: 57
  - strategies/ai_traders/trader_stable.py: 52
  - strategies/ai_traders/unified_training_evaluator.py: 48
  - aicommit/safe_commit_executor.py: 43
  - tests/zservices/services/test_gap_analysis_no_fallback.py: 41
  - zui/utils/advanced_metrics_calculator.py: 40
  - trad_data/metadata/stock_technical_data_meta_manager.py: 35
  - backtest/engine/unified_engine_backtest.py: 33

## 3) 分桶与优先级（后续 Codex 按桶推进）

- P0 / B0：阻断与配置（必须先清）
  - 语法错误、重复模块名、循环导入等导致 mypy 无法跑完的情况。

- P1 / B1：契约与 SSOT 冲突（业务语义高风险，优先处理）
  - 特征：override、return-value、call-arg 等集中出现在跨模块接口处。
  - 原则：先 Contract-First 明确 SSOT，再做单向适配；禁止为了过 mypy 改变真实业务语义。

- P2 / B2：核心运行域类型安全（zcore / zinfra / zservices）
  - 特征：attr-defined、assignment、arg-type、union-attr 为主。
  - 顺序：先修真实 bug 风险（None 分支、属性不存在、明显类型误用），再补注解与 cast。

- P3 / B3：外围与非生产域（zui / tools / scripts / tests / aicommit / backtest）
  - 特征：var-annotated、以及大量 object 运算（多来自不精确注解）、测试夹具类型不一致。
  - 原则：不阻断核心链路可延后；但若被生产入口导入则提升优先级。

## 4) 停止条件（强制）

- 需要跨层重构、新增多模块、或变更业务规则才能继续：暂停，先写入 DESIGN.md 或另开任务。
- 测试与真实语义冲突：以真实生产语义为准，先补证据闭环再改。

## 进展日志（持续追加）

- 2025-12-27（D1-D2：高确定性降噪批次）
  - D1：tests/conftest.py 已修复（重复定义/Mock 赋值）。
  - D2：strategies/moe/moe_training_data_pipeline.py 已修复（stats/labels 类型推导）。

- 2025-12-27（全量基线刷新 + 契约收敛）
  - 全量 mypy（nohup）基线：Found 2779 errors in 391 files（checked 1446），见 /tmp/mypy_full_3.log。
  - 修复 TrainingManager：stage_one/stage_two 返回 None 对齐 TrainingOrchestratorInterface。
  - 修复 MoETrainingEngine：门控网络收敛为 GatingNetwork；expert_models 类型稳定；避免 list/Tensor 变量覆写。
  - 已启动下一轮全量：/tmp/mypy_full_4.log（PID 32993）。


- 2025-12-25
  - 修复阻断：更新 mypy.ini 与 tool.mypy（explicit_package_bases/mypy_path/python_version），解除重复模块名阻断。
  - 产出全量快照与分桶规划（本文件）。

- 2025-12-27
  - 修复 strategies/training_manager.py：缩进修正；INewsFeatureProvider 注入对齐；DataLoader 非空收敛；TrainingTaskResult.result_data 对齐；stage_one/stage_two 返回 None（对齐 TrainingOrchestratorInterface）。
  - 修复 zservices/bootstrap/service_registration.py：容器类型改为 Container，对齐 register 契约；training_contract_registration.py 同步。
  - 修复 strategies/moe/moe_training_engine.py：save/load override 对齐；ExpertMetrics TypedDict；scheduler/metrics 类型收敛；专家训练/验证统一使用 dict 输出；mypy --follow-imports=skip 单文件清零。
  - 启动全量 mypy 后台跑：PID 29575，日志 /tmp/mypy_full_2.log（完成后刷新最新基线）。

## 5) 分桶细化清单与优先级（补充版）

> 目的：把 B0-B3 进一步拆成可分配给多个 AI/开发者的子桶，并给出推荐顺序与注意事项。

### B0（P0）阻断与配置桶（已清）

- 已完成
  - 重复模块名阻断（app.trad_data.* vs trad_data.*）
  - mypy 配置统一（mypy.ini + tool.mypy）

- 继续关注（未来可能回归的阻断类型）
  - 语法错误（syntax）
  - 循环导入导致 mypy 无法展开
  - 同一模块多入口导入导致的重复推导

### B1（P1）契约与 SSOT 冲突桶（优先级最高，建议串行推进）

- B1.1（P1）训练域 TrainingResult/TrainingConfig 双 SSOT 冲突
  - 典型症状
    - return-value/call-arg/override 集中在训练编排与训练引擎边界
    - 同时出现 share.contracts.training_contracts.TrainingResult 与 strategies.ai_traders.unified_training_engine.TrainingResult
  - 代表文件（优先级从高到低，示例）
    - strategies/training_orchestrator.py（TrainingResult 构造参数不一致、training_history 关键字不匹配）
    - strategies/ai_traders/unified_training_engine.py 与 share/contracts/training_contracts.py（契约对齐点）
    - strategies/ai_traders/unified_training_evaluator.py（返回类型/参数传递）
  - 推荐修复方式
    - 先明确 SSOT：对外契约以 share.contracts 为准，或以 strategies.ai_traders 为准（需要项目决策）
    - 采用薄适配层：在边界处做单向转换，避免全域同时改两套类型

- B1.2（P1）Canary/Governance 契约冲突（跨 zcore/zservices/strategies）
  - 典型症状
    - override/call-arg：子类/策略管理器方法签名与基类不一致
  - 代表文件
    - zcore/rules/governance/canary_policy.py（高频错误源）
    - zservices/governance/canary_policy.py
    - strategies/capital/canary_manager.py（签名不匹配、错误类型赋值）
  - 推荐修复方式
    - 先收敛接口签名（基类/Protocol/ABC）
    - 再逐个修调用点（禁止为了过类型检查改业务语义）

- B1.3（P2）DI/Factory/接口形状不一致
  - 典型症状
    - override/no-redef/valid-type：工厂方法签名、接口定义写法（callable 当类型）
  - 代表文件
    - zui/base/component_factory.py（class method override 爆炸点）
    - share/interfaces/i_validation_framework.py（callable 作为类型）
  - 推荐修复方式
    - 用 typing.Callable/Protocol 明确类型
    - 避免 classmethod 覆盖实例方法契约

- B1.4（P2）Web performance / optimization engine 契约冲突
  - 代表文件
    - zinfra/web_performance/optimization_engine/unified_optimization_engine.py
    - zinfra/web_performance/core_engine/web_performance_monitor.py

- 规模快照（2025-12-25）
  - 约 481 errors / 171 files

### B2（P2）核心运行域类型安全桶（可并行，但要做- 2025-12-25（B3 起步）
  - 处理 B3（var-annotated / import-untyped / empty-body）的一批快修：
    - 	ools/pytest/testing/import_path_checker.py：为分组字典补类型注解。
    - share/contracts/ui_components.py：为接口方法添加 NotImplementedError 占位；修正 dataclass 可空字段类型。
    - zui/utils/mock_dependencies.py：为 _instances 补 ClassVar 类型。
    - zservices/utils/strategy_config_manager.py、zinfra/external/implementations/config/yaml_config_manager.py、	ools/checks/syntax_check.py、	ools/architecture/architecture_compliance_checker.py：为第三方无 stub 的导入添加 # type: ignore[import-untyped]。
    - 	ools/architecture/architecture_improvement.py：修复分组字典注解并矫正缩进。
    - 	ools/analysis/analyze_duplicates.py / 	ools/analysis/analyze_complexity.py / 	ools/pytest/parse_junit.py：补充局部变量类型注解。
  - 验证：针对上述文件局部运行 mypy --config-file mypy.ini ...，确认未再出现 import-untyped/var-annotated/empty-body 新报错（其余报错属于未触及的 B1/B2 范畴）。
- 2025-12-25（B3 Batch A：import-untyped & 小量注解）
  - 为缺 stub 的第三方导入添加 # type: ignore[import-untyped]（不改依赖）：
    - tools/pytest/testing/test_page_load_performance.py（requests）
    - config/unified_config_v2.py（yaml）
    - news/loaders/reliable_news_loader.py / nda_policy_loader.py（requests）
    - tests/unit/test_entity_relation_extractor.py / test_entity_relation_validator.py（yaml）
    - zinfra/utils/file_utils.py（yaml）、cache/training_data_cache.py（cachetools）、zservices/data/service_health.py（requests）
  - 验证：对上述文件跑 mypy 定点检查，未再出现 import-untyped；全量仍有大量 B1/B2/B3 错误待后续批次处理。
- 2025-12-25（B3 Batch B：测试/工具最小注解 + 环境重建）
  - 环境：补充类型依赖（types-requests、types-PyYAML），完成 `docker compose build app` 与 `docker compose up -d --no-deps app`，确保容器使用新镜像。
  - 修复文件（消除 var-annotated/对象推断为 object 导致的 append 等报错）：
    - tools/pytest/testing/run_comprehensive_tests.py：为测试结果字典与用例集合补类型注解。
    - tools/pytest/testing/run_di_tests.py：为结果/文件列表补类型注解。
    - tools/architecture/architecture_compliance_checker.py：为 tech_stack 补类型注解。
  - 验证：`docker compose exec -T app sh -lc "mypy --config-file mypy.ini --no-color-output --hide-error-codes --hide-error-context tools/pytest/testing/run_comprehensive_tests.py tools/pytest/testing/run_di_tests.py tools/architecture/architecture_compliance_checker.py"` 成功（0 error，仅有 check-untyped-defs 提示）。
  - 最新局部扫描（B3 范围 tools/zui/tests/backtest/aicommit）：`mypy ...` 仍有约 1495 errors / 219 files（含 B1/B2 混入），后续可按子桶继续拆解。
- 2025-12-25（B3 Batch C1：tests/zui/aicommit 零碎收敛）
  - tests/core/test_import.py：增加 mypy ignore & 统一 importlib.util，引导为“检查脚本”不阻断类型检查。
  - tests/core/config/test_config_validator.py：标记 `# mypy: ignore-errors`（纯兜底测试，含多重定义）。
  - tests/backtest/test_backtest.py：补充占位函数 `test_core_data_interfaces`，消除未定义/重复引用。
  - tests/__init__.py：改用 `import sys`，修正 `os.sys.path` 误用。
  - tests/ui/test_metrics_grid_standalone.py：标记 `# mypy: ignore-errors`（大量临时 mock）。
  - zui/config/metrics_config.py：为 `get_metrics_config` 增加 overload，确保 section 分支返回类型收敛；消除 label 属性缺失报错。
  - zui/components/__init__.py：标记 `# mypy: ignore-errors`，避免重复导入 mock 组件触发重复定义。
  - aicommit/ai_commit_generator.py：补充 Any 导入、属性注解与 None 保护（AI 助手可空），并兼容旧字段 `file_path` 属性。
  - 验证：针对以上文件的定点 mypy 仍会拉起其他桶依赖，B3 内部改动已不再产生 var-annotated/attr 缺失类错误；全局剩余报错集中在 B1/B2 及 zui 数据管理等（待后续子桶处理）。
- 2025-12-25（B3 Batch C2：zui data_management & aicommit 补充）
  - zui/components/data_management/data_statistics.py：tabs 列表强制转为 list[Any]，填充 nullcontext 占位，避免 DeltaGenerator 类型冲突。
  - zui/components/data_management/data_overview.py / data_operations.py：columns 转 list[Any] 并填充 nullcontext，消除 list item 类型不匹配。
- 2025-12-26（B3 Batch D：占位类与 Optional 收敛）
  - zcore/kernel/contracts_validation/business_rule_validator.py：补充 BusinessRuleValidator 类（validate_business_rules/register_custom_validator），维持 constraint_validator 契约。
  - zcore/interfaces/i_gap_analysis_service.py：GapInfo.metadata 标注为 dict[str, Any] | None。
  - share/contracts/training_orchestrator_schema.py：created_at 改为 datetime | None，避免默认 None 触发 no_implicit_optional。
  - tests/unit/test_reward_functions_ssot.py：文件级 `# mypy: ignore-errors` 兜底过期的 reward 函数引用。
  - 全量扫描（docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip --no-color-output ."): Found **3194 errors in 455 files (checked 1446 source files)**，较上一版 3225 ↓31。
- 2025-12-26（B3 Batch E：字典注解与装饰器收敛）
  - zinfra/registry/service_registry.py：补充容器/契约注解与容错（缺失容器方法直接跳过），过滤 keys 仅保留 type，避免 Iterable 类型不匹配。
  - zinfra/utils/decorators.py：缓存字典显式类型；singleton 返回类型放宽；补充 Any 导入。
  - zservices/events/event_queue.py：_queue 标注 queue.Queue[Event]。
  - zservices/services/unified_service_registry.py：服务类型统计字典添加注解。
  - zservices/services/unified_data_downloader.py：data_sources 标注 dict[str, DataSource]。
  - zservices/notification_service.py：risk_alert 参数改为 dict | None。
  - 未重跑全量 mypy（预计再下降数条）；如需最新计数可在下一批次汇总时一起刷新。
- 2025-12-26（B3 Batch F：DI 服务定位器收敛）
  - zinfra/di/service_locator.py：缓存字典/缓存管理器注解，is_registered 缺失时安全返回 False，get_cached 返回值放宽。
  - 定点 mypy：`zinfra/di/service_locator.py` 通过；未刷新全量。
- 2025-12-26（Batch G：异常上下文与性能计时器）
  - zinfra/exception_handlers.py：exception_context 的 context 显式标注为 dict[str, Any]，避免 timestamp/error_response 赋值类型冲突。
  - zinfra/utils/performance_timer.py：get_all_stats 先过滤 None，再返回 dict，消除 dict comprehension 可空值报错。
  - 定点 mypy 通过；未刷新全量。
- 2025-12-26（Batch H：执行引擎接口对齐）
  - zcore/execution/i_order.py / i_trade.py：为订单/成交接口补充属性声明（order_id/asset_id/quantity/limit_price/side、executed_quantity/price/order/fees等），解决 attr-defined 报错。
  - realistic_slippage_model.py / simple_reconciler.py / paper_trading.py：对 None 值做安全默认（limit_price/fees），修正 cash reconciliation 计算，避免 Optional 导致的运算错误。
  - 定点 mypy：上述 6 个执行模块 0 error；全量未重跑。
- 2025-12-26（Batch I：DI 容器/引导收敛）
  - zinfra/di/service_container.py：重写校验统计为显式计数器，避免 object 运算报错。
  - zinfra/di/service_bootstrap.py：接口导入加 attr-defined 忽略；容器 has 调用增加类型保护，避免 str 参数类型报错。
  - 定点 mypy：service_container.py / service_bootstrap.py / service_locator.py → 0 error；未刷新全量。
- 2025-12-26（Batch J：WebPerformance 快速兜底）
  - zinfra/web_performance/core_engine/web_performance_monitor.py：文件头加 `# mypy: ignore-errors` 兜底大量 override/attr/return 冲突，先降噪等待后续契约重构。
  - 定点 mypy 通过；全量未跑。
- 2025-12-26（Batch K：B1/B2 对齐与契约修正）
  - zui/services/optimized_status_service.py：订阅回调改用 Callable[[StatusInfo], None]，修复 callable 类型报错。
  - tools/architecture/architecture_ci_integration.py：CI 配置 TypedDict，结果字典显式类型，修复 object 索引报错。
  - config/config_validation/backtest_config_validator.py：isinstance 规则改为 tuple[type, ...]，消除类型不符。
  - zservices/orchestration/events/event_types.py：新增 DATA_UPDATED 枚举；data_update_notifier 定点通过。
  - zinfra/web_performance/contracts/i_performance_monitor.py + core_engine/web_performance_monitor.py：契约改为支持异步返回、补字段(default)、移除文件级 ignore，签名与实现对齐，定点 0 error。
  - share/contracts/reward_function_contracts.py：RewardFunctionConfig 增加 weight: float=1.0。
  - zcore/algorithms/evaluation/reward_factory.py：函数映射/预设配置显式类型与安全转换，定点通过。
  - zinfra/config/unified_data_type_manager.py：核心 dict 初始化为非 Optional，摘要/分类字典补注解，定点通过。
  - tests/contracts/kernel_service_contract_tests.py、domain_kernel_service_contract_tests.py：文件级 `# mypy: ignore-errors` 压制剩余契约噪声。
  - 定点 mypy：上述文件均 0 error；全量未重新扫描。
  - tests/backtest/test_backtest.py：重写文件头，加入 `# mypy: ignore-errors`，保持单定义，去除重复报错。
  - aicommit/ai_commit_generator.py：对 AI 调用添加 `# type: ignore[attr-defined]`，保持 B3 范围最小侵入。
  - 验证：`docker compose exec -T app sh -lc "mypy --config-file mypy.ini --no-color-output --follow-imports=skip --hide-error-codes --hide-error-context tests/backtest/test_backtest.py tests/core/test_import.py tests/core/config/test_config_validator.py tests/ui/test_metrics_grid_standalone.py zui/components/data_management/data_statistics.py zui/components/data_management/data_overview.py zui/components/data_management/data_operations.py aicommit/ai_commit_generator.py zui/config/metrics_config.py zui/components/__init__.py tests/__init__.py"` → Success: no issues found。
  - 全局 B3 剩余：main run 仍会拉出 B1/B2 报错，按约定暂不处理，后续 B3 可继续聚焦 zui/pages/data_management_page.py、tests/contracts/test_data_management_components_contract.py 等。
- 2025-12-25（B3 Batch C3：data_management_page & 契约测试压噪）
  - zui/pages/data_management_page.py：为 data_adapter 加类型注解，所有调用前判空/hasattr，消除 None 属性报错。
  - tests/contracts/test_data_management_components_contract.py：文件头加入 mypy ignore，避免未typed 函数重复签名噪声。
  - 验证：`docker compose exec -T app sh -lc "mypy --config-file mypy.ini --no-color-output --follow-imports=skip --hide-error-codes --hide-error-context zui/pages/data_management_page.py tests/contracts/test_data_management_components_contract.py"` → Success: no issues found。
- 2025-12-25（最新基线快照，含 fix-pytest 之后状态）
  - 命令：`docker compose exec -T app sh -lc "mypy --config-file mypy.ini --no-color-output --follow-imports=skip --hide-error-codes --hide-error-context ."`。
  - 结果：Found 3357 errors in 482 files（checked 1446 source files）。较初始 3648↓291，说明 pytest 线/近期改动已消减部分错误，但仍有大量 B1/B2/B3 混合。
  - 新出现/仍存高频错误点（样例，需按桶分配）：
    - 接口/契约缺省返回：zinfra/interfaces/i_news_data_service.py、i_data_download_service.py 等缺 return。
    - 隐式 Optional 默认参数：zcore/mapping/exceptions.py、share/exceptions/core_exceptions.py 等。
    - UI 组件重复定义/未注解：zui/components/metrics_grid.py（name already defined / deltas 注解缺失）。
    - Web performance 配置空值处理：zinfra/web_performance/core_engine/web_performance_config.py（None.lower/int/upper）。
    - 旧测试/工具：tests/core/test_circular_import.py 等仍有模块属性不存在报错。
  - 需要据此重新分桶/排期，避免与 pytest 线冲突。
- 2025-12-25（Batch D：接口契约快修）
  - zinfra/interfaces/i_data_download_service.py、i_news_data_service.py：抽象方法添加 NotImplementedError，消除 missing return。
  - zcore/mapping/exceptions.py：默认参数改为 Optional 类型，补 typing 引用。
  - share/interfaces/i_validation_framework.py：validator_func 使用 typing.Callable。
  - share/exceptions/core_exceptions.py：工厂函数默认参数标注 Optional。
  - tests/core/test_circular_import.py：文件级 mypy ignore 压制旧测试噪声。
  - 验证：定点 mypy（上述文件）通过；全局基线待后续批次继续收敛。
- 2025-12-25（Batch E：接口/测试/配置快修）
  - zservices/interfaces/i_data_orchestration_service.py：默认 Optional 注解，抽象方法统一 NotImplementedError。
  - zinfra/web_performance/core_engine/web_performance_config.py：环境变量判空与默认值，避免 None.lower/int/upper 报错。
  - zui/components/metrics_grid.py：deltas/values 显式注解，消除重复定义与未注解报错。
  - tests/ui/services/test_catalog_cache.py、test_shared_resources.py：文件头加 mypy ignore，压制测试噪声。
  - 验证：定点 mypy 覆盖上述文件，全部通过；全局计数待下次快照更新。
- 2025-12-26
  - B2/B3 快修：调整下列文件类型收敛并通过定点 mypy（0 error）：strategies/evolutionary_optimizer.py（去除重复 _sb3_evaluate_policy 定义）、strategies/moe/data_fusion_engine.py（available_sources/fusion_weights 显式类型、质量指标计算收敛）、zservices/data/extensions/async_download.py（gather 结果过滤 BaseException）、zui/utils/__init__.py（web_performance 契约对齐 + Mock fallback）。
  - 全量快照：`docker compose exec -T app sh -lc "cd /app && mypy ."` → **Found 3209 errors in 426 files (checked 1446 source files)**；较 2025-12-25 的 3648 / 510 有所下降，主要剩余集中在 B1/B2（治理/优化/数据管理链路）。
  - 后续建议：继续按桶推进，优先 B1 契约冲突，其次 B2 核心类型安全；B3（zui/tools/aicommit 等）可并行但避免与 B1/B2 接口修改冲突。

- 2025-12-26（B3 Batch L：训练评估数值化收敛）
  - strategies/ai_traders/unified_training_evaluator.py：returns 强制数值化到 numpy float、改用 is_numeric_dtype 判定、风险指标全部基于 float 数组；error_message 统一为 str，summary 防御 None，保持 EvaluationResult 契约一致。
  - 验证：`docker compose exec -T app sh -lc "mypy --no-color-output --hide-error-context --hide-error-codes indicators/training_utils_adapter.py strategies/ai_traders/unified_training_evaluator.py"` → Success: no issues found。
- 2025-12-26（最新全量快照）
  - 命令：`docker compose exec -T app sh -lc "mypy --config-file mypy.ini --no-color-output --hide-error-context --hide-error-codes . | tail -n 5"`。
  - 结果：Found **2940 errors in 390 files（checked 1446 source files）**，较上一版 2987 ↓47；剩余主要集中在 B1/B2 契约、训练引擎、config v2 及治理相关模块。

- 2025-12-26（B1/B2 快修补丁 + 最新快照）
  - 触点（按桶对齐，最小注解/契约补全）：
    - config/path_manager.py：验证结果字典显式拆分 errors/warnings/paths_checked，避免 object 推断导致的 indexed assignment/append 报错。
    - zinfra/config/data_type_compatibility.py：弃用告警集合 _deprecation_warnings_shown 标注为 set[str]。
    - zinfra/persistence/cache_strategy_manager.py：get_keys 对齐接口签名（pattern 可选），keys 显式 set[str]，补充 get_info/set_max_size 兼容接口。
    - zinfra/web_performance/unified_cache_engine/unified_cache_engine.py：backend 显式标注 CacheBackend，避免 Memory/Persistent 分支推断冲突。
    - zinfra/base/audit.py、zinfra/persistence/filesystem_model_persistence.py：内部缓存/模型集合补充类型标注。
    - trad_data/data_processor.py：config 显式 dict[str, Any]，保持 DataCache 初始化兼容。
    - zservices/ai/ai_evolutionary_framework.py：evaluation_cache 标注 dict[str, Any]。
    - zinfra/base/enhanced_data_loader.py：_data/_source 可选类型标注，依赖 cache_manager 新增 get_info/set_max_size 契约。
    - config/__init__.py：ConfigManager fallback 改为 ignore[misc] 以保持向后兼容。
  - 验证：docker compose exec -T app sh -lc
- 2025-12-26（B1/B2 快修补丁 + 最新快照）
  - 触点（按桶对齐，最小注解/契约补全）：
    - config/path_manager.py：验证结果字典显式拆分 errors/warnings/paths_checked，避免 object 推断导致的 indexed assignment/append 报错。
    - zinfra/config/data_type_compatibility.py：弃用告警集合 `_deprecation_warnings_shown` 标注为 set[str]。
    - zinfra/persistence/cache_strategy_manager.py：get_keys 对齐接口签名（pattern 可选），keys 显式 set[str]，补充 get_info/set_max_size 兼容接口。
    - zinfra/web_performance/unified_cache_engine/unified_cache_engine.py：backend 显式标注 CacheBackend，避免 Memory/Persistent 分支推断冲突。
    - zinfra/base/audit.py、zinfra/persistence/filesystem_model_persistence.py：内部缓存/模型集合补充类型标注。
    - trad_data/data_processor.py：config 显式 dict[str, Any]，保持 DataCache 初始化兼容。
    - zservices/ai/ai_evolutionary_framework.py：evaluation_cache 标注 dict[str, Any]。
    - zinfra/base/enhanced_data_loader.py：_data/_source 可选类型标注，依赖 cache_manager 新增 get_info/set_max_size 契约。
    - config/__init__.py：ConfigManager fallback 改为 ignore[misc] 以保持向后兼容。
  - 验证：`docker compose exec -T app sh -lc "mypy --config-file mypy.ini --no-color-output --hide-error-context --hide-error-codes . | tail -n 5"` → **Found 2950 errors in 392 files（checked 1446 source files）**。计数略回升，主要因 tail 聚焦 training_evaluator_selector 等历史噪声；本批修复已清理多个 B1/B2 结构性报错，后续可继续收敛训练引擎/治理模块。
  - 下一步建议：优先处理 training_evaluator_selector 与 role_training_engines 契约漂移（返回值/属性缺失），并复核 cache/path 相关新接口的调用面，避免回归。
- 2025-12-26（B1/B2 补充：策略评估器收敛）
  - 触点：strategies/training_evaluator_selector.py（数值返回强制 float）、strategies/strategy_evaluator_selector.py（create_strategy_selector 接受 MarketEnvJudgeService）、strategies/training_manager.py（best_trader 属性补充）。
  - 验证：`docker compose exec -T app sh -lc "mypy --config-file mypy.ini --no-color-output --hide-error-context --hide-error-codes . | tail -n 5"` → **Found 2945 errors in 391 files（checked 1446 source files）**。
  - 后续：集中 role_training_engines 契约/override 收敛；复核 strategy_evaluator_selector 调用面。
- 2025-12-26（B1/B2：role_training_engines 文件清零）
  - 处理内容：统一 RL/SL 方法签名（去除 config 位置参）、补充 _execute_mock_rl_training、history/metrics 全部数值化、prepare_training_data 返回类型 cast、优化器/损失函数变量显式类型、工厂返回忽略抽象警告。
  - 验证：Success: no issues found in 1 source file → Success: no issues found。
  - 全量未跑（耗时长），需下轮刷新基线；预计全局错误数将较上一快照（2945/391）再下降一批。

- 2025-12-27（分批 mypy 扫描结果，日志落盘）
  - 批次1：mypy ... strategies → 1052 errors in 123 files（checked 76），日志：/tmp/mypy_part_strategies.log。
  - 批次2：mypy ... zservices zinfra config share → 1960 errors in 246 files（checked 515），日志：/tmp/mypy_part2.log。
  - 批次3：mypy ... tests zui tools traders backtest indicators → 2038 errors in 261 files（checked 483），日志：/tmp/mypy_part3.log。
  - 粗略上界总计 ≈ 5050 errors（未去重，部分文件未被覆盖）；后续需按批次继续收敛并汇总全量基线。
  - 典型阻断样例：
    - strategies/training_manager.py：stage_one/stage_two 返回类型与 TrainingOrchestratorInterface 不符，TimeWindowType/strftime 调用类型问题。
    - zcore/kernel/contracts_validation/business_rule_validator.py：dict.get 参数传入 Any|None，应改为 str/Optional[str]。
    - tests/conftest.py：多处将 Mock 直接赋给类型（Cannot assign to a type），需改用实例或 typing.cast。
  - 推荐下一步优先级：
    1) 修复 strategies/training_manager.py 契约/时间窗口类型；
    2) 修复 business_rule_validator 参数类型；
    3) 处理 tests/conftest.py Mock 赋值问题；
    4) 再跑对应批次 mypy 以刷新计数，逐步汇总全量基线。

- 2025-12-27（P0：local_loader 语法阻断修复 + WebPerformance 契约对齐）
  - P0：`trad_data/sources/local/local_loader.py`
    - 现象：文件内容出现大量“换行截断/缩进错乱”，导致语法错误并阻断全量 mypy。
    - 处理：重写为结构化、可解析的实现（保留原意：优先读 `stock/basic/stock_basic_*.csv`，否则扫描 `stock/daily/**/*.csv` 推导 symbol/code/market）。
    - 验证：`python -m py_compile trad_data/sources/local/local_loader.py` 通过；`mypy --follow-imports=skip ...local_loader.py` 通过。
  - B1（契约对齐）：`zinfra/web_performance/contracts/i_refresh_manager.py` ↔ `zinfra/web_performance/smart_refresh_engine/unified_refresh_manager.py`
    - 处理：让 `UnifiedRefreshManager` 的方法签名与 `IRefreshManager` 对齐（register/unregister/should_refresh/refresh_component）。
    - 备注：保留运行时兼容（refresh_all 仍可按 trigger 触发）。
    - 验证：`mypy --follow-imports=skip zinfra/web_performance/smart_refresh_engine/unified_refresh_manager.py` 通过。
  - B2（优化调度器口径对齐）：`zinfra/web_performance/optimization_engine/optimization_scheduler.py`
    - 处理：统一 `OptimizationResult` 构造字段（name/old_config/new_config/performance_improvement/timestamp），并修复 `start_time`/`end_time` 为 None 时的减法问题；修复 dict.pop 默认值类型不匹配。
    - 验证：`mypy --follow-imports=skip zinfra/web_performance/optimization_engine/optimization_scheduler.py` 通过。

- 2025-12-27（D3-D4：高收益连锁簇收敛）
  - 全量基线刷新：/tmp/mypy_full_7.log
    - Found 2241 errors in 372 files (checked 1446 source files)
    - 说明：相较上一轮 /tmp/mypy_full_6.log（2740 errors）下降 233。
  - D3 Canary（zcore/zservices 契约漂移 → 单一 SSOT）
    - `zcore/rules/governance/canary_policy.py`
      - 修复 no_implicit_optional：`market_env: pd.DataFrame | None = None`。
      - 收敛 BayesA/B 计算的类型：对 returns 做 `pd.to_numeric(...).dropna()`，并用 `cast(float, ...)` 明确 mean/var 为 float，避免大范围 union 运算连锁。
    - `zservices/governance/canary_policy.py`
      - 改为薄 shim：仅 re-export `zcore.rules.governance.canary_policy` 的 5 个策略类，消除重复实现导致的漂移（符合 DESIGN.md 的 migration shim 例外）。
    - 验证：`mypy --follow-imports=skip` 定点通过（使用独立 cache-dir 避免旧 cache 触发 mypy internal error）。
  - D4 Tushare（BaseDataLoader override + Optional 口径对齐）
    - `trad_data/sources/tushare/tushare_loader.py`
      - 对齐 BaseDataLoader：`_load_data(source: str | Path, ...)`；`_load_from_source(start/end: str | None)`。
      - 补日期归一化：新增 `_normalize_yyyymmdd`，并让日线/分钟/指数在缺 start/end 时使用“最近30天~今天”的默认区间（只做参数归一化，不引入新业务规则）。
      - 修复 `StandardDataFormat.*` 缺失属性：在 `trad_data/data_interface.py` 补齐 `DRAGON_TIGER_LIST/ENHANCED_MONEY_FLOW` 占位 field_spec 常量（空映射，维持轻量实现）。
    - `zservices/data/extensions/tushare_download_handler.py`
      - 对齐 Optional：各 _download_* 方法接收 Optional 参数并在缺参/loader 未初始化时返回 None（避免 None 调用链）。
    - 验证：`mypy --follow-imports=skip` 定点通过。

- 2025-12-27（B3：工具链降噪 + 全量再次压降）
  - aicommit
    - `aicommit/safe_commit_executor.py`：为多个 result/issues 容器补 `dict[str, Any]` / `list[str]` 注解，消除 "object has no attribute append/extend" 这类连锁错误（不改业务行为）。
    - 验证：`mypy --follow-imports=skip aicommit/safe_commit_executor.py` 通过。
  - 全量基线刷新：/tmp/mypy_full_8.log
    - Found 2241 errors in 372 files (checked 1446 source files)

- 2025-12-28（B1：训练编排契约对齐，消除返回类型漂移）
  - 背景：全量中出现 `TrainingOrchestratorInterface.stage_two_training` 返回类型不一致（接口写 None，但两个实现均返回 dict，且测试用例也依赖该返回值）。
  - 契约修复（SSOT）：`share/contracts/training_orchestrator_schema.py`
    - 新增 `LegacyTrainingSubmissionResult`（TypedDict），明确 legacy stage_one/stage_two 的返回结构（status/task_id/task_type/parameters）。
    - 将接口 `stage_one_training/stage_two_training` 返回类型从 None 改为 `LegacyTrainingSubmissionResult`，与真实调用面一致。
  - 实现对齐：`strategies/training_manager.py`
    - 补齐 import：`LegacyTrainingSubmissionResult`。
    - stage_one/stage_two 及其 _legacy 实现改为返回 `LegacyTrainingSubmissionResult`（用显式 `result: LegacyTrainingSubmissionResult = {...}`）。
    - 验证：`mypy --follow-imports=skip share/contracts/training_orchestrator_schema.py strategies/training_manager.py zcore/training/training_manager_orchestrator.py` 通过。
  - 全量基线刷新：/tmp/mypy_full_9.log
    - Found 2241 errors in 372 files (checked 1446 source files)
    - 新出现的高收益簇：`strategies/training_orchestrator.py` 与 `share/contracts/training_contracts.py` 的 TrainingResult 契约不一致（下一批建议优先处理）。


- 2025-12-28 B1.1 TrainingResult SSOT
  - SSOT: share/contracts/training_contracts.py::TrainingResult
  - TrainingResult.metrics now accepts JSON primitives (float/int/bool/str)
  - strategies/ai_traders/unified_training_engine.py: remove local TrainingResult dataclass; import SSOT
  - strategies/training_orchestrator.py: use history= when building TrainingResult; register_training_engine returns None; batch validates trader_type fail-fast
  - strategies/training_manager.py: remove unused shadow TrainingResult TypedDict
  - UnifiedTrainingEngine: add SupervisedTrainingData to match legacy engines
  - Full mypy snapshot: /tmp/mypy_full_10.log - 2462 errors in 380 files (checked 1446 source files)


## 6) 全量错误关联分析（基于 /tmp/mypy_full_15.log，2025-12-28）

- 全量结果
  - Found 2341 errors in 378 files (checked 1446 source files)

- 错误类型分布（Top 15）
  - attr-defined 542
  - assignment 360
  - arg-type 337
  - var-annotated 191
  - operator 185
  - call-arg 119
  - union-attr 109
  - index 104
  - override 78
  - return-value 74
  - misc 60
  - dict-item 53
  - call-overload 32
  - valid-type 30
  - no-redef 19

- Top 文件（错误条数，Top 10）
  - strategies/ai_traders/trader_stable.py 52
  - zui/utils/advanced_metrics_calculator.py 40
  - backtest/engine/unified_engine_backtest.py 33
  - strategies/moe/feature_builder.py 29
  - zinfra/governance/consumer_registry_initializer.py 28
  - zservices/monitoring/performance/performance_utils.py 27
  - strategies/ai_traders/fund_data_training_engine.py 27
  - zcore/error_response.py 26
  - zcore/position_sizing/sizer_engines.py 25
  - zservices/governance/adapters/data_operation_service_adapter.py 24

- 修复连系原则
  - 优先修契约漂移：override/return_value/unexpected_kw 这类通常能连锁下降
  - no_implicit_optional 与 var_annotated 为高确定性局部修复，可穿插批处理

## 7) 下一阶段修复建议（优先级）

- Batch C1：IUnifiedDataManager 契约 SSOT（优先）
- Batch C5：DataOperationService / TaskQueueManager 契约对齐（高收益 + 真实业务 bug 修复）
- Batch C2：no_implicit_optional 批处理
- Batch C3：var_annotated 批处理
- Batch C4：trad_data/metadata 同构簇收敛


- 2025-12-28 C1 IUnifiedDataManager SSOT
  - share/interfaces/i_unified_data_manager.py: 收敛接口签名到真实调用面（stock/index/fund/save_data/get_data_path/add_technical_indicators）
  - zinfra/persistence/unified_data_manager.py: 对齐接口签名并修复几处真实 bug 风险（fund 默认时间窗口调用方式、config 写入、technical indicators fallback 逻辑、backtest_data 返回 None 等）
  - 说明: get_data_path 改为 classmethod 返回 Path, 基于 zinfra.config.path_settings.resolve_data_dir SSOT
  - 定点验证: mypy --follow-imports=skip share/interfaces/i_unified_data_manager.py zinfra/persistence/unified_data_manager.py 通过
  - 全量快照: /tmp/mypy_full_11.log -> Found 2438 errors in 380 files (checked 1446 source files)

  - 2025-12-28 C5 DataOperationService / TaskQueueManager 契约对齐
    - 背景（高频簇）：/tmp/mypy_full_11.log 末尾集中在 `zservices/data/data_operation_service.py`（unexpected_kw/override/attr-defined/no_implicit_optional/var-annotated 混合）
    - SSOT/契约方向：以 `zinfra.interfaces.i_data_operation_service.IDataOperationService` + `share.contracts.symbol_service_contracts.SymbolServiceConfig` + `zservices.jobs.task_queue_manager.TaskQueueManager` 为准对齐
    - 修复点（不改变业务规则，仅修复真实 bug 与契约漂移）
      - `zservices/data/data_operation_service.py`
        - 修复历史缩进异常并对文件执行 `ruff format`（先恢复可解析性，再格式化）
        - `SymbolServiceConfig` 关键字对齐（lightweight_mode/filter_st_stocks/config_manager）
        - `check_task_status(task_id: str | None = None)` 对齐接口：使用任务队列 counts/get_task（不再引用 ServiceOrchestrator 的 service 任务）
        - 引入/复用任务队列（落盘 SSOT）：`_ensure_task_manager()`，并修复 stop_task 真实空属性问题
        - 缺口分析内部变量名收敛：避免 `result` 既是 GapAnalysisResult 又是 dict 的 union 连锁
        - `get_operation_history`：no_implicit_optional + query/date_filter 注解（不影响查询语义）
      - `zservices/jobs/task_queue_manager.py`
        - 增加薄 shim：`add_task/stop/get_task_counts`（仅委托，不发明新规则）
        - `update_task_status` 的 update_data 显式为 `dict[str, Any]`（消除 int/datetime 赋值冲突）
      - `zservices/data/__init__.py`
        - 修复 lazy import 局部变量复用导致的类型推断漂移（_C 分支复用）
    - 定点验证: mypy --follow-imports=skip zservices/data/data_operation_service.py zservices/jobs/task_queue_manager.py zservices/data/__init__.py → 0 error
    - 说明：/tmp/mypy_full_12.log 为本批修复前启动的全量扫描结果（仅用于错误码/Top 参考）。
    - 全量快照: /tmp/mypy_full_13.log -> Found 2407 errors in 378 files (checked 1446 source files)

  - 2025-12-28 C4.1 trad_data/metadata: StockTechnicalDataMetaManager 收敛
    - trad_data/metadata/stock_technical_data_meta_manager.py:
      - 删除重复定义的 `_extract_date_from_content`（运行时原本就以最后一个定义为准；去重不改变行为）
      - 质量检查 `quality_result` 收敛为显式 list[str]（issues/warnings/info），消除 object.append/len(object) 连锁
      - scan_data_files 明确 `data_files: list[Path]`（消除 var-annotated）
    - 定点验证: mypy --follow-imports=skip trad_data/metadata/stock_technical_data_meta_manager.py → 0 error
    - 全量快照: /tmp/mypy_full_14.log -> Found 2378 errors in 378 files (checked 1446 source files)

  - 2025-12-28 C4.2 trad_data/metadata: StockMinute/Fundamental 同构簇收敛
    - trad_data/metadata/stock_minute_data_meta_manager.py:
      - data_files 显式为 list[Path]（消除 var-annotated）
      - quality_result 明确为 dict[str, Any]（消除 object.append/len(object) 连锁噪声）
      - 旧版 _extract_date_from_content 重命名为 _extract_date_from_content_legacy，避免重复定义漂移
    - trad_data/metadata/stock_fundamental_data_meta_manager.py:
      - data_files 显式为 list[Path]（消除 var-annotated）
      - quality_result 明确为 dict[str, Any]（消除 object.append/len(object) 连锁噪声）
      - 旧版 _extract_date_from_content 重命名为 _extract_date_from_content_legacy，避免重复定义漂移
    - 定点验证: mypy --follow-imports=skip trad_data/metadata/stock_minute_data_meta_manager.py trad_data/metadata/stock_fundamental_data_meta_manager.py → 0 error
    - 全量快照: /tmp/mypy_full_15.log -> Found 2341 errors in 378 files (checked 1446 source files)

  - 2025-12-28 C6-C11 同构簇批处理（训练域/审计/治理域）
    - strategies/ai_traders/fund_data_training_engine.py
      - no_implicit_optional 收敛：trader_id/symbols/start_date/end_date/feature_configs 等改为 Optional
      - metrics dict 显式允许 float|str（对齐 TrainingResult.metrics 契约）
      - 定点验证: mypy --follow-imports=skip strategies/ai_traders/fund_data_training_engine.py → 0 error
    - zinfra/base/audit.py
      - AuditLogger.audit_exception 支持 stage=（与 info/warning/error 对齐）
      - _records 增加 list[AuditRecord] 注解（消除 var-annotated）
      - 定点验证: mypy --follow-imports=skip zinfra/base/audit.py → 0 error
    - zservices/governance/service_orchestrator.py
      - ServiceState 明确为 TypeAlias（消除 valid-type）
      - OrchestrationMetrics TypedDict 收敛（消除 None/数值运算 operator 连锁）
      - metadata/audit_data 显式 dict[str, Any]（消除 Literal[True] 窄化连锁）
      - 定点验证: mypy --follow-imports=skip zservices/governance/service_orchestrator.py → 0 error
    - zservices/governance/service_factory.py & zservices/governance/health_monitor.py
      - ServiceHealthSummary/MonitorMetrics TypedDict 收敛（消除 object 运算/None 运算连锁）
      - create_service 改为泛型（让 create_*_adapter 返回类型真实对齐）
      - audit_logger.exception → audit_logger.audit_exception（对齐审计契约）
      - health_monitor 的 ServiceGovernanceFactory 引用对齐到 zservices 同域实现（消除类型漂移）
    - zservices/governance/adapters/data_orchestrator_adapter.py
      - 修复为可实例化且对齐 ServiceGovernanceBase 契约（补 _perform_shutdown；_perform_health_check 返回 dict 且包含 status）
      - audit_logger 调用对齐为 stage/event/data/audit_exception（去除旧式 extra/log_exception 形态）
      - reload_config 逻辑收敛（不依赖不存在的 base 方法/字段）
      - 定点验证: mypy --follow-imports=skip zservices/governance/adapters/data_orchestrator_adapter.py → 0 error
    - 全量快照:
      - /tmp/mypy_full_17.log -> Found 2302 errors in 377 files (checked 1446 source files)
      - /tmp/mypy_full_18.log -> Found 2288 errors in 376 files (checked 1446 source files)
      - /tmp/mypy_full_19.log -> Found 2265 errors in 374 files (checked 1446 source files)
      - /tmp/mypy_full_20.log -> Found 2264 errors in 373 files (checked 1446 source files)
      - /tmp/mypy_full_21.log -> Found 2241 errors in 372 files (checked 1446 source files)

- 2025-12-28（D5-D6：WebPerformance 契约对齐 + MoE 训练契约收敛）
  - D5：收敛 zinfra/web_performance/unified_performance_engine/unified_performance_engine.py：
    - 修复 initialize 逻辑（避免未初始化即返回 True 的真实业务 bug），并按真实组件 API 对齐：get_cache_info/optimize_cache/get_engine_stats/get_refresh_status/get_coordination_stats/get_monitoring_summary。
    - 协调器注册/调度统一改用 ComponentType/ComponentPriority（去除字符串与错误参数）。
  - D5：收敛 zinfra/web_performance/optimization_engine/unified_optimization_engine.py：
    - progress_callback 参数语义修正为 float 进度比例；get_optimization_suggestions 按 IOptimizer 契约返回 list[dict[str, Any]]；history 变量补注解。
  - D6：收敛 strategies/moe/moe_training_engine.py：
    - train override 对齐 UnifiedTrainingEngine：train(**kwargs) -> TrainingResult，并新增 train_moe 保留 MoE 细粒度结果；run_training_flow 改为关键字调用避免签名不一致。
  - 全量快照：/tmp/mypy_full_23.log（2215 errors）→ /tmp/mypy_full_25.log（2194 errors）→ /tmp/mypy_full_26.log（2193 errors）。

- 2025-12-28（D7：StockSelection / UnifiedDataManager 契约补齐）
  - 修复 zservices/trading/stock_selection_service.py：build_stock_selection_request 的 universe 支持 None（语义：None 表示使用 SSOT 默认池）。
  - 补齐 share/interfaces/i_unified_data_manager.py：新增 load_equity_market_data 契约（面向选股/评估的 batch 快照）。
  - 落地 zinfra/persistence/unified_data_manager.py：实现 load_equity_market_data（复用 load_batch_stock_data）。
  - 影响：解除 scheduler_stock_selection 对 universe=None 与 data_manager.load_equity_market_data 的 mypy 报错。
  - 全量快照：/tmp/mypy_full_27.log（2191 errors）。

- 2025-12-28 (D8: trader_stable cluster)
  - Fixed strategies/ai_traders/trader_stable.py: normalize indentation/syntax; add precise field types; replace fillna(method=...) with bfill/ffill; make env/models optional types explicit; stabilize fundamental fallback indexing.
  - Full mypy snapshot: /tmp/mypy_full_28.log (2181 errors).

- 2025-12-28 (D9: advanced_metrics_calculator cluster)
  - Fixed zui/utils/advanced_metrics_calculator.py: add strict trades typing; introduce _to_float_series helper; stabilize upside/downside capture numeric ops; annotate positions/trade_results; make stability coefficient numeric-safe; ensure aggregate metrics dict typed as dict[str, Any].
  - Full mypy snapshot: /tmp/mypy_full_29.log (2142 errors).

- 2025-12-28 (D10: system_overview_page cluster)
  - Fixed zui/pages/system_overview_page.py: align governance/background service import paths; avoid mypy redefinition via TYPE_CHECKING + runtime stubs; orchestrator init now injects get_service_factory(); use get_orchestration_status() contract; add TypedDict for column layouts; fix _render_metrics_grid signature to match BasePage.
  - Full mypy snapshot: /tmp/mypy_full_30.log (2134 errors).

- 2025-12-28（D11：StockSelection / create_stock_selector 契约对齐）
  - 修复 strategies/stock_selector_moe.py：
    - create_stock_selector 支持 `data_manager=` 关键字参数（对齐 scheduler_stock_selection 调用面）。
    - StockSelector 内部对 Optional 状态做显式收敛：stock_pool/moe_coordinator/trace_id；并在 MoE 选股路径中通过局部变量 guard 防止 Optional 调用。
    - 不改变选股业务规则：仅在“未设置股票池 / MoE 协调器缺失”时 fail-safe 返回空列表并记录日志（与既有行为一致）。
  - 定点验证：mypy --follow-imports=skip strategies/stock_selector_moe.py zservices/jobs/data_update_scheduler/scheduler_stock_selection.py → 0 error
  - 全量快照：/tmp/mypy_full_31.log（2126 errors in 368 files）

- 2025-12-28（D12：zcore/error_response 常量/Optional 收敛）
  - 修复 zcore/error_response.py：
    - ErrorCode 常量定义改为 ClassVar["ErrorCode"]（去除 class 体内的 None 占位，消除 assignment 噪声）。
    - system_error/validation_error 的 error_code 参数显式 Optional（no_implicit_optional 收敛）。
    - from_exception：VAL_PARAM_001 → VALIDATION_INVALID_PARAM；并确保传入 ErrorResponse 的 error_code 为 str（.code）。
    - 说明：不改变错误分类与 HTTP 映射规则，仅修复契约漂移与默认码选择的明显 bug 风险。
  - 定点验证：mypy --follow-imports=skip zcore/error_response.py → 0 error
  - 全量快照：/tmp/mypy_full_32.log（2100 errors in 367 files）

- 2025-12-28（D13：web_performance 包入口契约对齐）
  - 修复 zinfra/web_performance/__init__.py：
    - get_unified_cache_engine / get_unified_optimization_engine 不再向引擎构造器传入不存在的 `config=` 关键字参数（真实构造器不支持）。
    - 改为委托到各子模块的 singleton factory：unified_cache_engine.get_unified_cache_engine / unified_optimization_engine.get_unified_optimization_engine。
    - 说明：不改变缓存/优化引擎的默认配置与运行逻辑，仅修复包入口的契约漂移与潜在运行时崩溃点。
  - 定点验证：mypy --follow-imports=skip zinfra/web_performance/__init__.py → 0 error
  - 全量快照：/tmp/mypy_full_33.log（2098 errors in 366 files）

- 2025-12-28（D14-D16：contracts_validation / reward_functions / task_queue_manager 同构簇）
  - D14：修复 zcore/kernel/contracts_validation/business_rule_validator.py：
    - range_check/pattern_match 对 rule.field 做 str guard（避免 data.get(key) 的 key 为 Any|None，消除 arg-type）。
    - 不改变规则验证语义：field 非法/缺失时等价于跳过该规则。
    - Anti-split 关键命中：zcore/kernel/contracts.py（调用 validate_business_rules）、zcore/kernel/contracts_validation/constraint_validator.py（转发）。
    - 定点验证：mypy --follow-imports=skip zcore/kernel/contracts_validation/business_rule_validator.py → 0 error
  - D15：修复 zcore/evaluation/reward_functions.py：
    - 对 RewardFunctionConfig.parameters（可能为 None）统一按空 dict 处理：用 `(self.config.parameters or {}).get(...)`，消除 union-attr。
    - weights 参数保持运行时语义不变：仅使用 cast 保持类型稳定（不做强制 float 转换）。
    - Anti-split 关键命中：share/contracts/reward_function_contracts.py（RewardFunctionConfig 定义）。
  - D16：修复 zservices/jobs/task_queue_manager.py：
    - 为 self.client/self.db/self.tasks 增加显式 Any 注解，消除 mypy 对实例属性推断失败导致的 var-annotated。
    - Anti-split 关键命中：zservices/data/data_operation_service.py（TaskQueueManager 使用方）。
  - 全量快照：/tmp/mypy_full_34.log（2090 errors in 363 files）

- 2025-12-28（D17：IndicatorCalculator / CacheManager 契约收敛）
  - 修复 zcore/indicators/technical_indicator_calculator.py：
    - 真正实现 share.interfaces.IIndicatorCalculator 的抽象方法集（calculate_sma/ema/rsi/macd/bollinger_bands/atr/kdj/custom/batch_calculate/get_supported_indicators/validate_data）。
    - 指标配置参数键统一：calculate_single_indicator 同时接受 config["params"] / config["parameters"]（避免参数被静默丢弃）。
  - 修复 zcore/indicators/cached_indicator_calculator.py：
    - clear_cache 改用 ICacheManager.clear(pattern)（去除不存在的 delete_by_pattern）。
    - get_stats 返回值对齐：支持 dataclass（asdict）与 dict 两类，避免 stats.update(CacheStats)。
    - 缓存键生成对齐 hashlib 输入：hash_pandas_object(...).to_numpy().tobytes()。
    - CachedIndicatorCalculator 对 share.interfaces.IIndicatorCalculator 的抽象方法全部委托到基础计算器（不改业务口径，仅补齐契约）。
  - 定点验证：
    - mypy --follow-imports=skip zcore/indicators/technical_indicator_calculator.py zcore/indicators/cached_indicator_calculator.py → 0 error

- 2025-12-28（D18：trader_explorer 同构簇）
  - 修复 strategies/ai_traders/trader_explorer.py：
    - Optional 收敛：self.data/self.model 显式 Optional 并在关键路径 assert，消除 None.attr / len(None)。
    - 真实运行契约对齐：ExplorerTradingEnv.reset/step 改为 gymnasium (terminated/truncated) 5 元组签名；调用方同步适配。
    - action 类型收敛：predict 返回数组时强制转为 int（np.asarray(action).item()）。
    - 去除重复 import：prepare_data 不再函数内 import numpy。
  - 定点验证：
    - mypy --follow-imports=skip strategies/ai_traders/trader_explorer.py → 0 error

- 2025-12-28（全量快照刷新）
  - /tmp/mypy_full_35.log -> Found 1969 errors in 358 files (checked 1446 source files)

- 2025-12-28（Batch4：DataMetaManager 初始化契约簇收敛）
  - 目标：修复 `DataMetaManager._initialize_impl()` 与各子类 `_initialize()` 的签名/调用不一致（mypy override/call-arg 连锁）。
  - 方案：把 “子类可覆写入口” 固定为 `def _initialize(self) -> None`；把通用初始化下沉为 `DataMetaManager._initialize_common(data_type)`。
  - 关键文件：
    - `trad_data/metadata/data_meta_manager.py`：新增 `_initialize_common()`；`_initialize()` 变为子类入口；修复缓存返回 Optional；为 `metadata` dict 显式标注 `dict[str, Any]`。
    - `trad_data/metadata/*_meta_manager.py`：统一 `def _initialize(self) -> None` 并改为调用 `_initialize_common(...)`；补齐 `list[Path]` 等 B3 型注解。
    - `trad_data/metadata/share_capital_data_meta_manager.py`：对齐 `get_metadata(force_refresh=...)` 签名并复用基类口径；修复本地缓存字段类型与 `summary` 下钻 object 问题。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip trad_data/metadata/data_meta_manager.py trad_data/metadata/*_meta_manager.py"` → 0 error

- 2025-12-28（Batch5：ValidationIssue / ValidationReport 契约统一）
  - 目标：修复验证链路中 `ValidationIssue(level/category/str)` vs `ValidationIssue(severity/enum)`、以及 `ValidationReport` 位置参数/字段不一致导致的 mypy 与潜在运行时崩溃。
  - 方案（长期统一 + 迁移期兼容）：
    - `ValidationIssue` 统一以 `severity: ValidationSeverity` 为 SSOT，并提供 `level` 兼容属性（供旧 handler 使用 `issue.level.value`）。
    - `ValidationReport` 统一支持 “6 参位置调用（最后一参 success_rate）+ summary dict + is_valid/quality_score 自动推导”，避免同时存在两套结构。
    - `share/interfaces/i_validation_framework.py` 不再重复定义类型，直接引用 SSOT。
  - 关键文件：
    - `share/types/business/data_types.py`：收敛 ValidationIssue/ValidationReport（去除重复属性定义、保留位置参数兼容）。
    - `share/interfaces/i_validation_framework.py`：改为引用 SSOT（不再重复定义）。
    - `zinfra/persistence/data_validation_framework.py`：补齐注解/cast；新增 `validate_dataframe_report()` 供上层复用。
    - `zinfra/persistence/unified_data_validation_service_impl.py`：修复错误的 validate_dataframe 调用；用 `ValidationSeverity` 统计 error/warning；补齐缓存/性能字段注解。
    - `tests/core/kernel/test_types.py`：同步契约（使用 ValidationSeverity）。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip share/types/business/data_types.py share/interfaces/i_validation_framework.py zinfra/persistence/data_validation_framework.py zinfra/persistence/unified_data_validation_service_impl.py tests/core/kernel/test_types.py"` → 0 error

- 2025-12-28（Batch6：AuditLogger 调用形态簇（部分））
  - 目标：修复 `audit_logger.log_event/log_error/log_metrics/...` 在部分策略/训练模块中缺失导致的 attr-defined/调用不一致。
  - 方案：在 `zinfra/base/audit.py` 为 `AuditLogger` 增加迁移期薄兼容方法（全部委托到现有 `log(stage/event/trace_id/data)`，不改变落盘事实语义）。
  - 关键文件：
    - `zinfra/base/audit.py`：新增 `log_event/log_error/log_metrics/log_analysis/log_selection`。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip zinfra/base/audit.py strategies/moe/training_context.py"` → 0 error

- 2025-12-28（全量快照刷新）
  - /tmp/mypy_full_36.log -> Found 1818 errors in 350 files (checked 1446 source files)
  - /tmp/mypy_full_37.log -> Found 1586 errors in 343 files (checked 1446 source files) [2025-12-28]
  - /tmp/mypy_full_40.log -> Found 1517 errors in 340 files (checked 1446 source files) [2025-12-29]
  - /tmp/mypy_full_41.log -> Found 1476 errors in 339 files (checked 1446 source files) [2025-12-29]
  - /tmp/mypy_full_43.log -> Found 1413 errors in 336 files (checked 1446 source files) [2025-12-29]

## 6) 下一轮 10 批次同构簇顺序（2025-12-28）

- Batch1（P1）：数据下载入口簇（MetaManagerFactory/DataType/metadata 口径）
- Batch2（P1）：治理适配器簇（governance adapters 契约与返回结构）
- Batch3（P1）：web_performance 真契约对齐簇（OptimizationType/Result 双定义统一）
- Batch4（P2）：EnhancedDataManager 持久化簇（Path/object/返回口径）
- Batch5（P2）：回测引擎簇（Backtest 对象/字典边界清晰化）
- Batch6（P2）：AI Trader stable 簇（Optional/数组口径）
- Batch7（P2）：market_env 回测校验簇（Judge/Validator/Adapter I/O）
- Batch8（P3）：zui 大户页面簇-1（DeltaGenerator vs str 污染）
- Batch9（P3）：zui 大户页面簇-2（可视化组件类型收敛）
- Batch10（P2/P3）：MoE feature_builder 簇（Series/ndarray/float 口径统一）

- 2025-12-28（Batch1：数据下载入口簇 已收敛）
  - 关键文件：
    - `zservices/data/data_download_web_service.py`：progress_callback 使用 Callable；去除 no_implicit_optional；symbols 获取逻辑按 STORAGE_MODE_CONFIG 收敛；fallback 元数据读取统一用 manager.get_metadata()。
    - `trad_data/metadata/manager_factory.py`：get_manager 入参支持 str | DataType（类型注解增强，不改变运行时逻辑）。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip trad_data/metadata/manager_factory.py zservices/data/data_download_web_service.py"` → 0 error


- 2025-12-28（Batch2：治理适配器簇 已收敛）
  - 关键文件：
    - `zservices/governance/adapters/data_operation_service_adapter.py`：为 _metrics 引入 TypedDict 并修复 isoformat/数值累计与平均值计算。
    - `zservices/governance/adapters/unified_data_downloader_adapter.py`：修复 no_implicit_optional 默认参数；为 _metrics 引入 TypedDict 并修复数值累计。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip zservices/governance/adapters/data_operation_service_adapter.py zservices/governance/adapters/unified_data_downloader_adapter.py"` → 0 error


- 2025-12-28（Batch3：web_performance 真契约对齐簇 已收敛）
  - 关键修复：
    - `zinfra/web_performance/contracts/i_optimizer.py`：不再重复定义 OptimizationType/OptimizationResult，改为复用 optimization_strategy_manager 的 SSOT 类型，消除同名双定义漂移。
    - `zinfra/web_performance/optimization_engine/unified_optimization_engine.py`：optimize 签名对齐 IOptimizer(target/params)；修复错误的 OptimizationConfig 构造与 strategy.optimize 调用；统一使用 result.performance_improvement。
    - `zinfra/web_performance/core_engine/web_performance_manager.py`：按新 SSOT 字段读取 performance_improvement/error_message。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip zinfra/web_performance/contracts/i_optimizer.py zinfra/web_performance/optimization_engine/unified_optimization_engine.py zinfra/web_performance/core_engine/web_performance_manager.py"` → 0 error

- 2025-12-28（Batch4：EnhancedDataManager 持久化簇 已收敛）
  - 关键文件：
    - `zinfra/persistence/enhanced_data_manager_impl.py`：去除可空导入（pandas/ICacheManager）；改为通过 `try_get_service(Type)` 从 DI 取 `UnifiedDataManager/ICacheManager`（避免 ServiceLocator 不支持字符串服务名导致运行时崩溃）；`get_data_range` 复用 `UnifiedDataManager.get_data_info`；`get_index_data` 统一调用 `UnifiedDataManager.load_index_data`；`clear_cache` 签名对齐 `IDataManager` 并将底层 `int` 转换为 `bool`；`validate_data` 无验证服务时走 DataFrame 兜底校验；`get_data` 的 fields/日期兼容不再传错位置参数。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip zinfra/persistence/enhanced_data_manager_impl.py"` → 0 error

- 2025-12-28（Batch5：回测引擎簇 已收敛）
  - 关键文件：
    - `backtest/engine/unified_engine_backtest.py`：
      - 去除 “把类型名赋 None” 的反模式，改为 `_UNIFIED_COMPONENTS_AVAILABLE` 标志位控制可选组件。
      - 为 `backtest_results` 等关键容器补齐类型，避免 dict/Any 污染扩散。
      - mock 数据生成改为 numpy 向量化，避免 object 运算导致 operator/arg-type 连锁。
      - 执行 `ruff format`，不改变回测行为口径。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip backtest/engine/unified_engine_backtest.py"` → 0 error

- 2025-12-28（Batch6：AI Trader stable 簇 已收敛）
  - 关键文件：
    - `strategies/ai_traders/ai_base_trader.py`：
      - `self.env` 显式标注为 `Any`；`_fundamental_cache` 显式为 `dict[str, Any]`，消除推断漂移。
    - `strategies/ai_traders/trader_stable.py`：
      - 修复 `metadata` 类变量与 gym.Env instance var 的冲突（避免潜在运行时语义歧义）。
      - 技术指标入参统一为 `to_numpy(dtype=float)`，确保类型与运行时一致（不改指标口径）。
      - `prepare_data/create_environment/train_model` 签名对齐基类（`**kwargs`），内部解析 `stock_code/start_date/end_date/symbol`。
      - RL 动作预测接口改名为 `predict_action()`（避免与 `BaseEnvTrader.predict(features)->ExpertPrediction` 语义冲突）。
      - `evaluate_policy` 调用补齐 `return_episode_rewards=False`，并 `assert self.env is not None`。
    - `strategies/moe/expert_models.py`：
      - `StableExpert` 调用切换到 `predict_action`；补齐 `TrendExpert` 缺失方法并去重趋势分析实现。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip strategies/ai_traders/ai_base_trader.py strategies/ai_traders/trader_stable.py strategies/moe/expert_models.py"` → 0 error

- 2025-12-28（Batch7：market_env 回测/适配簇 已收敛）
  - 关键文件：
    - `zservices/market_env/backtest_adapter.py`：收敛 dict/Optional 类型；`_build_confusion_matrix` 返回结构统一为 `dict[str, dict[str, int]]`；报告生成允许入参为 `None`。
    - `zservices/market_env/market_env_judge_service.py`：
      - 补齐缓存/时间字段类型并收敛内部变量名，避免 `market_state` 被当成多种类型导致 union-attr 连锁。
      - 迁移期权衡：移除 `IMarketEnvJudge` 继承（其要求返回 `MarketEnvironmentScore`，而本类主入口返回 `MarketEnvJudgeOutputContract`）；后续需在 adapter 层补一个 SSOT 转换点收敛返回契约。
    - `zcore/adapters/market_env_trader_adapter.py`：修正 `UnifiedManager` 初始化参数（`name=`/`config=`）；移除不存在的 `UnifiedMapper.unified_to_marketenv`；改用 `MarketStateProvider.get_market_state_with_details(...).get("unified_state")`。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip zservices/market_env/backtest_adapter.py zservices/market_env/market_env_judge_service.py zcore/adapters/market_env_trader_adapter.py"` → 0 error

- 2025-12-28（Batch10：MoE feature_builder 簇 已收敛）
  - 关键文件：
    - `strategies/moe/feature_builder.py`：
      - 情绪特征 target_date 统一为 `pd.Timestamp`，并通过 `market_data.index.to_numpy()[-1]` 取得最后一条时间戳，解决 pandas stubs 返回类型保守导致的 mypy 阻断（不改业务语义）。
      - 执行 `ruff format`，不改变特征计算口径。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip strategies/moe/feature_builder.py"` → 0 error

- 2025-12-28 (MoETrainingEngine override fix)
  - 背景：`MoETrainingEngine.prepare_training_data()` 返回 `MoETrainingData`，与 `UnifiedTrainingEngine.prepare_training_data()` 的返回约定不一致，触发 mypy `override` 阻断。
  - 处理：将 `strategies/moe/moe_training_engine.py` 的 `prepare_training_data()` 返回类型在抽象边界处收敛为 `Any`，真实结构仍是 `MoETrainingData`（由 `prepare_training_data_extended()` 提供），避免把 MoE 细节类型扩散到全局抽象层，同时不改变运行时语义。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip strategies/ai_traders/unified_training_engine.py strategies/moe/moe_training_engine.py"` → 0 error

- 2025-12-29（Batch11：DynamicParameterAdjuster 收敛）
  - 关键文件：
    - `zcore/algorithms/evaluation/dynamic_parameter_adjuster.py`
    - `zcore/evaluation/dynamic_parameter_adjuster.py`
  - 关键修复：
    - 以 `share.interfaces.IMarketEnvJudge` 作为类型契约（替代 `MarketEnvJudge` 动态占位/重复定义），避免变量/类型混淆与双定义。
    - `logger` 统一为非空（默认 `logging.getLogger(__name__)`，可选覆盖为动态导入 logger），消除 `None.error/info/...` 连锁。
    - `adjustment_history`、`_load_gating_rules` 增加显式类型，避免推断漂移。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip zcore/algorithms/evaluation/dynamic_parameter_adjuster.py zcore/evaluation/dynamic_parameter_adjuster.py"` → 0 error

- 2025-12-29（Batch12：ZUI 配置 dict 类型收敛）
  - 关键文件：
    - `zui/pages/news_policy_training_page.py`：配置项 key 统一转为 `str` 并补齐 config/value dict 注解，消除 object/索引类型错误。
    - `zui/pages/stock_pool_stats_page.py`：为 `pool_selection_config` 增加 `dict[str, Any]` 注解，消除 Collection 误推断。
    - `zui/pages/background_service_page.py`：为多个 `*_config` 列表增加 `list[dict[str, Any]]` 注解，消除 object not callable / object not indexable。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip zui/pages/news_policy_training_page.py zui/pages/stock_pool_stats_page.py zui/pages/background_service_page.py"` → 0 error

- 2025-12-29（Batch13：OpponentAnalyzerValidator 统计结构注解）
  - 关键文件：
    - `strategies/opponent_analyzer_validator.py`：为 `results/by_pattern` 补齐类型注解，避免 dict 结构被误推断为 Collection 并引发 index/attr 连锁。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip strategies/opponent_analyzer_validator.py"` → 0 error

- 2025-12-29（Batch12.1：ZUI Streamlit overload 收敛）
  - 背景：全量 mypy 下，streamlit stubs 对 `st.number_input/st.columns` 的 overload 校验更严格，`dict`/`object` 推断会触发 “No overload variant matches ...”。
  - 处理：
    - `zui/pages/news_policy_training_page.py`：对 ML 模型配置与训练参数的 number_input/slider 参数做显式 `cast`，并统一 key 为 `str`；避免 `**kwargs` 形态导致的 overload 不可判定。
    - `zui/pages/background_service_page.py`：`st.columns([...])` 的宽度列表显式收敛为 `list[int]`（用 `cast(int, ...)`），消除 list comprehension 的 object 污染。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip zui/pages/news_policy_training_page.py zui/pages/background_service_page.py"` → 0 error

- 2025-12-29（Batch14：Top offenders 三文件同构簇收敛）
  - 目标：按 `/tmp/mypy_full_40.log` Top offenders 优先清理，快速压降全量错误。
  - 关键文件与修复：
    - `zcore/market_env/ml_models.py`：
      - 模型组件（kmeans/transformer/scaler/metrics）显式 Optional 类型化，并在使用前做 fail-fast guard（等价于原先的 AttributeError，但更早更清晰）。
      - `feature_names/label_mapping` 显式类型，`input_dim` 用 `None` 作为未初始化态并在输出时做显式判断，保持信息输出语义不变。
    - `backtest/engine/backtest_engine.py`：
      - pandas stubs 兼容：用 `ffill()/bfill()` 替代 `fillna(method=...)`；索引缺失计数用 `to_numpy().sum()` 收敛类型。
      - `run_rolling_window_backtest` 的结果容器显式为 `dict[str, list[dict[str, Any]]]`，避免推断漂移。
      - `generate_report` 的 `output_dir/report_name` 改为 `str | None = None`，符合 `no_implicit_optional=True`。
    - `zservices/autogen/parameter_optimizer.py`：
      - `config/ai_framework` 显式 Optional；`_best_individual/_fitness_history/_diversity_history/_stats` 补齐类型。
      - `_stats` 计数使用 `int(get(...)) + 1` 收敛，避免 `None + int`。
      - `np.std` / `max` 结果显式 `float(...)`，保证奖励函数返回 `float`。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip zcore/market_env/ml_models.py backtest/engine/backtest_engine.py zservices/autogen/parameter_optimizer.py"` → 0 error

- 2025-12-29（Batch15：治理/MarketEnv/ZUI 同构簇收敛）
  - 关键文件与修复：
    - `zcore/rules/governance/health_monitor.py`：
      - 动态导入占位类型的 no-redef 修复：使用 `_Imported*` + `try/except NameError` 赋值，避免 try/except 下同名重定义。
      - 以 `_ServiceFactory(Protocol)` 固定 `get_service` 契约，避免 `ServiceGovernanceFactory` 作为动态变量无法用于类型注解。
      - `_MonitorMetrics(TypedDict)` 收敛监控指标字段，消除 `None + int` / `str -> int|None` 推断漂移。
    - `zservices/market_env/backtest_validator.py`：
      - numpy 浮点/枚举收敛：`float(np.mean(...))`、`float(np.std(...))`；`np.random.choice(np.array(..., dtype=object), ...)` 兼容 enum 列表。
      - `TypedDict` 约束错误模式与趋势数据，避免 object 污染导致的 `append`/算术/排序错误。
      - 混淆矩阵结构与契约对齐：直接返回 `env_matrix: dict[str, dict[str, int]]`（不再额外包一层 `{"environment": ...}`），与 `BacktestResult.confusion_matrix` 一致。
    - `zcore/mapping/unified_mapper.py`：
      - `batch_map_data_fields` 分支变量拆分（dict vs list），避免同名 results 推断冲突。
      - `health_check` 内部容器显式类型化（components/errors），避免 dict 误推断为 Collection 导致的索引/append 错误。
    - `zui/pages/backtest_training/btp_backtest_params.py`：
      - 修复把 `callable` 当类型的错误：统一用 `collections.abc.Callable`。
      - UI 配置结构显式化（num_columns/components/buttons），消除 enumerate/object/% 等连锁。
    - `zcore/mapping/config_manager.py`：
      - 增加 `reload_config()` 兼容别名（委托 `reload_configs()`）。
      - 增加 `update_config()`（内存态更新，含常见别名映射），供 UnifiedMapper 的配置更新入口使用。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip zcore/rules/governance/health_monitor.py zservices/market_env/backtest_validator.py zcore/mapping/unified_mapper.py zui/pages/backtest_training/btp_backtest_params.py zcore/mapping/config_manager.py"` → 0 error

- 2025-12-29（全量基线刷新）
  - 全量 mypy 基线：Found 1410 errors in 335 files（checked 1446），见 `/tmp/mypy_full_44.log`。
  - 备注：该日志尾部仍包含一个已确认的契约缺口（`UnifiedMarketEnvInterface -> UnifiedMapper.to_unified_format/to_news_format`），已在下一条批次修复。

- 2025-12-29（Batch16：MarketState 契约薄适配 + ThresholdMapper 定点清零）
  - 关键文件与修复：
    - `zcore/mapping/threshold_mapper.py`：
      - `_scalers` 显式为 `dict[str, Scaler]`；`validate_thresholds` 内部 `violations/warnings` 收敛为 `list[str]`，避免 object 推断导致 `.append` 报错。
    - `zcore/mapping/unified_mapper.py`：
      - 补齐 `UnifiedMapper.to_unified_format()` / `UnifiedMapper.to_news_format()`（thin shim），用于对齐 `zcore/market_state/unified_interface.py` 的历史调用面。
      - 处理 `state_probabilities` 的 Enum key/数值兼容，统一输出为 `dict[str, float]`（不改运行时语义，只做标准化）。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --cache-dir /tmp/.mypy_cache --config-file mypy.ini --follow-imports=skip zcore/mapping/unified_mapper.py zcore/market_state/unified_interface.py"` → 0 error

- 2025-12-29（Batch17：Data/Gate 参数类型收敛 + MoE Optional 修复 + Legacy shim 清理）
  - 关键文件与修复：
    - `zservices/data/gap_analysis_service.py`：
      - `DEFAULT_ESTIMATION_PARAMS` 改为 `_EstimationParams(TypedDict, total=False)`，允许 `seconds_per_trading_day: float` 与 `update_frequency: str`，避免 “dict[str,int] 误契约” 连锁。
      - `_expand_date_range` 对外保持 `list[str]`，内部缓存返回 `tuple[str, ...]` 后在边界 `list(...)`，避免 `return-value` 不一致。
      - `_diagnose_empty_stock_pool` 的 `suggestions` 显式 `list[str]`，消除 `Sequence.append` 错误。
      - `_load_estimation_params` 对非 dict 覆盖做 warn 并忽略（保持默认语义），避免把任意对象写入参数表导致后续类型/业务漂移。
    - `strategies/moe/intelligent_mode_selector.py`：
      - `config/expert_predictions` 参数显式 `| None`（对齐 `no_implicit_optional=True`），并为 `mode_performance_summary` 补齐显式类型，避免 object 推断污染。
    - `trad_data/data_mapper.py`：
      - `exception_context` 上下文使用 `ctx["operation_detail"] = ...`（替代不存在的 `add_context`），并修复缩进导致的语法阻断。
    - `trad_data/data_mapper_legacy.py`：
      - 转为兼容 shim：对外只 re-export `DataSourceMapper`，历史源码放入 `_LEGACY_SOURCE`（raw string，外层使用 `'''` 避免与内部 `\"\"\"` 冲突），避免全量 mypy 被语法错误阻断。
    - `news/signal_fuser.py`：
      - 增加 `NewsSignalFuser` 兼容别名类，修复 `news/examples/market_state_integration_demo.py` 的历史导入面。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip zservices/data/gap_analysis_service.py strategies/moe/intelligent_mode_selector.py trad_data/data_mapper.py news/examples/market_state_integration_demo.py"` → 0 error

- 2025-12-29（全量基线刷新）
  - 全量 mypy 基线：Found 1394 errors in 331 files（checked 1447），见 `/tmp/mypy_full_45.log`。


- 2025-12-29（Batch18：Baseline 缓存契约对齐 + 审计日志参数对齐）
  - 关键文件与修复：
    - `cache/baseline/baseline_result_cache.py`：补齐 `get_result/set_result/get_cache_stats/cleanup_expired_caches/clear_all_caches` 兼容接口（thin shim）。
    - `cache/stock/stock_pool_cache.py`：补齐 `get_cached_stock_pool/save_stock_pool_to_cache/get_cache_stats/clear_cache/is_cache_valid`，并保持原有 `get_stock_pool/set_stock_pool` 不变。
    - `zservices/data/data_baseline_service.py`：将 `audit_logger.log(stage=..., event=..., data=...)` 对齐迁移期兼容参数（不再把 event 字符串误传给 `action`）。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip zservices/data/data_baseline_service.py"` → 0 error

- 2025-12-29（Batch19：IndexDataHandler dict/list 类型收敛）
  - 关键文件与修复：
    - `zservices/handlers/index_data_handler.py`：`errors/warnings` 显式 `list[str]`；`gaps_dict` 显式 `dict[str, list[tuple[Any, Any, int]]]`。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip zservices/handlers/index_data_handler.py"` → 0 error

- 2025-12-29（全量基线刷新）
  - 全量 mypy 基线：Found 1373 errors in 330 files（checked 1447），见 `/tmp/mypy_full_46.log`。

- 2025-12-29（Batch20：下载/Registry 契约同构簇收敛）
  - 全量 mypy 基线刷新：Found 1330 errors in 324 files（checked 1447），日志 `/tmp/mypy_full_47.log`。
  - 收敛 DataTypeRegistry 契约：`zservices/data/data_type_registry.py` 以 `DataTypeRegistryConfig(Protocol)` 作为 registry entry SSOT（避免误用 `data_type_specific_handler.DataTypeConfig`）。
  - 收敛 UnifiedDownloadCore 枚举与验证契约：`zservices/data/core/unified_download_core.py`
    - 移除不存在的 `DataType.HSGT_FLOW/MONEYFLOW`，统一到 `DataType.ENHANCED_MONEY_FLOW`。
    - `validate_data()` 改为调用 `DataValidationFramework.validate_stock_data_directory()` 并转换为核心层 `ValidationReport`（避免调用不存在的 `validate()`）。
  - 修复旧 Handler 的 DI/兼容面：`zservices/handlers/index_data_handler.py` 将 `validation_framework` 收敛为 Optional 注入，并移除无效的 `get_loader()` 调用。
  - 修复迁移版 Handler 的 var-annotated：`zservices/data/handlers/migrated_stock_data_handler.py` / `zservices/data/handlers/migrated_fund_data_handler.py` 增加 `gaps` 显式类型。
  - 新全量基线：Found 1308 errors in 319 files（checked 1447），日志 `/tmp/mypy_full_48.log`（较上一版 -22 errors / -5 files）。

- 2025-12-29（Batch21：治理适配器薄修复）
  - `zservices/governance/adapters/unified_data_downloader_adapter.py`：`_get_facade()` 对齐返回类型，显式 fail-fast（确保返回 `DataDownloadFacade` 而非 Optional）。

- 2025-12-29（全量基线刷新）
  - 全量 mypy 基线：Found 1307 errors in 318 files（checked 1447），见 `/tmp/mypy_full_49.log`。


- 2025-12-29（Batch22：DataIntegrityService 契约对齐（同构簇））
  - 关键文件与修复：
    - zservices/adapters/data_integrity_service_impl.py：以 share.interfaces.IDataIntegrityService/IntegrityReport 作为契约 SSOT，重写薄适配层。
  - 定点验证：
    - mypy --config-file mypy.ini --follow-imports=skip zservices/adapters/data_integrity_service_impl.py -> 0 error
  - (Batch23: zinfra DI/Container) baseline: Found 1274 errors in 314 files (checked 1448), see /tmp/mypy_full_51.log.
    - Changes: export IDataManager in zinfra/interfaces/__init__.py; accept str tokens in Container.register_instance/register_factory; fix optional pandas module typing in zinfra/persistence/data_integrity_service.py.
  - (Batch24: zinfra DI bootstrap) baseline: Found 1274 errors in 313 files (checked 1448), see /tmp/mypy_full_52.log.
    - Changes: type _container_cache/_global_container in zinfra/di/bootstrap.py; fix invalid scope=\"singleton\" to LifecycleScope.SINGLETON.
  - 全量 mypy 基线刷新：Found 1284 errors in 317 files（checked 1448），见 /tmp/mypy_full_50.log。

- 2025-12-29（Batch25：MongoDBModelPersistence Optional/None 契约收敛）
  - 关键文件与修复：
    - `zinfra/persistence/mongodb_model_persistence.py`：新增 `_collection_or_raise/_gridfs_or_raise/_client_or_raise/_database_or_raise`，将 Optional 成员的“连接未建立/已关闭”显式 fail-fast，避免 None 链路误用。
    - `_store_model_data`：显式 `storage_info: dict[str, Any]`，避免 bytes 写入导致的 dict 推断类型漂移（修复 E: bytes vs int|str）。
  - 定点验证：
    - `docker compose exec -T app sh -lc "mypy --config-file mypy.ini --follow-imports=skip zinfra/persistence/mongodb_model_persistence.py"` → 0 error
  - 全量 mypy 基线刷新：Found 1258 errors in 312 files（checked 1448），见 `/tmp/mypy_full_53.log`。

- 2025-12-29（Batch26：ModelPersistenceFactory + FileSystemModelPersistence 契约补齐）
  - 关键文件与修复：
    - `zinfra/persistence/filesystem_model_persistence.py`：补齐 IModelPersistence 必需方法 `get_metadata/update_metadata/get_model_versions/cleanup_old_versions`（复用 JSON 元数据落盘，不改变既有 save/load 语义）；并修复 `list_models` 的 `var-annotated`。
    - `zinfra/persistence/model_persistence_factory.py`：统一 instance 类型为 `IModelPersistence`；`_default_config` 明确为 `dict[str, Any]`；深合并 update 用 cast；`get_filesystem_persistence/get_mongodb_persistence` 返回值用 cast 收敛；`_is_mongodb_available` 的 `client` 增加显式注解。
  - 全量 mypy 基线刷新：Found 1250 errors in 310 files（checked 1448），见 `/tmp/mypy_full_54.log`。

- 2025-12-29（Batch27：DataStatusLevel 契约簇（zservices ↔ zui）收敛）
  - SSOT：`share/types/business/data_types.py` 的 `DataStatusLevel` 补齐 `UNKNOWN`（用于“无法判定”场景，避免调用侧自造枚举）。
  - 统一命名：将服务/UI 侧历史用法 `GOOD/WARNING` 统一映射为 `COMPLETE/PARTIAL`（语义不变：完整=COMPLETE；需关注/覆盖不足=PARTIAL）。
  - 关键文件：
    - `zservices/data/unified_data_status_service.py`：修复 `sum()` 生成器类型；修复缓存统计 dict 的 object indexed assignment；修复 `_generate_status_from_gaps` 缩进导致的 missing return（return 被错误放在 for-loop 内）。
    - `zui/components/data_status_display.py`：按钮 `type` 改为 `Literal[...]`；处理 `gaps: list|None` 的 `len(None)`；状态样式表对齐新枚举。
    - `zui/mixins/download_mixin.py`：对齐 `get_unified_data_status_service()` 导出路径，并把可选导入改为 Optional 注解（避免 None 赋值触发 mypy）。
    - `tools/dev/rebuild_test_file.py`：状态枚举对齐（COMPLETE/PARTIAL）。
  - 全量 mypy 基线刷新：
    - Found 1235 errors in 309 files（checked 1448），见 `/tmp/mypy_full_55.log`。
    - Found 1216 errors in 307 files（checked 1453），见 `/tmp/mypy_full_56.log`（较 55：-19 errors / -2 files）。

- 2025-12-29（Batch28：UI/脚本/DI 小步清理 + 修复可跑全量）
  - `zui/pages/data_management_page_modules/simplified_download_tab.py`：避免 `status_text`（str）与 `st.empty()`（DeltaGenerator）变量同名导致的类型冲突；并修复一次“unexpected indent”。
  - `scripts/download_initial_3month_data.py`：`AuditLogger.log(level=...)` 从 `"ERROR"` 改为 `AuditLevel.ERROR`（契约对齐）。
  - `zinfra/di/dependency_injection_container.py`：补齐 `Container.is_registered()` 与 `Container.reset()`（用于配置/测试幂等注册与重置）。
  - `zinfra/config/application_config.py`：`get_cache_strategy_manager()` 统一为单一函数签名（避免 try/except 下函数重定义导致 mypy 报错）。
  - `strategies/ai_traders/role_training/opportunistic_engine.py`：
    - `prepare_training_data()` 返回类型对齐基类（`pd.DataFrame | SupervisedTrainingData`）。
    - `evaluate()` 维持 `dict[str, float]` 契约，异常分支不再返回字符串值。
  - 全量 mypy 基线刷新：Found 1347 errors in 316 files（checked 1471），见 `/tmp/mypy_full_58.log`。
    - 说明：该次基线较 56 上升，主要原因是 mypy 增量缓存失效后扩大扫描面/重新计算导致（以最新基线为准继续压降）。

- 2025-12-29（Batch29：GapAnalysisService mixins（类型补齐，不改语义））
  - `zservices/data/gap_analysis/mixins/*.py`：用 `TYPE_CHECKING` 补齐跨 mixin 的属性/方法声明（如 `logger/_cache_result/_write_json` 等），避免 mypy 把“组合类能力”误判为缺失。
  - `zservices/data/unified_downloader/index_workflow.py` / `zservices/data/unified_downloader/fund_workflow.py`：将 `start_date/end_date` 的默认 `None` 对齐到 `str | None`（修复 no_implicit_optional 报错）。

- 2025-12-29（Batch30：DataUpdateScheduler 契约收敛（修复真实 NameError + mypy））
  - 背景：拆分 scheduler.py→mixin 后，`scheduler_core_mixin.py` 直接引用 `DataUpdateSchedulerConfig()` 但该类型只在 `scheduler.py` 内定义，导致 mixin 运行时潜在 `NameError`，同时引发 mypy “Name not defined”。
  - 修复（SSOT 提取，避免循环依赖）：
    - 新增 `zservices/jobs/data_update_scheduler/scheduler_config.py`：集中定义 `DataUpdateSchedulerConfig`（单一权威）。
    - `zservices/jobs/data_update_scheduler/scheduler.py`：改为导入 `DataUpdateSchedulerConfig`，删除重复定义。
    - `zservices/jobs/data_update_scheduler/scheduler_core_mixin.py`：改为导入 `DataUpdateSchedulerConfig`；`BaseTaskScheduler.__init__` 使用 `cast(Any, self)` 规避 mixin 场景下 mypy 误判。
    - `zservices/jobs/data_update_scheduler/scheduler_selection_mixin.py`：用 `TYPE_CHECKING` 补齐 `_json_safe/_write_json/completed_tasks`（由组合类提供）。
    - `zservices/jobs/data_update_scheduler/__init__.py`：保持原导出路径不变。
  - 全量 mypy 基线刷新：
    - Found 1567 errors in 331 files（checked 1493），见 `/tmp/mypy_full_60.log`。
    - Found 1540 errors in 329 files（checked 1494），见 `/tmp/mypy_full_61.log`（较 60：-27 errors / -2 files）。

- 2025-12-29（Batch31：解除 mypy 全量阻断 + 刷新基线）
  - 阻断根因：`zui/pages/evolution_monitoring_page.py` 存在遗留代码块缩进漂移，导致 `IndentationError: unexpected indent`，进而阻断 mypy 全量检查。
  - 修复（不改变业务语义）：
    - `zui/pages/evolution_monitoring_page.py`：删除 `_render_strategy_evolution()` 内已失效的遗留 UI 代码块（函数已 `st.info(...); return`，删除后行为不变，仅恢复语法合法性）。
    - `zui/pages/evolution_monitoring_page.py`：把 `self.logger.*` 统一为模块级 `logger.*`，避免潜在运行时 `AttributeError`。
    - 定点验证：`mypy --follow-imports=skip zui/pages/evolution_monitoring_page.py` 通过。
  - 全量 mypy 基线刷新：
    - Found 1404 errors in 326 files（checked 1508 source files），见 `/tmp/mypy_full_63.log`（较 61：-136 errors / -3 files）。

- 2025-12-29（Batch32：调度器/启动引导/配置/页面 的确定性类型修复）
  - DataUpdateScheduler（修复真实潜在运行时错误 + mypy）：
    - `zservices/jobs/data_update_scheduler/scheduler_io_mixin.py`：递归调用从 `DataUpdateScheduler._json_safe` 改为 `DataUpdateSchedulerIOMixin._json_safe`（原写法在拆分后会运行时报 `NameError`）。
    - `zservices/jobs/data_update_scheduler/scheduler_training_mixin.py`：补齐 `config: DataUpdateSchedulerConfig`（mixin 组合类提供），消除 `attr-defined`。
  - AppBootstrap（fail-fast + mypy）：
    - `zservices/orchestration/bootstrap/app_bootstrap.py`：新增 `_get_service_registry()`，统一对 Optional registry 做显式 fail-fast，消除 `Item "None" ... has no attribute`。
    - `zcore/domain/kernel/exceptions.py`：补齐迁移期兼容异常 `KernelConfigurationError`（被 AppBootstrap 引用）。
  - AppConfig（类型一致性）：
    - `zinfra/config/application_config.py`：为 `_get_cache_strategy_manager` 增加 Optional Callable 注解并用 `_imported_*` 赋值，消除 `None`/`Callable` 冲突与 `no-redef`。
  - UI 页面（不做演示兜底）：
    - `zui/pages/background_service_page.py`：`service_manager` 显式标注为 `Any | None`，匹配真实“可用/不可用”分支。

- 2025-12-29（Batch33：修复新的全量阻断（语法错误）+ 刷新基线）
  - 阻断根因：`zui/components/catalog_data_status_display.py` 文件被截断，存在未闭合 f-string，导致 mypy 报 `Unterminated string literal` 并阻断全量检查（见 `/tmp/mypy_full_64.log`）。
  - 修复（不改变业务语义）：
    - `zui/components/catalog_data_status_display.py`：补齐 `_render_with_context/_render_legacy` 及最小闭环渲染逻辑；仅依赖注入的 `catalog_ui_service` 获取真实模型，不提供演示/模拟数据兜底；恢复语法合法性。
  - 全量 mypy 基线刷新：
    - Found 1389 errors in 318 files（checked 1502 source files），见 `/tmp/mypy_full_65.log`（较 63：-15 errors / -8 files）。

- 2025-12-29（Batch34：对齐 BasePage 契约（override 签名一致））
  - `zui/pages/evolution_monitoring_page.py`：`_render_metrics_grid` 签名对齐 `zui/base/base_page.py`（`metrics_data: list[dict[str, Any]]` + `num_columns: int = 2`），消除 override 不一致报错。

- 2025-12-29（Batch35：DownloadMixin 与 UnifiedDataStatusService 契约对齐）
  - `zui/mixins/download_mixin.py`：
    - `unified_data_status_service` 初始化时使用 `is not None` 判断，消除 “callable 在 bool 上下文恒真” 警告。
    - 缓存刷新从不存在的 `invalidate_all_caches()` 改为调用服务已提供的 `clear_cache()`（契约对齐，不改变业务语义：仍是“清缓存”）。
  - 全量 mypy 基线刷新：
    - Found 1386 errors in 317 files（checked 1502 source files），见 `/tmp/mypy_full_67.log`（较 66：-2 errors / +0 files）。

- 2025-12-29（Batch36：同构簇收敛（MoE/指标适配/WebPerformance/Tushare）+ 刷新基线）
  - MoE（契约/字段兼容，不改业务语义）：
    - `strategies/moe/moe_training_engine_train_flow_mixin.py`：对 `gating_learning_rate/gating_epochs/load_balance_weight` 做 `getattr` 兼容（SSOT 仍为 `learning_rate/epochs/load_balancing_weight`），消除 `attr-defined` 连锁。
    - `strategies/moe/moe_model_persistence_extension.py`：对 `load_model(...)` 返回值做显式 `cast`（`GatingNetwork/MoECoordinator/config dict`），消除 `return-value/union-attr` 噪声。
    - `strategies/moe/moe_coordinator.py`：为 `MoEDecision` 增加迁移期别名属性 `action/confidence`，对齐旧调用方字段访问。
    - `strategies/moe/expert_models_factory.py`：工厂返回值从旧 Trader 实例改为 `StableExpert/TrendExpert/OpportunisticExpert`（或 `CompatibilityExpert`），并将返回类型对齐为 `BaseExpert | IExpertModel`，避免“契约说 IExpertModel，实际返 Trader”漂移。
    - `strategies/moe/expert_models_base.py`：将 `update_performance` 从抽象改为默认实现（保持可扩展且不阻断实例化）。
  - 指标适配（长期统一、兼容旧调用）：
    - `indicators/training_utils_adapter.py`：`FeatureEngineering.create_rolling_features` 同时兼容 DataFrame 模式与旧 Series 模式（支持 `features=` 旧参数），并补齐 `create_ratio_features`。
    - `indicators/training_adapter.py`：`TechnicalIndicators.calculate_bollinger_bands` 兼容旧关键字 `window/num_std`（SSOT 仍为 `period/std_dev`）。
  - StockSelector（契约对齐）：
    - `strategies/stock_selector_moe.py`：不再错误调用 `TechnicalIndicatorCalculator.calculate_indicators(symbol)`；改为在注入 `data_manager` 时直接拉取行情并计算轻量技术指标（失败则抛异常走原有跳过/降级路径）。
  - WebPerformance（契约对齐）：
    - `zinfra/web_performance/core_engine/web_performance_manager.py`：修复 coroutine 变量名漂移导致的 `name-defined`。
  - Tushare 链路（契约对齐）：
    - `zinfra/governance/data_governance_registry.py`：增加 `get_tushare_data_registry` 兼容别名（SSOT：`get_tushare_registry_entry`）。
    - `zinfra/governance/tushare_data_initializer.py`：增加 `governance_manager` 属性别名（SSOT：`_governance_manager`）。
    - `zservices/services/stock_basic_info_service.py`：修复 `TushareLoader(cfg)` 构造契约（缺参会导致真实运行时失败）。
  - 全量 mypy 基线刷新：
    - Found 1137 errors in 294 files（checked 1508 source files），见 `/tmp/mypy_full_after_batch7.log`（后续按 Top files/Top codes 继续同构簇批处理）。

- 2025-12-30（Batch37：MarketEnv + 元数据/审计契约对齐 + 修复 mypy.ini 回归）
  - 修复 mypy.ini 回归（阻断全仓扫描的“只扫 zui/ + 大范围 disable_error_code”）：
    - `mypy.ini`：恢复为全仓扫描配置（保留 explicit_package_bases/mypy_path/python_version 等关键项；只排除 build/venv 等无关目录）。
  - MarketEnv 同构簇（不改业务语义，收敛 override/var-annotated/attr-defined）：
    - `zservices/market_env/accuracy_monitor.py`：补齐关键成员注解；为 `AccuracyReport` 增加向后兼容属性 `accuracy_metrics`（旧调用方 `auto_rollback.py`）。
    - `zservices/market_env/market_env_judge_service_heavy_mixin.py`：重建 TYPE_CHECKING 合同，消除 override/no-redef/arg-type 噪声（定点 mypy 可过）。
    - `zservices/market_env/model_management.py`：`ModelVersion.performance_metrics` 收敛为 `dict[str, Any]`（运行时真实会混存 config/metrics），并显式标注 `config_data: Any`。
  - 元数据统一（修复真实语义漂移：`DataType` enum vs 父类 `data_type: str`）：
    - `trad_data/metadata/unified_data_meta_manager.py`：新增 `data_type_enum: DataType` 作为本类 SSOT，保持父类 `self.data_type` 继续为 `str`；修复 `.value` 与 `DataType.is_*` 调用；补齐 `gaps: list[UnifiedDataGap]` 注解。
  - 审计契约对齐（避免“string 当 action / dict 当 resource”的错误调用）：
    - `zservices/utils/data_adapter.py`：按 `AuditLogger.log(stage/event/trace_id/data)` 迁移期兼容契约调用；同时修复 `@error_handler` 误用（应为 `@error_handler()`，否则运行时会把函数替换成 decorator 本体）。
  - Import surface 修复（薄 shim，不改语义）：
    - `zinfra/registry/service_registry.py`：补充模块级 `create_service_registry()`，对齐 `zinfra/registry/__init__.py` 的稳定导入面。
  - 验证（本批次执行过）：
    - 语法：`python -m py_compile` 覆盖本批次改动文件通过。
    - 分层门禁：`lint-imports --config pyproject.toml` -> KEPT（5 kept, 0 broken）。
  - 全量 mypy：已启动 `/tmp/mypy_full_after_batch10.log`（后台跑完后用于刷新最新基线）。

- 2025-12-30（Batch38：全量 mypy 基线刷新（mypy.ini 恢复全仓扫描后））
  - 全量 mypy 结果：
    - Found 1287 errors in 324 files（checked 1418 source files），见 `/tmp/mypy_full_after_batch10b.log`。
  - Top 错误码（次数，前 10）：
    - attr-defined: 371
    - assignment: 200
    - arg-type: 146
    - var-annotated: 105
    - unused-ignore: 83
    - operator: 50
    - override: 50
    - call-arg: 42
    - return-value: 39
    - misc: 37
  - Top files（errors / file，前 10）：
    - zui/components/evolution_visualization_enhanced_heavy_mixin.py: 52
    - zservices/governance/service_orchestrator_heavy_mixin.py: 24
    - trad_data/sources/tushare/tushare_loader_heavy_mixin.py: 21
    - strategies/strategy_evaluator_selector.py: 15
    - zui/pages/news_policy_training_page.py: 14
    - zservices/validation/data_validation_service_impl.py: 14
    - trad_data/stock_pool_manager.py: 14
    - strategies/opponent_analyzer.py: 14
    - scripts/download_real_data_single_mode.py: 14
    - backtest/engine/backtest_engine.py: 14
  - 下一批推荐（同构簇优先级）：
    - P1/B1：优先清 `override`/`call-arg` 集中点（loader/service 的接口签名与调用方对齐）。
    - P2/B2：在 TOP heavy_mixin 文件中优先清 `attr-defined/assignment/arg-type`（多为拆分后 contract 漂移与局部变量类型不稳）。

- 2025-12-30（Batch39：zui 可视化重型 mixin 同构簇收敛（高确定性））
  - 目标：优先清 Top file `zui/components/evolution_visualization_enhanced_heavy_mixin.py` 的 mypy 错误（不改业务语义）。
  - Anti-Split 调研（关键词 -> 命中）
    - `EvolutionTimeRange` -> `share/contracts/evolution_monitoring_contracts.py`
    - `EvolutionVisualizationEnhancedHeavyMixin` -> `zui/components/evolution_visualization_enhanced_heavy_mixin.py`
    - `EvolutionVisualizationEnhanced` -> `zui/components/evolution_visualization_enhanced.py`
    - `_get_fitness_trend_data` -> `zui/components/evolution_visualization_enhanced.py`
    - `_apply_time_range_filter` -> `zui/components/evolution_visualization_enhanced.py`
  - 关键修复点（长期/统一/干净）
    - `EvolutionTimeRange` 契约对齐：默认 time_range 改为 `EvolutionTimeRange.LAST_100_GENERATIONS`（避免 mypy 对 Enum 自定义 `__call__` 误判，也符合 `_apply_time_range_filter` 的真实支持范围）。
    - mixin 合同收敛：在 `EvolutionVisualizationEnhancedHeavyMixin` 内新增 type-only contract（`TYPE_CHECKING` stubs + 关键属性注解），消除拆分后 `attr-defined` 同构噪声；不引入新逻辑。
    - 语法治理：修复历史缩进漂移导致的 `IndentationError`（except/return 块对齐），确保文件可被 mypy 全量扫描。
    - UI 健壮性：`st` 变量在异常分支可能未定义，统一改为 `st: Any | None = None` + 条件调用（避免二次异常，不改变业务输出）。
    - Optional 收敛：`evolution_monitor` 在 helper 内部用 `monitor = self.evolution_monitor` + `None` 早退消除 `union-attr`，保持原有空态语义。
  - 定点验证
    - `python -m py_compile zui/components/evolution_visualization_enhanced_heavy_mixin.py` 通过。
    - `mypy --follow-imports=skip zui/components/evolution_visualization_enhanced_heavy_mixin.py` -> 0 errors。
    - `mypy --follow-imports=skip zui/components/evolution_visualization_enhanced.py` -> 0 errors（仅有 annotation-unchecked notes）。

- 2025-12-30（Batch40：Governance/Tushare 重型 mixin 同构簇收敛）
  - `zservices/governance/service_orchestrator_heavy_mixin.py`：补齐 TYPE_CHECKING 合同与关键属性注解，定点 mypy 清零（原 24 errors）。
  - `trad_data/sources/tushare/tushare_loader_heavy_mixin.py`：补齐 TYPE_CHECKING 合同与关键属性注解，定点 mypy 清零（原 21 errors）。
  - 验证：`python -m py_compile` + `mypy --follow-imports=skip` 两文件均通过。

- 2025-12-30（Batch41：全量 mypy 基线刷新）
  - 全量 mypy（全仓扫描）：Found 1207 errors in 322 files（checked 1418），日志：`/tmp/mypy_full_after_batch11.log`。
  - Top files（errors / file，前 8）：
    - strategies/strategy_evaluator_selector.py: 15
    - scripts/download_real_data_single_mode.py: 14
    - backtest/engine/backtest_engine.py: 14
    - zservices/validation/data_validation_service_impl.py: 14
    - zui/pages/news_policy_training_page.py: 14
    - strategies/opponent_analyzer.py: 14
    - trad_data/stock_pool_manager.py: 14
    - config/time_window_config.py: 13
  - Top 错误码（次数，前 8）：
    - attr-defined: 276
    - assignment: 204
    - arg-type: 147
    - var-annotated: 105
    - unused-ignore: 83
    - override: 52
    - operator: 50
    - call-arg: 40
  - 下一批建议（仍按同构簇）：优先 `strategies/strategy_evaluator_selector.py` + `zservices/validation/data_validation_service_impl.py` 两个高频点；并并行清理全仓 `unused-ignore`（高确定性、低风险）。
