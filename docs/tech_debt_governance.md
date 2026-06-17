# 技术债清债治理说明（SSOT）

## 结论小结

- 本文件用于说明本仓库内 legacy / shim / 向后兼容 技术债的扫描口径与操作方式（以可复现工具输出为准）。
- 注意：本项目里 adapter 是常见架构命名；不能将所有 adapter 一概视为技术债。
- 目标：SSOT 收敛 + 删除迁移入口；以“删除才算完成”为度量。
- 配置管理 SSOT：`config.unified_config_v2`；仓库内不存在 `config/config_manager.py`，请勿以该路径记录/跟踪工作项。

## SSOT（事实来源）

- 扫描器（可复现）：tools/checks/track_debt_code.py
- 关键词扫描（运行态/不提交）：runtime_data/legacy_keyword_scan_last.json
- 导入面审计（运行态/不提交）：runtime_data/import_surface_audit_last.json

说明：过程文档 docs/legacy/fix-legacy-2.md 已清零删除（见 git log，最后一次变更：24f09c6af）；如需追溯过程，以 git log 为准。

## 已完成里程碑（示例，避免口径被忽视）

- 佣金口径 SSOT：用户明确口径为 万分之 1.2 = 0.00012（注意不是 0.0012）。
- 清债原则：优先删迁移入口与双入口；宁可显式 status=error/no_data，也不产出“看起来像真的结果”。
- 第一批 tests-only 清理（2026-04-26，北京时间）：`zcore/domain/environment_data_partitioner.py` 与 `zservices/data/core/metadata_fallback_logger.py` 已按“无生产消费者 + 替代入口清楚 + Docker 子集验证通过”完成退役；后续扫描不应再把这两条作为待办。
- Top10 清理第一至第三批（2026-04-26，北京时间）：日志旧导入面 `zservices/monitoring/logging/*`、无实际业务消费者的 `zinfra/persistence/services/base_data_download_service.py`、旧通用训练服务链 `zservices/training/training_service.py` + `zcore/training/model_selector.py` 已退役；正式日志入口为 `zinfra.logging.log_config`，正式下载入口为 `zservices.data.unified_download_service.UnifiedDataDownloadService`，正式训练入口以 RL/LGBM runtime 与 shadow training service 为准。

## 当前冻结对象（命中关键词但当前不删）

- 我们想做什么
  - 把“会被 legacy / shim / deprecated / research-only 关键词扫到，但当前不能删”的对象列成冻结清单。
- 为什么要做
  - 对炒股赚钱来说，误删正式护栏或研究证据入口，比多留一行旧命名更危险；误删后可能让训练、选股、回放或字段研究失去保护，导致收益证据失真。
- 做完如何判断有没有用
  - 下一轮 keyword scan 命中这些对象时，先按本清单标记为 `freeze` 或 `monitoring-only`，不得直接进入删除候选；若要改变状态，必须先重新做生产/测试/文档消费者审计并给出 Docker 验证命令。

| 对象 | 当前分类 | 当前用途 | 生产消费者 | 测试/文档消费者 | 替代正式入口 | 当前动作 | 停止条件 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `strategies/ai_traders/ai_base_trader.py::BaseEnvTrader` | 历史兼容基类 / 边界护栏 | 仅允许作为 `legacy_compatibility_base` 与兼容预测结构留痕；不承担正式训练协调职责 | `strategies.__init__` 仍保留懒加载导出；非正式历史残留类/本地契约可引用 | README、`PROJECT_CONTRACTS.md`、RL 边界测试、trader runtime contract 测试 | 正式训练入口：`zservices/training/rl_training_runtime.py`；正式 trader 运行契约：`strategies/ai_traders/trader_runtime_contracts.py` 与 `trader_runtime_support.py` | 保留并冻结；不得恢复训练协调壳 | 若要删除，必须先移除公开导出与边界测试，并证明不会改变 4 trader 正式 runtime 口径 |
| `strategies/ai_traders/trader_explorer.py::ExplorerTrader` | runtime contract 兼容壳 / 边界样本 | 保留 explorer 的确定性 `generate_signals(...)` 与学习字段最小读取器，用于历史兼容、局部诊断和 4 trader runtime contract 测试；不代表 explorer 今日正式生产主脑 | `strategies.__init__` 懒加载导出、`strategies/ai_role_registry.py` 角色登记仍指向该类；当前 `compat_surface_inventory` 只看到测试 import，但不能据此删除 | trader runtime contract、held position、buy-side seat、learning fields、deterministic 单测；README/PROJECT_CONTRACTS 约束 4 trader 不再共同继承 `BaseEnvTrader` | 正式今日主链为 `RL incumbent serving -> team fusion -> final plan`；runtime 契约入口为 `strategies/ai_traders/trader_runtime_base.py`、`trader_runtime_contracts.py` 与 `trader_runtime_support.py` | 保留并冻结；不得因 tests-only 统计直接删除 | 若要删除，必须先迁移 `strategies.__init__` / `ai_role_registry` / 全部 4 trader runtime contract 测试，并证明 explorer 正式回放、学习字段与持仓动作边界已有替代入口 |
| `zservices/training/sector_moneyflow_feature_research_service.py` | research-only 正式研究入口 | 评估板块资金流候选字段和已退役旧弱字段，只生成 research-only 证据 | `tools/build_sector_moneyflow_feature_research.py` | README、`PROJECT_CONTRACTS.md`、`STOCK_SELECTION_QUALITY_ICIR_ARCHIVE.md`、工具/服务单测 | 正式 LGBM/RL 主链不消费该服务；字段是否进入正式主链仍看 LGBM 训练与正式证据链 | 保留为 research-only，不进入删除池 | 若字段研究入口退役，必须先改 README / tools 索引 / PROJECT_CONTRACTS，并迁移或删除对应测试 |
| `zui.__init__` / `zui.components.__init__` | public UI export freeze | 仍承担公开 UI 组件导出与契约样本职责，当前无证据支持继续收口 | 当前数据管理类组件通过包级导出面暴露；README/技术债记录/组件契约测试仍引用这些公开入口 | `tests/contracts/test_ui_component_unified_architecture.py`、`tests/contracts/test_subpage_component_dependency_injection.py`、`tests/e2e/test_data_management_components.py`、`tests/unit/test_lazy_import_entrypoints_governance.py`、技术债记录 | `zui.base` / `zui.components.data_management.*` / `zui.utils` 具体模块 | 冻结保留；除非先迁移公开契约测试与文档口径，否则不删包级导出 | 若未来要收口，必须先确认 `zui` 顶层入口不再是公开契约，并同步迁移 UI 契约测试与技术债说明 |
| `trad_data.__init__` | package export freeze | 当前未见外部聚合消费者，但包内职责与 README 仍把 `DataCache / StandardDataFormat / DataQuality*` 视作 trad_data 领域入口，不适合直接删导出 | `news/analyzers/news_policy_analyzer.py`、`trad_data.data_validator`、`trad_data.stock_pool_manager` 等仍直接消费具体模块；README 明确保留 `trad_data.data_cache.DataCache` 历史兼容语义 | `README.md`、trad_data 相关单测、历史 logging 测试 | `trad_data.data_cache` / `trad_data.data_interface` / `trad_data.quality_report` 等具体模块 | 冻结保留；若未来要收口，先做 `trad_data` 域入口梳理，不直接删 `__init__` 导出 | 若无法先澄清 trad_data 域正式入口和 DataCache 兼容边界，禁止只凭“外部导入少”收口 |
| `share.__init__` | empty package freeze | 已是空导出面，仅保留共享层包说明，不构成继续治理收益 | 无聚合导出消费者；调用方都走 `share.interfaces` / `share.types` / `share.contracts` 等子模块 | `tests/contracts/test_share_exceptions.py` 等通过子模块消费 | `share.interfaces` / `share.types` / `share.contracts` / `share.exceptions` | 保留现状；不新增顶层导出 | 若未来有人想往 `share.__init__` 塞顶层导出，必须先证明不会放大跨层误导 |

## 近期已完成收口（避免已删项继续占冻结清单）

| 对象 | 收口类型 | 结论 | 正式 owner / 替代入口 | 当前护栏 |
| --- | --- | --- | --- | --- |
| `trad_data/data_mapper.py::DataSourceMapper` | compat shim 删除 | 已删除；零生产消费者、零仓内导入 | `zcore.mapping.data_field_mapper.DataFieldMapper` / `zcore.mapping.unified_mapper.UnifiedMapper` | `tests/unit/trad_data/test_data_mapper_logging.py` 直接验证正式 owner |
| `zinfra/di/service_bootstrap.py::_register_business_services` 中 IData* 占位重复注册 | 文件内重复注册收口 | 已删除重复占位；保留 `_register_data_services` 单一 owner | `_register_data_services` | `tests/unit/test_service_bootstrap_injection_debt_governance.py` |
| `zcore/mapping/__init__.py` 包级重导出耦合 | import-surface 收口 | 已改为惰性导出；轻量映射导入不再绑死 `sklearn` | `zcore.mapping` | `tests/unit/test_imports.py` |
| `trad_data/sources/tushare/*` 复制版 `UnifiedMapper` | 重复实现收口 | 已抽到共享 `trad_data/sources/tushare/unified_mapper.py`，并将类名收窄为 `TushareUnifiedMapper` | `trad_data.sources.tushare.unified_mapper.TushareUnifiedMapper` | `tests/unit/test_imports.py` |
| `zinfra/di/container.py` + `service_container.py` + `audit_container.py` 三套容器并存 | 多容器并存退役 | 已删除 `service_container.py`、`audit_container.py`；正式 DI 主链收口 | `zinfra.di.container.Container` / `zinfra.di.service_bootstrap.ServiceBootstrap` | `tests/unit/test_imports.py`、`tests/unit/test_zinfra_di_surface_governance.py` |
| `trad_data/unified/field_mapper.py::FieldMapper` | 零消费者重复映射删除 | 已删除 | `zcore.mapping.data_field_mapper.DataFieldMapper` / `trad_data.sources.tushare.unified_mapper.TushareUnifiedMapper` | `tests/unit/test_imports.py` |
| `AuditServiceContainer` 聚合导出面 | public export 退役 | 已从聚合导出与实现文件同步删除 | `Container/get_container + ServiceBootstrap` | `tests/unit/test_zinfra_di_surface_governance.py` |
| `zcore.market_state.__init__` 对 `UnifiedMapper / UnifiedMarketState` 的重导出 | package export 收口 | 已删除零消费者重导出；只保留 `MarketStateProvider` | `zcore.market_state.MarketStateProvider`；映射 owner 仍在 `zcore.mapping.unified_mapper` | `tests/unit/test_market_state_provider_import_debt_governance.py` |
| `zinfra.adapters.__init__` 对 `AuditServiceAdapter / LoggerAdapter / ServiceFactoryAdapter` 的重导出 | package export 收口 | 已删除零消费者聚合导出；3 个旧 adapter 实现本体均已退役 | `zinfra.base.audit.AuditService` / `zinfra.logging.log_config.LoggerService` | `tests/unit/test_zinfra_di_surface_governance.py`、`tests/unit/test_imports.py`、`tests/unit/zinfra/test_service_factory_adapter_retired_governance.py` |
| `zinfra/adapters/logger_adapter.py::LoggerAdapter` | 默认 runtime owner 迁移 | 已删除旧 adapter；`ILogger` 默认实现迁到正式日志 owner | `zinfra.logging.log_config.LoggerService` | `tests/unit/test_zinfra_adapter_runtime_owners_governance.py`、`tests/unit/zinfra/test_logger_service_object_contract.py` |
| `zinfra/adapters/audit_service_adapter.py::AuditServiceAdapter` | 默认 runtime owner 迁移 | 已删除旧 adapter；`IAuditService` 默认实现迁到正式审计 owner | `zinfra.base.audit.AuditService` | `tests/unit/test_zinfra_adapter_runtime_owners_governance.py`、`tests/unit/zinfra/test_audit_service_object_contract.py` |
| `zinfra.external.implementations.__init__` / `zinfra.external.implementations.data::CsvDataManager` | package export 收口 / 零消费者类删除 | 已删除包级重导出与零消费者 `CsvDataManager`；正式调用方改走具体模块 | `zinfra.external.implementations.config.yaml_config_manager.YamlConfigManager` / `zinfra.external.implementations.data.DataImplementation` | `tests/unit/test_zinfra_di_surface_governance.py`、`tests/unit/test_imports.py`、`tests/unit/zinfra/test_data_implementation_logging.py`、`tests/unit/zinfra/test_yaml_config_manager_object_contract.py` |
| `share.governance.__init__` / `zcore.rules.governance.__init__` | package export 收口 | 已删除零生产消费者的包级聚合导出；调用方不再使用包级治理入口 | `zservices.governance.service_factory` / `zcore.rules.governance.service_base` | `tests/unit/test_imports.py` |
| `share/governance/service_factory.py` | tests-only 历史实现退役 | 已删除；无正式生产消费者、无 README / PROJECT_CONTRACTS 正式入口 | `zservices.governance.service_factory` | `tests/contracts/test_share_governance_retired_surface.py`、`tests/unit/test_imports.py` |
| `zcore/rules/governance/service_factory.py` | tests-only 历史实现退役 | 已删除；仅剩防回流单测消费者 | `zservices.governance.service_factory`；`zcore.rules.governance.service_base` 继续保留给可视化等正式消费者 | `tests/unit/test_zcore_governance_no_data_downloader_adapter_backflow.py`、`tests/unit/test_imports.py` |
| `zcore/rules/governance/health_monitor.py` | tests-only 历史实现退役 | 已删除；正式健康监控主链已在 `zservices.governance.health_monitor`，仓内无生产消费者 | `zservices.governance.health_monitor` | `tests/unit/test_zcore_governance_retired_surfaces.py`、`tests/unit/test_imports.py` |
| `zcore/rules/governance/tribe_manager.py` | 零消费者历史治理模块退役 | 已删除；无 README / docs 正式入口、无生产消费者，仅剩历史契约测试自保 | 无独立正式 owner；当前进化读板正式链路以 `zservices.governance.evolution_monitor_service` 为准 | `tests/unit/test_zcore_governance_retired_surfaces.py`、`tests/unit/test_imports.py` |
| `zcore/rules/governance/evolution_monitor.py` | tests-only 历史实现退役 | 已删除；正式策略监控/离线评估只读 SSOT 已收口到 `zservices.governance.evolution_monitor_service` | `zservices.governance.evolution_monitor_service` | `tests/unit/test_zcore_governance_retired_surfaces.py`、`tests/unit/test_imports.py` |
| `share/contracts/evolution_monitoring_contracts.py` 中 `EvolutionMonitor.*` 主命名 | 契约命名收口 | 已将主命名切到 `EvolutionMonitorService.*`；旧名仅保留兼容别名，避免误读为仍有第二套正式实现 | `zservices.governance.evolution_monitor_service` | `tests/contracts/test_evolution_monitoring_contracts.py`、`tests/unit/test_evolution_data_adapter.py` |
| `zapi/adapters/evolution_data_adapter.py` | 零消费者历史副本退役 | 已删除；仓内无生产/测试消费者，正式适配器已收口到 `zservices.adapters.evolution_data_adapter` | `zservices.adapters.evolution_data_adapter` | `tests/unit/zapi/test_evolution_data_adapter_retired_surface.py`、`tests/unit/test_imports.py` |
| `zinfra/persistence/unified_data_validation_service_impl.py` | tests-only 历史验证实现退役 | 已删除；正式默认统一验证 owner 已是 `zservices.validation.validation_service.UnifiedDataValidationService`，仓内无生产消费者 | `zservices.validation.validation_service.UnifiedDataValidationService` / `zservices.validation.data_validation_service_impl.DataValidationServiceImpl` | `tests/unit/zinfra/persistence/test_unified_data_validation_service_retired_surface.py`、`tests/unit/test_imports.py` |

### `compat_surface_inventory` tests-only 复核（2026-05-18，北京时间）

- 本轮对象：`strategies.ai_traders.ai_base_trader`、`strategies.ai_traders.trader_explorer`、`zservices.training.sector_moneyflow_feature_research_service`。
- 复核结论：三者均不进入删除池；`BaseEnvTrader` 是历史兼容边界护栏，`ExplorerTrader` 是 4 trader runtime contract 的 explorer 边界样本，板块资金流 research service 是 README / PROJECT_CONTRACTS 明确的 research-only 字段研究入口。
- 验证口径：Docker/app 运行 `compat_surface_inventory` 仍为 `delete_candidate=0`、`tests_only=3`；本段用于把 `tests_only` 从“待删候选”改读为“需冻结复核对象”。
- 后续规则：只要 `strategies.__init__`、`ai_role_registry`、README/PROJECT_CONTRACTS 或工具索引仍消费这些边界，禁止按 import 计数直接删除。

## 已退役删除

### `docs/` 空入口复核（2026-05-18，北京时间）

- 本轮对象：`docs/reports/` 空目录、README 中已不存在的 `docs/implementation/*` 当前入口提示。
- 处理结论：删除未被 Git 跟踪且无文件的 `docs/reports/` 本地空目录；README 当前入口改为现存 `docs/architecture/*`、`docs/howto/*`、`docs/quality/*`。
- 不处理对象：`docs/research/COMPLETE_RESEARCH_AND_FINAL_RECOMMENDATION.md` 内的 `docs/implementation/*`、`docs/summary/*` 引用属于历史研究材料；`docs/architecture/DATA_STORAGE_AND_METADATA_GOVERNANCE.md` 中列出的旧 `docs/data/*` 属于历史追溯说明，不作为当前目录入口。
- 验证口径：`git ls-files docs/reports docs/implementation docs/summary docs/data` 无跟踪文件；不影响代码、配置、schema、latest/history/manifest 或正式消费者。

### `docs/rfc/` 复核（2026-05-18，北京时间）

- 本轮对象：`docs/rfc/0001-unified-evaluation-contracts.md`、`0002-risk-manager-drawdown-semantics.md`、`0004-market-env-trader-weight-calibration.md`、`0005-evaluation-mechanisms-consolidation.md`、`RFC-delete-gap-and-unused-methods.md`。
- 复核结论：不删除。`0004` 仍被 README 作为 MarketEnv→Trader monitoring-only 当前入口引用；`0002` 与 `0005` 对应当前 RiskManager / FitnessPolicy 口径；`0001` 对应仍存在的 UnifiedTrainingEvaluator / EvaluationConfig / EvaluationResult 兼容面；`RFC-delete-gap-and-unused-methods.md` 改标为历史草案、不得执行。
- 风险说明：`RFC-delete-gap-and-unused-methods.md` 旧文案提到删除 `gap_analysis_service` / `unified_download_core`，但当前代码、README 和 PROJECT_CONTRACTS 均证明这两个入口仍服务正式数据主链；只能保留为历史来路，不得作为删除依据。
- 验证口径：`rg` 复核 README 只直接引用 `0004`；代码/测试/契约仍大量消费 evaluation、RiskManager、FitnessPolicy、GapAnalysis 和 UnifiedDownloadCore 相关入口。

### `docs/research/` 复核（2026-05-18，北京时间）

- 本轮对象：`docs/research/COMPLETE_RESEARCH_AND_FINAL_RECOMMENDATION.md`、`bayes_kelly_position_sizing_research_archive_2026_05.md`、`position_management_mainline_status_2026_05_16.md`、`raw_vs_formal_research_account_2024_2026.md`、`market12_probe/market12_factor_probe_last.md`。
- 处理结论：不删除研究材料；`COMPLETE_RESEARCH_AND_FINAL_RECOMMENDATION.md` 顶部补“历史研究归档，不得作为当前实施入口或删除依据”状态。
- 不处理对象：未跟踪的 `docs/research/opportunistic_holding_compare_plan_2026_05.md` 属于用户侧文件，本轮只读复核，不修改。
- 保留原因：`bayes_kelly`、`position_management`、`raw_vs_formal` 已明确 research-only / 归档边界；`market12_probe` 是 `tools/run_market12_factor_probe.py` 的 docs latest 输出；`COMPLETE_RESEARCH...` 虽然标题像“最终方案”，但当前代码仍保留 TaskQueueManager、session_state 与 scheduler 相关实现，必须降级为历史追溯材料。
- 验证口径：只改文档状态，不影响代码、配置、schema、latest/history/manifest、模型训练或正式消费者。

### `docs/archive/` 复核（2026-05-18，北京时间）

- 本轮对象：`docs/archive/` 下 10 个 Git 跟踪归档文件。
- 处理结论：不删除归档文件；修正 `fix-learn-1-archive.md` 与 `fix-yinzi-1-archive.md` 的文件头路径/文件名，避免误读为根目录活跃文档。
- 保留原因：`FIX_HUICE_1_ARCHIVE.md`、`fix-menv-1/2`、`AUTOGEN_CACHE_RETIREMENT_ARCHIVE.md` 等仍被 README、PROJECT_CONTRACTS、tools/readme-tools 或测试引用；其余归档文件已经明确“不作为当前执行计划”或“归档/summary”边界。
- 验证口径：只改文档头和治理记录，不影响代码、配置、schema、latest/history/manifest、模型训练或正式消费者。

### `zcore/interfaces/i_indicator_calculator.py`（2026-05-17，北京时间）

- 对象：`zcore/interfaces/i_indicator_calculator.py`
- 分类：`readonly_or_zero_behavior`
- 原用途：迁移 shim，保持历史 `zcore.interfaces.i_indicator_calculator` import surface。
- 替代入口：`zcore.kernel.interfaces.indicator_calculator`；正式服务消费侧继续使用 `share.interfaces.IIndicatorCalculator`。
- 处理结论：删除 shim，测试引用迁移到 canonical 入口；`zcore/interfaces` 只保留当前正式策略接口，不再保留指标 shim。
- 验证命令：Docker/app 跑 indicator interface/surface/contract 子集；若失败，不得宣称删除完成。

### `strategies/strategy_manager.py`（2026-05-18，北京时间）

- 对象：`strategies/strategy_manager.py`
- 分类：`readonly_or_zero_behavior`
- 原用途：旧策略管理器，包含已退役 `strategy_type=rl` 与 challenger registry 写入口的 fail-fast 护栏。
- 替代入口：正式策略注册事实使用 `strategies/strategy_registry.py` 与 `strategies/strategy_registry.json`；正式 RL 主线使用 trader runtime / `zservices/training/rl_training_runtime.py`。
- 处理结论：删除只有测试消费者的旧管理器本体；保留测试锁定模块不得回流，且不得重新生成 `config/strategy_registry.json`。
- 验证命令：Docker/app 跑 retired StrategyManager guard 子集；若失败，不得宣称删除完成。

### `scripts/margin_feature_validation.py`（2026-05-18，北京时间）

- 对象：`scripts/margin_feature_validation.py`
- 分类：`readonly_or_zero_behavior`
- 原用途：一次性 margin 特征有效性验证实验脚本，手工读取 margin / stock_daily / fundamental 本地快照并写 `runtime_data/margin_validation_result.csv`。
- 删除原因：未发现外部消费者或正式入口；脚本说明仍建议接入 MoE，与当前 MoE 已退出正式主链口径不一致；当前 margin 特征能力已由正式 stock selection feature builder / LGBM 数据集测试覆盖。
- 替代入口：正式特征构造看 `share/utils/stock_selection_feature_builders.py` 与 LGBM 数据集服务；研究结论应进入 docs/research 或 runtime 读板，不再保留 `scripts/` 孤立实验入口。
- 回滚方式：`git restore -- scripts/margin_feature_validation.py`。
- 验证命令：Docker/app 跑 no-scripts import gate 与 margin feature 相关单测；若失败，不得宣称删除完成。

### `strategies/stock_selector_moe.py` 与 `stock_selector_moe_modules/`（2026-05-18，北京时间）

- 对象：`strategies/stock_selector_moe.py`、`strategies/stock_selector_moe_modules/`。
- 分类：`readonly_or_zero_behavior`。
- 原用途：历史 MoE 命名兼容层，把旧 `strategies.stock_selector_moe` 与 `strategies.stock_selector_moe_modules` 导入转发到当前 StockSelector canonical 实现。
- 删除原因：仓内未发现正式生产消费者；兼容层只保留旧路径，不承载独立业务逻辑；继续保留会让新 AI 误以为 MoE selector 仍是可用主链入口。
- 替代入口：正式选股入口统一为 `strategies/stock_selector.py`；内部模块统一为 `strategies/stock_selector_modules/`。
- 影响边界：不改输入输出字段、配置、schema、latest/history/manifest、训练目标、交易计划或仓位逻辑；只删除历史 import surface。
- 回滚方式：`git restore -- strategies/stock_selector_moe.py strategies/stock_selector_moe_modules`；恢复后必须先补消费者迁移计划、契约说明和 Docker/app 子集验证，不得把 MoE 历史路径恢复为正式主链。
- 验证命令：Docker/app 跑 stock selector import guard、RL mainline boundary guard、stock selector scoring 子集；若失败，不得宣称删除完成。

### `tools/experimental/monte_carlo_simulator.py`（2026-05-18，北京时间）

- 对象：`tools/experimental/monte_carlo_simulator.py`。
- 分类：`readonly_or_zero_behavior`。
- 原用途：孤立 Monte Carlo 统计模拟器实验类，未接入正式回测、评估、训练、报告或调度入口。
- 删除原因：仓内只剩文件自身定义和历史 mypy 报告命中；无生产消费者、无测试消费者、无 README / PROJECT_CONTRACTS 正式入口。继续保留会让 `tools/experimental/` 看起来像仍有可用研究入口。
- 替代入口：正式评估与回测证据继续走 `UnifiedTrainingEvaluator.evaluate(EvaluationRequest)`、offline eval、promotion evidence 和正式 review 读板；若未来需要 Monte Carlo 统计显著性，必须先写入 README / PROJECT_CONTRACTS 或正式 howto，再新增可验证入口。
- 影响边界：不改数据源、schema、配置、latest/history/manifest、模型训练、reward、observation、交易计划、订单或仓位；只删除无消费者实验代码。
- 回滚方式：`git restore -- tools/experimental/monte_carlo_simulator.py`。
- 验证命令：Docker/app 跑 `ruff`、`py_compile` 评估包、reward / evaluation 相关契约测试；若失败，不得宣称删除完成。

### `zcore/evaluation` 旧策略评估旁支接口（2026-05-18，北京时间）

- 对象：`zcore/evaluation/trader_evaluator.py`、`zcore/evaluation/trend_strategy.py`、`zcore/evaluation/volatility_strategy.py`。
- 分类：`readonly_or_zero_behavior`。
- 原用途：旧单 trader reward 聚合器与趋势/波动抽象接口；未由 `zcore/evaluation/__init__.py` 导出，也未接入当前 UnifiedTrainingEvaluator / reward registry / fitness policy 主链。
- 删除原因：仓内无生产消费者、无测试消费者；`docs/ai_roles/ai_collaboration_guide.md` 只历史性提到 `TraderEvaluator`，不能作为当前正式入口。继续保留会制造“zcore/evaluation 还有另一套 trader 评估入口”的误读。
- 替代入口：当前正式评估入口为 `strategies/ai_traders/unified_training_evaluator.py` + `share/contracts/evaluation_contracts.py`；fitness 口径看 `zcore/evaluation/fitness_policy.py`；reward 口径看 `reward_factory.py` / `reward_registry.py` / `reward_functions.py`。
- 影响边界：不改统一评估契约、reward 函数、FitnessPolicy、模型比较、训练 latest/history/manifest 或正式交易行为；只删除孤立旧接口。
- 回滚方式：`git restore -- zcore/evaluation/trader_evaluator.py zcore/evaluation/trend_strategy.py zcore/evaluation/volatility_strategy.py`。
- 验证命令：Docker/app 跑 `ruff`、`py_compile zcore/evaluation/*.py`、reward/evaluation 契约与 e2e 子集；若失败，不得宣称删除完成。

### `tools/analysis/` 一次性分析脚本与旧输出（2026-05-18，北京时间）

- 对象：`tools/analysis/*.py`、被 Git 忽略的 `tools/analysis/mypy_report.txt` 与 `tools/analysis/retry_failed_today_output.json`。
- 分类：`readonly_or_zero_behavior`。
- 原用途：历史一次性导入成本、复杂度、重复代码、循环依赖、编码、文件行数、数据一致性、MetricType 映射、ruff 统计等排查脚本与旧输出。
- 删除原因：
  - `tools/readme-tools.md` 未登记 `tools/analysis/` 为当前工具入口；
  - 仓内无生产消费者、无测试消费者；
  - 多个脚本仍引用旧路径、旧模块名或历史 schema，容易被误读为当前治理入口；
  - 两个大型输出文件是被 Git 忽略的历史生成物，不应长期留在工作区。
- 替代入口：
  - 技术债扫描：`tools/checks/track_debt_code.py`；
  - 复杂度与重复代码原始报告：`tools/checks/complexity_analyzer.py`；
  - 大文件扫描：`tools/checks/scan_large_py.py`；
  - 编码检查：`tools/checks/check_file_encoding.py`；
  - 依赖/循环依赖：`tools/dependency_analyzer.py`、`tools/architecture/architecture_validator.py`、对应当前测试；
  - 数据一致性：`tools/diagnostics/unified_metadata_recent_consistency_check.py`、GapAnalysis / UnifiedDownload 正式诊断链；
  - evaluation 字段契约：`share/contracts/evaluation_contracts.py` 与 `tests/contracts/test_evaluation_contracts.py`。
- 影响边界：不改生产代码、调度、配置、schema、latest/history/manifest、模型训练、reward、observation、交易计划、订单或仓位；只删除未登记工具脚本和历史本地输出。
- 回滚方式：跟踪脚本可用 `git restore -- tools/analysis` 恢复；被忽略的旧输出若需要，只能从本地备份或重新生成，不作为项目契约资产。
- 验证命令：Docker/app 跑 `no_scripts_imports_gate`、`compat_surface_inventory`、相关 checks/diagnostics 静态检查与契约测试；若失败，不得宣称删除完成。

## 本地清理与目录降噪

### `tools/backups/`（2026-05-18，北京时间）

- 对象：`tools/backups/` 下的本地旧日志、zip、tar.gz、manifest/summary 与 fix8 trace 子目录。
- 分类：`local_ignored_artifact_cleanup`。
- Git 状态：无 Git 跟踪文件；全部为 `.gitignore` 命中的本地生成物。
- 清理原因：仓内没有当前 README / docs / tools / tests 对这些具体备份文件的消费者；保留在 `tools/` 下会让旧备份误读为当前工具资产或可执行材料。
- 替代入口：正式备份继续使用 `tools/create_backup_v2.py` 与 `docs/backup_restore.md`；历史设计追溯放在 `docs/archive/` 或 Git 历史，不放在 `tools/backups/`。
- 影响边界：不改代码、测试、配置、schema、latest/history/manifest、模型产物、交易计划、订单或仓位；只清理本地忽略文件。
- 回滚方式：这些文件不受 Git 管理；如确需恢复，只能从外部备份或重新生成，不作为项目契约资产。

### 工具缓存目录（2026-05-18，北京时间）

## 体积治理与结构拆分

- 对象：`.import_linter_cache/`、`.pytest_cache/`、`.ruff_cache/`、`zservices/visualization/.mypy_cache/`、`zui/utils/.mypy_cache/`。
- 分类：`local_ignored_artifact_cleanup`。
- Git 状态：均为被 Git 忽略的可再生工具缓存。
- 清理原因：这些缓存不是项目契约、不是正式运行产物、不是模型/报告/latest/history/manifest；长期留在仓库目录会放大本地扫描噪音。
- 不处理对象：`.env`、编辑器配置、根 `backups/` 正式备份、`logs/`、`cache/`、`data_cache/`、`temp/`、`runtime_data/`、`trad_data/` 等运行态或用户/环境状态目录，本轮不按废弃代码处理。
- 回滚方式：无需 Git 回滚；相关工具下次运行会自动重建缓存。

## 体积治理与结构拆分

### `formal_evidence_summary_payload.py` compact builder 拆分（2026-05-18，北京时间）

- 对象：`zservices/preflight/formal_evidence_summary_payload.py`。
- 分类：`readonly_or_zero_behavior`。
- 原用途：通过 `_SOURCE` 注入 formal evidence summary 的 payload 构建函数；文件过长且混合 offline_eval、promotion_evidence、stock_selection_quality、style_fit 等只读摘要 builder。
- 处理结论：迁出核心 compact builder 到 `zservices/preflight/formal_evidence_summary_core_compacts.py`，并由 `formal_evidence_summary_service.py` 在 payload 安装前安装同一批函数；保留原函数名、调用方式和摘要字段语义。
- 影响边界：只读报告摘要层；不改输入数据源、配置、schema、latest/history/manifest、调度入口、模型训练、reward、observation、交易计划、订单或仓位。
- 治理收益：`formal_evidence_summary_payload.py` 从约 3954 行降到 3642 行，核心 compact builder 独立成约 325 行文件，后续排查只读摘要字段时更容易定位。
- 回滚方式：`git restore -- zservices/preflight/formal_evidence_summary_payload.py zservices/preflight/formal_evidence_summary_service.py`，并删除 `zservices/preflight/formal_evidence_summary_core_compacts.py`。
- 验证口径：Docker/app 跑 py_compile 与 `tests/unit/test_formal_evidence_summary_service.py`；若失败，不得宣称拆分完成。

### `formal_evidence_summary_payload.py` RL 迁移摘要 builder 拆分（2026-06-16，北京时间）

- 对象：`zservices/preflight/formal_evidence_summary_payload.py`。
- 分类：`readonly_or_zero_behavior`。
- 原用途：通过 `_SOURCE` 注入 formal evidence summary 的 payload 构建函数；其中 RL 职责迁移进度摘要大函数同时承载零行为清理 helper、paired-control 证据汇总与 team gate 只读边界兜底常量，导致 payload 文件继续过长。
- 处理结论：迁出 `_clean_string_list`、`_zero_behavior_cleanup_allowed`、`_zero_behavior_cleanup_blockers`、`_build_pair_evidence_by_selected_trader`、`_resolve_paired_control_evidence_status` 与 `_build_rl_responsibility_migration_progress_summary` 到 `zservices/preflight/formal_evidence_summary_rl_migration.py`，再把其中 `rl_mainline_io_deletion_feasibility` 只读摘要块继续下沉到 `zservices/preflight/formal_evidence_summary_rl_mainline_io.py`；由 `formal_evidence_summary_service.py` 在 step_c / layers / payload 安装前先安装同一批函数，保留原函数名、调用方式和只读摘要字段语义。
- 影响边界：只读 formal evidence summary / cloud review / rl attribution 摘要层；不改输入数据源、配置、schema、latest/history/manifest、调度入口、模型训练、reward、observation、交易计划、订单或仓位。
- 治理收益：`formal_evidence_summary_payload.py` 继续缩短，RL 职责迁移超长函数簇独立成单独分片，后续排查 `rl_responsibility_migration_progress_summary`、Step C 零行为清理和 paired-control 摘要时更集中。
- 回滚方式：`git restore -- zservices/preflight/formal_evidence_summary_payload.py zservices/preflight/formal_evidence_summary_service.py docs/tech_debt_governance.md`，并删除 `zservices/preflight/formal_evidence_summary_rl_migration.py`、`zservices/preflight/formal_evidence_summary_rl_mainline_io.py`。
- 验证口径：Docker/scheduler 跑 py_compile、ruff 与 `tests/unit/test_formal_evidence_summary_service.py` 定向子集；若失败，不得宣称拆分完成。

### `validation_report_probability_confidence.py` 概率边界 helper 拆分（2026-05-18，北京时间）

- 对象：`zservices/market_env/validation_report_probability_confidence.py`。
- 分类：`readonly_or_zero_behavior`。
- 原用途：通过 `_SOURCE` 注入 MarketEnv validation report 的 probability confidence 函数簇；文件同时承载置信度摘要、概率分布形状、边界样本行和 flatness 小修复候选读法。
- 处理结论：迁出 `_first_probability_columns`、`_probability_boundary_rows_for_frame`、`_build_probability_flatness_confidence_small_repair_candidate` 到 `zservices/market_env/validation_report_probability_boundary_helpers.py`，并由 `validation_report_service.py` 在 probability confidence 安装后安装；保留原函数名、调用方式和只读报告字段语义。
- 影响边界：只读 MarketEnv validation 报告层；不改输入数据源、配置、schema、latest/history/manifest、调度入口、模型训练、reward、observation、交易计划、订单或仓位。
- 治理收益：`validation_report_probability_confidence.py` 从约 4671 行降到 4234 行，概率边界 helper 独立成约 450 行文件，后续排查低波/趋势下行/neutral 概率边界时更集中。
- 回滚方式：`git restore -- zservices/market_env/validation_report_probability_confidence.py zservices/market_env/validation_report_service.py`，并删除 `zservices/market_env/validation_report_probability_boundary_helpers.py`。
- 验证口径：Docker/app 跑 py_compile、定向 ruff 与 MarketEnv validation 相关单测子集；若失败，不得宣称拆分完成。

## 其他治理记录

### 无消费者迁移监控旧入口（2026-05-18，北京时间）

- 对象：`zinfra/monitoring/migration_monitor.py`、`zservices/monitoring/migration_monitor.py`。
- 分类：`readonly_or_zero_behavior`。
- 原用途：历史迁移过程监控与兼容性错误计数抽象。
- 删除原因：仓内未发现生产、测试、文档消费者；`zinfra/monitoring/` 无公开 `__init__.py` 导出，`zservices/monitoring/__init__.py` 为空；当前正式监控仍走 `zservices/monitoring/data_status_checker.py` 与相关调度/数据状态链。
- 替代入口：若未来需要迁移治理证据，继续使用 `tools/diagnostics/compat_surface_inventory.py`、`compat_migration_top10_report.py`、`compat_shim_surface_report.py` 和 `docs/tech_debt_governance.md`；若需要数据状态监控，使用 `zservices/monitoring/data_status_checker.py`。
- 影响边界：不改生产调度、数据源、schema、配置、latest/history/manifest、模型训练、reward、observation、交易计划、订单或仓位；只删除无消费者旧迁移监控实现。
- 回滚方式：`git restore -- zinfra/monitoring/migration_monitor.py zservices/monitoring/migration_monitor.py`。
- 验证命令：Docker/app 跑 py_compile、`no_scripts_imports_gate`、`compat_surface_inventory`，并用 `rg migration_monitor` 确认无孤立引用；若失败，不得宣称删除完成。

### `test_migration_monitor.py` 改为性能指标类型测试名（2026-05-18，北京时间）

- 对象：`tests/core/monitoring/test_migration_monitor.py`。
- 分类：`tests_only_rename`。
- 原用途：实际只测试 `zinfra.web_performance.contracts.i_performance_monitor.MetricType` 枚举值、无效访问和完整性，不测试迁移监控。
- 处理结论：改名为 `tests/core/monitoring/test_performance_monitor_metric_type.py`；保留原测试断言，不删除覆盖。
- 影响边界：不改生产代码、配置、schema、latest/history/manifest、模型训练、交易计划、订单或仓位；只降低测试文件名误导。
- 回滚方式：将文件名改回 `tests/core/monitoring/test_migration_monitor.py`。
- 验证命令：Docker/app 跑该测试文件与 ruff；若失败，不得宣称改名完成。

## 快速命令（容器内执行）

~~~bash
# 输出/刷新债务摘要（stdout）
python tools/checks/track_debt_code.py

# 生成关键词扫描（用于下一轮选题；默认不提交）
python tools/checks/track_debt_code.py --write-keyword-scan-json runtime_data/legacy_keyword_scan_last.json

# 生成 docs 侧的快照文件（建议作为本地产物；不要为了“进度”强行入库）
python tools/checks/track_debt_code.py --write-progress-json docs/legacy_code_progress.json
~~~

## 解读建议（避免“假治理”）

- keyword scan 只是候选集，不等同于“必须删除的文件列表”。
- 推荐清理优先级：dual_entry > silent_fallback > compat_shim > docs_only > unknown。
- 任何删除必须先做证据闭环：引用点扫描 + 最小验证命令 + 明确移除窗口（未闭环则先保持 monitoring-only）。

## `123mimo` 四条轻量治理建议采纳记录（2026-05-01，北京时间）

- 我们想做什么
  - 采纳“入口收敛、治理分级、技术债清理、依赖用途标注”四条方向，但全部落到现有 README / PROJECT_CONTRACTS / 本文件，不新增第二套流程。
- 为什么要做
  - 对炒股赚钱来说，治理的直接价值是减少误读正式证据、误删正式护栏、误接训练/回放/资金主链；不是把流程做得更复杂。
- 做完如何判断有没有用
  - 新 AI 只看 README 顶部入口和 `2.0.1` 就能找到当前事实；低风险治理先按 `apply_path` 分类；兼容层和依赖只在消费者、替代入口、验证命令说清后才处理。

| 建议 | 当前采纳方式 | 推荐动作 | 停止条件 |
| --- | --- | --- | --- |
| 建议 1：简化文档入口 | 不新建 `QUICKSTART.md`；README 顶部快速入口 + `2.0.1` 作为唯一上手入口 | 后续发现 README 顶部入口过期时，只修入口和指向，不扩写阶段流水 | 如果需要写最新数字、一次性实验结果、阶段流水，迁到专题账本或 runtime 读板，不写进上手入口 |
| 建议 2：技术债清理 | 继续使用本文件作为治理 SSOT，每次 1 个对象或小批次 | 从 `runtime_data/compat_surface_inventory_last.json`、keyword scan、人工审计中挑对象，先查生产/测试/文档消费者 | 只凭 legacy/shim/compat/adapter 关键词、无法说明替代入口、或 Docker 验证命令不清楚时，不删除 |
| 建议 3：治理分级 | 复用 `PROJECT_CONTRACTS.md` 的 `apply_path`，不新增快速审批通道 | 每次治理先判定 `readonly_or_zero_behavior / bounded_responsibility_transfer / capital_behavior_change` | 若会改变订单、仓位、正式裁决、模型产物或 latest/history/manifest，停止轻量治理，转完整模型/资金治理 |
| 建议 4：依赖治理 | 先标注用途，不先删包 | 对疑似重依赖只做“正式训练 / 研究 / 开发 / 历史兼容 / 未确认”分类；确认无消费者后再提删除 | 若依赖服务 RL/LGBM/回放/正式读板，或无法确认间接 import，不进入删除 |

- 最小执行模板
  - 对象：写清文件、依赖包或文档入口。
  - 分类：写清 `apply_path` 或依赖用途。
  - 证据：至少包含生产引用、测试引用、文档引用、替代入口。
  - 验证：给出最小 Docker 命令；纯文档入口调整可用 `git diff --check` + 文本命中核对。
  - 结论：只能是 `delete_ready / freeze_keep / candidate_observing / docs_only_update` 之一。

### `PROJECT_CONTRACTS.md` 第一批瘦身与 compat 候选复核（2026-05-01，北京时间）

- 我们想做什么
  - 先清理 `PROJECT_CONTRACTS.md` 中已被归档文档承接的历史流水，同时按新模板复核 1 个 compat 候选，不扩大到代码删除。
- 为什么要做
  - 对炒股赚钱来说，项目契约应该回答“今天规则是什么”，不应让新 AI 在历史 AutoGen 流水里误以为旧 warm-start / champions 仍是正式训练证据。
- 做完如何判断有没有用
  - `PROJECT_CONTRACTS.md` 只保留 AutoGen 已退出正式主链的结论和归档入口；历史运行期文件细节转看 `docs/archive/AUTOGEN_CACHE_RETIREMENT_ARCHIVE.md`；`BaseEnvTrader` 仍按冻结保留处理。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::14.2 历史 AutoGen champions/evidence lane` | `docs_only_update` | README 与 `docs/archive/AUTOGEN_CACHE_RETIREMENT_ARCHIVE.md` 已有历史退役入口；本文件内容边界要求只保留稳定规则和入口 | 压缩为当前结论 + 归档指针，不保留历史运行期流水 | 后续继续按小批次找“已有归档承接 + 对当前新 AI 无执行价值”的段落 |
| `strategies/ai_traders/ai_base_trader.py::BaseEnvTrader` | `freeze_keep` | 仍有 `strategies.__init__` 公开导出、契约测试、runtime 边界测试、README 与 PROJECT_CONTRACTS 边界引用 | 不删除、不编码；保持历史兼容基类 / 边界护栏 | 若未来要删除，先迁移公开导出和测试，再补 Docker 边界验证 |

### `PROJECT_CONTRACTS.md` 第二批瘦身：held_action 动态研究结果压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 `held_action_score` 段落里“当前最新 artifact / 某次 research 数字 / 阶段性修法细节”这类动态流水，只保留稳定入口、边界和验证命令。
- 为什么要做
  - 对炒股赚钱来说，新 AI 需要知道 held shadow 不能直接变成正式卖出主脑；但不需要在长期契约里记住某次 research 的样本数，否则容易把旧窗口数字当当前放权证据。
- 做完如何判断有没有用
  - `PROJECT_CONTRACTS.md` 仍能说明入口、禁止事项和 Docker 验证；最新 artifact、readiness、research compare 结果改由 `RL_MAINLINE_GUIDE.md`、runtime 读板和 research 输出承接。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::held_action_score 当前代码已落地的最小实现` | `docs_only_update` | README、`RL_MAINLINE_GUIDE.md` 和 runtime 读板已有 held_action 动态状态入口；本文件内容边界禁止固化运行时 latest 数字和单次结果 | 保留工具/服务入口、research-only 边界和 Docker 命令；删除具体 artifact 文件名与单次 research 数字 | 继续只处理动态流水，不碰 held_action 正式边界和 H2/H3 禁止事项 |

### `PROJECT_CONTRACTS.md` 第三批瘦身：重复命令样例压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 `PROJECT_CONTRACTS.md` 中重复出现的页面认知层长 pytest 命令，把完整命令交给 README 的固定交接清单维护。
- 为什么要做
  - 对炒股赚钱来说，契约文档需要保留“测试不得覆盖正式 latest、页面读板不能变第二套评估器”的硬规则；长命令重复出现会增加维护成本，一处改漏会让新 AI 跑错验证口径。
- 做完如何判断有没有用
  - `PROJECT_CONTRACTS.md` 仍保留适用范围、测试隔离红线和全量质量闸门说明；完整命令只从 README `2.0.1` 读取。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::页面认知层推荐样例` | `docs_only_update` | README `2.0.1` 已维护同一组页面认知层测试命令；本文件已有测试隔离强约束 | 压缩为 README 指针，保留适用范围和不得覆盖正式 latest 的规则 | 后续继续找“长命令重复 + README/howto 已承接”的段落 |

### `PROJECT_CONTRACTS.md` 第四批瘦身：RL bootstrap / shadow reset 动态读法压缩（2026-05-01，北京时间）

- 我们想做什么
  - 把 `PROJECT_CONTRACTS.md` 中 RL bootstrap incumbent 与训练模式的动态读法压缩成稳定规则 + RL 训练治理母文档指针。
- 为什么要做
  - 对炒股赚钱来说，契约文档必须保留“旧 bootstrap registry 不得参与正式续训、shadow reset 只能低频观察”的规则；但具体怎么判读 `scratch / self_bootstrap_continue / shadow_reset_candidate` 已有专门 howto 承接，不应在契约里重复扩写。
- 做完如何判断有没有用
  - 新 AI 仍能在契约里看到正式续训来源和禁止事项；需要详细诊断时转读 `docs/architecture/RL_TRAINING_GOVERNANCE.md`。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::bootstrap incumbent / training_budget_effective` | `docs_only_update` | README 和 `docs/architecture/RL_TRAINING_GOVERNANCE.md` 已承接 shadow reset 与 self-bootstrap 详细读法 | 压缩“当前状态/本轮到底是”表述，保留旧 registry 不参与正式续训与训练模式字段要求 | 后续继续找已有治理母文档承接的动态解释段，避免重复维护 |

### `PROJECT_CONTRACTS.md` 第五批瘦身：回滚命令与结果样例压缩（2026-05-01，北京时间）

- 我们想做什么
  - 把 `PROJECT_CONTRACTS.md` 中一次性“本轮回滚命令”与偏样例化的 `results / posteriors` 描述压成稳定字段族和 howto 指针。
- 为什么要做
  - 对炒股赚钱来说，契约要保留“什么字段必须有、什么证据不能污染正式 enforce”；具体备份命令和某种写法样例应由 howto 或工具说明维护，避免长期契约变成操作流水。
- 做完如何判断有没有用
  - `PROJECT_CONTRACTS.md` 仍保留 TradingPolicy tuning、Score→Return calibration、PositionSizing posterior 的结果字段族；回滚命令转读 `docs/howto/project_backup_key_models.md`。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::position_sizing 回滚策略` | `docs_only_update` | `docs/howto/project_backup_key_models.md` 已承接 `tools/create_backup_v2.py` 用法 | 压缩为人工授权小范围放权可复用备份，复杂 rollback drill 只在无人值守/SLA 场景需要 | 后续不在契约里固化一次性命令参数 |
| `PROJECT_CONTRACTS.md::results/posteriors 输出样例` | `docs_only_update` | 字段语义仍是正式契约，但原表述偏样例化 | 压缩为字段族，保留 `expected_net_return / uncertainty / n_samples / edge / p_win` 等关键字段 | 后续继续压缩“样例解释”，不删除字段语义 |

### `PROJECT_CONTRACTS.md` 第六批瘦身：阶段事实与实现流水压缩（2026-05-01，北京时间）

- 我们想做什么
  - 连续压缩几处“本轮已收口事实 / 当前默认数字 / Current implementation”式段落，让长期契约只保留规则、入口和禁止恢复旧口径。
- 为什么要做
  - 对炒股赚钱来说，新 AI 需要知道哪些入口是正式、哪些旧口径不得恢复；不需要在长期契约里记住某次收口时列出的所有旧类型、旧配额数字或实现下沉流水。
- 做完如何判断有没有用
  - `PROJECT_CONTRACTS.md` 仍保留 share types 顶层扩张纪律、选股配额语义、策略监控只读边界和交易计划 canonical 入口；阶段流水压缩为稳定规则。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::share/types 本轮已收口事实` | `docs_only_update` | 当前段落列举历史 contract 类型，规则价值是“不得重新扩张顶层入口” | 压缩为顶层只暴露正式常用类型，历史 contract 不得回流 | 后续不在契约里维护旧类型清单，除非它是禁止恢复入口 |
| `PROJECT_CONTRACTS.md::选股配额当前默认数字` | `docs_only_update` | 配额数字应以运行配置/正式读板为准；契约价值是 `top_k` 语义和禁止恢复旧 explorer 超宽口径 | 压缩为运行配置为准 + 禁止恢复旧超宽探索口径 | 若需改默认数字，改配置/读板和对应测试，不在长期契约固化过期快照 |
| `PROJECT_CONTRACTS.md::Strategy monitoring facts / TeamDecisionCoordinator implementation` | `docs_only_update` | 原段含英文目标与实现位置流水；稳定价值是 UI-only、SSOT-only、canonical 入口不变 | 压缩为中文稳定口径和入口规则 | 继续压缩 implementation 流水，不改 canonical 入口 |

### `PROJECT_CONTRACTS.md` 第七批瘦身：历史版本与研究入口旧口径压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 `index_core_v2/v3/v4`、历史 observation 版本、D2 tuning 人工研究入口、warm_start 字段这类旧口径段落。
- 为什么要做
  - 对炒股赚钱来说，长期契约需要防止旧版本和旧研究入口被恢复为正式主链；具体旧版本细节已经由 README、`MODEL_VERSION_REGISTRY.md` 和 archive 承接，不应在主契约里重复维护。
- 做完如何判断有没有用
  - 新 AI 仍能看到“历史版本只用于复盘、D2 tuning 只是人工研究、warm_start 不再读取 AutoGen”的强规则；细节追溯转到 registry/archive。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::index_core_v2/v3/v4 当前口径` | `docs_only_update` | README、`MODEL_VERSION_REGISTRY.md`、MARKET_SECTOR_ENV archive 已承接 profile 细节 | 压缩为历史复盘入口，正式 active 以 registry/pointer 为准 | 后续不在主契约重复旧 profile 细节 |
| `PROJECT_CONTRACTS.md::d1_observation_v3/v6/v7 历史说明` | `docs_only_update` | `MODEL_VERSION_REGISTRY.md`、RL_MARKET_ENV_PROBE_ARCHIVE、FUNDAMENTAL_BOUNDARY_ARCHIVE 已承接版本来路 | 压缩为历史兼容/历史实验语义，不得恢复默认正式 | 仅保留禁止恢复旧默认的稳定规则 |
| `PROJECT_CONTRACTS.md::D2 tuning 人工研究入口` | `docs_only_update` | README/howto 已说明正式训练主路和研究入口边界 | 压缩为人工研究入口，不自动触发、不属于 scheduler 默认任务 | 后续发现旧夜跑脚本细节，迁 archive 或删除 |
| `PROJECT_CONTRACTS.md::warm_start 字段` | `docs_only_update` | README 与 AutoGen archive 已承接退役边界 | 压缩为字段只留痕未启用，不读取 AutoGen、不生成 warm-start 数据集 | 后续不在主契约列具体 disabled 字段值，除非消费者要求 |

### `PROJECT_CONTRACTS.md` 第八批瘦身：基本面与 MoE 退役流水压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩基本面旧分析链路和 MoE 旧运行入口的逐文件退役流水，只保留“当前不得恢复为正式主链”的稳定规则与归档指针。
- 为什么要做
  - 对炒股赚钱来说，新 AI 必须清楚当前正式选股 / RL / 交易计划不再从旧 FundamentalAnalyzer 或 MoE 路径取主决策；但不需要在主契约里逐项背诵已删除文件清单，否则容易把历史路径误当可恢复入口。
- 做完如何判断有没有用
  - `PROJECT_CONTRACTS.md` 仍能回答哪些旧入口禁止恢复、恢复前要补 README/契约/Docker；历史细节转到 archive / registry，主契约行数下降且不改代码行为。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::基本面旧分析链路` | `docs_only_update` | README 与 `docs/architecture/FUNDAMENTAL_BOUNDARY_ARCHIVE.md` 已承接退役背景；当前契约价值是禁止旧 analyzer 回到正式前置门 | 压缩为 tombstone/noop、不得 import/instantiate、显式输入、不得注册现役角色 | 后续不在主契约维护 FundamentalAnalyzer 逐文件历史，除非恢复正式主链 |
| `PROJECT_CONTRACTS.md::MoE 旧运行入口` | `docs_only_update` | `MODEL_VERSION_REGISTRY.md`、README 与测试 fixture 已承接 MoE 历史边界；当前契约价值是禁止恢复 `strategies.moe`、config/scheduler/StockSelector 开关 | 压缩为 MoE 已退出正式代码面，StockSelector 正式只认规则/监督/LGBMRanker | 若未来恢复 MoE，必须先补 README/契约/Docker，不得从历史路径静默接回 |

### `PROJECT_CONTRACTS.md` 第九批瘦身：历史迁移入口与 MoE 门禁旧口径压缩（2026-05-01，北京时间）

- 我们想做什么
  - 把主门禁段落里的 MoE 旧 compare / 旧枚举 / 旧调度条目，以及信号生成、交易计划生成的历史 shim commit 细节压缩成稳定禁令。
- 为什么要做
  - 对炒股赚钱来说，契约需要防止旧 MoE 门禁、旧信号脚本、旧交易计划脚本回到正式主链；具体当年在哪个提交清零，对新 AI 判断当前入口没有直接收益。
- 做完如何判断有没有用
  - 新 AI 仍能明确 canonical 入口和不得恢复的旧入口；主契约少维护旧 hash / 旧枚举流水，不改变任何代码或验证命令。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::主门禁 MoE 旧口径` | `docs_only_update` | 第八批已在 RL 训练闭环压缩 MoE 正式退出规则；此处只需保留晋级门禁不得恢复 | 合并 weekly compare、training/canary、MoESelector 为同一条历史退役规则 | 若恢复 MoE，统一走 README/契约/Docker，不在多个段落分别开口 |
| `PROJECT_CONTRACTS.md::Signals / Trading Plan 历史 shim` | `docs_only_update` | canonical 入口仍在同段；commit hash 对当前入口判断无必要 | 保留旧路径已退役删除与不得恢复第二入口 | 后续类似 hash-only 历史流水可继续压缩，但不得删 canonical 和输出契约 |

### `stock_selection_moe_weekly_compare_last.json` 只读归档复核（2026-05-03，北京时间）

- 我们想做什么
  - 复核 `runtime_data/stock_selection_moe_weekly_compare_last.json` 是否仍被 UI / docs / tools 当作当前选股证据。
- 为什么要做
  - 对炒股赚钱来说，旧 MoE weekly compare 如果被误当成当前证据，会把历史研究窗口误读成正式 LGBM 主线表现，进而误导 selector 修题、晋级或回放判断。
- 做完如何判断有没有用
  - 当前正式读法仍只认 `stock_selector_registry__global.json`、`stock_selection_history`、`stock_selection_quality*` / ICIR 证据；旧 MoE weekly compare 只作历史归档，不作为 current 读板、门禁或晋级证据。

- 只读证据
  - runtime latest：`generated_at=2026-03-27T02:49:54.862956`、`trace_id=p0_compare_24m`、`selection_source=history`、`mode_policy.moe_shadow.status=excluded_from_comparison`。
  - runtime 自身说明：该口径“用于对比选股质量趋势，不会自动纳入生产”。
  - 文档消费者：`docs/howto/evaluation_entrypoints.md` 已明确 `runtime_data/stock_selection_moe_weekly_compare*.json` 只作只读归档，不再作为正式入口、门禁或晋级证据。
  - 测试消费者：`tests/tools/test_replay_weekly_stock_selection_history.py` 与 `tests/unit/zservices/test_team_gate_long_window_compare_service.py` 保护当前 replay / Team Gate 长窗链路不再导入退役 `stock_selection_moe_weekly_compare_service`。
  - 未发现当前 UI / scheduler / 正式工具读取 `runtime_data/stock_selection_moe_weekly_compare_last.json`。

- 当前结构 → 目标结构
  - 当前结构：历史 runtime 文件仍保留，正式文档已把它归档；当前正式 selector 证据改看 LGBM registry、stock selection history、ICIR / quality rollup。
  - 目标结构：保留历史文件用于追溯，但不得重新接回 current UI、晋级门禁、scheduler 或 compare 主链。
  - 迁移动线：本轮只补治理记录；不删除 runtime 历史产物，不改 UI，不改 selector / LGBM / ICIR 代码。

- 影响面结论
  - 数据源：`runtime_data/stock_selection_moe_weekly_compare_last.json` 与 history 目录。
  - 消费者：当前仅作为历史归档和测试边界说明；正式消费者未发现。
  - 确认不受影响：正式选股、交易计划、offline_eval、promotion_evidence、profit_path_diagnostics、signals、orders、target_position、seat_action_mode、reward、observation、action、label、target 均不受影响。

- 建议动作
  - 结论：保留 + 历史归档 + 继续观察。
  - 不建议删除 runtime 历史文件；删除会降低历史证据可追溯性，收益不如风险。
  - 停止条件：若未来发现 UI / scheduler / current docs 再读取该文件作为当前证据，必须先改读法或入口文案，禁止直接把旧 compare 接回正式主链。

### `PROJECT_CONTRACTS.md` 第十批瘦身：RL 训练调度历史 shim 压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 RL 训练调度段落中“migration shim 已清零删除 + 具体提交号”的历史流水。
- 为什么要做
  - 对炒股赚钱来说，当前训练计划唯一来源和恢复旧导入面的限制才是新 AI 需要执行的规则；旧 shim 清零提交号不帮助判断模型训练是否走对入口。
- 做完如何判断有没有用
  - 主契约仍保留 `config/training_schedule.json` 唯一计划来源，以及旧 shim 若恢复只能纯委托的限制；删除 hash 级历史细节，不改变训练入口。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::RL training scheduler migration shim` | `docs_only_update` | 同段仍保留训练计划唯一来源与 manifest 透传规则 | 压缩为旧 shim 已退役删除 + 恢复只能纯委托 | 后续类似“已清零删除 + hash”历史流水可继续压缩；不动 active 训练计划字段 |

### `PROJECT_CONTRACTS.md` 第十一批瘦身：旧脚本与旧训练壳退役表述压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 Team Gate 旧脚本、历史 UI 指标工具、RL adapter、随机演化训练壳的逐文件退役表述。
- 为什么要做
  - 对炒股赚钱来说，主契约要防止旧脚本/旧 adapter/旧训练壳回到正式门禁、发布结论或 RL 主线；具体哪个文件“当前已物理删除”不是新 AI 判断当前入口的必要信息。
- 做完如何判断有没有用
  - 新 AI 仍能看到当前 canonical 入口和禁止恢复旧入口；主契约少维护历史删除状态，不改变代码或调度。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::Team Gate 旧脚本` | `docs_only_update` | 同段已写明正式长窗入口是 `TEAM_GATE_LONG_WINDOW_COMPARE + team_gate_long_window_compare` | 合并为历史脚本不得恢复第二入口 | 不压缩正式模式参数和门禁语义 |
| `PROJECT_CONTRACTS.md::历史 UI 指标工具` | `docs_only_update` | 同段已写明正式业务评估字段口径 | 压缩为历史 UI 指标工具不参与发布级结论 | 不删除正式 offline_eval 指标字段 |
| `PROJECT_CONTRACTS.md::RL adapter / EvolutionManager 旧壳` | `docs_only_update` | RL 正式入口仍是 trader runtime 与 `rl_training_runtime.py` | 压缩为旧壳退出正式代码面，禁止恢复为训练或策略主脑入口 | 不动 RL serving 字段、runtime 入口和 manifest 契约 |

### `PROJECT_CONTRACTS.md` 第十二批瘦身：H3 plan cache diff 运行期样本压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 H3 真实 plan cache diff 段落中的具体样本日期、扫描计数和单次结果流水。
- 为什么要做
  - 对炒股赚钱来说，主契约必须保留“diff 不写正式产物、保护订单/仓位/target/action_hint、不代表 formal apply”的边界；某次样本日期和计数属于运行期证据，不应长期占用项目契约。
- 做完如何判断有没有用
  - 新 AI 仍能知道 H3 diff 的通过条件、禁止解释和未关闭事项；具体样本结果回看 runtime / H3 readiness / fix 文档，不在主契约固化。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::H3 真实 plan cache diff 固定读法` | `docs_only_update` | 同段已保留函数职责、只读/不写产物、保护字段与非 formal apply 语义 | 删除具体样本日期和单次结果；保留差异不越界的验收边界 | 不压缩 H3 正式 apply 禁止项、消费者范围和订单/仓位保护字段 |
| `PROJECT_CONTRACTS.md::H3 多真实 plan cache diff 扫描固定读法` | `docs_only_update` | 当前契约价值是最小样本数、扫描只读和未关闭项 | 删除具体扫描日期、计数、动作和 blockers 流水 | 若后续要查当次扫描证据，看 runtime/H3 readiness，不写进长期契约 |

### `PROJECT_CONTRACTS.md` 第十三批瘦身：RL 职责迁移总览状态清单压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 RL 职责迁移总览里完整状态键、验收值和流程读法的字段清单式流水。
- 为什么要做
  - 对炒股赚钱来说，新 AI 需要知道这张总览只读、不新增流程、不放权真钱、不允许删 RL 主线字段；不需要在主契约里背完整状态枚举值。
- 做完如何判断有没有用
  - `PROJECT_CONTRACTS.md` 仍保留职责迁移总览的入口、禁止解释、停止扩表和不放权边界；具体状态值以 runtime/readboard 当前输出为准。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::current_rl_migration_state_by_category` | `docs_only_update` | 同段已说明总览只服务状态判断，不新增读板/流程 | 压缩完整分类字段清单，保留 H3 不等于正式接线 | 不压缩订单/仓位/RL 主线禁止项 |
| `PROJECT_CONTRACTS.md::final_acceptance_readout / process_simplification_review` | `docs_only_update` | 稳定价值是停止扩表、不新增流程、不放权真钱 | 压缩具体状态值清单，保留“可归档但未放权”口径 | 具体状态值交给 runtime/readboard 输出 |
| `PROJECT_CONTRACTS.md::readonly_acceptance_sources` | `docs_only_update` | 稳定价值是只读验收来源不得变成审批或放权按钮 | 压缩具体来源枚举和值枚举 | 若要新增验收来源，先说明是否新增流程 |

### `PROJECT_CONTRACTS.md` 第十四批瘦身：H3 owner handoff 与 RL 剩余缺口读法压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 H3 owner handoff 正式证据摘要和 RL 剩余缺口读法中的具体状态字段和值清单。
- 为什么要做
  - 对炒股赚钱来说，关键是不能把 H3 已接 owner 误读成真钱行为放权，也不能把部分减负误读成 RL 主线整体减负完成；具体 runtime 字段和值可由读板输出承接。
- 做完如何判断有没有用
  - 主契约仍保留 no-behavior-delta、保护字段不变、RL reward/observation/action_space/training_label 不可删改、RL 主线减负未完成这些强边界。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::H3 owner handoff 正式证据摘要读法` | `docs_only_update` | 正式读板仍是 `formal_evidence_summary` 与 `responsibility_layers_completion_overview` | 压缩具体字段值，保留 H3 已接 owner 但无行为差异 | 不压缩保护字段清单 |
| `PROJECT_CONTRACTS.md::remaining_rl_burden_gap_summary` | `docs_only_update` | 稳定价值是区分已接职责、保留字段和未来候选 | 压缩字段族枚举，保留不得宣称 RL 主线整体减负完成 | 具体字段族和值以 runtime/readboard 为准 |

### `PROJECT_CONTRACTS.md` 第十五批瘦身：H3 手动恢复与可归因新伤害状态值压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 H3 手动备份/恢复、可归因新伤害读法中的长状态值和运行期保护字段计数。
- 为什么要做
  - 对炒股赚钱来说，关键是“手工恢复负责、不代表自动回滚或正式 apply”“no-change 范围内没有 H3 可归因新伤害、不是赚钱证明”；长状态值会增加主契约阅读负担。
- 做完如何判断有没有用
  - 新 AI 仍能看到 H3 不允许覆盖 latest/history/manifest、不允许扩大字段变化、不要求每次职责迁移更赚钱。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::H3 手动备份/恢复固定读法` | `docs_only_update` | 同段仍保留恢复责任和禁止解释 | 压缩具体 status 值，保留非自动回滚/非 formal apply | 若未来无人值守切换，另立恢复契约 |
| `PROJECT_CONTRACTS.md::H3 可归因新伤害固定读法` | `docs_only_update` | 稳定价值是 no-change 范围和非赚钱证明 | 压缩保护字段计数，保留不得扩大变化范围 | 不压缩保护字段名称 |

### `PROJECT_CONTRACTS.md` 第十六批瘦身：H3 职责承接准入与缺口状态压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 H3 最小职责承接卡缺口审计、职责承接准入、formal apply 前最小缺口、缺口关闭来源中的状态值和字段清单。
- 为什么要做
  - 对炒股赚钱来说，关键是材料齐不等于真钱行为可改、formal apply 仍冻结、Money Gate 只 advisory、订单/仓位保护不变；长状态值不应占用长期契约。
- 做完如何判断有没有用
  - 新 AI 仍能知道 H3 apply 前必须完成隔离 compare、人工资金签出、订单/仓位/target/action_hint 范围签出和恢复确认；也能知道关闭来源不得变成新读板或自动赚钱硬门。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::H3 minimal responsibility handoff gap audit` | `docs_only_update` | 稳定价值是材料齐不等于真钱行为可改 | 压缩状态字段清单，保留不得新增 latest/history 和 Money Gate advisory 边界 | 不压缩 H3 最小字段清单定义 |
| `PROJECT_CONTRACTS.md::H3 responsibility handoff admission / precheck` | `docs_only_update` | 稳定价值是可评审但未 formal apply | 压缩 checklist 状态值，保留正式 apply 前必须完成项 | 若未来正式 apply，另走资金行为治理 |

### `PROJECT_CONTRACTS.md` 第十七批瘦身：H3 隔离对比与字段签出状态压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 H3 隔离对比、人工资金行为签出、订单/仓位字段范围签出的长状态值和重复否定解释。
- 为什么要做
  - 对炒股赚钱来说，关键是小批量 diff 不等于 long compare 或 formal apply，人工签出不授权订单/仓位/target/action_hint 变化，字段变化未来必须另立契约。
- 做完如何判断有没有用
  - 主契约仍保留 H3 的 protected field 边界、RL feedback 禁止和 latest/history/manifest 不新增要求；删除状态值流水后更容易判断是否能继续推进。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::H3 isolation compare scope review` | `docs_only_update` | 稳定价值是小批量 diff 只证明差异不越界 | 压缩 status 值，保留非 long compare / 非 formal apply | 若未来需要长 compare，另列资金行为治理 |
| `PROJECT_CONTRACTS.md::manual capital signout / order position scope signout` | `docs_only_update` | 稳定价值是人工签出范围与保护字段不变 | 压缩重复否定解释，保留未来改字段需新契约 | 不压缩保护字段名称 |

### `PROJECT_CONTRACTS.md` 第十八批瘦身：RL serving 输入与 held 输出边界状态压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 serving 默认输入瘦身、RL 保留输出、held 主动作 I/O、held 消费者审计中的 status 值和消费者枚举流水。
- 为什么要做
  - 对炒股赚钱来说，关键是已审计不等于改 serving、H3 接 owner 不等于停产字段、字段仍被消费者读取、变化前必须补 fixture 和资金行为签出；具体 status 值和消费者长清单交给 runtime/读板承接。
- 做完如何判断有没有用
  - 新 AI 仍能知道 `target_position / action_hint / seat_action_mode / held_keep/reduce/exit/add` 不得现在删除、停产或改名，且 RL reward/observation/action_space/training_label 不在当前候选中。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::serving_default_inputs_review` | `docs_only_update` | 稳定价值是输入瘦身审计不授权 serving 默认变更 | 压缩 status 值，保留白名单与禁止回灌 | 不压缩 reward/observation/action_space/training_label 禁止项 |
| `PROJECT_CONTRACTS.md::retained RL output / held I/O boundary` | `docs_only_update` | 稳定价值是字段保留、H3 no-change、未来变化需签出 | 压缩消费者枚举和状态值，保留保护字段名称 | 若未来删字段，先做消费者审计和资金行为签出 |

### `PROJECT_CONTRACTS.md` 第十九批瘦身：H3 后续行为差异条件压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 H3 后续 held 行为差异条件中的长 status 值和 no-change 阶段说明。
- 为什么要做
  - 对炒股赚钱来说，长期契约只需要保留未来若让 H3 改 held 动作，必须重新签出字段、消费者、回滚和禁止回灌 RL；不需要保留阶段性 status 值。
- 做完如何判断有没有用
  - 新 AI 仍能知道 H3 未来行为差异的硬停止条件：无边界资金放权、缺 owner/scope、缺消费者契约、行为越界、无法恢复或出现 H3 可归因明确新伤害。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::H3 future handoff readiness policy` | `docs_only_update` | 稳定价值是未来行为差异签出条件 | 压缩 status 值，保留停止条件 | 不压缩硬停止条件 |

### `PROJECT_CONTRACTS.md` 第二十批瘦身：共享接口与 held shadow 成熟度流水压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 `share/interfaces` 退役对象的物理删除细节，以及 held shadow “当前成熟度”的阶段流水。
- 为什么要做
  - 对炒股赚钱来说，新 AI 需要知道哪些接口不得回流、4 个 trader 不能拆成两套训练/回退轨道；不需要记住某个文件当时怎么物理删除、某一版 shadow 当时成熟到哪一步。
- 做完如何判断有没有用
  - `PROJECT_CONTRACTS.md` 仍保留 `IUnifiedServiceRegistry` 当前正式注册表入口、held shadow 样本不足回退字段和禁止分叉训练轨道；删除的是历史实现细节。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::share/interfaces retired exports` | `docs_only_update` | 稳定价值是顶层接口不得回流和当前正式注册表入口 | 压缩物理删除细节，保留禁止回流与正式入口 | 不压缩仍有消费者的接口清单 |
| `PROJECT_CONTRACTS.md::held_action_shadow maturity` | `docs_only_update` | 稳定价值是 4 trader 共用训练/manifest/读板/回退协议 | 压缩阶段成熟度流水，保留样本不足回退字段 | 不压缩训练 artifact 字段和正式禁用边界 |

### `PROJECT_CONTRACTS.md` 第二十一批瘦身：H3 工作项完成状态压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 H3 independent override 工作项中的历史完成状态值，把长期契约改成固定读板入口和稳定读法。
- 为什么要做
  - 对炒股赚钱来说，H3 的关键不是记住某个 status 字符串，而是知道研究卡、shadow、禁止回灌和职责 checklist 齐了也不代表真钱 held 主裁决放权。
- 做完如何判断有没有用
  - 新 AI 仍能按固定读板判断 H3 当前只完成研究/职责承接闭环，且 `formal_apply_allowed=false` 等硬禁线保持不变。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::held_action_h3_stage_completion` | `docs_only_update` | 稳定价值是固定读板和 H3 不放权边界 | 压缩历史 status 值，保留固定读板和硬禁线 | 不压缩 H3 fixed outputs/history/CLI/consumer |

### `PROJECT_CONTRACTS.md` 第二十二批瘦身：第 2 层完成卡状态值压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 `responsibility_layer_2_completion` 的固定状态字符串，保留第 2 层完成范围和 H3 冻结边界。
- 为什么要做
  - 对炒股赚钱来说，第 2 层完成卡服务于判断非 RL 层是否已接住一块解释/同方向辅助职责；状态字符串本身不是交易逻辑，也不是 H3 放权凭证。
- 做完如何判断有没有用
  - 新 AI 仍能判断 style_fit、held shadow、formal_candidate、H2 读板齐备时第 2 层当前阶段完成；未来 H3 打开仍必须另走 `capital_behavior_change`。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::responsibility_layer_2_completion` | `docs_only_update` | 稳定价值是完成范围、读板入口和 H3 冻结 | 压缩具体 status 值，保留完成读法 | 不压缩 H2 soft gate、订单/仓位禁线 |

### `PROJECT_CONTRACTS.md` 第二十三批瘦身：五层完成卡状态值压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩第 1/3/4/5 层完成卡和第 1 层能力交接卡中的长状态值。
- 为什么要做
  - 对炒股赚钱来说，长期契约要告诉新 AI 每层接住了什么职责、哪些真钱行为仍不能动；不需要把 runtime status 字符串固化在契约正文里。
- 做完如何判断有没有用
  - 五层读板入口、`apply_path=bounded_responsibility_transfer`、正式模型/仓位/Team Gate/RL 主线禁线仍保留；被压缩的是状态值流水。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::responsibility_layer_{1,3,4,5}_completion` | `docs_only_update` | 稳定价值是每层职责和禁线 | 压缩 status 值，保留固定读法 | 不压缩字段禁改和真钱门禁 |
| `PROJECT_CONTRACTS.md::responsibility_layer_1_capability_handoff` | `docs_only_update` | 稳定价值是 selector 修题只读交接 | 压缩 status 值，保留不得放行 registry/真钱 | 不压缩 selector adopt 材料性规则 |

### `PROJECT_CONTRACTS.md` 第二十四批瘦身：五层总览收口状态压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩五层职责迁移总览中的当前阶段完成状态、收口状态、承接式减负状态和 RL I/O 复核状态。
- 为什么要做
  - 对炒股赚钱来说，稳定价值是“先有人接班，再让 RL 少干活；真钱和 RL 主线删改仍未放权”，不是一串状态字段名。
- 做完如何判断有没有用
  - 总览仍要求五层边界卡齐备、正式资金行为未放权、RL 主线删改未放权、字段保留不等于职责没迁走、职责迁走不等于字段可删。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::responsibility_layers_completion_overview` | `docs_only_update` | 稳定价值是总览读法和未放权边界 | 压缩状态字段串，保留收口规则 | 不压缩 Step C 三字段硬禁线 |

### `PROJECT_CONTRACTS.md` 第二十五批瘦身：target_position 语义状态压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 `target_position` 语义契约中的状态字段名，保留人能读懂的稳定语义。
- 为什么要做
  - 对炒股赚钱来说，关键是别把 `target_position` 误读成 RL 最终资金裁决，也别把 `local_intended_target_position_before_position_sizing` 和旧历史字段混为一谈。
- 做完如何判断有没有用
  - 文档仍明确未来改名、删除或拆分前必须先完成消费者审计；删除的只是长字段状态值。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::target_position_semantic_contract` | `docs_only_update` | 稳定价值是兼容 signal 与 RL 原始意图区分 | 压缩状态字段名，保留消费者审计要求 | 不压缩订单/仓位禁改项 |

### `PROJECT_CONTRACTS.md` 第二十六批瘦身：Step D 材料化流程压缩（2026-05-01，北京时间）

- 我们想做什么
  - 把 Step D 中 release review、formal gate design、signout gap、promotion release、consumer wiring、rollback、AI development preparation 等长材料说明收敛为同一证据包和四步执行纪律。
- 为什么要做
  - 对炒股赚钱来说，Step D 的价值是证明候选强弱分供货方不会带坏主链，并且在没有正式签出前不上真钱；继续扩写多张材料、多个门禁和多个开关会拖慢开发且容易误读。
- 做完如何判断有没有用
  - 文档仍保留 `rl_step_d_candidate_lane_evidence_last.json`、`formal_behavior_apply_allowed=false`、禁止改订单/仓位/RL 训练语义、profitability soft advisory、无新增正式开关、Docker 只作 AI 自检等关键边界。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::Step D review materials` | `docs_only_update` | 稳定价值是同一证据包和只读准备边界 | 压缩多材料、多门禁、多表说明 | 不压缩正式行为禁止项 |
| `PROJECT_CONTRACTS.md::effective_scores_rank_based minimal cut` | `docs_only_update` | 稳定价值是直接候选分转换函数优先 | 保留最小开发切口，删除材料化冗余 | 不新增正式接线开关 |

### `PROJECT_CONTRACTS.md` 第二十七批瘦身：ranked_symbols 只读阻断卡压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 `ranked_symbols_blocking_review` 下只读收口、顺序完整性、证据完整性、安全契约和 forbidden actions 的重复说明。
- 为什么要做
  - 对炒股赚钱来说，关键是候选顺序字段不能删、不能迁移、不能改真钱行为；不需要把同一个“只读证据齐也不放权”的结论拆成多张小卡。
- 做完如何判断有没有用
  - 文档仍保留 `ranked_symbols` 不可删除、不可有界迁移、不可改正式行为，以及候选池、投影、订单/仓位/RL 训练语义的停止条件。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::ranked_symbols_blocking_review` | `docs_only_update` | 稳定价值是只读阻断和停止条件 | 合并重复小卡，保留禁止项 | 不压缩候选顺序来源 |

### `PROJECT_CONTRACTS.md` 第二十八批瘦身：板块 observation 成熟度流水压缩（2026-05-01，北京时间）

- 我们想做什么
  - 压缩 D1 observation 中板块特征成熟度分层的逐字段流水。
- 为什么要做
  - 对炒股赚钱来说，关键是这些板块资金流字段哪些不能当成熟因子、哪些只能当结构事实；不需要保留每个字段的历史窗口细节。
- 做完如何判断有没有用
  - 文档仍明确 `industry_net_amount_rate / concept_net_amount_rate / industry_moneyflow_strength / concept_moneyflow_strength` 不得宣称成熟，依赖 `ths_member` 历史映射的字段必须受 claim boundary 约束。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::sector observation maturity` | `docs_only_update` | 稳定价值是哪些板块字段不得当成熟因子 | 压缩逐字段历史流水 | 不压缩 observation freeze 规则 |

### `PROJECT_CONTRACTS.md` 第二十九批瘦身：held_action_score 落地入口清单压缩（2026-05-01，北京时间）

- 我们想做什么
  - 将 held_action_score 已落地最小实现的多行路径清单压缩为稳定入口摘要。
- 为什么要做
  - 对炒股赚钱来说，新 AI 要知道训练、证据、服务和读板入口在哪里；不需要把入口清单读成一段阶段进度流水。
- 做完如何判断有没有用
  - 六个稳定入口路径仍保留，Docker 最小验证命令仍保留；删除的是多行清单噪声。

| 对象 | 分类 | 证据 | 结论 | 下一步 |
| --- | --- | --- | --- | --- |
| `PROJECT_CONTRACTS.md::held_action_score landed implementation` | `docs_only_update` | 稳定价值是入口路径和验证命令 | 压缩多行路径清单 | 不压缩 Docker 验证命令 |

## 架构治理风险候选池（2026-04-27，北京时间）

- 我们想做什么
  - 把架构治理的方法框架和当前风险卡统一收口到本文件，减少第二入口。
- 为什么要做
  - 对炒股赚钱来说，治理方法和当前风险若分散在两份文档里，新 AI 容易先读到历史模板，再错过当前正式风险卡；统一收口能减少误读和重复维护。
- 做完如何判断有没有用
  - 新 AI 直接读本节，就能知道怎么审计、当前 3 张风险卡的状态、下一步和不要碰的边界，不需要再找第二份方法文档。

| 风险卡 | 风险类型 | 当前状态 | 已完成治理 | 推荐下一步 | 停止条件 |
| --- | --- | --- | --- | --- | --- |
| 交易计划生成入口“隐形主线”风险 | 证据链失真 / 调度入口治理 | `major_guards_complete_observing` | 已让 `invisible_mainline_scan` 输出完整 suspicious findings，并按治理车道分类；`ui_availability_probe_review_required` 已确认为只读可用性探测并改为不导入生成函数；`formal_gap_fill_review_required` 已收紧为 `formal_gap_fill_missing_only`；`training_orchestration_review_required` 已收口为 `formal_latest_plan_input_consistency_refresh_contract_governed`；`production_aligned_replay`、`long_window_compare_sandbox`、4 个 `offline_compare_evidence` 对象、`diagnostic_check_tool/check_position_sizing_auto_once` 均已完成正式根护栏或契约治理；见下方治理记录 | 暂停继续编码；提交前或读板对齐时复跑扫描 latest，确认无 `needs_owner_review`、旧 `*_review_required` 回潮 | 若入口会写正式计划、订单、仓位或官方账本，但说不清 scheduler 边界、回滚方式和 Docker 验证，暂停；若只剩已分类残留，不为清零继续编码 |
| selector 修题与证据链复杂度过高 | 模型治理 / 赚钱证据链 / 大文件维护 | `in_progress_low_risk_zero_behavior` | 已开始单文件零行为治理；近期已处理 intervention_summary、report payload、adopt_readiness、priority_repair、recent_success_index 摘要索引、持久化写入和主编排 report context 纯转发层；见下方风险 2 治理记录 | 继续只在 `tools/run_stock_selector_quality_repair.py` 内按同一职责带选择 1-3 个低风险对象；优先报告组装、摘要读板、持久化边界；不得改 CLI、schema、manifest、latest/history、正式 registry | 如果改动需要证明“更赚钱”，或影响 paired-control/adopt/recommendation_status/next_action/训练参数，说明已越过只读/零行为边界，必须停止并改为完整训练/评估治理任务 |
| RL 正式训练主链复杂度和产物追踪风险 | 模型治理 / latest-history-manifest / 大文件维护 | `in_progress_low_risk_zero_behavior` | 已完成第一批只读审计，并开始从 `tools/run_rl_training_from_schedule.py` 的 batch 启动上下文做低风险整理；不碰核心 runtime / reward / observation / action / manifest / registry 语义 | 继续只在外壳层选择 1 个低风险对象；优先 batch 启动、active task、batch latest/history 可读性；暂不动 `zservices/training/rl_training_runtime.py` | 如果无法回答“模型在学什么、谁生产、谁消费、失败如何回退、版本与产物如何追踪”，或候选会改变 reward/observation/action/训练参数/manifest schema/registry 写入，禁止修改训练主链 |

- 风险卡 2 的边界摘要
  - 当前结构：`tools/run_stock_selector_quality_repair.py` 承担 selector paired-control、adopt readiness、factor matrix、正式读板同步等职责。
  - 治理收益：减少 selector 修题脚本误读和误改，让后续实验稳定回答“哪个 trader 的选股题目真的更赚钱”。
  - 最小验证命令：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_stock_selector_quality_repair.py tests/unit/tools/test_run_stock_selector_quality_repair.py && python -m pytest -q -o addopts='' tests/unit/tools/test_run_stock_selector_quality_repair.py"`。

### 风险 2：selector quality repair 主编排纯转发层治理结果（2026-04-27，北京时间）

- 我们想做什么
  - 删除 `tools/run_stock_selector_quality_repair.py::_build_selector_quality_repair_report_from_context` 这层纯转发 helper，让主入口直接调用真实报告组装函数 `_build_selector_quality_repair_report`。
- 为什么要做
  - 对炒股赚钱来说，selector 修题报告要稳定回答“下一轮先修哪个 trader、哪些股票题目更可能贡献收益”；无语义中转层会增加跳转和误读成本，后续更容易看错证据链。
- 做完如何判断有没有用
  - `run_stock_selector_quality_repair` 仍生成同一份 report payload；CLI、schema、manifest、latest/history、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action` 和训练参数全部不变；Docker 窄验证通过。

- 当前结构 → 目标结构
  - 当前结构：主入口 `run_stock_selector_quality_repair` 调用 `_build_selector_quality_repair_report_from_context`，后者只把 `report_context` 展开后转发给 `_build_selector_quality_repair_report`。
  - 目标结构：主入口直接调用 `_build_selector_quality_repair_report`，显式传入 `report_context` 中的 `quality_payload / weekly_rollup_payload / factor_governance_payload / rootcause_payload / factor_matrix_payload / weak_traders / group_candidates / profitability_gate`。
  - 迁移动线：只删除纯转发层，不改报告字段、不改写盘顺序、不改 selector 训练/评估/adopt 语义。

- 影响面结论
  - 数据源：`runtime_data` 下 selector quality、weekly rollup、factor governance、promotion evidence、rootcause、factor matrix，以及可选 manifest 路径；本轮只读/传参不变。
  - 消费者：直接消费者是本脚本产出的 selector repair report；测试消费者是 `tests/unit/tools/test_run_stock_selector_quality_repair.py`；正式读板消费者只会看到原字段。
  - 直接影响模块：`tools/run_stock_selector_quality_repair.py`。
  - 间接受影响模块：目标单测覆盖 review report、snapshot、adopt readiness、priority repair、paired-control 相关报告语义；因输出字段不变，间接影响止于测试验证。
  - 确认不受影响：CLI、schema、manifest、latest/history 路径、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action`、训练参数均不受影响。
  - 需要同步修订：代码与本治理记录；测试断言无需修改；README / PROJECT_CONTRACTS 无需修改，因为契约口径未变化。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改正式信号、订单、仓位、动作提示、候选投影，只减少无收益代码跳转）。
  - 不是 `bounded_responsibility_transfer`（有界职责迁移，人话：让新模块接走一段职责），因为没有新模块接管 selector 职责。
  - 不是 `capital_behavior_change`（真钱行为变化，人话：会改变正式订单、仓位或资金暴露），因为不改变任何交易计划或模型产物。

- 本轮验证命令
  - `git diff --check`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_stock_selector_quality_repair.py tests/unit/tools/test_run_stock_selector_quality_repair.py && python -m pytest -q -o addopts='' tests/unit/tools/test_run_stock_selector_quality_repair.py"`
  - 结果：ruff 通过；pytest `44 passed, 1 warning`。warning 为 requests 依赖版本提示，不是本轮业务改动引入。

- 下一步建议
  - 推荐继续风险 2，但下一批仍先只读审计同一职责带内 1-3 个对象，优先看报告组装 / 摘要读板 / 持久化边界里是否还有“只转发、不增加可读性”的 helper。
  - 备选方案：若下一批候选跨职责带，先画文件级长期治理图，不编码。
  - 停止条件：若候选会改变 CLI、schema、manifest、latest/history、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action` 或训练参数，停止本风险 2 零行为治理。

### 风险 2：adopt_readiness blocker 纯包装层治理结果（2026-04-27，北京时间）

- 我们想做什么
  - 删除 `tools/run_stock_selector_quality_repair.py::_build_report_adopt_readiness_blocker` 这层纯包装 helper，让 `_build_report_adopt_readiness_money_blockers` 直接写出 `reason / headline` 字典。
- 为什么要做
  - 对炒股赚钱来说，`adopt_readiness` 首页判断要直接说明“为什么不能把某个 selector 候选推进生产候选”；纯包装层会让读者多跳一次，降低真钱阻断原因的可读性。
- 做完如何判断有没有用
  - 三条 blocker 的 `reason` 与 `headline` 文案保持原样；`adopt_readiness` 状态、paired-control delta 判断、adopt 条件和报告字段不变；Docker 窄验证通过。

- 当前结构 → 目标结构
  - 当前结构：`_build_report_adopt_readiness_money_blockers` 调用 `_build_report_adopt_readiness_blocker` 构造 `{reason, headline}`。
  - 目标结构：`_build_report_adopt_readiness_money_blockers` 内直接列出三类真钱阻断字典，保留它作为 adopt 首页真钱层阻断规则的单一阅读点。
  - 迁移动线：只删除纯字典包装层，不改 `_build_report_adopt_readiness_result` 统一状态出口，不改 paired-control delta 判断。

- 影响面结论
  - 数据源：`by_trader` delta 行中的 `delta_weighted_top10_avg_return / delta_weighted_total_score / total_score_delta_materiality`；本轮不改来源。
  - 消费者：直接消费者是 `adopt_readiness.reasons/headline`；测试消费者是 selector repair 单测；正式读板消费者仍看到同一字段和文案。
  - 直接影响模块：`tools/run_stock_selector_quality_repair.py`。
  - 间接受影响模块：`tests/unit/tools/test_run_stock_selector_quality_repair.py`；无需改断言。
  - 确认不受影响：CLI、schema、manifest、latest/history 路径、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action`、训练参数均不受影响。
  - 需要同步修订：代码与本治理记录；测试断言无需修改；README / PROJECT_CONTRACTS 无需修改。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改正式信号、订单、仓位、动作提示、候选投影，只减少 adopt 首页判断的无收益跳转）。
  - 不是 `bounded_responsibility_transfer`，因为没有转移 selector / posterior / Team Gate 职责。
  - 不是 `capital_behavior_change`，因为不改变任何正式交易计划、资金暴露或模型产物。

- 本轮验证命令
  - `git diff --check`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_stock_selector_quality_repair.py tests/unit/tools/test_run_stock_selector_quality_repair.py && python -m pytest -q -o addopts='' tests/unit/tools/test_run_stock_selector_quality_repair.py"`

- 下一步建议
  - 推荐继续观察报告组装 / 摘要读板 / 持久化边界，但每批仍先证明对象不是业务状态出口或安全护栏。
  - 停止条件：若候选会改变 adopt 状态码、reasons、headline、paired-control delta 计算、写盘路径或训练参数，停止零行为整理。

### 风险 2：report decision context 单次转发层治理结果（2026-04-27，北京时间）

- 我们想做什么
  - 删除 `tools/run_stock_selector_quality_repair.py::_build_selector_quality_repair_reference_context` 与 `_build_selector_quality_repair_experiment_context` 两个单次转发 helper，让 `_build_selector_quality_repair_report_decision_context` 直接调用真实业务 helper。
- 为什么要做
  - 对炒股赚钱来说，report decision context 负责把“这次修题是什么实验身份、能不能支撑正式 adopt、属于 feature scope 还是 label domain”讲清楚；只改名转发的 wrapper 会增加跳转，降低证据链阅读效率。
- 做完如何判断有没有用
  - `reference_classification` 与 `experiment_accounting` 两块报告字段保持原样；paired-control 身份、feature scope、label domain、research-only 标识、adopt 支撑判断均不变；Docker 窄验证通过。

- 当前结构 → 目标结构
  - 当前结构：`_build_selector_quality_repair_report_decision_context` → 两个 selector quality repair context wrapper → `_build_reference_classification / _build_experiment_accounting`。
  - 目标结构：`_build_selector_quality_repair_report_decision_context` 直接调用 `_build_reference_classification / _build_experiment_accounting`。
  - 迁移动线：只删除单次转发层，不改 `decision` 状态出口，不改 `priority_repair_plan`，不改报告 payload 字段名。

- 影响面结论
  - 数据源：`retrain_context` 中的 `resolved_label_domain / resolved_feature_scope_experiment / merged_feature_scope_spec / effective_feature_scope_spec / resolved_paired_control_role`，以及本轮入参 `retrain_paired_control_run_id / retrain_exclude_feature_groups / retrain_exclude_features`；来源不变。
  - 消费者：直接消费者是 report payload 的 `reference_classification` 与 `experiment_accounting`；测试消费者是 selector repair 单测中 feature scope、label domain、research-only、paired-control 断言。
  - 直接影响模块：`tools/run_stock_selector_quality_repair.py`。
  - 间接受影响模块：`tests/unit/tools/test_run_stock_selector_quality_repair.py`；无需改断言。
  - 确认不受影响：CLI、schema、manifest、latest/history 路径、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action`、训练参数均不受影响。
  - 需要同步修订：代码与本治理记录；测试断言无需修改；README / PROJECT_CONTRACTS 无需修改。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改正式信号、订单、仓位、动作提示、候选投影，只减少报告决策上下文的无收益跳转）。
  - 不是 `bounded_responsibility_transfer`，因为没有新模块接手 selector 职责。
  - 不是 `capital_behavior_change`，因为不改变正式交易计划、资金暴露或模型产物。

- 本轮验证命令
  - `git diff --check`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_stock_selector_quality_repair.py tests/unit/tools/test_run_stock_selector_quality_repair.py && python -m pytest -q -o addopts='' tests/unit/tools/test_run_stock_selector_quality_repair.py"`

- 下一步建议
  - 推荐下一批继续只读审计同一职责带，优先判断是否还有纯转发且不承担状态出口的 helper。
  - 停止条件：若候选会改变 `reference_classification`、`experiment_accounting` 字段语义，或影响 paired-control/adopt/训练参数，停止零行为整理。

### 风险 2：intervention summary payload 单调用 helper 治理结果（2026-04-28，北京时间）

- 我们想做什么
  - 删除 `tools/run_stock_selector_quality_repair.py::_build_selector_intervention_summary_payload` 这层单调用 payload helper，让 `_build_intervention_summary` 在完成状态、原因和下一步建议组装后直接返回 `intervention_summary` 字典。
- 为什么要做
  - 对炒股赚钱来说，selector 修题报告的 `intervention_summary` 要一眼说明“现在该不该人工介入修题”；纯 payload 包装层会让读者多跳一次，增加误读当前 selector 风险状态的成本。
- 做完如何判断有没有用
  - `intervention_summary` 的 `status / severity / title / summary / reasons / next_actions / manual_review_required` 字段和值保持不变；CLI、schema、manifest、latest/history、正式 selector registry、paired-control、adopt 条件、`recommendation_status`、`next_action` 和训练参数全部不变；Docker 窄验证通过。

- 当前结构 → 目标结构
  - 当前结构：`_build_intervention_summary` 先计算 `status / severity / title / reasons / next_actions`，再调用 `_build_selector_intervention_summary_payload` 返回报告字典。
  - 目标结构：`_build_intervention_summary` 直接返回同一份报告字典。
  - 迁移动线：只删除单调用 payload helper，不改状态计算、不改文案、不改字段名、不改 `manual_review_required` 判断。

- 影响面结论
  - 数据源：`profitability_gate`、`weak_traders`、`group_candidates`、`refresh_result`、`retrain_result`、`adopt_result`；本轮不改来源。
  - 消费者：直接消费者是 selector repair report 的 `intervention_summary` 与 `decision.manual_review_required`；测试消费者是 selector repair 单测。
  - 直接影响模块：`tools/run_stock_selector_quality_repair.py`。
  - 间接受影响模块：`tests/unit/tools/test_run_stock_selector_quality_repair.py`；无需改断言。
  - 确认不受影响：CLI、schema、manifest、latest/history 路径、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action`、训练参数、交易计划、订单、仓位、资金暴露均不受影响。
  - 需要同步修订：代码与本治理记录；测试断言无需修改；README / PROJECT_CONTRACTS 无需修改。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改正式信号、订单、仓位、动作提示、候选投影，只减少摘要读板跳转）。
  - 不是 `bounded_responsibility_transfer`，因为没有新模块接手 selector / posterior / Team Gate 职责。
  - 不是 `capital_behavior_change`，因为不改变任何正式交易计划、资金暴露或模型产物。

- 本轮验证命令
  - `git diff --check`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_stock_selector_quality_repair.py tests/unit/tools/test_run_stock_selector_quality_repair.py && python -m pytest -q -o addopts='' tests/unit/tools/test_run_stock_selector_quality_repair.py"`

- 下一步建议
  - 推荐下一批仍优先只读观察同一职责带，不继续为了减少行数拆有业务含义的 payload 分组。
  - 停止条件：若候选会改变 intervention 状态码、summary/reasons/next_actions 文案、字段名、paired-control/adopt 或训练参数，停止零行为整理。

### 风险 2：repair history 文件名单行 helper 治理结果（2026-04-27，北京时间）

- 我们想做什么
  - 删除 `tools/run_stock_selector_quality_repair.py::_build_selector_quality_repair_history_name` 单行 helper，把 repair history 文件名规则直接放回 `_persist_selector_quality_repair_report`。
- 为什么要做
  - 对炒股赚钱来说，selector repair report 的 `last/history` 留痕必须容易核对；history 文件名规则如果藏在单行 helper 里，读写盘边界时需要多跳一步，增加误读“这次报告到底写到哪份历史”的成本。
- 做完如何判断有没有用
  - history 文件名仍为 `{as_of_date}__{run_id}.json`；`repair_last` 与 `repair_history` 写盘路径、写盘顺序、派生索引更新顺序均不变；Docker 窄验证通过。

- 当前结构 → 目标结构
  - 当前结构：`_persist_selector_quality_repair_report` → `_build_selector_quality_repair_history_name` → `_apply_selector_quality_repair_persisted_artifact_updates`。
  - 目标结构：`_persist_selector_quality_repair_report` 内直接生成 `hist_name`，然后继续调用 `_apply_selector_quality_repair_persisted_artifact_updates`。
  - 迁移动线：只删除单行命名 helper，不改 `_write_selector_quality_repair_report_snapshot`，不改 latest/history 路径，不改写盘顺序。

- 影响面结论
  - 数据源：`as_of_date` 与 report 中的 `run_id`；来源不变。
  - 消费者：直接消费者是 `runtime_data/stock_selector_quality_repair_history/*.json` 的文件命名；测试消费者是 selector repair 单测中写盘存在性与 paired-control history 保留验证。
  - 直接影响模块：`tools/run_stock_selector_quality_repair.py`。
  - 间接受影响模块：`tests/unit/tools/test_run_stock_selector_quality_repair.py`；无需改断言。
  - 确认不受影响：CLI、schema、manifest、latest/history 路径、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action`、训练参数均不受影响。
  - 需要同步修订：代码与本治理记录；测试断言无需修改；README / PROJECT_CONTRACTS 无需修改。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改正式信号、订单、仓位、动作提示、候选投影，只让 history 命名规则在写盘入口可见）。
  - 不是 `bounded_responsibility_transfer`，因为没有新模块接手职责。
  - 不是 `capital_behavior_change`，因为不改变正式交易计划、资金暴露或模型产物。

- 本轮验证命令
  - `git diff --check`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_stock_selector_quality_repair.py tests/unit/tools/test_run_stock_selector_quality_repair.py && python -m pytest -q -o addopts='' tests/unit/tools/test_run_stock_selector_quality_repair.py"`

- 下一步建议
  - 推荐下一批先暂停对持久化链继续删 helper，避免破坏“派生字段更新后再写最终报告”的阅读边界。
  - 停止条件：若候选会改变 latest/history 路径、history 文件名格式、写盘顺序、paired-control retention 或 factor matrix update，停止零行为整理。

### 风险 2：recent_success_index 摘要索引读取整理结果（2026-05-03，北京时间）

- 我们想做什么
  - 整理 `tools/run_stock_selector_quality_repair.py::_build_recent_success_index_entry` 内部的 `feature_delta_summary` 读取，把重复链式读取收敛为局部变量，并补测试断言保护输出字段。
- 为什么要做
  - 对炒股赚钱来说，`recent_success_index` 只应该帮助快速看“最近成功的 selector 修题实验是哪几次、属于哪个实验域、产物在哪里”；如果这段摘要字段读取散乱，后续容易误读为训练/adopt/registry 决策入口，或在维护时漏掉 feature delta 字段。
- 做完如何判断有没有用
  - `stock_selector_quality_repair_recent_success_last.json` 的字段名和值保持不变；新增单测断言 `excluded_feature_groups / excluded_features / effective_scope_delta_traders / paired_control_run_id / manifest_path / training_profile_id / stock_selection_quality_history_path` 仍按最新成功记录输出。

- 当前结构 → 目标结构
  - 当前结构：`_build_recent_success_index_entry` 直接在返回字典里多次读取 `(experiment_accounting.get("feature_delta_summary") or {})`。
  - 目标结构：先解析 `feature_delta_summary` 局部变量，再写入同一组摘要字段。
  - 迁移动线：只改 entry builder 内部表达，不改 `_update_recent_success_index` 排序、去重、`keep_count`、写盘路径或 report 注入位置。

- 影响面结论
  - 数据源：`runtime_data/stock_selector_quality_repair_history/*.json` 中的历史 report、`experiment_accounting.feature_delta_summary`、`retrain_result`、`inputs`。
  - 消费者：直接消费者是 `runtime_data/stock_selector_quality_repair_recent_success_last.json` 与当前 report 中的 `recent_success_index`；测试消费者是 `tests/unit/tools/test_run_stock_selector_quality_repair.py`。
  - 直接影响模块：`tools/run_stock_selector_quality_repair.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py`、本治理记录。
  - 确认不受影响：CLI、schema、manifest、latest/history 路径、正式 selector registry、paired-control 排序和训练、adopt 条件、`recommendation_status`、`next_action`、训练参数、交易计划、订单、仓位、资金暴露均不受影响。
  - 需要同步修订：代码、目标测试断言、本治理记录；README / PROJECT_CONTRACTS 无需修改，因为项目契约口径未变化。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改正式交易信号、订单、仓位，只让摘要索引字段读取更清楚）。
  - 不是 `bounded_responsibility_transfer`，因为没有新模块接手 selector 职责。
  - 不是 `capital_behavior_change`，因为不改变正式交易计划、资金暴露或模型产物。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_stock_selector_quality_repair.py tests/unit/tools/test_run_stock_selector_quality_repair.py"`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/unit/tools/test_run_stock_selector_quality_repair.py -k recent_success_index"`
  - 结果：ruff 通过；pytest `1 passed, 46 deselected, 1 warning`。warning 为 requests 依赖版本提示，不是本轮业务改动引入。

- 下一步建议
  - 推荐本批只处理这 1 个对象后停止；下一批若继续风险 2，仍先只读审计摘要读板或报告组装中的单对象。
  - 停止条件：若候选会改变 recent success 排序、去重、keep_count、写盘路径、paired-control/adopt/训练参数或正式 registry，停止零行为整理。

### 风险 2 候选观察项：selector repair 报告字段边界与推荐状态可读性风险（2026-04-27，北京时间）

- 我们想做什么
  - 把风险 2 当前暂不适合继续编码的线索转为候选观察项，避免为了继续治理而误删有业务含义的报告边界。
- 为什么要做
  - 对炒股赚钱来说，selector repair report 里的 `recommendation_status`、`next_action`、`adopt_readiness`、`factor_matrix_update` 会影响“下一轮该跑实验、观察、还是人工 adopt”；如果为瘦身误改这些边界，后续可能把不该进生产候选的 selector 当成可推进对象。
- 做完如何判断有没有用
  - 后续读 selector report 时，若没有出现字段误读、推荐状态争议或维护卡点，本候选保持观察；若反复出现误读，再升级为单对象治理。

- 当前结构 -> 目标结构
  - 当前结构：风险 2 已治理多层纯转发/纯包装 helper；剩余多数 helper 承担报告字段分组、推荐状态解释、adopt 阻断、factor matrix 更新或持久化顺序表达。
  - 目标结构：保留这些有业务含义的边界；只把“未来可能造成读板误解”的点登记为候选风险，不立即编码。
  - 迁移动线：先观察真实读板/维护反馈；确认存在误读后，再按单对象、小批次、零行为治理处理。

- 影响面结论
  - 数据源：本轮只读 `tools/run_stock_selector_quality_repair.py` 与本治理记录；不读取或刷新 runtime latest。
  - 消费者：后续 AI、人工治理复核、selector report 读板人员；正式 selector registry、训练产物、adopt 流程不消费本条记录。
  - 直接影响模块：`docs/tech_debt_governance.md`。
  - 间接受影响模块：无；本轮不改代码、不改字段、不改写盘、不改调度、不改训练参数。
  - 确认不受影响：CLI、schema、manifest、latest/history、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action`、训练参数均不受影响。
  - 需要同步修订：仅本治理记录；无需改 README / PROJECT_CONTRACTS / 测试，因为没有新增契约或行为变化。

- 本轮分类判断
  - 当前状态：`candidate_observing`。
  - 属于候选 `readonly_or_zero_behavior`（只读或零行为清理，人话：未来若治理，也必须不改正式信号、订单、仓位、动作提示、候选投影）。
  - 不是正式治理完成项，因为本轮没有代码改动和 Docker 行为验证。

- 升级条件
  - selector report 实际读板时，人工或 AI 反复误解 `recommendation_status`、`next_action`、`adopt_readiness`、`factor_matrix_update` 的含义。
  - 新增维护任务需要修改这些字段边界，且能证明单对象整理会降低误读风险。
  - 目标验证可以限定在 `tools/run_stock_selector_quality_repair.py` 与 `tests/unit/tools/test_run_stock_selector_quality_repair.py` 的 Docker 窄验证内。

- 停止条件
  - 如果候选只是让代码更整齐，但不能降低赚钱证据误读、读板误判或维护风险，继续保持观察，不进入编码。
  - 如果候选会改变 CLI、schema、manifest、latest/history、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action` 或训练参数，停止零行为治理，改为完整模型/训练/评估影响面审计。

### 风险 2：profitability_gate 读取单调用 helper 治理结果（2026-04-28，北京时间）

- 我们想做什么
  - 删除 `tools/run_stock_selector_quality_repair.py::_extract_profitability_gate` 这层单调用 helper，把同等读取逻辑放回 `_build_selector_quality_repair_context`。
- 为什么要做
  - 对炒股赚钱来说，selector 修题报告里的 `profitability_gate` 只是赚钱健康软提醒，不应成为隐藏状态出口；把读取逻辑放在 context 组装处，可以少跳一层，更容易确认报告引用的是 `promotion_evidence` 的同一份软提醒。
- 做完如何判断有没有用
  - `profitability_gate` 字段仍来自 `promotion_evidence_payload["profitability_gate"]`；非 dict 时仍返回 `{}`；CLI、schema、manifest、latest/history、正式 selector registry、paired-control、adopt 条件、`recommendation_status`、`next_action` 和训练参数全部不变；Docker 窄验证通过。

- 当前结构 → 目标结构
  - 当前结构：`_build_selector_quality_repair_context` 调用 `_extract_profitability_gate` 读取 `promotion_evidence_payload.profitability_gate`。
  - 目标结构：`_build_selector_quality_repair_context` 内直接生成 `profitability_gate` 局部变量，并继续写入 context 的同名字段。
  - 迁移动线：只删除单调用读取 helper，不改 `profitability_gate` 字段名、不改默认 `{}`、不改 `dict(...)` 复制语义。

- 影响面结论
  - 数据源：`runtime_data/promotion_evidence_last.json` 对应的 `promotion_evidence_payload.profitability_gate`；本轮不改来源。
  - 消费者：直接消费者是 selector repair report payload 中的 `profitability_gate`；测试消费者是 `tests/unit/tools/test_run_stock_selector_quality_repair.py`；正式读板消费者仍看到同一字段。
  - 直接影响模块：`tools/run_stock_selector_quality_repair.py`。
  - 间接受影响模块：`tests/unit/tools/test_run_stock_selector_quality_repair.py`；字段和值不变，间接影响止于目标测试验证。
  - 确认不受影响：CLI、schema、manifest、latest/history 路径、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action`、训练参数均不受影响。
  - 需要同步修订：代码与本治理记录；测试断言无需修改；README / PROJECT_CONTRACTS 无需修改，因为契约口径未变化。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改正式信号、订单、仓位、动作提示、候选投影，只减少无收益代码跳转）。
  - 不是 `bounded_responsibility_transfer`（有界职责迁移，人话：让新模块接走一段职责），因为没有新模块接手 selector 或 Money Gate 职责。
  - 不是 `capital_behavior_change`（真钱行为变化，人话：会改变正式订单、仓位或资金暴露），因为不改变任何交易计划、模型产物或资金行为。

- 本轮验证命令
  - `git diff --check -- tools/run_stock_selector_quality_repair.py docs/tech_debt_governance.md`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_stock_selector_quality_repair.py tests/unit/tools/test_run_stock_selector_quality_repair.py && python -m pytest -q -o addopts='' tests/unit/tools/test_run_stock_selector_quality_repair.py"`

- 下一步建议
  - 推荐下一批继续先只读审计，不直接碰 `adopt_readiness`、baseline guard、factor matrix 成功结果或 payload 分区纪律。
  - 停止条件：若候选只是让代码更短，但不能降低读板误判或维护风险，保持观察；若候选会改变 `profitability_gate` 软提醒语义、adopt 状态、paired-control 规则或训练参数，停止零行为整理。

### 风险 2：paired-control 历史清理根路径解析治理结果（2026-04-28，北京时间）

- 我们想做什么
  - 整理 `tools/run_stock_selector_quality_repair.py` 中 paired-control 历史清理的 3 个低风险对象：`_paired_control_shared_dataset_cache_root`、`_prune_unreferenced_frozen_snapshots`、`_prune_shared_dataset_cache_dirs_for_runs`。
- 为什么要做
  - 对炒股赚钱来说，paired-control 历史清理要稳定回答“哪些旧实验文件可以清，哪些仍要保留作对照证据”；未使用参数和循环内重复解析根目录会增加误读和排障成本，容易让后续维护者误以为 cache root 会跟随 `runtime_dir` 改变。
- 做完如何判断有没有用
  - `STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT` 覆盖逻辑不变；默认 shared dataset cache root 不变；冻结快照和 shared dataset cache 仍只会在各自根目录下删除；CLI、schema、manifest、latest/history、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action` 和训练参数全部不变；Docker 窄验证通过。

- 当前结构 → 目标结构
  - 当前结构：`_paired_control_shared_dataset_cache_root(runtime_dir)` 接收但不使用 `runtime_dir`；两个 prune helper 在循环内重复解析同一个根目录。
  - 目标结构：cache root helper 不再暴露误导参数；两个 prune helper 先解析根目录，再逐个候选做安全边界检查。
  - 迁移动线：只整理 paired-control 历史清理内部表达，不改删除候选来源、不改保留集合、不改 report 字段、不改 history / cache 路径格式。

- 影响面结论
  - 数据源：`runtime_data/stock_selector_quality_repair_history/*`、`runtime_data/stock_selection_quality_history/*`、`STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT` 指向的 shared dataset cache；本轮不刷新 runtime latest。
  - 消费者：直接消费者是 selector repair report 的 `paired_control_retention` 字段；测试消费者是 `tests/unit/tools/test_run_stock_selector_quality_repair.py`；正式读板消费者仍看到同一字段。
  - 直接影响模块：`tools/run_stock_selector_quality_repair.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py`、`docs/tech_debt_governance.md`。
  - 间接受影响模块：无新增正式消费者；影响止于 paired-control 历史清理与目标单测，因为本轮不改报告字段、不改写盘路径、不改训练或 adopt。
  - 确认不受影响：CLI、schema、manifest、latest/history 路径、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action`、训练参数均不受影响。
  - 需要同步修订：代码、目标测试、本治理记录；README / PROJECT_CONTRACTS 无需修改，因为契约口径未变化。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改正式信号、订单、仓位、动作提示、候选投影，只减少维护误读）。
  - 不是 `bounded_responsibility_transfer`（有界职责迁移，人话：让新模块接走一段职责），因为没有新模块接手 selector 或 paired-control 职责。
  - 不是 `capital_behavior_change`（真钱行为变化，人话：会改变正式订单、仓位或资金暴露），因为不改变任何交易计划、模型产物或资金行为。

- 本轮验证命令
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tests/unit/tools/test_run_stock_selector_quality_repair.py docs/tech_debt_governance.md`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_stock_selector_quality_repair.py tests/unit/tools/test_run_stock_selector_quality_repair.py && python -m pytest -q -o addopts='' tests/unit/tools/test_run_stock_selector_quality_repair.py"`

- 下一步建议
  - 推荐下一批进入第 2 名 `tools/run_rl_training_from_schedule.py` 前，先做外壳层全局审计，优先 batch latest/history、active task、preflight 摘要这类可读性治理。
  - 停止条件：若候选会改变 reward、observation、action、训练参数、manifest schema、registry 写入、batch JSON 字段名/含义或 active task 清理时机，停止低风险治理，改为完整模型治理任务。

### 风险 2：paired-control 共享缓存清理遗留参数治理结果（2026-04-28，北京时间）

- 我们想做什么
  - 清理 `tools/run_stock_selector_quality_repair.py::_prune_shared_dataset_cache_dirs_for_runs` 中第一轮治理后遗留的 `runtime_dir` 入参。
- 为什么要做
  - 对炒股赚钱来说，paired-control（成对对照，人话：同一批股票里比较实验组和对照组）历史清理必须让维护者一眼看懂“删的是哪批实验缓存”；无效参数会让后续误以为清理范围还受 `runtime_dir` 控制，增加误改证据链的风险。
- 做完如何判断有没有用
  - 函数签名只保留实际使用的 `pruned_run_ids / kept_run_id_set`；共享缓存根仍由 `_paired_control_shared_dataset_cache_root()` 决定；history、frozen snapshot、shared dataset cache 的清理结果字段不变；Docker 窄验证通过。

- 反脑裂调研
  - 使用关键词：`_prune_shared_dataset_cache_dirs_for_runs`、`runtime_dir`、`paired_control_shared_dataset_cache_root`、`pruned_shared_dataset_cache_dirs`、`paired_control_retention`。
  - 关键命中摘要：函数定义处 `runtime_dir` 未参与任何计算；唯一调用方是 `_prune_paired_control_history`；共享缓存根已经固定走 `_paired_control_shared_dataset_cache_root()`；输出仍写入 `pruned_shared_dataset_cache_dirs`；相关消费者仍是 paired-control retention 报告字段和 selector repair 单测。
  - 本轮动作：复用既有清理逻辑，只删除无效入参；不替换函数、不扩展新模块。

- 影响面结论
  - 数据源：`runtime_data/stock_selector_quality_repair_history/*.json`、报告中的 paired-control 身份、frozen snapshot 路径、共享数据集缓存目录；来源不变。
  - 消费者：直接消费者是 selector quality repair 报告中的 `paired_control_retention.pruned_shared_dataset_cache_dirs`；测试消费者是 `tests/unit/tools/test_run_stock_selector_quality_repair.py`；无 UI 或资金下单消费者。
  - 直接影响模块：`tools/run_stock_selector_quality_repair.py` 与本治理记录。
  - 间接受影响模块：影响止于 paired-control 历史清理，因为本轮不改 CLI、schema、manifest、latest/history 指针、缓存根路径、删除条件或报告字段名。
  - 确认不受影响：正式 selector registry、adopt readiness、priority repair、recommendation_status、next_action、训练参数、交易计划、订单、仓位均不受影响。
  - 需要同步修订：代码与本治理记录；测试断言无需修改；README / PROJECT_CONTRACTS 无需修改，因为跨模块契约未变化。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改变正式信号、订单、仓位、训练或证据字段，只减少误读）。
  - 第二轮第1名只找到 1 个确定高收益低风险对象；其余候选涉及 adopt / factor matrix / priority repair 金钱层状态，不为凑数继续动。

- 本轮验证命令
  - `git diff --check -- tools/run_stock_selector_quality_repair.py docs/tech_debt_governance.md`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_stock_selector_quality_repair.py tests/unit/tools/test_run_stock_selector_quality_repair.py && python -m pytest -q -o addopts='' tests/unit/tools/test_run_stock_selector_quality_repair.py"`
  - 结果：`git diff --check` 通过；ruff 通过；pytest `46 passed, 1 warning`。warning 为 requests 依赖版本提示，不是本轮业务改动引入。

- 下一步建议
  - 推荐第1名第二轮到此停止，进入第2名第二轮只读审计；若第2名也只剩 1 个确定对象，同样按“有收益才做”原则处理。
  - 停止条件：如果下一候选需要改变 paired-control/adopt/factor matrix/priority repair 的判断语义、报告字段或写盘路径，停止本类瘦身，改为完整业务影响审计。

### 候选观察项：profit path 主损耗归因与治理优先级风险（2026-04-27，北京时间）

- 我们想做什么
  - 把 `profit_path_diagnostics_last.json` 当前暴露的主损耗信号登记为候选风险，先观察和归因，不立即改 selector、Team Gate、posterior sizing 或执行约束。
- 为什么要做
  - 对炒股赚钱来说，当前亏损可能同时来自上游票池、Team Gate 调权和 seat / 执行约束；如果没先分清谁在吃利润，就直接改某个模块，容易把真正赚钱的单 Trader 压低，或者把研究/诊断现象误当成正式生产问题。
- 做完如何判断有没有用
  - 后续读 `profit_path_diagnostics_last.json`、`promotion_evidence_last.json` 和 `trading_plan_offline_eval_last.json` 时，应能回答“这次主要亏在选股、调权、仓位 sizing，还是执行约束”；若连续窗口同一层为主损耗，再升级为单对象治理。

- 当前证据
  - `runtime_data/profit_path_diagnostics_last.json`：`summary.headline=team 近窗收益=-0.0059，相对最强单 Trader 差值=-0.0334`。
  - `aggregate.upstream_selection_loss.metric_value=-0.034989`：team 相对等权 total_return 偏弱，说明票池整体仍可能吃利润。
  - `aggregate.team_gate_loss.metric_value=-0.033396`：Team Gate / 团队调权当前窗口弱于最强单 Trader。
  - `aggregate.execution_constraint_loss.metric_value=53`：seat / 执行约束挤掉 ranked symbol 数较高，首要约束为 `industry_crowding`。
  - `aggregate.posterior_sizing_loss.status=needs_execution_followup`：已看到 sizing 稀释，但全部 symbol 缺执行事实，不能直接当作已证明赚钱损耗。
  - `runtime_data/promotion_evidence_last.json`：`profitability_gate.status=fail`、`decision_level=advisory`、`advisory_level=critical`，20d/60d 尾部窗口均为负。

- 当前结构 -> 目标结构
  - 当前结构：赚钱链路已有多份运行态读板，但损耗信号同时落在上游选股、Team Gate、seat/执行约束和 sizing 观察项。
  - 目标结构：先把该问题作为跨层候选风险记录，只做归因复核；不在同一批里跨层改 selector、Team Gate、posterior sizing 或交易计划执行。
  - 迁移动线：先连续观察 2-3 个正式窗口；若主损耗层稳定重复，再拆成单对象治理卡。

- 影响面结论
  - 数据源：本轮只读 `runtime_data/profit_path_diagnostics_last.json`、`runtime_data/promotion_evidence_last.json`、`runtime_data/trading_plan_offline_eval_last.json`、`runtime_data/trading_policy_chain_last.json`。
  - 消费者：后续治理复核、人工读板、候选风险排序；正式交易计划、模型训练、registry、latest/history 不消费本条记录。
  - 直接影响模块：`docs/tech_debt_governance.md`。
  - 间接受影响模块：无；本轮不改代码、不改 runtime、不改调度、不改模型、不改资金行为。
  - 确认不受影响：selector / RL 训练、Team Gate、posterior sizing、paper trading、offline_eval、promotion_evidence、profit_path_diagnostics 的产出均不受影响。
  - 需要同步修订：仅本治理记录；无需改 README / PROJECT_CONTRACTS / 测试，因为没有新增契约或行为变化。

- 本轮分类判断
  - 当前状态：`candidate_observing`。
  - 候选风险类型：赚钱证据链 / 跨层归因 / 治理优先级。
  - 不是 `readonly_or_zero_behavior` 的编码项，因为它现在不是代码清理，而是跨层损耗归因候选。
  - 不是 `capital_behavior_change`，因为本轮不改变订单、仓位、资金暴露或正式裁决。

- 升级条件
  - 连续 2-3 个正式窗口里 `team_minus_best_single_total_return` 或 `team_minus_equal_weight_total_return` 仍为材料性负值。
  - `profit_path_diagnostics` 明确显示同一层连续成为 dominant loss layer。
  - 能把治理对象缩小到单层单对象，例如 Team Gate 调权、seat 约束、selector 上游票池或 sizing 读板其中之一。

- 停止条件
  - 如果证据仍同时指向多层，禁止跨层编码；只保留观察和归因复核。
  - 如果只有单窗口异常，且无法证明会持续影响赚钱证据，保持候选观察，不升级正式治理。
  - 如果治理需要改变资金、订单、仓位、正式裁决或模型训练目标，必须另开完整影响面审计和模型一致性校验。

- 风险卡 3 的边界摘要
  - 当前结构：`zservices/training/rl_training_runtime.py` 是 RL 正式训练 runtime，`tools/run_rl_training_from_schedule.py` 是 README 点名的 RL 正式训练主链入口。
  - 治理收益：让 RL 训练产物“谁训的、谁用、坏了回哪版、当前 latest 指哪版”更容易审计，降低训练失败后污染上一版可用模型的风险。
  - 最小验证命令：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_rl_training_from_schedule.py zservices/training/rl_training_runtime.py"`；若触及 runtime，必须补 `tests/zservices/training/test_rl_training_runtime_runs.py` 等训练产物测试。

### 风险 3：RL schedule batch 启动上下文治理结果（2026-04-27，北京时间）

- 我们想做什么
  - 从 `tools/run_rl_training_from_schedule.py::main.<locals>._run_one_batch` 中抽出 `_start_training_batch_runtime`，集中处理 batch `job_key`、启动时间、start receipt 与初始 batch runtime。
- 为什么要做
  - 对炒股赚钱来说，RL 训练批次必须能清楚回答“这轮训练什么时候开始、写到哪份 batch 结果、是否发布 active task”；如果 batch 启动和后续训练执行混在一起，后续排查失败训练或误读 latest 时更容易看错。
- 做完如何判断有没有用
  - `runtime_data/tmp/rl_training_batch/<batch_id>.json` 与 `runtime_data/tmp/rl_training_batch_last.json` 字段语义不变；active task 发布/清理时机不变；child batch 合并语义不变；Docker 窄验证通过。

- 当前结构 → 目标结构
  - 当前结构：`_run_one_batch` 内同时派生 `job_key`、写 start receipt、初始化 batch runtime，再继续处理 active task、parallel/serial 训练、成功/失败收口。
  - 目标结构：`_run_one_batch` 先调用 `_start_training_batch_runtime` 获取 `job_key / batch_started_at / out_path / results / should_publish_active_training_task`，后续继续只负责训练执行与结果收口。
  - 迁移动线：只抽取启动上下文，不改 CLI、schedule、batch latest/history 路径、active task payload 字段、child batch 合并、training runtime、reward、observation、action、manifest schema 或 registry 写入。

- 影响面结论
  - 数据源：`config/training_schedule.json`、`as_of_date`、`training_preflight`、CLI 参数、trader 列表；本轮只读/传参不变。
  - 消费者：直接消费者是 batch result JSON、run receipt、active training task；下游消费者包括 `show_rl_training_batch_summary.py`、RL 训练总览、高预算外壳和人工交接读板。
  - 直接影响模块：`tools/run_rl_training_from_schedule.py`。
  - 间接受影响模块：`tests/unit/test_run_rl_training_from_schedule.py`、`tests/tools/test_rl_reward_regression_helpers.py`；字段不变，间接影响止于目标测试验证。
  - 确认不受影响：`zservices/training/rl_training_runtime.py`、reward、observation、action、训练参数、manifest schema、incumbent registry、serving snapshot、batch latest/history 路径、child batch 合并语义均不受影响。
  - 需要同步修订：代码与本治理记录；测试断言无需修改；README / PROJECT_CONTRACTS 无需修改，因为正式契约口径未变化。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改变正式训练结果和模型接班规则，只减少 batch 启动路径的阅读成本）。
  - 不是 `bounded_responsibility_transfer`（有界职责迁移，人话：让新模块接走一段职责），因为没有新模块接管 RL 训练职责。
  - 不是 `capital_behavior_change`（真钱行为变化，人话：会改变订单、仓位或资金暴露），因为不改变任何交易计划、模型产物或正式裁决。

- 本轮验证命令
  - `git diff --check`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_rl_training_from_schedule.py tests/unit/test_run_rl_training_from_schedule.py"`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/unit/test_run_rl_training_from_schedule.py tests/tools/test_rl_reward_regression_helpers.py"`
  - 结果：`git diff --check` 通过；ruff 通过；pytest `46 passed, 1 warning`。warning 为 requests 依赖版本提示，不是本轮业务改动引入。
  - 备注：`tests/tools/test_rl_reward_regression_helpers.py` 当前存在既有 ruff 格式债（import 排序与多余括号），本轮未修改该文件，未把无关格式债混入风险 3 第一批治理。

- 下一步建议
  - 推荐下一批仍停留在 `tools/run_rl_training_from_schedule.py` 外壳层，可继续只读审计 `_write_batch_results` 的 latest/history 读板解释或 active task payload 组装；每批只做 1 个对象。
  - 停止条件：若候选会改变 batch JSON 字段名/含义、active task 清理时机、child batch 合并语义、registry 写入、manifest 路径、reward、observation、action 或训练参数，停止低风险治理。

### 风险 3：RL schedule batch latest/history 路径常量治理结果（2026-04-27，北京时间）

- 我们想做什么
  - 将 `tools/run_rl_training_from_schedule.py` 中 batch history 目录与 last 指针路径收口为 `_RL_TRAINING_BATCH_DIR / _RL_TRAINING_BATCH_LAST_PATH`，并让 `_write_batch_results` 复用已有 `_write_json_atomic_and_last` 写盘 helper。
- 为什么要做
  - 对炒股赚钱来说，RL 批次读板必须稳定回答“这次训练结果写在哪里、最新指针读哪份”；路径硬编码分散会增加后续误改 latest/history 的风险，可能让读板误看旧批次或错批次。
- 做完如何判断有没有用
  - `runtime_data/tmp/rl_training_batch/<batch_id>.json` 与 `runtime_data/tmp/rl_training_batch_last.json` 路径、字段、JSON 内容语义保持不变；`show_rl_training_batch_summary.py`、promotion evidence 与 RL 训练总览仍读取同一入口；Docker 窄验证通过。

- 当前结构 → 目标结构
  - 当前结构：`_initialize_training_batch_runtime`、`_build_initial_batch_results`、`_write_batch_results` 分别硬编码 batch history 目录或 last 指针路径。
  - 目标结构：batch history 目录和 last 指针路径由文件内常量统一表达；`_write_batch_results` 继续同时写 history 文件和稳定 last 指针，但复用已有 JSON atomic-and-last 写盘 helper。
  - 迁移动线：只收口路径表达和写盘实现复用，不改 CLI、schedule、batch JSON 字段、active task、child batch 合并、training runtime、reward、observation、action、manifest schema 或 registry 写入。

- 影响面结论
  - 数据源：`config/training_schedule.json`、CLI 参数、trader 列表、训练返回结果；本轮不改读取来源。
  - 消费者：直接消费者是 batch history JSON 与 batch last JSON；下游消费者包括 `tools/show_rl_training_batch_summary.py`、`tools/write_rl_training_handoff.py`、`zservices/trading/promotion_evidence_service.py`、RL 训练总览和人工交接读板。
  - 直接影响模块：`tools/run_rl_training_from_schedule.py`。
  - 间接受影响模块：`tests/unit/test_run_rl_training_from_schedule.py`、`tests/tools/test_rl_reward_regression_helpers.py`；字段和路径不变，间接影响止于目标测试验证。
  - 确认不受影响：`zservices/training/rl_training_runtime.py`、reward、observation、action、训练参数、manifest schema、incumbent registry、serving snapshot、active task 发布/清理、child batch 合并语义均不受影响。
  - 需要同步修订：代码与本治理记录；README / PROJECT_CONTRACTS 无需修改，因为正式契约口径未变化。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改变正式训练结果和模型接班规则，只减少 latest/history 路径误读风险）。
  - 不是 `bounded_responsibility_transfer`（有界职责迁移，人话：让新模块接走一段职责），因为没有新模块接管 RL 训练职责。
  - 不是 `capital_behavior_change`（真钱行为变化，人话：会改变订单、仓位或资金暴露），因为不改变任何交易计划、模型产物或正式裁决。

- 本轮验证命令
  - `git diff --check`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_rl_training_from_schedule.py tests/unit/test_run_rl_training_from_schedule.py && python -m pytest -q -o addopts='' tests/unit/test_run_rl_training_from_schedule.py tests/tools/test_rl_reward_regression_helpers.py"`

- 下一步建议
  - 推荐下一批先只读审计 active task payload 组装；如果只是可读性整理，每批仍只处理 1 个对象。
  - 停止条件：若候选会改变 active task 字段语义、清理时机、batch JSON 字段名/含义、registry 写入、manifest 路径、reward、observation、action 或训练参数，停止低风险治理。

### 风险 3：RL schedule active task progress/ETA helper 治理结果（2026-04-27，北京时间）

- 我们想做什么
  - 从 `tools/run_rl_training_from_schedule.py::_build_active_training_task_payload` 中抽出 `_build_active_training_progress_metrics`，集中计算 `completed / total_units / progress_pct / elapsed_seconds / eta_seconds`。
- 为什么要做
  - 对炒股赚钱来说，active task 是判断 RL 训练是否还在跑、跑到哪里、预计还要多久的读板入口；把 progress/ETA 计算和 payload 字段装配分开，可以降低后续误改训练进度读板的风险。
- 做完如何判断有没有用
  - `runtime_data/tmp/active_training_tasks.json` 字段名、字段含义和值格式保持不变；`progress_pct` 保持 2 位 round，`elapsed_seconds / eta_seconds` 保持 3 位 round，`eta_seconds=None` 场景保持不变；Docker 窄验证通过。

- 当前结构 → 目标结构
  - 当前结构：`_build_active_training_task_payload` 内联计算 `total_units / completed / elapsed / eta_seconds / progress_pct`，并同时装配 active task payload。
  - 目标结构：`_build_active_training_progress_metrics` 只负责 progress/ETA 纯计算；`_build_active_training_task_payload` 继续负责最终 payload 字段装配、`profile_by_trader` 汇总和 `effective_max_parallel_traders` 推导。
  - 迁移动线：只新增 helper 并替换原内联计算，不改 active task 字段名、字段含义、清理时机、UI 展示口径、batch JSON、training runtime、reward、observation、action、manifest schema 或 registry 写入。

- 影响面结论
  - 数据源：batch `results`、CLI 参数、trader 列表、`training_preflight`、parallel event；本轮只复用既有入参，不新增读取来源。
  - 消费者：直接消费者是 `runtime_data/tmp/active_training_tasks.json`；下游消费者包括 `tools/show_rl_training_progress.py`、`zui/pages/system_overview_page.py`、`zui/services/rl_training_data_service.py`、`tools/run_rl_high_budget_training.py` 和人工长训读板。
  - 直接影响模块：`tools/run_rl_training_from_schedule.py`。
  - 间接受影响模块：`zservices/training/training_activity_runtime.py`、`tools/show_rl_training_progress.py`、`zui/pages/system_overview_page.py`、`zui/services/rl_training_data_service.py`；字段和清理语义不变，间接影响止于目标测试验证。
  - 已确认不受影响：reward、observation、action、label、target、训练参数、manifest schema、incumbent registry、serving snapshot、batch latest/history 路径、child batch 合并语义、active task 发布/清理时机均不受影响，因为本轮只移动同一函数内的纯计算表达。
  - 需要同步修订：代码与本治理记录；测试断言无需修改；README / PROJECT_CONTRACTS 无需修改，因为正式契约口径未变化。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改变正式训练结果和模型接班规则，只减少 active task 进度读板误读风险）。
  - 不是 `bounded_responsibility_transfer`（有界职责迁移，人话：让新模块接走一段职责），因为没有新模块接管 RL 训练职责。
  - 不是 `capital_behavior_change`（真钱行为变化，人话：会改变订单、仓位或资金暴露），因为不改变任何交易计划、模型产物或正式裁决。

- 本轮验证命令
  - `git diff --check`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_rl_training_from_schedule.py tests/unit/test_run_rl_training_from_schedule.py tests/unit/zservices/test_training_activity_runtime.py tests/unit/test_show_rl_training_progress.py && python -m pytest -q -o addopts='' tests/unit/test_run_rl_training_from_schedule.py tests/unit/zservices/test_training_activity_runtime.py tests/unit/zui/test_system_overview_periodic_workbench.py tests/unit/test_show_rl_training_progress.py"`
  - 结果：`git diff --check` 通过。
  - 结果：原建议 ruff 命令被 `tests/unit/test_show_rl_training_progress.py` 既有 `UP032` 格式债阻塞；该文件本轮未修改，未纳入本批格式化。
  - 补充 Docker 验证：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_rl_training_from_schedule.py tests/unit/test_run_rl_training_from_schedule.py tests/unit/zservices/test_training_activity_runtime.py && python -m pytest -q -o addopts='' tests/unit/test_run_rl_training_from_schedule.py tests/unit/zservices/test_training_activity_runtime.py tests/unit/zui/test_system_overview_periodic_workbench.py tests/unit/test_show_rl_training_progress.py"`
  - 结果：ruff 通过；pytest `52 passed, 1 warning`。warning 为 requests 依赖版本提示，不是本轮业务改动引入。

- 下一步建议
  - 推荐下一批仍停留在 `tools/run_rl_training_from_schedule.py` 外壳层，单独只读审计 `effective_max_parallel_traders` 推导是否值得抽 helper；不要和其他 active task 字段同批做。
  - 停止条件：若候选会改变 active task 字段语义、清理时机、batch JSON 字段名/含义、registry 写入、manifest 路径、reward、observation、action 或训练参数，停止低风险治理。

### 风险 3：RL schedule active task effective parallel helper 治理结果（2026-04-27，北京时间）

- 我们想做什么
  - 从 `tools/run_rl_training_from_schedule.py::_build_active_training_task_payload` 中抽出 `_resolve_active_training_effective_parallel`，集中表达 `effective_max_parallel_traders` 的推导优先级。
- 为什么要做
  - 对炒股赚钱来说，active task 里的实际并行度会影响人工判断“当前训练资源是否按计划运行”；把 override、batch execution 与 fallback 逻辑集中，可以降低后续误改并行读板的风险。
- 做完如何判断有没有用
  - `effective_max_parallel_traders` 字段名、字段含义和值来源优先级保持不变：显式 override 优先，其次 `results.execution.effective_max_parallel_traders`，最后按 `active_traders` 与 CLI `max_parallel_traders` 兜底；Docker 窄验证通过。

- 当前结构 → 目标结构
  - 当前结构：`_build_active_training_task_payload` 同时装配 payload 字段，并内联推导 `effective_max_parallel_traders`。
  - 目标结构：`_resolve_active_training_effective_parallel` 只负责实际并行度推导；`_build_active_training_task_payload` 继续负责最终 payload 字段装配。
  - 迁移动线：只移动同一表达式到 helper，不改 active task 字段名、字段含义、清理时机、UI 展示口径、batch JSON、training runtime、reward、observation、action、manifest schema 或 registry 写入。

- 影响面结论
  - 数据源：`effective_max_parallel_traders_override`、batch `results.execution`、CLI `args.max_parallel_traders`、`active_traders` 和 trader 列表；本轮不新增读取来源。
  - 消费者：直接消费者是 `runtime_data/tmp/active_training_tasks.json`；下游消费者包括 `tools/show_rl_training_progress.py`、`zui/pages/system_overview_page.py`、`zui/services/rl_training_data_service.py`、`tools/run_rl_high_budget_training.py` 和人工长训读板。
  - 直接影响模块：`tools/run_rl_training_from_schedule.py`。
  - 间接受影响模块：`tools/rl_formal_batch_runner.py` 仍生产 parallel event 的 effective 值；`zservices/training/training_activity_runtime.py` 仍只负责 upsert/list/prune；UI/CLI 仍只读字段，字段不变，间接影响止于目标测试验证。
  - 已确认不受影响：reward、observation、action、label、target、训练参数、manifest schema、incumbent registry、serving snapshot、batch latest/history 路径、child batch 合并语义、active task 发布/清理时机均不受影响。
  - 需要同步修订：代码与本治理记录；测试断言无需修改；README / PROJECT_CONTRACTS 无需修改，因为正式契约口径未变化。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改变正式训练结果和模型接班规则，只减少 active task 并行读板误读风险）。
  - 不是 `bounded_responsibility_transfer`（有界职责迁移，人话：让新模块接走一段职责），因为没有新模块接管 RL 训练职责。
  - 不是 `capital_behavior_change`（真钱行为变化，人话：会改变订单、仓位或资金暴露），因为不改变任何交易计划、模型产物或正式裁决。

- 本轮验证命令
  - `git diff --check`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_rl_training_from_schedule.py tests/unit/test_run_rl_training_from_schedule.py tests/unit/zservices/test_training_activity_runtime.py && python -m pytest -q -o addopts='' tests/unit/test_run_rl_training_from_schedule.py tests/unit/zservices/test_training_activity_runtime.py tests/unit/zui/test_system_overview_periodic_workbench.py tests/unit/test_show_rl_training_progress.py"`
  - 结果：`git diff --check -- tools/run_rl_training_from_schedule.py docs/tech_debt_governance.md` 通过。
  - 结果：ruff 通过；pytest `52 passed, 1 warning`。warning 为 requests 依赖版本提示，不是本轮业务改动引入。

- 下一步建议
  - 推荐下一批暂停 active task 连续编码，先复核是否还有真正降低“训练主链误读 / 产物追踪风险”的单对象；如果没有，就停止风险 3 小治理，等待新证据。
  - 备选方案：单独小批次处理 `tests/unit/test_show_rl_training_progress.py` 既有 ruff `UP032` 格式债，但它不属于风险 3 训练主链语义治理。
  - 停止条件：若下一候选只是让代码更整齐，但不能降低训练主链误读、读板误判或产物追踪风险，停止治理。

### 风险 3：RL schedule batch execution record 骨架治理结果（2026-04-28，北京时间）

- 我们想做什么
  - 整理 `tools/run_rl_training_from_schedule.py` 中 3 个 batch execution record 对象：`_build_serial_execution_record`、`_build_parallel_execution_record`、`_build_residual_training_execution_record`，让它们复用同一份 `_build_batch_execution_record` 字段骨架。
- 为什么要做
  - 对炒股赚钱来说，RL 训练 batch 的 `execution` 字段是判断“这次训练是串行、并行还是被残留进程挡住”的读板入口；三份重复字段骨架长期分叉，会让后续新增字段时漏改某一路，进而误判训练是否真的按计划完成。
- 做完如何判断有没有用
  - `execution.requested_max_parallel_traders / effective_max_parallel_traders / serial_fallback / parallelized_by_batch_runner / wave_count / waves / clean_after / preflight_before / preflight_after / child_batches` 字段名和含义不变；reward、observation、action、训练参数、manifest schema、registry 写入、batch latest/history 路径均不变；Docker 窄验证通过。

- 当前结构 → 目标结构
  - 当前结构：serial / parallel / residual 三个 execution builder 各自手写同一批字段。
  - 目标结构：新增 `_build_batch_execution_record` 统一字段骨架，三条分支只传入各自差异值。
  - 迁移动线：只合并 batch 结果 JSON 内部字段组装骨架，不改并行调度、不改 child batch 合并、不改 active task 发布/清理、不改训练 runtime。

- 影响面结论
  - 数据源：CLI `args.max_parallel_traders`、parallel runner 返回的 `execution`、residual preflight 列表；本轮不新增读取来源。
  - 消费者：直接消费者是 `runtime_data/tmp/rl_training_batch/*.json` 与 `runtime_data/tmp/rl_training_batch_last.json`；下游消费者包括 `tools/show_rl_training_batch_summary.py`、`tools/write_rl_training_handoff.py`、`tools/run_rl_high_budget_training.py` 和人工训练读板。
  - 直接影响模块：`tools/run_rl_training_from_schedule.py`、`docs/tech_debt_governance.md`。
  - 间接受影响模块：`tests/unit/test_run_rl_training_from_schedule.py`、`tests/tools/test_rl_reward_regression_helpers.py`；字段不变，间接影响止于目标测试验证。
  - 已确认不受影响：reward、observation、action、label、target、训练参数、manifest schema、incumbent registry、serving snapshot、batch latest/history 路径、child batch 合并语义、active task 发布/清理时机均不受影响。
  - 需要同步修订：代码与本治理记录；测试断言无需修改；README / PROJECT_CONTRACTS 无需修改，因为正式契约口径未变化。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改变正式训练结果和模型接班规则，只减少 batch execution 读板字段分叉风险）。
  - 不是 `bounded_responsibility_transfer`（有界职责迁移，人话：让新模块接走一段职责），因为没有新模块接管 RL 训练职责。
  - 不是 `capital_behavior_change`（真钱行为变化，人话：会改变订单、仓位或资金暴露），因为不改变任何交易计划、模型产物或正式裁决。

- 本轮验证命令
  - `git diff --check -- tools/run_rl_training_from_schedule.py docs/tech_debt_governance.md`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_rl_training_from_schedule.py tests/unit/test_run_rl_training_from_schedule.py tests/tools/test_rl_reward_regression_helpers.py && python -m pytest -q -o addopts='' tests/unit/test_run_rl_training_from_schedule.py tests/tools/test_rl_reward_regression_helpers.py"`
  - 结果：`tests/tools/test_rl_reward_regression_helpers.py` 存在既有 ruff `I001 / UP034` 格式债；该文件本轮未修改，未纳入本批 ruff 结论。
  - 补充 Docker 验证：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_rl_training_from_schedule.py tests/unit/test_run_rl_training_from_schedule.py && python -m pytest -q -o addopts='' tests/unit/test_run_rl_training_from_schedule.py tests/tools/test_rl_reward_regression_helpers.py"`
  - 结果：ruff 通过；pytest `46 passed, 1 warning`。warning 为 requests 依赖版本提示，不是本轮业务改动引入。

- 下一步建议
  - 推荐下一批进入第 3 名 `zservices/preflight/formal_evidence_summary_service.py` 前，先审计 evidence card 与 compact builder 的消费者，不直接改正式通过/阻断语义。
  - 停止条件：若候选会改变 `execution` 字段含义、batch JSON 字段名、parallel child 合并语义、active task 清理时机、reward、observation、action、训练参数、manifest schema 或 registry 写入，停止低风险治理。

### 风险 3：RL schedule homogeneity 路径常量补齐治理结果（2026-04-28，北京时间）

- 我们想做什么
  - 补齐 `tools/run_rl_training_from_schedule.py` 中 3 个路径表达对象：batch last receipt 字段、homogeneity history 目录、homogeneity last 指针。
- 为什么要做
  - 对炒股赚钱来说，RL 训练读板要稳定回答“最新训练批次在哪里、同质性报告在哪里”；同一类路径一半用常量、一半写死字符串，后续维护时容易漏改某个读板入口，导致误看旧报告或错把子批次当最新批次。
- 做完如何判断有没有用
  - 路径字符串仍为 `runtime_data/tmp/rl_training_batch_last.json`、`runtime_data/tmp/rl_training_homogeneity/<batch_id>.json`、`runtime_data/tmp/rl_training_homogeneity_last.json`；只把硬编码收口到 `_RL_TRAINING_BATCH_LAST_PATH / _RL_TRAINING_HOMOGENEITY_DIR / _RL_TRAINING_HOMOGENEITY_LAST_PATH`；Docker 窄验证通过。

- 反脑裂调研
  - 使用关键词：`runtime_data/tmp/rl_training_batch_last.json`、`rl_training_homogeneity_last`、`homogeneity_report_last_path`、`_persist_style_divergence_report`、`_write_finish_receipt_for_batch`、`_write_style_divergence_for_batch`。
  - 关键命中摘要：batch last 已有常量但 finish receipt 仍写死字符串；homogeneity history 与 last 指针仍在持久化和结果字段处写死；消费者是 batch result JSON、finish receipt、训练总览/人工读板；未命中奖励、observation、action、manifest schema 或 registry 写入逻辑。
  - 本轮动作：复用既有路径和写盘 helper，只补常量表达；不替换训练逻辑、不扩展新模块。

- 影响面结论
  - 数据源：训练 batch 运行结果、style divergence / homogeneity report；来源不变。
  - 消费者：直接消费者是 `runtime_data/tmp/rl_training_batch*.json`、finish receipt payload、homogeneity report latest；下游消费者包括 `tools/show_rl_training_batch_summary.py`、`tools/write_rl_training_handoff.py`、RL 训练总览和人工交接读板。
  - 直接影响模块：`tools/run_rl_training_from_schedule.py` 与本治理记录。
  - 间接受影响模块：`tests/unit/test_run_rl_training_from_schedule.py`、`tests/tools/test_rl_reward_regression_helpers.py`；字段和值不变，影响止于目标验证。
  - 确认不受影响：reward、observation、action、label、target、训练参数、manifest schema、incumbent registry、serving snapshot、active task 发布/清理、child batch 合并语义均不受影响。
  - 需要同步修订：代码与本治理记录；测试断言无需修改；README / PROJECT_CONTRACTS 无需修改，因为正式契约口径未变化。

- 模型一致性轻量校验
  - 当前模型职责：RL 训练入口负责按 schedule 启动各 trader 模型训练，并记录 batch / homogeneity 运行证据。
  - 当前训练目标：本轮不改 reward（奖励规则）、observation（模型看到的信息）、action（模型动作）、label / target（训练目标口径）或超参数。
  - 当前正式考核目标：仍由 offline_eval、promotion_evidence、profit_path_diagnostics、incumbent registry 等证据链判断能否接班。
  - 一致性结论：一致；本轮只改路径常量表达，不改变模型学什么、正式考什么、业务想要什么。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改变正式训练结果和模型接班规则，只减少 latest / homogeneity 路径误读风险）。
  - 不是 `bounded_responsibility_transfer`，因为没有新模块接管 RL 训练职责。
  - 不是 `capital_behavior_change`，因为不改变订单、仓位、资金暴露或正式裁决。

- 本轮验证命令
  - `git diff --check -- tools/run_rl_training_from_schedule.py docs/tech_debt_governance.md`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_rl_training_from_schedule.py tests/unit/test_run_rl_training_from_schedule.py && python -m pytest -q -o addopts='' tests/unit/test_run_rl_training_from_schedule.py tests/tools/test_rl_reward_regression_helpers.py"`
  - 结果：`git diff --check` 通过；ruff 通过；pytest `46 passed, 1 warning`。warning 为 requests 依赖版本提示，不是本轮业务改动引入。

- 下一步建议
  - 推荐第2名第二轮到此停止，进入第3名第二轮只读审计；第2名剩余候选多数已靠近 active task / child batch 行为边界，不继续为缩短代码而动。
  - 停止条件：若下一候选会改变 batch JSON 字段名/含义、homogeneity 报告内容、active task 清理时机、reward、observation、action、训练参数、manifest schema 或 registry 写入，停止低风险治理。

### 风险 3：RL runtime registry JSON 读写 helper 治理结果（2026-04-29，北京时间）

- 我们想做什么
  - 整理 `zservices/training/rl_training_runtime.py` 中 incumbent registry 与 bootstrap incumbent registry 的重复 JSON 读写 helper。
- 为什么要做
  - 对炒股赚钱来说，registry 是 RL 冠军模型接班的正式索引；两套 registry 读写逻辑如果长期重复，后续修补原子写、默认 payload 或兼容字段时容易漏掉一边，造成“正式冠军”和“bootstrap 候选”留痕不一致。
- 做完如何判断有没有用
  - `trader_rl_incumbent_registry.json` 与 `trader_rl_bootstrap_incumbent_registry.json` 的路径、schema、`incumbents` 字段、写入门禁、serving snapshot 同步逻辑保持不变；只把默认 payload、读取 fallback、原子 JSON 写入收口到共用 helper；Docker 窄验证通过。

- 反脑裂调研
  - 使用关键词：`_load_incumbent_registry`、`_load_bootstrap_incumbent_registry`、`_write_incumbent_registry`、`_write_bootstrap_incumbent_registry`、`registry_write_gate`、`bootstrap_incumbent_registry_path`。
  - 关键命中摘要：两套 load/write helper 结构重复；消费者集中在 `_publish_completed_incumbent_and_serving_snapshots`、incumbent resolution 和 RL runtime registry 测试；未命中 reward、observation、action、训练参数或 manifest schema 计算逻辑。
  - 本轮动作：复用既有路径和 payload，只抽 `_empty_incumbent_registry_payload`、`_load_incumbent_registry_payload`、`_write_registry_json_atomic`；不替换 registry 写入门禁、不改变模型接班条件。

- 影响面结论
  - 数据源：`runtime_data/trader_rl_incumbent_registry.json`、`runtime_data/trader_rl_bootstrap_incumbent_registry.json`；来源和路径不变。
  - 消费者：直接消费者是 RL runtime 的 incumbent 选择、registry write gate、serving snapshot 同步；测试消费者是 `tests/zservices/training/test_rl_training_runtime_runs.py`。
  - 直接影响模块：`zservices/training/rl_training_runtime.py` 与本治理记录。
  - 间接受影响模块：RL 训练 manifest/history/registry 读板；因字段、路径和写入条件不变，影响止于目标验证。
  - 确认不受影响：reward、observation、action、label、target、训练参数、manifest schema、serving snapshot 触发条件、registry write gate 判定均不受影响。
  - 需要同步修订：代码与本治理记录；README / PROJECT_CONTRACTS 无需修改，因为正式契约口径未变化。

- 模型一致性轻量校验
  - 这个模型在学什么：本轮不改，仍按当前 RL 正式训练口径学习各 trader 的动作/目标仓位相关决策。
  - 谁生产它：本轮不改，仍由 `zservices/training/rl_training_runtime.py` 生产训练产物。
  - 谁消费它：本轮不改，仍由 incumbent registry / serving snapshot / 正式 trader runtime 相关链路消费。
  - 失败时如何回退：本轮不改，仍按现有 registry gate、bootstrap/fallback 和显式失败留痕处理。
  - 版本与产物如何追踪：本轮不改，仍通过 manifest、history、registry 和 artifact metadata 追踪。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改变模型训练结果和接班规则，只减少 registry 读写维护误差）。
  - 不是 `bounded_responsibility_transfer`，因为没有新模块接管 RL 训练或 serving 职责。
  - 不是 `capital_behavior_change`，因为不改变订单、仓位、资金暴露或正式裁决。

- 本轮验证命令
  - `git diff --check -- zservices/training/rl_training_runtime.py docs/tech_debt_governance.md`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/training/rl_training_runtime.py tests/zservices/training/test_rl_training_runtime_runs.py && python -m pytest -q -o addopts='' tests/zservices/training/test_rl_training_runtime_runs.py"`
  - 结果：`git diff --check` 通过；ruff 通过；pytest `43 passed, 1 warning`。warning 为 requests 依赖版本提示，不是本轮业务改动引入。

- 下一步建议
  - 推荐阶段 3 到此停止，进入 `_SeatPortfolioEnv` 只读拆分可行性评估；不继续为了缩短 runtime 行数去碰 reward / observation / action / Env。
  - 停止条件：若下一候选会改变 Env 状态推进、动作空间、reward 计算、observation 维度、训练参数、manifest schema、registry 写入门禁或 serving snapshot 同步条件，停止低风险治理。

### 风险 3：`_SeatPortfolioEnv` 独立模块可行性评估（2026-04-29，北京时间）

- 我们想做什么
  - 评估是否可以把 `zservices/training/rl_training_runtime.py::_SeatPortfolioEnv` 直接独立为新模块。
- 为什么要做
  - 对炒股赚钱来说，Env 是 RL 训练“看到什么、能做什么、怎么奖惩”的核心；如果为减少文件行数贸然搬类，最坏后果不是测试红，而是训练行为、reward 或 observation 悄悄漂移，导致后续冠军模型证据失真。
- 做完如何判断有没有用
  - 能明确回答“现在能不能拆、拆之前缺什么证据、什么条件下再拆”，避免新窗口继续凭行数反复争论。

- 当前事实
  - `_SeatPortfolioEnv` 当前约 `2266` 行，方法约 `49` 个；其中 `step()` 约 `631` 行，是真正高风险核心。
  - 外部引用不只训练构造器：`zservices/training/rl_serving_runtime.py` 也导入 `_SeatPortfolioEnv`，测试里 `tests/zservices/training/test_rl_training_runtime_env.py` 大量直接实例化该类，`tests/unit/zservices/test_rl_serving_runtime.py` 还 patch 该类。
  - 类内部直接依赖 reward、action space、A 股一手规则、T+1 可卖、涨跌停/停牌快照、risk pressure、cash reserve、portfolio observation、market/sector/cyq/stock_behavior 开关等多类正式语义。

- 结论
  - 当前**不建议直接把 `_SeatPortfolioEnv` 整类独立成新模块**。
  - 可以参考的更小方案：先在原文件内继续抽取 Env 周边纯 summary / diagnostic helper，或新建强关联模块只承接常量/纯函数；暂不移动类定义和 patch/import surface。
  - 只有在补齐 golden behavior 对比后，才重新评估文件级移动。

- 若未来要拆，推荐前置条件
  - 先补 `_SeatPortfolioEnv` 的 golden 行为对比：同一输入下 observation shape/value、action_space identity、reward、info、episode metrics、T+1 可卖、A 股一手凑整、涨跌停/停牌阻断均一致。
  - 先同步迁移测试 patch 面：`test_rl_training_runtime_env.py`、`test_rl_serving_runtime.py` 和 serving runtime import 不能继续依赖旧私有类路径。
  - 拆分时保留极薄兼容 re-export，且写明移除窗口，避免一次性打断既有测试和 serving 侧引用。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tests/zservices/training/test_rl_training_runtime_env.py && python -m pytest -q -o addopts='' tests/zservices/training/test_rl_training_runtime_env.py"`
  - 结果：修复目标测试文件既有 ruff 格式债后，ruff 通过；pytest `29 passed, 1 warning`。warning 为 requests 依赖版本提示，不是 Env 行为问题。

- 停止条件
  - 如果无法证明 reward、observation、action、risk/cash/position 状态推进逐步一致，禁止移动类文件。
  - 如果只能证明 import 成功，不能证明行为一致，也禁止宣称 `_SeatPortfolioEnv` 已安全独立。

### 风险 3：交易计划配置 builder 进一步治理评估（2026-04-29，北京时间）

- 我们想做什么
  - 评估 `_try_build_trading_plan_generation_config_from_ssot()` 是否适合在完成阶段 1-4 后推进为下一条治理线。
- 为什么要做
  - 对炒股赚钱来说，交易计划配置决定候选评估窗口、仓位上限、执行前检查和多类 shadow/apply 开关；配置读取如果重复、散落或绕过 SSOT，容易出现“代码默认值”和“正式配置”不一致，最终让计划生成证据失真。
- 做完如何判断有没有用
  - 后续修改能减少裸 `TradingPlanGenerationConfig()`、保持 `config/config.json::trading_plan_generation.*` 语义不变，并通过交易计划配置相关 Docker 窄测试。

- 当前事实
  - `_try_build_trading_plan_generation_config_from_ssot()` 当前约 `197` 行，确实存在重复的 get-config/coerce/default 模式。
  - 它已有正式治理入口：`docs/architecture/TRADING_PLAN_CONFIG_GOVERNANCE.md` 明确当前 builder + SSOT 字段、字段分层和“不推荐立刻拆多个 dataclass”的边界。
  - 直接/间接消费者包括交易计划生成、生产对齐回放、scheduler plan export、stock selection 预检查、walk-forward 治理报告和配置单测。

- 结论
  - 可以推进，但优先级低于当前已完成的 RL schedule / formal evidence / RL runtime registry 小治理。
  - 推荐只做局部 helper 提取，不新建第二套配置框架，不把 B2/C 类字段随手并入 SSOT，不拆 `TradingPlanGenerationConfig` 为多 dataclass。

- 工作量与收益
  - 小方案：1-2 个小批次，提取 `_get_config_value + coerce + clamp` 类局部 helper，预计中低工作量；收益是降低配置字段新增/修改时的漏改概率。
  - 中方案：按 market_env / RL serving shadow / candidate eval 等配置组拆局部 builder，预计中等工作量；收益更高，但需要更多消费者和测试同步。
  - 大方案：重构配置 dataclass 分层，当前不建议；工作量高，收益暂不足，且容易违反既有治理文档“不推荐方案”。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/trading/trading_plan_generation_service.py tests/unit/zservices/test_trading_plan_generation_config_ssot.py && python -m pytest -q -o addopts='' tests/unit/zservices/test_trading_plan_generation_config_ssot.py"`
  - 结果：ruff 通过；pytest `6 passed, 1 warning`。warning 为 requests 依赖版本提示，不是配置 builder 问题。

- 停止条件
  - 如果候选会改变配置默认值、字段名、环境/SSOT 优先级、交易计划生成行为、latest/history/schema 或调度入口，停止低风险治理，改走配置治理专项。

### 风险 3：交易计划配置 builder 局部读取 helper 治理结果（2026-04-29，北京时间）

- 我们想做什么
  - 在 `zservices/trading/trading_plan_generation_service.py::_try_build_trading_plan_generation_config_from_ssot()` 中提取局部配置读取 helper，减少重复的 `get_config_value + getattr(default) + _coerce_*` 模式。
- 为什么要做
  - 对炒股赚钱来说，交易计划配置会影响候选评估窗口、最大仓位、订单数量和离线评估证据窗口；重复读取模板越多，后续新增或修改字段时越容易漏掉默认值、最小值或 bool 解析，导致正式计划和配置 SSOT 不一致。
- 做完如何判断有没有用
  - `config/config.json::trading_plan_generation.*` 的字段名、默认值、最小值 clamp、bool 解析和异常 fallback 保持不变；配置单测继续通过；不新增第二套配置框架。

- 当前结构 → 目标结构
  - 当前结构：每个普通字段各自手写 `get_config_value("trading_plan_generation.<field>", getattr(cfg, ...))`，再调用 `_coerce_float/_coerce_int/_coerce_bool`。
  - 目标结构：新增 `_get_trading_plan_config_value`、`_get_trading_plan_float_config`、`_get_trading_plan_int_config`、`_get_trading_plan_bool_config`，普通字段统一复用；`market_env` 与 `rl_serving_readonly_candidate_shadow_field` 的特殊兼容分支保持原样。
  - 迁移动线：只合并普通字段读取模板，不改字段分层、不改 B2/C 类字段、不拆 dataclass。

- 影响面结论
  - 数据源：`config/config.json::trading_plan_generation.*`；来源和 key 不变。
  - 消费者：交易计划生成、生产对齐回放、scheduler trader plan export、stock selection 预检查、walk-forward 治理报告和配置单测。
  - 直接影响模块：`zservices/trading/trading_plan_generation_service.py` 与本治理记录。
  - 间接受影响模块：`tests/unit/zservices/test_trading_plan_generation_config_ssot.py`；字段和值不变，影响止于目标验证。
  - 确认不受影响：交易计划生成逻辑、latest/history/schema、调度入口、成本模型、market_env 特殊兼容分支、RL serving shadow fallback 均不受影响。
  - 需要同步修订：代码与本治理记录；README / PROJECT_CONTRACTS 无需修改，因为正式契约口径未变化。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改变交易计划结果，只减少配置读取漏改风险）。
  - 不是 `bounded_responsibility_transfer`，因为没有新模块接管配置职责。
  - 不是 `capital_behavior_change`，因为不改变订单、仓位、资金暴露或正式裁决。

- 本轮验证命令
  - `git diff --check -- zservices/trading/trading_plan_generation_service.py docs/tech_debt_governance.md`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/trading/trading_plan_generation_service.py tests/unit/zservices/test_trading_plan_generation_config_ssot.py && python -m pytest -q -o addopts='' tests/unit/zservices/test_trading_plan_generation_config_ssot.py"`
  - 结果：`git diff --check` 通过；ruff 通过；pytest `6 passed, 1 warning`。warning 为 requests 依赖版本提示，不是本轮配置治理引入。

- 下一步建议
  - 推荐本条小方案第一批到此停止；下一批若继续，只审计 `market_env` 或 RL shadow 特殊分支是否值得局部封装，不和普通字段同批合并。
  - 停止条件：若候选会改变配置默认值、字段名、环境/SSOT 优先级、交易计划生成行为、latest/history/schema 或调度入口，停止低风险治理，改走配置治理专项。

### 风险 4：formal evidence compact 数值字段复制治理结果（2026-04-28，北京时间）

- 我们想做什么
  - 整理 `zservices/preflight/formal_evidence_summary_service.py` 中 3 个 compact builder 对象：`_build_execution_by_trader_compact`、`_build_promotion_evidence_compact_row`、`_build_promotion_evidence_compact` / `_build_execution_sanity_compact` 的数值字段复制逻辑。
- 为什么要做
  - 对炒股赚钱来说，formal evidence summary 是判断选股、离线收益、promotion evidence 和执行健康的读板入口；数值字段复制规则散在多处，后续新增收益或执行字段时容易漏掉 `_is_number` 护栏，导致报告里把非数字当成收益证据。
- 做完如何判断有没有用
  - compact 输出字段名和缺失字段 `None` 行为保持不变；`profitability_gate` 软提醒语义、`formal_*_allowed`、completion card、Gate（门禁，人话：是否放行下一步的规则）表达均不变；Docker 窄验证通过。

- 当前结构 → 目标结构
  - 当前结构：execution compact、promotion row compact、promotion summary compact 各自手写“只复制数字字段”的判断。
  - 目标结构：新增 `_copy_numeric_fields`，集中表达“只有 int/float 且非 bool 才进入 compact”的规则；需要保留缺失字段 `None` 的摘要仍显式启用 `include_none=True`。
  - 迁移动线：只合并数值字段复制规则，不改正式证据源、不改通过/阻断状态、不改任何读板字段含义。

- 影响面结论
  - 数据源：`runtime_data/promotion_evidence_last.json`、`runtime_data/trading_plan_offline_eval_last.json`、`runtime_data/stock_selection_quality_last.json` 等 formal evidence raw inputs；本轮不刷新 runtime latest。
  - 消费者：直接消费者是 `build_formal_evidence_summary()` 返回的 summary；下游消费者包括 `cloud_review_payload_service.py`、`rl_attribution_service.py`、review case pack / cloud review 读板链和人工复核。
  - 直接影响模块：`zservices/preflight/formal_evidence_summary_service.py`、`docs/tech_debt_governance.md`。
  - 间接受影响模块：`tests/unit/test_formal_evidence_summary_service.py`；字段不变，间接影响止于目标测试验证。
  - 已确认不受影响：正式交易计划、selector registry、RL reward、observation、action、训练参数、manifest schema、latest/history 路径、`formal_*_allowed` 与 Gate 语义均不受影响。
  - 需要同步修订：代码与本治理记录；测试断言无需修改；README / PROJECT_CONTRACTS 无需修改，因为正式契约口径未变化。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改变正式信号、订单、仓位、动作提示、候选投影，只减少读板字段复制误差风险）。
  - 不是 `bounded_responsibility_transfer`（有界职责迁移，人话：让新模块接走一段职责），因为没有新模块接管证据裁决职责。
  - 不是 `capital_behavior_change`（真钱行为变化，人话：会改变订单、仓位或资金暴露），因为不改变任何交易计划、模型产物或正式裁决。

- 本轮验证命令
  - `git diff --check -- zservices/preflight/formal_evidence_summary_service.py docs/tech_debt_governance.md`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/preflight/formal_evidence_summary_service.py tests/unit/test_formal_evidence_summary_service.py && python -m pytest -q -o addopts='' tests/unit/test_formal_evidence_summary_service.py"`
  - 结果：ruff 通过；pytest `27 passed, 1 warning`。warning 为 requests 依赖版本提示，不是本轮业务改动引入。

- 下一步建议
  - 推荐先暂停 Top3 首轮治理，汇总三份脚本的第一批验证结果；若继续第二轮，应重新从第1名开始做全局审计，而不是沿着当前文件随手找短函数。
  - 停止条件：若候选会改变正式读板字段名、`formal_*_allowed`、Gate 语义、completion card、latest/history/manifest 或训练/评估目标，停止低风险治理，改为完整影响面评审。

### 风险 4：formal evidence trader compact 遍历模板治理结果（2026-04-28，北京时间）

- 我们想做什么
  - 整理 `zservices/preflight/formal_evidence_summary_service.py` 中 3 个 trader compact 对象：`_build_stock_selection_quality_compact`、`_build_style_fit_shadow_compact`、`_build_held_action_score_compact`。
- 为什么要做
  - 对炒股赚钱来说，formal evidence summary 要稳定展示每个 trader 的选股质量、风格适配和持仓动作评分；三处都重复“遍历 trader 字典、跳过非 dict、调用 row builder”，长期会让某个读板分支漏掉防脏数据逻辑。
- 做完如何判断有没有用
  - 三个 compact 输出字段名和值保持不变；`formal_use_allowed`、Gate（门禁，人话：是否放行下一步的规则）、completion card、正式裁决语义均不变；Docker 窄验证通过。

- 反脑裂调研
  - 使用关键词：`_build_stock_selection_quality_compact`、`_build_style_fit_shadow_compact`、`_build_held_action_score_compact`、`by_trader`、`per_trader`、`formal_use_allowed`、`build_formal_evidence_summary`。
  - 关键命中摘要：三处 compact builder 的重复点只在 trader 字典遍历模板；row builder 仍各自保留字段口径；消费者是 `build_formal_evidence_summary()`、cloud review / rl attribution / review case pack 读板链和目标单测；未命中正式写盘、latest/history 指针、Gate 判定或模型训练参数。
  - 本轮动作：复用既有 row builder，只抽出 `_build_compact_by_trader` 遍历模板；不替换业务字段、不扩展新模块。

- 影响面结论
  - 数据源：`runtime_data/stock_selection_quality_last.json`、style fit shadow report、held action score report；来源不变。
  - 消费者：直接消费者是 `build_formal_evidence_summary()` 返回的 `stock_selection_quality / style_fit_shadow_report / held_action_score_report`；下游消费者包括 cloud review payload、rl attribution、review case pack 和人工复核读板。
  - 直接影响模块：`zservices/preflight/formal_evidence_summary_service.py` 与本治理记录。
  - 间接受影响模块：`tests/unit/test_formal_evidence_summary_service.py`；字段和值不变，影响止于目标验证。
  - 确认不受影响：`formal_*_allowed`、profitability gate 软提醒、completion card、latest/history/manifest、selector registry、RL reward、observation、action、训练参数、交易计划、订单、仓位均不受影响。
  - 需要同步修订：代码与本治理记录；测试断言无需修改；README / PROJECT_CONTRACTS 无需修改，因为正式契约口径未变化。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改变正式信号、订单、仓位、动作提示、候选投影，只减少读板摘要遍历分叉风险）。
  - 不是 `bounded_responsibility_transfer`，因为没有新模块接管证据裁决职责。
  - 不是 `capital_behavior_change`，因为不改变任何交易计划、模型产物或正式裁决。

- 本轮验证命令
  - `git diff --check -- zservices/preflight/formal_evidence_summary_service.py docs/tech_debt_governance.md`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/preflight/formal_evidence_summary_service.py tests/unit/test_formal_evidence_summary_service.py && python -m pytest -q -o addopts='' tests/unit/test_formal_evidence_summary_service.py"`
  - 结果：`git diff --check` 通过；ruff 通过；pytest `27 passed, 1 warning`。warning 为 requests 依赖版本提示，不是本轮业务改动引入。

- 下一步建议
  - 推荐 Top3 第二轮到此收口，先汇总本轮三份脚本的验证结果；继续第三轮前必须重新只读审计，不沿着 helper 抽取惯性继续改。
  - 停止条件：若候选会改变正式读板字段名、`formal_*_allowed`、Gate 语义、completion card、latest/history/manifest 或训练/评估目标，停止低风险治理。

### 风险 4：held action formal candidate examples 样例行治理结果（2026-04-28，北京时间）

- 我们想做什么
  - 在 `zservices/preflight/formal_evidence_summary_service.py` 中抽出 `_build_held_action_formal_candidate_example_rows`，专门构造 `held_action_formal_candidate_evidence.examples` 的最多 3 条展示样例。
- 为什么要做
  - 对炒股赚钱来说，formal evidence summary 要清楚区分“正式放行字段”和“读板样例字段”；把 examples 展示行从长 compact 函数里独立出来，可以降低后续把样例展示误读成 Gate 或 formal_use_allowed 语义的风险。
- 做完如何判断有没有用
  - `examples` 输出字段和值保持不变；`formal_use_allowed`、`formal_candidate_allowed`、H2/H3 Gate、completion card、latest/history/manifest、训练/评估目标和交易行为全部不变；Docker 窄验证通过。

- 当前结构 → 目标结构
  - 当前结构：`_build_held_action_formal_candidate_evidence_compact` 同时负责 totals、by_trader、H2 readiness、examples 展示样例。
  - 目标结构：主 compact 函数继续负责正式摘要结构，examples 样例行由 `_build_held_action_formal_candidate_example_rows` 单独构造。
  - 迁移动线：只抽取展示样例行构造，不改 `examples` 字段名、不改最多 3 条截断规则、不改字段复制口径。

- 影响面结论
  - 数据源：`runtime_data/tmp/held_action_formal_candidate_evidence_last.json` 中的 `examples`。
  - 消费者：直接消费者是 `build_formal_evidence_summary()` 输出中的 `held_action_formal_candidate_evidence.examples`；下游为人工读板、cloud review / review case pack 等只读摘要链。
  - 直接影响模块：`zservices/preflight/formal_evidence_summary_service.py` 与本治理记录。
  - 间接受影响模块：`tests/unit/test_formal_evidence_summary_service.py`；字段和值不变，影响止于目标验证。
  - 确认不受影响：`formal_use_allowed`、`formal_candidate_allowed`、profitability gate 软提醒、H2/H3 Gate、completion card、latest/history/manifest、selector registry、RL reward、observation、action、训练参数、交易计划、订单、仓位均不受影响。
  - 需要同步修订：代码与本治理记录；测试断言无需修改；README / PROJECT_CONTRACTS 无需修改。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改正式信号、订单、仓位、动作提示、候选投影，只减少 formal evidence 展示样例的阅读噪声）。
  - 不是 `bounded_responsibility_transfer`，因为没有新模块接手 held action、Team Gate 或 RL 职责。
  - 不是 `capital_behavior_change`，因为不改变任何正式交易计划、资金暴露或模型产物。

- 本轮验证命令
  - `git diff --check -- zservices/preflight/formal_evidence_summary_service.py docs/tech_debt_governance.md`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/preflight/formal_evidence_summary_service.py tests/unit/test_formal_evidence_summary_service.py && python -m pytest -q -o addopts='' tests/unit/test_formal_evidence_summary_service.py"`

- 下一步建议
  - 推荐 formal evidence compact 暂停继续做小收益拆分，除非发现新的读板误判或字段维护风险。
  - 停止条件：若候选会改变正式读板字段名、`formal_*_allowed`、Gate 语义、completion card、latest/history/manifest 或训练/评估目标，停止低风险治理。

### 风险 4：formal evidence profit path 主损耗读取 helper 治理结果（2026-05-01，北京时间）

- 我们想做什么
  - 在 `zservices/preflight/formal_evidence_summary_service.py` 中收口 `profit_path` 主损耗层读取逻辑，把 `results.loss_layer_summary` 和 `dominant_loss_layers` 提取集中到 `_extract_profit_loss_layer_summary` / `_extract_dominant_loss_layers`。
- 为什么要做
  - 对炒股赚钱来说，`profit_path_diagnostics` 是判断“哪层在吃利润”的只读证据；同一份主损耗层读取规则如果在 compact 摘要和 H2 gate 读板里重复，后续改字段兼容时容易一边漏改，导致人工误判到底是 selector、Team Gate、仓位 sizing 还是执行约束在拖累收益。
- 做完如何判断有没有用
  - `profit_path.dominant_loss_layers` 输出字段和值保持不变；`profit_path_has_dominant_loss_layers` 仍只作为 H2 gate 的 `system_warnings`，不升级为硬 blocker；`formal_*_allowed`、Gate、completion card、latest/history/manifest、训练/评估目标和交易行为全部不变；Docker 窄验证通过。

- 反脑裂调研
  - 使用关键词：`_build_profit_path_compact`、`profit_path`、`dominant_loss_layers`、`loss_layer_summary`、`profit_path_has_dominant_loss_layers`、`build_held_action_same_direction_assist_gate_summary`。
  - 关键命中摘要：`profit_path_diagnostics_last.json` 由 formal evidence summary 只读加载；`_build_profit_path_compact` 输出主损耗层；H2 gate summary 消费同一字段并把主损耗层作为只读 warning；目标测试已有 dominant loss layer advisory 断言；未命中正式写盘、latest/history 指针、Gate 硬阻断或模型训练参数。
  - 本轮动作：只复用既有字段和读取顺序，不替换业务字段、不扩展新模块。

- 影响面结论
  - 数据源：`runtime_data/profit_path_diagnostics_last.json`；本轮不刷新 runtime latest。
  - 消费者：直接消费者是 `build_formal_evidence_summary()` 的 `profit_path` compact 和 `build_held_action_same_direction_assist_gate_summary()` 的只读归因摘要；下游为 formal evidence / review case pack / cloud review 等读板链。
  - 直接影响模块：`zservices/preflight/formal_evidence_summary_service.py` 与本治理记录。
  - 间接受影响模块：`tests/unit/test_formal_evidence_summary_service.py`；字段和值不变，影响止于目标验证。
  - 确认不受影响：正式交易计划、selector registry、RL reward、observation、action、训练参数、manifest schema、latest/history 路径、`formal_*_allowed` 与 Gate 语义均不受影响。
  - 需要同步修订：代码与本治理记录；测试断言无需修改；README / PROJECT_CONTRACTS 无需修改，因为正式契约口径未变化。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改变正式信号、订单、仓位、动作提示、候选投影，只减少 profit path 主损耗层读取分叉风险）。
  - 不是 `bounded_responsibility_transfer`，因为没有新模块接管证据裁决职责。
  - 不是 `capital_behavior_change`，因为不改变任何正式交易计划、资金暴露或模型产物。

- 本轮验证命令
  - `git diff --check -- zservices/preflight/formal_evidence_summary_service.py`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/preflight/formal_evidence_summary_service.py tests/unit/test_formal_evidence_summary_service.py && python -m pytest -q -o addopts='' tests/unit/test_formal_evidence_summary_service.py"`
  - 结果：`git diff --check` 通过；ruff 通过；pytest `28 passed, 1 warning`。warning 为 requests 依赖版本提示，不是本轮业务改动引入。

- 下一步建议
  - 推荐 formal evidence 后续先暂停继续找“小收益”拆分；若继续，必须重新只读审计单个 evidence card，不沿着 helper 抽取惯性继续改。
  - 停止条件：若候选会改变正式读板字段名、`formal_*_allowed`、Gate 语义、completion card、latest/history/manifest 或训练/评估目标，停止低风险治理。

## invisible_mainline_scan 治理记录（2026-04-27，北京时间）

- 我们想做什么
  - 治理 `generate_trading_plan_for_date` 的“隐形主线”风险，让扫描报告不只输出前 20 条样例，而是完整列出可疑调用点并按治理车道分类。
- 为什么要做
  - 对炒股赚钱来说，交易计划一旦被研究脚本、compare 服务、UI 或补洞链路绕开正式入口生成，就可能让 `offline_eval / promotion_evidence / profit_path_diagnostics` 评估的不是同一套计划，最终误判到底是谁在赚钱或亏钱。
- 做完如何判断有没有用
  - `runtime_data/invisible_mainline_scan_last.json` 后续应包含完整 `suspicious_findings`、`summary.suspicious_by_classification`，并继续保留 `suspicious_findings_sample` 兼容旧读法。

- 本轮治理收益
  - 完整性：36 个 suspicious findings 不再只露出 20 个 sample。
  - 降误删风险：`trading_plan_generation_service_modules/*` 内部 runtime-bind 调用被标为 `canonical_internal_runtime_bind`，不得误判为外部第二主线。
  - 降漏判风险：`zui/pages/trading_plan_page.py` 被单独标为 `ui_availability_probe_review_required`，后续必须复核 UI 是否只是可用性检查或正式触发，不得在 UI 内绕过 scheduler 写正式产物。
  - 降混淆风险：离线 compare、生产对齐回放、Team Gate 长窗、计划补洞、RL 训练调度、手工检查工具分到不同治理车道，后续不用把所有命中混成一个大风险。

- 当前分类口径

| 分类 | 含义 | 当前动作 | 停止条件 |
| --- | --- | --- | --- |
| `canonical_internal_runtime_bind` | canonical 交易计划生成模块内部 runtime-bind，用于稳定 monkeypatch / helper 边界 | 保留在 canonical 边界内，不作为外部隐形主线处理 | 若调用从内部 helper 扩散到外部生产链，必须重新分类 |
| `diagnostic_check_tool` | 手工/CI 检查工具调用 | 只允许诊断，不写正式计划链 | 若写 `reports/trader_plans`、官方账本或正式 latest，必须停止 |
| `offline_compare_evidence` | 离线 compare 服务调用 | 只允许生成 compare / sandbox 证据 | 若覆盖正式计划或官方账本，必须停止 |
| `production_aligned_replay` | 生产对齐回放调用 | 必须保持 replay 场景隔离，不覆盖 official offline eval latest | 若污染正式 latest/history，必须停止 |
| `long_window_compare_sandbox` | Team Gate 长窗研究调用 | 必须限制在 sandbox/compare 证据 | 若直接改变正式资金行为，必须停止 |
| `formal_gap_fill_missing_only` | 计划补洞服务调用 | 已治理为 missing-only，只补不存在的计划文件，不覆盖既有历史 | 若未来恢复重写已有计划文件，必须重新进入 review_required |
| `formal_latest_plan_input_consistency_refresh_contract_governed` | RL 训练调度入口为训练前一致性预检刷新正式最新计划根 | 按 `PROJECT_CONTRACTS.md` 契约保留：只允许最新窗口、preflight 留痕、失败 fail-fast；不得补历史或写官方账本 | 若未来扩成历史窗口刷新、latest/history/manifest 写入或官方账本写入，必须重新进入 review_required |
| `ui_availability_probe_review_required` | UI 页面导入计划生成入口 | 优先改成只读能力探测或 scheduler request 边界复核 | 若 UI 直接写正式计划，必须改入口 |

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/preflight/invisible_mainline_scan_service.py tests/unit/zservices/test_invisible_mainline_scan_service.py && python -m pytest -q -o addopts='' tests/unit/zservices/test_invisible_mainline_scan_service.py"`
  - 结果：`2 passed, 1 warning`。
  - 完整扫描 latest 刷新（2026-04-27）：`runtime_data/invisible_mainline_scan_last.json` 已刷新；`summary.suspicious_by_classification.formal_latest_plan_input_consistency_refresh_contract_governed=2`，旧 `training_orchestration_review_required` 未再出现在分类汇总中。

- 当前收口状态（2026-04-27 提交前读板复核）
  - 风险 1 当前状态为 `major_guards_complete_observing`：主要护栏已完成，进入观察状态；不再为了把 suspicious findings 清零而继续编码。
  - 提交前读板复核已刷新 `runtime_data/invisible_mainline_scan_last.json`：`total_findings=67`、`allowed_findings=32`、`suspicious_findings=35`；分类只剩 `canonical_internal_runtime_bind=14`、`diagnostic_check_tool=2`、`formal_gap_fill_missing_only=2`、`formal_latest_plan_input_consistency_refresh_contract_governed=2`、`long_window_compare_sandbox=4`、`offline_compare_evidence=9`、`production_aligned_replay=2`。
  - 未出现 `needs_owner_review`、`ui_availability_probe_review_required`、`training_orchestration_review_required`、`formal_gap_fill_review_required`。

- 下一步建议
  - 推荐暂停风险 1 编码；后续仅在新增未归类入口、旧待审分类回潮，或用户要求提交前/读板对齐时再复核。
  - 备选方案评估：暂不建议现在把训练前刷新迁到隔离目录或正式 request 边界；当前契约已把它限制为最新窗口 preflight 刷新，贸然迁移会改变训练前输入准备行为，需另开完整影响面审计。

- 2026-05-03 只读复核
  - 本轮未刷新 `runtime_data/invisible_mainline_scan_last.json`，只读取现有 latest：`total_findings=70`、`allowed_findings=34`、`suspicious_findings=36`。
  - 当前 suspicious 分类只剩已命名治理车道：`canonical_internal_runtime_bind=15`、`diagnostic_check_tool=2`、`formal_gap_fill_missing_only=2`、`formal_latest_plan_input_consistency_refresh_contract_governed=2`、`long_window_compare_sandbox=4`、`offline_compare_evidence=9`、`production_aligned_replay=2`。
  - 未出现 `needs_owner_review`、`ui_availability_probe_review_required`、`training_orchestration_review_required`、`formal_gap_fill_review_required`。
  - 结论：风险 1 维持 `major_guards_complete_observing`；新增的 `canonical_internal_runtime_bind` 数量变化来自 canonical 交易计划生成模块内部绑定，不作为外部第二主线处理。
  - 下一步：不为清零 suspicious 继续编码；只有新增未归类入口、旧待审分类回潮、或准备提交前需要对齐读板时，再复跑扫描 latest。

### `production_aligned_replay` 生成根护栏治理结果（2026-04-27，北京时间）

- 我们想做什么
  - 给 `rebuild_all_with_current_incumbents` 增加生成根护栏，拒绝把 `generated_plan_root_base` 指向正式 `reports/trader_plans`。
- 为什么要做
  - 对炒股赚钱来说，生产对齐回放如果被外部参数误写到正式历史计划根，后续 `offline_eval / promotion_evidence / profit_path_diagnostics` 可能把研究重建计划当成真实历史计划，误判哪条交易链路真的赚钱。
- 做完如何判断有没有用
  - 误传 `generated_plan_root_base=reports/trader_plans` 时，服务返回 `generated_plan_root_base_points_to_formal_trading_plan_root`，不进入计划生成；合法独立 replay 根继续通过既有隔离测试。

- 当前结构 → 目标结构
  - 当前结构：`production_aligned_replay` 复用正式 `generate_trading_plan_for_date()`，并通过 `effective_plan_root=generated_plan_root_base/<fingerprint>` 隔离 `rebuild_all_with_current_incumbents` 输出。
  - 目标结构：保留复用正式生成主链，但在重建前先拦截正式计划根，避免 replay 生成目录被误配置成 `reports/trader_plans`。
  - 迁移动线：只加参数护栏和单测，不改 CLI 参数、不改 offline_eval schema、不改 runtime latest/history 指针。

- 影响面结论
  - 数据源：`runtime_data/stock_selection_history`、当前 incumbent snapshot、可选历史账户快照、请求参数 `generated_plan_root_base`。
  - 消费者：直接消费者是 production aligned replay 报告、生产对齐回放 UI/CLI；间接消费者是 replay 场景 `profit_path_diagnostics`。
  - 直接影响模块：`zservices/trading/production_aligned_replay_service.py`、`tests/unit/zservices/test_production_aligned_replay_service.py`、本治理记录。
  - 间接受影响模块：`tools/run_production_aligned_replay.py` 行为口径不变；`trading_plan_offline_evaluation_service` 仍只读取 `effective_plan_root`；官方账本不受影响。
  - 确认不受影响：正式 `reports/trader_plans`、官方 `account_events.jsonl`、正式 offline eval latest 默认写入、selector / RL 训练主链均不受影响；本轮没有改它们的输入输出、落盘路径或调度入口。

- 本轮分类判断
  - 属于 `production_aligned_replay` 车道内的 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改正式交易信号、订单、仓位，只加误用防线）。
  - 不是 `capital_behavior_change`（真钱行为变化，人话：会改变正式订单、仓位或资金暴露），因为正常合法 replay 输出不变。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/trading/production_aligned_replay_service.py tools/run_production_aligned_replay.py tests/unit/zservices/test_production_aligned_replay_service.py && python -m pytest -q -o addopts='' tests/unit/zservices/test_production_aligned_replay_service.py"`
  - 结果：`12 passed, 1 warning`，ruff 通过。
  - `git diff --check`：通过。

- 下一步建议
  - 推荐继续风险 1 的下一小批：只读审计 `long_window_compare_sandbox` 的 1 个对象，确认 sandbox 根、offline_eval 写法、官方账本边界。
  - 备选方案：若继续围绕 replay，可只读复核 UI 发起生产对齐回放时是否默认要求研究类任务传独立 `runtime_channel`。
  - 停止条件：若下一对象无法证明不会污染正式计划历史、官方账本或正式 latest/history/manifest，停止编码，只输出影响面审计。

### `production_aligned_replay` research runtime_channel latest 护栏治理结果（2026-05-03，北京时间）

- 我们想做什么
  - 补强 `runtime_channel != official` 时的 latest 护栏：研究回放即使误传 `write_last=True` 或 `refresh_derived=True`，也不得覆盖正式 `trading_plan_offline_eval_last.json`、`promotion_evidence_last.json` 等全局 latest。
- 为什么要做
  - 对炒股赚钱来说，研究回放可以帮开发补证据，但不能把研究成绩单写成正式生产证据；否则 UI、晋级建议或人工复盘可能把研究窗口误读成真钱主链表现。
- 做完如何判断有没有用
  - research channel 下调用 offline_eval 时 `write_last=False`；`refresh_derived` 返回 `skipped/research_runtime_channel_cannot_refresh_official_derived_reports`，不执行全局 derived 刷新；official channel 原能力不变。

- 当前结构 → 目标结构
  - 当前结构：`runtime_channel` 已隔离 replay 自己的 runtime / lock / last / history，且 research channel 的 `profit_path_diagnostics` 不写 global last；但 `write_last` 与 `refresh_derived` 仍可能透传到正式全局 latest。
  - 目标结构：保留 official 通道的显式写 latest 能力；research 通道只写隔离 replay 产物和 scene 证据，不覆盖 official offline_eval / promotion / weekly review latest。
  - 迁移动线：只在 `production_aligned_replay_service.py` 内加条件护栏，并补单测；不改 CLI 参数、不改 request schema、不改正式主链调度入口。

- 影响面结论
  - 数据源：请求参数 `runtime_channel/write_last/refresh_derived/write_reports`、历史计划或隔离回放计划根、正式 offline_eval / promotion 派生服务。
  - 消费者：直接消费者是 production aligned replay CLI/UI 与回放报告；间接消费者是 UI/readboard 读取的 official latest、promotion_evidence、profit_path diagnostics 场景 latest。
  - 直接影响模块：`zservices/trading/production_aligned_replay_service.py`、`tests/unit/zservices/test_production_aligned_replay_service.py`、本治理记录。
  - 间接受影响模块：`tools/run_production_aligned_replay.py` 参数保持不变；`trading_plan_offline_evaluation_service` 仍按传入 `write_last` 工作；promotion/weekly review 不再被 research channel 间接触发。
  - 确认不受影响：正式 `reports/trader_plans`、官方 `runtime_data/accounting/account_events.jsonl`、signals/orders/target_position/seat_action_mode、selector / RL 训练主链均不受影响；本轮不改交易行为字段和模型训练语义。

- 本轮分类判断
  - 属于 `readonly_or_zero_behavior`（只读或零行为治理，人话：只防研究证据污染正式 latest，不改变正式交易计划或订单）。
  - 不是 `capital_behavior_change`，因为不改变资金、订单、仓位、正式裁决、reward、observation、action、label、target。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/trading/production_aligned_replay_service.py tools/run_production_aligned_replay.py tests/unit/zservices/test_production_aligned_replay_service.py"`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/unit/zservices/test_production_aligned_replay_service.py"`
  - 结果：ruff 通过；`15 passed, 1 warning`。

- 下一步建议
  - 推荐将 `production_aligned_replay` 标记为“保留 + 继续观察”：核心隔离已有代码与测试支撑，本轮补齐 research channel latest 防污染护栏。
  - 备选方案：若后续 UI/调度层仍出现 research 任务默认走 `official` 通道，再单独审计 UI 发起参数，不在服务层新增复杂流程。
  - 停止条件：除非出现新的路径可覆盖 `reports/trader_plans`、official latest/history/manifest 或官方账本，否则不继续围绕 replay 编码。

### `long_window_compare_sandbox` sandbox_root 护栏治理结果（2026-04-27，北京时间）

- 我们想做什么
  - 给 `zservices/trading/team_gate_long_window_compare_service.py` 的 `sandbox_root` 增加最小护栏，拒绝把 Team Gate 长窗研究目录指向正式交易计划根或正式账本根。
- 为什么要做
  - 对炒股赚钱来说，长窗 Team Gate 研究如果被误写到 `reports/trader_plans` 或 `runtime_data/accounting`，后续 `offline_eval / profit_path_diagnostics / account_events` 可能把研究产物误读成正式交易事实，导致判断“哪条链路真赚钱”失真。
- 做完如何判断有没有用
  - 误传 `sandbox_root=reports/trader_plans`、`reports/trader_plans/subdir` 或 `runtime_data/accounting` 时，服务返回 `sandbox_root_points_to_formal_root`，不创建目录、不进入计划生成；合法 `temp/team_gate_apply_18m/...` sandbox 继续按原路径写研究产物。

- 当前结构 → 目标结构
  - 当前结构：`team_gate_long_window_compare` 复用正式 `generate_trading_plan_for_date()` 生成长窗研究计划，但通过 `sandbox_root/runtime_data/experiments/team_gate_apply_18m/...` 隔离产物。
  - 目标结构：保留复用正式生成能力和现有 sandbox 目录结构，只在入口创建目录前拦截正式根误传。
  - 迁移动线：只加入口校验 helper 和单测，不改 request schema、CLI 参数、scheduler handler、offline_eval 写法、paper replay 写法、latest/history/manifest。

- 影响面结论
  - 数据源：请求参数 `sandbox_root/months/end_date/trader_types/mode/resume/request_*`、正式 stock selection 历史快照、本地行情与交易日历、sandbox 内中间产物。
  - 消费者：直接消费者是 Team Gate 长窗 `final_summary.json`、scheduler 任务 metadata、CLI/运维补跑；间接消费者是 `profit_path_diagnostics` 的 `team_gate_long_window_compare` 场景读板。
  - 直接影响模块：`zservices/trading/team_gate_long_window_compare_service.py`、`tests/unit/zservices/test_team_gate_long_window_compare_service.py`、本治理记录。
  - 间接受影响模块：`zservices/jobs/data_update_scheduler/*` 与 `tools/submit_team_gate_long_window_compare_request.py` 仍只透传既有字段；本轮不改协议，只靠现有测试确认不漂移。
  - 确认不受影响：正式 `reports/trader_plans`、官方 `runtime_data/accounting/account_events.jsonl`、正式 `trading_plan_offline_eval_last.json`、selector / RL 训练主链均不受影响；本轮没有改它们的输入输出、落盘路径或调度入口。

- 本轮分类判断
  - 属于 `long_window_compare_sandbox` 车道内的 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改正式交易信号、订单、仓位，只加误用防线）。
  - 不是 `capital_behavior_change`（真钱行为变化，人话：会改变正式订单、仓位或资金暴露），因为合法 sandbox 的研究输出语义不变。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/trading/team_gate_long_window_compare_service.py tests/unit/zservices/test_team_gate_long_window_compare_service.py tests/unit/zservices/jobs/test_scheduler_team_gate_long_window_compare_task.py tests/tools/test_submit_team_gate_long_window_compare_request.py && python -m pytest -q -o addopts='' tests/unit/zservices/test_team_gate_long_window_compare_service.py tests/unit/zservices/jobs/test_scheduler_team_gate_long_window_compare_task.py tests/tools/test_submit_team_gate_long_window_compare_request.py"`
  - `git diff --check`

- 下一步建议
  - 推荐继续风险 1 的下一小批：单独审计 offline_compare_evidence 共同的外部 plan root 覆盖风险，先只读确认是否值得抽统一护栏。
  - 备选方案：准备提交前复跑 `invisible_mainline_scan` latest，但不要在普通开发节奏里刷新 runtime latest。
  - 停止条件：若下一批无法证明合法 compare/sandbox 输出不受影响，或会触碰正式 latest/history/manifest，停止编码，只输出影响面审计。

### `offline_compare_evidence / phase0_offline_compare` plan root 护栏治理结果（2026-04-27，北京时间）

- 我们想做什么
  - 先从 4 个 `offline_compare_evidence` 对象中选择最小对象 `zservices/trading/phase0_offline_compare_service.py`，给 `plan_root_off/on` 增加正式根护栏。
- 为什么要做
  - 对炒股赚钱来说，Phase0 离线对照只是研究“分批/仓位 cap 是否更稳”的证据；如果外部参数把计划根误传成 `reports/trader_plans` 或 `runtime_data/accounting`，后续 `offline_eval / profit_path_diagnostics / account_events` 可能把研究计划误读成正式交易事实。
- 做完如何判断有没有用
  - 误传 `plan_root_off=reports/trader_plans` 或 `plan_root_on=runtime_data/accounting/...` 时，服务返回 `phase0_compare_plan_root_points_to_formal_root`，不创建目录、不进入日历和计划生成；默认 `reports/phase0_compare/plans_off|plans_on` 继续保留。

- 当前结构 → 目标结构
  - 当前结构：4 个 offline compare 服务默认写各自 `reports/*_compare/...` 根，`offline_eval` 调用均为 `write=False`，但参数允许外部覆盖 plan root。
  - 目标结构：本批只处理 `phase0_offline_compare` 1 个对象，先证明“正式计划根 / 正式账本根”护栏不会影响合法 compare 根；其他 3 个对象后续单独立批。
  - 迁移动线：只加 `phase0_offline_compare` 入口校验 helper 和单测，不改 CLI 参数、不改 request schema、不改 `OUT_LAST/OUT_HIST_DIR`、不改 offline_eval 写法。

- 影响面结论
  - 数据源：请求参数 `window_end/eval_horizon_trading_days/snapshot_root/plan_root_off/plan_root_on/overwrite_plans/max_trade_fraction_per_day`、`runtime_data/stock_selection_history` 快照、本地交易日历。
  - 消费者：直接消费者是 `runtime_data/phase0_offline_compare_last.json` 与 history、scheduler/运维触发的 Phase0 对照任务；间接消费者是技术债治理读板和后续人工判断 Phase0 是否值得继续。
  - 直接影响模块：`zservices/trading/phase0_offline_compare_service.py`、`tests/unit/zservices/test_phase0_offline_compare_service.py`、本治理记录。
  - 间接受影响模块：`task_request_inbox` 和 scheduler handler 仍只透传既有字段；本轮不改协议，不改调度入口。
  - 确认不受影响：正式 `reports/trader_plans`、官方 `runtime_data/accounting/account_events.jsonl`、正式 `trading_plan_offline_eval_last.json`、selector / RL 训练主链均不受影响；本轮只拦截危险 plan root。

- 本轮分类判断
  - 属于 `offline_compare_evidence` 车道内的 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改正式交易信号、订单、仓位，只加误用防线）。
  - 不是 `capital_behavior_change`（真钱行为变化，人话：会改变正式订单、仓位或资金暴露），因为合法 compare 输出语义不变。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/trading/phase0_offline_compare_service.py tests/unit/zservices/test_phase0_offline_compare_service.py tests/unit/zservices/test_task_request_inbox.py && python -m pytest -q -o addopts='' tests/unit/zservices/test_phase0_offline_compare_service.py tests/unit/zservices/test_task_request_inbox.py -k 'phase0_offline_compare or task_request_inbox_accepts_phase0_offline_compare'"`
  - `git diff --check`

- 下一步建议
  - 推荐继续风险 1 的下一小批：按同一护栏口径处理 `exit_policy_offline_compare_service.py`，因为它也直接暴露 `plan_root_off/on`，但有 batch/cache 分支，需要单独审计。
  - 备选方案：等 2-3 个对象护栏稳定后，再评估是否抽共享 helper；当前不建议马上抽，避免一次改 4 条 compare 链。
  - 停止条件：若下一对象存在 batch/cache 分支导致合法 compare 根是否受影响说不清，停止编码，只补只读审计记录。

### `offline_compare_evidence / exit_policy_offline_compare` plan root 护栏治理结果（2026-04-27，北京时间）

- 我们想做什么
  - 单独治理 `zservices/trading/exit_policy_offline_compare_service.py`，给 `plan_root_off/on` 增加正式根护栏。
- 为什么要做
  - 对炒股赚钱来说，ExitPolicy 离线对照只是研究“卖出/减仓策略是否改善收益、回撤和交易次数”的证据；如果外部参数把计划根误传成 `reports/trader_plans` 或 `runtime_data/accounting`，后续 `offline_eval / profit_path_diagnostics / account_events` 可能把研究计划误读成正式交易事实。
- 做完如何判断有没有用
  - 误传 `plan_root_off=reports/trader_plans` 或 `plan_root_on=runtime_data/accounting/...` 时，服务返回 `exit_policy_compare_plan_root_points_to_formal_root`，不创建目录、不进入日历和计划生成；默认 `reports/exit_policy_compare/plans_off|plans_on` 以及 batch 自动隔离根继续保留。

- 当前结构 → 目标结构
  - 当前结构：`exit_policy_offline_compare` 默认写 `reports/exit_policy_compare/...`，batch 模式会按指纹分流到 `baseline_* / batch_*` 根；`offline_eval` 调用均为 `write=False`，但 CLI / request / service 参数允许外部覆盖 plan root。
  - 目标结构：本批只处理 `exit_policy_offline_compare` 1 个对象，在进入日历、生成计划、offline_eval 与 off-branch cache 前先拦截正式计划根和正式账本根。
  - 迁移动线：只加 `exit_policy_offline_compare` 入口校验 helper 和单测，不改 CLI 参数、不改 request schema、不改 `OUT_LAST/OUT_BATCH_LAST/OUT_HIST_DIR`、不改 batch 指纹根和 cache 语义。

- 影响面结论
  - 数据源：请求参数 `window_end/window_ends/window_ends_file/eval_horizon_trading_days/exit_policy_horizon_days/snapshot_root/plan_root_off/plan_root_on/overwrite_plans/resume/continue_on_error`、`runtime_data/stock_selection_history`、`runtime_data/trading_plan_offline_eval_history`、`runtime_data/score_return_calibration_last.json`、本地交易日历。
  - 消费者：直接消费者是 `runtime_data/exit_policy_offline_compare_last.json`、batch last/history、scheduler metadata、CLI/运维触发的 ExitPolicy 对照任务；间接消费者是技术债治理读板和后续人工判断 ExitPolicy 是否值得继续。
  - 直接影响模块：`zservices/trading/exit_policy_offline_compare_service.py`、`tests/unit/zservices/test_exit_policy_offline_compare_service.py`、本治理记录。
  - 间接受影响模块：`task_request_inbox`、scheduler handler 和 `tools/submit_exit_policy_offline_compare_request.py` 仍只透传既有字段；本轮不改协议，不改调度入口。
  - 确认不受影响：正式 `reports/trader_plans`、官方 `runtime_data/accounting/account_events.jsonl`、正式 `trading_plan_offline_eval_last.json`、selector / RL 训练主链均不受影响；本轮只拦截危险 plan root。

- 本轮分类判断
  - 属于 `offline_compare_evidence` 车道内的 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改正式交易信号、订单、仓位，只加误用防线）。
  - 不是 `capital_behavior_change`（真钱行为变化，人话：会改变正式订单、仓位或资金暴露），因为合法 compare 输出语义不变。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/trading/exit_policy_offline_compare_service.py tests/unit/zservices/test_exit_policy_offline_compare_service.py tests/tools/test_exit_policy_compare_helpers.py tests/unit/zservices/jobs/test_scheduler_exit_policy_offline_compare_task.py && python -m pytest -q -o addopts='' tests/unit/zservices/test_exit_policy_offline_compare_service.py tests/tools/test_exit_policy_compare_helpers.py tests/unit/zservices/jobs/test_scheduler_exit_policy_offline_compare_task.py"`
  - `git diff --check`

- 下一步建议
  - 推荐继续风险 1 的下一小批：只读审计 `max_position_size_offline_compare_service.py` 或 `position_sizing_mode_offline_compare_service.py` 中 1 个对象的 plan root 覆盖风险。
  - 备选方案：等剩余 1-2 个对象完成后，再评估是否抽共享 helper；当前仍不建议马上抽。
  - 停止条件：若下一对象存在多根、多模式或缓存复用导致合法 compare 根是否受影响说不清，停止编码，只补只读审计记录。

### `offline_compare_evidence / max_position_size_offline_compare` plan root 护栏治理结果（2026-04-27，北京时间）

- 我们想做什么
  - 单独治理 `zservices/trading/max_position_size_offline_compare_service.py`，给 `plan_root_prefix` 增加正式根护栏。
- 为什么要做
  - 对炒股赚钱来说，单票仓位上限对照只是研究“上限从 10% 提到更高，是否真的提高收益而不是放大回撤”的证据；如果外部参数把前缀根误传成 `reports/trader_plans` 或 `runtime_data/accounting`，所有 `cap_*` 档位计划都可能污染正式计划或账本附近目录。
- 做完如何判断有没有用
  - 误传 `plan_root_prefix=reports/trader_plans` 或 `runtime_data/accounting/...` 时，服务返回 `max_position_size_compare_plan_root_prefix_points_to_formal_root`，不创建目录、不进入日历和计划生成；默认 `reports/max_position_size_compare/cap_*` 继续保留。

- 当前结构 → 目标结构
  - 当前结构：`max_position_size_offline_compare` 默认从 `plan_root_prefix` 派生多个 `cap_*` 计划根；batch 模式会预生成所有窗口和所有档位计划；CLI / request / service 参数允许外部覆盖 `plan_root_prefix`。
  - 目标结构：本批只处理 `max_position_size_offline_compare` 1 个对象，在进入日历、batch 预生成、单窗生成、offline_eval 与 off-eval cache 前先拦截正式计划根和正式账本根。
  - 迁移动线：只加 `max_position_size_offline_compare` 入口校验 helper 和单测，不改 CLI 参数、不改 request schema、不改 `OUT_LAST/OUT_BATCH_LAST/OUT_HIST_DIR`、不改 batch 与 cache 语义。

- 影响面结论
  - 数据源：请求参数 `window_end/window_ends/window_ends_file/eval_horizon_trading_days/snapshot_root/plan_root_prefix/position_sizes/position_sizing_mode_requested/apply_mode/overwrite_plans/resume/continue_on_error/max_trade_fraction_per_day/require_evidence`、`runtime_data/stock_selection_history`、`runtime_data/score_return_calibration_last.json`、`runtime_data/position_sizing_posterior_last.json`、本地交易日历。
  - 消费者：直接消费者是 `runtime_data/max_position_size_offline_compare_last.json`、batch last/history、scheduler metadata、CLI/运维触发的单票仓位上限对照任务；间接消费者是技术债治理读板和后续人工判断仓位上限是否值得调整。
  - 直接影响模块：`zservices/trading/max_position_size_offline_compare_service.py`、`tests/unit/zservices/test_max_position_size_offline_compare_service.py`、本治理记录。
  - 间接受影响模块：`task_request_inbox`、scheduler handler 和 `tools/submit_max_position_size_offline_compare_request.py` 仍只透传既有字段；本轮不改协议，不改调度入口。
  - 确认不受影响：正式 `reports/trader_plans`、官方 `runtime_data/accounting/account_events.jsonl`、正式 `trading_plan_offline_eval_last.json`、selector / RL 训练主链均不受影响；本轮只拦截危险 plan root prefix。

- 本轮分类判断
  - 属于 `offline_compare_evidence` 车道内的 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改正式交易信号、订单、仓位，只加误用防线）。
  - 不是 `capital_behavior_change`（真钱行为变化，人话：会改变正式订单、仓位或资金暴露），因为合法 compare 输出语义不变。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/trading/max_position_size_offline_compare_service.py tests/unit/zservices/test_max_position_size_offline_compare_service.py tests/tools/test_max_position_size_compare_helpers.py tests/unit/zservices/jobs/test_scheduler_max_position_size_offline_compare_task.py && python -m pytest -q -o addopts='' tests/unit/zservices/test_max_position_size_offline_compare_service.py tests/tools/test_max_position_size_compare_helpers.py tests/unit/zservices/jobs/test_scheduler_max_position_size_offline_compare_task.py"`
  - `git diff --check`

- 下一步建议
  - 推荐继续风险 1 的下一小批：只读审计剩余 `position_sizing_mode_offline_compare_service.py`，确认它的 `plan_root_a/b` 或 batch 分支是否同样需要护栏。
  - 备选方案：完成剩余对象后再评估共享 helper；当前仍不建议为了整齐提前抽象。
  - 停止条件：若剩余对象的合法输出根、cache 复用或正式消费者影响说不清，停止编码，只补审计记录。

### `offline_compare_evidence / position_sizing_mode_offline_compare` plan root 护栏治理结果（2026-04-27，北京时间）

- 我们想做什么
  - 单独治理 `zservices/trading/position_sizing_mode_offline_compare_service.py`，给 `plan_root_a/b` 增加正式根护栏。
- 为什么要做
  - 对炒股赚钱来说，仓位模式 A/B 对照只是研究 `kelly_cap_only` 和 `bayes_kelly` 哪个更稳、更赚钱的证据；如果外部参数把 A/B 计划根误传成 `reports/trader_plans` 或 `runtime_data/accounting`，后续赚钱诊断可能把研究计划误当成正式交易事实。
- 做完如何判断有没有用
  - 误传 `plan_root_a=reports/trader_plans` 或 `plan_root_b=runtime_data/accounting/...` 时，服务返回 `position_sizing_mode_compare_plan_root_points_to_formal_root`，不创建目录、不进入日历和计划生成；默认 `reports/position_sizing_mode_compare/plans_a|plans_b` 继续保留。

- 当前结构 → 目标结构
  - 当前结构：`position_sizing_mode_offline_compare` 默认写 `reports/position_sizing_mode_compare/plans_a|plans_b`，batch 模式会预生成 A/B 两套重叠窗口计划；CLI / request / service 参数允许外部覆盖 `plan_root_a/b`。
  - 目标结构：本批只处理 `position_sizing_mode_offline_compare` 1 个对象，在进入日历、batch 预生成、单窗生成、offline_eval 与 off-eval cache 前先拦截正式计划根和正式账本根。
  - 迁移动线：只加 `position_sizing_mode_offline_compare` 入口校验 helper 和单测，不改 CLI 参数、不改 request schema、不改 `OUT_LAST/OUT_BATCH_LAST/OUT_HIST_DIR`、不改 batch 与 cache 语义。

- 影响面结论
  - 数据源：请求参数 `window_end/window_ends/window_ends_file/eval_horizon_trading_days/snapshot_root/plan_root_a/plan_root_b/mode_a/mode_b/apply_mode/overwrite_plans/resume/continue_on_error/max_trade_fraction_per_day/require_evidence`、`runtime_data/stock_selection_history`、`runtime_data/score_return_calibration_last.json`、`runtime_data/position_sizing_posterior_last.json`、本地交易日历。
  - 消费者：直接消费者是 `runtime_data/position_sizing_mode_offline_compare_last.json`、batch last/history、scheduler metadata、CLI/运维触发的仓位模式对照任务；间接消费者是 weekly governance review、position sizing rootcause 工具和后续人工判断 `bayes_kelly` 是否值得推进。
  - 直接影响模块：`zservices/trading/position_sizing_mode_offline_compare_service.py`、`tests/unit/zservices/test_position_sizing_mode_offline_compare_service.py`、本治理记录。
  - 间接受影响模块：`task_request_inbox`、scheduler handler、`tools/submit_position_sizing_mode_offline_compare_request.py`、`tools/diagnostics/position_sizing_rootcause_report.py` 仍按既有字段读写；本轮不改协议，不改调度入口。
  - 确认不受影响：正式 `reports/trader_plans`、官方 `runtime_data/accounting/account_events.jsonl`、正式 `trading_plan_offline_eval_last.json`、selector / RL 训练主链均不受影响；本轮只拦截危险 plan root。

- 本轮分类判断
  - 属于 `offline_compare_evidence` 车道内的 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改正式交易信号、订单、仓位，只加误用防线）。
  - 不是 `capital_behavior_change`（真钱行为变化，人话：会改变正式订单、仓位或资金暴露），因为合法 compare 输出语义不变。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/trading/position_sizing_mode_offline_compare_service.py tests/unit/zservices/test_position_sizing_mode_offline_compare_service.py tests/unit/zservices/jobs/test_scheduler_position_sizing_mode_offline_compare_task.py && python -m pytest -q -o addopts='' tests/unit/zservices/test_position_sizing_mode_offline_compare_service.py tests/unit/zservices/jobs/test_scheduler_position_sizing_mode_offline_compare_task.py"`
  - `git diff --check`

- 下一步建议
  - 推荐短暂停在风险 1 的 offline_compare 护栏批次，先做一次只读总复核：确认 4 个 offline_compare 对象的护栏状态、剩余 suspicious_findings 是否仍需要单对象治理。
  - 备选方案：若继续编码，先只读审计 `diagnostic_check_tool` 车道里的 `tools/checks/check_position_sizing_auto_once.py`，不要直接改。
  - 停止条件：若下一步需要刷新 `runtime_data/invisible_mainline_scan_last.json`，必须等准备提交或用户明确要求对齐读板；普通开发节奏不刷新 runtime latest。

### `diagnostic_check_tool / check_position_sizing_auto_once` out_root 护栏治理结果（2026-04-27，北京时间）

- 我们想做什么
  - 单独治理 `tools/checks/check_position_sizing_auto_once.py`，给 `--out-root` 增加正式根护栏。
- 为什么要做
  - 对炒股赚钱来说，这个工具只应该生成 PositionSizing auto 生效验证证据；如果外部参数把输出根误传成 `reports/trader_plans` 或 `runtime_data/accounting`，后续赚钱诊断可能把诊断计划误当成正式交易事实或官方账本附近的可信事实。
- 做完如何判断有没有用
  - 误传 `--out-root reports/trader_plans` 或 `--out-root runtime_data/accounting/...` 时，工具在创建目录和生成计划前退出，reason 为 `position_sizing_auto_check_out_root_points_to_formal_root`；默认 `reports/verify_position_sizing_auto` 隔离输出继续可用。

- 当前结构 → 目标结构
  - 当前结构：`check_position_sizing_auto_once` 调用正式 `generate_trading_plan_for_date()` 生成单日验证计划，默认写 `reports/verify_position_sizing_auto/<date>/<run_id>/trading_plan_default.json`，并在同日目录写 `verify_position_sizing_auto_last.json` 与 run_id 摘要。
  - 目标结构：保留诊断工具与默认隔离输出，只在 `out_root` 指向正式交易计划根或正式账本根及其子目录时提前拒绝。
  - 迁移动线：只加 `out_root` 护栏 helper 和单测，不改 CLI 参数名、不改默认输出根、不改计划生成配置、不改 runtime latest/history/manifest。

- 影响面结论
  - 数据源：命令参数 `as_of_date/selection_snapshot_path/out_root/apply_mode`、`runtime_data/stock_selection_history/<date>_stock_selection_by_trader.json`、显式 `TradingPlanGenerationConfig.position_sizing_*_override` 覆盖字段（已替代旧 `TRADING_PLAN_POSITION_SIZING_*` 本进程环境变量旁路）。
  - 消费者：直接消费者是人工/CI 诊断输出 `reports/verify_position_sizing_auto/...` 与 README 生效验证说明；诊断消费者是 `invisible_mainline_scan`。
  - 直接影响模块：`tools/checks/check_position_sizing_auto_once.py`、`tests/tools/test_check_position_sizing_auto_once.py`、本治理记录。
  - 间接受影响模块：`generate_trading_plan_for_date()` 合法默认调用不变；正式 scheduler、正式 `reports/trader_plans`、官方 `runtime_data/accounting/account_events.jsonl`、offline_eval、promotion_evidence、profit_path_diagnostics 均不受影响。
  - 确认不受影响：selector / RL 训练主链、reward、observation、action、label、正式 latest/history/manifest 均不受影响；本轮只拦截危险诊断输出根。

- 本轮分类判断
  - 属于 `diagnostic_check_tool` 车道内的 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改正式交易信号、订单、仓位，只加误用防线）。
  - 不是 `capital_behavior_change`（真钱行为变化，人话：会改变正式订单、仓位或资金暴露），因为合法默认验证输出语义不变。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/checks/check_position_sizing_auto_once.py tests/tools/test_check_position_sizing_auto_once.py && python -m py_compile tools/checks/check_position_sizing_auto_once.py tests/tools/test_check_position_sizing_auto_once.py && python -m pytest -q -o addopts='' tests/tools/test_check_position_sizing_auto_once.py"`
  - 结果：`3 passed, 1 warning`；warning 是 requests 依赖版本提示，不是本轮逻辑失败。

- 下一步建议
  - 推荐继续只读复核剩余 `diagnostic_check_tool` 车道是否还有第二个独立对象；若没有，就回到风险 1 总复核，判断是否可以暂停风险 1 编码。
  - 备选方案：准备提交前按用户要求再刷新 `runtime_data/invisible_mainline_scan_last.json` 对齐读板；普通开发节奏不刷新 runtime latest。
  - 停止条件：若下一对象只是扫描分类残留但无法证明会污染正式计划、官方账本或正式 latest/history/manifest，停止编码，只补只读审计结论。

### `diagnostic_check_tool / run_trading_plan_risk_obs` out_root 护栏治理结果（2026-05-03，北京时间）

- 我们想做什么
  - 单独治理 `tools/checks/run_trading_plan_risk_obs.py`，给 `--out-root` 增加正式根护栏。
- 为什么要做
  - 对炒股赚钱来说，这个工具只应该生成风险观察诊断计划；如果外部参数把输出根误传成 `reports/trader_plans` 或 `runtime_data/accounting`，后续赚钱诊断或人工清理可能把诊断计划误当成正式交易事实或官方账本附近的可信事实。
- 做完如何判断有没有用
  - 误传 `--out-root reports/trader_plans` 或 `--out-root runtime_data/accounting/...` 时，工具在创建目录、写账本和生成计划前退出，reason 为 `trading_plan_risk_obs_out_root_points_to_formal_root`；默认 `reports/trader_plans_risk_obs` 与 `runtime_data/test_unified` 隔离输出继续可用。

- 当前结构 → 目标结构
  - 当前结构：`run_trading_plan_risk_obs` 通过本地测试账本构造 `account_config`，调用正式 `generate_trading_plan_for_date()` 生成 OK/loss 两组诊断计划，默认写 `reports/trader_plans_risk_obs/<date>/<ok|loss>/trading_plan_default.json`。
  - 目标结构：保留诊断工具与默认隔离输出，只在 `out_root` 指向正式交易计划根或正式账本根及其子目录时提前拒绝。
  - 迁移动线：只加 `out_root` 护栏 helper 和单测，不改 CLI 参数名、不改默认输出根、不改计划生成配置、不改 runtime latest/history/manifest。

- 影响面结论
  - 数据源：命令参数 `as_of_date/selection_history_path/selection_latest_path/out_root/run_id/initial_cash/withdraw`、本地隔离账本 `runtime_data/test_unified/accounting_risk_obs/...`、选股快照。
  - 消费者：直接消费者是人工/CI 诊断输出 `reports/trader_plans_risk_obs/...` 与 `risk_obs_summary*.json`；诊断消费者是 `invisible_mainline_scan`。
  - 直接影响模块：`tools/checks/run_trading_plan_risk_obs.py`、`tests/tools/test_run_trading_plan_risk_obs.py`、本治理记录。
  - 间接受影响模块：`generate_trading_plan_for_date()` 合法默认调用不变；正式 scheduler、正式 `reports/trader_plans`、官方 `runtime_data/accounting/account_events.jsonl`、offline_eval、promotion_evidence、profit_path_diagnostics 均不受影响。
  - 确认不受影响：selector / RL 训练主链、reward、observation、action、label、target、signals、orders、target_position、seat_action_mode、正式 latest/history/manifest 均不受影响；本轮只拦截危险诊断输出根。

- 本轮分类判断
  - 属于 `diagnostic_check_tool` 车道内的 `readonly_or_zero_behavior`（只读或零行为清理，人话：不改正式交易信号、订单、仓位，只加误用防线）。
  - 不是 `capital_behavior_change`（真钱行为变化，人话：会改变正式订单、仓位或资金暴露），因为合法默认验证输出语义不变。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/checks/run_trading_plan_risk_obs.py tests/tools/test_run_trading_plan_risk_obs.py tests/tools/test_check_position_sizing_auto_once.py"`
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/tools/test_run_trading_plan_risk_obs.py tests/tools/test_check_position_sizing_auto_once.py"`
  - 结果：`ruff` 通过；`5 passed, 1 warning`；warning 是 requests 依赖版本提示，不是本轮逻辑失败。

- 下一步建议
  - 推荐方案（最省心）：把 `diagnostic_check_tool` 车道判定为两项工具护栏已覆盖，进入 `generate_trading_plan_for_date direct callers` 总复核结论，不为 suspicious 清零继续编码。
  - 备选方案（更强但更复杂）：准备提交前按用户要求再刷新 `runtime_data/invisible_mainline_scan_last.json` 对齐读板；普通开发节奏不刷新 runtime latest。
  - 停止条件：若下一对象只是扫描分类残留但无法证明会污染正式计划、官方账本或正式 latest/history/manifest，停止编码，只补只读审计结论。

### `generate_trading_plan_for_date` direct callers 总复核收口（2026-05-03，北京时间）

- 我们想做什么
  - 总复核直接调用 `generate_trading_plan_for_date()` 的对象是否都落在正式 / missing-only / replay / compare / diagnostic / test 白名单。
- 为什么要做
  - 对炒股赚钱来说，正式计划根、官方账本、offline_eval、promotion_evidence、profit_path_diagnostics 必须围绕同一套可审计交易事实；研究、诊断、compare 可以复用正式生成函数，但不能把产物写成正式生产结论。
- 做完如何判断有没有用
  - 没有 `needs_owner_review` 或旧 `*_review_required` 回潮；每个非测试 direct caller 都有明确身份、输出根边界、是否写 latest/history/manifest、以及停止条件。

- 只读检索结论
  - 正式入口：`zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py`，允许写 `reports/trader_plans`，仍是 scheduler 正式计划导出主链。
  - 正式最新窗口训练预检：`tools/run_rl_training_from_schedule.py`，分类为 `formal_latest_plan_input_consistency_refresh_contract_governed`，只允许最新窗口 preflight 留痕和 fail-fast，不得补历史或写官方账本。
  - missing-only 补缺：`zservices/trading/trading_plan_backfill_service.py`，分类为 `formal_gap_fill_missing_only`，只补不存在的 trader plan，不覆盖已有历史。
  - replay：`zservices/trading/production_aligned_replay_service.py`，已有 generated plan root 与 research latest 护栏。
  - long-window compare：`zservices/trading/team_gate_long_window_compare_service.py`，已有 sandbox root 护栏，offline_eval `write=False/write_last=False/write_history=False`。
  - offline compare：`phase0 / exit_policy / max_position_size / position_sizing_mode` 四类服务均已有正式计划根 / accounting 根拒绝护栏，offline_eval 不写 global latest。
  - diagnostic：`tools/checks/check_position_sizing_auto_once.py` 与 `tools/checks/run_trading_plan_risk_obs.py` 均已有 `out_root` 正式根护栏。
  - UI：`zui/pages/trading_plan_page.py` 只提交 `task_request_inbox` 的 `trader_plan_export` 请求，不在 UI 进程内直接调用生成函数写计划。
  - 测试：`tests/**` 命中只作单元/契约/边界保护，不作为生产调用处理。

- 当前状态
  - 本轮未刷新 `runtime_data/invisible_mainline_scan_last.json`；现有 latest 仍为 `total_findings=70`、`allowed_findings=34`、`suspicious_findings=36`。
  - suspicious 分类仍只剩已命名治理车道：`canonical_internal_runtime_bind=15`、`diagnostic_check_tool=2`、`formal_gap_fill_missing_only=2`、`formal_latest_plan_input_consistency_refresh_contract_governed=2`、`long_window_compare_sandbox=4`、`offline_compare_evidence=9`、`production_aligned_replay=2`。
  - `tools/checks/run_trading_plan_risk_obs.py` 是本轮 fresh grep 发现并补护栏的诊断工具；它不会出现在未刷新 latest 的旧扫描读数里。

- 影响面结论
  - 数据源：源码 direct caller、`runtime_data/invisible_mainline_scan_last.json` 旧 latest、治理记录、相关单测。
  - 消费者：正式 scheduler、训练 preflight、missing-only backfill、replay、compare、diagnostic 工具、UI request 边界、测试。
  - 确认不受影响：本总复核不改交易计划生成器、不改正式 scheduler、不改 UI request、不改 runtime latest/history/manifest、不改官方账本、不改 signals/orders/target_position/seat_action_mode/reward/observation/action/label/target。

- 结论
  - 风险 1 维持 `major_guards_complete_observing`。
  - 不为清零 suspicious 继续编码；当前剩余 suspicious 不是“未治理风险”，而是“已分类、需观察的合法复用面”。

- 下一步建议
  - 推荐方案（最省心）：暂停 `generate_trading_plan_for_date direct callers` 编码，转入下一个单对象治理；若没有新对象，准备提交前再统一刷新扫描 latest。
  - 备选方案（更强但更复杂）：若用户明确要求读板完全同步，再用 Docker 复跑 `invisible_mainline_scan` latest，并检查是否把 `run_trading_plan_risk_obs` 纳入已护栏分类；这属于读板对齐，不是业务代码风险。
  - 停止条件：只有新增未归类入口、旧待审分类回潮、或发现任一路径可写正式计划/官方账本/official latest-history-manifest 时，才重新编码。

### `training_orchestration_review_required` 复核结果（2026-04-27，北京时间）

- 我们想做什么
  - 复核 `tools/run_rl_training_from_schedule.py` 对 `generate_trading_plan_for_date` 的调用边界，并把扫描分类从笼统训练调度复核收口为 `formal_latest_plan_input_consistency_refresh_contract_governed`。
- 为什么要做
  - 对炒股赚钱来说，RL 训练 preflight 如果刷新正式 `reports/trader_plans` 最新窗口，后续训练、离线评估、晋级证据和赚钱诊断可能看到“后来修过”的计划，而不是当时真实可交易计划；这会误判模型是否真的更会赚钱。
- 做完如何判断有没有用
  - `invisible_mainline_scan` 后续不再把该入口简单写成训练调度待审，而是直接提示“正式最新计划一致性刷新已受契约治理”；新 AI 看到分类就知道只能按最新窗口、preflight 留痕、失败 fail-fast 的边界执行。

- 当前结构 → 目标结构
  - 当前结构：`tools/run_rl_training_from_schedule.py` 在训练 preflight 中检查最新 `reports/trader_plans` 与 `runtime_data/stock_selection_history` 的输入一致性；若 stale 且非 dry-run，会先 missing-only 补缺，再调用 `generate_trading_plan_for_date()` 刷新 stale trader 的正式计划文件。
  - 目标结构：该入口不改行为，但必须被扫描器标成“正式最新计划刷新受契约治理”，并在 `PROJECT_CONTRACTS.md` 写清允许写最新窗口、禁止补历史、消费者、失败回退和留痕字段。
  - 迁移动线：先改扫描分类和治理记录；本批补正式契约；后续若要改变行为，再单独审计是否迁到隔离目录或正式 request 边界。

- 影响面结论
  - 数据源：`reports/trader_plans/<date>/trading_plan_*.json`、`runtime_data/stock_selection_history/<date>_stock_selection_by_trader.json`、训练 schedule、plan input consistency snapshot。
  - 消费者：直接消费者是 RL 训练 preflight 和训练 batch 结果；间接消费者包括 offline_eval、promotion_evidence、profit_path_diagnostics，以及后续阅读正式计划历史的人。
  - 直接影响模块：`zservices/preflight/invisible_mainline_scan_service.py`、`tests/unit/zservices/test_invisible_mainline_scan_service.py`、本治理记录。
  - 间接受影响模块：`tools/run_rl_training_from_schedule.py` 行为本轮不变；`zservices/trading/trading_plan_backfill_service.py` 的 missing-only 合同不变；正式计划生成器、官方账本、latest/history/manifest 本轮不改。
  - 确认不受影响：reward、observation、action、训练 runtime、CLI 参数、计划落盘行为、scheduler 正式写盘边界均不受影响；本轮只是让治理报告更准确。

- 本轮分类判断
  - 不是 `formal_gap_fill_missing_only`：因为 stale trader 刷新路径可能对已有计划文件再次调用生成函数，不只是补缺。
  - 不是 `production_aligned_replay` 或 sandbox：因为默认根就是正式 `reports/trader_plans`。
  - 可作为契约治理车道保留：因为 `PROJECT_CONTRACTS.md` 已限定为最新窗口、preflight 留痕、失败 fail-fast，并禁止补历史或写官方账本。

- 停止条件
  - 若后续有人要把训练 preflight 扩成历史窗口刷新、latest/history/manifest 写入或官方账本写入，必须暂停并重新进入完整影响面审计。

### `ui_availability_probe_review_required` 治理结果（2026-04-27，北京时间）

- 我们想做什么
  - 复核并治理 `zui/pages/trading_plan_page.py` 中 UI 可用性探测对 `generate_trading_plan_for_date` 的导入。
- 为什么要做
  - 对炒股赚钱来说，UI 如果直接触碰计划生成函数，后续维护者容易误以为页面可以绕过 scheduler 写 `reports/trader_plans`，导致正式计划、离线评估和赚钱诊断看的不是同一套交易事实。
- 做完如何判断有没有用
  - UI 生成计划仍只提交 `task_request` 的 `trader_plan_export` 请求；`_check_services_availability()` 只用 `importlib.util.find_spec()` 探测模块是否存在，不再导入 `generate_trading_plan_for_date`；扫描器后续不应再因 UI 可用性探测命中 `ui_availability_probe_review_required`。

- 当前结构 → 目标结构
  - 当前结构：UI 页面提交后台请求走 `submit_task_request(request_type="trader_plan_export")`，但服务可用性检查仍导入计划生成函数。
  - 目标结构：UI 只负责请求提交、回执展示和落盘计划读取；计划生成函数只由 scheduler 的 `TRADER_PLAN_EXPORT` 执行链触发。
  - 迁移动线：把 `_check_services_availability()` 从“导入函数”改为“只读模块解析探测”，并补 UI 单测锁住该边界。

- 影响面结论
  - 数据源：代码模块解析结果、`runtime_data/task_requests` 请求/回执、`reports/trader_plans/YYYY-MM-DD/trading_plan_*.json` 只读展示。
  - 消费者：正式消费者是 Web 交易计划页；正式执行消费者仍是 scheduler；诊断消费者是 `invisible_mainline_scan`。
  - 直接影响模块：`zui/pages/trading_plan_page.py`、`tests/ui/pages/test_trading_plan_page.py`、本治理记录。
  - 间接受影响模块：`zservices/jobs/data_update_scheduler/task_request_inbox.py` 与 `scheduler_trader_plan_export.py` 语义不变；影响止于 UI 可用性探测，因为本轮不改 request payload、不改 scheduler handler、不改计划落盘路径。
  - 确认不受影响：交易计划生成函数、正式计划 latest/history/manifest、离线评估、promotion evidence、profit path diagnostics 均不受影响；本轮没有改它们的输入输出、落盘路径或调度入口。

- 同步修订范围
  - 代码：`zui/pages/trading_plan_page.py`。
  - 测试：`tests/ui/pages/test_trading_plan_page.py`。
  - 文档：`docs/tech_debt_governance.md`。
  - 不需要修订：`DESIGN.md`、`PROJECT_CONTRACTS.md`、README；原因是本轮只是收紧已有 UI→scheduler 边界，没有新增正式入口或新契约。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zui/pages/trading_plan_page.py tests/ui/pages/test_trading_plan_page.py zservices/preflight/invisible_mainline_scan_service.py tests/unit/zservices/test_invisible_mainline_scan_service.py && python -m pytest -q -o addopts='' tests/ui/pages/test_trading_plan_page.py tests/unit/zservices/test_invisible_mainline_scan_service.py"`
  - 结果：`9 passed, 1 warning`；warning 是 requests 依赖版本提示，不是本轮逻辑失败。
  - 只读扫描探针：`generate_invisible_mainline_scan_report(write=False)` 返回 `ui_availability_probe_review_required=0`，说明 UI 不再因为函数导入进入该治理车道。

- 停止条件
  - 若后续发现 UI 仍有直接写 `reports/trader_plans`、官方账本或正式 latest 的路径，必须暂停并改为 scheduler request 边界治理。

### `trading_plan_generation_service_generate.py` payload/snapshot 准备链治理结果（2026-05-11，北京时间）

- 我们想做什么
  - 继续低风险治理 `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py`，把 `payload -> snapshot -> exclusions -> local_market_data_preflight -> preseed plan_inputs` 这条前置准备链下沉到 `trading_plan_generation_service_generate_plan_inputs.py`。
- 为什么要做
  - 对炒股赚钱来说，这段代码不直接决定“买什么、卖什么”，但它决定正式交易计划入口前面读到哪些输入、带上哪些诊断。长期堆在主函数里，后续很容易在改输入准备时误碰团队信号、风控或订单生成主链。
- 做完如何判断有没有用
  - `generate_trading_plan_for_date()` 主函数长度从 `1812` 行降到 `1701` 行，减少 `111` 行；
  - helper 新增针对 payload 合并、snapshot/preflight 准备、preflight 诊断裁剪的单测；
  - Docker 口径相关回归通过，且不改变既有 payload 合并语义。

- 当前结构 → 目标结构
  - 当前结构：主函数内联处理 `plan_inputs.default/trader merge`、snapshot 加载、手工排除与 auto exclusion 合并、local preflight 错误整形、team diagnostics 裁剪写入。
  - 目标结构：主函数只保留编排；`trading_plan_generation_service_generate_plan_inputs.py` 承担这批输入准备 helper；兄弟模块继续通过 runtime-bind 读取，避免新增模块顶层静态依赖。
  - 迁移动线：只下沉 helper，不改订单生成、团队仲裁、risk hard limits 语义，不改输出 schema，不改正式计划落盘路径。

- 检索关键词
  - `generate_trading_plan_for_date`
  - `payload`
  - `snapshot`
  - `local_market_data_preflight`
  - `excluded_symbols`
  - `seat_state_snapshot`
  - `trading_plan_generation_service_generate_plan_inputs`
  - `module_boundary_guard`

- 关键命中摘要
  - `trading_plan_generation_service_generate.py` 主函数仍是当前正式交易计划下沉入口，适合继续拆“纯准备链”。
  - `trading_plan_generation_service_generate_plan_inputs.py` 已经承载 `seat_state_snapshot / plan_inputs` 纯 helper，复用这里最贴近现状。
  - `tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 已有对应 helper 测试面，可直接扩展。
  - `tests/unit/zservices/test_trading_plan_generation_module_boundary_guard.py` 要求子模块不得模块顶层互引，兄弟 helper 必须 runtime-bind。
  - 本轮属于“扩展既有 helper 模块”，不是新建第二套交易计划主链。

- 影响面结论
  - 数据源：`plan_inputs` 请求载荷、`runtime_data/stock_selection_history/*` snapshot、`runtime_data/local_market_data_preflight_last.json` 及本地 auto exclusion 诊断。
  - 消费者：
    - 正式消费者：`generate_trading_plan_for_date()` 主函数与它产出的 team/per-trader 计划诊断。
    - 测试消费者：`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py`、`tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py`、`tests/zservices/trading/test_trading_plan_generation_service_team_default.py`。
  - 直接影响模块：`zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py`、`zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate_plan_inputs.py`、新增/更新对应单测。
  - 间接受影响模块：交易计划 UI/调度/正式落盘只会读到同一份计划结构与 diagnostics 字段；影响止于准备链，因为本轮不改 team coordinator、order builder、risk manager、RL serving。
  - 确认不受影响：正式交易计划输出路径、订单结构、风险硬限制判定、RL reward/训练目标、latest/history/manifest 均不变。

- 同步修订范围
  - 代码：
    - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py`
    - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate_plan_inputs.py`
  - 测试：
    - `tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py`
    - 关联回归：`tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py`
    - 关联回归：`tests/zservices/trading/test_trading_plan_generation_service_team_default.py`
  - 文档：`docs/tech_debt_governance.md`
  - 不需要修订：`README.md`、`PROJECT_CONTRACTS.md`、`DESIGN.md`；原因是本轮没有新增入口、没有改对外契约，只是把主函数内联准备逻辑下沉。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate_plan_inputs.py tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py && python -m pytest -q -o addopts='' tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py tests/zservices/trading/test_trading_plan_generation_service_team_default.py"`
  - 结果：`33 passed, 1 warning`；warning 是 requests 依赖版本提示，不是本轮逻辑失败。
  - 额外说明：`tests/unit/zservices/test_trading_plan_generation_module_boundary_guard.py` 现仍因仓内既有 `trading_plan_generation_service_trader_rl_serving.py -> trading_plan_generation_service_rebalance_scheduler.py` 顶层 import 失败；本轮已把 `generate.py` 自身的 boundary 违规收掉，但没有顺手治理该历史遗留点，避免扩面。

- 停止条件
  - 若下一批治理需要改订单生成、risk hard limits、team coordinator 或 plan schema，就不再属于“纯准备链下沉”，必须暂停并升格为完整影响面评估任务。

### `module_boundary_guard` 历史红项收口结果（2026-05-11，北京时间）

- 我们想做什么
  - 收掉 `tests/unit/zservices/test_trading_plan_generation_module_boundary_guard.py` 里遗留的最后一个历史红项：`trading_plan_generation_service_trader_rl_serving.py` 模块顶层静态导入 `trading_plan_generation_service_rebalance_scheduler.py`。
- 为什么要做
  - 对炒股赚钱来说，这不是收益逻辑本身，但它是正式交易计划/RL serving 代码不脑裂的工程护栏。继续保留兄弟模块顶层互引，后面很容易在 patch、迁移或拆分时把正式信号链悄悄绑死，增加误改正式链路的风险。
- 做完如何判断有没有用
  - `module_boundary_guard` 通过；
  - `trading_plan_generation_rl_serving_switch` 相关回归仍通过；
  - 说明这次只收工程边界，没有改坏 RL serving 到正式 signal 的映射行为。

- 当前结构 → 目标结构
  - 当前结构：`trading_plan_generation_service_trader_rl_serving.py` 在模块顶层直接导入 sibling module `trading_plan_generation_service_rebalance_scheduler.py` 的两个 helper。
  - 目标结构：保留同样 helper 调用语义，但改成 runtime-bind（函数内动态导入），继续遵守 internal modules package 的边界规则。
  - 迁移动线：只改 import 方式，不改 helper 参数、不改返回值、不改正式 signal 字段。

- 影响面结论
  - 数据源：无新增数据源；仍是 RL serving runtime row 和 local intent shadow sample 输入。
  - 消费者：
    - 正式消费者：`trading_plan_generation_service_trader_rl_serving.py` 生成的 per-trader signals。
    - 测试消费者：`tests/unit/zservices/test_trading_plan_generation_module_boundary_guard.py`、`tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py`。
  - 直接影响模块：
    - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py`
  - 间接受影响模块：交易计划 team fusion / order builder 只会继续收到同样字段的 signal；影响止于 import 绑定方式。
  - 确认不受影响：RL 训练、reward、manifest、registry、计划落盘路径、正式订单结构均不受影响。

- 同步修订范围
  - 代码：`zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py`
  - 测试：未改测试逻辑，只复用既有 guard 与 RL serving switch 回归
  - 文档：`docs/tech_debt_governance.md`
  - 不需要修订：`README.md`、`PROJECT_CONTRACTS.md`、`DESIGN.md`；原因是没有新增入口，也没有对外契约变化。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py tests/unit/zservices/test_trading_plan_generation_module_boundary_guard.py tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py && python -m pytest -q -o addopts='' tests/unit/zservices/test_trading_plan_generation_module_boundary_guard.py tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py"`
  - 结果：`17 passed, 1 warning`；warning 是 requests 依赖版本提示，不是本轮逻辑失败。

- 停止条件
  - 若后续要继续拆 `trader_rl_serving.py` 的字段映射或 local intent 语义，就已经超出“边界红项收口”，必须先重新做正式 signal 字段消费者影响面评估。

### `generate.py` 风控诊断重复块收口结果（2026-05-11，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把主函数内重复出现的 `risk_hard_limits / risk_trade_permissions / risk_hard_limits_blocked_all_orders` 诊断填充块收口成共用 helper。
- 为什么要做
  - 对炒股赚钱来说，这些字段本身不是买卖信号，但它们是正式计划读板、风险解释和后续排障的重要事实。重复写 3 遍，后面很容易出现“某个分支少填一个字段”的静默漂移。
- 做完如何判断有没有用
  - 默认 team 分支、per-trader 分支、governed 分支都走同一个 helper；
  - 相关 Docker 回归继续通过；
  - 新增单测直接锁住 `risk_trade_permissions` 与 `blocked_all_orders` 的诊断行为。

- 当前结构 → 目标结构
  - 当前结构：3 个分支各自手写相同的风险诊断填充代码。
  - 目标结构：统一由 `_attach_risk_context_to_plan_diagnostics(...)` 负责，主函数只保留编排。
  - 迁移动线：只收口重复诊断写法，不改风控判定规则，不改 blocked 判断条件，不改订单生成行为。

- 影响面结论
  - 数据源：`risk_hard_limits` 运行态结构本身不变。
  - 消费者：
    - 正式消费者：交易计划 diagnostics 读板。
    - 测试消费者：`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py`、`tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py`、`tests/zservices/trading/test_trading_plan_generation_service_team_default.py`、`tests/unit/zservices/test_trading_plan_generation_module_boundary_guard.py`。
  - 直接影响模块：
    - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py`
    - `tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py`
  - 间接受影响模块：UI / scheduler / governed artifact 仍读取同样字段名；影响止于 diagnostics 组装，不触发行为变化。
  - 确认不受影响：RL reward、训练、plan schema、正式订单、risk hard limit 的判定来源都不变。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py && python -m pytest -q -o addopts='' tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py tests/zservices/trading/test_trading_plan_generation_service_team_default.py tests/unit/zservices/test_trading_plan_generation_module_boundary_guard.py"`
  - 结果：`36 passed, 1 warning`；warning 是 requests 依赖版本提示，不是本轮逻辑失败。

- 行数变化
  - `generate_trading_plan_for_date()`：`1812 -> 1702`，较 HEAD 减少 `110` 行。
  - 当前 `trading_plan_generation_service_generate.py` 总行数：`3289`。

- 停止条件
  - 若下一步要继续碰 `trading_policy / position_sizing / exit_policy / rebalance_scheduler` 的具体语义，就不再属于“重复块收口”，必须先重新做行为影响评估。

### `generate.py` apply_mode diagnostics 壳层收口结果（2026-05-11，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `trading_policy / position_sizing / exit_policy` 这几段重复的 diagnostics 写入壳层统一到共用 helper。
- 为什么要做
  - 对炒股赚钱来说，这些 diagnostics 是正式计划的解释层。若团队默认计划和 snapshot 派生默认计划在字段写入方式上慢慢漂移，后面排查“为什么这次没执行/降级了”会越来越难，且容易误判真钱链路。
- 做完如何判断有没有用
  - 重复的“确保 dict、写 bucket、必要时追加 degradation_events、记录 active source” 模式统一成 helper；
  - 主函数继续缩短；
  - Docker 相关回归通过且 diagnostics 字段名不变。

- 当前结构 → 目标结构
  - 当前结构：team/default 分支和 snapshot-derived default 分支都手写一遍 `trading_policy / position_sizing / exit_policy` diagnostics 写入。
  - 目标结构：统一由 `_ensure_plan_diagnostics_dict(...)` 与 `_attach_apply_mode_diagnostics(...)` 处理，主函数只负责业务编排和“是否应用生效输出”。
  - 迁移动线：不改策略执行条件、不改 apply_mode 判定、不改真正的 signal/order 结果。

- 影响面结论
  - 数据源：`policy_diag / ps_diag / ep_diag` 结构不变。
  - 消费者：
    - 正式消费者：交易计划 diagnostics 读板、UI 风险解释、人工排障。
    - 测试消费者：`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py`、`tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py`、`tests/zservices/trading/test_trading_plan_generation_service_team_default.py`、`tests/unit/zservices/test_trading_plan_generation_module_boundary_guard.py`。
  - 直接影响模块：
    - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py`
    - `tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py`
  - 间接受影响模块：正式交易计划输出结构不变；只影响 diagnostics 组装代码复用方式。
  - 确认不受影响：RL 训练、reward、registry、manifest、订单结构、risk hard limits 判定来源均不变。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py && python -m pytest -q -o addopts='' tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py tests/zservices/trading/test_trading_plan_generation_service_team_default.py tests/unit/zservices/test_trading_plan_generation_module_boundary_guard.py"`
  - 结果：`37 passed, 1 warning`；warning 是 requests 依赖版本提示，不是本轮逻辑失败。

- 行数变化
  - `generate_trading_plan_for_date()`：`1812 -> 1659`，较 HEAD 减少 `153` 行。
  - 当前 `trading_plan_generation_service_generate.py` 总行数：`3279`。

- 停止条件
  - 若下一步要碰 `trading_policy / position_sizing / exit_policy / rebalance_scheduler` 的业务语义、阈值或 apply 生效条件，就必须停止“壳层治理”，改为完整行为评估任务。

### `generate.py` trading plan 结果壳层收口结果（2026-05-11，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `no_signals / risk_blocked / success` 这三类交易计划结果壳层统一成共用 helper。
- 为什么要做
  - 对炒股赚钱来说，这些不是策略本身，但它们是正式计划外壳的最终形态。重复写 3 套外壳，后面一旦某个分支状态字段或默认理由漂移，就会让正式读板和问题排查误判“计划到底是不是同一种状态”。
- 做完如何判断有没有用
  - default、per-trader、held_add experiment、governed 等分支都能用同一套结果壳层 helper；
  - 计划状态字段保持不变；
  - Docker 回归通过；
  - 主函数继续缩短。

- 当前结构 → 目标结构
  - 当前结构：多个分支各自手写 `orders / total_value / status / reason / source` 的计划壳层。
  - 目标结构：统一由 `_build_trading_plan_result(...)` 与 `_build_success_trading_plan_result(...)` 负责。
  - 迁移动线：只统一外壳字典，不改订单内容、不改 signal 生成、不改 risk 判定、不改 reward/训练任何语义。

- 影响面结论
  - 数据源：无新增数据源；仍是同一批 signals / orders / risk_hard_limits / cfg_effective。
  - 消费者：
    - 正式消费者：交易计划写盘产物、UI 读板、人工排障、offline eval / governed artifacts。
    - 测试消费者：`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py`、`tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py`、`tests/zservices/trading/test_trading_plan_generation_service_team_default.py`、`tests/unit/zservices/test_trading_plan_generation_module_boundary_guard.py`。
  - 直接影响模块：
    - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py`
    - `tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py`
  - 间接受影响模块：计划输出结构不变，仍保持同样的 `status/reason/source` 语义。
  - 确认不受影响：RL 训练、reward、manifest、registry、风险判定来源、订单生成算法均不变。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py && python -m pytest -q -o addopts='' tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py tests/zservices/trading/test_trading_plan_generation_service_team_default.py tests/unit/zservices/test_trading_plan_generation_module_boundary_guard.py"`
  - 结果：`38 passed, 1 warning`；warning 是 requests 依赖版本提示，不是本轮逻辑失败。

- 行数变化
  - `generate_trading_plan_for_date()`：`1812 -> 1643`，较 HEAD 减少 `169` 行。
  - 当前 `trading_plan_generation_service_generate.py` 总行数：`3297`。

- 停止条件
  - 若下一步要继续拆 `trading_plan_generation_service_generate.py`，必须只选真正纯壳层/纯组装块；一旦开始改策略执行流程，就要重新做完整影响面评估，不再用轻治理口径。

### `formal_gap_fill_review_required` 治理结果（2026-04-27，北京时间）

- 我们想做什么
  - 复核并治理 `zservices/trading/trading_plan_backfill_service.py` 的计划补洞入口，确认它只补缺失 trader plan 文件，不覆盖已有历史计划。
- 为什么要做
  - 对炒股赚钱来说，历史计划文件是离线评估、promotion evidence 和 profit path diagnostics 的基础事实；如果补洞服务把已有历史计划重写，后续报告会误以为“当时就是这么交易的”，从而误判真实收益来源。
- 做完如何判断有没有用
  - `backfill_missing_trader_plans()` 只把不存在的 `trading_plan_{trader}.json` 加入待生成列表；即使传入已废弃的 `rewrite_no_signals_reason`，也不会重写已有 `no_signals` 文件；扫描分类从 `formal_gap_fill_review_required` 收口为 `formal_gap_fill_missing_only`。

- 当前结构 → 目标结构
  - 当前结构：offline_eval 前置补链、production aligned replay 的 `rebuild_missing_artifacts`、RL 训练窗口输入一致性刷新都会复用 `backfill_missing_trader_plans()`；该函数默认只补缺，但曾保留 `rewrite_no_signals_reason` 重写入口。
  - 目标结构：补洞服务固定为 missing-only（只补缺，人话：只生成不存在的计划文件）；已有历史计划不作为“可修正对象”，如需重算必须走独立 replay/sandbox 或显式 force_regenerate 主链。
  - 迁移动线：废弃 `rewrite_no_signals_reason` 的实际行为，保留参数兼容但作为 no-op（不做事的人话：旧调用不报错，但不会覆盖文件），并用单测锁住边界。

- 影响面结论
  - 数据源：`reports/trader_plans/<date>/trading_plan_*.json`、`runtime_data/stock_selection_history/<date>_stock_selection_by_trader.json`、交易日历服务。
  - 消费者：
    - 正式生产/证据消费者：scheduler 的 trading_plan_offline_eval 前置补链。
    - 研究/诊断消费者：production aligned replay 的 `rebuild_missing_artifacts`、RL 训练窗口输入一致性刷新、CLI `tools/backfill_trader_plans.py`。
    - 历史残留消费者：旧 CLI 参数 `--rewrite-no-signals-reason` 仅保留兼容，不再产生覆盖行为。
  - 直接影响模块：`zservices/trading/trading_plan_backfill_service.py`、`tools/backfill_trader_plans.py`、`zservices/preflight/invisible_mainline_scan_service.py`、对应单测与本治理记录。
  - 间接受影响模块：offline_eval / replay / RL 训练刷新只能收到“缺失文件被补齐”的结果，不会收到“已有文件被改写”的结果；影响止于补洞服务，因为本轮不改 `generate_trading_plan_for_date`、不改 scheduler task metadata、不改计划落盘目录。
  - 确认不受影响：正式 `TRADER_PLAN_EXPORT` 生成链、UI 请求链、paper 账本、订单/仓位生成、模型 reward/训练目标均不受影响；本轮只限制补洞服务对已有历史文件的写权限。

- 同步修订范围
  - 代码：`zservices/trading/trading_plan_backfill_service.py`、`tools/backfill_trader_plans.py`、`zservices/preflight/invisible_mainline_scan_service.py`。
  - 测试：`tests/unit/zservices/test_trading_plan_backfill_service.py`、`tests/unit/zservices/test_invisible_mainline_scan_service.py`。
  - 文档：`docs/tech_debt_governance.md`。
  - 不需要修订：`DESIGN.md`、README、`PROJECT_CONTRACTS.md`；原因是既有正式契约已经写明 fixed `generate_if_missing` / 只补缺，本轮是让代码更严格服从该契约。

- 本轮验证命令
  - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/trading/trading_plan_backfill_service.py tools/backfill_trader_plans.py zservices/preflight/invisible_mainline_scan_service.py tests/unit/zservices/test_trading_plan_backfill_service.py tests/unit/zservices/test_invisible_mainline_scan_service.py && python -m pytest -q -o addopts='' tests/unit/zservices/test_trading_plan_backfill_service.py tests/unit/zservices/test_invisible_mainline_scan_service.py"`
  - 结果：`4 passed, 1 warning`；warning 是 requests 依赖版本提示，不是本轮逻辑失败。
  - 只读扫描探针：`generate_invisible_mainline_scan_report(write=False)` 返回 `formal_gap_fill_review_required=0`、`formal_gap_fill_missing_only=2`、`ui_availability_probe_review_required=0`。

- 停止条件
  - 若未来确实需要重算已有历史计划，禁止通过 backfill 服务静默覆盖；必须走独立 replay/sandbox 或显式 force_regenerate，并先说明会影响哪些评估窗口和回滚路径。

## compat_migration_top10_report 审计记录（2026-04-26，北京时间）

- 我们想做什么
  - 对最新 `runtime_data/compat_migration_top10_last.json` 的 Top10 做逐条证据闭环，区分“关键词命中但仍是正式主链”和“旧兼容壳可退役”。
- 为什么要做
  - 对炒股赚钱来说，误删交易计划、缺口分析、RL 训练 metadata 或模型 incumbent 查询，会让订单、训练续训、收益证据解释失真；反过来，继续保留零生产消费者旧壳会拖慢清债判断。
- 做完如何判断有没有用
  - 下一轮 Top10 审计时，本节对象先按分类处理；若要改变分类，必须重新给出生产消费者、测试消费者、替代入口和 Docker 验证命令。

| 对象 | 命中原因 | 生产消费者与调用链 | 测试消费者 | 文档消费者 | 上游/下游影响 | 替代正式入口 | 确定分类 | 处理动作 | 最小 Docker 验证命令 | 停止条件 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `zinfra/persistence/unified_data_manager_load_stock_mixin.py` | `_generate_cache_key`、`_load_from_source`、`load_batch_stock_data` 等历史兼容注释 | `zinfra.persistence.unified_data_manager.UnifiedDataManager` 组合类；下游包括 `zservices/trading/score_return_calibration_service.py`、`zservices/training/held_action_shadow_shared.py`、本地数据管理消费者 | `tests/contracts/test_unified_data_manager_contract.py`、`tests/core/test_unified_data_manager.py` 等 UnifiedDataManager 契约/核心测试 | README 能力索引与数据 SSOT 入口；`PROJECT_CONTRACTS.md` 中 zinfra 数据接口治理 | 影响股票 OHLCV 读取、技术指标补充、股票池批量读取；不直接改 latest/history/manifest/schema/UI，但会影响训练/评估读取基础行情 | `zinfra.persistence.unified_data_manager.get_local_unified_data_manager` 与 `trad_data/loader/data_loader.py` 仍共同服务正式读取 | 明确保留：仍服务正式主链或正式研究/护栏 | 保留并记录；不删除；后续只允许窄口径去兼容注释或测试 patch 点 | `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/contracts/test_unified_data_manager_contract.py tests/core/test_unified_data_manager.py"` | 若无法证明所有 UnifiedDataManager 生产消费者已迁移到新入口，禁止删除 |
| `zservices/data/gap_analysis/mixins/cache_mixin.py` | `legacy MetaManagerFactory` 退役说明 | `zservices.data.gap_analysis.service.GapAnalysisService` 组合；`zservices/data/core/unified_download_core.py`、`zservices/data/data_operation_service_orchestration_mixin.py`、`zservices/data/unified_download_service.py` 消费 GapAnalysisService | `tests/integration/test_gap_analysis_metadata_cache.py`、`tests/unit/zservices/data/test_gap_analysis_ssot_priority.py`、`tests/zservices/services/test_gap_analysis_health.py` 等 | README 与 `PROJECT_CONTRACTS.md` 明确 GapAnalysis 正式入口为 `share/interfaces/i_gap_analysis_service.py` + `zservices/data/gap_analysis/types.py` | 影响缺口分析缓存、metadata 完整性健康检查；不改训练 reward/模型目标，但会影响数据补齐前置判断 | 正式服务入口仍是 `zservices.data.gap_analysis_service.GapAnalysisService` | 明确保留：仍服务正式数据补齐/缺口分析主链 | 保留并记录；不删除 | `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/integration/test_gap_analysis_metadata_cache.py tests/unit/zservices/data/test_gap_analysis_ssot_priority.py tests/zservices/services/test_gap_analysis_health.py"` | 若不能替代 `_get_cached_result/_cache_result/_check_metadata_integrity`，禁止删除 |
| `zservices/data/gap_analysis/mixins/init_config_mixin.py` | `legacy MetaManagerFactory` 退役说明与历史标量配置兼容 | `GapAnalysisService` 初始化、metadata SSOT、UniverseResolver、DataBaselineService、DataConsistencyManager、CacheManager | `tests/zservices/services/test_gap_analysis_no_fallback.py`、`tests/zservices/services/test_gap_analysis_health.py`、`tests/zservices/services/test_gap_analysis_service.py` | README 与 `PROJECT_CONTRACTS.md` GapAnalysis 正式入口 | 影响缺口分析初始化、日历 fallback fail-fast、metadata SSOT；不改 latest/history/manifest，但影响数据缺口报告口径 | 正式入口仍是 `zservices.data.gap_analysis_service.GapAnalysisService` | 明确保留：仍服务正式数据治理护栏 | 保留并记录；不删除 | `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/zservices/services/test_gap_analysis_no_fallback.py tests/zservices/services/test_gap_analysis_health.py"` | 若无法说明 metadata SSOT、日历、基线服务替代方式，禁止删除 |
| `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_portfolio_snapshot.py` | `account_config.positions` 支持 float share count 的 backward-compatible 注释 | `zservices.trading.trading_plan_generation_service._build_portfolio_snapshot` → `trading_plan_generation_service_generate.generate_trading_plan_for_date` → 计划 orders / diagnostics | 通过交易计划生成页、计划生成服务相关测试间接覆盖；新增 `account_positions_schema_v1` 诊断回归保护 | README 与 `PROJECT_CONTRACTS.md` 明确交易计划正式主链为 `trader -> team fusion -> final plan`；README 已补 `account_config.positions` 长期统一契约 | 影响账户现金、总资产、持仓权重、last close 价格、可执行订单 annotation；影响订单/仓位读板，不影响 RL reward/训练目标 | 无替代入口；该模块是当前交易计划组合快照构建实现；长期正式 schema 为 `positions.{symbol}.shares / cost_price`，裸 float 只允许 legacy 兼容并写 diagnostics 计数 | 明确保留：仍服务正式交易计划主链 | 保留并记录；当前只补 `positions_schema_version / legacy_float_positions_count` 可观测诊断，不删除 float 兼容分支；若未来收口必须先确认所有 account_config producer 均输出 dict positions 且 legacy 计数长期为 0 | `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/unit/zservices/accounting/test_account_snapshot_service.py tests/unit/zservices/test_production_aligned_replay_service.py tests/unit/zservices/test_held_action_replay_sandbox_service.py tests/unit/zservices/test_account_positions_schema.py tests/unit/zservices/test_trading_plan_order_builder.py tests/zservices/trading/test_trading_plan_rebalance_orders.py tests/unit/zservices/test_trading_plan_generation_module_boundary_guard.py"` | 若 account_config 生产者尚未统一、或 `legacy_float_positions_count` 仍在正式链路出现，禁止删除 float 兼容读取 |
| `zservices/training/rl_training_runtime_metadata.py` | `legacy_injected_analyzer`、`legacy_mode_name_retained_for_manifest_compatibility`、warm_start 兼容留痕 | `zservices.training.rl_training_runtime.py` 正式训练入口导入大量 metadata helper；写 manifest、history、progress、run receipt、registry payload | `tests/zservices/training/test_rl_training_runtime_runs.py` | README、`PROJECT_CONTRACTS.md`、`MODEL_VERSION_REGISTRY.md`、`RL_MAINLINE_GUIDE.md` 明确 incumbent、compatibility signature、manifest 字段 | 影响模型 manifest、latest/history、incumbent registry payload、训练解释；涉及模型治理但不在本轮改 reward/observation/action/评估目标 | 正式入口仍是 `zservices/training/rl_training_runtime.py`；该文件是 helper，不是旧入口 | 明确保留：仍服务正式 RL 训练主链 | 保留并记录；不得删除；仅可在未来单独迁移历史字段读板口径 | `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/zservices/training/test_rl_training_runtime_runs.py"` | 若不能回答模型在学什么、谁生产、谁消费、失败如何回退、版本与产物如何追踪，禁止修改 |
| `zinfra/base/service_governance_base.py` | 文件头声明 legacy compatibility surface | 生产运行时消费者为零；`visualization_service_factory.py` 仅 TYPE_CHECKING 类型注解引用 | `tests/unit/zservices/visualization/test_visualization_service.py` 仅用它做 `isinstance` 结构兼容断言 | 无 README/PROJECT_CONTRACTS 正式入口定义 | 不影响输入/输出字段、latest/history/manifest、调度、schema、UI 展示、模型训练；只影响旧 import surface | `zcore.rules.governance.service_base.ServiceGovernanceBase` 是 `VisualizationService` 真实继承基类 | 整条链路废弃：无正式生产消费者、无正式文档护栏、测试可迁移 | 已删除文件；测试改用真实基类；工厂类型注解改为 `Any` | `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/unit/zservices/visualization/test_visualization_service.py"` | 若出现新的正式消费者，必须恢复前先写入 README/PROJECT_CONTRACTS 并说明为何真实基类不可用 |
| `zinfra/persistence/model_artifact_utils.py` | `model_compatibility_signature` 兼容签名读取 | `zservices.training.rl_training_runtime.py::_resolve_incumbent_candidate` 调用 `find_best_incumbent_model`；正式读取顺序为 incumbent registry → 历史兼容兜底 → scratch | `tests/zinfra/persistence/test_model_artifact_utils.py` 与 RL runtime tests patch | README、`PROJECT_CONTRACTS.md`、`docs/architecture/RL_TRAINING_GOVERNANCE.md` 明确 `find_best_incumbent_model(...)` 是历史兼容兜底 | 影响 incumbent 选择、签名硬校验、quality/evidence gate、训练失败回退；影响模型产物解释，不改 reward/observation/action 本身 | 正式首选是 `runtime_data/trader_rl_incumbent_registry.json`；本工具是无 registry 时的兼容兜底 | 冻结保留：只保留历史 incumbent 兜底与签名护栏，不扩张 | 保留并记录；不得轻删；后续只允许加强签名/门禁测试 | `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/zinfra/persistence/test_model_artifact_utils.py tests/zservices/training/test_rl_training_runtime_runs.py"` | 若没有 registry-only 替代并证明历史兼容兜底不再被正式训练读取，禁止删除 |
| `zcore/evaluation/dynamic_parameter_adjuster.py` + `zcore/evaluation/optimization_loop.py` | tuple/list legacy market env shape；旧动态参数调整器与旧优化循环 | `DynamicParameterAdjuster` 唯一生产 import 是 `zcore/evaluation/optimization_loop.py`；`OptimizationLoop` 无生产代码消费者、无调度入口、无 README/PROJECT_CONTRACTS 正式护栏 | `tests/unit/zcore/evaluation/test_dynamic_parameter_adjuster_market_env_score.py` 只保活旧 MarketEnvScore 兼容输入 | `docs/architecture/CONFIG_INVENTORY.md` 已记录 `adjustment_rules.json/gating_rules.json` 删除；`docs/ai_roles/ai_collaboration_guide.md` 仅历史性提到 `OptimizationLoop` | 不影响正式训练 latest/history/manifest、RL reward、observation、action、promotion evidence 或交易计划；只影响旧研究支线显式参数调整入口 | 正式自进化/优化以 README/PROJECT_CONTRACTS 点名的 RL runtime、offline_eval、promotion_evidence、review 证据链为准 | 整条链路废弃：无正式生产消费者、无正式文档护栏、测试仅保活旧入口 | 已删除两个旧入口与保活测试；文档改为正式证据链口径 | `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zcore/evaluation/ssot_evaluator.py tests/contracts/test_reward_function_contracts.py tests/e2e/test_reward_system_integration.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m py_compile zcore/evaluation/*.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/contracts/test_reward_function_contracts.py tests/e2e/test_reward_system_integration.py"` | 若未来要恢复动态参数调整，必须先写入 README/PROJECT_CONTRACTS，说明门禁类型、回滚方式、正式消费者和 Docker 验证 |
| `zinfra/interfaces/i_cache_manager.py` | 文件头声明迁移 shim，保持历史 `zinfra.interfaces.i_cache_manager` import surface | 唯一生产引用是 `zinfra/adapters/service_factory_adapter.py` 的 `ICacheManager` 类型注解；已迁移到 `share.interfaces.i_cache_manager` | `tests/unit/test_zinfra_interfaces_surface.py` 仅保活 zinfra shim；缓存正式契约测试已直接覆盖 `share.interfaces.i_cache_manager` | README 与 `PROJECT_CONTRACTS.md` 已同步改为缓存契约统一从 `share.interfaces.i_cache_manager` 导入 | 不影响输入/输出字段、文件路径、latest/history/manifest、配置项、调度入口、schema、报告/UI、模型训练/reward/评估目标；只影响旧 import surface | `share.interfaces.i_cache_manager` 是正式缓存契约 SSOT | 迁移后可删：有明确替代入口，消费者已迁移 | 已删除 shim；生产类型注解改直接导入 share；接口 surface 测试把旧路径列入退役清单 | `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zinfra/adapters/service_factory_adapter.py tests/unit/test_zinfra_interfaces_surface.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m py_compile zinfra/adapters/service_factory_adapter.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/unit/test_zinfra_interfaces_surface.py tests/contracts/test_cache_unification_contract.py tests/core/interfaces/test_i_cache_manager.py"` | 若出现仓内生产消费者仍从 `zinfra.interfaces.i_cache_manager` 导入，必须停止并重新冻结 |
| `zservices/data/gap_analysis/mixins/api_mixin.py` | `_convert_accurate_coverage_to_legacy_format` 支持旧覆盖率对象转换，命中 legacy；文件本体是 `GapAnalysisService` 对外 API mixin | `zservices.data.gap_analysis.service.GapAnalysisService` 组合；下游包括 `zservices/data/core/unified_download_core.py`、`zservices/data/data_operation_service_orchestration_mixin.py`、`zservices/data/unified_data_status_service.py`、`zservices/data/download_facade.py`、诊断脚本和 UI shared resources | `tests/unit/zservices/test_gap_analysis_sampling_deterministic.py` 保护确定性抽样；`tests/zservices/services/test_coverage_field_consistency.py` 保护覆盖率字段 `start/end` 合约；GapAnalysis 服务测试覆盖 `analyze_gaps` 与 `_analyze_gaps_for_symbols` | README 与 `PROJECT_CONTRACTS.md` 明确 GapAnalysis 正式入口为 `share/interfaces/i_gap_analysis_service.py` + `zservices/data/gap_analysis/types.py`；本文件是正式服务实现拆分，不是第二套入口 | 影响缺口分析 API、抽样外推、baseline fail-fast、covered_ranges 解析和 UI/下载前置缺口报告口径；不改 latest/history/manifest、调度入口、模型训练、reward 或评估目标 | 正式对外入口仍是 `zservices.data.gap_analysis_service.GapAnalysisService`；内部实现由 `zservices/data/gap_analysis/service.py` 组合 | 明确保留：仍服务正式数据补齐/缺口分析主链；局部 legacy 转换仅作为覆盖率字段兼容护栏 | 保留并记录；不删除；后续若收口 legacy 转换，必须先证明 AccurateCoverage 生产者已统一输出合约字段并同步字段一致性测试 | `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/data/gap_analysis/mixins/api_mixin.py tests/unit/zservices/test_gap_analysis_sampling_deterministic.py tests/zservices/services/test_coverage_field_consistency.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m py_compile zservices/data/gap_analysis/mixins/api_mixin.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/unit/zservices/test_gap_analysis_sampling_deterministic.py tests/zservices/services/test_coverage_field_consistency.py tests/zservices/services/test_gap_analysis_no_fallback.py tests/zservices/services/test_gap_analysis_health.py"` | 若无法证明 coverage producer 已统一字段或 GapAnalysisService 下游不再消费 `analyze_gaps`，禁止删除 |
| `zui/components/catalog_data_status_display.py` | `_render_legacy()` 命中 legacy；语义是无 `RenderContext` 的 UI 兼容渲染路径 | `zui/services/shared_resources.py::get_catalog_display()` 创建组件；`zui/components/data_management/data_overview.py` 可通过注入的 `catalog_display.render()` 展示真实目录状态 | `tests/contracts/test_ui_component_unified_architecture.py` 要求组件支持 `render()` 与 `render(context)`；`tests/ui/services/test_shared_resources.py` 保护 shared resource 工厂 | README 明确 `数据管理` 页只保留真实目录快照与正式入口提示；本组件只展示 `catalog_ui_service` 返回的真实 catalog model，不提供演示/模拟数据兜底 | 影响 UI 数据目录状态展示、组件依赖注入、无上下文渲染兼容；不影响输入数据源、latest/history/manifest、调度、schema、训练、reward 或交易行为 | 正式 UI 组件入口仍是 `CatalogDataStatusDisplay`；无替代删除入口，`BaseUIComponent` 仍定义 `_render_legacy` 兼容方法 | 明确保留：仍服务正式数据管理 UI 的真实目录快照展示；legacy 命中来自 UI 基类兼容命名 | 保留并记录；不删除；若未来统一重命名 `_render_legacy`，必须先修改 `BaseUIComponent`、所有同类组件和 UI 契约测试 | `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zui/components/catalog_data_status_display.py tests/contracts/test_ui_component_unified_architecture.py tests/ui/services/test_shared_resources.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m py_compile zui/components/catalog_data_status_display.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/contracts/test_ui_component_unified_architecture.py tests/ui/services/test_shared_resources.py"` | 若无法同步迁移 `BaseUIComponent._render_legacy` 与全部同类组件，禁止因命名删除本组件 |
| `zui/components/evolution_visualization_enhanced.py` | 第 56 行兼容性别名 `tribe_colors / evolution_colors` 命中 legacy；语义是供单元测试与历史 UI 直接读取颜色映射，不是第二套策略进化入口 | `zui/page_factory.py` 注册 `evolution_monitoring` 页面 → `zui/pages/page_renders.py::render_evolution_monitoring()` → `zui/pages/evolution_monitoring_page.py::EvolutionMonitoringPage` 在 DI 中解析 `evolution_monitor` 后创建 `EvolutionVisualizationEnhanced`；上游 `zservices/jobs/data_update_scheduler/...trading_plan_offline_eval.py::_try_record_offline_eval_to_evolution_monitor()` 可把离线评估真实指标写入 `runtime_data/evolution_monitor_history.json`，`zservices/governance/evolution_monitor_service.py` 负责读取并供 UI 展示 | `tests/unit/test_evolution_visualization_component.py` 直接保护组件颜色别名、空数据、图表渲染与无 monitor 空态；`tests/ui/pages/test_evolution_monitoring_page.py` 保护策略监控页只读真实数据、不造演示值；`tests/unit/zservices/test_evolution_monitor_di_registration.py` 保护 `evolution_monitor` DI 注册与 offline_eval 写入 SSOT | README 明确 `策略监控` 沿用页面 key `evolution_monitoring`，正式含义为离线评估/纸面反馈/监控事实只读页面；`PROJECT_CONTRACTS.md` 明确 `EvolutionMonitorService`、DI key `evolution_monitor`、SSOT `runtime_data/evolution_monitor_history.json`、UI `zui/pages/evolution_monitoring_page.py` 只读 SSOT | 影响策略监控 UI 的适应度趋势、部落对比、收敛分析、多样性追踪展示；不影响输入字段/输出字段、latest/history/manifest 指针、配置默认值、调度入口、schema、报告口径、模型训练、reward、评估目标、订单或仓位；间接消费者止于 Web UI 导航与页面读板，因为该组件只读 `EvolutionMonitorService` 返回的 DataFrame/summary，不反向写交易计划或训练产物 | 正式入口仍是 `zui/pages/evolution_monitoring_page.py` + `zservices/governance/evolution_monitor_service.py`；本文件是该正式页面的增强可视化组件，无可替代删除入口；旧 `zui/components/evolution_visualization.py` 不应替代当前只读 SSOT 页面 | 明确保留：仍服务正式策略监控只读 UI；legacy 命中来自测试/历史 UI 颜色别名与兼容便捷方法 | 保留并记录；不删除；不改业务代码；若未来收口颜色别名或便捷渲染方法，必须先同步策略监控页面、组件单测、UI 页面测试与契约说明 | `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zui/components/evolution_visualization_enhanced.py zui/components/evolution_visualization_enhanced_heavy_mixin.py zui/pages/evolution_monitoring_page.py tests/unit/test_evolution_visualization_component.py tests/ui/pages/test_evolution_monitoring_page.py tests/unit/zservices/test_evolution_monitor_di_registration.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m py_compile zui/components/evolution_visualization_enhanced.py zui/components/evolution_visualization_enhanced_heavy_mixin.py zui/pages/evolution_monitoring_page.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/unit/test_evolution_visualization_component.py tests/ui/pages/test_evolution_monitoring_page.py tests/unit/zservices/test_evolution_monitor_di_registration.py"` | 若无法证明 `evolution_monitoring` 页面、DI 注册、`runtime_data/evolution_monitor_history.json` 生产链和 UI 测试已迁移到新组件，禁止删除 |
| `zui/components/data_management/data_statistics.py` | `_render_legacy()` 命中 legacy；语义是无 `RenderContext` 的 UI 兼容渲染路径；文件本体是统一 UI 组件架构下的数据统计组件，读取真实 catalog UI model，不生成模拟数据 | 直接生产 import 是 `zui/components/__init__.py` 与 `zui/components/data_management/__init__.py` 的公开组件导出面；当前正式数据管理页实际统计标签走 `zui/pages/data_management_page.py::render_content()` → `zui/pages/data_management_page_modules.statistics_tab_renderer.render_statistics_tab()`，未直接实例化本组件 | `tests/contracts/test_ui_component_unified_architecture.py` 保护统一 UI 组件 render/context/依赖注入契约；`tests/contracts/test_subpage_component_dependency_injection.py` 保护 `catalog_ui_service` 依赖声明与注入；`tests/e2e/test_data_management_components.py` 保护历史 `RenderContext` 构造、激活与渲染流程 | README 明确 `数据管理` 页只保留真实目录快照与正式入口提示；未把本组件单独定义为正式页面入口；`PROJECT_CONTRACTS.md` 的 UI 口径同样约束不得展示演示/模拟数据 | 若作为公开组件被调用，会读取注入的 `catalog_ui_service` 或 `zui/services/catalog_cache.py::get_catalog_ui_model()` → `zui/services/shared_resources.py::get_catalog_ui_service()` → `CatalogUIDataService`/CatalogService；下游只到 UI 表格/图表展示，不写数据、不触发下载、不改变训练、订单或仓位；间接影响止于公开导出和组件契约测试，因为正式页面统计标签已走 `statistics_tab_renderer.py` | 当前正式页面统计入口是 `zui/pages/data_management_page_modules/statistics_tab_renderer.py`；本组件没有 active 页面替代职责，但仍是 `zui.components` 公开导出和统一 UI 组件契约样本 | 冻结保留：保留公开 UI 组件 import surface 与契约测试样本；不扩张为正式页面入口 | 保留并记录；不删除；不改业务代码；若未来要删除，必须先确认 `zui.components.DataStatisticsComponent` 不再是公开导出契约，并同步删除/迁移相关契约与 e2e 测试 | `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zui/components/data_management/data_statistics.py zui/components/data_management/__init__.py zui/components/__init__.py tests/contracts/test_ui_component_unified_architecture.py tests/contracts/test_subpage_component_dependency_injection.py tests/e2e/test_data_management_components.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m py_compile zui/components/data_management/data_statistics.py zui/components/data_management/__init__.py zui/components/__init__.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/contracts/test_ui_component_unified_architecture.py tests/contracts/test_subpage_component_dependency_injection.py tests/e2e/test_data_management_components.py"` | 若无法同步迁移公开导出、统一 UI 组件契约测试和 e2e 历史构造测试，禁止因 `_render_legacy` 命名删除 |
| `zui/components/data_management/data_operations.py` | `_render_legacy()` 命中 legacy；语义是无 `RenderContext` 的 UI 兼容渲染路径；文件本体是统一 UI 组件架构下的数据操作组件，当前渲染为“导入 / 导出 / 清理 / 批量操作未接入正式后端”的入口提示，不展示假操作 tabs | 直接生产 import 是 `zui/components/__init__.py`、`zui/__init__.py` 与 `zui/components/data_management/__init__.py` 的公开组件导出面；当前正式数据管理页走 `zui/pages/page_renders.py::render_data_management()` → `zui/pages/data_management_page.py::render_content()` → `zui/pages/data_management_page_modules.render_simplified_download_tab/render_news_tab/render_statistics_tab/render_config_tab`，未直接实例化本组件 | `tests/contracts/test_ui_component_unified_architecture.py` 保护统一 UI 组件 render/context/依赖注入契约；`tests/contracts/test_subpage_component_dependency_injection.py` 保护 `data_adapter/refresh_manager` 依赖声明与注入；`tests/e2e/test_data_management_components.py` 保护历史 `RenderContext` 构造、激活、渲染和 `_query_single_stock` 服务调用；`tests/unit/zui/test_data_management_ui_governance.py` 保护本组件不再渲染未接入假操作 tabs | README 明确 `数据管理` 页只保留真实目录快照与正式入口提示，导入 / 导出 / 批量操作 / 未接入刷新按钮不再作为正式 UI 能力展示；`PROJECT_CONTRACTS.md` 未把本组件单独定义为正式页面入口，只定义数据管理和数据操作为底层/页面治理语境 | 上游若作为公开组件被调用，依赖注入 `data_adapter` 与 `refresh_manager`；当前默认渲染只输出正式入口提示，不读写 `runtime_data`、不写 `trad_data`、不触发 latest/history/manifest、调度或 schema 变化；历史辅助方法仅在显式调用 `_query_single_stock` 时读取注入的 `data_adapter.query_stock_data` 并可 best-effort 调用 `refresh_manager.refresh_data`；下游止于 UI 文案展示、公开导出面和契约测试，不改变模型、训练、reward、评估目标、订单或仓位 | 当前正式数据管理操作入口是 `zui/pages/data_management_page_modules/simplified_download_tab.py` 与其 `download_business_logic.py` 后台任务链；本组件没有 active 页面替代职责，但仍是 `zui.components` 公开导出和统一 UI 组件契约样本 | 冻结保留：保留公开 UI 组件 import surface、无假按钮治理护栏与契约测试样本；不扩张为正式操作页面入口 | 保留并记录；不删除；不改业务代码；若未来要删除，必须先确认 `zui.components.DataOperationsComponent` / `zui.DataOperationsComponent` 不再是公开导出契约，并同步删除或迁移统一 UI 组件契约、依赖注入契约、e2e 历史构造测试和 no-fake-action-tabs 治理测试 | `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zui/components/data_management/data_operations.py zui/components/data_management/__init__.py zui/components/__init__.py zui/__init__.py tests/contracts/test_ui_component_unified_architecture.py tests/contracts/test_subpage_component_dependency_injection.py tests/e2e/test_data_management_components.py tests/unit/zui/test_data_management_ui_governance.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m py_compile zui/components/data_management/data_operations.py zui/components/data_management/__init__.py zui/components/__init__.py zui/__init__.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/contracts/test_ui_component_unified_architecture.py tests/contracts/test_subpage_component_dependency_injection.py tests/e2e/test_data_management_components.py tests/unit/zui/test_data_management_ui_governance.py"` | 若无法同步迁移公开导出、统一 UI 组件契约测试、e2e 历史构造测试和 no-fake-action-tabs 治理测试，禁止因 `_render_legacy` 命名删除 |
| `zui/components/data_management/data_overview.py` | `_render_legacy()` 命中 legacy；语义是无 `RenderContext` 的 UI 兼容渲染路径；文件本体是统一 UI 组件架构下的数据概览组件，默认展示真实目录快照入口与空态，不提供演示/模拟数据兜底 | 直接生产 import 是 `zui/components/__init__.py`、`zui/__init__.py` 与 `zui/components/data_management/__init__.py` 的公开组件导出面；当前正式数据管理页走 `zui/pages/page_renders.py::render_data_management()` → `zui/pages/data_management_page.py::render_content()` → `zui/pages/data_management_page_modules.render_simplified_download_tab/render_news_tab/render_statistics_tab/render_config_tab`，未直接实例化本组件 | `tests/contracts/test_ui_component_unified_architecture.py` 保护统一 UI 组件 render/context/依赖注入契约；`tests/contracts/test_subpage_component_dependency_injection.py` 保护 `catalog_ui_service/catalog_display` 依赖声明与注入；`tests/e2e/test_data_management_components.py` 保护历史 `RenderContext` 构造、激活与渲染流程；`tests/unit/zui/test_data_management_ui_governance.py` 保护本组件不再展示未接入的增量/全量刷新按钮；`tests/ui/services/test_catalog_cache.py` 与 `tests/ui/services/test_shared_resources.py` 保护目录快照缓存与 shared resource 工厂 | README 明确 `数据管理` 页只保留真实目录快照与正式入口提示；未把本组件单独定义为正式页面入口；`PROJECT_CONTRACTS.md` 仅在底层接口治理语境定义数据管理/数据操作，不定义本组件为正式业务入口 | 上游若作为公开组件被调用，会通过显式按钮调用 `zui/services/catalog_cache.py::get_catalog_ui_model(include_detailed=True, force_refresh=True)` → `zui/services/shared_resources.py::get_catalog_ui_service()` → `CatalogUIDataService` → `CatalogService` 生成/读取真实目录快照；也可通过注入的 `catalog_display.render()` 展示 `CatalogDataStatusDisplay`；下游止于 UI 目录状态展示、公开导出面和契约测试，不写交易计划、不改 latest/history/manifest、不触发调度入口，不改变模型、训练、reward、评估目标、订单或仓位 | 当前正式数据管理页入口是 `zui/pages/data_management_page_modules/*`；真实目录快照展示的组件链是 `CatalogUIDataService` + `CatalogDataStatusDisplay`；本组件没有 active 页面替代职责，但仍是 `zui.components` 公开导出、目录快照空态治理和统一 UI 组件契约样本 | 冻结保留：保留公开 UI 组件 import surface、真实目录快照展示护栏与契约测试样本；不扩张为正式页面入口 | 保留并记录；不删除；不改业务代码；若未来要删除，必须先确认 `zui.components.DataOverviewComponent` / `zui.DataOverviewComponent` 不再是公开导出契约，并同步删除或迁移统一 UI 组件契约、依赖注入契约、e2e 历史构造测试、目录快照刷新治理测试以及 catalog cache/shared resource 测试 | `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zui/components/data_management/data_overview.py zui/components/data_management/__init__.py zui/components/__init__.py zui/__init__.py zui/services/catalog_cache.py zui/services/shared_resources.py zui/services/catalog_ui_data_service.py zui/components/catalog_data_status_display.py tests/contracts/test_ui_component_unified_architecture.py tests/contracts/test_subpage_component_dependency_injection.py tests/e2e/test_data_management_components.py tests/unit/zui/test_data_management_ui_governance.py tests/ui/services/test_catalog_cache.py tests/ui/services/test_shared_resources.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m py_compile zui/components/data_management/data_overview.py zui/components/data_management/__init__.py zui/components/__init__.py zui/__init__.py zui/services/catalog_cache.py zui/services/shared_resources.py zui/services/catalog_ui_data_service.py zui/components/catalog_data_status_display.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/contracts/test_ui_component_unified_architecture.py tests/contracts/test_subpage_component_dependency_injection.py tests/e2e/test_data_management_components.py tests/unit/zui/test_data_management_ui_governance.py tests/ui/services/test_catalog_cache.py tests/ui/services/test_shared_resources.py"` | 若无法同步迁移公开导出、统一 UI 组件契约测试、e2e 历史构造测试、目录快照刷新治理测试以及 catalog cache/shared resource 测试，禁止因 `_render_legacy` 命名删除 |
| `zservices/preflight/import_surface_audit_service.py` | 文件头命中 `migrate shims`；语义是只读扫描生产链路代码中的 `scripts.*` 依赖与迁移期导入面依赖，生成 facts-only 审计报告；不是业务 shim 本体 | 正式周期消费者为 `zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_trading_plan_offline_eval.py`，在交易计划离线评估任务中 best-effort 写 `runtime_data/import_surface_audit_last.json` 并把摘要写入 task metadata；质量门消费者为 `tools/checks/no_scripts_imports_gate.py`，用 `generate_import_surface_audit_report(write=False)` 阻止生产代码暗依赖 `scripts.*` | `tests/unit/zservices/test_import_surface_audit_service.py` 保护在临时 repo_root 下发现 `scripts.*` 导入、无异常时输出 `status=ok`，并保持 facts-only 报告结构 | `docs/tech_debt_governance.md` 已把 `runtime_data/import_surface_audit_last.json` 登记为导入面审计运行态事实来源；README/PROJECT_CONTRACTS 未定义它为交易、模型或资金裁决入口 | 上游数据源是仓内源码 AST（`zservices/zui/zcore/zinfra/bootstrap_app_services.py/web_ui.py/app.py`）与 `KNOWN_SHIM_MODULES` 空白名单；输出是 `runtime_data/import_surface_audit_last.json` 与 `runtime_data/import_surface_audit_history/*`；下游是离线评估 task metadata、技术债治理读数和 `no_scripts_imports_gate`；不读行情、不写交易计划、不改 selector/RL 模型、不改变订单、仓位、reward 或正式评估目标 | 替代入口无；若删除，需要先替代 `no_scripts_imports_gate` 与周度离线评估中的导入面审计证据，否则会失去“生产代码是否暗依赖 scripts/shim”的自动事实来源 | 明确保留：仍服务正式只读治理/质量闸门链；命中来自审计对象描述，不是旧入口可删证据 | 保留并记录；不删除；不改业务代码；后续若要改扫描口径，必须同步更新 `tools/checks/no_scripts_imports_gate.py`、测试和技术债 SSOT 说明 | `docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check zservices/preflight/import_surface_audit_service.py tools/checks/no_scripts_imports_gate.py tests/unit/zservices/test_import_surface_audit_service.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m py_compile zservices/preflight/import_surface_audit_service.py tools/checks/no_scripts_imports_gate.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m pytest -q -o addopts='' tests/unit/zservices/test_import_surface_audit_service.py"`；`docker compose exec -T scheduler_iofast sh -lc "cd /app && python tools/checks/no_scripts_imports_gate.py"` | 若无法替代 `runtime_data/import_surface_audit_last.json`、离线评估 metadata 和 `no_scripts_imports_gate`，禁止因 `shim` 关键词删除 |
