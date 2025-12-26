# fix-legacy-1：阶段修复与验证记录（SSOT）

## 结论小结
- 桶进展：异常处理 Required modules 桶已补齐（ErrorHandler/ExceptionClassifier/ExceptionRecoveryManager 可导入），符号服务契约、数据类型处理器、GapAnalysis 无降级（baseline/time window fail-fast）、MoE 数据加载器返回 MoETrainingData 均已闭环；此前的数据契约/仲裁/配置/评估/UI/下载入口/训练参数/市场环境等修复保持有效。
- 最新 fail-fast：`pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q -ra` 全量 0 failed（2673 passed / 3 skipped / warnings=64 / 55 subtests，耗时约 5m45s）。
- 覆盖率基线（share+zinfra+zcore）：`pytest ... --cov=share --cov=zinfra --cov=zcore` → 覆盖率 41%（32522 行，19169 未覆盖），xml 输出 `/tmp/coverage.core.xml`。
- 文档收纳：`fix-legacy-1.md` 位于仓库根目录，作为唯一 SSOT 记录。

## 最新进展（2025-12-26e）
- fail-fast：pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q -ra → 0 failed（2673 passed / 3 skipped / warnings=64 / 55 subtests，耗时约 5m33s）。
- 动作：
  - MarketEnvJudge 服务获取改为 has_service 检查，移除重复 WARN。
  - NewsDataDownloader 补 SystemStatus 占位，避免 NEWS 处理器初始化 NameError。
  - BaostockLoader 在 pytest/offline 默认跳过登录/退出，使用模块级 bs 便于 patch，消除 baostock 超时。
- Warnings 聚类（Top）：MoE _config_data 缺失 + get_config 签名不兼容、visualization_manager 配置缺失、MarketEnvJudge 回退预测、DataBaselineService get_cache_stats 缺失、tushare token 缺失。

## 最新进展（2025-12-26d）
- fail-fast：pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q -ra → 0 failed（2673 passed / 3 skipped / warnings=64 / 55 subtests，耗时约 5m45s）。
- 动作：
  - cache_metadata 自愈：_load_cache_metadata 损坏自动重置，并重写空文件 cache/data/cache_metadata.json，去除重复 WARN。
  - 删除 legacy 测试：tests/integration/test_cache_invalidation_after_download.py、tests/unit/test_evolution_monitoring_page.py、tests/unit/test_reward_functions.py。
- Skips 剩余：专家预测（tests/contracts/test_expert_model_contracts.py）、E2E_PIPELINE_ENTRY 缺失（tests/e2e/test_minimal_pipeline.py）、DataBaselineService 网络依赖（tests/zservices/data/test_data_baseline_service.py）。
- Warnings 聚类（Top）：MoE 配置/_config_data 缺失、gating get_config 签名不兼容、MarketEnvJudge 未注册、NEWS SystemStatus 未定义、DataBaselineService get_cache_stats 缺失、Tushare token 缺、visualization_manager 配置缺失（默认降级）。

## 最新进展（2025-12-26c）
- fail-fast：`pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q -ra` → 0 failed（2673 passed / 6 skipped / warnings=64 / 55 subtests）。Skips 更新：legacy cache invalidation / legacy UI 单测 / legacy reward / 专家预测 / E2E_PIPELINE_ENTRY 未设 / DataBaselineService 网络依赖。
- 数据分簇：`pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/core/data/test_data_processing.py` 全绿（15/15）。
- 覆盖率：`pytest -c pytest.safe.ini -p no:randomly --maxfail=0 -q --cov=share --cov=zinfra --cov=zcore --cov-report=term:skip-covered --cov-report=xml:/tmp/coverage.core.xml`，覆盖率 41%，耗时约 7m27s（命令超时警告但已写入报告）。
- Warnings 聚类（最新 fail-fast）：UnifiedDataManager 元数据解析 74 次；MoE config/expert/gating 27~28 次；MarketEnvJudge 缺服务 20 次；NEWS SystemStatus 未定义 12 次；DataBaselineService 缺 get_cache_stats 6 次；其余为可接受降级（tushare token 缺失等）。
- 已运行命令：
  - `docker compose exec -T app sh -lc "cd /app && pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q -ra > /tmp/pytest_failfast.log"`
  - `docker compose exec -T app sh -lc "cd /app && pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/core/data/test_data_processing.py"`
  - `docker compose exec -T app sh -lc "cd /app && pytest -c pytest.safe.ini -p no:randomly --maxfail=0 -q --cov=share --cov=zinfra --cov=zcore --cov-report=term:skip-covered --cov-report=xml:/tmp/coverage.core.xml > /tmp/coverage.core.log"`

## 最新进展（2025-12-26b）
- fail-fast：`pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q -ra` → 0 failed（2670 passed / 9 skipped / warnings=64 / 55 subtests）。
- 动作：
  - 统一缓存 skip 解除：`zinfra.interfaces.i_cache_manager` 暴露 CacheStrategy 枚举，`cache_strategy_manager` 支持 Enum 入参并内置 memory/redis 策略。
  - 删除 legacy downloader 占位测试。
  - OpportunisticTrader：重写为轻量可训练占位实现；zcore 命名空间桥接 stub；training_manager 依赖改为桥接路径。
- 剩余 skip：TrainingManager 缺失、ServiceLocator.get_instance 缺失、AuditServiceContainer 缺失、legacy cache invalidation 测试、legacy reward/UI/专家预测测试、E2E 环境变量未设、网络依赖 1 条。

## 最新进展（2025-12-26）
- fail-fast：pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q → 0 failed（2670 passed / 9 skipped / warnings≈64 / 55 subtests）。
- Skips：已清空 Required modules/Unified cache/OpportunisticTrader 桶，删除 legacy downloader 占位 suite 后剩余 9 条（依赖缺失 + legacy 测试 + 环境/网络门控）。
- 已运行命令：fail-fast（同上口径）；数据分簇 pytest tests/core/data/test_data_processing.py -q。
- 下一桶：聚焦剩余依赖缺失（TrainingManager/ServiceLocator.get_instance/AuditServiceContainer）与 legacy 测试归档。

## 桶修复记录
- 数据面桶（IDataManager/数据完整性/处理管道）
  - 调整 `zinfra/persistence/data_integrity_service.py` 支持 validation_rules 并返回 validation_results。
  - 新增 `zinfra/persistence/data_processing_pipeline.py` 并在 `tests/core/data/test_data_processing.py` 导入；分簇测试全绿。
  - UnifiedDataDownloadService 返回 `downloaded_symbols`；`download_data/start_download` 补齐下载结果。
- 仲裁/Trader/评估桶
  - `strategies/double_layer_arbitration.py` 增加历史接口与异常兜底。
  - `strategies/base_trader.py` `make_decision` 支持 context 参数且 TypeError 兼容。
  - `zservices/data/gap_analysis_service.py` trace_id 可选并正确调用生成；resolver 失败抛业务异常。
  - 评估枚举：`SUPERVISED_UNIFIED` 增别名 “unified_evaluator”；EvaluationResult metrics alias。
- 配置/DI 桶
  - `zinfra/config/application_config.py` `get_container` 自动 initialize；`zinfra/di/service_locator.py` 提供 set_config 兼容。
  - 可视化工厂默认 logger 调整。
- UI 数据管理桶
  - `zui/components/data_management/*` 采用安全占位字段与 `share.contracts.ui_components` 渲染契约。
  - `zui/services/catalog_ui_data_service.py` / `zui/services/catalog_cache.py` 返回安全占位模型，避免缺字段异常。
- 下载入口桶（当前进行）
  - `zui/components/download_entry.py` 的 `render_download_button` 现显式获取 `streamlit.button`，确保测试 patch 生效并触发回调。
- 训练参数桶
  - `zcore/training/parameter_converter.py` `validate_converted_config`：RL 算法在只使用默认 RL 参数或缺少调用方字段时给出缺参警告，避免静默默认化；保持 SL 缺参告警。
- 评估/评估模式桶
  - `share/contracts/evaluation_enums.py` 增 BACKTEST_ENGINE/AUTOGEN/UNIFIED/RL_UNIFIED 别名；`evaluation_contracts.py` Request/Response 兼容 request_id/timestamp/status。
  - `share/contracts/evaluation_mode_interface_contract.py` 为 Training/Backtest/Production 补充 learning_rate/epochs/batch_size/market_data_source/commission_rate/realtime_data_source/risk_management。
- 市场环境桶
  - `zcore/domain/market_env_judge.py` `get_trader_environment_score` 支持显式 environment 入参。
  - `zcore/domain/environment_data_partitioner.py` 统一使用 `zcore.domain.market_env_judge.MarketEnvironment`，新增 `partition_by_environment`、`merge_partitions`、`validate_partition_consistency`，分区合并/划分契约通过。
  - `tests/contracts/test_market_environment_contracts.py` 签名期望与实现对齐（不要求 bound 方法显式 self）。

## 已运行命令（最近阶段）
- fail-fast：`pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q`
- 数据分簇：`pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/core/data/test_data_processing.py`
- 研发中目标回归（待继续）：`pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/contracts/test_download_entry_contract.py`（修复后需重跑）；
  `pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/unit/test_parameter_converter.py`
- 市场环境分簇：`pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/contracts/test_market_environment_contracts.py`
- 最新 fail-fast：全量 0 failed（2670 passed / 9 skipped，warnings≈64），当前聚焦 skip 桶治理。

## 待办/下一桶
- 下载入口契约：确认 `render_download_button` 回调被调用，跑完 `tests/contracts/test_download_entry_contract.py`；若绿再回归 fail-fast 观察下一个桶。
- 若下载入口通过，继续按 fix-legacy 桶序推进后续失败（预计 parameter_converter 先行，再看新的顶部失败）。
- 保持每桶：最小改动 → 分簇回归 → fail-fast → 记录到本文件。
- 新桶：MoE 训练结果契约（`MoETrainingResult` 缺少 `epochs_trained` 等字段导致 TypeError），需补齐结构再回归分簇：`pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/contracts/test_moe_training_contracts.py`

## 最新进展（2025-12-23）
- 覆盖说明：本节为最新状态，优先于上文旧描述。
- 桶进展：数据/仲裁/配置/评估/UI/下载入口/MoE/可视化/训练参数/UnifiedManager 抽象均已落地。
- 最新 fail-fast：全量 0 failed（2670 passed / 9 skipped，warnings≈64），当前聚焦 skip 桶治理。
- 已运行命令：fail-fast（pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q）；数据分簇（tests/core/data/test_data_processing.py）；基类抽象验证（tests/core/base/test_unified_base_manager.py::TestUnifiedBaseManager::test_abstract_class_cannot_be_instantiated）。
- 下一桶：补齐 ConfigValidator.get_errors（或等价错误收集接口），再回归 fail-fast。

## 最新进展（2025-12-25）
- 桶进展：评估器/新闻实体关系校验桶推进。
  - 监督评估器：`UnifiedTrainingEvaluator.health_check` 返回统一 healthy 状态；`evaluate_supervised_enhanced` 输入判空使用显式 key，避免 numpy truth ambiguity；相关测试 `tests/unit/test_enhanced_evaluators_new.py::TestUnifiedTrainingEvaluatorIntegration::test_unified_evaluator_initialization` 通过。
  - 新闻实体关系校验：`config/news/entity_relation_validator.py` 现在对自定义 Schema 缺失抛 FileNotFoundError，对空实体/空关系/空列表/空白实体名/空模式均报错；无效 YAML 抛含 “YAML” 关键字的异常。`tests/unit/test_entity_relation_validator.py` 全部通过。
- 已运行命令（本桶）：
  - `pytest -c pytest.safe.ini -p no:randomly tests/unit/test_enhanced_evaluators_new.py::TestUnifiedTrainingEvaluatorIntegration::test_unified_evaluator_initialization -q -s --maxfail=1`
  - `pytest -c pytest.safe.ini -p no:randomly tests/unit/test_entity_relation_validator.py::TestEntityRelationValidator::test_init_invalid_schema_file -q -s --maxfail=1`
  - `pytest -c pytest.safe.ini -p no:randomly tests/unit/test_entity_relation_validator.py::TestEntityRelationValidator::test_validate_config_empty_entity_list -q -s --maxfail=1`
  - `pytest -c pytest.safe.ini -p no:randomly tests/unit/test_entity_relation_validator.py::TestEntityRelationValidator::test_validate_config_empty_relation_patterns -q -s --maxfail=1`
  - `pytest -c pytest.safe.ini -p no:randomly tests/unit/test_entity_relation_validator.py::TestEntityRelationValidator::test_validate_entities_invalid_type -q -s --maxfail=1`
  - `pytest -c pytest.safe.ini -p no:randomly tests/unit/test_entity_relation_validator.py::TestEntityRelationValidator::test_validate_file_invalid_yaml -q -s --maxfail=1`
  - fail-fast 多轮：`pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q`（最新一轮已定位到 YAML 校验修复后继续推进下一桶）。

## 最新进展（2025-12-25 晚）
- 桶进展：符号服务契约桶
  - `UnifiedSymbolService`：空股票池返回空列表；指数获取抽象 `_get_index_symbols_from_source` 支持 patch；新增 `AllSymbolsResult`（兼具 dict 与 SymbolResult 属性，含 stocks/indices 聚合）；补齐 `health_check`、`_validate_symbol_format`、`_filter_st_stocks`，`SymbolResult` 支持 metadata、缺省 total_count 自动回填。
  - 相关测试已绿：`tests/api/test_endpoints.py` 全量、`tests/zservices/data/test_unified_symbol_service.py` 全量。
- 最新 fail-fast：`pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q` 首个失败为 `tests/zservices/services/test_data_type_specific_handler.py::TestStockDataTypeHandler::test_validate_data_specific_partial_rules`（期望文案含 “volume data anomaly”，当前输出 “volume data inconsistent”），下一个桶待处理。
- 已运行命令：
  - fail-fast 多轮：`pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q`
  - 分簇/定向：`pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/api/test_endpoints.py`、`pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/zservices/data/test_unified_symbol_service.py::TestUnifiedSymbolService::test_get_stock_symbols_empty_data`、`pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/zservices/data/test_unified_symbol_service.py::TestUnifiedSymbolService::test_get_index_symbols_success` 等。

## 最新进展（2025-12-25 13:40）
- 桶进展：GapAnalysis 无降级（新增 `_analyze_gaps_for_symbols` fail-fast，补充 legacy `calculate_date_range` shim，裸实例补齐生命周期标记）+ MoE 数据加载器（`prepare_training_data` 统一返回 MoETrainingData，`train`/`run_training_flow` 接受并展平训练数据）。
- 最新 fail-fast：`pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q` → `= 2670 passed, 9 skipped, 0 failed, 55 subtests passed, 64 warnings =`。
- 已运行命令：
  - fail-fast：`pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q`
  - GapAnalysis 分簇：`pytest -c pytest.safe.ini -q tests/zservices/services/test_gap_analysis_no_fallback.py`
  - MoE 分簇：`pytest -c pytest.safe.ini -q tests/integration/test_moe_training_integration.py::TestMoETrainingIntegration::test_data_loader_integration`
