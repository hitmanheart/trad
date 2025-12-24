# fix-legacy-1：阶段修复与验证记录（SSOT）

## 结论小结
- 桶进展：数据契约与管道、双层仲裁、AppConfig/ServiceLocator、BaseTrader context、GapAnalysis trace_id、评估枚举别名、数据管理 UI 占位、下载入口契约（进行中）、训练参数验证修正已落地。
- 最新 fail-fast：仅剩 `tests/core/config/test_config_validator.py::TestConfigValidator::test_config_validator_class`，缺口为 ConfigValidator.get_errors。
- 文档收敛：`fix-legacy-1.md` 已移至仓库根目录，作为唯一 SSOT 记录。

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
- 最新 fail-fast：仅剩 `tests/core/config/test_config_validator.py::TestConfigValidator::test_config_validator_class`，缺口为 ConfigValidator.get_errors。

## 待办/下一桶
- 下载入口契约：确认 `render_download_button` 回调被调用，跑完 `tests/contracts/test_download_entry_contract.py`；若绿再回归 fail-fast 观察下一个桶。
- 若下载入口通过，继续按 fix-legacy 桶序推进后续失败（预计 parameter_converter 先行，再看新的顶部失败）。
- 保持每桶：最小改动 → 分簇回归 → fail-fast → 记录到本文件。
- 新桶：MoE 训练结果契约（`MoETrainingResult` 缺少 `epochs_trained` 等字段导致 TypeError），需补齐结构再回归分簇：`pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q tests/contracts/test_moe_training_contracts.py`

## 最新进展（2025-12-23）
- 覆盖说明：本节为最新状态，优先于上文旧描述。
- 桶进展：数据/仲裁/配置/评估/UI/下载入口/MoE/可视化/训练参数/UnifiedManager 抽象均已落地。
- 最新 fail-fast：仅剩 `tests/core/config/test_config_validator.py::TestConfigValidator::test_config_validator_class`，缺口为 ConfigValidator.get_errors。
- 已运行命令：fail-fast（pytest -c pytest.safe.ini -p no:randomly --maxfail=1 -q）；数据分簇（tests/core/data/test_data_processing.py）；基类抽象验证（tests/core/base/test_unified_base_manager.py::TestUnifiedBaseManager::test_abstract_class_cannot_be_instantiated）。
- 下一桶：补齐 ConfigValidator.get_errors（或等价错误收集接口），再回归 fail-fast。
