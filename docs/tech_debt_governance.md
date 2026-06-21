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
- Import Linter 硬阻断（2026-06-20，北京时间）：`DISTRIBUTION_RISK_OBSERVATION_FEATURE_COLUMNS` 已从 `zservices.providers.distribution_risk_feature_provider` 收口到 `share.contracts.distribution_risk_contracts`，`strategies.ai_traders.trader_stable_observation` 不再反向导入 `zservices`；Docker/app `lint-imports --config pyproject.toml` 已从 2 broken contracts 修复为 8 kept / 0 broken，主 CI 使用同一条命令 fail-fast。
- Local import inventory（2026-06-20，北京时间）：新增只读工具 `tools/checks/local_import_inventory.py --summary-only`，当前固定口径扫描 `bootstrap_app_services.py/share/tools/zservices/zui` 得到函数/方法内 import `852` 条，其中 `composition_or_di_bootstrap=18`、`optional_or_heavy_dependency=47`、`stdlib_local_import=58`、`zservices_business_or_scheduler_local_import=393`；本工具只做分类和盘点，不写运行态产物，不作为业务入口。本轮已将 `zui/services/system_tools_data_service.py` 中 scheduler defaults 的 2 个函数内 import 顶层化为可恢复导入，并用 AST 边界测试防回流；`zui/components/data_management/data_overview.py` 与 `zui/pages/evolution_monitoring_page.py` 的 readiness gate 只读 UI local import 也已顶层化为可恢复导入；`tools/benchmarks/cache_performance.py` 的 `ICacheManager` benchmark import 已顶层化到仓库路径初始化之后；`tools/diagnostics/backfill_missing_date_snapshots.py` 的轻量 `DataType` import 已顶层化，下载 core/service 重依赖仍保留函数内导入；`tools/diagnostics/daily_workflow_smoke.py` 的轻量 `DataUpdateTaskType` import 已顶层化，scheduler 运行依赖仍保留函数内导入；`zui/pages/data_management_page.py` 的重复 `streamlit` / `logging` 函数内 import、`zui/base/base_page.py` 的 `logging` local import、`zui/pages/data_management_page_modules/statistics_tab_renderer.py` 的只读扫描标准库 local import、`simplified_download_tab.py` 的 global versioned 只读状态标准库 local import、`download_business_logic.py` 的 UI 错误展示和时间计算标准库 local import、`zui/page_factory.py` 与 `tools/diagnostics/date_range_smoke.py` 的 `traceback` local import、`tools/optuna_research_runtime_helpers.py` 与 `tools/pytest/testing/batch_update_datatype_imports.py` 的标准库 local import、`zui/components/data_management/*` 的 `contextlib` local import、`tools/diagnostics/unified_metadata_recent_consistency_check.py` 的 `random` local import、`zui/services/enhanced_status_cache_manager.py` 的 `hashlib` local import、`zui/services/optimized_status_service.py` 的 `uuid` local import、`share/utils/stock_selection_feature_builders*.py` 的 `json` local import、`tools/architecture/architecture_validator.py` 的 `argparse` local import、`tools/git/git_upload_validator.py` 的 `subprocess` local import 已改用既有顶层导入；上述边界均已补 AST 防回流测试。
- Local import 剩余三分类（2026-06-20，北京时间）：对当前 `852` 条 no-write 复核后，已不建议继续机械降数。必须保留运行边界约 `65` 条，主要是 bootstrap/DI 与 pandas/sklearn/torch/lightgbm 等重依赖；必须保留或需领域测试重构约 `556` 条，集中在 `zservices/trading`、`zservices/jobs/data_update_scheduler`、`zservices/training` 和策略/风控边界；UI 懒加载工厂约 `30` 条（`zui/pages/page_renders.py`、`zui/services/shared_resources.py`）应保留；交易计划 UI 约 `63` 条需单独做页面消费者复核；剩余 reviewable UI/tools 约 `20` 条多为 DI、可选依赖或页面桥接，不纳入轻量 local import 批次。当前仅剩 `3` 条低风险标准库候选位于 RL 评估/训练审计工具，继续处理前必须按 RL/训练评估边界单独复核；本轮停止 local import 机械治理，后续优先回到 shim 分类、canonical consumer 收口或 zservices 职责地图治理。
- 顶层 shim 治理（2026-06-21，北京时间）：`zservices/preflight` 顶层兼容 shim、`zservices/trading/replay_tool_index_service.py` 与 `zservices/data/trad_data_asset_index_service.py` 已按 runtime 零消费者证据删除，并由 AST 测试禁止回流。
- Preflight consumer canonical 收口（2026-06-21，北京时间）：`zui/pages/promotion_review_page.py`、`zui/pages/system_overview_cognitive_readout_helpers.py`、`tools/diagnostics/cognitive_review_smoke.py`、`tools/diagnostics/build_rl_step_d_candidate_lane_evidence.py` 与 `tools/diagnostics/build_profit_path_diagnostics.py` 已从底层 readout/offline service 直连迁到 `preflight/readout/index_service.py` 或 `preflight/offline_eval_compare/index_service.py`；仅改 import surface，不改函数参数、输出路径、schema、写盘语义或正式消费者。
- Held action compare CLI canonical 收口（2026-06-21，北京时间）：`tools/diagnostics/build_held_action_same_direction_assist_apply_candidate_compare.py` 已改从 `preflight/offline_eval_compare/index_service.py` 导入 held-action compare 默认常量、minimal evidence helper 与生成函数；canonical 入口仅补 re-export，不改 helper 实现、输出路径、schema、写盘语义或正式消费者。
- Preflight consumer canonical 收口追加批次（2026-06-21，北京时间）：`zui/pages/cloud_review_settings_page.py` 已改走 `preflight/readout/index_service.py`；`zui/pages/system_overview_page.py`、`tools/diagnostics/mirror_context_hub_to_mongo.py`、`tools/diagnostics/query_context_hub_index.py` 已改走 `preflight/asset_manifest/index_service.py`；`tools/diagnostics/build_structure_intent_research_readout.py`、`tools/diagnostics/build_theme_structure_research_readout.py`、`tools/diagnostics/build_theme_structure_forward_validation.py` 已改走 `preflight/research_replay_sandbox/index_service.py`。本批只收 import surface 与测试 monkeypatch 目标，不改输出路径、schema、写盘语义或正式消费者。
- Local import inventory 追加批次（2026-06-21，北京时间）：在不碰交易主链、训练、调度、资金、订单、仓位的前提下，`tools/checks/no_scripts_imports_gate.py`、`tools/diagnostics/build_structure_intent_phase1a_probe.py`、`tools/diagnostics/build_weekly_s1_s3_readonly_probe.py` 的低风险 ordinary business local import 已顶层化并补 AST 防回流；Docker/app 当前 `local_import_inventory.py --summary-only` 为 `848` 条，其中 `zservices_business_or_scheduler_local_import=389`。
- Preflight readout / research sandbox 追加收口（2026-06-21，北京时间）：`tools/diagnostics/build_evidence_chain_freshness.py`、`tools/diagnostics/d1d2_evidence_chain_report.py`、`tools/diagnostics/build_fix_jiaqiang_stage1_rootcause_review.py`、`tools/diagnostics/build_held_quality_for_team_gate_shadow.py`、`tools/diagnostics/build_style_fit_shadow_report.py`、`tools/diagnostics/build_weekly_s1_s3_readonly_probe.py` 已改走 `preflight/readout/index_service.py`；`tools/diagnostics/build_structure_intent_phase1a_probe.py` 已改走 `preflight/research_replay_sandbox/index_service.py`。`analyze_continuation_shadow_held_windows.py` 仍直接使用 phase1a service 的私有 helper，暂不纳入 canonical。
- Preflight canonical 防回流护栏追加（2026-06-21，北京时间）：`build_cloud_review_payload.py`、`build_context_hub_manifest.py`、`build_cognitive_asset_manifest.py`、`build_evaluation_asset_manifest.py`、`cache_governance_inventory.py`、`formal_fallback_inventory.py`、`raw_snapshot_coverage_audit.py`、`build_rl_step_c_system_review.py`、`build_rl_attribution.py`、`build_held_action_score_report.py` 已纳入 canonical consumer guard；本批只补 AST 防回流，不执行写产物 CLI，不改输出路径、schema 或正式消费者。
- Preflight canonical 防回流护栏追加 2（2026-06-21，北京时间）：`zui/services/manual_review_data_service.py`、`zui/pages/system_overview_page.py` 的 context_hub Mongo readout、`mirror_context_hub_to_mongo.py` 与 `query_context_hub_index.py` 的 Mongo 查询/镜像入口已纳入 canonical consumer guard；本批只补 AST 防回流，不改 UI/readout 行为、不写 Mongo、不刷新 context_hub 文件。
- Trading replay canonical 防回流护栏追加（2026-06-21，北京时间）：`tools/run_production_aligned_replay.py`、`tools/backfill_trader_plans.py`、`tools/diagnostics/build_held_action_replay_sandbox.py` 已纳入 `zservices.trading.replay.index_service` canonical consumer guard；本批只补 AST 防回流，不改 replay、backfill、sandbox 的参数、输出路径或写盘语义。
- Local import inventory 追加批次 2（2026-06-21，北京时间）：`zui/pages/system_overview_page.py` 的 Redis readout cache local import 已改为顶层可恢复导入；`zui/services/manual_review_data_service.py` 的 D1/D2 summarizer 已改为顶层可恢复 canonical 导入。Docker/app 当前 `local_import_inventory.py --summary-only` 为 `845` 条，其中 `zservices_business_or_scheduler_local_import=386`。
- Local import inventory 追加批次 3（2026-06-21，北京时间）：`zui/services/system_tools_data_service.py` 的 `psutil` 与 background service manager、`zui/pages/trading_plan_page_modules/trading_plan_page_exporters.py` 的 `io`、`zui/pages/trading_plan_page.py` 的 `json` / `ZoneInfo`、`zui/services/catalog_ui_data_service.py` 的 `resolve_data_dir` 已完成低风险顶层化并补 AST 防回流。Docker/app 当前 `local_import_inventory.py --summary-only` 为 `837` 条，其中 `stdlib_local_import=55`、`zinfra_runtime_local_import=49`、`zservices_business_or_scheduler_local_import=385`。
- Local import inventory 追加批次 4（2026-06-21，北京时间）：只读配置 UI 的低风险 local import 已顶层化为可恢复导入：`zui/pages/data_management_page_modules/config_tab_renderer.py`、`zui/pages/system_introspection_page.py`、`zui/pages/system_overview_page.py` 的 `zinfra.config`，以及 `zui/pages/trade_switches_page.py` 的 `config.unified_config_v2`。Docker/app 当前 `local_import_inventory.py --summary-only` 为 `832` 条，其中 `other=223`、`zinfra_runtime_local_import=46`、`zservices_business_or_scheduler_local_import=385`。
- Local import inventory 追加批次 5（2026-06-21，北京时间）：`zui/pages/stock_pool_stats_page.py` 的只读 Universe 展示依赖已改为顶层可恢复导入，保留 manager/config 不可用时返回空态/跳过配置的原语义。Docker/app 当前 `local_import_inventory.py --summary-only` 为 `830` 条，其中 `other=221`、`zinfra_runtime_local_import=46`、`zservices_business_or_scheduler_local_import=385`。
- Local import inventory 追加批次 6（2026-06-21，北京时间）：`zui/pages/data_management_page.py` 的 `zui.base.base_page` 测试注入型 local import 已改为顶层导入，保留同步 Streamlit mock 的原语义；页面标签页模块桥接和下载服务入口暂不机械治理。Docker/app 当前 `local_import_inventory.py --summary-only` 为 `829` 条，其中 `other=220`、`zinfra_runtime_local_import=46`、`zservices_business_or_scheduler_local_import=385`。
- Local import inventory 追加批次 7（2026-06-21，北京时间）：`zui/pages/data_management_page_modules/simplified_download_tab.py` 的下载类型常量 local import 已改为顶层可恢复导入，保留配置不可用时不传 `selected_type_values` 的原降级语义。Docker/app 当前 `local_import_inventory.py --summary-only` 为 `828` 条，其中 `other=219`、`zinfra_runtime_local_import=46`、`zservices_business_or_scheduler_local_import=385`。
- Local import inventory 追加批次 8（2026-06-21，北京时间）：`tools/benchmarks/cache_performance.py` 的 `UnifiedDataManager` benchmark 依赖和 `zui/pages/data_management_page_modules/download_business_logic.py` 的 `StockPoolManagerFactory` 已改为顶层可恢复导入，并补 AST 防回流。Docker/app 当前 `local_import_inventory.py --summary-only` 为 `826` 条，其中 `other=218`、`zinfra_runtime_local_import=45`、`zservices_business_or_scheduler_local_import=385`。
- Local import inventory 追加批次 9（2026-06-21，北京时间）：`zui/pages/data_management_page.py` legacy adapter 的 `get_stock_symbols_for_download` 桥接已改为顶层导入；`render_content` 的标签页模块桥接仍保留函数内导入，以维持现有页面装配和测试 patch 语义。Docker/app 当前 `local_import_inventory.py --summary-only` 为 `825` 条，其中 `other=217`、`zinfra_runtime_local_import=45`、`zservices_business_or_scheduler_local_import=385`。
- Local import inventory 追加批次 10（2026-06-21，北京时间）：5 个 stock-selection 手工/只读资产 CLI 的 `config.path_manager` 已改为顶层模块导入，服务实现仍保留在 `main()` 内，避免提前加载训练服务：`tools/build_sector_moneyflow_feature_research.py`、`tools/build_stock_selection_factor_governance.py`、`tools/build_stock_selection_quality_regime_slice.py`、`tools/build_stock_selection_quality_snapshot.py`、`tools/build_stock_selection_quality_weekly_rollup.py`。Docker/app 当前 `local_import_inventory.py --summary-only` 为 `820` 条，其中 `other=212`、`zinfra_runtime_local_import=45`、`zservices_business_or_scheduler_local_import=385`。
- Local import inventory 追加批次 11（2026-06-21，北京时间）：5 个 research-only `tmp_*_probe` 的 `share.utils.tradability_snapshot_loaders` 已改为顶层导入，并补 AST 防回流；这些脚本仍保持临时研究探针定位，不接正式交易/训练/调度主链。Docker/app 当前 `local_import_inventory.py --summary-only` 为 `815` 条，其中 `share_layer_local_import=44`、`zinfra_runtime_local_import=45`、`zservices_business_or_scheduler_local_import=385`。
- Local import inventory 追加批次 12（2026-06-21，北京时间）：`tools/tmp_stable_selector_boundary_feature_probe_20260520.py` 与 `tools/tmp_trend_selector_propagation_probe_20260520.py` 的 research-only helper/local-loader 导入已顶层化，并补 AST 防回流；未执行探针脚本，未写 `runtime_data/tmp`。Docker/app 当前 `local_import_inventory.py --summary-only` 为 `812` 条，其中 `other=210`、`share_layer_local_import=43`、`zinfra_runtime_local_import=45`、`zservices_business_or_scheduler_local_import=385`。
- 第一批 tests-only 清理（2026-04-26，北京时间）：`zcore/domain/environment_data_partitioner.py` 与 `zservices/data/core/metadata_fallback_logger.py` 已按“无生产消费者 + 替代入口清楚 + Docker 子集验证通过”完成退役；后续扫描不应再把这两条作为待办。
- Top10 清理第一至第三批（2026-04-26，北京时间）：日志旧导入面 `zservices/monitoring/logging/*`、无实际业务消费者的 `zinfra/persistence/services/base_data_download_service.py`、旧通用训练服务链 `zservices/training/training_service.py` + `zcore/training/model_selector.py` 已退役；正式日志入口为 `zinfra.logging.log_config`，正式下载入口为 `zservices.data.unified_download_service.UnifiedDataDownloadService`，正式训练入口以 RL/LGBM runtime 与 shadow training service 为准。

### index shim 三分类验收快照（2026-06-20，北京时间）

| 分类 | 当前对象 | 治理状态 | 后续动作 |
| --- | --- | --- | --- |
| 保留兼容薄 shim | 无 | 当前已完成本批 runtime 零消费者 shim 删除 | 后续如需新增兼容面，必须先复核消费者与替代入口 |
| 已删除 | `zservices/preflight/*_index_service.py`、`zservices/preflight/data_update_scheduler_preflight.py`、`zservices/trading/candidate_generation_config_registry.py`、`zservices/trading/replay_tool_index_service.py`、`zservices/trading/team_gate_long_window_compare_summary_helpers.py`、`zservices/data/trad_data_asset_index_service.py` | 用户已确认删除；删除前 runtime 零消费者，删除后由 AST 测试禁止回流 | 如需恢复，只能恢复为纯 re-export，并重新复核消费者 |
| 暂不删除 / 待迁移 | 无 | 当前已完成本批零消费者 shim 删除与 data asset-index implementation 迁移 | 后续若要删除兼容薄 shim，必须再次复核外部/历史消费者 |

- `zservices/trading/candidate_generation_config_registry.py` 已删除；删除前两个 scheduler 旧入口消费者已迁移到 `zservices.trading.candidate_generation_config.index_service`，且生产/UI/工具精确导入扫描为零，当前由 retired shim AST 护栏禁止回流。
- `zservices/trading/team_gate_long_window_compare_summary_helpers.py` 已删除；删除前生产/UI/工具精确导入扫描为零，canonical 替代入口为 `zservices.trading.team_gate_long_window_compare_summary.index_service`，当前由 retired shim AST 护栏禁止回流。`trading/replay` 当前保持旧 `replay_tool_index_service.py` 已删除和禁止回流状态；直接消费 replay 底层服务的正式/研究回放链路需另行领域复核，不用薄 shim 测试强制迁移。
- `zservices/trading/replay/index_service.py` 是 production-aligned replay、held-action replay sandbox 与 trading-plan backfill 的 canonical 聚合入口；当前直接导入底层 replay service 的消费者已分类为研究 CLI、scheduler 离线评估、Team Gate compare 或 replay 服务内部互调，暂不机械迁移。新增 `tests/unit/zservices/test_trading_replay_canonical_consumer_guard.py` 把这些既有直接消费者固定为 allowlist，新增生产/UI/工具消费者必须优先接 `zservices.trading.replay.index_service`。

## `zservices` 五域职责地图（2026-06-20，北京时间）

- 本段只记录当前代码事实与下一步治理边界，不新增第二套架构，不以“行数下降”作为单独目标。
- 当前规模快照：排除 tests/runtime_data/trad_data/logs/htmlcov 后，全仓 Python `1172 files / 440624 lines`；`zservices=424 files / 220423 lines`，约占 `50.0%`。五个最大子域为 `trading=72 / 50840`、`preflight=89 / 46772`、`training=57 / 37606`、`data=44 / 18842`、`jobs=43 / 14939`。
- 治理目标：把 `zservices` 从“万能桶”读法收口为 `canonical service / readout diagnostics / research sandbox / cli-scheduler adapter` 四类，后续每次只选一个低风险边界迁移。
- 2026-06-20 复核结论：问题仍存在，但治理方式应继续采用“小步迁移 + 兼容 shim + 回归测试”，不做跨域搬家或一次性目录重构。
- 2026-06-20 二次地图补齐：`docs/architecture/zservices_three_layer_map.md` 已补 `training/jobs/data` 第二层只读职责地图，明确 training runtime/helper/readout/shadow、jobs scheduler/request/handler/readout、data download/gap-analysis/readout/web-adapter 边界；本次不做物理迁移。
- 剩余暂停区：
  - `trading` 暂停触碰订单、资金、仓位、`risk_hard_limits`、governance cap、Team Signals 正常路径、Position Sizing 正常路径。
  - `training` 暂停触碰 reward、observation、action、训练参数、registry 写入、manifest/latest/history 与模型产物。
  - `data` 暂停触碰下载 Core 行为、schema、缓存/数据库写入和 SSOT 路径。
  - `jobs` 暂停触碰正式 request 消费者、调度入口和 latest/history 写入顺序。
- 下一批无伤候选：优先继续迁移 facts-only diagnostics、metadata/readout helper、artifact 组装壳、CLI report/progress helper；每次只迁一个边界，并用现有 Docker/app 子集验证锁住行为。

### 四类集中问题复核结论（2026-06-20，北京时间）

- 核心链路文件过度集中：问题存在，且仍需要治理。当前 `trading_plan_generation_service_generate.py=1524` 行、`trading_plan_generation_service_team_signals.py=1865` 行、`trading_plan_generation_service_position_sizing.py=1776` 行；虽然较早期已拆薄，但交易计划链仍是正式交易语义最密集区域。治理方式只允许先抽 facts-only diagnostics、metadata/artifact 组装、输出包装纯壳；Team Signals、Position Sizing、订单、资金、仓位、风控裁决仍列为暂停区。
- README 靠文档补设计：问题已显著缓解，但仍需要保持治理纪律。当前 `README.md=434` 行，已从长篇动态流水压缩为入口、事实和红线；后续不得把一次性命令、字段流水、实验结果重新写回 README，应放到专题 howto、架构契约、模型版本账本或 runtime 读板。
- 工具脚本承载业务逻辑：问题已阶段性缓解，但不能宣称结束。当前 `tools/run_stock_selector_quality_repair.py=358` 行、`tools/run_rl_manual_compat_training.py=957` 行；剩余厚度靠近训练子进程、registry、repair 写盘、selector 矩阵和推荐状态，继续治理必须只选 report/progress/context 等薄壳，不碰训练参数、registry、manifest/latest/history、adopt、delete/rebuild。
- `zservices` 万能桶：问题存在，且是中期治理主线。当前五个最大子域仍承载正式服务、只读诊断、研究回放、promotion evidence、CLI/scheduler 适配等多类职责；治理目标不是机械搬目录，而是让消费者读到明确 canonical 入口，让 shim 只服务兼容，避免正式链路和研究/诊断链路互相脑裂。

- 是否需要治理：需要，但按低风险小步治理，不做一次性重构。直接大搬家会伤到交易计划、训练产物、数据 SSOT、调度入口和最新产物指针，业务风险高于收益。
- 如何无伤治理：每次只移动一个边界，保留兼容 shim，补消费者或防回流测试，Docker/app 跑目标 ruff/pytest/diff-check；任何涉及 schema、路径、调度、latest/history/manifest、资金、订单、仓位、正式裁决的改动都必须暂停转高风险评审。
- 可用性收益：新人和新 AI 更容易找到正式入口，工具脚本更像 thin CLI wrapper，README 不再混入动态流水，preflight/trading/training/data/jobs 的职责读法更稳定。
- 可维护性收益：减少重复入口和隐性业务逻辑，降低改一处漏一处的概率；通过防回流测试把“不能再接 shim”变成可执行约束。
- 剩余工作量粗估：README 入口治理已完成大半；两个点名工具脚本已完成主要薄壳迁移但仍需谨慎收尾；交易计划链和 `zservices` 五域属于中期治理，建议继续按每轮 1 个低风险边界推进，避免跨域重构。

### 四类集中问题最终治理报告（2026-06-20，北京时间）

- 已完成项：
  - 交易计划生成主链：`trading_plan_generation_service_generate.py` 已完成多轮 facts-only diagnostics、metadata/artifact、输出路径与写盘 helper 下沉；当前剩余顶层函数进入 reentry/risk/policy/position-sizing/exit-policy/order-builder/main-flow 暂停区，并有 AST allowlist 与文档覆盖测试。
  - 工具脚本：`tools/run_stock_selector_quality_repair.py` 已降到 `358` 行，主 flow 编排转发到 flow helper；`tools/run_rl_manual_compat_training.py` 已降到 `957` 行，report/progress/screening/paired diagnostic/runtime hooks/pass schedule/exit kwargs 等薄壳下沉到 runtime helper。
  - README：当前 `README.md=434` 行，已从动态流水压缩为正式入口、禁止误读和权威文档链接；后续重复口径不得回流 README。
  - `zservices` 五域：`docs/architecture/zservices_three_layer_map.md` 已覆盖 preflight/trading/training/jobs/data 职责地图；preflight 已完成多组 canonical index 入口收口，data/jobs asset-index 消费者已收口到 canonical 入口。
- 验证项：
  - trading boundary：`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py`、`tests/unit/zservices/trading/test_trading_plan_generation_team_signals_boundary.py`、`tests/unit/zservices/trading/test_trading_plan_generation_position_sizing_boundary.py`。
  - tools thin-wrapper：`tests/unit/tools/test_run_stock_selector_quality_repair.py`、`tests/unit/test_run_rl_high_budget_training.py`。
  - zservices canonical：preflight canonical/shim、防回流、data asset-index canonical 消费者与 jobs asset-index refresh 目标测试。
  - 质量检查：Docker/app 目标 ruff passed；trading boundary `74 passed`；tools thin-wrapper `165 passed`；preflight/data/jobs canonical 入口 `51 passed`；目标 `git diff --check` passed，仅既有 CRLF/LF warning。
- 未动高风险项：
  - 不动订单、资金、仓位、`risk_hard_limits`、governance cap、Team Signals 正常路径、Position Sizing 正常路径。
  - 不动 selector factor matrix rebuild/retrain/adopt、registry、manifest/latest/history。
  - 不动 RL training subprocess、reward/observation/action、训练参数、registry snapshot、manifest/latest/history、模型产物。
  - 不动 data 下载 Core、schema、缓存/数据库写入、jobs 正式 request 消费者和调度入口。
- 后续建议：
  - 本阶段目标以“可控治理完成”收口，不再为降行数硬拆。
  - 下一阶段若继续治理，应单独选一个边界做高风险评估；优先候选是只读 report/context/facts-only helper，禁止直接跨入正式交易、训练或数据写入语义。

### 四类集中问题阶段完成审计（2026-06-20，北京时间）

- 当前结论：四类问题均真实存在；本阶段已从“无边界堆叠”推进到“有 canonical 入口、有暂停区、有防回流测试”的可控治理状态，但不应宣称全部技术债清零。
- 已完成状态变化：
  - `README.md` 当前 `434` 行，入口文档已从动态流水压缩为正式入口、事实和红线。
  - `tools/run_stock_selector_quality_repair.py` 当前 `358` 行，主 flow 编排已下沉，旧 CLI/API 入口保留为兼容转发壳。
  - `tools/run_rl_manual_compat_training.py` 当前 `957` 行，report/progress/screening/paired diagnostic/runtime hooks/pass schedule/exit kwargs 等薄壳已下沉，训练参数、registry、manifest/latest/history 未动。
  - `preflight` 已有 `asset_manifest`、`coverage_readiness`、`context_hub_mongo`、`governance_inventory`、`offline_eval_compare`、`readout`、`research_replay_sandbox`、`scheduler_preflight_guard` canonical index 入口，并有消费者防回流测试。
- 已锁定暂停区：
  - 交易计划剩余逻辑进入 reentry/risk/policy/Team Signals/Position Sizing/order-builder/写盘语义，不为降行数硬拆。
  - selector repair 剩余逻辑靠近 factor matrix、history rebuild、LGBM retrain、auto adopt、registry、manifest/latest/history，不在本阶段继续迁移。
  - RL manual compat 剩余逻辑靠近 training subprocess、registry snapshot、progress timing、manifest/latest/history、训练参数，不在本阶段继续迁移。
  - `data` canonical 实现归属反转、`jobs` 正式调度入口迁移、`training` 模型产物治理均需单独高风险评估。
- 本阶段验证结果：
  - Docker/app：目标 ruff passed。
  - Docker/app：trading boundary 测试 `74 passed`。
  - Docker/app：tools thin-wrapper 测试 `165 passed`。
  - Docker/app：preflight/data/jobs canonical 入口测试 `51 passed`。
  - Docker/app：目标 `git diff --check` passed，仅既有 CRLF/LF warning。
- 后续治理建议：下一轮只选一个低风险边界继续推进，不做跨域搬家或一次性大拆。

### `run_rl_manual_compat_training.py` manual runtime hooks 字典下沉（2026-06-20，北京时间）

- 我们想做什么
  - 将 `_build_manual_trader_report_runtime()`、`_build_manual_paired_same_pool_diagnostic_runtime()`、`_build_manual_high_budget_screening_stage_runtime()` 中维护的 hook 字典，下沉到 `tools/rl_manual_compat_runtime_helpers.py`；主脚本只通过 `globals()` 转发旧私有入口上下文。
- 为什么要做
  - 这三个函数只负责把已有依赖函数打包给 trader report、paired same-pool diagnostic、screening stage runtime，不改变训练命令、筛选规则、registry snapshot、manifest/latest/history、模型产物或正式训练参数。下沉后主脚本从 `1009` 行降到 `981` 行，继续靠近 thin CLI/runtime wrapper。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_manual_compat_training._build_manual_*_runtime` 入口仍可调用；
  - runtime 字典仍从主模块 `globals()` 读取，保留既有 monkeypatch/import surface；
  - Docker/app 目标 ruff 与 `tests/unit/test_run_rl_high_budget_training.py` 通过。
- 影响面结论
  - 数据源：无新增数据源；不读写业务数据。
  - 消费者：`run_rl_manual_compat_training.py` 的 trader report、paired same-pool diagnostic、screening stage runtime 组装；旧 `run_rl_high_budget_training.py` 兼容导入面；相关单测。
  - 确认不受影响：训练 subprocess、候选选择、continue source、registry 写入、manifest/latest/history、模型产物、正式训练参数、调度入口均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py` 与本记录即可；不需要回滚业务数据或模型产物。
- 本轮验证结果
  - Docker/app：目标 ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `110 passed`。

### `run_rl_manual_compat_training.py` inner training command hook 构造下沉（2026-06-20，北京时间）

- 我们想做什么
  - 将 `_build_high_budget_inner_training_command()` 中的 command hooks 构造，下沉到 `tools/rl_manual_compat_runtime_helpers.py::_build_high_budget_inner_training_command_with_module_hooks()`；主脚本只传 `globals()` 与原始命令参数。
- 为什么要做
  - 这段逻辑只负责把 `_selected_reward_candidate_traders_requiring_regression` 与 `_ensure_allow_diagnostic_schedule_flag` 两个既有 hook 传入 runtime helper，不改变训练命令生成规则、schedule、seed、trader 列表、subprocess、registry、manifest/latest/history 或模型产物。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_manual_compat_training._build_high_budget_inner_training_command` 入口仍可调用；
  - 旧 monkeypatch 面仍从主模块 `globals()` 读取；
  - Docker/app 目标 ruff 与 `tests/unit/test_run_rl_high_budget_training.py` 通过。
- 影响面结论
  - 数据源：无新增数据源；不读写业务数据。
  - 消费者：high-budget pass/screening 执行前的 inner training command 组装、旧 `run_rl_high_budget_training.py` 兼容导入面、相关单测。
  - 确认不受影响：训练执行命令的字段语义、candidate regression 判定、diagnostic schedule flag、训练参数、registry、manifest/latest/history、模型产物、调度入口均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py` 与本记录即可；不需要回滚业务数据或模型产物。
- 本轮验证结果
  - Docker/app：目标 ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `110 passed`。

### `run_rl_manual_compat_training.py` active-task module hooks 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 将 `_publish_high_budget_progress_update()` 与 `_finalize_stale_high_budget_progress()` 中的 active-task hook 组装，下沉到 `tools/rl_manual_compat_runtime_helpers.py::_publish_high_budget_progress_update_with_module_hooks()` 与 `_finalize_stale_high_budget_progress_with_module_hooks()`；主脚本只传 `globals()`。
- 为什么要做
  - 这两个 wrapper 只负责 progress 写盘时临时注入 `remove_active_training_task / upsert_active_training_task`，不改变训练命令、子进程、registry、manifest/latest/history、模型产物或正式训练参数。下沉后主脚本从 `978` 行降到 `972` 行。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_manual_compat_training._publish_high_budget_progress_update` 与 `_finalize_stale_high_budget_progress` 入口仍可调用；
  - 旧 monkeypatch 面仍从主模块 `globals()` 读取；
  - Docker/app 目标 ruff 与 `tests/unit/test_run_rl_high_budget_training.py` 通过。
- 影响面结论
  - 数据源：无新增数据源；只影响 runtime progress/active-task 留痕 wrapper。
  - 消费者：high-budget progress 写盘、终态 stale progress finalize、旧 `run_rl_high_budget_training.py` 兼容导入面、相关单测。
  - 确认不受影响：训练 subprocess、候选选择、continue source、registry 写入、manifest/latest/history、模型产物、正式训练参数、调度入口均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py` 与本记录即可；不需要回滚业务数据或模型产物。
- 本轮验证结果
  - Docker/app：目标 ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `110 passed`。

### `run_rl_manual_compat_training.py` pass1 schedule helper 复用（2026-06-20，北京时间）

- 我们想做什么
  - 将 `main()` 里两段 pass1 schedule 手写组装，改为复用既有 `tools/rl_manual_compat_runtime_helpers.py::_build_high_budget_pass_schedule()`；第一次无 continue override，screening 后第二次带 `initial_continue_overrides`。
- 为什么要做
  - 这是已有 runtime helper 的复用，不新增入口、不改变 schedule 字段、文件名、写盘路径、seed、trader 列表或训练参数。它减少主脚本重复参数映射，让 CLI 主流程更薄。
- 做完如何判断有没有用
  - 既有 `_build_high_budget_pass_schedule` 单测继续覆盖写盘路径和 schedule 字段；
  - `main()` 的 screening-selected artifact 注入 pass1 schedule 测试继续通过；
  - Docker/app 目标 ruff 与 `tests/unit/test_run_rl_high_budget_training.py` 通过。
- 影响面结论
  - 数据源：无新增数据源；仍读取同一份 base schedule，写同一路径 `runtime_data/tmp/rl_high_budget_training/generated_schedules/<bid>__pass1.json`。
  - 消费者：手工正式训练兼容入口的 pass1 schedule、inner training command、screening 后 continue override 注入、相关单测。
  - 确认不受影响：训练 subprocess、candidate selection、registry、manifest/latest/history、模型产物、正式训练参数、调度入口均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py` 与本记录即可；不需要回滚业务数据或模型产物。
- 本轮验证结果
  - Docker/app：目标 ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `110 passed`。

### RL manual compat preflight 阻断报告薄壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 将 `tools/run_rl_manual_compat_training.py` 中重复的 high-budget preflight 阻断报告 profile 包装，下沉为 `tools/rl_manual_compat_runtime_helpers.py::_build_high_budget_preflight_block_report_from_args()`；主脚本只保留“何时阻断、用哪个 reason 退出”的编排。
- 为什么要做
  - 这是 report/context 纯壳，属于工具脚本 thin-wrapper 化的低风险边界；不触碰训练命令、子进程循环、registry snapshot、continue override、manifest/latest/history、模型产物或正式训练参数。
- 做完如何判断有没有用
  - 旧 `_build_high_budget_preflight_block_report` import surface 仍保留；
  - 新 helper 由单测确认继续复用 runtime helper，并保持 profile、message、extra_fields payload 兼容；
  - Docker/app 目标 ruff 与 `tests/unit/test_run_rl_high_budget_training.py` 通过。
- 回滚方式
  - 还原 `run_rl_manual_compat_training.py` 中 4 处 preflight report 构造为直接调用旧 builder，并删除 `_build_high_budget_preflight_block_report_from_args()` 与对应单测；不需要回滚业务数据或模型产物。
- 本轮追加收口
  - 将 4 个 preflight block 里重复的 `_exit_preflight_block` 参数组装，下沉为 `tools/rl_manual_compat_runtime_helpers.py::_build_high_budget_preflight_block_exit_kwargs_from_args()`；`main()` 仍保留原阻断条件和阻断顺序。
  - 将 3 个 pass failure 里重复的 `_build_high_budget_pass_failure_report + _exit_pass_failure` 参数组装，下沉为 `tools/rl_manual_compat_runtime_helpers.py::_build_high_budget_pass_failure_exit_kwargs()`；子进程执行、batch payload 解析、continue-source 强制检查仍留在原主流程。
  - 不改变训练命令、筛选阶段、registry snapshot、continue source 判断、manifest/latest/history、模型产物或正式训练参数。
- 本轮验证结果
  - Docker/app：目标 ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `110 passed`。

### `generate.py` post-plan facts-only diagnostics 编排壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 将 `trading_plan_generation_service_generate.py` 尾段中 held-action summary、seat ownership、team exposure/seat budget、trade gate、generation context、data freshness、position sizing preview 的 facts-only 诊断编排，下沉到既有 `trading_plan_generation_service_team_diagnostics.py::_attach_post_plan_facts_only_diagnostics()`。
- 为什么要做
  - 这些步骤只附加诊断字段和只读解释，不生成订单、不改 signals、不计算仓位、不改变 `risk_hard_limits` 裁决、不改 governed artifact 生效、不改写盘路径。下沉后 `_generate.py` 更聚焦“生成计划主流程”，诊断字段由 diagnostics 模块统一维护。
- 做完如何判断有没有用
  - 旧 `gen._attach_post_plan_facts_only_diagnostics` 下划线入口指向 diagnostics helper；
  - 单测确认 helper 返回 `plan_diagnostics / signals_list / trade_gate`，并保持 held-action、seat ownership、trade gate、generation_limits、data_freshness、position_sizing_preview 字段；
  - Docker/app 目标 ruff 与交易计划生成 helper 单测通过。
- 影响面结论
  - 数据源：无新增数据源；继续使用内存中的 `signals/trading_plan/risk_hard_limits/market_env` 与既有 local freshness / volatility 计算函数。
  - 消费者：`generate_trading_plan_for_date()` 的 plan diagnostics、交易计划读板、相关单测。
  - 确认不受影响：正式订单构建、资金、仓位、Team Signals、Position Sizing 正常路径、`risk_hard_limits` 计算/裁决、schema、latest/history/manifest、正式计划文件路径均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_service_team_diagnostics.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可；不需要回滚业务数据。

### `generate.py` governed artifact facts-only diagnostics 壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 将 `trading_plan_generation_service_generate.py` governed artifact 分支中 held-action summary、seat ownership、`executable_orders` 与 `governed=True` 的诊断字段组装，下沉到 `trading_plan_generation_service_team_diagnostics.py::_attach_governed_artifact_facts_only_diagnostics()`。
- 为什么要做
  - 这段逻辑发生在 governed signals、governed orders 与 `gov_exec_diag` 已经生成之后，只整理 governed artifact 的 facts-only diagnostics 和 signals_list 展示字段。它不生成订单、不计算仓位、不改变 `risk_hard_limits`、不改变 governance cap 生效、不改 official/canonical/governed 写盘路径。
- 做完如何判断有没有用
  - 旧 `gen._attach_governed_artifact_facts_only_diagnostics` 下划线入口指向 diagnostics helper；
  - 单测确认 helper 保持 governed signals 顺序，附加 held-action / seat ownership / executable_orders / governed 字段，并且不覆盖已有 seat ownership summary；
  - Docker/app 目标 ruff 与交易计划生成 helper 单测通过。
- 影响面结论
  - 数据源：无新增数据源；只处理内存中的 `gov_signals`、`gov_exec_diag` 与已有 `plan_diagnostics`。
  - 消费者：governed artifact 的 diagnostics、交易计划读板、相关单测。
  - 确认不受影响：正式订单构建、资金、仓位、Team Signals、Position Sizing 正常路径、`risk_hard_limits` 计算/裁决、governance cap 计算、schema、latest/history/manifest、正式计划文件路径均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_service_team_diagnostics.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可；不需要回滚业务数据。
- 本轮验证结果
  - Docker/app：目标 ruff passed。
  - Docker/app：`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 为 `68 passed`。
  - Docker/app：target diff-check passed，仅 CRLF/LF warning。

### `generate.py` 顶层函数防回流护栏（2026-06-20，北京时间）

- 我们想做什么
  - 在 `tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 增加 AST allowlist 测试，固定 `trading_plan_generation_service_generate.py` 当前允许保留的顶层函数清单。
- 为什么要做
  - `_generate.py` 的低风险 facts-only diagnostics、metadata/artifact 组装、输出路径与写盘 helper 已完成多轮下沉；当前剩余顶层函数已进入 reentry governance、risk manager、trading policy、position sizing、order-builder plan inputs 与主生成流程。与其继续为了行数硬拆，不如先防止新业务 helper 回流到主生成文件。
- 做完如何判断有没有用
  - 未来若在 `_generate.py` 新增顶层函数，目标测试会失败，要求先复用 shared/diagnostics/helper，或按高风险边界重新评估；
  - 不改变 `generate_trading_plan_for_date()` 行为，不改订单构建、资金、仓位、`risk_hard_limits`、governance cap、Team Signals、Position Sizing、schema、latest/history/manifest 或写盘路径。
- 影响面结论
  - 数据源：无新增数据源；测试只读源码 AST。
  - 消费者：交易计划生成治理测试本身。
  - 确认不受影响：正式交易计划生成、正式订单构建、资金、仓位、风控裁决、模型产物、调度入口、latest/history/manifest 均不变。
  - 回滚方式：还原 `tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可；业务运行状态不需要回滚。
- 本轮验证结果
  - Docker/app：`python -m ruff check tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` passed。
  - Docker/app：`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 为 `69 passed`。
  - Docker/app：target diff-check passed。

### README 质量闸门段 docs-only 瘦身（2026-06-20，北京时间）

- 我们想做什么
  - 将 README `质量闸门（容器内执行）` 中直接维护的语法、ruff、changed-files hygiene、mypy、pytest 子集和周末自检长命令，压缩为正式默认验收口径、红线说明和权威文档指针。
- 为什么要做
  - 质量门禁细则已由 `docs/quality/quality_gates.md`、`docs/architecture/PROJECT_CONTRACTS.md` 与 `tools/readme-tools.md` 承接；README 继续维护长命令会重新变成第二套操作手册，后续容易与真实门禁漂移。
- 做完如何判断有没有用
  - README 仍保留 Docker/app `pytest -q` 是正式默认验收、子集不能冒充全量、mypy 仍是迁移期弱门禁、周末证据链是 facts-only；
  - README 不再重复维护具体长命令、阻断白名单和子集测试列表；
  - 不改代码、不改测试、不改 CI、不改训练、交易、数据、调度、schema、latest/history/manifest。
- 回滚方式
  - 还原 README `质量闸门（容器内执行）` 段落与本治理记录即可；业务运行状态不需要回滚。

### README RebalanceScheduler 字段级验收 docs-only 瘦身（2026-06-20，北京时间）

- 我们想做什么
  - 将 README `质量闸门（容器内执行）` 中关于 RebalanceScheduler / 分批执行器的字段级验收清单，压缩为 `docs/architecture/PROJECT_CONTRACTS.md` 的权威入口指针。
- 为什么要做
  - RebalanceScheduler 的正式默认 `static_urgency_v1(enforce)`、`diagnostics.rebalance_scheduler` 最小字段、`degradation_events` 降级留痕和 `target_position_source` 边界已经由 `PROJECT_CONTRACTS.md` 承接，并有交易计划相关单测保护。README 继续重复字段清单会重新变成第二套验收说明，后续容易与契约漂移。
- 做完如何判断有没有用
  - README 仍保留 RebalanceScheduler 的入口和“不要靠猜”的方向；
  - 字段级检查、原因码和历史兼容读法只认 `PROJECT_CONTRACTS.md`；
  - 不改代码、不改测试、不改交易计划、订单、仓位、schema、latest/history/manifest。
- 回滚方式
  - 还原 README 中 RebalanceScheduler 字段级验收段落与本治理记录即可；业务运行状态不需要回滚。
- 本轮验证结果
  - Docker/app：README RebalanceScheduler docs-only 窄检查 passed。
  - Docker/app：target diff-check passed。
  - Docker/app：`tests/test_rl_mainline_boundary_guard.py` 当前为 `19 passed / 4 failed`；失败点涉及 `config/training_schedule.json` 的既有 `optimization_lane`、缺失 `docs/architecture/CONFIG_INVENTORY.md`、README 既有缺少 `正式默认只认` 字样、以及 `tools/run_rl_training_from_schedule.py` 既有缺少 `_normalize_optimization_lane`，与本次 README 字段级清单瘦身无直接关系，本轮不扩面修复。

### 工具脚本顶层函数防回流护栏（2026-06-20，北京时间）

- 我们想做什么
  - 为 `tools/run_stock_selector_quality_repair.py` 与 `tools/run_rl_manual_compat_training.py` 增加 AST allowlist 测试，固定当前允许留在 CLI 壳里的顶层函数清单。
- 为什么要做
  - 两个工具脚本已经完成多轮 thin-wrapper 化；当前剩余函数要么是 CLI 入口 / 兼容 wrapper，要么靠近 factor matrix 写盘、history rebuild、retrain/adopt、训练 subprocess、registry、manifest/latest/history 等高风险边界。与其继续硬拆，不如先防止后续业务规则重新回流到 CLI。
- 做完如何判断有没有用
  - 若未来新增顶层业务 helper 到两个脚本，目标单测会失败，要求先下沉到已有 helper/service 或单独评估高风险边界；
  - 不改变 CLI 参数、输出、训练命令、selector registry、factor matrix、manifest/latest/history 或任何模型产物。
- 影响面结论
  - 数据源：无新增数据源；测试只读 Python AST。
  - 消费者：工具脚本治理测试本身。
  - 确认不受影响：正式 selector 产物、factor matrix 写盘、history rebuild、LGBM retrain/adopt、RL subprocess、registry、manifest/latest/history、模型产物均不变。
  - 回滚方式：还原 `tests/unit/tools/test_run_stock_selector_quality_repair.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可；业务运行状态不需要回滚。
- 本轮验证结果
  - Docker/app：目标 ruff passed。
  - Docker/app：`tests/unit/tools/test_run_stock_selector_quality_repair.py`、`tests/unit/test_run_rl_high_budget_training.py` 为 `162 passed`。
  - Docker/app：target diff-check passed，仅 CRLF/LF warning。

### training activity runtime facts-only import surface 护栏（2026-06-20，北京时间）

- 我们想做什么
  - 在 `tests/unit/zservices/test_training_activity_runtime.py` 增加 AST allowlist 测试，固定 `zservices.training.training_activity_runtime` 当前允许的直接消费者。
- 为什么要做
  - `training_activity_runtime.py` 只维护 `runtime_data/tmp/active_training_tasks.json` 运行态事实，供训练 CLI/progress helper 与 UI/readout 展示“当前训练是否还在跑”。它不是训练 runtime 主链、不是 scheduler 正式 request、不是模型发布门禁，也不应被交易或资金链路消费。
- 做完如何判断有没有用
  - 允许消费者限定为 `tools/run_rl_training_from_schedule.py`、`tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、训练进度诊断工具、`zui` 训练/系统读板；
  - 若未来把 active training facts-only 状态直接接入正式调度裁决、模型发布或交易链路，测试会失败，要求先做高风险影响面评估。
- 影响面结论
  - 数据源：只读源码 AST；运行时代码仍只写/读 `runtime_data/tmp/active_training_tasks.json`。
  - 消费者：训练进度 CLI/high-budget helper、RL training UI data service、system overview readout、相关单测。
  - 确认不受影响：reward、observation、action、training params、registry、manifest/latest/history、模型产物、scheduler 正式 request、交易计划、订单、仓位均不变。
  - 回滚方式：还原 `tests/unit/zservices/test_training_activity_runtime.py`、`docs/architecture/zservices_three_layer_map.md` 与本记录即可；业务运行状态不需要回滚。

### jobs scheduler readout handler import surface 护栏（2026-06-20，北京时间）

- 我们想做什么
  - 在 `tests/unit/zservices/jobs/test_scheduler_task_registry.py` 增加 AST allowlist 测试，固定 `scheduler_d1d2_evidence_check.py`、`scheduler_training_mixin_candidate_generation_governance.py`、`scheduler_training_mixin_cognitive.py` 的直接导入面。
- 为什么要做
  - 这三类文件是 scheduler 内部 handler / readout diagnostics 拆分实现。它们应由 `scheduler_selection_mixin.py` 或 `scheduler_training_mixin.py` 的 thin wrapper 接入，再由 `SchedulerTaskRegistry` 统一分发；工具、UI 或其它服务不应绕过正式 scheduler 直接调用 handler，否则会形成第二套调度入口。
- 做完如何判断有没有用
  - 若未来 `tools / zservices / zui` 中新增直接导入这些 handler 模块，目标测试会失败；
  - 不改变 task registry、不改 task request inbox、不改 task_defs、不改 state_store、不改任务入口、不改写盘顺序、不改 latest/history/manifest。
- 影响面结论
  - 数据源：只读源码 AST。
  - 消费者：scheduler task registry / training mixin / selection mixin 的边界测试。
  - 确认不受影响：正式 scheduler request 消费者、任务注册表语义、D1/D2 证据链执行、cognitive readout、candidate generation governance 任务、调度状态存储均不变。
  - 回滚方式：还原 `tests/unit/zservices/jobs/test_scheduler_task_registry.py`、`docs/architecture/zservices_three_layer_map.md` 与本记录即可；业务运行状态不需要回滚。

### README THS 板块 SSOT 段 docs-only 瘦身（2026-06-20，北京时间）

- 我们想做什么
  - 将 README `板块（同花顺 THS_*；唯一 SSOT）` 中重复维护的数据路径、成分快照 fallback、LGBM/RL 字段流水、只读命令和 SectorEnv 研究边界，压缩为正式事实源、正式消费边界、红线和权威文档指针。
- 为什么要做
  - THS 板块数据已经由 `docs/architecture/SECTOR_DATA_ARCHIVE.md`、`docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md`、`docs/architecture/PROJECT_CONTRACTS.md`、`docs/architecture/RL_TRAINING_GOVERNANCE.md`、`docs/architecture/TRAINING_CONTAINER_ROUTING.md` 与 `tools/readme-tools.md` 承接；README 继续维护字段级流水会重新变成第二套设计文档。
- 做完如何判断有没有用
  - README 仍保留 `ths_index / ths_member / ths_daily`、`trad_data/unified/raw/sector/...`、选股 `diag["sector_features"]`、训练 `manifest.metadata.sector_features.coverage` 和禁止误接正式链路的红线；
  - README 不再重复维护 THS 快照 fallback 细节、LGBM/RL 历史字段、只读检查命令和 SectorEnv research-only 样本规格；
  - 不改代码、不改数据下载、不改 schema、不改训练、模型、selector registry、订单、仓位、调度或 latest/history/manifest。
- 回滚方式
  - 还原 `README.md` 中本次 THS 板块段落与本治理记录即可；业务运行状态不需要回滚。

### `generate.py` risk permission 读取壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `_risk_trade_permissions` 与 `_risk_blocks_all_order_building` 两个纯读取壳改为直接复用 `trading_plan_generation_service_team_diagnostics.py` 的同名 helper。
- 为什么要做
  - 这两个 helper 只委托 `trading_plan_generation_service_effective_limits` 读取风险权限字段，供生成链判断能否继续构建订单或允许新买。下沉后 `_generate.py` 不再维护重复壳逻辑，但底层 effective-limits、调用点和返回语义保持不变。
- 做完如何判断有没有用
  - 旧 `gen._risk_trade_permissions` 与 `gen._risk_blocks_all_order_building` 仍可调用；
  - 单测确认旧入口真实指向 `team_diagnostics` helper；
  - effective-limits 的权限默认值与 halted 判断测试继续通过。
- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 `risk_hard_limits` 内存字典。
  - 消费者：`_apply_reentry_governance_to_risk_hard_limits`、trading policy 前置权限检查、订单构建前的 `risk_blocks_all_order_building` 检查、旧 `_generate.py` helper import surface。
  - 确认不受影响：正式订单构建函数、资金、仓位、`risk_hard_limits` 计算/裁决、governance cap、Team Signals 正常路径、Position Sizing 正常路径、模型产物、latest/history/manifest、写盘路径均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 为 `64 passed`。
  - Docker/app：target diff-check passed，仅 CRLF/LF warning。

### `run_rl_manual_compat_training.py` paired diagnostic manifest-loader wrapper 收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin-wrapper 化，把 paired same-pool diagnostic 报告汇总的 manifest-loader patch 包装层收口到 `tools/rl_manual_compat_runtime_helpers.py`，主脚本只保留旧 `_summarize_paired_same_pool_diagnostic_batch` 与 `_build_paired_same_pool_diagnostic_run_update` 兼容入口。
- 为什么要做
  - 这层逻辑只负责在调用报告汇总 helper 时临时注入手工兼容入口的 manifest loader，保证旧 `run_rl_high_budget_training.py` 兼容面仍能读到相同 report payload。它不启动训练、不生成 schedule、不选择 screening candidate、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧主脚本入口仍可调用；
  - 单测确认旧入口委托到 runtime helper 的 manifest-loader wrapper；
  - 原有 paired same-pool diagnostic manifest patch 行为测试继续通过。
- 影响面结论
  - 数据源：无新增数据源；只读取 paired diagnostic 子批次 report 与 manifest path。
  - 消费者：`run_rl_manual_compat_training.py` 的 paired same-pool diagnostic report、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练 subprocess、screening 选择、continue overrides、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `85 passed`。
  - Docker/app：target diff-check passed。

### `run_rl_manual_compat_training.py` progress active-task wrapper 收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin-wrapper 化，把 `_publish_high_budget_progress_update` 与 `_finalize_stale_high_budget_progress` 所需的 active-task runtime 注入包装，收口到 `tools/rl_manual_compat_runtime_helpers.py` 的专用 wrapper；主脚本只保留旧兼容入口和正式 active-task 函数传入。
- 为什么要做
  - 这层逻辑只负责 progress payload 写盘和 active training task 留痕时的函数注入，避免主 CLI 继续维护临时 patch / restore 样板。它不启动训练、不生成 schedule、不选择 screening candidate、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_manual_compat_training._publish_high_budget_progress_update` 与 `_finalize_stale_high_budget_progress` 仍可调用；
  - 单测确认旧入口委托到 runtime helper 的 active-task wrapper；
  - 原有终态 progress 写盘与 active-task remove/upsert 恢复测试继续通过。
- 影响面结论
  - 数据源：无新增数据源；只处理内存中的 progress state、args 和 active task runtime 函数。
  - 消费者：`run_rl_manual_compat_training.py` 的 high-budget progress 更新、终止/异常终态 progress 写盘、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练 subprocess、screening 选择、continue overrides、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `86 passed`。
  - Docker/app：target diff-check passed。

### `run_rl_manual_compat_training.py` active-task runtime 构造壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin-wrapper 化，把 `_publish_high_budget_progress_update` 与 `_finalize_stale_high_budget_progress` 中重复的 active-task runtime 字典构造，下沉到 `tools/rl_manual_compat_runtime_helpers.py::_build_high_budget_active_task_runtime`。
- 为什么要做
  - 这段逻辑只把 `remove_active_training_task / upsert_active_training_task` 两个函数组成 runtime 注入字典，供既有 progress wrapper 临时 patch 使用。它不写 registry、不改 manifest/latest/history、不启动训练 subprocess、不改变 reward、observation、action、training params 或 progress payload 语义。
- 做完如何判断有没有用
  - 旧 `_publish_high_budget_progress_update` 与 `_finalize_stale_high_budget_progress` 仍可调用；
  - 单测确认 runtime helper 生成的 active-task runtime 与主脚本旧注入对象一致；
  - 原有 progress wrapper 仍把同一组 active-task 函数传给 runtime wrapper。

- 影响面结论
  - 数据源：无新增数据源；只处理两个函数对象引用。
  - 消费者：`run_rl_manual_compat_training.py` 的 progress 写盘/active-task 留痕 wrapper、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练 subprocess、screening 选择、continue overrides、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：active-task runtime 构造壳窄测 `1 passed, 93 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `94 passed`。
  - Docker/app：target diff-check passed。

### `run_rl_manual_compat_training.py` progress updater 闭包壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin-wrapper 化，把 `main()` 中本地 `_update_progress` 闭包下沉为 `tools/rl_manual_compat_runtime_helpers.py::_build_high_budget_progress_updater`。
- 为什么要做
  - 这段逻辑只负责把固定的 `progress_context` 与每次 progress 更新参数转发给 `_publish_high_budget_progress_update_from_context`。它不改变 progress payload 字段、不改写盘路径、不启动训练 subprocess、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 主脚本不再维护本地 `_update_progress` 参数转发样板；
  - 单测确认 updater 仍把 `bid / traders / args / progress_state / current_pass_index / active_traders / last_event_detail / report_path` 等字段完整转发；
  - 原有 high-budget progress 与完整工具回归继续通过。

- 影响面结论
  - 数据源：无新增数据源；只处理内存 progress context 与函数对象引用。
  - 消费者：`run_rl_manual_compat_training.py::main` 的 progress 更新调用、旧 `run_rl_high_budget_training.py` 兼容入口、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练 subprocess、screening 选择、continue overrides、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：progress updater 壳窄测 `2 passed, 95 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `97 passed`。
  - Docker/app：target diff-check passed。

### `run_rl_manual_compat_training.py` signal handler runtime 壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin-wrapper 化，把 `main()` 中 SIGINT/SIGTERM handler 的构造、安装与恢复样板，下沉到 `tools/rl_manual_compat_runtime_helpers.py`。
- 为什么要做
  - 这段逻辑只负责把系统信号转成 `KeyboardInterrupt`，并在 finally 中恢复旧 handler。它不启动训练 subprocess、不改变 pass loop、不写 registry、不改 manifest/latest/history、不改变 reward、observation、action、training params、progress payload 或 receipt payload。
- 做完如何判断有没有用
  - SIGTERM 仍会生成 `received_SIGTERM` 中断文案；
  - 安装 helper 仍保存旧 SIGINT/SIGTERM handler；
  - 恢复 helper 仍按反向顺序还原旧 handler；
  - 主脚本不再维护本地 signal 安装/恢复循环。

- 影响面结论
  - 数据源：无新增数据源；只处理 signal handler 函数对象。
  - 消费者：`run_rl_manual_compat_training.py::main` 的中断处理、旧 `run_rl_high_budget_training.py` 兼容入口、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练 subprocess、screening 选择、continue overrides、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：signal handler runtime 壳窄测 `2 passed, 94 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `96 passed`。
  - Docker/app：target diff-check passed。

### `run_rl_manual_compat_training.py` invalid screening 出口壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin-wrapper 化，把 invalid screening profile 分支中的 last 报告写入、终端摘要打印和返回码 `2`，下沉到 `tools/rl_manual_compat_runtime_helpers.py::_exit_invalid_screening_profile`。
- 为什么要做
  - 这段逻辑发生在 schedule 读取、训练 subprocess、screening 执行和 registry/manifest 读取之前，只处理启动前参数校验失败出口。它不改变 screening profile 判断、不启动训练、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - invalid screening 仍返回 `2`；
  - `rl_manual_compat_training_last.json` 与 `rl_high_budget_training_last.json` 仍写入同一份 blocked report；
  - 终端输出仍包含 `invalid_screening_profile`；
  - 主脚本不再维护本地写 aliases + print + return 样板。

- 影响面结论
  - 数据源：无新增数据源；只处理内存 report。
  - 消费者：`run_rl_manual_compat_training.py::main` 的启动前失败出口、旧 `run_rl_high_budget_training.py` 兼容入口、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数定义、screening profile 判断、训练 subprocess、screening 选择、continue overrides、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：invalid screening 出口壳窄测 `3 passed, 95 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `98 passed`。
  - Docker/app：target diff-check passed。

### `run_rl_manual_compat_training.py` trader report runtime wrapper 收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin-wrapper 化，把 `_build_trader_report` 与 `_build_pass_trader_reports` 所需的 manifest/monthly/P1/registry 读取函数注入包装，收口到 `tools/rl_manual_compat_runtime_helpers.py` 的专用 wrapper；主脚本保留旧兼容入口和项目本地依赖传入。
- 为什么要做
  - 这层逻辑只负责调用已下沉的 trader report / pass report helper 时临时注入本项目的只读依赖，避免主 CLI 继续维护通用 patch / restore 样板。它不改变 report 字段口径、不启动训练、不生成 schedule、不选择 screening candidate、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_manual_compat_training._build_trader_report` 与 `_build_pass_trader_reports` 仍可调用；
  - 单测确认旧入口委托到 runtime helper 的专用 wrapper；
  - 原有 trader report 与 pass trader reports 兼容 patch 行为测试继续通过。
- 影响面结论
  - 数据源：无新增数据源；只读取已有 child batch payload、manifest metadata、monthly return summary、P1 facts 与 registry artifact id。
  - 消费者：`run_rl_manual_compat_training.py` 的 per-trader report、pass report、final report、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练 subprocess、screening 选择、continue overrides、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `87 passed`。
  - Docker/app：target diff-check passed。

### `run_rl_manual_compat_training.py` inner command hook wrapper 收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin-wrapper 化，把 `_build_high_budget_inner_training_command` 所需的 reward-candidate regression 判断与 diagnostic schedule flag 注入包装，收口到 `tools/rl_manual_compat_runtime_helpers.py::_build_high_budget_inner_training_command_with_hooks`；主脚本保留旧兼容入口和两个项目 hook 传入。
- 为什么要做
  - 这层逻辑只负责把主脚本当前可 monkeypatch 的两个 hook 传给已下沉的命令组装 helper。它不改变命令参数含义、不生成 schedule、不启动 subprocess、不选择 screening candidate、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `_build_high_budget_inner_training_command` 仍可调用；
  - 非 formalized reward candidate 仍走 regression，formalized reward candidate 仍保持 formal；
  - 旧 monkeypatch 路径仍能影响 wrapper；
  - 单测确认旧入口委托到 runtime helper 的 hook wrapper。
- 影响面结论
  - 数据源：无新增数据源；只读取传入 schedule 和 CLI args 内存对象。
  - 消费者：`run_rl_manual_compat_training.py` 的 high-budget 子训练命令组装、screening/pass 执行前命令构造、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、实际 subprocess 执行、screening 选择、continue overrides、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `88 passed`。
  - Docker/app：target diff-check passed。

### `run_rl_manual_compat_training.py` screening stage runtime wrapper 收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin-wrapper 化，把 `_run_high_budget_screening_stage` 的实际编排实现下沉到 `tools/rl_manual_compat_runtime_helpers.py::_run_high_budget_screening_stage_with_runtime`；主脚本保留旧同名入口，并把当前模块的 schedule builder、screening runner、failure report、candidate selection 与 continue override helper 作为 runtime 依赖传入。
- 为什么要做
  - 这段逻辑是 high-budget 手工兼容入口里的 screening 编排壳：生成 screening summary、执行已有 screening schedule、处理失败报告、把已选 trader report 转为 continue overrides。下沉后主 CLI 少维护一段长编排，但不改变训练子进程命令、screening candidate 选择算法、continue override 生成语义、registry 写入、manifest/latest/history、reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_manual_compat_training._run_high_budget_screening_stage` 仍可调用；
  - 单测确认旧入口委托到 runtime helper，且传入的是主脚本当前模块函数，保留历史 monkeypatch/import surface；
  - 完整 high-budget 单测继续覆盖 screening、paired same-pool diagnostic、report/progress、pass report 与 main 兼容路径。
- 影响面结论
  - 数据源：无新增数据源；只处理已传入的 base schedule、preflight payload、screening run payload 与内存 report。
  - 消费者：`run_rl_manual_compat_training.py::main` 的 screening 阶段、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、实际 training subprocess 命令、screening candidate 排序/选择、continue overrides 字段、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：screening stage wrapper 窄测 `1 passed, 88 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `89 passed`。

### `run_rl_manual_compat_training.py` paired same-pool diagnostic stage 收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin-wrapper 化，把 `main()` 末尾 paired same-pool diagnostic 的诊断编排壳下沉到 `tools/rl_manual_compat_runtime_helpers.py::_run_paired_same_pool_diagnostic_stage_with_runtime`；主脚本只保留当前模块依赖注入。
- 为什么要做
  - paired same-pool 只是控制变量诊断：复用正式结果 run_id 作为 compare/reuse baseline，生成 `runtime_data/tmp` 下的 diagnostic schedule，并明确 `diagnostic_only / registry_write_enabled=False`。下沉后主 CLI 少维护诊断编排细节，但不改变正式训练成绩、训练 subprocess、candidate selection、registry、manifest/latest/history、reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 单测确认 runtime helper 继续使用现有 availability、continue override、same-pool schedule、diagnostic runner 与 summary update helper；
  - 真实 schedule 契约仍保持 `request_purpose=same_pool_paired_control`、`registry_write_enabled=False`、`__schedule_meta__.diagnostic_only=True`；
  - 完整 high-budget 单测继续覆盖 paired same-pool diagnostic main 集成路径。
- 影响面结论
  - 数据源：无新增数据源；只读取最终 trader reports、continue source snapshot 和内存 summary。
  - 消费者：`run_rl_manual_compat_training.py::main` 的 paired same-pool diagnostic 阶段、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：正式训练成绩、CLI 参数、实际 training subprocess 命令、screening candidate 排序/选择、continue overrides 字段、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：paired same-pool diagnostic stage 窄测 `1 passed, 89 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `90 passed`。

### `run_rl_manual_compat_training.py` active process termination helper 收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin-wrapper 化，把 `main()` 中 Ctrl-C / SIGTERM / runtime exception 分支复用的 active subprocess terminate / wait / kill 清理样板，下沉到 `tools/rl_manual_compat_runtime_helpers.py::_terminate_high_budget_active_process`；主脚本只负责传入当前 `active_proc` 并在 finally 中置空。
- 为什么要做
  - 这段逻辑只在中断或异常清理时运行，用于 best-effort 终止已经启动的训练子进程。它不改变训练命令、不改变 pass 循环、不改变筛选候选、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 单测确认原有 `terminate -> wait(10s) -> timeout -> kill -> wait(5s)` 行为保持；
  - 完整 high-budget 单测继续覆盖正常 main、progress、paired diagnostic 与 report 路径。
- 影响面结论
  - 数据源：无新增数据源；只处理内存中的 active subprocess 对象。
  - 消费者：`run_rl_manual_compat_training.py::main` 的 KeyboardInterrupt / top-level exception 清理路径、旧 `run_rl_high_budget_training.py` 兼容入口。
  - 确认不受影响：CLI 参数、正式训练 subprocess 命令、screening candidate 排序/选择、continue overrides 字段、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：active process termination helper 窄测 `1 passed, 90 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `91 passed`。

### `run_rl_manual_compat_training.py` progress context 转发壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin-wrapper 化，把 `main()` 内 `_update_progress` 重复传递的固定 runtime context（`bid / traders / args / progress_state / run_started_at / total_units`）收口到 `tools/rl_manual_compat_runtime_helpers.py::_build_high_budget_progress_update_context` 与 `_publish_high_budget_progress_update_from_context`；主脚本仍保留局部 `_update_progress` 作为 pass loop 的稳定调用点。
- 为什么要做
  - 这段逻辑只负责把已有上下文转给 `_publish_high_budget_progress_update`。它不改变 progress payload 生成、不改变 active task upsert/remove、不启动训练子进程、不改变 screening candidate、continue overrides、registry、manifest/latest/history、reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 单测确认 runtime helper 构造 context 时保留 `args` 和同一个 `progress_state` 对象；
  - 单测确认 runtime helper 原样转发 `args` 和同一个 `progress_state` 对象；
  - 原有 high-budget progress / finalize / main 相关单测继续通过；
  - 主脚本 `main()` 中的 progress 更新点不需要重复维护固定上下文字段。

- 影响面结论
  - 数据源：无新增数据源；只处理内存中的 progress context 与 progress update 参数。
  - 消费者：`run_rl_manual_compat_training.py::main` 的 progress 更新闭包、旧 `run_rl_high_budget_training.py` 兼容入口、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练 subprocess 命令、screening candidate 排序/选择、continue overrides 字段、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `93 passed`。
  - Docker/app：target diff-check passed。

### `run_rl_manual_compat_training.py` signal interrupt message 壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin-wrapper 化，把 `main()` 内 SIGINT/SIGTERM 转 `received_<SIGNAL>` 的纯字符串构造，下沉到 `tools/rl_manual_compat_runtime_helpers.py::_build_high_budget_signal_interrupt_message`；主脚本仍负责 signal handler 注册、恢复和抛出 `KeyboardInterrupt`。
- 为什么要做
  - 这段逻辑只负责把 signal number 转成稳定 message，供 termination progress / receipt / terminal summary 使用。它不改变 signal handler 生命周期、不改变 active subprocess terminate / wait / kill、不启动训练、不改 pass loop、screening、continue overrides、registry、manifest/latest/history、reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 单测确认 `SIGTERM` 仍输出 `received_SIGTERM`；
  - 单测确认非法 signum 仍回退到 `received_signal_<num>`；
  - high-budget 目标单测继续通过。

- 影响面结论
  - 数据源：无新增数据源；只处理 signal number。
  - 消费者：`run_rl_manual_compat_training.py::main` 的 signal-triggered `KeyboardInterrupt` message、termination progress detail、termination receipt、旧 `run_rl_high_budget_training.py` 兼容入口相关测试。
  - 确认不受影响：CLI 参数、训练 subprocess 命令、signal handler 注册/恢复、active process 清理、screening candidate、continue overrides、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `94 passed`。
  - Docker/app：target diff-check passed。

### 当前剩余函数暂停 / 继续清单（2026-06-20，北京时间）

- `tools/run_rl_manual_compat_training.py`
  - 当前规模：`1048` 行，剩余顶层 helper 主要是 runtime helper 兼容 wrapper、paired diagnostic 子进程 wrapper 与 `main()` 长编排。
  - 可继续候选：只读 `summary/update/report payload`、兼容 alias、stdout/batch payload 标准化、不会改变 subprocess / candidate selection / registry 语义的 runtime 注入壳；临时 patch 生命周期、screening stage、paired same-pool diagnostic stage、active process termination helper、progress context 转发壳、trader-report runtime hook 共享壳、paired diagnostic runtime hook 共享壳与 screening runtime hook 共享壳已收口到 runtime/helper wrapper。
  - 暂停边界：训练 subprocess 命令语义、screening candidate 选择口径、continue overrides、receipt/progress 写入时机、registry 写入、manifest/latest/history、reward/observation/action/training params。
- `tools/run_stock_selector_quality_repair.py`
  - 当前规模：`358` 行，剩余本地函数主要是 `_update_stock_selector_factor_matrix`、`_rebuild_stock_selector_factor_matrix_from_history`、`_run_selector_quality_repair_guarded_execution` 兼容 wrapper、旧 `run_stock_selector_quality_repair` 入口壳与 `main`。
  - 可继续候选：仅在确认不写盘、不删除、不 replace staging、不触发 retrain/adopt 的前提下，处理返回值摘要、只读 context 壳或 CLI 兼容别名。
  - 2026-06-20 复核：`_run_selector_quality_repair_guarded_execution` 的 paired-control baseline guard 编排已下沉到 flow helper，旧入口只保留函数引用转发；剩余真实逻辑已基本贴近 prune/delete、factor matrix 写盘、history rebuild、retrain/adopt guard；本轮不继续强拆，避免把零行为治理推进到正式 selector 产物或推荐状态语义。
  - 暂停边界：prune/delete、factor matrix 写盘、staging replace、history rebuild、LGBM retrain、auto adopt、selector registry、manifest/latest/history、`recommendation_status`、`next_action`、训练参数。
- `zservices/trading/.../trading_plan_generation_service_generate.py`
  - 当前规模：`1446` 行，剩余本地函数集中在 reentry governance、risk manager、policy close、market regime、TradingPolicy、Position Sizing、canonical/governed/held_add order builder plan inputs。
  - 2026-06-20 五次复核：`_evaluate_market_recovery_evidence`、account/sector recovery evidence、artifact runtime context、artifact runtime fields、final artifact 写盘顺序、held-add runtime diagnostics、governed cap fallback、team exposure/seat budget diagnostics、post-plan facts-only diagnostics 编排、governed artifact facts-only diagnostics 等低风险壳已下沉并保留旧入口别名；剩余 `_apply_reentry_governance_to_risk_hard_limits`、`_resolve_base_risk_hard_limits`、`_try_build_policy_closes_by_symbol`、`_resolve_per_name_cap_from_risk_hard_limits`、`_resolve_market_regime_evidence_for_trading_policy`、`_apply_trading_policy_to_canonical_default_team_signals`、`_apply_position_sizing_and_exit_policy_to_canonical_default_team_signals`、`_build_canonical_order_builder_plan_inputs` 与 `generate_trading_plan_for_date` 均会进入正式 reentry/risk/policy/sizing/order builder/写盘语义，不为降行数继续强拆。
  - 可继续候选：仅限 facts-only diagnostics、metadata/artifact 组装、输出路径与写盘 helper 的纯壳；进入前必须证明不改变正式订单/仓位/资金/风控语义。
  - 暂停边界：订单构建、资金、仓位、`risk_hard_limits` 计算/裁决、governance cap 生效、Team Signals 正常路径、Position Sizing 正常路径、reentry 风控行为、正式计划写盘链。

### `generate.py` plan artifact runtime fields 组合壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 在 `trading_plan_generation_shared.py` 新增 `build_plan_artifact_runtime_fields()`，把既有 `build_plan_artifact_runtime_context()` 与 `unpack_plan_artifact_runtime_context()` 串成一个 shared artifact helper；`_generate.py` 主流程改为调用该组合 helper，并保留旧 `_build_plan_artifact_runtime_fields` 下划线入口。
- 为什么要做
  - 这段逻辑只负责生成 `generated_at / trader_type_label / MarketEnv metadata / StockSelection metadata / RL runtime metadata / canonical-governed-baseline-default paths` 的内存字段。它不读取或写入计划文件、不生成订单、不计算仓位、不决定 governed 是否采用、不修改 `risk_hard_limits`、不进入 Team Signals 或 Position Sizing 正常路径。
- 做完如何判断有没有用
  - 旧 `build_plan_artifact_runtime_context()` 与 `unpack_plan_artifact_runtime_context()` 仍保留；
  - 单测确认新 helper 等价于原 context + unpack 两步组合；
  - `_generate.py` 的下划线入口真实指向 shared helper。
- 影响面结论
  - 数据源：无新增数据源；仍只读已有入参和三个 metadata loader 的返回值。
  - 消费者：`generate_trading_plan_for_date()` 的 plan artifact metadata/path 字段组装、相关 shared helper 单测。
  - 确认不受影响：正式订单、资金、仓位、`risk_hard_limits`、governance cap 生效、Team Signals、Position Sizing、正式计划写盘选择、schema、latest/history/manifest 均不变。
  - 回滚方式：还原 `zservices/trading/trading_plan_generation_shared.py`、`zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 65 passed。

### `run_stock_selector_quality_repair.py` guarded execution 编排壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 将 `_run_selector_quality_repair_guarded_execution` 中 paired-control baseline guard 的编排逻辑，下沉到 `tools/stock_selector_quality_repair_flow_helpers.py::_run_selector_quality_repair_guarded_execution_with_hooks`；主脚本保留旧函数名，只负责传入现有 guard、failure-result 与 execution 函数引用。
- 为什么要做
  - 这层逻辑只决定“guard 不通过时返回失败结果、guard 通过时调用既有 execution”。下沉后 CLI 文件更像 thin wrapper，但仍复用原 `_build_paired_control_baseline_guard`、`_build_paired_control_baseline_guard_failure_result` 与 `_run_selector_quality_repair_execution`，不改 paired-control 规则、不触发额外 retrain/adopt。
- 做完如何判断有没有用
  - 旧 `_run_selector_quality_repair_guarded_execution` 仍可调用；
  - 单测确认 wrapper 传入的是主脚本当前函数引用，旧 monkeypatch 路径仍有效；
  - baseline 不完整时仍不会调用 retrain。
- 影响面结论
  - 数据源：无新增数据源；仍只读取入参中的 `report_context["factor_matrix_payload"]` 与 `retrain_context["paired_control_plan"]`。
  - 消费者：`run_stock_selector_quality_repair()` 的 retrain/adopt 前置保护、相关工具单测。
  - 确认不受影响：CLI 参数、factor matrix 写盘、history rebuild、LGBM retrain 实现、auto adopt 实现、selector registry、manifest/latest/history、recommendation_status、next_action、训练参数均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/tools/test_run_stock_selector_quality_repair.py` 为 `54 passed`。
  - Docker/app：target diff-check passed，仅 CRLF/LF warning。

### `run_stock_selector_quality_repair.py` 主 flow 编排壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 将旧 `run_stock_selector_quality_repair(...)` 中串联 paths、manifest refresh、report context、retrain context、guarded execution、report build、request context 与 persist 的 flow 编排，下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py::_run_stock_selector_quality_repair_with_hooks()`；主脚本保留旧同名入口和 guarded execution hook。
- 为什么要做
  - 这层是工具脚本到 flow helper 的编排壳，真正的 retrain/adopt、paired-control guard、factor matrix 写盘、history rebuild、registry/manifest 语义仍由既有 helper 承接。下沉后 CLI 文件更接近 thin wrapper，旧 monkeypatch/import surface 仍可用。
- 做完如何判断有没有用
  - 单测确认旧 `run_stock_selector_quality_repair(...)` 会把全部 CLI/API 参数和 `_run_selector_quality_repair_guarded_execution` hook 转给 flow helper；
  - 原有 review report、retrain/adopt、factor matrix、paired-control guard 回归测试继续通过；
  - `tools/run_stock_selector_quality_repair.py` 当前约 `358` 行。
- 影响面结论
  - 数据源：无新增数据源；仍读取同一 runtime report/manifest/quality/factor matrix 输入。
  - 消费者：`tools.run_stock_selector_quality_repair.run_stock_selector_quality_repair`、CLI `main()`、旧私有 helper monkeypatch 测试。
  - 确认不受影响：CLI 参数名、report schema、LGBM retrain、auto adopt、selector registry、manifest/latest/history、factor matrix 写盘、history rebuild、paired-control guard、`recommendation_status`、`next_action` 和训练参数均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：目标 ruff passed。
  - Docker/app：`tests/unit/tools/test_run_stock_selector_quality_repair.py` 为 `55 passed`。

### `run_rl_manual_compat_training.py` trader-report runtime 注入壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 将 `_build_pass_trader_reports` 与 `_build_trader_report` 中重复的 trader-report runtime 依赖字典构造，下沉到 `tools/rl_manual_compat_runtime_helpers.py::_build_trader_report_runtime`。
- 为什么要做
  - 这层逻辑只负责把 manifest loader、child batch payload extractor、monthly return summary、P1 facts 与 incumbent artifact id extractor 作为函数引用传给既有 runtime wrapper。它不读取或写入 registry、不改 manifest/latest/history、不启动训练 subprocess、不改变 reward、observation、action、training params 或 report payload 字段。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_manual_compat_training._build_trader_report` 与 `_build_pass_trader_reports` 仍可调用；
  - 单测确认 runtime dict 中的函数引用保持原样；
  - 既有 trader report / pass report wrapper 测试继续通过。
- 影响面结论
  - 数据源：无新增数据源；只处理内存中的函数对象引用。
  - 消费者：手工正式训练兼容入口的 trader report 与 pass report 汇总、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练 subprocess、screening candidate、continue overrides、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 99 passed。
  - Docker/app：diff check passed。

### `run_rl_manual_compat_training.py` trader-report runtime hook 共享壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 在主脚本中新增 `_build_manual_trader_report_runtime()`，让 `_build_trader_report` 与 `_build_pass_trader_reports` 共享同一套 trader-report runtime hook 组装，避免两个 wrapper 继续重复维护同一批函数引用。
- 为什么要做
  - 这层逻辑仍只负责传递 manifest loader、child batch payload extractor、monthly return summary、P1 facts 与 registry/bootstrap artifact id extractor。它不读取或写入 registry、不改 manifest/latest/history、不启动训练 subprocess、不改变 reward、observation、action、training params 或 report payload 字段。
- 做完如何判断有没有用
  - 旧 `_build_trader_report` 与 `_build_pass_trader_reports` 仍调用既有 runtime helper wrapper；
  - 单测确认 `_build_manual_trader_report_runtime()` 绑定的仍是主脚本当前函数引用；
  - 旧 monkeypatch / 兼容导入路径不丢。
- 影响面结论
  - 数据源：无新增数据源；只处理内存函数对象引用。
  - 消费者：手工正式训练兼容入口的 trader report 与 pass report 汇总、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练 subprocess、screening candidate、paired diagnostic subprocess、continue overrides、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 108 passed。
  - Docker/app：target diff-check passed。

### `run_rl_manual_compat_training.py` paired diagnostic runtime hook 共享壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 在主脚本中新增 `_build_manual_paired_same_pool_diagnostic_runtime()`，把 `main()` 末尾 paired same-pool diagnostic 的 runtime 依赖字典组装收为本地薄壳。
- 为什么要做
  - 这层逻辑只负责把 availability、continue override、same-pool schedule builder、JSON writer、diagnostic runner 与 run-update helper 作为函数引用交给既有 runtime wrapper。它不改 diagnostic schedule 契约、不改 `diagnostic_only / registry_write_enabled=False` 约束、不启动额外训练、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - `main()` 仍调用既有 `_run_paired_same_pool_diagnostic_stage_with_runtime`；
  - 单测确认 `_build_manual_paired_same_pool_diagnostic_runtime()` 绑定的仍是主脚本当前函数引用与生成目录；
  - paired same-pool diagnostic 的控制变量约束测试继续通过。
- 影响面结论
  - 数据源：无新增数据源；只处理内存函数对象引用。
  - 消费者：手工正式训练兼容入口的 paired same-pool diagnostic 阶段、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练 subprocess、screening candidate、paired diagnostic subprocess 命令构造、continue overrides、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 108 passed。
  - Docker/app：target diff-check passed。

### `run_rl_manual_compat_training.py` screening runtime hook 共享壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 在主脚本中新增 `_build_manual_high_budget_screening_stage_runtime()`，把 `_run_high_budget_screening_stage` 中 screening stage runtime 依赖字典组装收为本地薄壳。
- 为什么要做
  - 这层逻辑只负责把 screening summary、schedule builder、screening runner、failure report、candidate selection 与 continue override helper 作为函数引用交给既有 runtime wrapper。它不改 screening candidate 排序/选择、不改子进程命令、不改 continue overrides 字段、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `_run_high_budget_screening_stage` 仍调用既有 `_run_high_budget_screening_stage_with_runtime`；
  - 单测确认 `_build_manual_high_budget_screening_stage_runtime()` 绑定的仍是主脚本当前函数引用与 `_REPORT_ROOT`；
  - 旧 monkeypatch / 兼容导入路径不丢。
- 影响面结论
  - 数据源：无新增数据源；只处理内存函数对象引用。
  - 消费者：手工正式训练兼容入口的 screening stage、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练 subprocess、screening candidate、paired diagnostic subprocess、continue overrides、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 108 passed。
  - Docker/app：target diff-check passed。

### `run_rl_manual_compat_training.py` inner command hook 注入壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 将 `_build_high_budget_inner_training_command` 中的 `command_hooks` 函数引用字典构造，下沉到 `tools/rl_manual_compat_runtime_helpers.py::_build_high_budget_inner_training_command_hooks`。
- 为什么要做
  - 这层逻辑只负责把 reward-candidate regression 判断函数与 diagnostic schedule flag 函数传给既有 command wrapper。它不改命令参数、不改 schedule 内容、不启动训练 subprocess、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `_build_high_budget_inner_training_command` 仍可调用；
  - 旧 monkeypatch 路径仍通过函数引用注入生效；
  - 单测确认 hooks 字典中的函数引用保持原样。
- 影响面结论
  - 数据源：无新增数据源；只处理内存函数对象引用。
  - 消费者：手工正式训练兼容入口的 inner training command wrapper、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练 subprocess、screening candidate、continue overrides、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 100 passed。
  - Docker/app：diff check passed。

### `run_rl_manual_compat_training.py` screening stage runtime 注入壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 将 `_run_high_budget_screening_stage` 中的 screening stage runtime 依赖字典构造，下沉到 `tools/rl_manual_compat_runtime_helpers.py::_build_high_budget_screening_stage_runtime`。
- 为什么要做
  - 这层逻辑只负责把 screening summary、schedule builder、screening runner、failure report、candidate selection 与 continue override helper 作为函数引用传给既有 runtime wrapper。它不改 screening candidate 排序/选择、不改子进程命令、不改 continue overrides 字段、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `_run_high_budget_screening_stage` 仍可调用；
  - 旧 monkeypatch 路径仍通过函数引用注入生效；
  - 单测确认 runtime dict 中的函数引用保持原样。
- 影响面结论
  - 数据源：无新增数据源；只处理内存函数对象引用。
  - 消费者：手工正式训练兼容入口的 screening stage wrapper、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练 subprocess、screening candidate、continue overrides、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 101 passed。
  - Docker/app：diff check passed。

### `run_rl_manual_compat_training.py` paired diagnostic runtime 注入壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 将 `main()` 中 paired same-pool diagnostic 的 runtime 依赖字典构造，下沉到 `tools/rl_manual_compat_runtime_helpers.py::_build_paired_same_pool_diagnostic_runtime`。
- 为什么要做
  - 这层逻辑只负责把 availability、continue override、diagnostic schedule builder、diagnostic runner、JSON writer 与 run update helper 作为函数引用传给既有 diagnostic runtime wrapper。它不改 diagnostic schedule 契约、不改 `diagnostic_only / registry_write_enabled=False` 约束、不改正式训练成绩、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 paired same-pool diagnostic stage 仍走既有 runtime wrapper；
  - 单测确认 runtime dict 中的函数引用保持原样；
  - 既有 paired diagnostic stage 测试继续确认 `request_purpose=same_pool_paired_control`、`registry_write_enabled=False`、`__schedule_meta__.diagnostic_only=True`。
- 影响面结论
  - 数据源：无新增数据源；只处理内存函数对象引用。
  - 消费者：手工正式训练兼容入口的 paired same-pool diagnostic 阶段、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：正式训练成绩、CLI 参数、训练 subprocess、screening candidate、continue overrides、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 102 passed。
  - Docker/app：diff check passed。

### `run_rl_manual_compat_training.py` active-task runtime hook 转发壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 将 `_publish_high_budget_progress_update` 与 `_finalize_stale_high_budget_progress` 中 active-task runtime 构造和转发样板，下沉到 `tools/rl_manual_compat_runtime_helpers.py::_publish_high_budget_progress_update_with_active_task_hooks` 与 `_finalize_stale_high_budget_progress_with_active_task_hooks`。
- 为什么要做
  - 这层逻辑只负责把 `remove_active_training_task / upsert_active_training_task` 两个函数引用组合成 runtime dict，并继续调用既有 `_with_active_task_runtime` wrapper。它不改变 progress payload、不改变 active task 写入/删除语义、不启动训练 subprocess、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `_publish_high_budget_progress_update` 与 `_finalize_stale_high_budget_progress` 仍可调用；
  - 旧 monkeypatch 路径仍通过既有 `_with_active_task_runtime` wrapper 生效；
  - 单测确认 hooks wrapper 构造的 active-task 函数引用保持原样。
- 影响面结论
  - 数据源：无新增数据源；只处理内存函数对象引用和 progress 参数。
  - 消费者：手工正式训练兼容入口的 progress 发布/终态清理、active training task 留痕、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练 subprocess、screening candidate、continue overrides、registry 写入、manifest/latest/history、模型产物、训练参数、reward、observation、action 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 103 passed。
  - Docker/app：diff check passed。

### `generate.py` market recovery facts-only 评估下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `_evaluate_market_recovery_evidence` 的真实实现下沉到 `trading_plan_generation_shared.py::evaluate_market_recovery_evidence`，并在 `_generate.py` 保留旧下划线别名。
- 为什么要做
  - 该 helper 只根据传入的 `market_env_evidence` 和既有 `market_env_behavior_gate` 生成 `market_recovery` evidence 字典。它不读取或写入文件、不修改 `risk_hard_limits`、不决定 reentry 阶段、不计算仓位、不生成订单。下沉后 `_generate.py` 少维护一段 facts-only 评估壳，正式 reentry 裁决仍由原 `_apply_reentry_governance_to_risk_hard_limits` 执行。
- 做完如何判断有没有用
  - 旧 `trading_plan_generation_service_generate._evaluate_market_recovery_evidence` 仍可调用；
  - 单测确认旧入口真实指向 shared helper；
  - market recovery 的 strong/healing/weak 阈值和 `hard_risk_off_thresholds` 字段保持。

- 影响面结论
  - 数据源：无新增数据源；只处理函数入参中的 market env evidence 内存字典。
  - 消费者：`_apply_reentry_governance_to_risk_hard_limits` 的 `market_recovery` evidence、交易计划 diagnostics/readout、相关 reentry 单测。
  - 确认不受影响：reentry 阶段判断、买入权限、effective position limit、risk hard limits、订单构建、资金、仓位、Team Signals、Position Sizing 正常路径、latest/history/manifest、模型产物、调度入口均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_reentry_governance.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/zservices/test_trading_plan_generation_reentry_governance.py` 为 `10 passed`。
  - Docker/app：target diff-check passed，仅 CRLF/LF warning。

### zservices/data：trad_data asset index canonical 子域入口收口（2026-06-20，北京时间）

- 我们想做什么
  - 为 `trad_data` 文件资产可重建查询索引补 canonical 子域入口 `zservices/data/trad_data_asset_index/index_service.py`，并把两个 diagnostics CLI 改为直接消费 canonical 入口。
- 为什么要做
  - `trad_data_asset_index_service.py` 是 data readout/diagnostics 边界：Mongo 只保存可重建文件资产索引，文件系统仍是数据 SSOT。给它补子域入口，可以让后续 data readout 入口更清楚，同时不改下载 Core、metadata SSOT、schema 或生产消费者。
- 做完如何判断有没有用
  - canonical index 承载真实实现，旧 service 暴露同一批兼容函数和常量；
  - `tools/diagnostics/rebuild_trad_data_asset_index.py` 与 `tools/diagnostics/query_trad_data_asset_index.py` 直接导入 canonical；
  - `tests/unit/zservices/data/test_trad_data_asset_index_service.py` 已补 AST 防回流测试，确认两个 diagnostics CLI 不再直接导入旧 `trad_data_asset_index_service`；
  - `tests/unit/zservices/data/test_trad_data_asset_index_service.py` 的主行为测试已直接导入 canonical，旧 service 删除后由 retired shim 护栏禁止回流；
  - `zui/pages/system_overview_page.py` 的只读周期工作台 readout 已改直接消费 canonical，并由 UI 单测保护不回流旧 service；
  - 旧 `zservices.data.trad_data_asset_index_service` 已删除；新增零消费者防回流测试，确保其它 `tools/zui/zservices` 消费者不再直接接旧入口。
- 影响面结论
  - 数据源：无新增数据源；仍只扫描 `trad_data/unified` 文件路径与可重建元数据。
  - 消费者：两个 diagnostics CLI、系统概览页只读 readout、`tests/unit/zservices/data/test_trad_data_asset_index_service.py`、CLI 单测、UI 单测。
  - 确认不受影响：下载 Core、GapAnalysis、metadata SSOT、schema、缓存/数据库写入、正式 scheduler、训练/模型产物、latest/history/manifest 均不变。
  - 回滚方式：如确需恢复旧入口，只能恢复为纯 re-export，并重新复核消费者；同时还原相关单测与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/zservices/data/test_trad_data_asset_index_service.py`、`tests/unit/test_query_trad_data_asset_index_cli.py`、`tests/unit/test_rebuild_trad_data_asset_index_cli.py` 为 `16 passed`。

### zservices/data：trad_data asset index legacy import allowlist 护栏（2026-06-20，北京时间）

- 我们想做什么
  - 在 `tests/unit/zservices/data/test_trad_data_asset_index_service.py` 增加 AST 防回流测试，扫描 `tools / zui / zservices`，要求旧 `zservices.data.trad_data_asset_index_service` 只出现在已评估的 allowlist 文件里。
- 为什么要做
  - 当前 data readout/diagnostics/UI、web/stock_behavior best-effort refresh、scheduler/training handler asset-index 维护已改走 canonical 子域入口。allowlist 测试把 legacy import 限定在 canonical re-export 兼容层，防止后续新代码把旧 service 当普通入口继续扩散。
- 做完如何判断有没有用
  - diagnostics CLI 和系统概览页继续走 canonical；
  - 旧 service 不允许再出现在 runtime 消费者中，文件本身也不得回流；
  - 若新增 tools/zui/readout 代码直接导入旧 service，测试会失败。

- 影响面结论
  - 数据源：无新增数据源；测试只读源码 AST。
  - 消费者：测试护栏本身。
  - 确认不受影响：下载 Core、GapAnalysis、metadata SSOT、schema、缓存/数据库写入、正式 scheduler、训练/模型产物、latest/history/manifest 均不变。
  - 回滚方式：还原 `tests/unit/zservices/data/test_trad_data_asset_index_service.py`、`tests/unit/zservices/test_legacy_index_shims_are_thin.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/zservices/data/test_trad_data_asset_index_service.py`、`tests/unit/test_query_trad_data_asset_index_cli.py`、`tests/unit/test_rebuild_trad_data_asset_index_cli.py` 为 `17 passed`。
  - Docker/app：target diff-check passed。

### zservices/data：data web asset-index refresh canonical import 收口（2026-06-20，北京时间）

- 我们想做什么
  - 将 `zservices/data/data_download_web_service.py::_refresh_trad_data_asset_index_for_trade_date()` 的 `trad_data_asset_index` 导入面，从旧 `zservices.data.trad_data_asset_index_service` 收口到 canonical 子域入口 `zservices.data.trad_data_asset_index.index_service`。
- 为什么要做
  - `data_download_web_service.py` 是 web adapter；该函数只是下载后 best-effort 刷新同一 trad_data 文件资产索引。改 import surface 能继续减少 `zservices.data.trad_data_asset_index_service` 的直接消费者，但不改索引函数、参数、Mongo collection、`trad_data/unified` 路径或下载 Core 行为。
- 做完如何判断有没有用
  - 单测 patch 目标同步到 canonical module；
  - AST 防回流测试要求 `data_download_web_service.py` 直接导入 canonical；
  - legacy allowlist 移除 `zservices/data/data_download_web_service.py`。
- 影响面结论
  - 数据源：无新增数据源；仍只按 trade_date 扫描 `trad_data/unified` 的 raw/derived 文件。
  - 生产者：`DataDownloadWebService._refresh_trad_data_asset_index_for_trade_date()`。
  - 消费者：data management web 下载流程的 best-effort asset-index refresh、相关 web service 单测、asset-index 防回流测试。
  - 确认不受影响：下载 Core、GapAnalysis、metadata SSOT、schema、正式 scheduler、stock_behavior runtime、训练/模型产物、latest/history/manifest 均不变；索引写入函数与参数不变。
  - 回滚方式：还原 `zservices/data/data_download_web_service.py`、`tests/zservices/data/test_data_download_web_service_symbol_universe_contract.py`、`tests/unit/zservices/data/test_trad_data_asset_index_service.py` 与本记录即可。

### zservices/data：data download web helper 内部边界护栏（2026-06-20，北京时间）

- 我们想做什么
  - 为 `zservices/data/data_download_web_service_helpers.py` 增加 import surface 防回流测试，固定它只能被 `zservices/data/data_download_web_service.py` 直接消费。
- 为什么要做
  - 该 helper 承载 symbol universe 解析、交易日派生、CSV 写入等 web adapter 内部壳逻辑；它不是下载 canonical service，也不应被 scheduler、UI 或工具脚本绕过 `DataDownloadWebService` / `DataDownloadFacade` 直接调用。
- 做完如何判断有没有用
  - 若后续新代码直接导入 `data_download_web_service_helpers.py`，目标测试会失败，要求改走正式 web/facade/service 入口或单独评估边界。
  - 不改 `DataDownloadWebService` 行为，不改下载 Core、metadata SSOT、schema、缓存/数据库写入、调度入口、latest/history/manifest。
- 影响面结论
  - 数据源：无新增数据源；测试只读源码 AST。
  - 消费者：测试护栏本身；正式生产消费者仍只有 `DataDownloadWebService`。
  - 确认不受影响：下载 Core、GapAnalysis、UnifiedDataStatusService、DownloadStatusManager、scheduler、UI、训练/模型产物、latest/history/manifest 均不变。
  - 回滚方式：还原 `tests/zservices/data/test_data_download_web_service_symbol_universe_contract.py`、`docs/architecture/zservices_three_layer_map.md` 与本记录即可。
- 本轮验证结果
  - Docker/app：target ruff passed。
  - Docker/app：`tests/zservices/data/test_data_download_web_service_symbol_universe_contract.py` 为 `20 passed`。
  - Docker/app：target diff-check passed。

### zservices/data：GapAnalysis audit 内部边界护栏（2026-06-20，北京时间）

- 我们想做什么
  - 为 `zservices/data/gap_analysis/audit.py` 增加 import surface 防回流测试，固定它只能被 `GapAnalysisService` 与 `zservices/data/gap_analysis/mixins/*` 内部消费。
- 为什么要做
  - `audit.py` 只是 GapAnalysis 内部最小审计 logger，主要服务运行时日志与测试 monkeypatch。它不应成为工具、UI、scheduler 或其它服务绕过 `GapAnalysisService` 的公共入口。
- 做完如何判断有没有用
  - 若后续新代码直接导入 `zservices.data.gap_analysis.audit`，目标测试会失败，要求改走 `GapAnalysisService`、download facade/service 或单独评估边界。
  - 不改缺口分析算法、不改 metadata SSOT、不改缓存/数据库写入、不改下载 Core、不改 schema、latest/history/manifest。
- 影响面结论
  - 数据源：无新增数据源；测试只读源码 AST。
  - 消费者：测试护栏本身；正式生产消费者仍是 GapAnalysis service 内部实现。
  - 确认不受影响：GapAnalysis API、unified download core、UnifiedDataStatusService、DataDownloadFacade、scheduler、UI、训练/模型产物、latest/history/manifest 均不变。
  - 回滚方式：还原 `tests/unit/zservices/data/test_no_circular_imports_core_gap_analysis.py`、`docs/architecture/zservices_three_layer_map.md` 与本记录即可。
- 本轮验证结果
  - Docker/app：target ruff passed。
  - Docker/app：`tests/unit/zservices/data/test_no_circular_imports_core_gap_analysis.py` 为 `3 passed`。
  - Docker/app：target diff-check passed。

### zservices/data：UnifiedDataStatusService readout 边界护栏（2026-06-20，北京时间）

- 我们想做什么
  - 为 `zservices/data/unified_data_status_service.py` 增加 import surface 防回流测试，固定它当前只允许 data web、data operation orchestration 与 UI readout 直接消费。
- 为什么要做
  - 该服务承载数据状态、缺口摘要、metadata 状态展示和缓存清理等 readout/status 能力；它不应被工具脚本、scheduler 或其它服务绕过下载 facade / web service 当作新的数据主入口。
- 做完如何判断有没有用
  - 若后续新代码直接导入 `zservices.data.unified_data_status_service`，目标测试会失败，要求改走 `DataDownloadFacade`、`DataDownloadWebService` 或明确 readout adapter。
  - 不改状态计算、不改缺口分析、不改 metadata SSOT、不改下载 Core、不改 schema、缓存/数据库写入、调度入口、latest/history/manifest。
- 影响面结论
  - 数据源：无新增数据源；测试只读源码 AST。
  - 消费者：测试护栏本身；允许的生产消费者仍是 data web、data operation orchestration 与 UI readout。
  - 确认不受影响：DataDownloadFacade、UnifiedDownloadCore、GapAnalysisService、DownloadStatusManager、scheduler、训练/模型产物、latest/history/manifest 均不变。
  - 回滚方式：还原 `tests/unit/zservices/data/test_unified_data_status_service_index_minute_30m.py`、`docs/architecture/zservices_three_layer_map.md` 与本记录即可。
- 本轮验证结果
  - Docker/app：target ruff passed。
  - Docker/app：`tests/unit/zservices/data/test_unified_data_status_service_index_minute_30m.py` 为 `7 passed`。
  - Docker/app：target diff-check passed。

### zservices/data：DownloadStatusManager 状态库写入口护栏（2026-06-20，北京时间）

- 我们想做什么
  - 为 `zservices/data/download_status_manager.py` 增加 import surface 防回流测试，固定它当前只允许 `DataDownloadWebService` 与正式 scheduler handler 直接消费。
- 为什么要做
  - `DownloadStatusManager` 管理 `runtime_data/download_status.db` 的下载历史和每日更新状态，属于状态记录器。若工具、UI 或其它服务直接写它，容易绕过 data web / scheduler 的正式更新流程，造成状态库和真实下载链路脱节。
- 做完如何判断有没有用
  - 若后续新代码直接导入 `zservices.data.download_status_manager`，目标测试会失败，要求改走 `DataDownloadWebService`、scheduler handler 或明确 readout adapter。
  - 不改 SQLite schema、不改状态写入逻辑、不改下载 Core、不改 raw coverage audit、不改调度入口、latest/history/manifest。
- 影响面结论
  - 数据源：无新增数据源；测试只读源码 AST。
  - 消费者：测试护栏本身；允许的生产消费者仍是 data web 和正式 scheduler handler。
  - 确认不受影响：DataDownloadWebService、scheduler stock price update、raw snapshot coverage audit、UnifiedDownloadCore、GapAnalysisService、UI、训练/模型产物、latest/history/manifest 均不变。
  - 回滚方式：还原 `tests/unit/test_download_status_manager_batch_summary.py`、`docs/architecture/zservices_three_layer_map.md` 与本记录即可。
- 本轮验证结果
  - Docker/app：target ruff passed。
  - Docker/app：`tests/unit/test_download_status_manager_batch_summary.py` 为 `4 passed`。
  - Docker/app：target diff-check passed。

### zservices/data：DataOperationService orchestration mixin 内部边界护栏（2026-06-20，北京时间）

- 我们想做什么
  - 为 `zservices/data/data_operation_service_orchestration_mixin.py` 增加 import surface 防回流测试，固定它只能被 `zservices/data/data_operation_service.py` 组合。
- 为什么要做
  - 该 mixin 是 `DataOperationService` 的同层拆分，承载编排/下载相关重方法。若 UI、scheduler、工具或治理 adapter 直接导入 mixin，就会绕开 `DataOperationService` 的正式初始化、接口契约和后续治理边界。
- 做完如何判断有没有用
  - 若后续新代码直接导入 `zservices.data.data_operation_service_orchestration_mixin`，目标测试会失败，要求改走 `DataOperationService` 或单独评估边界。
  - 不改编排逻辑、不改下载 facade、不改缺口分析、不改 metadata SSOT、不改任务调度、不改 schema、缓存/数据库写入、latest/history/manifest。
- 影响面结论
  - 数据源：无新增数据源；测试只读源码 AST。
  - 消费者：测试护栏本身；允许的生产消费者仍只有 `DataOperationService`。
  - 确认不受影响：DataOperationService 对外 API、UI data management、unified data download job、governance adapter、UnifiedDownloadCore、GapAnalysisService、训练/模型产物、latest/history/manifest 均不变。
  - 回滚方式：还原 `tests/zservices/data/test_data_operation_service_orchestration_mixin_recommendations.py`、`docs/architecture/zservices_three_layer_map.md` 与本记录即可。
- 本轮验证结果
  - Docker/app：target ruff passed。
  - Docker/app：`tests/zservices/data/test_data_operation_service_orchestration_mixin_recommendations.py` 为 `3 passed`。
  - Docker/app：target diff-check passed。

### zservices/data：stock_behavior asset-index refresh canonical import 收口（2026-06-20，北京时间）

- 我们想做什么
  - 将 `zservices/data/stock_behavior_runtime.py::_refresh_stock_behavior_asset_index_best_effort()` 的 `trad_data_asset_index` 导入面，从旧 `zservices.data.trad_data_asset_index_service` 收口到 canonical 子域入口 `zservices.data.trad_data_asset_index.index_service`。
- 为什么要做
  - `stock_behavior_runtime.py` 在生成 stock_behavior daily/manifest 后，只 best-effort 刷新同一份 trad_data 文件资产索引。改 import surface 能继续减少旧 service 直接消费者，但不改 stock_behavior 特征计算、daily/manifest/last pointer 路径、Mongo collection、`trad_data/unified` 路径或训练消费口径。
- 做完如何判断有没有用
  - AST 防回流测试要求 `stock_behavior_runtime.py` 直接导入 canonical；
  - legacy allowlist 移除 `zservices/data/stock_behavior_runtime.py`；
  - scheduler/training handler 不再保留在 legacy allowlist。
- 影响面结论
  - 数据源：无新增数据源；仍只把已生成的 stock_behavior daily/manifest 文件路径交给 asset-index upsert。
  - 生产者：`refresh_stock_behavior_for_date()` 末尾的 best-effort asset-index refresh。
  - 消费者：stock_behavior runtime 输出 metadata 中的 `trad_data_asset_index_refresh`、asset-index 防回流测试。
  - 确认不受影响：stock_behavior 特征计算、daily/manifest/last pointer 写入、训练/模型产物、registry、latest/history/manifest、正式 scheduler、下载 Core、schema 均不变；索引写入函数与参数不变。
  - 回滚方式：还原 `zservices/data/stock_behavior_runtime.py`、`tests/unit/zservices/data/test_trad_data_asset_index_service.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：目标 ruff passed。
  - Docker/app：与 scheduler 收口合并验证，`tests/unit/zservices/data/test_trad_data_asset_index_service.py`、`tests/unit/zservices/jobs/test_scheduler_snapshot_sync_hooks.py` 为 `21 passed`。
  - Docker/app：target diff-check passed。

### zservices/jobs：scheduler asset-index refresh canonical import 收口（2026-06-20，北京时间）

- 我们想做什么
  - 将 `zservices/jobs/data_update_scheduler/scheduler_handlers_mixin.py::_refresh_trad_data_asset_index_after_stock_price_update()` 与 `scheduler_training_mixin_lgbm_weekly_training.py::_reconcile_trad_data_asset_index_best_effort()` 的导入面，从旧 `zservices.data.trad_data_asset_index_service` 收口到 canonical 子域入口 `zservices.data.trad_data_asset_index.index_service`。
- 为什么要做
  - 两处都是 scheduler 内的 best-effort asset-index 维护：一个在 stock price 更新后按 trade_date upsert，另一个在 LGBM weekly prepare 前 reconcile 可重建文件索引。改 import surface 能完成 data asset-index 消费者收口，但不改 scheduler 正式 request 入口、任务类型、训练参数、registry、manifest/latest/history 或 Mongo 写入函数参数。
- 做完如何判断有没有用
  - scheduler 相关 AST 防回流测试要求两处直接导入 canonical；
  - scheduler best-effort 异常测试的 monkeypatch 目标同步到 canonical；
  - legacy allowlist 只剩 canonical re-export。
- 影响面结论
  - 数据源：无新增数据源；仍只扫描 `trad_data/unified` 文件路径与可重建元数据。
  - 生产者：stock price update 后的 best-effort asset-index refresh、LGBM weekly prepare 的 best-effort reconcile。
  - 消费者：scheduler task metadata 中的 `trad_data_asset_index_refresh` / reconcile payload、相关 scheduler 单测、asset-index 防回流测试。
  - 确认不受影响：scheduler 正式 request 收件口径、任务注册、下载 Core、stock_behavior 特征计算、训练参数、registry、模型产物、latest/history/manifest、schema 均不变；索引写入/校验函数与参数不变。
  - 回滚方式：还原 `zservices/jobs/data_update_scheduler/scheduler_handlers_mixin.py`、`zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_lgbm_weekly_training.py`、`tests/unit/zservices/jobs/test_scheduler_snapshot_sync_hooks.py`、`tests/unit/zservices/data/test_trad_data_asset_index_service.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：目标 ruff passed。
  - Docker/app：`tests/unit/zservices/data/test_trad_data_asset_index_service.py`、`tests/unit/zservices/jobs/test_scheduler_snapshot_sync_hooks.py` 为 `21 passed`。
  - Docker/app：target diff-check passed。

### zui 系统概览 trad_data index readout canonical 收口（2026-06-20，北京时间）

- 我们想做什么
  - 把 `zui/pages/system_overview_page.py` 中 `trad_data` 文件资产索引只读 readout 的导入面，从旧 `zservices.data.trad_data_asset_index_service` 收口到 canonical 子域入口 `zservices.data.trad_data_asset_index.index_service`。
- 为什么要做
  - 系统概览页只展示 `daily_workflow` 后的 `trad_data_index` 读板状态，不生产索引、不写 Mongo、不触发下载。迁到 canonical 后，readout/UI 消费者与 diagnostics CLI 使用同一个明确入口，旧 service 继续只作为兼容实现面。
- 做完如何判断有没有用
  - `_load_trad_data_asset_index_readout()` 的 Mongo summary 与文件 fallback 逻辑保持不变；
  - Redis cache 命中仍不会查询 Mongo；
  - UI AST 单测确认系统概览页直接消费 canonical，不再直接导入旧 service。

- 影响面结论
  - 数据源：无新增数据源；仍只读 Redis readout cache、Mongo 可重建索引 summary，失败时回退扫描 `trad_data/unified` 文件。
  - 消费者：系统概览页周期工作台 readout、`tests/unit/zui/test_system_overview_periodic_workbench.py`。
  - 确认不受影响：scheduler、data web、stock_behavior runtime、下载 Core、schema、缓存/数据库写入、模型产物、latest/history/manifest、正式交易链路均不变。
  - 回滚方式：还原 `zui/pages/system_overview_page.py`、`tests/unit/zui/test_system_overview_periodic_workbench.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：系统概览周期工作台相关单测 passed。

| 子域 | 当前主职责 | canonical service | readout / diagnostics | research / sandbox | adapter / 调度边界 | 本轮治理结论 |
| --- | --- | --- | --- | --- | --- | --- |
| `zservices/trading` | 正式交易计划、离线评估、promotion evidence、交易行为 facts-only 诊断 | `trading_plan_generation_service.py`、`trading_plan_offline_evaluation_service.py`、`promotion_evidence_service.py`、`trade_gate_offline_compare_service.py` | `trading_plan_generation_service_modules/*_diagnostics.py`、`trading_plan_brief` 下游读板、`promotion_evidence` | `production_aligned_replay_service.py`、各类 `*_offline_compare_service.py` 仅作隔离/只读评估 | scheduler 只应调用正式 handler 或明确 compare/replay 入口；不得绕过正式计划写盘链 | 继续只抽 facts-only diagnostics / metadata / artifact 壳；订单、资金、仓位、risk hard limits、governance cap、team signals、position sizing 正常路径列为暂停区 |
| `zservices/preflight` | 正式前置检查、证据读板、review case pack、只读研究证据汇总 | `formal_evidence_summary_service.py`、`review_case_pack_service.py`、`trading_plan_briefing_service.py` | `readout/index_service.py`、`trading_plan_briefing_helpers.py`、各类 `*_readout_service.py` | `research_replay_sandbox/index_service.py`、`offline_eval_compare/index_service.py` 的 compare/readout 聚合 | 顶层 `*_index_service.py` 已退役；消费者直接接 canonical 子域入口 | 已确认 `offline_eval_compare` 与 `research_replay_sandbox` 均有 canonical 子域入口和 retired shim 回流测试；后续优先补缺失子域 index，不反向扩张顶层服务 |
| `zservices/training` | RL/LGBM 正式训练 runtime、manifest/history/registry 生产、训练评估事实 | `rl_training_runtime.py`、`lgbm_training_runtime.py`、`stock_selection_quality_service.py` | `*_eval_diagnostics.py`、`*_metadata.py`、训练读板 summary/helper | `style_fit_shadow_training_service.py`、`held_action_shadow_training_service.py`、research-only feature 服务 | CLI 应通过 `tools/run_rl_training_from_schedule.py` / 手工兼容壳进入，不直接绕过 runtime | 治理时必须按模型治理处理；报告/metadata helper 可小步下沉，reward、observation、registry、latest/history/manifest 禁止轻改 |
| `zservices/data` | 数据下载、缺口分析、统一下载 Core、数据状态服务 | `download_facade.py -> unified_download_service.py -> core/unified_download_core.py`、`gap_analysis/*` | `unified_data_status_service.py`、download status/readout 服务 | 数据质量/覆盖率分析只读服务，不得替代下载 SSOT | scheduler/data UI 通过 facade/service 调用，禁止恢复旧 `data_download_service_impl.py` | 当前有工作区脏改，后续治理先只读确认生产者/消费者；不在本轮触碰下载 Core 行为 |
| `zservices/jobs` | 唯一 scheduler、日常任务编排、训练/数据/计划任务 handler | `data_update_scheduler/scheduler.py` 与 handler/mixin 组合 | task metadata、workflow report、preflight guard 只读结果 | research/diagnostics 只能作为 best-effort metadata，不得写正式 request 消费者 | 正式 request 统一消费者仍是 `scheduler`；长跑优先 `scheduler_iofast` | 后续治理重点是 handler/mixin 继续拆薄，但不得改调度入口、正式 request 收件口径或 latest/history 写入顺序 |

- 本轮已确认的无伤收口证据：
  - `zservices/preflight/offline_eval_compare/index_service.py` 是 canonical 入口；旧 `zservices/preflight/offline_eval_compare_index_service.py` 已删除。
  - `zservices/preflight/research_replay_sandbox/index_service.py` 是 canonical 入口；旧 `zservices/preflight/research_replay_sandbox_index_service.py` 已删除。
  - `zservices/preflight/readout/index_service.py` 是 review readout canonical 入口；旧 `readout_index_service.py` 与历史 `review_readout_index_service.py` 已删除。
  - `zservices/preflight/asset_manifest/index_service.py`、`coverage_readiness/index_service.py`、`governance_inventory/index_service.py` 均已有 canonical 子域入口；对应旧顶层 shim 已删除。
  - `zservices/preflight/context_hub_mongo/index_service.py` 是 context_hub Mongo 可重建查询索引 canonical 入口；旧 `context_hub_mongo_index_service.py` 已删除，`tools/diagnostics/mirror_context_hub_to_mongo.py`、`query_context_hub_index.py` 与 `zui/pages/system_overview_page.py` 已改为直接消费 canonical 子域入口。Mongo 仍只保存 metadata-only 索引，文件仍是 SSOT。
  - `zservices/preflight/scheduler_preflight_guard/index_service.py` 是 scheduler preflight guard canonical 入口；旧 `data_update_scheduler_preflight.py` 已删除，生产消费者 `zservices/jobs/data_update_scheduler/runner.py` 已直接消费 canonical 子域入口。
  - 当前复核未发现 `tools`、`zservices`、`zui` 生产/UI 代码继续消费 preflight 顶层 index shim；`tests/unit/zservices/preflight/test_preflight_canonical_index_consumer_guard.py` 与 retired shim 护栏防止回流。
  - 回归测试：`tests/unit/zservices/preflight/test_preflight_canonical_index_consumer_guard.py`、`test_offline_eval_compare_index_service.py`、`test_research_replay_sandbox_index_service.py`、`test_readout_index_service.py`、`test_asset_manifest_index_service.py`、`test_coverage_readiness_index_service.py`、`test_governance_inventory_index_service.py`、`tests/unit/test_context_hub_mongo_index_service.py`、`test_scheduler_preflight_guard_index_service.py`。
  - 2026-06-20 当前工作区复验：Docker/app 目标 ruff passed；preflight canonical/shim、防回流、data asset-index canonical 消费者、jobs asset-index refresh 目标回归 `51 passed`。

### README 认知层长段落 docs-only 瘦身（2026-06-20，北京时间）

- 我们想做什么
  - 将 README `2.0 已实现的只读认知层扩展` 中重复维护的 MarketEnv、market breadth、sector resonance、RL observation、ICIR、P4-lite、context_hub 与 cloud_review 字段级流水压缩为入口、红线和权威文档指针。
- 为什么要做
  - 当前问题确实存在：README 已经承担过多业务设计补偿，容易让新人把一次性实验、字段细节或历史流水当成当前正式执行入口。对交易系统来说，最重要的是先知道该读哪份正式事实、哪些只读资产不能改行为；字段级细节应放在 `PROJECT_CONTRACTS`、专题 howto 或模型版本账本里维护。
- 做完如何判断有没有用
  - README 仍保留认知层固定产物、`*_last + history` 纪律、测试态不得冒充正式财富、P0/P1/P2/P4 落地顺序、最小消费顺序和新人交接命令；
  - 具体字段规则仍由 `docs/architecture/PROJECT_CONTRACTS.md`、`docs/architecture/MODEL_VERSION_REGISTRY.md`、`docs/architecture/RL_MAINLINE_GUIDE.md`、`docs/howto/evaluation_entrypoints.md` 与 `docs/architecture/COGNITIVE_LAYER_ENTRY_ARCHIVE.md` 承接；
  - 不改代码、不改调度、不改模型、订单、仓位、selector registry、RL latest/history/manifest 或运行态产物。
- 回滚方式
  - 还原 `README.md` 中本次 `2.0` 压缩段落与本治理记录即可；业务运行状态不需要回滚。

### README 认知层 2.0 二次 docs-only 瘦身（2026-06-20，北京时间）

- 我们想做什么
  - 将 README `2.0 已实现的只读认知层扩展` 中仍重复维护的目录枚举、命令流水、云端桥接协议、场景清单、历史保留细节和字段级验收，进一步压缩为固定入口、固定阅读顺序、固定红线和权威文档指针。
- 为什么要做
  - `docs/architecture/PROJECT_CONTRACTS.md` 已承接认知层产物契约、云端归因场景、`runtime_data/test/*` 写入纪律和验收口径；`docs/howto/evaluation_entrypoints.md` 已承接统一评价主链、解释性资产、context_hub 与认知层读法；`docs/architecture/COGNITIVE_LAYER_ENTRY_ARCHIVE.md` 已承接极短归档入口。README 继续保留长命令和目录清单会把入口文档重新变成补设计文档。
- 做完如何判断有没有用
  - README 仍保留 context_hub 总目录、日级只读摘要、复盘资产、测试态不得覆盖正式 latest、人与 AI 的固定阅读顺序、只读红线和权威文档指针；
  - README 不再重复维护云端桥接、目录枚举、命令流水和字段级说明；
  - 不改代码、不改配置、不改调度、不改模型、训练、selector、registry、订单、仓位、latest/history/manifest 或运行态产物。
- 影响面结论
  - 数据源：无；纯 README/docs 治理。
  - 生产者：无新增生产者；本次只调整文档表达。
  - 消费者：新 AI / 人工读 README 的入口理解；不影响 Python import、CLI、UI route、scheduler 或 runtime consumer。
  - 回滚方式：还原 `README.md` 中本次 `2.0` 压缩段落与本记录即可；业务运行状态不需要回滚。
- 本轮验证结果
  - Docker/app：diff check passed。
  - Docker/app：README 当前 `634` 行。

### README 新人交接清单 docs-only 瘦身（2026-06-20，北京时间）

- 我们想做什么
  - 将 README `2.0.1 新人 / 新 AI 固定交接清单` 中仍直接维护的认知层命令流水、字段级读法和测试命令，收口为固定先读文档、固定先看事实、固定红线和权威承接入口。
- 为什么要做
  - 新人清单本身是入口文档，不应继续承载云端桥接命令、页面测试命令或长期记忆字段解释；这些细节已经由 `docs/architecture/COGNITIVE_LAYER_ENTRY_ARCHIVE.md`、`docs/howto/evaluation_entrypoints.md`、`docs/architecture/PROJECT_CONTRACTS.md` 与 `tools/readme-tools.md` 承接。
- 做完如何判断有没有用
  - README 仍能在 5 分钟内告诉新人先看哪三份文档、哪几份正式事实、哪些结论不能上线；
  - README 不再重复维护认知层 smoke、asset manifest、cloud payload、materialize 和页面测试命令，避免入口文档再次变成补设计文档；
  - 不改代码、不改调度、不改模型、订单、仓位、selector registry、RL latest/history/manifest 或运行态产物。
- 回滚方式
  - 还原 `README.md` 中 `2.0.1` 段落与本治理记录即可；业务运行状态不需要回滚。
- 本轮验证结果
  - Docker/app：diff check passed。
  - Docker/app：README 当前 `581` 行。

### README metadata / gap-analysis 命令流水 docs-only 瘦身（2026-06-20，北京时间）

- 我们想做什么
  - 将 README `3) SSOT 索引` 中 metadata SSOT / gap-analysis smoke 直接维护的 Docker 命令清单，收口为数据治理母文档、数据类型 checklist 和诊断工具族指针。
- 为什么要做
  - metadata 与 gap analysis 靠近正式数据 SSOT，README 只应保留路径、红线和权威入口；历史索引回填、轻量一致性校验、smoke 和静态门禁命令继续堆在 README，会让入口文档重新变成数据链补设计文档。
- 做完如何判断有没有用
  - README 仍保留 `trad_data/unified/metadata/*.meta.json`、SSOT 缺失显式返回和不得静默 fallback 旧扫描器的红线；
  - 具体命令下沉到 `docs/architecture/DATA_STORAGE_AND_METADATA_GOVERNANCE.md`、`docs/howto/add_new_data_type_checklist.md` 与 `tools/diagnostics/*metadata* / *gap_analysis* / *daily_workflow_smoke*`；
  - 不改代码、不改数据下载、不改 metadata schema、不改调度、不改 latest/history/manifest 或运行态产物。
- 回滚方式
  - 还原 `README.md` 中 metadata/gap-analysis 段落与本治理记录即可；业务运行状态不需要回滚。
- 本轮验证结果
  - Docker/app：diff check passed。
  - Docker/app：README 当前 `571` 行。

### README Bayes / PositionSizing 命令流水 docs-only 瘦身（2026-06-20，北京时间）

- 我们想做什么
  - 将 README 中 Score->Return 校准、PositionSizing 后验、Bayes 证据闭环和 replay_weekly 补样本的直接 Docker 命令，收口为正式产物、边界红线和权威 howto 指针。
- 为什么要做
  - Bayes / PositionSizing 靠近真钱仓位缩放，README 不应维护一次性生成命令或长跑 replay 命令。具体运行入口、容器选择、governed-safe / backfill 区分和验收顺序已经由 `docs/howto/bayes_evidence_maintenance.md`、`docs/architecture/PROJECT_CONTRACTS.md` 与 `tools/readme-tools.md` 承接。
- 做完如何判断有没有用
  - README 仍保留 `score_return_calibration_last.json`、`position_sizing_posterior_last.json`、`position_sizing_mode_policy_last.json`、`60d` 不偷看未来、自动复评和不得静默接管正式仓位的红线；
  - README 不再重复维护 `calibrate_score_return_once.py`、`update_position_sizing_posterior_once.py`、`refresh_bayes_evidence_closure.py` 和 `replay_weekly_offline_eval_history.py` 的具体命令；
  - 不改代码、不改配置、不改调度、不改仓位默认模式、不改 latest/history/manifest 或运行态产物。
- 回滚方式
  - 还原 `README.md` 中 Bayes / PositionSizing 段落与本治理记录即可；业务运行状态不需要回滚。
- 本轮验证结果
  - Docker/app：diff check passed。
  - Docker/app：README 当前 `566` 行。

### README 可插拔外挂能力长流水 docs-only 瘦身（2026-06-20，北京时间）

- 我们想做什么
  - 将 README `能力索引` 中重复维护的 Pandera / RL Optuna / LGBM Optuna / QuantStats 动态命令、readiness、objective、secondary acceptance、runner 示例与 LGBM smoke 长流水，压缩为统一入口、固定查看命令、只读产物和红线。
- 为什么要做
  - `docs/howto/optional_capabilities_entrypoints.md` 已经是可插拔外挂能力的 SSOT，`PROJECT_CONTRACTS.md` 也固定了这些能力不得误接正式主链。README 继续重复维护细节会让新人把 research-only 动态流水误读为正式训练、正式 selector current 或正式 latest/history/manifest 入口。
- 做完如何判断有没有用
  - README 仍能告诉新 AI 先看 `docs/howto/optional_capabilities_entrypoints.md`、`show_capability_status.py`、UI 看板、RL Optuna readiness 和 progress；
  - README 明确保留 Optuna research-only、默认关闭、不得直接当正式冠军/adopt/current 的红线；
  - runner、参数空间、objective/secondary acceptance、LGBM smoke 和产物读法交给 howto 维护；
  - 不改代码、不改配置、不改模型、训练、selector、registry、latest/history/manifest 或运行态产物。
- 回滚方式
  - 还原 `README.md` 中本次可插拔外挂能力压缩段落与本治理记录即可；业务运行状态不需要回滚。
- 本轮验证结果
  - Docker/app：diff check passed。
  - Docker/app：README 当前 `947` 行。
  - Docker/app：目标代码 ruff passed，`tests/unit/test_run_rl_high_budget_training.py` 为 `63 passed`（确认本轮叠加改动未破坏同批 RL helper 治理验证）。

### README 生产对齐回放长流水 docs-only 瘦身（2026-06-20，北京时间）

- 我们想做什么
  - 将 README 顶部 `生产对齐回放入口` 中重复维护的 replay mode、账户快照、赚钱诊断刷新、官方账本边界、训练治理入口和接口治理速记，压缩为入口、UI 路径、红线和权威文档指针。
- 为什么要做
  - `docs/howto/evaluation_entrypoints.md` 已经承接回放工具地图、执行模式和 Docker 命令，`docs/architecture/PROJECT_CONTRACTS.md` 已经承接 replay/compare 不得覆盖正式计划、账本和 latest/history/manifest 的边界。README 顶部继续维护同一批动态流水，会让新人把一次性上下文误读成新的主链事实。
- 做完如何判断有没有用
  - README 仍保留 `tools/run_production_aligned_replay.py`、Web `诊断 -> 生产对齐回放`、howto/PROJECT_CONTRACTS 指针和不得覆盖正式产物的红线；
  - 具体 replay mode、账户快照、profit diagnostics 场景、历史归档和运行命令交给专题文档维护；
  - 不改代码、不改配置、不改调度、不改模型、训练、selector、registry、订单、仓位、latest/history/manifest 或运行态产物。
- 回滚方式
  - 还原 `README.md` 中本次 `生产对齐回放入口` 压缩段落与本治理记录即可；业务运行状态不需要回滚。

### README 当前正式模型版本长流水 docs-only 瘦身（2026-06-20，北京时间）

- 我们想做什么
  - 将 README 顶部 `当前正式模型版本入口` 中重复维护的 LGBM、RL、style_fit、held_action、market_env、sector_env 动态版本流水，压缩为模型版本总表、机器状态入口、selector 实验账本、RL 主线文档和正式红线。
- 为什么要做
  - `docs/architecture/MODEL_VERSION_REGISTRY.md` 已经是模型版本的人读总表，`PROJECT_CONTRACTS.md` 承接正式/影子/research 边界，`STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md` 承接 selector 实验与证伪路线。README 顶部继续复制这些细节会增加事实源分叉风险，让新 AI 把旧数字或单次 runtime 状态误读成正式 current。
- 做完如何判断有没有用
  - README 仍保留模型版本总表、代码常量、特征供给、selector/RL 机器状态、selector 账本、RL 主线和项目契约入口；
  - README 明确保留不得用旧聊天、旧 manifest、历史模型文件、research-only、shadow、formal_candidate、replay 或 fallback 判断正式版本的红线；
  - 不改代码、不改配置、不改训练、不改 selector registry、RL incumbent registry、latest/history/manifest、模型 artifact、订单、仓位或调度入口。
- 回滚方式
  - 还原 `README.md` 中本次 `当前正式模型版本入口` 压缩段落与本治理记录即可；业务运行状态不需要回滚。

### README 顶部主线入口补充 docs-only 瘦身（2026-06-20，北京时间）

- 我们想做什么
  - 将 README 顶部 `其他当前主线入口补充` 中重复维护的 RL 根因复核字段口径、UI 页面职责、赚钱诊断读法和只读页面边界，压缩为入口、权威文档指针和不得覆盖正式产物的红线。
- 为什么要做
  - 当前问题仍存在：README 顶部已经接近“二级业务说明书”，容易让新人或新 AI 先记住局部页面/诊断细节，而不是先按 `RL_MAINLINE_GUIDE`、`evaluation_entrypoints` 和 `PROJECT_CONTRACTS` 的分层契约判断事实来源。对交易系统来说，首页应帮助快速找到正确入口，不应重复维护动态业务设计。
- 做完如何判断有没有用
  - README 仍保留 `build_fix_jiaqiang_stage1_rootcause_review.py`、UI 正式页面集合、只读诊断边界和不得覆盖正式计划/账本/registry/latest/history/manifest 的红线；
  - RL 分层读法、reentry、market_env、Team Gate、signal_homogeneity、页面分组和赚钱诊断细节交给专题文档维护；
  - 不改代码、不改配置、不改调度、不改模型、训练、selector、registry、订单、仓位、latest/history/manifest 或运行态产物。
- 影响面结论
  - 数据源：无；纯 README/docs 治理。
  - 生产者：无新增生产者；本次只调整文档表达。
  - 消费者：新 AI / 人工读 README 的入口理解；不影响任何 Python import、CLI、UI route、scheduler 或 runtime consumer。
  - 回滚方式：还原 `README.md` 中本次顶部入口压缩段落与本治理记录即可；业务运行状态不需要回滚。
- 本轮验证结果
  - Docker/app：diff check passed。
  - Docker/app：README 当前 `893` 行。

### README 交易/训练动态字段流水 docs-only 瘦身（2026-06-20，北京时间）

- 我们想做什么
  - 将 README 中 TradingPolicy / PositionSizing / RebalanceScheduler、Team Gate 长窗、opportunistic held_add C2、RL 训练产物与分批执行器验收的字段级流水，压缩为入口、正式边界、验收看哪里和禁止误读。
- 为什么要做
  - 这些细节已经由 `docs/architecture/PROJECT_CONTRACTS.md`、`docs/howto/evaluation_entrypoints.md`、`docs/architecture/RL_TRAINING_GOVERNANCE.md`、`docs/howto/rl_training_workspace.md` 与 `docs/architecture/RL_MAINLINE_GUIDE.md` 承接。README 继续维护同一批动态字段会把入口文档变成补设计文档，增加事实源分叉和误接正式主链的风险。
- 做完如何判断有没有用
  - README 仍保留交易计划赚钱语义基线、Team Gate 长窗统一入口、RL 正式训练入口、训练产物 SSOT、分批执行器最小验收点；
  - README 明确保留不得把 shadow/research/diagnostics、Bayes/Kelly candidate、successor urgency、长窗 compare 或 held_add C2 直接读成正式订单/仓位/权重切换的红线；
  - 字段级原因码、历史兼容字段、训练细节、容器路由与候选白名单交给权威专题文档维护；
  - 不改代码、不改配置、不改调度、不改模型、训练、selector、registry、订单、仓位、latest/history/manifest 或运行态产物。
- 影响面结论
  - 数据源：无；纯 README/docs 治理。
  - 生产者：无新增生产者；本次只调整文档表达。
  - 消费者：新 AI / 人工读 README 的入口理解；不影响 Python import、CLI、UI route、scheduler 或 runtime consumer。
  - 回滚方式：还原 `README.md` 中本次交易/训练压缩段落与本治理记录即可；业务运行状态不需要回滚。
- 本轮验证结果
  - Docker/app：diff check passed。
  - Docker/app：README 当前 `843` 行。

### zservices/preflight：顶层 index shim 消费者防回流护栏（2026-06-20，北京时间）

- 我们想做什么
  - 在已完成 canonical 子域入口收口后，补一条只扫描生产 import surface 的单测护栏，禁止 `tools`、`zservices`、`zui` 重新直接导入 preflight 顶层 index shim；2026-06-21 已进一步删除这些零 runtime 消费者 shim，并由 retired 护栏禁止回流。
- 为什么要做
  - 新消费者继续接 shim 会让 `zservices/preflight` 顶层再次变成“万能桶”。防回流测试和 retired 护栏把“消费者应接 canonical 子域入口”变成可验证状态。
- 做完如何判断有没有用
  - shim 文件不得回流；
  - 生产/UI/工具代码若新增 `zservices.preflight.*_index_service` 或 `data_update_scheduler_preflight` 直接导入会失败；
  - canonical 行为测试继续通过。

- 影响面结论
  - 数据源：无；纯测试与治理记录。
  - 消费者：只影响开发期测试反馈，不改变 runtime 行为、正式 request、调度入口、latest/history/manifest 或模型产物。
  - 回滚方式：如确需恢复旧入口，只能恢复为纯 re-export，并重新复核消费者；同时还原本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：防回流护栏单测 `1 passed`。
  - Docker/app：preflight index canonical 目标回归通过。

### zservices/preflight：context_hub Mongo UI readout 消费者接线收口（2026-06-20，北京时间）

- 我们想做什么
  - 将 `zui/pages/system_overview_page.py` 的 context_hub Mongo 只读 readout 导入从顶层兼容 shim `zservices.preflight.context_hub_mongo_index_service` 改为 canonical 子域入口 `zservices.preflight.context_hub_mongo.index_service`。
- 为什么要做
  - UI 读板是当前只读消费者，应直接消费 canonical 入口，减少 `zservices/preflight` 顶层“万能桶”读法；旧 `context_hub_mongo_index_service.py` 已在确认 runtime 零消费者后删除。
- 做完如何判断有没有用
  - UI readout 仍读取同一组 `get_context_hub_mongo_collection / query_context_hub_mongo_index` 能力；
  - 单测 monkeypatch 指向 canonical 模块；
  - 顶层旧 shim 已删除并禁止回流；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无变化；Mongo 仍只是 metadata-only 可重建索引，文件仍是 SSOT。
  - 消费者：`zui/pages/system_overview_page.py` 的系统总览只读 readout、对应 UI 单测；不影响 scheduler、正式 request、latest/history/manifest 或模型产物。
  - 回滚方式：还原 `zui/pages/system_overview_page.py`、`tests/unit/zui/test_system_overview_periodic_workbench.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：context_hub canonical / UI readout 窄测 `7 passed, 16 deselected`。
  - Docker/app：系统总览 periodic workbench 目标回归 `19 passed`。

### zservices/preflight：context_hub Mongo 行为测试 canonical 收口（2026-06-20，北京时间）

- 我们想做什么
  - 将 `tests/unit/test_context_hub_mongo_index_service.py` 的行为函数导入从顶层兼容 shim 改为 canonical 子域入口 `zservices.preflight.context_hub_mongo.index_service`。
- 为什么要做
  - 生产和 UI 只读消费者已逐步直接消费 canonical；行为测试也应默认保护 canonical 实现，旧 `context_hub_mongo_index_service.py` 已删除，避免测试样例继续带新代码回流到 preflight 顶层 shim。
- 做完如何判断有没有用
  - metadata-only 文档构建、dry-run、upsert 行为仍由同一测试保护；
  - retired shim 护栏断言旧入口不得回流；
  - 不改 Mongo collection 行为、不复制正式 JSON 正文、不改文件 SSOT、latest/history/manifest 或正式消费者。

- 影响面结论
  - 数据源：无变化；测试内 fake manifest 与 fake collection 不变。
  - 消费者：只影响单测默认 import surface；生产、UI、scheduler、runtime consumer 均不变。
  - 回滚方式：还原 `tests/unit/test_context_hub_mongo_index_service.py` 的导入与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：context_hub Mongo canonical / preflight 防回流目标测试 `5 passed`。
  - Docker/app：target diff-check passed。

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

- 风险卡 3 的边界摘要
  - 当前结构：`tools/run_rl_manual_compat_training.py` 是手工正式训练兼容外壳，仍承担较多 report / progress / screening / paired diagnostic / registry gate 读板逻辑。
  - 治理收益：让 CLI 外壳更接近参数解析和编排，把 facts-only report helper 下沉到 `tools/rl_manual_compat_runtime_helpers.py`，减少后续误改训练主链、registry 或模型产物的概率。
  - 最小验证命令：`docker compose exec -T app sh -lc "cd /app && python -m ruff check tools/run_rl_manual_compat_training.py tools/run_rl_manual_compat_runtime_helpers.py tests/unit/test_run_rl_high_budget_training.py && python -m pytest -q -o addopts='' tests/unit/test_run_rl_high_budget_training.py"`。

### 风险 3：RL manual compat 报告指标 helper 下沉（2026-06-19，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `run_rl_manual_compat_training.py` 中 `_coerce_float`、`_extract_turnover_cost_ratio`、`_extract_profitability_after_fee`、`_build_legacy_release_gate_summary` 四个纯报告/指标 helper 下沉到 `rl_manual_compat_runtime_helpers.py`。
- 为什么要做
  - 对训练主链来说，这些 helper 只负责从已有 metrics / promotion_decision 中取数和组装兼容摘要，不负责 schedule、训练执行、registry 写入、模型产物或 latest/history/manifest。下沉后 CLI 文件少承载报表细节，降低误把报告字段维护改成训练语义变更的风险。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training` 兼容入口仍可 import 这些 helper；
  - 单测确认旧入口函数真实来自 runtime helper；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；仍只读取当前传入的 `evalm` / `promotion_decision` dict。
  - 消费者：`run_rl_manual_compat_training.py` 的 trader report、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、schedule 生成、screening 选择、paired same-pool diagnostic、registry gate、registry 写入、manifest、模型 artifact、latest/history 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `44 passed`。

### 风险 3：RL manual compat 月度收益 readout helper 下沉（2026-06-19，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `run_rl_manual_compat_training.py::_load_monthly_return_summary_for_trader` 下沉到 `rl_manual_compat_runtime_helpers.py`。
- 为什么要做
  - 该 helper 只读取 `runtime_data/trading_plan_offline_eval_history`，为训练报告补充 20 日窗口月度收益摘要；它不参与训练 schedule、reward、observation、registry 写入、模型产物或 latest/history/manifest。下沉后 CLI 文件少承载 readout 读取细节。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training` 兼容入口仍可 import `_load_monthly_return_summary_for_trader`；
  - 单测确认旧入口真实指向 runtime helper；
  - 原有“同 window_end 选最新 generated_at/source_file”的口径不变；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：只读 `runtime_data/trading_plan_offline_eval_history/*.json`；测试可传入临时 `history_dir`。
  - 消费者：`run_rl_manual_compat_training.py` 的 trader report、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练执行、screening、paired diagnostic、registry gate、registry 写入、manifest、模型 artifact、latest/history 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `44 passed`。

### 风险 3：RL manual compat 子批次进度与 stdout 解析 helper 下沉（2026-06-19，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `run_rl_manual_compat_training.py` 中 `_estimate_high_budget_eta_from_child_task`、`_build_high_budget_child_progress_update`、`_parse_batch_stdout`、`_extract_child_batch_payload` 四个子批次进度/输出解析 helper 下沉到 `rl_manual_compat_runtime_helpers.py`。
- 为什么要做
  - 这批 helper 只负责从 child task / stdout 中读进度、ETA 和 batch result path，属于长跑运行时读板，不负责 schedule 生成、训练执行、reward、observation、registry 写入、模型产物或 latest/history/manifest。下沉后 CLI 文件少承载子进程解析细节，旧 high-budget 兼容入口仍保留同名函数。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training` 兼容入口仍可 import 这些 helper；
  - 单测确认旧入口真实指向 runtime helper；
  - 混合 stdout 中提取 batch result 的既有口径不变；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：只读 child task dict、子进程 stdout 文本和 stdout 中声明的 batch result JSON 路径；不新增运行态数据源。
  - 消费者：`run_rl_manual_compat_training.py` 的 sequential pass 进度更新、batch stdout 解析、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练 schedule 生成、screening、paired diagnostic、registry gate、registry 写入、manifest、模型 artifact、latest/history 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：目标窄测 `6 passed, 39 deselected`。

### 风险 3：RL manual compat 报告/profile 壳 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `_build_acceptance_summary`、`_build_training_vs_live_metric_summary`、`_build_high_budget_profile_from_args`、`_build_high_budget_report_profile_from_args` 下沉到 `rl_manual_compat_runtime_helpers.py`。
- 为什么要做
  - 这批 helper 只负责把已有 trader report、registry snapshot、plan input consistency 与 CLI args 组装成报告/profile 快照；它们不生成训练 schedule、不执行训练、不改变 reward/observation/action，不写 registry、manifest、latest/history 或模型产物。下沉后 CLI 文件少承载报告读板细节，继续向 thin wrapper 收口。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training` 兼容入口仍可 import 这些 helper；
  - 单测确认旧入口真实指向 runtime helper；
  - acceptance summary、training-vs-live summary、profile 字段口径不变；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；仍只读取当前传入的 trader report、registry_after、plan_input_consistency 与 argparse namespace。
  - 消费者：`run_rl_manual_compat_training.py` 的 high-budget report、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数含义、训练 schedule 生成、screening、paired diagnostic、registry gate、registry 写入、manifest、模型 artifact、latest/history 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：report/profile helper 窄测 `2 passed, 44 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `46 passed`。

### 风险 3：RL manual compat CLI trader 解析壳 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `_split_csv` 与 trader 默认化逻辑下沉到 `rl_manual_compat_runtime_helpers.py`；`run_rl_manual_compat_training.py::_normalize_traders` 保留为薄兼容 wrapper。
- 为什么要做
  - 这批 helper 只解析 CLI 的 `--trader-types` 字符串、去重并在空输入时回到当前正式四 trader 默认值。它不生成训练 schedule、不执行训练、不改变 reward/observation/action，不写 registry、manifest、latest/history 或模型产物。下沉后 CLI 文件少承载通用输入壳层，旧 high-budget 兼容导入面仍稳定。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._split_csv / _normalize_traders` 仍可调用；
  - 单测确认 `_split_csv` 真实指向 runtime helper；
  - `" stable,trend,stable,, explorer "` 仍解析为 `["stable", "trend", "explorer"]`，空输入仍默认 `stable / trend / opportunistic / explorer`；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；只读取 CLI 字符串。
  - 消费者：`run_rl_manual_compat_training.py` 的 `args.trader_types` 解析、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数名、训练 schedule 生成、screening、paired diagnostic、registry gate、registry 写入、manifest、模型 artifact、latest/history 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `47 passed`。

### 风险 3：RL manual compat 默认 trader 归一化壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把正式四 trader 默认值 `_DEFAULT_TRADERS` 与默认化函数 `_normalize_default_traders` 收口到 `rl_manual_compat_runtime_helpers.py`；`run_rl_manual_compat_training.py` 只保留旧名别名。
- 为什么要做
  - 这段逻辑只服务 `--trader-types` 的空值默认和去重解析，不生成训练 schedule、不执行训练、不改变 reward/observation/action，不写 registry、manifest、latest/history 或模型产物。收口后 CLI 文件少一层兼容 wrapper，旧 high-budget 入口仍能按原名导入。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._normalize_traders` 仍可调用；
  - 单测确认 `_normalize_traders` 真实指向 runtime helper；
  - 空输入仍默认 `stable / trend / opportunistic / explorer`，重复 trader 仍去重；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；只读取 CLI 字符串。
  - 消费者：`run_rl_manual_compat_training.py` 的 `args.trader_types` 解析、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数名、训练 schedule 生成、screening、paired diagnostic、registry gate、registry 写入、manifest、模型 artifact、latest/history 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：CLI trader parsing 窄测 `1 passed, 47 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `48 passed`。

### 风险 3：RL manual compat 初始 summary 壳 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `_build_initial_screening_summary` 与 `_build_initial_paired_same_pool_diagnostic_summary` 下沉到 `rl_manual_compat_runtime_helpers.py`；`run_rl_manual_compat_training.py` 保留旧名兼容别名。
- 为什么要做
  - 这两个 helper 只负责在报告里初始化 screening 与 same-pool paired diagnostic 的状态字典，字段包括 `status / command / generated_schedule_path / selected_traders / summary_line` 等。它们不决定是否执行训练、不生成最终训练命令、不读取或写入 registry、manifest、latest/history 或模型产物。下沉后 CLI 文件少维护一段报告初始状态壳层。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_initial_screening_summary / _build_initial_paired_same_pool_diagnostic_summary` 仍可调用；
  - 单测确认旧入口真实指向 runtime helper；
  - screening enabled 时初始 `status=pending`、`missing_traders` 保持为请求 trader；same-pool dry-run 时初始 `status=dry_run_planned` 且仍标注 `same_pool_result_is_diagnostic_only=True`；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参和 CLI dry-run/requested 状态。
  - 消费者：`run_rl_manual_compat_training.py` 的 high-budget report 初始状态、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数名、训练 schedule 生成、screening 执行、paired diagnostic 执行、registry gate、registry 写入、manifest、模型 artifact、latest/history 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `48 passed`。

### 风险 3：RL manual compat paired same-pool 诊断报告 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `_summarize_paired_same_pool_diagnostic_batch` 与 `_build_paired_same_pool_diagnostic_run_update` 下沉到 `rl_manual_compat_runtime_helpers.py`；`run_rl_manual_compat_training.py` 只保留旧入口兼容 wrapper。
- 为什么要做
  - 这两个 helper 只负责把 paired same-pool 诊断子批次整理成报告字段，包括 `completed_traders / missing_traders / by_trader / inner_batch / execution`。它们不生成 schedule、不启动 subprocess、不写 registry、不改 manifest/latest/history，不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._summarize_paired_same_pool_diagnostic_batch / _build_paired_same_pool_diagnostic_run_update` 仍可调用；
  - 旧 `mod._load_manifest_metadata` monkeypatch 路径仍能影响报告输出；
  - success/completed、failed returncode、blocked inner batch 三类诊断结果保持原口径；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；只读取 diagnostic batch 对象与 manifest metadata。
  - 消费者：`run_rl_manual_compat_training.py` 的 paired same-pool diagnostic report 组装、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练 schedule 生成、screening、paired diagnostic subprocess、registry gate、registry 写入、manifest、模型 artifact、latest/history、reward/observation/action/training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：paired same-pool diagnostic 窄测 `3 passed, 58 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `61 passed`。
  - Docker/app：diff check passed。

#### 2026-06-20 paired same-pool wrapper 临时 patch 生命周期收口

- 本轮复核发现：`_summarize_paired_same_pool_diagnostic_batch` 与 `_build_paired_same_pool_diagnostic_run_update` 的兼容 wrapper 会把 runtime helper 的 `_load_manifest_metadata` 临时指向旧 CLI 模块 patch 路径，但 wrapper 自身没有恢复，测试需要手动清理。
- 本轮处理：新增 `_call_runtime_with_manual_manifest_loader`，把临时依赖注入限制在单次 runtime helper 调用内，并用 `finally` 恢复原 runtime loader；测试补充断言 wrapper 调用后 runtime loader 已恢复。
- 影响面结论：
  - 数据源：无新增数据源；仍只读 diagnostic batch 对象与 manifest metadata。
  - 消费者：paired same-pool diagnostic report 组装、旧 `run_rl_high_budget_training.py` 兼容导入面、目标单测。
  - 确认不受影响：CLI 参数、训练 schedule 生成、screening、paired diagnostic subprocess、registry gate、registry 写入、manifest、模型 artifact、latest/history、reward/observation/action/training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果：
  - Docker/app：ruff passed。
  - Docker/app：paired same-pool diagnostic 窄测 `3 passed, 60 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `63 passed`。

### 风险 3：RL manual compat trader report 只读组装 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `_build_trader_report` 的真实实现下沉到 `rl_manual_compat_runtime_helpers.py`；`run_rl_manual_compat_training.py` 保留旧入口兼容 wrapper。
- 为什么要做
  - 该 helper 只把 batch result、manifest metadata、registry before/after snapshot、bootstrap snapshot、monthly return summary 与 evaluation P1 facts 组装成 trader report。它不生成 schedule、不执行训练、不写 registry、不改 manifest/latest/history，不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_trader_report` 仍可调用；
  - 旧 `mod._load_monthly_return_summary_for_trader`、`mod.build_rl_evaluation_p1_facts` monkeypatch 路径仍能影响 report 输出；
  - legacy release gate 字段继续只进入 `legacy_release_gate`，不回流到顶层；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；只读当前 batch result、manifest metadata、registry snapshot 与月度收益 readout。
  - 消费者：`run_rl_manual_compat_training.py` 的 trader report 组装、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练 schedule 生成、screening、paired diagnostic subprocess、registry gate、registry 写入、manifest、模型 artifact、latest/history、reward/observation/action/training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：trader report 窄测 `1 passed, 60 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `61 passed`。
  - Docker/app：diff check passed。

### 风险 3：RL manual compat pass trader reports 只读聚合 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `_build_pass_trader_reports` 的真实实现下沉到 `rl_manual_compat_runtime_helpers.py`；`run_rl_manual_compat_training.py` 保留旧入口兼容 wrapper。
- 为什么要做
  - 该 helper 只从 batch result 或 child execution stdout 中抽取每个 trader 的 result node，并组装 `trader_reports / inner_batches` 供 pass report 使用。它不生成 schedule、不启动 subprocess、不写 registry、不改 manifest/latest/history，不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_pass_trader_reports` 仍可调用；
  - 旧 `mod._extract_child_batch_payload` monkeypatch 路径仍能影响 execution 分支；
  - batch_obj 分支的 `inner_batches` 字段和 execution 分支的 `trader / inner_batch_id / returncode / wall_seconds / command` 字段保持原口径；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；只读当前内存 batch object、child execution node 和已解析 child batch payload。
  - 消费者：`run_rl_manual_compat_training.py` 的 pass report、final report、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、训练 schedule 生成、screening、paired diagnostic subprocess、registry gate、registry 写入、manifest、模型 artifact、latest/history、reward/observation/action/training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：pass trader reports / child batch payload 泄漏回归窄测 `2 passed, 60 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `62 passed`。
  - Docker/app：diff check passed。

### 风险 3：RL manual compat inner training command 组装 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `_build_high_budget_inner_training_command` 的真实实现下沉到 `rl_manual_compat_runtime_helpers.py`；`run_rl_manual_compat_training.py` 保留旧入口兼容 wrapper。
- 为什么要做
  - 该 helper 只根据已生成 schedule、trader 列表、seed 与 CLI 参数组装子训练命令，并决定 reward candidate 是否走 regression mode。它不启动 subprocess、不生成模型、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_high_budget_inner_training_command` 仍可调用；
  - 旧 `run_rl_manual_compat_training._selected_reward_candidate_traders_requiring_regression` monkeypatch 路径仍能影响 wrapper；
  - runtime helper 的依赖引用在 wrapper 调用后恢复，避免污染后续测试；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；只读内存中的 derived schedule 与 CLI args。
  - 消费者：`run_rl_manual_compat_training.py` 的 high-budget 子训练命令组装、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、schedule 写盘、screening 执行、paired diagnostic subprocess、registry gate、registry 写入、manifest、模型 artifact、latest/history、reward/observation/action/training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：inner command 窄测 `3 passed, 60 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `63 passed`。
  - Docker/app：diff check passed。

### 风险 3：RL manual compat progress wrapper 临时 patch 生命周期收口（2026-06-20，北京时间）

- 我们想做什么
  - 收口 `_publish_high_budget_progress_update` 与 `_finalize_stale_high_budget_progress` 兼容 wrapper 对 runtime helper 中 active-task 函数的临时 patch 生命周期。
- 为什么要做
  - 这两个 wrapper 只为了让旧 `run_rl_high_budget_training.py` 兼容导入面继续支持 monkeypatch `remove_active_training_task / upsert_active_training_task`。当前 wrapper 会修改 runtime helper 全局函数但不恢复，后续调用可能继承上一次测试或兼容层 patch。治理后临时注入只存在于单次 runtime helper 调用内。
- 做完如何判断有没有用
  - 旧兼容 patch 路径仍可影响 progress / active task 写入；
  - wrapper 调用后 runtime helper 的 `remove_active_training_task / upsert_active_training_task` 恢复原引用；
  - Docker/app 目标 ruff、progress 窄测与完整 high-budget 目标单测通过。

- 影响面结论
  - 数据源：无新增数据源；仍只读内存 progress state，并写原有 `runtime_data/tmp/rl_high_budget_training_progress_last.json` 与 active task 状态。
  - 消费者：`run_rl_manual_compat_training.py` 的 progress / termination 更新、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、schedule 写盘、screening subprocess、paired diagnostic subprocess、registry gate、registry 写入、manifest、模型 artifact、latest/history、reward/observation/action/training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：progress 窄测 `3 passed, 60 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `63 passed`。

### 风险 3：RL manual compat screening candidate 选择 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `_rank_screening_candidate_report` 与 `_select_screening_candidates_from_batch` 的真实实现下沉到 `rl_manual_compat_runtime_helpers.py`；`run_rl_manual_compat_training.py` 保留旧入口兼容 alias。
- 为什么要做
  - 这两个 helper 只从已完成的 screening batch payload 中按 fee-first 口径选择每个 trader 的最佳 repeat candidate，并生成 `selected_reports / by_trader / missing_traders` 报告字段。它们不生成 schedule、不启动 subprocess、不写 registry、不改 manifest/latest/history，不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._select_screening_candidates_from_batch` 仍可调用；
  - 旧 `run_rl_manual_compat_training._select_screening_candidates_from_batch` 指向 runtime helper；
  - fee-first 排序仍优先 `profitability_after_fee`，再看 `profitability_mean / compare_score / max_drawdown`；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；只读内存中的 screening batch object。
  - 消费者：`run_rl_manual_compat_training.py` 的 screening stage 结果选择、continue overrides 生成前置输入、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、schedule 写盘、screening subprocess、paired diagnostic subprocess、registry gate、registry 写入、manifest、模型 artifact、latest/history、reward/observation/action/training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：screening candidate 选择窄测 `1 passed, 62 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `63 passed`。

### 风险 3：RL manual compat screening completion summary 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `run_rl_manual_compat_training.py` 中 screening selection 写回 `screening_summary` 的字段组装下沉到 `rl_manual_compat_runtime_helpers.py::_build_screening_completion_summary_update`；主脚本只保留一次 `summary.update(...)` 调用。
- 为什么要做
  - 这段逻辑只把已完成的 screening 选择结果转换为 `status / selected_traders / missing_traders / by_trader / selected_count` 报告字段。它不生成 schedule、不启动 subprocess、不写文件、不读写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_screening_completion_summary_update` 仍可调用；
  - 目标测试确认字段 payload 完全保持；
  - Docker/app 目标 ruff、窄测与完整 high-budget 单测文件通过。

- 影响面结论
  - 数据源：无新增数据源；只读内存中的 screening selection。
  - 消费者：`run_rl_manual_compat_training.py` 的 screening stage summary、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、schedule 写盘、screening subprocess、paired diagnostic subprocess、registry gate、registry 写入、manifest、模型 artifact、latest/history、reward/observation/action/training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：screening completion summary 窄测 `1 passed, 72 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `73 passed`。

### 风险 3：RL manual compat paired diagnostic availability 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 paired same-pool diagnostic 开跑前的可用 trader / run_id 盘点下沉到 `rl_manual_compat_runtime_helpers.py::_build_paired_same_pool_diagnostic_availability`；主脚本只消费内部映射并更新原有 summary 字段。
- 为什么要做
  - 这段逻辑只从已完成的正式 trader report 中找出可作为 same-pool 对照基线的 `run_id`，并生成 `available_traders / missing_traders` 两个原有报告字段。它不生成 diagnostic schedule、不启动 subprocess、不写文件、不读写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_paired_same_pool_diagnostic_availability` 仍可调用；
  - 目标测试确认内部 `available_compare_run_ids / diagnostic_traders` 与写回 summary 的字段保持预期；
  - Docker/app 目标 ruff、窄测与完整 high-budget 单测文件通过。

- 影响面结论
  - 数据源：无新增数据源；只读内存中的 trader reports。
  - 消费者：`run_rl_manual_compat_training.py` 的 paired same-pool diagnostic 前置盘点、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、schedule 写盘、screening subprocess、paired diagnostic subprocess、registry gate、registry 写入、manifest、模型 artifact、latest/history、reward/observation/action/training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：paired diagnostic availability + screening completion 窄测 `2 passed, 72 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `74 passed`。

### 风险 3：RL manual compat continue-source preflight payload 壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `continue_source_preflight` 报告字段的重复组装收口到 `rl_manual_compat_runtime_helpers.py::_build_continue_source_preflight_payload`；start receipt、success report 与主脚本 preflight block 共用同一口径。
- 为什么要做
  - 这段逻辑只把 `require_continue_source / observation_schema_version / blocked_continue_traders / continue_source_snapshot` 格式化为报告 payload。它不读取或写入 registry、不改 manifest/latest/history、不生成 schedule、不启动 screening 或训练 subprocess，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_continue_source_preflight_payload` 可调用，并真实指向 runtime helper；
  - start receipt 与 success report 的 `continue_source_preflight` 字段保持原口径；
  - 主脚本 `continue_source_not_ready` block 不再手写嵌套 dict，减少报告字段漂移风险。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 continue-source 状态。
  - 消费者：`run_rl_manual_compat_training.py` 的 start receipt、success report、continue-source preflight block，旧 `run_rl_high_budget_training.py` 兼容导入面，`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、schedule 写盘、screening subprocess、paired diagnostic subprocess、正式训练 subprocess、registry gate、registry 写入、manifest、模型 artifact、latest/history、reward/observation/action/training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `82 passed`。

### 风险 3：RL manual compat pass progress detail 壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 pass 开始与 pass 完成时的 `last_event_detail` 字段组装下沉到 `rl_manual_compat_runtime_helpers.py::_build_high_budget_pass_started_event_detail / _build_high_budget_pass_completed_event_detail`。
- 为什么要做
  - 这两段逻辑只把 `pass_index / pass_seed / generated_schedule_path / continue_override_traders / non_continue_traders / pass_wall_seconds` 等已知事实转换为 progress payload。它不生成 schedule、不启动 subprocess、不改变 continue override 来源、不读写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_high_budget_pass_started_event_detail / _build_high_budget_pass_completed_event_detail` 可调用，并真实指向 runtime helper；
  - 目标测试确认 progress detail 字段和值保持原口径；
  - 主脚本 progress 更新处不再手写两段嵌套 dict，后续只维护一个 report/progress 口径。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 pass 状态和已生成 pass report。
  - 消费者：`run_rl_manual_compat_training.py` 的 progress update、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、schedule 写盘、screening subprocess、paired diagnostic subprocess、正式训练 subprocess、registry gate、registry 写入、manifest、模型 artifact、latest/history、reward/observation/action/training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `83 passed`。

### 风险 3：RL manual compat preflight-passed progress detail 壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 preflight 通过后 progress update 的 `last_event_detail` 字段组装下沉到 `rl_manual_compat_runtime_helpers.py::_build_high_budget_preflight_passed_event_detail`。
- 为什么要做
  - 这段逻辑只把已生成的 schedule 路径和 `total_units` 写入进度 payload。它不改变 preflight 判定、不生成新的 schedule、不启动 subprocess、不读写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_high_budget_preflight_passed_event_detail` 可调用，并真实指向 runtime helper；
  - 目标测试确认 `generated_schedule_path / total_units` 字段保持原口径；
  - 主脚本 progress update 继续减少内联报告字段组装。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 generated schedule path 与 total units。
  - 消费者：`run_rl_manual_compat_training.py` 的 preflight-passed progress update、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、preflight 结果、schedule 写盘、screening subprocess、paired diagnostic subprocess、正式训练 subprocess、registry gate、registry 写入、manifest、模型 artifact、latest/history、reward/observation/action/training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `83 passed`。

### 风险 3：RL manual compat batch-finished progress detail 壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把成功结束时 progress update 的 `last_event_detail.acceptance_summary` 字段组装下沉到 `rl_manual_compat_runtime_helpers.py::_build_high_budget_batch_finished_event_detail`。
- 为什么要做
  - 这段逻辑只把已生成 report 中的 `acceptance_summary` 原样复制到 progress payload。它不改变 success report、不改 finish receipt、不启动 subprocess、不读写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_high_budget_batch_finished_event_detail` 可调用，并真实指向 runtime helper；
  - 目标测试确认 `acceptance_summary` 字段保持原口径；
  - 主脚本成功路径继续减少内联 progress payload 组装。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 success report。
  - 消费者：`run_rl_manual_compat_training.py` 的 success progress update、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、success report、finish receipt、terminal summary、schedule 写盘、screening subprocess、paired diagnostic subprocess、正式训练 subprocess、registry gate、registry 写入、manifest、模型 artifact、latest/history、reward/observation/action/training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `83 passed`。

### 风险 3：RL manual compat termination/runtime exception progress detail 壳收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把终止和 runtime exception 时 progress update 的 `last_event_detail` 字段组装下沉到 `rl_manual_compat_runtime_helpers.py::_build_high_budget_termination_event_detail / _build_high_budget_runtime_exception_event_detail`。
- 为什么要做
  - 这两段逻辑只把异常对象或终止消息格式化为 progress payload。它不改变 `_terminate_active_proc`、异常捕获、receipt 写入、terminal summary、不读写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_high_budget_termination_event_detail / _build_high_budget_runtime_exception_event_detail` 可调用，并真实指向 runtime helper；
  - 目标测试确认 `message / error_type / error_message` 字段保持原口径；
  - 主脚本异常路径继续减少内联 progress payload 组装。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的异常对象或终止消息。
  - 消费者：`run_rl_manual_compat_training.py` 的 termination/runtime-exception progress update、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、异常捕获、进程终止、receipt、terminal summary、schedule 写盘、screening subprocess、paired diagnostic subprocess、正式训练 subprocess、registry gate、registry 写入、manifest、模型 artifact、latest/history、reward/observation/action/training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `83 passed`。

### 风险 3：RL manual compat pass schedule 写入壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `_build_high_budget_pass_schedule` 的真实实现下沉到 `rl_manual_compat_runtime_helpers.py`；`run_rl_manual_compat_training.py` 只保留旧同名入口 alias。
- 为什么要做
  - 该 helper 只根据已解析 CLI 参数、base schedule、pass_index 与 continue overrides 生成下一 pass 的临时 schedule，并写入 `runtime_data/tmp/rl_high_budget_training/generated_schedules/*__passN.json`。它不启动 subprocess、不执行训练、不写 registry、不改 manifest/latest/history，不改变 reward、observation、action 或训练参数本身。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_high_budget_pass_schedule` 仍可调用；
  - 旧入口真实指向 `rl_manual_compat_runtime_helpers.py`；
  - pass schedule 路径、pass seed、continue override 字段与 JSON 写入口径保持不变；
  - Docker/app 目标 ruff 与 high-budget 单测通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 base schedule、trader 列表、CLI args 和 continue overrides。
  - 消费者：`run_rl_manual_compat_training.py` 的 sequential pass schedule 生成、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、screening subprocess、paired diagnostic subprocess、正式训练 subprocess、registry gate、registry 写入、manifest、模型 artifact、latest/history、reward/observation/action/training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：pass schedule 窄测 `1 passed, 74 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `75 passed`。
  - Docker/app：diff check passed。

### 风险 3：RL manual compat CLI parser 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `_build_parser` 从 `run_rl_manual_compat_training.py` 下沉到已有 `rl_manual_compat_runtime_helpers.py`；主脚本仍保留旧同名入口 alias。
- 为什么要做
  - 该 helper 只定义 CLI 参数、默认值与开关关系。它不解析 runtime 数据、不生成 schedule、不启动 subprocess、不写 run receipt、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_parser` 仍可调用；
  - 旧入口真实指向 `rl_manual_compat_runtime_helpers.py`；
  - trader 默认值、训练预算默认值、shadow/incumbent 反向开关、screening 参数、paired same-pool diagnostic 与 dry-run 解析保持不变；
  - Docker/app 目标 ruff 与 high-budget 单测通过。

- 影响面结论
  - 数据源：无新增数据源；只构造 CLI parser。
  - 消费者：`run_rl_manual_compat_training.py::main`、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数名和默认值、schedule 生成、screening、same-pool diagnostic 子进程、训练 subprocess、run receipt、progress 写盘、registry 写入、manifest/latest/history、reward、observation、action 和 training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：CLI parser 窄测 `1 passed, 75 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `76 passed`。
  - Docker/app：diff check passed。

### 风险 3：RL manual compat screening schedule 写入壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 screening 阶段临时 schedule 的生成与写盘下沉到 `rl_manual_compat_runtime_helpers.py::_build_high_budget_screening_schedule`；主脚本只保留调用与后续 subprocess 编排。
- 为什么要做
  - 这段逻辑只根据已解析 CLI 参数、base schedule 和 trader 列表生成 `runtime_data/tmp/rl_high_budget_training/generated_schedules/*__screening.json`。它不启动 subprocess、不执行训练、不写 run receipt、不写 registry、不改 manifest/latest/history，不改变 reward、observation、action 或 training params 的正式定义。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_high_budget_screening_schedule` 可调用；
  - 旧入口真实指向 `rl_manual_compat_runtime_helpers.py`；
  - screening schedule 路径、训练预算字段、pass seed、pass_seed_stride=0 与 JSON 写入口径保持不变；
  - Docker/app 目标 ruff 与 high-budget 单测通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 base schedule、trader 列表与 CLI args。
  - 消费者：`run_rl_manual_compat_training.py` 的 screening stage schedule 生成、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、screening subprocess 调用时机、same-pool diagnostic、正式训练 subprocess、run receipt、progress 写盘、registry 写入、manifest/latest/history、reward、observation、action 和 training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：screening schedule 窄测 `2 passed, 75 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `77 passed`。
  - Docker/app：diff check passed。

### 风险 3：RL manual compat schedule subprocess 返回壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 screening / paired same-pool diagnostic 两个 schedule 子进程执行后的 stdout batch 解析与标准返回 payload 组装，下沉到 `rl_manual_compat_runtime_helpers.py::_run_schedule_command_once`；主脚本保留命令构造和原 `subprocess.run` 注入。
- 为什么要做
  - 这段逻辑只把子进程的 `returncode/stdout/stderr` 与 `_extract_child_batch_payload` 结果组装成原有 dict。它不改变 CLI 参数、不改变子训练命令、不改变子进程启动时机、不写 run receipt、不写 registry、不改 manifest/latest/history，不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._run_schedule_command_once` 可调用；
  - 旧入口真实指向 `rl_manual_compat_runtime_helpers.py`；
  - 假 runner / fake extractor 单测确认 command、capture_output、text、stdout/stderr、batch path 返回契约保持；
  - Docker/app 目标 ruff 与 high-budget 单测通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 command 和子进程 stdout。
  - 消费者：`_run_screening_schedule_once`、`_run_paired_same_pool_diagnostic_once`、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、screening schedule 写盘、paired diagnostic schedule 写盘、正式训练 subprocess command、run receipt、progress 写盘、registry 写入、manifest/latest/history、reward、observation、action 和 training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：schedule subprocess 返回壳窄测 `1 passed, 77 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `78 passed`。
  - Docker/app：diff check passed。

### 风险 3：RL manual compat screening run summary 三字段壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 screening 子进程返回结果写入 `screening_summary` 的三字段 payload 组装下沉到 `rl_manual_compat_runtime_helpers.py::_build_screening_run_summary_update`；主脚本只保留一次 `screening_summary.update(...)`。
- 为什么要做
  - 这段逻辑只把已完成的 `screening_run` 转成 `command / inner_batch_result_path / inner_batch_id`。它不构造 command、不启动 subprocess、不判定 screening 失败或成功、不生成 continue overrides、不写 run receipt、不写 registry、不改 manifest/latest/history，不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_screening_run_summary_update` 可调用；
  - 旧入口真实指向 `rl_manual_compat_runtime_helpers.py`；
  - 单测确认有 batch 与缺 batch 时三字段输出保持稳定；
  - Docker/app 目标 ruff 与 high-budget 单测通过。

- 影响面结论
  - 数据源：无新增数据源；只读取内存中的 `screening_run` dict。
  - 消费者：`_run_high_budget_screening_stage` 的 screening summary、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、screening schedule 写盘、screening subprocess、screening failure report、screening candidate 选择、continue overrides、run receipt、progress 写盘、registry 写入、manifest/latest/history、reward、observation、action 和 training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：screening run summary 三字段壳窄测 `1 passed, 78 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `79 passed`。
  - Docker/app：diff check passed。

### 风险 3：RL manual compat schedule once wrapper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `_run_screening_schedule_once` 与 `_run_paired_same_pool_diagnostic_once` 从 `tools/run_rl_manual_compat_training.py` 下沉到 `tools/rl_manual_compat_runtime_helpers.py`；主脚本保留旧同名别名。
- 为什么要做
  - 这两个 helper 只把已存在的 schedule command builder 和 `_run_schedule_command_once` 串起来，负责一次 screening / paired same-pool diagnostic 子进程 wrapper。它们不改变命令参数含义、不改变子训练调度语义、不写 run receipt、不写 registry、不改 manifest/latest/history，不改变 reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._run_screening_schedule_once` 与 `_run_paired_same_pool_diagnostic_once` 可调用；
  - 单测确认旧入口真实指向 runtime helper；
  - fake runner 单测确认 screening / paired diagnostic 命令、stdout batch payload 和 result path 返回契约保持；
  - Docker/app 目标 ruff 与 high-budget 单测通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 schedule path、trader 列表、seed、schema、诊断 run id 映射和子进程 stdout。
  - 消费者：`_run_high_budget_screening_stage`、paired same-pool diagnostic 阶段、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、screening schedule 写盘、paired diagnostic schedule 写盘、正式训练 subprocess command 语义、run receipt、progress 写盘、registry 写入、manifest/latest/history、reward、observation、action 和 training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：schedule once wrapper 窄测 `3 passed, 78 deselected`。
  - Docker/app：`tests/unit/test_run_rl_high_budget_training.py` 为 `81 passed`。

### `generate.py` artifact runtime context / metadata 拆包壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续治理交易计划生成核心链路，把 `_generate.py` 中 plan artifact context、三类 metadata loader 结果拆包、正式/ governed 输出路径拆包这段壳逻辑，下沉到 `trading_plan_generation_shared.py::build_plan_artifact_runtime_context`。
- 为什么要做
  - 这段逻辑只组装 `generated_at / trader_type_label / market_env_metadata / stock_selection_metadata / rl_runtime_metadata / canonical_path / governed_path / formal_baseline_path / formal_default_entry_path`。它不生成订单、不计算仓位、不读取或修改 `risk_hard_limits`、不改变 governance cap、不进入 Team Signals 或 Position Sizing 正常路径，也不改变正式计划写盘选择。
- 做完如何判断有没有用
  - 旧 `gen._build_plan_artifact_runtime_context` 可调用并指向 shared helper；
  - 单测确认生成时间、trader label、正式/ governed 路径和三类 metadata 字段保持；
  - Docker/app 目标 ruff 与交易生成 plan_inputs 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参和既有 metadata loader 返回值。
  - 消费者：`generate_trading_plan_for_date` 的正式 plan artifact 组装、旧 `_generate.py` 下划线 import surface、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py`。
  - 确认不受影响：正式订单、资金、仓位、`risk_hard_limits`、governance cap、Team Signals 正常路径、Position Sizing 正常路径、governed 输出选择、正式计划写盘、模型产物、latest/history/manifest 和调度入口均不变。
  - 回滚方式：还原 `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py`、`zservices/trading/trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：artifact runtime context 窄测 `1 passed, 57 deselected`。
  - Docker/app：交易生成 plan_inputs 目标回归 `58 passed`。
  - Docker/app：diff check passed，仅 CRLF/LF warning。

### `generate.py` final artifact 写盘顺序壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续治理交易计划生成核心链路，把 `_generate.py` 末尾的 governed 对照计划、official final/default/baseline、held_add experiment 三类 artifact 写盘调用顺序，下沉到 `trading_plan_generation_shared.py::write_generated_plan_artifacts`。
- 为什么要做
  - 这段逻辑只保留原写盘顺序：先写 governed 对照，再写 official 输出，最后写 held_add experiment。它不生成订单、不计算仓位、不改变 `prefer_governed_output` 选择、不改变 `risk_hard_limits`、不改变 governance cap、不进入 Team Signals 或 Position Sizing 正常路径。
- 做完如何判断有没有用
  - 旧 `gen._write_generated_plan_artifacts` 可调用并指向 shared helper；
  - 单测确认 governed、baseline、canonical final/default 与 held_add experiment 的写盘目标和 payload 保持；
  - Docker/app 目标 ruff 与交易生成 plan_inputs 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取已构造好的 full plan / governed plan / held_add experiment plan 与路径。
  - 消费者：`generate_trading_plan_for_date` 的最终 artifact 写盘、旧 `_generate.py` 下划线 import surface、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py`。
  - 确认不受影响：正式订单、资金、仓位、`risk_hard_limits`、governance cap、Team Signals 正常路径、Position Sizing 正常路径、governed 输出选择、模型产物、latest/history/manifest 和调度入口均不变。
  - 回滚方式：还原 `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py`、`zservices/trading/trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：final artifact 写盘顺序壳窄测 `1 passed, 58 deselected`。
  - Docker/app：交易生成 plan_inputs 目标回归 `59 passed`。
  - Docker/app：diff check passed，仅 CRLF/LF warning。

- 风险卡 2 的边界摘要
  - 当前结构：`tools/run_stock_selector_quality_repair.py` 承担 selector paired-control、adopt readiness、factor matrix、正式读板同步等职责。
  - 治理收益：减少 selector 修题脚本误读和误改，让后续实验稳定回答“哪个 trader 的选股题目真的更赚钱”。
  - 最小验证命令：`docker compose exec -T scheduler_iofast sh -lc "cd /app && python -m ruff check tools/run_stock_selector_quality_repair.py tests/unit/tools/test_run_stock_selector_quality_repair.py && python -m pytest -q -o addopts='' tests/unit/tools/test_run_stock_selector_quality_repair.py"`。

### 风险 2：selector repair report 路径解析 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `run_stock_selector_quality_repair.py::_resolve_existing_report_path` 下沉到 `stock_selector_quality_repair_flow_helpers.py`。
- 为什么要做
  - 该 helper 只负责从绝对路径、`runtime_dir` 与 `runtime_dir.parent` 三个候选位置解析已有 report 文件，不读取或写入 registry、manifest、latest/history，也不改变 paired-control、adopt、训练参数或推荐状态。下沉后主脚本少承载报告读取路径细节。
- 做完如何判断有没有用
  - 旧 `tools.run_stock_selector_quality_repair._resolve_existing_report_path` 仍可调用；
  - 单测确认旧入口真实指向 flow helper；
  - 空路径、runtime 相对路径和已存在路径的解析口径不变；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；测试只使用临时目录中的 report 样本。
  - 消费者：selector repair report 组装、priority repair / factor matrix 中的只读 report 路径解析、旧 CLI 模块 import surface、相关单测。
  - 确认不受影响：CLI 参数、report schema、manifest、latest/history 路径、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action`、训练参数均不受影响。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair_preset_tail_tests.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：路径解析/近期成功索引窄测 `3 passed, 22 deselected`。
  - Docker/app：selector repair 目标回归 `61 passed`。

### 风险 2：selector priority repair summary_line 壳 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `_priority_repair_trader_summary`、`_collect_priority_repair_summary_groups`、`_append_priority_repair_summary_part`、`_build_priority_repair_summary_line` 下沉到 `stock_selector_quality_repair_flow_helpers.py`。
- 为什么要做
  - 这批 helper 只把已经生成的 priority repair recommendations 组装成人读 `summary_line`，用于报告解释“建议先跑 / 旧方案为负需新设计 / 正向可进生产候选”等状态。它们不计算 recommendation_status、不决定 next_action、不触发 retrain/adopt、不写 selector registry、manifest、latest/history 或 factor matrix。
- 做完如何判断有没有用
  - 旧 `tools.run_stock_selector_quality_repair._build_priority_repair_summary_line` 仍可调用；
  - 单测确认旧入口真实指向 flow helper；
  - 既有 priority repair 报告仍包含 `旧方案为负需新设计=explorer`、`标签新方案待复核=explorer` 等摘要片段；
  - Docker/app 目标 ruff 与 selector repair 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取当前内存中的 recommendations list。
  - 消费者：selector repair report 的 `priority_repair_plan.summary_line`、旧 CLI 模块 import surface、相关单测。
  - 确认不受影响：CLI 参数、report schema、manifest、latest/history 路径、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action`、训练参数、factor matrix 写入均不受影响。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：selector repair 目标回归 `62 passed`。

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

### 风险 2：recent_success_index helper 下沉兼容面锁定（2026-06-19，北京时间）

- 我们想做什么
  - 为 `tools/run_stock_selector_quality_repair.py` 的 thin-wrapper 化补兼容护栏，确认旧 CLI 模块暴露的 `_build_recent_success_index_entry` 与 `_update_recent_success_index` 仍指向 `tools/stock_selector_quality_repair_flow_helpers.py` 中的真实实现。
- 为什么要做
  - 这两个 helper 已从大脚本迁到 flow helper；旧脚本通过 `globals().update(...)` 保留历史 import surface。补测试后，后续继续瘦身时如果误断旧入口，目标测试会先失败，避免人工脚本或旧单测在无提示下断链。
- 做完如何判断有没有用
  - 旧入口 `tools.run_stock_selector_quality_repair._build_recent_success_index_entry` 与 flow helper 是同一函数对象；
  - 旧入口 `tools.run_stock_selector_quality_repair._update_recent_success_index` 与 flow helper 是同一函数对象；
  - 原 recent success index 行为测试继续通过。

- 影响面结论
  - 数据源：无新增数据源；测试只检查 import surface 和临时目录中的历史 report 样本。
  - 消费者：旧 CLI 模块 import surface、selector repair 单测、人工脚本中可能引用的历史 helper 名称。
  - 直接影响模块：`tests/unit/tools/test_run_stock_selector_quality_repair_preset_tail_tests.py` 与本治理记录。
  - 确认不受影响：CLI 参数、report 字段、schema、manifest、latest/history 路径、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action`、训练参数均不受影响。
  - 回滚方式：还原本次测试与治理记录即可；生产代码无需回滚。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：selector repair 目标窄测 `6 passed, 36 deselected`。

### 风险 2：selector 质量评分只读 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `_pick_horizon_payload`、`_safe_float_or_none`、`_extract_topk_payload_by_horizon`、trader 权重常量、`_normalize_trader_key`、`_weighted_metric_from_map`、`_build_top20_future_diag_summary` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`。
- 为什么要做
  - 这些 helper 只从已存在的质量诊断 payload 中选择 horizon、转换 float、计算 Top10/Top20 报告分数和权重摘要；它们不训练模型、不写 registry、不决定 adopt、不改变 paired-control 规则。继续留在 CLI 主脚本，会让脚本看起来像承载 selector 业务规则，而不是薄编排入口。
- 做完如何判断有没有用
  - 旧的 `repair_tool._safe_float_or_none`、`repair_tool._build_top20_future_diag_summary` 等私有入口仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - Top20 summary 的 `selection_ratio / weighted_excess_return_score / status` 输出保持；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：已加载的 quality payload / future diagnostics payload；本轮不读取或刷新 runtime latest。
  - 消费者：selector repair report 的只读评分摘要、acceptance summary、相关单测；旧 CLI 私有 import surface 保持。
  - 确认不受影响：CLI 参数、schema、manifest、latest/history 路径、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action`、训练参数、交易计划、订单、仓位、资金暴露均不受影响。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair_preset_tail_tests.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：评分 helper / 兼容面窄测 `3 passed, 23 deselected`。
  - Docker/app：selector repair 目标回归 `62 passed`。

### 风险 2：selector paired-control 缓存路径片段 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `run_stock_selector_quality_repair.py::_safe_path_segment` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，并保留旧 CLI 模块同名入口。
- 为什么要做
  - `_safe_path_segment` 只负责把 paired-control run id 规范化成 shared dataset cache 目录片段，用于定位和清理缓存目录；它不训练模型、不写 registry、不决定 adopt、不改 factor matrix、不影响 paired-control 评价语义。下沉后主脚本少承载一段路径壳逻辑，更接近 CLI 编排入口。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._safe_path_segment` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - shared dataset cache root / candidate dir 相关测试保持原输出；
  - Docker/app 目标 ruff 与 selector repair 目标 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；仍只处理当前传入的 run id 文本与临时测试目录。
  - 消费者：paired-control shared dataset cache 清理、selector repair 单测、可能引用旧私有 helper 的历史脚本/测试。
  - 确认不受影响：CLI 参数、schema、manifest、latest/history 路径、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action`、训练参数、交易计划、订单、仓位、资金暴露均不受影响。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：shared dataset cache 窄测 `2 passed, 16 deselected`。
  - Docker/app：selector repair 目标回归 `62 passed`。

### 风险 2：selector repair CLI csv 参数解析 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `run_stock_selector_quality_repair.py::_split_csv` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，并保留旧 CLI 模块同名入口。
- 为什么要做
  - `_split_csv` 只负责解析 CLI 中的 `trader_types / retrain_exclude_feature_groups / retrain_exclude_features` 逗号分隔文本；它不训练模型、不读取或写入 registry、不决定 adopt、不改 factor matrix、不影响 paired-control 评价语义。下沉后主脚本少承载一段参数壳逻辑，更接近 thin CLI wrapper。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._split_csv` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - 空 trader 参数仍回退到 `stable / trend / opportunistic / explorer`，显式 `default=()` 仍回空列表；
  - Docker/app 目标 ruff 与 selector repair 目标 pytest 通过。

- 影响面结论
  - 数据源：无；只处理 CLI 传入的字符串。
  - 消费者：`run_stock_selector_quality_repair.py` CLI 参数解析、selector repair 单测、可能引用旧私有 helper 的历史脚本/测试。
  - 确认不受影响：CLI 参数名、schema、manifest、latest/history 路径、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action`、训练参数、交易计划、订单、仓位、资金暴露均不受影响。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：CLI csv 参数壳窄测 `3 passed, 16 deselected`。
  - Docker/app：selector repair 目标回归 `63 passed`。

### 风险 2：selector repair CLI JSON 参数解析 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `run_stock_selector_quality_repair.py::_load_json_text_or_path` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，并保留旧 CLI 模块同名入口。
- 为什么要做
  - `_load_json_text_or_path` 只负责把 CLI 传入的 JSON 字符串或 JSON 文件路径解析成 dict，用于 `retrain_feature_scope_by_trader_json` 与 `retrain_label_spec_overrides_by_trader_json`。它不训练模型、不读取或写入 registry、不决定 adopt、不改 factor matrix、不影响 paired-control 评价语义。下沉后主脚本继续减少参数解析壳逻辑。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._load_json_text_or_path` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - JSON 字符串、JSON 文件路径、空值、非 dict JSON、非法 JSON 的返回语义保持不变；
  - Docker/app 目标 ruff 与 selector repair 目标 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；只读取 CLI 显式传入的 JSON 字符串或路径。
  - 消费者：`run_stock_selector_quality_repair.py` CLI 参数解析、selector repair 单测、可能引用旧私有 helper 的历史脚本/测试。
  - 确认不受影响：CLI 参数名、schema、manifest、latest/history 路径、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action`、训练参数、交易计划、订单、仓位、资金暴露均不受影响。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：CLI JSON 参数壳窄测 `4 passed, 16 deselected`。
  - Docker/app：selector repair 目标回归 `64 passed`。

### 风险 2：selector repair alignment mode 参数归一化 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin wrapper 化，把 `run_stock_selector_quality_repair.py::SUPPORTED_ALIGNMENT_MODES` 与 `_normalize_alignment_mode` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，并保留旧 CLI 模块同名入口。
- 为什么要做
  - `_normalize_alignment_mode` 只负责把 CLI/raw alignment mode 归一化到 `formal-current / historical-baseline / research-compare`，未知或空值回退 `formal-current`。它不训练模型、不写 registry、不决定 adopt、不改 factor matrix、不影响 paired-control 评价规则。下沉后主脚本继续减少参数壳逻辑。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._normalize_alignment_mode` 与 `SUPPORTED_ALIGNMENT_MODES` 仍可访问；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - 大小写/空格、空值、未知值 fallback 语义保持不变；
  - Docker/app 目标 ruff 与 selector repair 目标 pytest 通过。

- 影响面结论
  - 数据源：无；只处理 CLI/raw alignment mode 字符串。
  - 消费者：`run_stock_selector_quality_repair.py` paired-control scope 构造前的参数归一化、selector repair 单测、可能引用旧私有 helper 的历史脚本/测试。
  - 确认不受影响：CLI 参数名、schema、manifest、latest/history 路径、正式 selector registry、paired-control 规则、adopt 条件、`recommendation_status`、`next_action`、训练参数、交易计划、订单、仓位、资金暴露均不受影响。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：alignment mode 参数壳窄测 `5 passed, 16 deselected`。
  - Docker/app：selector repair 目标回归 `65 passed`。

### 风险 2：selector repair paired-control scope 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin-wrapper 化，把 `_build_effective_paired_control_scope_spec` 及其 scope/audit 小 helper 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，并保留旧 CLI 模块同名入口。
- 为什么要做
  - 这批 helper 只根据 trader 列表、paired-control role 与 feature scope 输入生成有效 scope spec 和审计 payload；它不读取或写入文件、不启动 LGBM retrain、不 auto adopt、不改 selector registry、不改 manifest/latest/history。下沉后 flow helper 不再靠主脚本 `configure_main_module` 回填该函数，减少“假下沉”和 CLI 承载业务解释逻辑的风险。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._build_effective_paired_control_scope_spec` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - trend-only delta 下，目标 trader 保留输入 scope，非目标 trader 强制回 shared scope，审计 warning/ignored_override_traders 口径保持不变；
  - Docker/app 目标 ruff 与 selector repair 目标 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 `trader_types / feature_scope_spec_by_trader / paired_control_run_id / paired_control_role`。
  - 消费者：selector repair retrain context 的 `effective_feature_scope_spec` 与 `paired_control_plan`；旧 CLI/helper import surface 保持。
  - 确认不受影响：LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径、训练参数、paired-control baseline guard、factor matrix 写盘、acceptance/adopt readiness、交易计划、订单、仓位、资金暴露均不受影响。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：paired-control scope 窄测 `1 passed, 27 deselected`。
  - Docker/app：selector repair 目标回归 `28 passed`。
  - Docker/app：selector repair 相关测试合集 `73 passed`。

#### 2026-06-20 flow helper 自有函数防回填收口

- 本轮复核发现：`tools/stock_selector_quality_repair_flow_helpers.py::configure_main_module` 仍会把 `_build_experiment_accounting / _normalize_alignment_mode / _resolve_paths / _safe_read_json / _safe_write_json / _utc_now_iso / _update_recent_success_index` 等 flow helper 自有函数从主脚本回填回来。主脚本这些名字大多已由 `globals().update(flow_helpers.__all__)` 暴露，本质是“已下沉后又绕回主脚本”的假下沉残留。
- 本轮处理：
  - 从直接回填清单中移除 flow helper 自有函数；
  - 保留仍需主脚本或外部正式入口提供的常量、preset resolver、训练/快照函数与执行代理；
  - `_build_priority_repair_plan` 不再靠主脚本回填，改为在 flow report analysis 函数内从 `stock_selector_quality_repair_priority_plan_helpers.py` 懒导入，避免模块级循环导入。
- 影响面结论：
  - 数据源：无新增数据源；仍读取既有 quality / rootcause / factor matrix / manifest payload。
  - 消费者：selector repair report analysis、旧 CLI/helper import surface、目标单测。
  - 确认不受影响：CLI 参数、report schema、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径、paired-control baseline guard、factor matrix 写盘、训练参数均保持。
  - 回滚方式：还原 `tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果：
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/tools/test_run_stock_selector_quality_repair.py` 为 `41 passed`。

### 风险 2：selector priority repair recommendation helper 拆薄（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin-wrapper 化，把 priority repair plan 中“匹配 pending 记录、判定 recommendation_status、生成 next_action/follow-up 字段、组装 recommendation row”的只读 helper 从 `tools/run_stock_selector_quality_repair.py` 拆到 `tools/stock_selector_quality_repair_priority_plan_helpers.py`，主脚本保留旧下划线函数名 alias。
- 为什么要做
  - 这批 helper 只根据 rootcause priority、factor matrix 里的 pending/experiment records、质量历史读数和当前生产 metadata 生成报告建议；它不启动 retrain、不 auto adopt、不写 selector registry、不改 manifest/latest/history、不更新 factor matrix。拆出后，CLI 主脚本更接近编排入口，priority recommendation 规则也有单独维护位置。
- 做完如何判断有没有用
  - 旧 `tools.run_stock_selector_quality_repair._resolve_priority_repair_recommendation_status` 与 `_build_priority_repair_recommendation_row` 仍可调用，并由单测确认指向新 helper；
  - 既有 priority repair 场景仍保持 `pending_review_negative_do_not_adopt`、`old_pending_evidence_insufficient`、`positive_ready_for_production_candidate` 等状态和 `next_action` 口径；
  - Docker/app 目标 ruff、priority 窄测与 selector repair 固定目标回归通过。

- 影响面结论
  - 数据源：只读函数入参、`stock_selector_registry__global.json` 的 current metadata、quality history payload；无新增数据源。
  - 消费者：selector repair report 的 `priority_repair_plan.recommendations/summary_line/focus_order`、旧 CLI 私有 helper import surface、相关单测。
  - 确认不受影响：CLI 参数、report schema、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径、训练参数、paired-control baseline guard、factor matrix 写盘、recommendation_status/next_action 语义均保持。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、删除 `tools/stock_selector_quality_repair_priority_plan_helpers.py`、还原 `tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：priority repair plan 窄测 `5 passed, 23 deselected`。
  - Docker/app：selector repair 固定目标回归 `28 passed`。

#### 2026-06-20 当前代码复核补齐

- 本轮复核发现：治理记录已把 priority repair recommendation helper 标为拆薄，但当前代码里仍有 `_resolve_priority_repair_status_from_context`、`_build_priority_repair_followup_command_context`、`_resolve_priority_repair_recommendation_context`、`_build_priority_repair_recommendation_from_priority_row` 留在 CLI 主脚本。
- 本轮处理：将上述四个只读 helper 下沉到 `tools/stock_selector_quality_repair_priority_plan_helpers.py`，`tools/run_stock_selector_quality_repair.py` 仅保留旧同名 alias。
- 影响面结论：
  - 数据源：无新增数据源；仍只读 rootcause priority、factor matrix payload、quality history payload 与 current metadata。
  - 消费者：selector repair report 的 `priority_repair_plan.recommendations/summary_line/focus_order`、旧 CLI 私有 helper import surface、相关单测。
  - 确认不受影响：CLI 参数、report schema、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径、训练参数、paired-control baseline guard、factor matrix 写盘、`recommendation_status/next_action` 语义均保持。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_priority_plan_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果：
  - Docker/app：ruff passed。
  - Docker/app：priority repair plan 窄测 `5 passed, 35 deselected`。
  - Docker/app：`tests/unit/tools/test_run_stock_selector_quality_repair.py` 为 `40 passed`。
  - Docker/app：diff check passed（Git 仅提示既有 CRLF 文件下次会转 LF，非校验失败）。

#### 2026-06-20 priority repair plan 报告壳继续下沉

- 本轮复核发现：`_build_priority_repair_plan` 仍留在 `tools/run_stock_selector_quality_repair.py` 主脚本，但它只读取 rootcause priority rows、factor matrix payload 和已有 recommendation helper，组装 `priority_repair_plan` 报告字段。
- 本轮处理：将 `_build_priority_repair_plan` 下沉到 `tools/stock_selector_quality_repair_priority_plan_helpers.py`，`tools/run_stock_selector_quality_repair.py` 仅保留旧同名 alias。
- 影响面结论：
  - 数据源：无新增数据源；仍只读函数入参和既有 priority helper 读取的质量报告路径。
  - 消费者：selector repair report 的 `priority_repair_plan.status/summary_line/focus_order/recommendations`；旧 CLI 私有 helper import surface 保持。
  - 确认不受影响：CLI 参数、paired-control 结果、acceptance/adopt readiness、factor matrix 写盘、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径、训练参数均保持。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_priority_plan_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果：
  - Docker/app：ruff passed。
  - Docker/app：priority repair plan 窄测 `5 passed, 35 deselected`。
  - Docker/app：`tests/unit/tools/test_run_stock_selector_quality_repair.py` 为 `40 passed`。

#### 2026-06-20 factor matrix experiment record payload 壳下沉

- 本轮复核发现：`_build_factor_matrix_experiment_record` 仍留在 `tools/run_stock_selector_quality_repair.py` 主脚本，但它只根据 report、manifest payload 和 manifest path 组装 factor matrix experiment record，不负责写盘、不刷新矩阵 bucket、不 adopt、不触发 retrain。
- 本轮处理：将 `_build_factor_matrix_experiment_record` 下沉到 `tools/stock_selector_quality_repair_flow_helpers.py`，`tools/run_stock_selector_quality_repair.py` 仅保留旧同名 alias。
- 影响面结论：
  - 数据源：无新增数据源；只读取函数入参。
  - 消费者：`_apply_factor_matrix_experiment_record` 内部 record payload 构造、旧 CLI 私有 helper import surface、相关单测。
  - 确认不受影响：CLI 参数、paired-control 结果、acceptance/adopt readiness、factor matrix 写盘函数、bucket 刷新、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径均保持。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果：
  - Docker/app：ruff passed。
  - Docker/app：factor matrix shell helper 窄测 `1 passed, 39 deselected`。
  - Docker/app：`tests/unit/tools/test_run_stock_selector_quality_repair.py` 为 `40 passed`。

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

### 风险 3：交易计划生成模块懒加载壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续治理 `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py`，把 `_plan_inputs`、`_plan_inputs_helper`、`_effective_limits`、`_market_env`、`_position_sizing` 这批模块懒加载壳下沉到已有 `zservices/trading/trading_plan_generation_shared.py`，主生成文件保留旧私有名兼容入口。
- 为什么要做
  - 这批 helper 只负责按既有模块路径做 lazy import 和 helper lookup；它不生成信号、不构建订单、不改仓位、不改 `risk_hard_limits`、不改 position sizing 逻辑、不写 plan/latest/history。下沉后主生成文件少承担一层“到处找模块”的壳逻辑，更接近稳定生成入口。
- 做完如何判断有没有用
  - 旧的 `gen._plan_inputs / _effective_limits / _market_env / _position_sizing` 仍可调用；
  - 单测确认旧入口真实指向 `trading_plan_generation_shared.py` 的同名 shared shell；
  - 目标 ruff 与交易计划生成 plan-inputs 固定回归通过。

- 影响面结论
  - 数据源：无；只处理 Python 模块懒加载。
  - 消费者：`generate_trading_plan_for_date` 内部对 plan_inputs/effective_limits/market_env/position_sizing 子模块的访问；旧测试/patch surface 保持。
  - 确认不受影响：正式交易计划输出、订单构建、资金、仓位、`risk_hard_limits`、governance cap、Team Signals 正常路径、Position Sizing 正常路径、manifest/latest/history、模型产物、调度入口均不变。
  - 回滚方式：还原 `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py`、`zservices/trading/trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：模块懒加载壳窄测 `1 passed, 41 deselected`。
  - Docker/app：交易计划生成 plan-inputs 目标回归 `42 passed`。
  - Docker/app：交易生成相关目标集 `112 passed`。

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

### `generate.py` risk_recommendations facts-only 诊断下沉（2026-06-19，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `risk_recommendations` 的 facts-only payload 组装下沉到已有 `trading_plan_generation_service_team_diagnostics.py`。
- 为什么要做
  - 对交易主链来说，`risk_recommendations` 只是诊断建议，不是正式下单、仓位或风控裁决。把这类解释层 helper 从主生成函数里移走，可以降低误把诊断建议当正式风控逻辑修改的风险。
- 做完如何判断有没有用
  - 旧的 `gen._build_risk_recommendations_diagnostic` 仍可调用，但真实实现来自 diagnostics helper；
  - 输出字段和值保持不变；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：仍只读取传入的 `risk_hard_limits` 与 `market_env_cap_factor`，不新增数据源。
  - 消费者：正式交易计划 diagnostics 读板、相关单测；不影响正式订单、资金、仓位、risk hard limits 判定、governed cap 生效逻辑。
  - 直接影响模块：`trading_plan_generation_service_generate.py`、`trading_plan_generation_service_team_diagnostics.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py`。
  - 回滚方式：还原本次 3 个文件改动即可；没有 schema、latest/history/manifest 或模型产物变更。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：交易生成目标回归 `51 passed`。

### `generate.py` executable / held-action / seat ownership 诊断壳下沉（2026-06-19，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `executable_orders` 摘要兜底、held-action summary 附加、seat ownership summary 附加三个 facts-only 诊断 helper 下沉到已有 `trading_plan_generation_service_team_diagnostics.py`。
- 为什么要做
  - 这些 helper 只负责计划 diagnostics 的解释字段，不改变 signal、order、资金、仓位或风控裁决。集中到 diagnostics helper 后，主生成函数更接近编排层，也减少解释层字段写入方式漂移。
- 做完如何判断有没有用
  - 旧的 `gen._build_executable_orders_diagnostic`、`gen._attach_held_action_summary_diagnostics`、`gen._attach_seat_ownership_summary_diagnostic` 仍可调用；
  - 单测确认旧入口真实指向 diagnostics helper；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：不新增数据源；仍只使用当前传入的 `exec_diag`、held-action summary、signals list。
  - 消费者：正式交易计划 diagnostics 读板、offline eval 诊断读取、相关单测；不影响正式订单、仓位、资金、risk hard limits、模型产物或 latest/history/manifest。
  - 直接影响模块：`trading_plan_generation_service_generate.py`、`trading_plan_generation_service_team_diagnostics.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py`。
  - 回滚方式：还原本次 3 个文件改动即可；无 schema、配置、调度或产物指针变更。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：交易生成目标回归 `51 passed`。

### `generate.py` official plan 写盘壳下沉（2026-06-19，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 official plan 的 JSON 写盘 helper 下沉到既有 `trading_plan_generation_shared.py`。
- 为什么要做
  - 写盘 helper 只负责把已经组装好的 plan payload 写到既定路径，不决定订单、资金、仓位、风控或 governed 是否生效。放到 shared 后，主生成函数减少落盘细节，正式 facade 与子模块共享同一个低层写盘 helper。
- 做完如何判断有没有用
  - 旧的 `gen._write_plan_json` 与 `gen._write_official_plan_outputs` 仍可调用；
  - 单测确认旧入口真实指向 shared helper；
  - canonical / baseline / formal default entry 的写盘选择保持不变；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；仍只写调用方传入的 `full_plan` / `governed_full_plan`。
  - 消费者：正式交易计划文件、scheduler/export 下游、offline eval、相关单测；本轮不改文件名、不改目录、不改 latest/history/manifest、不改 governed artifact 生成逻辑。
  - 直接影响模块：`trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py`。
  - 回滚方式：还原本次 3 个文件改动即可；无 schema、配置、模型产物或调度入口变更。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：交易生成目标回归 `51 passed`。

### `generate.py` governed / held_add artifact 写盘壳统一（2026-06-19，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 governed parallel plan 与 held_add experiment plan 的直接 `json.dump` 统一改为 shared 写盘 helper。
- 为什么要做
  - 这两个位置只负责 artifact 落盘，不决定 artifact 是否生成、不改 payload、不改正式采用结果。统一写盘 helper 后，`_generate.py` 不再直接依赖 JSON 写入细节，写盘壳边界更清楚。
- 做完如何判断有没有用
  - `_generate.py` 内不再直接 `import json` 或调用 `json.dump`；
  - governed / held_add artifact 路径和 payload 仍由原逻辑决定；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；仍只写当前内存中的 `governed_full_plan` 与 `held_add_experiment_full_plan`。
  - 消费者：governed 对照 artifact、held_add experiment artifact、offline eval / evidence 读取与相关单测；不影响正式订单、资金、仓位、risk hard limits、governance cap 判定、模型产物或 latest/history/manifest。
  - 直接影响模块：`trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、本治理记录。
  - 回滚方式：还原本次 `_generate.py` 中两处写盘调用替换即可；shared helper 本身已由 official 写盘壳治理保留。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：交易生成目标回归 `51 passed`。
  - 补充尝试：`trading_plan_generation_evidence_extracted_tests.py` 未作为本轮验收依据；失败点为测试环境缺少 RL serving model artifact，未执行到本轮写盘 helper。

### `generate.py` plan metadata 组装下沉（2026-06-19，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `plan_metadata` 的纯组装 helper 下沉到已有 `trading_plan_generation_shared.py`。
- 为什么要做
  - `plan_metadata` 是交易计划 artifact 的解释壳，不决定订单、仓位、资金、risk hard limits 或模型 serving。把它放到 shared 后，`_generate.py` 不再直接维护 cost model / market_env / stock_selection / rl_runtime 的 metadata 外壳拼装。
- 做完如何判断有没有用
  - 旧的 `gen._build_plan_metadata` 仍可调用；
  - 单测确认旧入口真实指向 `shared.build_plan_metadata`；
  - official / held_add / governed full_plan 仍通过同一 helper 组装 metadata；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；仍只使用传入的 cfg 与各类 metadata dict。
  - 消费者：正式交易计划 artifact、offline eval cost model 读取、governed/held_add artifact、相关单测；不影响订单、资金、仓位、风控裁决、模型产物或 latest/history/manifest。
  - 直接影响模块：`trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py`。
  - 回滚方式：还原本次 3 个文件改动即可；无 schema、配置、调度入口或产物指针变更。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：交易生成目标回归 `51 passed`。

### `generate.py` held_add experiment artifact 壳下沉（2026-06-19，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 held_add experiment 的 artifact 壳 helper 下沉到已有 `trading_plan_generation_service_held_action_helpers.py`，包括 compare preview、触发判断、plan inputs flag、diagnostics 壳和 full_plan 组装。
- 为什么要做
  - held_add experiment artifact 只用于 offline eval / promotion evidence 的风险对照，不是正式交易采用路径。把这批壳逻辑放到 held-action helper 后，`_generate.py` 少维护一段实验 artifact 组装细节，也让 held-action 相关只读/低行为风险辅助逻辑更集中。
- 做完如何判断有没有用
  - 旧的 `gen._build_held_add_experiment_compare_preview`、`gen._should_build_held_add_experiment`、`gen._build_held_add_experiment_plan_inputs`、`gen._build_held_add_experiment_diagnostics`、`gen._build_held_add_experiment_full_plan` 仍可调用；
  - 单测确认旧入口真实指向 `trading_plan_generation_service_held_action_helpers.py`；
  - held_add experiment 的字段、路径、metadata plan_type、`production_execution_allowed=false` 口径不变；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；仍只使用当前内存中的 baseline / experiment signals、plan inputs、metadata、diagnostics 和 governance。
  - 消费者：held_add experiment artifact、offline eval 的 `candidate_held_add_experiment`、promotion evidence held_add 对照读板、相关单测；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：正式 canonical/official plan、正式订单、资金、仓位、risk hard limits、governance cap 生效、team signals 正常路径、position sizing 正常路径、模型产物、latest/history/manifest 均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_service_held_action_helpers.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：held_add 窄测 `5 passed, 31 deselected`。
  - Docker/app：交易生成目标回归 `43 passed`。

### `generate.py` held_add experiment trigger context 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 held_add experiment 是否触发前的 `plan_inputs.default.portfolio_context.experiment_flags` 解析收口到已有 `trading_plan_generation_service_held_action_helpers.py::_resolve_held_add_experiment_context`。
- 为什么要做
  - 该 helper 只从内存中的 `plan_inputs` 与 `trader_type` 解析 `trader_type_label / experiment_flags / held_add_experiment_flag / should_build`。下沉后，`generate.py` 少维护一段实验 artifact 前置上下文读取细节，held-action 相关只读/低行为风险辅助逻辑更集中。
- 做完如何判断有没有用
  - 旧 `gen._resolve_held_add_experiment_context` 可调用，并由单测确认真实指向 held_action helper；
  - explorer 默认触发、稳定角色显式 flag 触发、显式 false 不触发、default 分支不触发的语义保持不变；
  - 不生成信号、不构建订单、不改变 held_add plan inputs、不写 artifact、不改正式计划写盘顺序、latest/history/manifest 或模型产物。
- 影响面结论
  - 数据源：无新增数据源；只读取当前内存 `plan_inputs`。
  - 消费者：held_add experiment artifact 触发前置判断、offline eval / promotion evidence 的 held_add 对照 artifact 生成分支、相关单测；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：正式订单、资金、仓位、risk hard limits、governance cap、Team Signals 正常路径、PositionSizing 正常路径、正式计划写盘、governed artifact 写盘、latest/history/manifest 均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_service_held_action_helpers.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：held_add trigger context 窄测 `1 passed, 55 deselected`。
  - Docker/app：交易生成 plan-inputs 目标单测 `56 passed`。

### `generate.py` mainline / rebalance diagnostics 壳下沉（2026-06-19，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `_attach_mainline_execution_diagnostics` 与 `_surface_rebalance_scheduler_diagnostics` 两个 facts-only diagnostics helper 下沉到已有 `trading_plan_generation_service_team_diagnostics.py`。
- 为什么要做
  - 这两个 helper 只向 `diagnostics` 写入“主链行为层、seat snapshot 是否消费、rebalance scheduler 降级原因”等解释字段，不生成订单、不计算仓位、不改变 risk hard limits 或 governance cap。下沉后 `_generate.py` 更接近编排层，解释层字段集中到 diagnostics helper。
- 做完如何判断有没有用
  - 旧的 `gen._attach_mainline_execution_diagnostics` 与 `gen._surface_rebalance_scheduler_diagnostics` 仍可调用；
  - 单测确认旧入口真实指向 `trading_plan_generation_service_team_diagnostics.py`；
  - mainline behavior pipeline、execution constraint layer、rebalance degradation event 的字段语义不变；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；仍只读取当前传入的 `plan_diagnostics`、`seat_state_snapshot`、`enable_rebalance` 与 `exec_diag.rebalance_scheduler`。
  - 消费者：正式交易计划 diagnostics、offline eval / evidence 读板、相关单测；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：正式订单、资金、仓位、risk hard limits、governance cap 生效、team signals 正常路径、position sizing 正常路径、模型产物、latest/history/manifest 均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_service_team_diagnostics.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：diagnostics 窄测 `2 passed, 36 deselected`。
  - Docker/app：交易生成目标回归 `47 passed`。

### `generate.py` trading_plan result 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `_build_trading_plan_result` 与 `_build_success_trading_plan_result` 两个结果壳 helper 下沉到已有 `trading_plan_generation_shared.py`。
- 为什么要做
  - 这两个 helper 只负责把已决定的 `status / reason / orders / total_value / source` 包成稳定 `trading_plan` 字典，不生成订单、不计算仓位、不改变 risk hard limits、governance cap 或 Team Gate 决策。放到 shared 后，`_generate.py` 少维护一段重复出现在 canonical / held_add / governed artifact 的结果壳逻辑。
- 做完如何判断有没有用
  - 旧的 `gen._build_trading_plan_result` 与 `gen._build_success_trading_plan_result` 仍可调用；
  - 单测确认旧入口真实指向 `trading_plan_generation_shared.py`；
  - 空订单 / 成功订单的 `orders / total_value / status / reason / source` 字段语义保持不变；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；仍只使用当前传入的 cfg、orders、status、reason、source 和可选 portfolio total value。
  - 消费者：正式交易计划 artifact、held_add experiment artifact、governed artifact、offline eval / evidence 读板、相关单测；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：订单构建、资金、仓位、risk hard limits、governance cap 生效、team signals 正常路径、position sizing 正常路径、模型产物、latest/history/manifest 均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：result 壳窄测 `1 passed, 37 deselected`。
  - Docker/app：交易生成目标回归 `47 passed`。

### `generate.py` plan_metadata 只读装载下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 stock selector registry 与 RL incumbent registry 的 plan_metadata 只读装载 helper 下沉到已有 `trading_plan_generation_shared.py`。
- 为什么要做
  - 这两个 helper 只读取既有 registry 并组装 artifact metadata，不生成订单、不计算仓位、不切换模型、不写 latest/history/manifest。放在 `_generate.py` 里会让正式主流程文件继续承担“读取元信息 + 组装解释字段”的细节职责，后续维护者更容易误把 metadata 读取和业务决策绑在一起。
- 做完如何判断有没有用
  - 旧的 `gen._find_stock_selector_registry_entry`、`gen._load_stock_selection_plan_metadata`、`gen._load_rl_runtime_plan_metadata` 仍可调用；
  - 单测确认旧入口真实指向 `trading_plan_generation_shared.py`；
  - stock selector effective feature cols 与 RL runtime metadata 字段口径不变；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：仍只读 `runtime_data/stock_selector_registry__global.json` 与 `runtime_data/trader_rl_incumbent_registry.json`。
  - 消费者：正式交易计划 artifact 的 `plan_metadata.stock_selection / rl_runtime`、offline eval / evidence 读板、相关单测；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：订单构建、资金、仓位、risk hard limits、governance cap 生效、team signals 正常路径、position sizing 正常路径、模型训练、模型产物、latest/history/manifest 均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：metadata / 边界目标回归 `45 passed, 44 deselected`。
  - Docker/app：交易生成固定目标回归 `48 passed`。

### `generate.py` plan artifact metadata 读取壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把主流程中 MarketEnv / StockSelection / RL runtime 三类 plan artifact metadata 的读取编排下沉到 `trading_plan_generation_shared.py::load_plan_artifact_metadata`，并保留旧 `_generate.py` 下划线入口。
- 为什么要做
  - 这段逻辑只调用既有 metadata loader 并返回 `market_env_metadata / stock_selection_metadata / rl_runtime_metadata` 三个 dict，供已有 official / governed / held_add full plan builder 使用。它不生成订单、不计算仓位、不改 risk hard limits、不改变 governance cap、不触发 Team Signals 或 Position Sizing 正常路径、不写 latest/history/manifest。
- 做完如何判断有没有用
  - 旧的 `gen._load_plan_artifact_metadata` 仍可调用；
  - 单测确认三类 loader 入参和返回字段保持；
  - Docker/app 目标 ruff、metadata 窄测与交易生成固定目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；仍由既有 MarketEnv metadata loader、stock selection metadata loader、RL runtime metadata loader 读取原事实。
  - 消费者：正式交易计划 artifact 的 `plan_metadata`、governed artifact、held_add experiment artifact、offline eval / evidence 读板、相关单测；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：订单构建、资金、仓位、risk hard limits、governance cap 生效、team signals 正常路径、position sizing 正常路径、模型产物、latest/history/manifest、写盘路径均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：plan artifact metadata 窄测 `1 passed, 55 deselected`。
  - Docker/app：`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 为 `56 passed`。

### `generate.py` plan artifact context 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `generated_at / trader_type_label / canonical_path / governed_path / formal_baseline_path / formal_default_entry_path` 这一组 artifact 上下文组装下沉到 `trading_plan_generation_shared.py::build_plan_artifact_context`，并保留旧 `_generate.py` 下划线入口。
- 为什么要做
  - 这段逻辑只解析 artifact 标签、生成时间戳和输出路径字符串。它不写文件、不决定是否采用 governed plan、不生成订单、不计算仓位、不改 risk hard limits、不改变 governance cap、不触发 Team Signals 或 Position Sizing 正常路径、不写 latest/history/manifest。
- 做完如何判断有没有用
  - 旧的 `gen._build_plan_artifact_context` 仍可调用；
  - 单测确认 default/team 与 per-trader 路径、`trader_type_label` 和 `generated_at` 保持；
  - Docker/app 目标 ruff、artifact context 窄测与交易生成固定目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取 `output_dir / trader_type` 和注入的 `utc_now_func`。
  - 消费者：正式交易计划 artifact、governed artifact、held_add experiment artifact 的路径与 `plan_metadata.generated_at`，相关单测；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：订单构建、资金、仓位、risk hard limits、governance cap 生效、team signals 正常路径、position sizing 正常路径、模型产物、latest/history/manifest、写盘行为均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：plan artifact context 窄测 `1 passed, 56 deselected`。
  - Docker/app：`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 为 `57 passed`。

### `generate.py` data_freshness symbols facts-only 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 data freshness 诊断前的 `order_symbols / fresh_symbols` 只读集合解析下沉到已有 `trading_plan_generation_service_team_diagnostics.py`，主生成文件保留旧私有入口兼容。
- 为什么要做
  - 这段逻辑只从已生成的 `trading_plan.orders`、signals、holdings 和候选 symbols 中抽取 symbol 列表，用于后续 facts-only 本地 OHLCV freshness 诊断覆盖；它不生成订单、不计算仓位、不改变 risk hard limits、不改变 governance cap、不写 artifact、不读写 latest/history/manifest。
- 做完如何判断有没有用
  - 旧的 `gen._resolve_data_freshness_symbol_sets` 指向 diagnostics helper；
  - 单测锁定 order symbols 去重、fresh symbols 合并顺序和重复过滤保持不变；
  - data freshness 的 `symbols_source` 计数字段和 freshness 计算入口保持原口径；
  - Docker/app 目标 ruff 与交易生成 plan-inputs 回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 dict/list。
  - 消费者：正式交易计划 diagnostics 的 `data_freshness` 证据、offline eval / evidence 读板、相关单测；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：订单构建、资金、仓位、risk hard limits、governance cap、Team Signals、PositionSizing 正常路径、正式计划写盘、held_add/governed artifact 生成、latest/history/manifest 均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_service_team_diagnostics.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：data freshness symbol 窄测 `2 passed, 44 deselected`。
  - Docker/app：交易计划生成 plan-inputs 目标回归 `46 passed`。

### `generate.py` data_freshness diagnostic attach 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把本地 OHLCV freshness 的 facts-only 诊断附加壳下沉到 `trading_plan_generation_service_team_diagnostics.py::_attach_data_freshness_diagnostic`，主生成文件只保留旧下划线入口和一次 helper 调用。
- 为什么要做
  - 这段逻辑只调用已注入的 freshness 计算函数，并把结果或错误兜底写入 `plan_diagnostics["data_freshness"]`；它不生成订单、不计算仓位、不改变 `risk_hard_limits`、不改变 governance cap、不改变 Team Signals 或 PositionSizing 正常路径、不写 latest/history/manifest。下沉后，`generate.py` 少维护“只读证据计算 + symbols_source 计数 + error bucket”的细节。
- 做完如何判断有没有用
  - 旧 `gen._attach_data_freshness_diagnostic` 可调用，并由单测确认真实指向 diagnostics helper；
  - 正常路径仍按 orders/signals/holdings/candidates 去重后调用 runtime 注入的 `compute_local_ohlcv_freshness`；
  - `symbols_source` 计数保持原口径；
  - 异常路径仍输出 `data_freshness_error` skipped bucket；
  - Docker/app 目标 ruff 与交易生成 plan-inputs 目标回归通过。

- 影响面结论
  - 数据源：仍只读本地 OHLCV freshness 所需数据；计算函数继续由 runtime helper 注入，不新增数据源或绕过 DI。
  - 消费者：正式交易计划 diagnostics 的 `data_freshness` 证据、offline eval / evidence / UI 读板、相关单测；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：正式订单、资金、仓位、`risk_hard_limits` 裁决、governance cap 生效逻辑、Team Signals 正常路径、PositionSizing 正常路径、正式计划写盘、governed/held_add artifact 写盘、latest/history/manifest 均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_service_team_diagnostics.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：data_freshness 窄测 `5 passed, 47 deselected`。
  - Docker/app：交易计划生成 plan-inputs 目标回归 `52 passed`。

### `generate.py` position_sizing_preview diagnostic attach 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `position_sizing_preview` 的本地波动率 preview evidence 附加壳下沉到 `trading_plan_generation_service_team_diagnostics.py::_attach_position_sizing_preview_diagnostic`，主生成文件只保留旧下划线入口和一次 helper 调用。
- 为什么要做
  - 这段逻辑只在 diagnostics 里还没有 `position_sizing_preview` 时，调用已注入的本地 volatility evidence 函数补一个只读 preview；异常时写 skipped error bucket。它不参与正式 PositionSizing 计算、不改 target position、不生成订单、不改变 `risk_hard_limits` 或 governance cap、不写 latest/history/manifest。下沉后，`generate.py` 少维护一段只读 evidence 兜底细节。
- 做完如何判断有没有用
  - 旧 `gen._attach_position_sizing_preview_diagnostic` 可调用，并由单测确认真实指向 diagnostics helper；
  - 正常路径仍按 signals keys 调用 runtime 注入的 `compute_local_volatility_evidence`；
  - 已存在 `position_sizing_preview` 时不重复计算、不覆盖；
  - 异常路径仍输出 `position_sizing_preview_error` skipped bucket；
  - Docker/app 目标 ruff 与交易生成 plan-inputs 目标回归通过。

- 影响面结论
  - 数据源：仍只读本地 volatility evidence 所需数据；计算函数继续由 runtime helper 注入，不新增数据源或绕过 DI。
  - 消费者：正式交易计划 diagnostics 的 `position_sizing_preview` 证据、offline eval / evidence / UI 读板、相关单测；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：正式 PositionSizing 计算、target position、订单、资金、仓位、`risk_hard_limits` 裁决、governance cap 生效逻辑、Team Signals 正常路径、正式计划写盘、governed/held_add artifact 写盘、latest/history/manifest 均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_service_team_diagnostics.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：position_sizing_preview 窄测 `4 passed, 51 deselected`。
  - Docker/app：交易计划生成 plan-inputs 目标回归 `55 passed`。

### `generate.py` per-trader fail-fast diagnostics 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 per-trader 分支里的 `data_manager / trader / reason / candidate_pool_exclusions / universe_exclusions / fail_fast` 诊断壳下沉到已有 `trading_plan_generation_service_team_diagnostics.py`。
- 为什么要做
  - 这段逻辑只组装 fail-fast diagnostics，用于说明“为什么不能从本地 SSOT snapshot 推导 trader signals”；它不生成 signals、不合成候选、不生成订单、不计算仓位、不改变 risk hard limits、不改变 governance cap、不写 artifact、不读写 latest/history/manifest。
- 做完如何判断有没有用
  - 旧的 `gen._build_per_trader_fail_fast_diagnostics` 指向 diagnostics helper；
  - 单测锁定有 snapshot 与无 snapshot 两条分支的字段、reason、candidate exclusions、universe exclusions 和 `fail_fast=True`；
  - no-signal fallback 仍继续读取同一 diagnostics reason；
  - Docker/app 目标 ruff 与交易生成 plan-inputs 回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 diagnostics payload。
  - 消费者：正式交易计划 diagnostics、offline eval / evidence 读板、相关单测；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：信号生成、订单构建、资金、仓位、risk hard limits、governance cap、Team Signals、PositionSizing 正常路径、正式计划写盘、held_add/governed artifact 生成、latest/history/manifest 均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_service_team_diagnostics.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：per-trader fail-fast diagnostics 窄测 `1 passed, 46 deselected`。
  - Docker/app：交易计划生成 plan-inputs 目标回归 `47 passed`。

### `generate.py` candidate-pool exclusions diagnostics 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 default/team 信号准备阶段给 diagnostics 附加 `candidate_pool_exclusions` 的小壳下沉到已有 `trading_plan_generation_service_team_diagnostics.py`。
- 为什么要做
  - 这段逻辑只把候选池过滤信息放进 diagnostics，用于解释为什么候选池被过滤；它不改变 candidate pool 本身、不生成 signals、不生成订单、不计算仓位、不改变 risk hard limits、不改变 governance cap、不写 artifact、不读写 latest/history/manifest。
- 做完如何判断有没有用
  - 旧的 `gen._attach_candidate_pool_exclusions_diagnostic` 指向 diagnostics helper；
  - 单测锁定 diagnostics 为 None 时创建 dict、已有 dict 时原地附加、无 excluded_info 时不改对象；
  - default/team 有 snapshot 与缺 snapshot 两条分支继续通过同一 helper 附加字段；
  - Docker/app 目标 ruff 与交易生成 plan-inputs 回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 diagnostics payload 与 excluded_info。
  - 消费者：正式交易计划 diagnostics、offline eval / evidence 读板、相关单测；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：candidate pool 提取、信号生成、订单构建、资金、仓位、risk hard limits、governance cap、Team Signals 正常路径、PositionSizing 正常路径、正式计划写盘、held_add/governed artifact 生成、latest/history/manifest 均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_service_team_diagnostics.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：candidate-pool exclusions diagnostics 窄测 `1 passed, 47 deselected`。
  - Docker/app：交易计划生成 plan-inputs 目标回归 `48 passed`。

### `generate.py` generation context diagnostics 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `generation_limits / market_env / market_env_trader_suggestion / risk_recommendations` 这一组 facts-only diagnostics 附加逻辑下沉到 `trading_plan_generation_service_team_diagnostics.py::_attach_generation_context_diagnostics`，并在 `_generate.py` 保留旧下划线入口。
- 为什么要做
  - 这段逻辑只把已经计算出的 generation limits、MarketEnv 证据、trader suggestion 与风险建议写入 diagnostics，用于读板解释；它不改变 `market_env_cap_factor` 的 governed artifact 逻辑、不生成订单、不计算仓位、不改变 `risk_hard_limits` 裁决、不写 latest/history/manifest。下沉后主生成函数少维护一段只读报告组装细节。
- 做完如何判断有没有用
  - 旧 `gen._attach_generation_context_diagnostics` 可调用，并由单测确认真实指向 diagnostics helper；
  - 正常路径仍输出 `generation_limits / market_env / market_env_trader_suggestion / risk_recommendations`；
  - 异常路径仍回落到 `market_env / market_env_trader_suggestion / risk_recommendations` 的 skipped error bucket；
  - Docker/app 目标 ruff 与交易生成 plan-inputs 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 diagnostics payload、MarketEnv 证据、generation limits 与 risk hard limits evidence。
  - 消费者：正式交易计划 diagnostics、offline eval / evidence / UI 读板、相关单测；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：正式订单、资金、仓位、`risk_hard_limits` 裁决、governance cap 生效逻辑、Team Signals 正常路径、PositionSizing 正常路径、正式计划写盘、governed/held_add artifact 写盘、latest/history/manifest 均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_service_team_diagnostics.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：generation context diagnostics 窄测 `2 passed, 48 deselected`。
  - Docker/app：交易计划生成 plan-inputs 目标回归 `50 passed`。

### `generate.py` risk context diagnostics 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `_attach_risk_context_to_plan_diagnostics` 下沉到已有 `trading_plan_generation_service_team_diagnostics.py`，并在 `_generate.py` 保留旧下划线入口。
- 为什么要做
  - 这段逻辑只把已经计算出的 `risk_hard_limits`、交易权限摘要和“是否全阻断订单”的事实标记附加到 diagnostics；它不计算 `risk_hard_limits`、不改变权限判断、不生成订单、不计算仓位、不改变风控裁决或治理 cap。下沉后主生成文件少维护一段只读风险解释壳。
- 做完如何判断有没有用
  - 旧 `gen._attach_risk_context_to_plan_diagnostics` 可调用，并由单测确认真实指向 diagnostics helper；
  - `risk_hard_limits / risk_trade_permissions / risk_hard_limits_blocked_all_orders` 字段保持原语义；
  - Docker/app 目标 ruff 与交易生成 plan-inputs 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 diagnostics payload 与已计算好的 `risk_hard_limits`。
  - 消费者：正式交易计划 diagnostics、offline eval / evidence / UI 读板、相关单测；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：正式订单、资金、仓位、`risk_hard_limits` 计算与裁决、governance cap 生效逻辑、Team Signals 正常路径、PositionSizing 正常路径、正式计划写盘、governed/held_add artifact 写盘、latest/history/manifest 均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_service_team_diagnostics.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：risk context diagnostics 窄测 `1 passed, 56 deselected`。
  - Docker/app：交易计划生成 plan-inputs 目标回归 `57 passed`。
  - Docker/app：diff check passed，仅 CRLF/LF warning。

### `generate.py` apply_mode diagnostics 壳下沉到 diagnostics helper（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `_ensure_plan_diagnostics_dict` 与 `_attach_apply_mode_diagnostics` 下沉到已有 `trading_plan_generation_service_team_diagnostics.py`。
- 为什么要做
  - 这两个 helper 只负责确保 diagnostics 是 dict、写入 `trading_policy / position_sizing / exit_policy` 的诊断 bucket、记录 active source 和 degradation event。它们不决定 apply mode 是否 enforce，不计算仓位，不生成订单，也不改变策略/风控语义。放到 diagnostics helper 后，`_generate.py` 更接近业务编排层。
- 做完如何判断有没有用
  - 旧的 `gen._ensure_plan_diagnostics_dict` 与 `gen._attach_apply_mode_diagnostics` 仍可调用；
  - 单测确认旧入口真实指向 `trading_plan_generation_service_team_diagnostics.py`；
  - bucket、active source、degradation event 字段语义不变；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；仍只读取当前传入的 `plan_diagnostics`、diagnostic payload、bucket 名、degradation prefix 与可选 active source path。
  - 消费者：正式交易计划 diagnostics、offline eval / evidence 读板、相关单测；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：正式订单、资金、仓位、risk hard limits、governance cap 生效、team signals 正常路径、position sizing 正常路径、模型产物、latest/history/manifest 均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_service_team_diagnostics.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：apply-mode diagnostics 窄测 `3 passed, 36 deselected`。
  - Docker/app：交易生成固定目标回归 `48 passed`。

### `generate.py` official/governed artifact 组装壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `_build_official_full_plan` 与 `_build_governed_full_plan` 下沉到已有 `trading_plan_generation_shared.py`。
- 为什么要做
  - 这两个 helper 只把已经生成好的 plan、signals、diagnostics、plan_inputs、metadata、trade gate 和 trader evidence 组装成最终 artifact 字典，并调用 contract validation。它们不生成订单、不计算仓位、不决定 governed 是否采用、不改变写盘路径。放到 shared 后，`_generate.py` 继续减少 artifact 外壳细节，只保留编排。
- 做完如何判断有没有用
  - 旧的 `gen._build_official_full_plan` 与 `gen._build_governed_full_plan` 仍可调用；
  - 单测确认旧入口真实指向 `trading_plan_generation_shared.py`；
  - official/governed 的 `plan_metadata.plan_type`、generator_id、trade_gate、trader_evidence、diagnostics、plan_inputs 字段语义不变；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；仍只使用当前内存中的 plan、signals、diagnostics、metadata、governance 和回调产物。
  - 消费者：正式交易计划 artifact、governed shadow artifact、offline eval / evidence 读板、相关单测；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：正式订单、资金、仓位、risk hard limits、governance cap 生效选择、team signals 正常路径、position sizing 正常路径、模型产物、latest/history/manifest、写盘路径均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：official/governed artifact 壳窄测 `4 passed, 35 deselected`。
  - Docker/app：交易生成固定目标回归 `48 passed`。

### `generate.py` plan generation target 纯解析 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `_resolve_plan_generation_targets` 下沉到已有 `trading_plan_generation_shared.py`。
- 为什么要做
  - 该 helper 只负责把 `trader_types` 输入规范化为生成目标列表：`None / [] / default / ""` 对应 default 目标，重复 trader 去重。它不生成订单、不决定资金或仓位、不影响 risk hard limits、governance cap、Team Signals 或 Position Sizing。放到 shared 后，`_generate.py` 少承担一段输入壳层细节。
- 做完如何判断有没有用
  - 旧的 `gen._resolve_plan_generation_targets` 仍可调用；
  - 单测确认旧入口真实指向 `trading_plan_generation_shared.py`；
  - `None / [] / default / "" / duplicate trader` 的解析口径不变；
  - Docker/app 目标 ruff 与相关 pytest 通过。

- 影响面结论
  - 数据源：无新增数据源；只读取当前函数入参 `trader_types`。
  - 消费者：`generate_trading_plan_for_date` 的 default / per-trader 目标循环、相关单测；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：正式订单、资金、仓位、risk hard limits、governance cap 生效、team signals 正常路径、position sizing 正常路径、模型产物、latest/history/manifest、写盘路径均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：target helper / metadata 兼容窄测 `2 passed, 38 deselected`。
  - Docker/app：交易生成固定目标回归 `49 passed`。

### `generate.py` runtime config lookup 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `_get_runtime_trading_plan_generation_config` 的实现下沉到已有 `trading_plan_generation_shared.py`，并在 `_generate.py` 保留旧同名别名。
- 为什么要做
  - 该 helper 只负责读取 explicit invocation override、direct config key 与 `trading_plan_generation.*` prefixed config key；它不决定 position sizing / exit policy 是否执行、不计算仓位、不生成订单、不改变 risk hard limits、governance cap 或 Team Signals。下沉后 `_generate.py` 少维护一段配置读取壳，避免继续在主流程文件里累积本地 config helper。
- 做完如何判断有没有用
  - `trading_plan_generation_service_generate._get_runtime_trading_plan_generation_config` 仍可调用；
  - 单测确认旧入口真实指向 `trading_plan_generation_shared.get_runtime_trading_plan_generation_config`；
  - explicit override 优先、direct key 次之、prefixed key 兜底的读取顺序不变；
  - Docker/app 目标 ruff 与配置读取 / position sizing 窄测通过。

- 影响面结论
  - 数据源：无新增数据源；仍只读取函数入参 `cfg` 与 `config.unified_config_v2.get_config_value`。
  - 消费者：position sizing / rebalance scheduler / exit policy 的 apply-mode 与配置参数读取；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：订单构建、资金、仓位计算、risk hard limits、governance cap、Team Signals、Position Sizing 正常路径、latest/history/manifest、模型产物、调度入口均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_config_ssot.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：runtime config / position sizing 窄测 `1 passed, 51 deselected`。
  - Docker/app：交易生成固定目标回归 `102 passed`。
  - `git diff --check -- zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py zservices/trading/trading_plan_generation_shared.py tests/unit/zservices/test_trading_plan_generation_config_ssot.py docs/tech_debt_governance.md` passed。

### `generate.py` account recovery evidence 只读装载下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `_load_recent_account_recovery_evidence` 的实现下沉到已有 `trading_plan_generation_shared.py`，并在 `_generate.py` 保留旧同名别名。
- 为什么要做
  - 该 helper 只读取 `runtime_data/accounting/account_snapshot_history/*_account_snapshot.json` 与 `account_config.risk_inputs`，组装 account recovery evidence；它不修改 `risk_hard_limits`、不决定买入权限、不计算仓位、不生成订单、不改变 reentry governance 分层。下沉后 `_generate.py` 少维护一段 facts-only evidence 读取细节，重入治理的行为逻辑仍停留在原函数内。
- 做完如何判断有没有用
  - `trading_plan_generation_service_generate._load_recent_account_recovery_evidence` 仍可调用；
  - 单测确认旧入口真实指向 `trading_plan_generation_shared.load_recent_account_recovery_evidence`；
  - rebound / rows_used / latest_as_of_date / positions_symbol_count / sources 等字段保持不变；
  - Docker/app 目标 ruff 与 reentry governance 相关测试通过。

- 影响面结论
  - 数据源：无新增数据源；仍只读 account snapshot history 与当前 `account_config.risk_inputs`。
  - 消费者：`_apply_reentry_governance_to_risk_hard_limits` 的 `account_recovery` evidence；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：reentry governance 阶段判断、买入权限、effective position limit、risk hard limits、订单构建、资金、仓位、Team Signals、Position Sizing 正常路径、latest/history/manifest、模型产物、调度入口均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_reentry_governance.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：account recovery / reentry governance 窄测 `8 passed`。
  - Docker/app：交易生成固定目标回归 `110 passed`。
  - `git diff --check -- zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py zservices/trading/trading_plan_generation_shared.py tests/unit/zservices/test_trading_plan_generation_reentry_governance.py docs/tech_debt_governance.md` passed。

### `generate.py` sector reentry evidence 只读装载下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `_load_sector_reentry_evidence_from_snapshot` 的实现下沉到已有 `trading_plan_generation_shared.py`，并在 `_generate.py` 保留旧同名别名。
- 为什么要做
  - 该 helper 只读取 stock selection snapshot 里的 `diagnostics.sector_features`，计算 coverage / turnover / nonzero 三类比例并返回 sector recovery evidence；它不修改 `risk_hard_limits`、不决定买入权限、不计算仓位、不生成订单、不改变 reentry governance 分层。下沉后 `_generate.py` 少维护一段 facts-only evidence 聚合逻辑。
- 做完如何判断有没有用
  - `trading_plan_generation_service_generate._load_sector_reentry_evidence_from_snapshot` 仍可调用；
  - 单测确认旧入口真实指向 `trading_plan_generation_shared.load_sector_reentry_evidence_from_snapshot`；
  - default trader 聚合、coverage_ratio / turnover_ratio / nonzero_ratio、tier / reason 字段保持不变；
  - Docker/app 目标 ruff 与 reentry governance 相关测试通过。

- 影响面结论
  - 数据源：无新增数据源；仍只读当前 stock selection snapshot。
  - 消费者：`_apply_reentry_governance_to_risk_hard_limits` 的 `sector_recovery` evidence；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：reentry governance 阶段判断、买入权限、effective position limit、risk hard limits、订单构建、资金、仓位、Team Signals、Position Sizing 正常路径、latest/history/manifest、模型产物、调度入口均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_reentry_governance.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：account/sector recovery / reentry governance 窄测 `9 passed`。
  - Docker/app：交易生成固定目标回归 `111 passed`。
  - `git diff --check -- zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py zservices/trading/trading_plan_generation_shared.py tests/unit/zservices/test_trading_plan_generation_reentry_governance.py docs/tech_debt_governance.md` passed。

### `generate.py` numeric / snapshot / timestamp 壳 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `_safe_float`、`_positive_min`、`_snapshot_positions_symbol_count`、`_utc_now_iso` 下沉到已有 `trading_plan_generation_shared.py`，并在 `_generate.py` 保留旧下划线别名。
- 为什么要做
  - 这批 helper 只负责 facts-only evidence / metadata 读取时的数值兜底、持仓 symbol 计数和 UTC 时间戳壳，不生成订单、不计算仓位、不改变 risk hard limits、governance cap、Team Signals 或 Position Sizing 正常路径。放到 shared 后，`_generate.py` 少维护一段通用壳层逻辑，后续事实读板口径更容易复用和测试。
- 做完如何判断有没有用
  - `_generate.py` 调用点保持 `_safe_float / _positive_min / _snapshot_positions_symbol_count / _utc_now_iso` 原名，旧 import/monkeypatch surface 不变；
  - shared 单测锁定旧语义：非法数值走默认值、只取正数最小值、positions dict 中正数和不可解析值的计数口径保持不变，UTC 时间戳保留 timezone 且去掉 microsecond；
  - Docker/app 目标 ruff 与交易生成目标回归通过。

- 影响面结论
  - 数据源：无变化；仍只读取既有 account snapshot / account_config facts。
  - 消费者：recent account recovery / reentry governance facts-only evidence、交易计划 diagnostics / metadata、相关单测；不影响正式订单、资金、仓位、latest/history/manifest、模型产物或调度入口。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/trading/test_trading_plan_generation_shared_plan_file_semantics.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：交易生成目标回归 `50 passed`。

### `generate.py` canonical default team plan 判断壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `_is_canonical_default_team_plan` 下沉到已有 `trading_plan_generation_shared.py`，并在 `_generate.py` 保留旧下划线别名。
- 为什么要做
  - 该 helper 只判断 `trader_type is None` 或文本为 `default` 时是否属于正式默认团队计划分支；它不生成订单、不计算仓位、不读写 registry、不改变 `risk_hard_limits`、governance cap、Team Signals 或 Position Sizing 正常路径。放到 shared 后，`_generate.py` 少维护一个通用判断壳，旧 import/monkeypatch surface 不变。
- 做完如何判断有没有用
  - `_generate.py` 调用点保持 `_is_canonical_default_team_plan` 原名；
  - 单测确认旧入口真实指向 `trading_plan_generation_shared.is_canonical_default_team_plan`；
  - `None / default / " default " / "" / stable` 的判断口径保持不变；
  - Docker/app 目标 ruff 与交易生成目标回归通过。

- 影响面结论
  - 数据源：无变化；只读取当前函数入参 `trader_type`。
  - 消费者：`generate_trading_plan_for_date` 的 default / per-trader 分支判断、canonical order builder 输入构造前置判断、相关单测；不影响正式订单、资金、仓位、latest/history/manifest、模型产物或调度入口。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py`、`tests/unit/zservices/trading/test_trading_plan_generation_shared_plan_file_semantics.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：canonical default team plan 窄测 `3 passed, 43 deselected`。
  - Docker/app：交易生成目标回归 `52 passed`。

### `generate.py` 剩余暂停区只读复核（2026-06-20，北京时间）

- 我们想做什么
  - 对 `trading_plan_generation_service_generate.py` 现存剩余块做只读边界复核，明确哪些对象已经不再属于低风险壳逻辑，后续不得为了降行数继续机械下沉。
- 为什么要做
  - 当前 `_generate.py` 已从三千行级别降到 `1446` 行；剩余顶层函数已收敛到 10 个，分别连接 risk hard limits、reentry governance、TradingPolicy、Position Sizing、ExitPolicy、order builder 与主生成流程。继续拆这些块会从“解释壳整理”进入“正式交易行为改动”，必须升级为高风险任务。
- 当前暂停区
  - reentry governance 裁决本体：
    - `_apply_reentry_governance_to_risk_hard_limits`
    - 暂停原因：会改变买入权限、分层 cap 与 `risk_hard_limits.evidence` 解释，可能影响正式是否允许重入。
    - 已处理例外：`_load_recent_account_recovery_evidence`、`_load_sector_reentry_evidence_from_snapshot`、`_evaluate_market_recovery_evidence` 已作为 facts-only evidence helper 下沉到 shared；不改变 reentry 阶段判断。
  - risk hard limits / trade permissions / risk context：
    - `_get_shared_risk_manager`
    - `_resolve_base_risk_hard_limits`
    - `_resolve_per_name_cap_from_risk_hard_limits`
    - 暂停原因：直接关系正式风控裁决、RiskManager 实例、是否阻断全部订单、单名仓位上限和诊断一致性。
    - 已处理例外：`_risk_trade_permissions`、`_risk_blocks_all_order_building` 已下沉为 diagnostics/effective-limits 读取壳；`_attach_risk_context_to_plan_diagnostics` 已下沉到 facts-only diagnostics。
  - trading policy / market regime / policy closes：
    - `_resolve_market_regime_evidence_for_trading_policy`
    - `_try_build_policy_closes_by_symbol`
    - `_apply_trading_policy_to_canonical_default_team_signals`
    - 暂停原因：会影响持仓 close、买卖动作过滤、市场状态输入和默认团队计划的策略执行。
    - 已处理例外：`_extract_cost_price_by_symbol_from_account_config` 已作为纯 account_config 字段提取 helper 下沉到 shared；不改变 trading policy 行为。
  - position sizing / exit policy：
    - `_apply_position_sizing_and_exit_policy_to_canonical_default_team_signals`
    - 暂停原因：连接仓位大小、exit policy、apply mode、position sizing diagnostics；任何拆分都要证明仓位输出完全等价。
  - canonical order builder / executable orders：
    - `_build_canonical_order_builder_plan_inputs`
    - `generate_trading_plan_for_date` 内 canonical order builder、governed order builder、held_add experiment order builder 调用段。
    - 暂停原因：连接 seat state、risk hard limits、订单一手规则、订单为空时的正式 reason；不属于低风险壳。
  - 主函数主体：
    - `generate_trading_plan_for_date`
    - 暂停原因：当前仍承担正式计划分支编排、artifact 写盘顺序、diagnostics 聚合、governed/held_add 分支；若拆，需要先做生产者/消费者/产物路径/回滚方式完整影响面分析。
- 本轮额外确认
  - `tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 已补文档覆盖测试：当前 `_generate.py` allowlist 函数必须逐项出现在本暂停区说明中。
  - `_HELD_ACTION_FORMAL_CANDIDATE_EVIDENCE_LAST`、`_HELD_ACTION_SAME_DIRECTION_ASSIST_APPLY_CANDIDATE_COMPARE_LAST`、`_HELD_ACTION_H3_INDEPENDENT_OVERRIDE_READINESS_LAST`、`_PROMOTION_EVIDENCE_LAST` 仍由 `trading_plan_generation_service_held_action_helpers.py` 通过 `configure_main_module` 使用；不是无消费者常量，不删除。
  - `_write_generated_plan_artifacts`、`_write_official_plan_outputs`、`_write_plan_json` 已是 shared helper 别名，并有写盘顺序/official 输出测试保护；继续迁移会触碰正式 artifact 写盘链，本轮不动。
- 后续若要继续治理的前置条件
  - 必须先列清生产者、消费者、正式 artifact 路径、latest/history/manifest 是否受影响；
  - 必须准备 before/after plan artifact 对比样本，至少覆盖 default、per-trader、risk-blocked、no-orders、governed、held_add 分支；
  - 必须跑 Docker/app 交易生成目标回归，并按候选扩大到正式计划 artifact/contract 相关测试；
  - 若候选会改变订单、资金、仓位、`risk_hard_limits`、governance cap、Team Signals 正常路径或 Position Sizing 正常路径，停止本轮低风险治理，改为高风险设计任务。
- 本轮验证结果
  - Docker/app：target ruff passed。
  - Docker/app：`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 为 `70 passed`。
  - Docker/app：target diff-check passed。
  - 不改生产代码、配置、schema、latest/history/manifest、模型产物或调度入口。

### `team_signals.py` 剩余暂停区只读复核（2026-06-20，北京时间）

- 我们想做什么
  - 对 `trading_plan_generation_service_team_signals.py` 做只读边界复核，明确哪些函数已经进入 Team Signals 正常融合路径，后续不得为了降行数继续机械下沉。
- 为什么要做
  - 当前文件已经把训练充分性、shadow 验收、promotion 与 offline eval 读板类 helper 下沉到 `trading_plan_generation_service_team_signals_verify.py`，主文件顶部保留旧下划线代理壳以维持测试与私有 import surface。剩余主体仍连接 trader signals、arbitration weights、owner/supporting traders、seat ownership、RL metadata 透传、sell/reduce/keep/buy 融合和最终 team signals 输出；继续拆这些块会进入正式 Team Signals 决策语义。
- 当前暂停区
  - verify/readout 代理壳：
    - `_verify_module`
    - `_load_team_learned_fields_verify_summary`
    - `_attach_phase25_observation_context`
    - `_extract_phase25_observation_note`
    - `_append_business_note`
    - `_build_phase25_verify_business_readout`
    - `_load_team_promotion_verify_summary`
    - `_build_promotion_verify_readout`
    - `_load_team_training_sufficiency_summary`
    - `_build_training_sufficiency_readout`
    - `_build_verify_business_readout_from_counts`
    - `_read_json_dict`
    - 暂停原因：真实实现已在 `team_signals_verify.py`；这些函数只是兼容代理壳。后续可删除或改名前必须先确认无测试/旧私有 import surface 依赖。
  - facts-only 统计 / readout 组装：
    - `_quantile_nearest_rank`
    - `_raw_strength_stats_from_signals`
    - `_aggregate_team_learned_fields_summary`
    - `_build_offline_eval_verify_readout`
    - `_trader_held_add_label`
    - `_load_trader_c2_gate_snapshot`
    - `_resolve_promotion_evidence_path_from_offline_eval`
    - `_resolve_trader_c2_gate_readout`
    - `_build_trader_held_add_compare_note`
    - `_build_offline_eval_trader_verify_readout`
    - `_extract_trader_bucket_contract_context`
    - `_extract_trader_action_space_context`
    - `_extract_trader_optimization_context`
    - `_build_d1_v2_gate_context`
    - `_load_team_offline_eval_verify_summary`
    - `_load_team_phase25_verify_summary`
    - `_extract_trader_rl_serving_context`
    - `_build_trader_rl_serving_summary`
    - 暂停原因：这些函数大多 facts-only，但多处与 P2.5 / offline eval / promotion / D1-V2 读板契约相连；若继续迁移，必须先确认 `team_signals_verify.py` 是否能承接且不破坏旧 monkeypatch/import surface。
  - Team Signals 正常融合路径：
    - `_is_rank_based_effective_score_signal`
    - `_resolve_team_behavior_strength`
    - `_resolve_team_policy_entry_score`
    - `_pick_owner_and_supporting_traders`
    - `_build_seat_ownership_summary`
    - `_copy_rl_owner_metadata`
    - `_ensure_team_local_intent_for_owner_action`
    - `_build_team_signals_from_trader_models`
    - 暂停原因：这些函数直接影响 owner/supporting trader、raw_strength/effective score、sell/reduce/keep/buy 融合、目标仓位意图、RL metadata 透传和最终 team signals 输出；不属于低风险壳。
- 本轮额外确认
  - `tests/unit/zservices/trading/test_trading_plan_generation_team_signals_boundary.py` 已补顶层函数 allowlist 与文档覆盖测试，防止新业务 helper 继续回流到 `team_signals.py`。
  - 后续若要继续治理，应优先从 readout/verify 代理壳做消费者迁移评估；涉及 `_build_team_signals_from_trader_models`、owner/supporting trader、signal_action、target_position 或 local intent 字段时，必须升级为高风险任务。
- 本轮验证结果
  - Docker/app：target ruff passed。
  - Docker/app：`tests/unit/zservices/trading/test_trading_plan_generation_team_signals_boundary.py` 为 `2 passed`。
  - Docker/app：target diff-check passed。
  - 不改生产代码、配置、schema、latest/history/manifest、模型产物或调度入口。

### `position_sizing.py` 剩余暂停区只读复核（2026-06-20，北京时间）

- 我们想做什么
  - 对 `trading_plan_generation_service_position_sizing.py` 做只读边界复核，明确哪些函数已经进入正式仓位 cap / shrink / fail-closed 语义，后续不得为了降行数继续机械下沉。
- 为什么要做
  - 当前文件直接承接 `TradingPlanGenerationService` 的 Position Sizing wrapper 与 `position_sizing_mode_offline_compare_service`，并被大量仓位语义测试覆盖。主函数 `_apply_position_sizing_to_signals` 会读 volatility evidence、mode policy、score-return calibration、posterior、market regime cap、learning intent shadow trace，并在 enforce 模式改写 `target_position`。这些都不是普通 readout 壳。
- 当前暂停区
  - 基础数值 / 读取工具：
    - `_median`
    - `_try_float`
    - `_clamp01`
    - `_load_json_dict`
    - 暂停原因：这些是仓位计算链共用基础函数；若迁移，必须先确认 monkeypatch/import surface 与异常降级语义不变。
  - market breadth / stock price overlay evidence：
    - `_score_threshold_for_overlay_exposure`
    - `_load_market_breadth_overlay_fact`
    - `_stock_daily_paths_until`
    - `_load_price_overlay_facts`
    - `_price_overlay_flags`
    - `_apply_sizing_overlay_v0`
    - 暂停原因：虽然带有 facts/readout 字段，但会参与 `bayes_kelly_sizing_overlay_v0` 的 cap/scale/cash_cap 决策；不能按普通 diagnostics helper 低风险拆。
  - learning intent 只读 trace / governed apply guard：
    - `_strength_explanation_contract_from_signal`
    - `_learning_intent_candidate_readonly_trace_from_signal`
    - `_learning_intent_independent_shadow_trace_from_signal`
    - `_learning_intent_successor_outputs_from_signal`
    - `_learning_intent_governed_apply_guard`
    - `_should_allow_scoped_new_buy_entry_guard_relaxation`
    - 暂停原因：这些函数既输出 diagnostics，也承担“不让 shadow / successor intent 接管正式 target_position”的硬边界；继续迁移必须先确认正式字段、legacy 字段删除、guard reason 和 no-behavior-change 语义不变。
  - market regime cap：
    - `_load_index_close_rows`
    - `_market_regime_return_before_asof`
    - `_resolve_market_regime_position_cap`
    - `resolve_market_regime_position_cap_for_trading_policy`
    - 暂停原因：这组函数给 Position Sizing 与 TradingPolicy 共用同一份 market-regime cap 事实；改动会影响正式单票 cap、TradingPolicy 早期风险读法和缺失数据 fail-closed 行为。
  - Bayes / calibration / posterior 分桶：
    - `_bucket_id`
    - `_find_bucket`
    - `_bucket_shrink_from_expected_p10`
    - `_select_bayes_edge_horizon`
    - 暂停原因：这些函数决定 calibration bucket、posterior horizon 和 shrink 因子；迁移错误会直接改变仓位收缩和 diagnostics 解释。
  - Position Sizing 正常 apply 路径：
    - `_apply_position_sizing_to_signals`
    - 暂停原因：这是正式仓位主入口，会在 enforce 模式改写 `target_position`，并处理 auto policy、candidate mode block、market regime overlay、Bayes degrade、volatility cap 和 per-symbol diagnostics；不属于低风险壳。
- 本轮额外确认
  - `tests/unit/zservices/trading/test_trading_plan_generation_position_sizing_boundary.py` 已补顶层函数 allowlist 与文档覆盖测试，防止新业务 helper 继续回流到 `position_sizing.py`。
  - 现有 `tests/unit/zservices/test_downstream_module_inventory_guard.py` 已限制 `_apply_position_sizing_to_signals` 的生产消费面：只能在 canonical wrapper、offline compare service 和本模块内部出现；本轮不改消费者。
  - 后续若要继续治理，应优先找不参与 `target_position`、cap、posterior shrink、market regime cap、mode policy 或 learning-intent guard 的纯 readout 壳；涉及上述任一项必须升级为高风险任务。
- 本轮验证结果
  - Docker/app：target ruff passed。
  - Docker/app：`tests/unit/zservices/trading/test_trading_plan_generation_position_sizing_boundary.py` 为 `2 passed`。
  - Docker/app：target diff-check passed。
  - 不改生产代码、配置、schema、latest/history/manifest、模型产物或调度入口。

### `generate.py` team exposure / seat budget 诊断壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 default team 计划中 `team_account_exposure` 与 `team_seat_budget` 诊断附加壳下沉到已有 `trading_plan_generation_service_team_diagnostics.py`，并在 `_generate.py` 保留旧下划线入口。
- 为什么要做
  - 这段逻辑只负责在既有调用时机把 `build_and_persist_team_account_exposure_snapshot` 与 `build_and_persist_team_seat_budget_snapshot` 的结果挂到 `plan_diagnostics`，并在异常时写入既有 error diagnostic。它不生成订单、不计算仓位、不改变 `risk_hard_limits`、governance cap、Team Signals 或 Position Sizing 正常路径；但因为底层服务会写 `team_*_last/history`，本次只做原样壳下沉，不改产物路径和写盘语义。
- 做完如何判断有没有用
  - `_generate.py` 调用点保持 `_attach_team_account_exposure_and_seat_budget_diagnostics` 旧入口；
  - 单测确认旧入口真实指向 `trading_plan_generation_service_team_diagnostics`；
  - 单测确认 default team 分支仍按 `per_trader` 推导 budget trader types，并把 exposure 结果传给 budget；
  - Docker/app 目标 ruff 与交易生成目标回归通过。

- 影响面结论
  - 数据源：无新增；仍读取既有 `account_config`、`signals_list`、`risk_hard_limits` 与底层 team exposure / seat budget 服务。
  - 生产者：底层 `team_account_exposure_service.py`、`team_seat_budget_snapshot_service.py` 不变；本次只移动调用壳。
  - 消费者：交易计划 `diagnostics.team_account_exposure`、`diagnostics.team_seat_budget`、seat state snapshot 输入构造、离线评估/读板摘要；字段名、路径和写盘顺序不变。
  - 确认不受影响：正式订单、资金、仓位、`risk_hard_limits` 裁决、governance cap 生效、Team Signals 正常路径、Position Sizing 正常路径、模型产物、latest/history/manifest 与调度入口均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_service_team_diagnostics.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：交易生成目标回归 `63 passed`。

### `generate.py` governed cap fallback 判断壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `governance.cap_factor` 的容错读取和 “是否生成 governed artifact” 判断下沉到已有 `trading_plan_generation_shared.py`，并在 `_generate.py` 保留旧下划线入口。
- 为什么要做
  - 这段逻辑只做 `cap_factor` 字段读取 fallback：`None` 或非法值回到 `1.0`，只有 `0 < cap < 1` 才生成 governed artifact。它不计算新订单、不改仓位缩放、不改变 `risk_hard_limits`、governance cap 来源、Team Signals、Position Sizing 正常路径或写盘 helper；真正 governed 订单构建仍留在主函数暂停区。
- 做完如何判断有没有用
  - `_generate.py` 调用点保持 `_resolve_governance_cap_factor` 与 `_should_build_governed_plan_artifact` 旧入口；
  - 单测确认旧入口真实指向 `trading_plan_generation_shared`；
  - 单测覆盖 `None / 0.8 / "0.25" / 1.0 / 0.0 / "bad"` 的 fallback 与 governed 判断；
  - Docker/app 目标 ruff 与交易生成目标回归通过。

- 影响面结论
  - 数据源：无；只读取函数入参 `governance`。
  - 消费者：`generate_trading_plan_for_date` 中 governed artifact 分支前置判断、相关 helper 单测；不影响正式订单、资金、仓位、latest/history/manifest、模型产物或调度入口。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/trading/test_trading_plan_generation_shared_plan_file_semantics.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：交易生成相关目标回归 `69 passed`。

### `run_stock_selector_quality_repair.py` feature scope hypothesis 报告壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_build_feature_scope_hypothesis_by_trader` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本继续通过旧同名入口暴露。
- 为什么要做
  - 该 helper 只根据已解析的 raw/effective feature scope spec 组装 `feature_scope_hypothesis_by_trader` 报告字段，包括 `scope_id / fit_reason / expected_money_improvement / risk_guardrail`；它不解析 CLI、不跑 paired-control、不决定 retrain/adopt、不改 factor matrix、不读写 selector registry、manifest/latest/history。放到 flow helper 后，CLI 主脚本少维护一段 report payload 壳。
- 做完如何判断有没有用
  - 旧的 `repair_tool._build_feature_scope_hypothesis_by_trader` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers._build_feature_scope_hypothesis_by_trader`；
  - effective scope_id 优先、说明字段来自 raw scope 的语义不变；
  - Docker/app 目标 ruff 与 selector repair 固定目标回归通过。

- 影响面结论
  - 数据源：无；只读取函数入参。
  - 消费者：selector repair report 的 `experiment_accounting.feature_scope_hypothesis_by_trader` 读板；旧 CLI/helper import surface 保持。
  - 确认不受影响：paired-control 结果、acceptance/adopt readiness、factor matrix、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：feature scope / domain note 窄测 `2 passed, 23 deselected`。
  - Docker/app：selector repair 固定目标回归 `69 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_flow_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py` passed。

### `run_stock_selector_quality_repair.py` experiment accounting domain note 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_build_experiment_accounting_domain_note` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本继续通过旧同名入口暴露。
- 为什么要做
  - 该 helper 只根据是否存在 label-domain delta、factor-domain delta 和 research-only label 类型，返回 `experiment_domain` 与报告说明文案；它不改变 paired-control 比较、不决定 retrain/adopt、不改 factor matrix、不读写 selector registry、manifest/latest/history。放到 flow helper 后，CLI 主脚本少维护一段 report/accounting 文案分类壳。
- 做完如何判断有没有用
  - 旧的 `repair_tool._build_experiment_accounting_domain_note` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers._build_experiment_accounting_domain_note`；
  - baseline、label、research-only label、factor、mixed 五类分类语义不变；
  - Docker/app 目标 ruff 与 selector repair 固定目标回归通过。

- 影响面结论
  - 数据源：无；只读取函数入参。
  - 消费者：selector repair report 的 `experiment_accounting.experiment_domain / accounting_note` 读板；旧 CLI/helper import surface 保持。
  - 确认不受影响：paired-control 结果、acceptance/adopt readiness、factor matrix、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：experiment accounting / paths 窄测 `3 passed, 21 deselected`。
  - Docker/app：selector repair 固定目标回归 `68 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_flow_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py` passed。

### `run_stock_selector_quality_repair.py` experiment accounting change items 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_build_experiment_accounting_change_items` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本继续通过旧同名入口暴露。
- 为什么要做
  - 该 helper 只根据已解析的 label / factor / scope / feature-set 输入组装 `experiment_accounting.change_items` 报告列表；它不解析 CLI、不跑 paired-control、不决定 retrain/adopt、不改 factor matrix、不写 selector registry、manifest/latest/history。放到 flow helper 后，CLI 主脚本少维护一段 report payload 壳。
- 做完如何判断有没有用
  - 旧的 `repair_tool._build_experiment_accounting_change_items` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers._build_experiment_accounting_change_items`；
  - label experiment、manual label adjustment、global factor adjustment、per-trader scope adjustment、feature scope preset、candidate feature set 六类 change item 字段不变；
  - Docker/app 目标 ruff 与 selector repair 固定目标回归通过。

- 影响面结论
  - 数据源：无；只读取函数入参。
  - 消费者：selector repair report 的 `experiment_accounting.change_items` 读板；旧 CLI/helper import surface 保持。
  - 确认不受影响：paired-control 结果、acceptance/adopt readiness、factor matrix、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：experiment accounting change items / feature scope / domain note 窄测 `3 passed, 23 deselected`。
  - Docker/app：selector repair 固定目标回归 `70 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_flow_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py docs/tech_debt_governance.md` passed。

### `run_stock_selector_quality_repair.py` experiment accounting 报告壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_build_experiment_accounting` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本继续通过旧同名入口暴露。
- 为什么要做
  - 该 helper 只根据已解析的 label domain、feature scope、feature set、排除因子输入组装 `experiment_accounting` 报告字段；它不解析 CLI、不跑 paired-control、不决定 retrain/adopt、不改 factor matrix、不写 selector registry、manifest/latest/history。下沉后，CLI 主脚本少维护一段 report payload 聚合壳。
- 做完如何判断有没有用
  - 旧的 `repair_tool._build_experiment_accounting` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers._build_experiment_accounting`；
  - `experiment_domain / label_domain_experiment / research_only_label_domain_experiment / feature_delta_summary / feature_scope_hypothesis_by_trader / change_items` 等关键字段不变；
  - Docker/app 目标 ruff 与 selector repair 固定目标回归通过。

- 影响面结论
  - 数据源：无；只读取函数入参。
  - 消费者：selector repair report 的 `experiment_accounting` 读板；旧 CLI/helper import surface 保持。
  - 确认不受影响：paired-control 结果、acceptance/adopt readiness、priority repair plan、factor matrix、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：experiment accounting 窄测 `2 passed, 25 deselected`。
  - Docker/app：selector repair 固定目标回归 `71 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_flow_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py docs/tech_debt_governance.md` passed。

### `run_stock_selector_quality_repair.py` runtime paths 映射壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_resolve_paths` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本继续通过旧同名入口暴露。
- 为什么要做
  - 该 helper 只根据 `runtime_dir` 返回质量快照、周报、factor governance、promotion evidence、rootcause、repair last/history、recent success index 和 factor matrix 的固定路径字典；它不创建目录、不读写文件、不改变 last/history 写入时机、不触发 retrain/adopt、不修改 selector registry 或 manifest/latest/history。放到 flow helper 后，CLI 主脚本少维护一段路径映射壳。
- 做完如何判断有没有用
  - 旧的 `repair_tool._resolve_paths` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers._resolve_paths`；
  - `quality / repair_last / repair_history / recent_success_index / factor_matrix` 关键路径名不变；
  - Docker/app 目标 ruff 与 selector repair 固定目标回归通过。

- 影响面结论
  - 数据源：无；只读取函数入参 `runtime_dir`。
  - 消费者：selector repair context payload loading、report persistence、recent success index、factor matrix update；旧 CLI/helper import surface 保持。
  - 确认不受影响：实际 JSON 读取、report last/history 写入、factor matrix 写入、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径和 paired-control 语义均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：paths/cache helper 窄测 `3 passed, 20 deselected`。
  - Docker/app：selector repair 固定目标回归 `67 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_flow_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py` passed。

### `run_stock_selector_quality_repair.py` shared dataset cache 候选目录壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_build_shared_dataset_cache_dir_candidates` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本继续通过旧同名入口暴露。
- 为什么要做
  - 该 helper 只根据 `pruned_run_ids / kept_run_id_set / shared_dataset_cache_root` 生成候选 cache 目录路径；它不 resolve 路径、不判断目录是否在安全根内、不删除目录、不改变 paired-control retention 规则、不读写 selector registry、manifest/latest/history，也不触发 retrain/adopt。放到 flow helper 后，CLI 主脚本少维护一段路径候选壳。
- 做完如何判断有没有用
  - 旧的 `repair_tool._build_shared_dataset_cache_dir_candidates` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers._build_shared_dataset_cache_dir_candidates`；
  - 重复 run id 去重、kept run 跳过和 `_safe_path_segment` 路径片段语义不变；
  - Docker/app 目标 ruff 与 selector repair 固定目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参。
  - 消费者：paired-control history retention 中 shared dataset cache 候选目录列表；旧 CLI/helper import surface 保持。
  - 确认不受影响：实际目录删除安全检查、resolve/parents 校验、kept/pruned run 选择、repair history、factor matrix、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：cache root / dir candidates 窄测 `2 passed, 20 deselected`。
  - Docker/app：selector repair 固定目标回归 `66 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_flow_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py` passed。

### `run_stock_selector_quality_repair.py` paired-control cache root 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_paired_control_shared_dataset_cache_root` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本继续通过旧同名入口暴露。
- 为什么要做
  - 该 helper 只负责解析 `STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT` 环境变量和默认 shared dataset cache 根路径；它不删除目录、不决定 pruned run、不改 paired-control retention、不读写 selector registry、不读写 manifest/latest/history、不触发 retrain/adopt。放到 flow helper 后，CLI 主脚本少维护一个路径解析壳。
- 做完如何判断有没有用
  - 旧的 `repair_tool._paired_control_shared_dataset_cache_root` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers._paired_control_shared_dataset_cache_root`；
  - 环境变量 override 仍优先生效；
  - Docker/app 目标 ruff 与 selector repair 固定目标回归通过。

- 影响面结论
  - 数据源：只读取环境变量 `STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT`。
  - 消费者：paired-control history retention 中 shared dataset cache 候选目录解析；旧 CLI/helper import surface 保持。
  - 确认不受影响：实际目录删除安全检查、kept/pruned run 选择、repair history、factor matrix、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：cache root / dir candidates 窄测 `2 passed, 20 deselected`。
  - Docker/app：selector repair 固定目标回归 `66 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_flow_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py` passed。

### `run_stock_selector_quality_repair.py` paired-control retention prune 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 paired-control history retention 相关 `_prune_unreferenced_frozen_snapshots`、`_prune_shared_dataset_cache_dirs_for_runs`、`_prune_paired_control_history` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本继续通过旧同名入口暴露。
- 为什么要做
  - 这组 helper 只执行既有 selector repair 报告写入后的 retention 策略：保留最近 paired-control run，删除超额 history 文件、未被保留报告引用的 frozen snapshot、以及对应 shared dataset cache 目录。本次只做原样搬迁，不改 `keep_run_count`、supported role 判断、路径安全边界、删除条件或 report 字段。
- 做完如何判断有没有用
  - 旧的 `repair_tool._prune_*` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers`；
  - 单测在 pytest 临时目录中验证保留最新 paired run、删除超额 run 的 history / frozen snapshot / shared cache；
  - Docker/app 目标 ruff 与 selector repair 固定目标回归通过。

- 影响面结论
  - 数据源：无新增；仍只读取 selector repair history、quality frozen snapshot 路径和 shared dataset cache 路径。
  - 消费者：selector repair report 的 `paired_control_retention` 字段、旧 CLI/helper import surface；不改变 report schema。
  - 确认不受影响：paired-control 结果、acceptance/adopt readiness、factor matrix 写盘、LGBM retrain、auto adopt、selector registry、manifest/latest/history 语义均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：selector repair 固定目标回归 `52 passed`。
  - Docker/app：diff-check passed，仅有既有 CRLF 提示。

### `run_rl_manual_compat_training.py` screening profile 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 `_build_screening_profile_from_args` 下沉到已有 `tools/rl_manual_compat_runtime_helpers.py`，旧 high-budget 兼容入口仍可通过 `tools/run_rl_high_budget_training.py` 读到同名函数。
- 为什么要做
  - 该 helper 只负责把 CLI 参数转换成 screening 是否 requested / enabled 与一段 profile 摘要；它不生成 schedule、不启动训练子进程、不读取或写入 manifest、不修改 reward/observation/action/training params、不写 registry/latest/history。放到 runtime helper 后，主 CLI 少维护一段参数摘要壳，训练入口继续保持薄编排。
- 做完如何判断有没有用
  - 旧的 `_build_screening_profile_from_args` 仍可从 high-budget 兼容入口导入；
  - 单测确认旧入口真实指向 `rl_manual_compat_runtime_helpers._build_screening_profile_from_args`；
  - requested / enabled / half-configured screening 三类参数语义不变；
  - Docker/app 目标 ruff 与 RL high-budget 固定目标回归通过。

- 影响面结论
  - 数据源：无；只读取当前 `argparse.Namespace`。
  - 消费者：`main()` 中 screening 阶段启用判断、初始 screening summary、旧 high-budget import surface。
  - 确认不受影响：正式训练调度、筛选 schedule 生成、same-pool diagnostic、reward、observation、action、training params、manifest/latest/history、registry 写入、run receipt 和活动任务进度写盘均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：screening/profile 窄测 `5 passed, 44 deselected`。
  - Docker/app：RL high-budget 固定目标回归 `49 passed`。
  - `git diff --check -- tools/run_rl_manual_compat_training.py tools/rl_manual_compat_runtime_helpers.py tests/unit/test_run_rl_high_budget_training.py` passed。

### `run_rl_manual_compat_training.py` screening failure 收口壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 screening stage 失败分支中重复的 “persist report + terminal summary” 收口为 `tools/rl_manual_compat_runtime_helpers.py::_persist_and_print_screening_failure`，旧 high-budget 兼容入口仍可读到同名 helper。
- 为什么要做
  - 这段壳只负责在已生成 screening failure report 后写入 report last/alias，并打印 terminal summary；它不生成 screening schedule、不启动或修改子进程命令、不改变 screening candidate 选择、不读写 manifest、不修改 reward/observation/action/training params、不写 registry/latest/history。
- 做完如何判断有没有用
  - 旧的 `_persist_and_print_screening_failure` 可从 high-budget 兼容入口导入；
  - 单测确认旧入口真实指向 `rl_manual_compat_runtime_helpers`；
  - 单测在 pytest 临时目录中验证 report path、manual last、legacy last 和 terminal summary payload 保持；
  - Docker/app 目标 ruff 与 RL high-budget 固定目标回归通过。

- 影响面结论
  - 数据源：无；只读取已构造好的 `report/status/reason/bid`。
  - 消费者：screening stage 失败分支、terminal summary、manual compat report last、旧 high-budget import surface。
  - 确认不受影响：正式训练调度、screening schedule 写盘、screening subprocess、screening selection、continue overrides、run receipt、progress 写盘、registry 写入、manifest/latest/history、reward、observation、action 和 training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：RL high-budget 固定目标回归 `84 passed`。
  - Docker/app：diff-check passed，仅有既有 CRLF 提示。

### `run_rl_manual_compat_training.py` repeat-search 诊断壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 `_build_pass_search_signature` 与 `_build_search_reuse_diagnostics` 下沉到已有 `tools/rl_manual_compat_runtime_helpers.py`，旧 high-budget 兼容入口仍可通过 `tools/run_rl_high_budget_training.py` 读到同名函数。
- 为什么要做
  - 这两个 helper 只负责把 pass 级搜索签名映射到已有 repeat-search 公共诊断口径，并把重复签名结果转回 high-budget report 字段；它们不生成 schedule、不启动训练子进程、不读取或写入 manifest、不修改 reward/observation/action/training params、不写 registry/latest/history。放到 runtime helper 后，主 CLI 少维护一段 facts-only 诊断壳。
- 做完如何判断有没有用
  - 旧的 `_build_pass_search_signature / _build_search_reuse_diagnostics` 仍可从 high-budget 兼容入口导入；
  - 单测确认旧入口真实指向 `rl_manual_compat_runtime_helpers` 中的同名函数；
  - `pass_seed / continue_override_artifacts / signature_key` 与 duplicate signature 字段保持不变；
  - Docker/app 目标 ruff 与 RL high-budget 固定目标回归通过。

- 影响面结论
  - 数据源：无；只读取函数入参 `continue_overrides` 与 `pass_reports`。
  - 消费者：high-budget pass report 的 `search_signature` 与最终 report 的 `search_reuse_diagnostics`；旧 high-budget import surface 保持。
  - 确认不受影响：正式训练调度、筛选 schedule 生成、same-pool diagnostic 执行、child training subprocess、reward、observation、action、training params、manifest/latest/history、registry 写入、run receipt 和活动任务进度写盘均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：repeat-search 诊断窄测 `2 passed, 48 deselected`。
  - Docker/app：RL high-budget 固定目标回归 `50 passed`。
  - `git diff --check -- tools/run_rl_manual_compat_training.py tools/rl_manual_compat_runtime_helpers.py tests/unit/test_run_rl_high_budget_training.py docs/tech_debt_governance.md` passed。

### `run_rl_manual_compat_training.py` pass report / execution summary 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 `_build_high_budget_pass_report_entry` 与 `_build_high_budget_final_execution_summary` 下沉到已有 `tools/rl_manual_compat_runtime_helpers.py`，旧 high-budget 兼容入口仍可读到相关报告 helper。
- 为什么要做
  - 这两个 helper 只负责组装 high-budget pass report 与最终 execution summary；它们不生成 schedule、不启动训练子进程、不读取或写入 manifest、不修改 reward/observation/action/training params、不写 registry/latest/history。下沉后主 CLI 少维护一段 facts-only 报告聚合壳。
- 做完如何判断有没有用
  - 旧的 `_build_high_budget_pass_report_entry / _build_high_budget_final_execution_summary` 仍可从 high-budget 兼容入口导入；
  - 单测确认旧入口真实指向 `rl_manual_compat_runtime_helpers` 中的同名函数；
  - pass report 的 `search_signature / execution / inner_batches / traders / non_continue_traders` 字段保持不变；
  - final execution summary 继续按 pass reports 汇总 `wall_seconds`；
  - Docker/app 目标 ruff 与 RL high-budget 固定目标回归通过。

- 影响面结论
  - 数据源：无；只读取函数入参 `batch_obj / pass_reports / final_execution`。
  - 消费者：high-budget report 的 `passes[]` 与最终 `execution` 字段；旧 high-budget import surface 保持。
  - 确认不受影响：正式训练调度、筛选 schedule 生成、same-pool diagnostic 执行、child training subprocess、reward、observation、action、training params、manifest/latest/history、registry 写入、run receipt 和活动任务进度写盘均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：pass report / execution summary 窄测 `4 passed, 48 deselected`。
  - Docker/app：RL high-budget 固定目标回归 `52 passed`。
  - `git diff --check -- tools/run_rl_manual_compat_training.py tools/rl_manual_compat_runtime_helpers.py tests/unit/test_run_rl_high_budget_training.py docs/tech_debt_governance.md` passed。

### `run_rl_manual_compat_training.py` failure report 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 `_build_high_budget_pass_failure_report` 与 `_build_high_budget_preflight_block_report` 下沉到已有 `tools/rl_manual_compat_runtime_helpers.py`，旧 high-budget 兼容入口仍可读到相关 failure report helper。
- 为什么要做
  - 这两个 helper 只负责组装 high-budget pass 失败报告与 preflight blocked 报告；它们不生成 schedule、不启动训练子进程、不读取或写入 manifest、不修改 reward/observation/action/training params、不写 registry/latest/history。下沉后主 CLI 少维护一段 facts-only failure report 聚合壳。
- 做完如何判断有没有用
  - 旧的 `_build_high_budget_pass_failure_report / _build_high_budget_preflight_block_report` 仍可从 high-budget 兼容入口导入；
  - 单测确认旧入口真实指向 `rl_manual_compat_runtime_helpers` 中的同名函数；
  - failure report 的 `status / reason / failed_pass_index / passes / execution / inner_batch` 字段保持不变；
  - preflight blocked report 的 `preflight / market_env_daily_facts_preflight / plan_input_consistency_preflight / stock_selection_quality_quickcheck / profile / message / extra_fields` 字段保持不变；
  - Docker/app 目标 ruff 与 RL high-budget 固定目标回归通过。

- 影响面结论
  - 数据源：无；只读取函数入参。
  - 消费者：high-budget report 的 pass failure 与 preflight blocked 报告字段；旧 high-budget import surface 保持。
  - 确认不受影响：正式训练调度、筛选 schedule 生成、same-pool diagnostic 执行、child training subprocess、reward、observation、action、training params、manifest/latest/history、registry 写入、run receipt 和活动任务进度写盘均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：failure/preflight report 窄测 `4 passed, 50 deselected`。
  - Docker/app：RL high-budget 固定目标回归 `54 passed`。
  - `git diff --check -- tools/run_rl_manual_compat_training.py tools/rl_manual_compat_runtime_helpers.py tests/unit/test_run_rl_high_budget_training.py docs/tech_debt_governance.md` passed。

### `run_rl_manual_compat_training.py` success report 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 `_build_high_budget_success_report` 下沉到已有 `tools/rl_manual_compat_runtime_helpers.py`，旧 high-budget 兼容入口仍可读到同名 success report helper。
- 为什么要做
  - 该 helper 只负责组装 high-budget 最终成功报告，复用已下沉的 profile、execution summary、search reuse、training-vs-live 与 acceptance summary helper；它不生成 schedule、不启动训练子进程、不读取或写入 manifest、不修改 reward/observation/action/training params、不写 registry/latest/history。下沉后主 CLI 少维护一段 facts-only 成功报告聚合壳。
- 做完如何判断有没有用
  - 旧的 `_build_high_budget_success_report` 仍可从 high-budget 兼容入口导入；
  - 单测确认旧入口真实指向 `rl_manual_compat_runtime_helpers._build_high_budget_success_report`；
  - success report 的 `profile / execution / passes / search_reuse_diagnostics / training_vs_live_metric_summary / acceptance_summary / continue_source_preflight` 字段保持不变；
  - Docker/app 目标 ruff 与 RL high-budget 固定目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参并生成 `finished_at_utc`。
  - 消费者：high-budget final success report；旧 high-budget import surface 保持。
  - 确认不受影响：正式训练调度、筛选 schedule 生成、same-pool diagnostic 执行、child training subprocess、reward、observation、action、training params、manifest/latest/history、registry 写入、run receipt 和活动任务进度写盘均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：success/failure report 窄测 `3 passed, 52 deselected`。
  - Docker/app：RL high-budget 固定目标回归 `55 passed`。
  - `git diff --check -- tools/run_rl_manual_compat_training.py tools/rl_manual_compat_runtime_helpers.py tests/unit/test_run_rl_high_budget_training.py docs/tech_debt_governance.md` passed。

### `run_rl_manual_compat_training.py` per-trader profile 摘要壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 `_build_per_trader_min_profile_summary` 与最小 profile 字段清单下沉到已有 `tools/rl_manual_compat_runtime_helpers.py`，旧 high-budget 兼容入口仍可读到同名函数。
- 为什么要做
  - 该 helper 只基于已生成 schedule 和正式训练 schedule profile audit 组装 per-trader 最小差异摘要；它不生成 schedule、不启动训练子进程、不写 registry、不改 manifest/latest/history、不改 reward/observation/action/training params。下沉后主 CLI 少承担一段 report payload 解释壳，职责更接近参数解析和编排。
- 做完如何判断有没有用
  - 旧的 `_build_per_trader_min_profile_summary` 仍可从 high-budget 兼容入口导入；
  - 单测确认旧入口真实指向 `rl_manual_compat_runtime_helpers._build_per_trader_min_profile_summary`；
  - `seed_policy / profile_fields / candidate_sampling_fields / differing_fields / shared_fields / by_trader` 字段保持原语义；
  - Docker/app 目标 ruff 与 RL high-budget 固定目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 schedule/traders/base_seed/pass_seed_stride。
  - 消费者：high-budget success report 的 `per_trader_min_profile` 与 `training_schedule_profile_audit`；旧 high-budget import surface 保持。
  - 确认不受影响：正式训练调度、筛选 schedule 生成、same-pool diagnostic 执行、child training subprocess、reward、observation、action、training params、manifest/latest/history、registry 写入、run receipt 和活动任务进度写盘均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：per-trader profile 窄测 `2 passed, 53 deselected`。
  - Docker/app：RL high-budget 固定目标回归 `55 passed`。

### `run_rl_manual_compat_training.py` index daily preflight / MarketEnv cache target 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 `_collect_local_index_daily_coverage`、`_build_index_daily_preflight`、`_collect_market_env_cache_targets` 下沉到已有 `tools/rl_manual_compat_runtime_helpers.py`，旧 high-budget 兼容入口仍可读到同名函数。
- 为什么要做
  - 这三个 helper 只负责长跑开跑前的 facts-only 本地指数快照覆盖检查和 MarketEnv cache target 摘要；它们不生成训练 schedule、不启动训练子进程、不改变 reward/observation/action/training params、不读写 registry、manifest、latest/history 或模型产物。下沉后主 CLI 少承担 preflight/report 细节，更接近参数解析和编排入口。
- 做完如何判断有没有用
  - 旧的 `_collect_local_index_daily_coverage / _build_index_daily_preflight / _collect_market_env_cache_targets` 仍可从 high-budget 兼容入口导入；
  - 单测确认旧入口真实指向 `rl_manual_compat_runtime_helpers`；
  - 本地 `*_index_daily.csv` 日期扫描、as_of_date gap 判断和 schedule 中 `market_env_index_symbol / market_env_lookback_days` 读取口径保持不变；
  - Docker/app 目标 ruff 与 RL high-budget 固定目标回归通过。

- 影响面结论
  - 数据源：只读 `trad_data/unified/raw/index/daily/*_index_daily.csv` 文件名和当前内存 schedule；无新增数据源。
  - 消费者：手工正式训练兼容外壳 high-budget preflight 报告、旧 `tools/run_rl_high_budget_training.py` import surface、相关单测。
  - 确认不受影响：正式训练调度、筛选 schedule 生成、same-pool diagnostic 执行、child training subprocess、reward、observation、action、training params、manifest/latest/history、registry 写入、run receipt 和活动任务进度写盘均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：preflight/cache helper 窄测 `3 passed, 53 deselected`。
  - Docker/app：RL high-budget 固定目标回归 `56 passed`。

### `run_rl_manual_compat_training.py` registry / manifest metadata 只读 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 registry snapshot、bootstrap registry snapshot、manifest metadata、incumbent artifact_id 提取等只读 helper 下沉到新文件 `tools/rl_manual_compat_registry_helpers.py`，主 CLI 保留旧下划线函数名别名。
- 为什么要做
  - 这批 helper 只读取既有 registry / manifest JSON，并从 payload 中提取 metadata 或 artifact id；它们不生成 schedule、不启动训练子进程、不改变 reward/observation/action/training params、不写 registry、manifest/latest/history 或模型产物。单独成文件后，registry / manifest 的只读解释逻辑不会继续挤进 CLI 主脚本或已经较厚的 runtime helper。
- 做完如何判断有没有用
  - 旧的 `_load_registry_snapshot / _load_bootstrap_registry_snapshot / _load_manifest_metadata / _extract_registry_incumbent_artifact_id / _extract_bootstrap_incumbent_artifact_id` 仍可从 `tools.run_rl_manual_compat_training` 读取；
  - 单测确认旧入口真实指向 `rl_manual_compat_registry_helpers.py`；
  - manifest metadata 空路径返回 `{}`、registry incumbent artifact_id 读取口径保持不变；
  - Docker/app 目标 ruff 与 RL high-budget 目标回归通过。

- 影响面结论
  - 数据源：只读 `runtime_data/trader_rl_incumbent_registry.json`、`runtime_data/trader_rl_bootstrap_registry.json` 和调用方传入的 manifest JSON path；无新增数据源。
  - 消费者：high-budget continuation source preflight、pass 间 continue override、trader report / acceptance summary、旧 high-budget import surface、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：正式训练调度、筛选 schedule 生成、same-pool diagnostic 执行、child training subprocess、reward、observation、action、training params、registry 写入、manifest/latest/history、run receipt 和活动任务进度写盘均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_registry_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：registry / manifest metadata helper 窄测 `1 passed, 56 deselected`。
  - Docker/app：RL high-budget 目标回归 `57 passed`。

### `run_rl_manual_compat_training.py` best-so-far trader report merge helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 `_merge_best_trader_reports` 下沉到已有 `tools/rl_manual_compat_runtime_helpers.py`，主 CLI 保留旧下划线函数名别名。
- 为什么要做
  - 该 helper 只在内存中合并 high-budget pass 之间的 trader report，按 quality/evidence/compare_score/profitability_after_fee 选择 best-so-far，并补 `continue_source_label`；它不生成 schedule、不启动训练子进程、不读取或写入 registry、不改 manifest/latest/history、不改变 reward/observation/action/training params。下沉后 CLI 主脚本少承担 report merge 细节。
- 做完如何判断有没有用
  - 旧的 `tools.run_rl_manual_compat_training._merge_best_trader_reports` 仍可调用；
  - 单测确认旧入口真实指向 `rl_manual_compat_runtime_helpers.py`；
  - 既有“更高 compare_score 替换”和“保留完整 formal report 字段”语义保持不变；
  - Docker/app 目标 ruff 与 RL high-budget 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 current_best 与 candidate_reports。
  - 消费者：high-budget sequential passes 的 best-so-far report、后续 continue override 生成；旧 high-budget import surface、`tests/unit/test_run_rl_high_budget_training.py` 保持。
  - 确认不受影响：正式训练调度、pass schedule 生成、screening、same-pool diagnostic、child training subprocess、reward、observation、action、training params、registry 写入、manifest/latest/history、run receipt 和活动任务进度写盘均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：best trader report merge 窄测 `2 passed, 55 deselected`。
  - Docker/app：RL high-budget 目标回归 `57 passed`。
  - `git diff --check -- tools/run_rl_manual_compat_training.py tools/rl_manual_compat_runtime_helpers.py tests/unit/test_run_rl_high_budget_training.py docs/tech_debt_governance.md` passed。

### `run_rl_manual_compat_training.py` continue source snapshot helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 `_build_continue_source_snapshot` 下沉到已有 `tools/rl_manual_compat_registry_helpers.py`，主 CLI 保留旧下划线函数名别名。
- 为什么要做
  - 该 helper 只把已加载的 incumbent registry / bootstrap registry dict 转换成 continue-source preflight snapshot，判断 artifact 是否存在、signature 是否匹配 observation schema，并标记来源；它不读取文件、不写 registry、不改 manifest/latest/history、不生成 schedule、不启动训练子进程、不改变 reward/observation/action/training params。下沉后 registry/manifest 只读解释逻辑继续从 CLI 主脚本剥离。
- 做完如何判断有没有用
  - 旧的 `tools.run_rl_manual_compat_training._build_continue_source_snapshot` 仍可调用；
  - 单测确认旧入口真实指向 `rl_manual_compat_registry_helpers.py`；
  - registry 优先、bootstrap fallback、missing trader 标记 `source=none/compatible=False` 的语义保持不变；
  - Docker/app 目标 ruff 与 RL high-budget 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 registry、bootstrap_registry、traders 与 observation_schema_version。
  - 消费者：high-budget continue-source preflight、`--require-continue-source` blocked trader 判定、后续 continue override 生成；旧 high-budget import surface、`tests/unit/test_run_rl_high_budget_training.py` 保持。
  - 确认不受影响：正式训练调度、pass schedule 生成、screening、same-pool diagnostic、child training subprocess、reward、observation、action、training params、registry 写入、manifest/latest/history、run receipt 和活动任务进度写盘均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_registry_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：continue source snapshot 窄测 `1 passed, 56 deselected`。
  - Docker/app：RL high-budget 目标回归 `57 passed`。
  - `git diff --check -- tools/run_rl_manual_compat_training.py tools/rl_manual_compat_registry_helpers.py tests/unit/test_run_rl_high_budget_training.py docs/tech_debt_governance.md` passed。

### `run_rl_manual_compat_training.py` continue source override helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 `_build_continue_overrides_from_continue_source_snapshot` 下沉到已有 `tools/rl_manual_compat_registry_helpers.py`，主 CLI 保留旧下划线函数名别名。
- 为什么要做
  - 该 helper 只把 continue-source snapshot dict 转换为 pass schedule 的 `force_continue_*` override dict，并过滤不兼容、缺 artifact 或缺 manifest 的 trader；它不读取或写入 registry、不改 manifest/latest/history、不生成新的 schedule、不启动训练子进程、不改变 reward/observation/action/training params。与 `_build_continue_source_snapshot` 放在同一 registry helper 后，CLI 主脚本少承担 registry/continue 只读转换细节。
- 做完如何判断有没有用
  - 旧的 `tools.run_rl_manual_compat_training._build_continue_overrides_from_continue_source_snapshot` 仍可调用；
  - 单测确认旧入口真实指向 `rl_manual_compat_registry_helpers.py`；
  - selected trader 过滤、incompatible 跳过、缺 manifest 跳过和 signature 透传语义保持不变；
  - Docker/app 目标 ruff 与 RL high-budget 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 continue_source_snapshot 与 traders。
  - 消费者：high-budget pass schedule 的 continue override 生成；旧 high-budget import surface、`tests/unit/test_run_rl_high_budget_training.py` 保持。
  - 确认不受影响：正式训练调度、pass schedule 写盘顺序、screening、same-pool diagnostic、child training subprocess、reward、observation、action、training params、registry 写入、manifest/latest/history、run receipt 和活动任务进度写盘均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_registry_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：continue source override 窄测 `1 passed, 57 deselected`。
  - Docker/app：RL high-budget 目标回归 `58 passed`。
  - `git diff --check -- tools/run_rl_manual_compat_training.py tools/rl_manual_compat_registry_helpers.py tests/unit/test_run_rl_high_budget_training.py docs/tech_debt_governance.md` passed。

### `run_rl_manual_compat_training.py` trader report continue override helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 `_build_continue_overrides_from_trader_reports` 下沉到已有 `tools/rl_manual_compat_registry_helpers.py`，主 CLI 保留旧下划线函数名别名。
- 为什么要做
  - 该 helper 只把已生成的 trader report dict 转换为 `force_continue_*` override dict，并补 high-budget 的 `continue_source_label` 与 manifest compatibility signature；基础 override 规则仍复用 `zservices.training.rl_training_runtime_schedule.build_continue_overrides_from_candidate_reports`，不复制第二套 schedule 规则。它不写 registry、不改 manifest/latest/history、不生成 schedule 文件、不启动训练子进程、不改变 reward/observation/action/training params。
- 做完如何判断有没有用
  - 旧的 `tools.run_rl_manual_compat_training._build_continue_overrides_from_trader_reports` 仍可调用；
  - 单测确认旧入口真实指向 `rl_manual_compat_registry_helpers.py`；
  - manifest signature 读取、默认 `high_budget_previous_pass` source、`high_budget_best_so_far` source 保持不变；
  - Docker/app 目标 ruff 与 RL high-budget 目标回归通过。

- 影响面结论
  - 数据源：只读函数入参中的 trader_reports 和对应 manifest metadata；无新增数据源。
  - 消费者：high-budget screening 后 pass1 continue override、sequential pass 之间 continue override；旧 high-budget import surface、`tests/unit/test_run_rl_high_budget_training.py` 保持。
  - 确认不受影响：正式训练调度、pass schedule 写盘顺序、screening、same-pool diagnostic、child training subprocess、reward、observation、action、training params、registry 写入、manifest/latest/history、run receipt 和活动任务进度写盘均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_registry_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：continue override helper 窄测 `3 passed, 55 deselected`。
  - Docker/app：RL high-budget 目标回归 `58 passed`。
  - `git diff --check -- tools/run_rl_manual_compat_training.py tools/rl_manual_compat_registry_helpers.py tests/unit/test_run_rl_high_budget_training.py docs/tech_debt_governance.md` passed。

### `run_rl_manual_compat_training.py` active formal batch task 只读匹配 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 `_find_matching_active_formal_batch_task` 下沉到已有 `tools/rl_manual_compat_runtime_helpers.py`，主 CLI 保留旧下划线函数名别名。
- 为什么要做
  - 该 helper 只读 active training task 列表，按 `schedule_path` 匹配最新 running `rl_formal_training` 任务，用于 high-budget 长跑进度读板；它不发布或清理 active task、不生成 schedule、不启动训练子进程、不改 registry、manifest/latest/history、reward、observation、action 或 training params。
- 做完如何判断有没有用
  - 旧的 `tools.run_rl_manual_compat_training._find_matching_active_formal_batch_task` 仍可调用；
  - 单测确认旧入口真实指向 `rl_manual_compat_runtime_helpers.py`；
  - 只返回同一 schedule 的最新 running formal task，missing/空 schedule 返回 `{}`；
  - Docker/app 目标 ruff 与 RL high-budget 目标回归通过。

- 影响面结论
  - 数据源：只读 `training_activity_runtime.list_active_training_tasks()` 返回值；无新增数据源。
  - 消费者：high-budget child task progress readout；旧 high-budget import surface、`tests/unit/test_run_rl_high_budget_training.py` 保持。
  - 确认不受影响：active task 发布/清理时机、训练执行、schedule 写盘、screening、same-pool diagnostic、child subprocess、run receipt、progress 写盘、registry 写入、manifest/latest/history、reward、observation、action 和 training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：active task 窄测 `1 passed, 58 deselected`。
  - Docker/app：RL high-budget 目标回归 `59 passed`。

### `run_rl_manual_compat_training.py` runtime patch 样板收口（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 `_build_trader_report`、`_build_pass_trader_reports`、paired same-pool 诊断 wrapper、progress wrapper 与 inner training command wrapper 中重复的 runtime helper 临时 patch / restore 样板，收口到 `tools/rl_manual_compat_runtime_helpers.py` 的专用 patch wrapper。
- 为什么要做
  - 这些 wrapper 的业务目的只是保留旧 high-budget 兼容 import surface 与 monkeypatch 路径；真正的 report / progress / command 逻辑已经在 runtime helper 内。把 try/finally patch 样板下沉后，主 CLI 少承载运行时适配细节，也降低未来新增 wrapper 时忘记恢复 runtime helper 全局依赖的风险。
- 做完如何判断有没有用
  - 旧的 `tools.run_rl_manual_compat_training._build_trader_report / _build_pass_trader_reports / _summarize_paired_same_pool_diagnostic_batch / _build_paired_same_pool_diagnostic_run_update / _publish_high_budget_progress_update / _finalize_stale_high_budget_progress / _build_high_budget_inner_training_command` 仍可调用；
  - 旧 CLI 模块上的 monkeypatch 路径仍能影响对应 wrapper 的单次调用；
  - wrapper 调用后 runtime helper 的被 patch 依赖会恢复原引用；
  - Docker/app 目标 ruff 与 RL high-budget 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；仍只读取既有 manifest、monthly return summary、child stdout、active task 与测试传入 payload。
  - 消费者：手工正式训练兼容外壳 report/progress 组装、旧 `tools/run_rl_high_budget_training.py` import surface、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、schedule 生成、screening、same-pool diagnostic 子进程、训练 subprocess、run receipt、progress 写盘路径、registry 写入、manifest/latest/history、reward、observation、action 和 training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：RL high-budget 目标回归 `81 passed`。

### `run_rl_manual_compat_training.py` high-budget schedule 组装 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 `_build_high_budget_schedule` 的真实实现下沉到已有 `tools/rl_manual_compat_runtime_helpers.py`，主 CLI 只保留旧同名入口别名。
- 为什么要做
  - 该 helper 只在内存中复制 base schedule，并写入 formal repeat、stage timesteps、eval episodes、observation schema、pass seed 与 continue override 字段。它不写 schedule 文件、不启动训练 subprocess、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params 的正式定义。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_high_budget_schedule` 仍可调用；
  - 单测确认旧入口真实指向 `rl_manual_compat_runtime_helpers._build_high_budget_schedule`；
  - budget override、pass seed、未选 trader 不变、metadata `__high_budget_training__` 字段保持原语义；
  - Docker/app 目标 ruff 与 high-budget 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取内存中的 base schedule 和 CLI 参数派生值。
  - 消费者：手工正式训练兼容外壳的 pass1/passN/screening schedule 组装、旧 `tools/run_rl_high_budget_training.py` import surface、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、schedule 写盘路径、screening 子进程、same-pool diagnostic、训练 subprocess、run receipt、progress 写盘、registry 写入、manifest/latest/history、reward、observation、action 和 training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：high-budget schedule 窄测 `1 passed, 62 deselected`。
  - Docker/app：RL high-budget 目标回归 `63 passed`。

### `run_rl_manual_compat_training.py` same-pool diagnostic schedule 组装 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 `_build_same_pool_paired_diagnostic_schedule` 的真实实现下沉到已有 `tools/rl_manual_compat_runtime_helpers.py`，主 CLI 只保留旧同名入口别名。
- 为什么要做
  - 该 helper 只在内存中复制 base schedule，并把 same-pool paired control 诊断标记为 `diagnostic_only`、`registry_write_enabled=False`，同时注入 continue override。它不写 schedule 文件、不启动 diagnostic subprocess、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params 的正式定义。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_same_pool_paired_diagnostic_schedule` 仍可调用；
  - 单测确认旧入口真实指向 `rl_manual_compat_runtime_helpers._build_same_pool_paired_diagnostic_schedule`；
  - `formal_repeat_runs=1`、shadow reset 关闭、registry write 关闭、continue override 和 `__schedule_meta__` 诊断标记保持原语义；
  - Docker/app 目标 ruff 与 high-budget 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取内存中的 base schedule 和 CLI 参数派生值。
  - 消费者：手工正式训练兼容外壳的 same-pool diagnostic schedule 组装、旧 `tools/run_rl_high_budget_training.py` import surface、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、schedule 写盘路径、same-pool diagnostic 子进程、训练 subprocess、run receipt、progress 写盘、registry 写入、manifest/latest/history、reward、observation、action 和 training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：same-pool diagnostic schedule 窄测 `1 passed, 62 deselected`。
  - Docker/app：RL high-budget 目标回归 `63 passed`。

### `run_rl_manual_compat_training.py` same-pool diagnostic command 组装 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 same-pool paired diagnostic 的命令列表组装下沉到已有 `tools/rl_manual_compat_runtime_helpers.py::_build_paired_same_pool_diagnostic_command`，主 CLI 只负责调用该 helper 后执行原 subprocess。
- 为什么要做
  - 这段逻辑只拼接 `tools/run_rl_training_from_schedule.py` 的 formal diagnostic 命令、`--allow-diagnostic-schedule`、reuse/compare run-id 映射和 dry-run 标志。它不启动子进程、不写 schedule、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params 的正式定义。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_paired_same_pool_diagnostic_command` 可调用；
  - 单测确认旧入口真实指向 runtime helper；
  - command 参数顺序、reuse/compare 映射排序、空值过滤和 dry-run 标志保持原语义；
  - Docker/app 目标 ruff 与 high-budget 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参。
  - 消费者：`_run_paired_same_pool_diagnostic_once` 的 subprocess 命令、旧 `tools/run_rl_high_budget_training.py` import surface、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、schedule 写盘路径、same-pool diagnostic 子进程调用时机、训练 subprocess、run receipt、progress 写盘、registry 写入、manifest/latest/history、reward、observation、action 和 training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：same-pool diagnostic command 窄测 `1 passed, 63 deselected`。
  - Docker/app：RL high-budget 目标回归 `64 passed`。

### `run_rl_manual_compat_training.py` screening command 组装 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 screening schedule 的命令列表组装下沉到已有 `tools/rl_manual_compat_runtime_helpers.py::_build_screening_schedule_command`，主 CLI 只负责调用该 helper 后执行原 subprocess。
- 为什么要做
  - 这段逻辑只拼接 `tools/run_rl_training_from_schedule.py` 的 formal screening 命令、diagnostic schedule 允许标志、as-of-date、observation schema 和 dry-run 标志。它不启动子进程、不写 schedule、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params 的正式定义。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_high_budget_training._build_screening_schedule_command` 可调用；
  - 单测确认旧入口真实指向 runtime helper；
  - command 参数顺序、`--allow-diagnostic-schedule`、日期/schema 和 dry-run 标志保持原语义；
  - Docker/app 目标 ruff 与 high-budget 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参。
  - 消费者：`_run_screening_schedule_once` 的 subprocess 命令、旧 `tools/run_rl_high_budget_training.py` import surface、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、screening schedule 写盘路径、screening 子进程调用时机、训练 subprocess、run receipt、progress 写盘、registry 写入、manifest/latest/history、reward、observation、action 和 training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：screening command 窄测 `1 passed, 64 deselected`。
  - Docker/app：RL high-budget 目标回归 `65 passed`。

### `run_rl_manual_compat_training.py` schedule subprocess result 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 screening / same-pool diagnostic 两个 subprocess wrapper 末尾重复的返回 payload 组装下沉到 `tools/rl_manual_compat_runtime_helpers.py::_build_schedule_subprocess_run_result`，主 CLI 仍负责实际执行 subprocess 与解析 child batch payload。
- 为什么要做
  - 该 helper 只把 command、returncode、stdout/stderr、batch_obj 和 batch_result_path 组装成 dict；它不启动子进程、不写 schedule、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params 的正式定义。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_manual_compat_training._build_schedule_subprocess_run_result` 可调用；
  - 单测确认旧入口真实指向 runtime helper；
  - returncode、stdout/stderr、batch_obj、batch_result_path 字段保持原语义；
  - Docker/app 目标 ruff 与 high-budget 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参。
  - 消费者：`_run_screening_schedule_once` 与 `_run_paired_same_pool_diagnostic_once` 的返回 payload、旧 high-budget 兼容 import surface、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数、screening/same-pool command、子进程调用时机、schedule 写盘路径、训练 subprocess、run receipt、progress 写盘、registry 写入、manifest/latest/history、reward、observation、action 和 training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：schedule subprocess result 窄测 `1 passed, 65 deselected`。
  - Docker/app：RL high-budget 目标回归 `66 passed`。

### `run_rl_manual_compat_training.py` invalid screening profile report 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 screening 参数无效时的 blocked report payload 组装下沉到 `tools/rl_manual_compat_runtime_helpers.py::_build_invalid_screening_profile_report`，主 CLI 仍负责写 `*_last.json` 与终端摘要。
- 为什么要做
  - 该 helper 只根据 screening_profile 组装 facts-only blocked report；它不写 schedule、不启动训练、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params 的正式定义。下沉后主 CLI 少承担错误报告字段细节。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_manual_compat_training._build_invalid_screening_profile_report` 可调用；
  - 单测确认旧入口真实指向 runtime helper；
  - `status/reason/message/screening` 字段保持原语义；
  - Docker/app 目标 ruff 与 high-budget 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参 `screening_profile`。
  - 消费者：invalid screening profile 分支的 report payload、旧 high-budget 兼容 import surface、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：CLI 参数解析、report 写盘路径、终端摘要、screening/main training subprocess、progress 写盘、run receipt、registry 写入、manifest/latest/history、reward、observation、action 和 training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：invalid screening profile report 窄测 `1 passed, 66 deselected`。
  - Docker/app：RL high-budget 目标回归 `67 passed`。

### `run_rl_manual_compat_training.py` initial progress context 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把主训练循环前的 `total_units / progress_state` 初始内存 payload 组装下沉到 `tools/rl_manual_compat_runtime_helpers.py::_build_initial_high_budget_progress_context`，主 CLI 仍负责后续 progress 更新、写盘和终止处理。
- 为什么要做
  - 该 helper 只根据 traders 和 sequential passes 计算初始进度总量，并返回未写盘的 progress_state dict；它不发布 progress、不写 receipt、不启动训练、不写 registry、不改 manifest/latest/history，也不改变 reward、observation、action 或 training params 的正式定义。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_manual_compat_training._build_initial_high_budget_progress_context` 可调用；
  - 单测确认旧入口真实指向 runtime helper；
  - `total_units` 与 progress_state 初始字段保持原语义；
  - Docker/app 目标 ruff 与 high-budget 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参 `traders / sequential_passes`。
  - 消费者：主训练循环内 `_publish_high_budget_progress_update` 的初始 `progress_state`；旧 high-budget 兼容 import surface、`tests/unit/test_run_rl_high_budget_training.py`。
  - 确认不受影响：progress 写盘路径、run receipt、signal 终止处理、screening/main training subprocess、registry 写入、manifest/latest/history、reward、observation、action 和 training params 均不变。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：initial progress context 窄测 `1 passed, 67 deselected`。

### `run_rl_manual_compat_training.py` start receipt payload 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 start receipt 的纯 payload 字典组装下沉到已有 `tools/rl_manual_compat_runtime_helpers.py::_build_high_budget_start_receipt_payload`，主 CLI 仍负责调用 `_write_high_budget_receipt(stage="start")` 写回执。
- 为什么要做
  - 当前问题仍存在：手工训练兼容工具脚本中混有较多 report / progress / receipt 组装细节。把只读/纯内存 payload builder 下沉，可以让 CLI 更接近“调度外壳”，减少后续误改训练执行、registry 或 manifest 的概率。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_manual_compat_training._build_high_budget_start_receipt_payload` 可调用；
  - start receipt 字段保持 `batch_id / trader_types / generated_schedule_path / base_schedule_path / command / preflight / market_env_daily_facts_preflight / plan_input_consistency_preflight / stock_selection_quality_quickcheck / screening / paired_same_pool_diagnostic / profile / continue_source_preflight`；
  - 不启动训练、不改 subprocess 执行、不改 progress 写盘、不改 run receipt 写入函数、不改 registry、manifest、latest/history 或模型产物。
- 影响面结论
  - 数据源：无新增数据源；仅复用主 CLI 已持有的内存变量。
  - 生产者：无新增生产者；`_write_high_budget_receipt` 仍是回执写入 owner。
  - 消费者：`run_rl_manual_compat_training.py` 的 start receipt、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：start receipt payload 窄测 `1 passed, 68 deselected`。

### `run_rl_manual_compat_training.py` finish / exception receipt payload 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 finish receipt、termination exception receipt、runtime exception receipt 的纯 payload 字典组装下沉到已有 `tools/rl_manual_compat_runtime_helpers.py`。
- 为什么要做
  - 当前 CLI 仍夹杂收尾回执字段拼装细节。把这些只依赖内存变量的组装逻辑下沉，可以让主 CLI 更专注训练流程编排，同时减少未来修改回执字段时误碰训练执行、进度写盘或 registry/manifest 的风险。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_manual_compat_training._build_high_budget_finish_receipt_payload`、`_build_high_budget_termination_receipt_payload`、`_build_high_budget_runtime_exception_receipt_payload` 均可调用；
  - `_write_high_budget_receipt(stage="finish")` 与 `_write_high_budget_receipt(stage="exception")` 的调用时机、receipt_id 和写盘 owner 不变；
  - 不启动训练、不改 subprocess 执行、不改 progress 写盘、不改 run receipt 写入函数、不改 registry、manifest、latest/history 或模型产物。
- 影响面结论
  - 数据源：无新增数据源；仅复用主 CLI 已持有的 report path、schedule path、inner batch、acceptance summary 与异常对象。
  - 生产者：无新增生产者；`_write_high_budget_receipt` 仍是回执写入 owner。
  - 消费者：`run_rl_manual_compat_training.py` 的 finish / exception receipt、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：receipt payload 窄测 `3 passed, 68 deselected`。
  - Docker/app：RL high-budget 目标单测 `71 passed`。

### `run_rl_manual_compat_training.py` terminal summary payload 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_rl_manual_compat_training.py`，把 success / failed / blocked / terminated 终端摘要的小 dict 组装下沉到 `tools/rl_manual_compat_runtime_helpers.py::_build_high_budget_terminal_summary_payload`。
- 为什么要做
  - CLI 中散落终端摘要字段拼装，会让流程外壳继续承担展示细节。把只依赖 `status / batch_id / reason / report_path` 的组装逻辑下沉后，主 CLI 更专注流程编排，后续改终端展示时也不容易误碰训练执行和产物写入。
- 做完如何判断有没有用
  - 旧 `tools.run_rl_manual_compat_training._build_high_budget_terminal_summary_payload` 可调用；
  - `_print_terminal_summary(...)` 仍是唯一打印 owner；
  - 不改 report 持久化、不改 receipt 写盘、不改 exit code、不改 subprocess、registry、manifest、latest/history 或模型产物。
- 影响面结论
  - 数据源：无新增数据源；仅复用主 CLI 已持有的 status、batch_id、reason、report_path。
  - 生产者：无新增生产者；`_print_terminal_summary` 仍负责终端输出。
  - 消费者：`run_rl_manual_compat_training.py` 的终端摘要、旧 `run_rl_high_budget_training.py` 兼容导入面、`tests/unit/test_run_rl_high_budget_training.py`。
  - 回滚方式：还原 `tools/run_rl_manual_compat_training.py`、`tools/rl_manual_compat_runtime_helpers.py`、`tests/unit/test_run_rl_high_budget_training.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：terminal summary payload 窄测 `1 passed, 71 deselected`。
  - Docker/app：RL high-budget 目标单测 `72 passed`。
  - Docker/app：RL high-budget 目标回归 `68 passed`。

### `run_stock_selector_quality_repair.py` 基础 I/O / 时间壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_utc_now_iso`、`_safe_read_json`、`_safe_write_json` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本继续通过旧同名入口暴露。
- 为什么要做
  - 这三个 helper 只负责 UTC 时间戳、只读 JSON 容错读取和 JSON 写盘壳；它们不决定训练参数、不触发 retrain/adopt、不改 selector registry、不选择 manifest、不改变 latest/history 路径。放到 flow helper 后，CLI 主脚本少承担基础工具逻辑，后续更接近参数解析和编排入口。
- 做完如何判断有没有用
  - 旧的 `repair_tool._utc_now_iso / _safe_read_json / _safe_write_json` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - 读不存在文件返回 `None`、写出的 JSON 可读回，保持原 shell 语义；
  - Docker/app 目标 ruff 与 selector repair 固定目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；仍只读取调用方传入的 JSON path。
  - 消费者：selector repair report、factor matrix rebuild/update、recent success index、repair history 写盘；旧 CLI/helper import surface 保持。
  - 确认不受影响：LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径、训练参数、paired-control 语义、adopt readiness 和 recommendation_status 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：CLI helper 窄测 `5 passed, 17 deselected`。
  - Docker/app：selector repair 固定目标回归 `66 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_flow_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py` passed。

### `run_stock_selector_quality_repair.py` latest manifest 路径解析壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_resolve_latest_manifest_path` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 该 helper 只按 `runtime_dir/stock_selection_lgbm_ranker/*_lgbm_ranker_manifest__*.json` 的 mtime 选择最新 manifest 路径；它不读取 manifest 内容、不写 registry、不触发 retrain/adopt、不改 factor matrix、不改变 manifest/latest/history 指针。放到 flow helper 后，主 CLI 少承担一段只读路径解析壳。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._resolve_latest_manifest_path` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - mtime 最新、文件名匹配的 manifest 被选中，非匹配文件不会参与选择；
  - Docker/app 目标 ruff 与 selector repair 固定目标回归通过。

- 影响面结论
  - 数据源：只读 `runtime_dir/stock_selection_lgbm_ranker` 下的 manifest 文件名与 mtime；无新增数据源。
  - 消费者：training snapshot 复用、manifest future diagnostics 读板、training manifest snapshot refresh/reuse 的 `source_manifest_path` 记录；旧 CLI/helper import surface 保持。
  - 确认不受影响：LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径、训练参数、paired-control 语义、factor matrix 写盘、adopt readiness 和 recommendation_status 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：latest manifest helper 窄测 `1 passed, 28 deselected`。
  - Docker/app：selector repair 固定目标回归 `29 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_flow_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py docs/tech_debt_governance.md` passed，仅 CRLF/LF warning。

### `run_stock_selector_quality_repair.py` paired-control report 解析壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_extract_paired_control_identity` 与 `_collect_report_frozen_snapshot_paths` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 这两个 helper 只从 selector repair report dict 中读取 paired-control run/role 与 frozen snapshot 路径，并做空值过滤和去重；它们不删除文件、不决定保留数量、不触发 retrain/adopt、不写 registry、不改 factor matrix、不改变 manifest/latest/history。放到 flow helper 后，CLI 主脚本少承担 report 字段解析细节。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._extract_paired_control_identity` 与 `_collect_report_frozen_snapshot_paths` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - retrain_result 优先于 inputs 的 paired-control 身份读取口径保持不变；
  - refresh snapshot 路径、retrain frozen snapshot 路径和 retrain quality history 路径的去重顺序保持不变；
  - Docker/app 目标 ruff 与 selector repair 固定目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取调用方传入的 report payload。
  - 消费者：paired-control history pruning 前的 run/role 识别、frozen snapshot 引用收集；旧 CLI/helper import surface 保持。
  - 确认不受影响：实际 history 文件删除、frozen snapshot 删除、shared dataset cache 删除、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径、训练参数、factor matrix 写盘、adopt readiness 和 recommendation_status 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：paired-control report extractor 窄测 `1 passed, 29 deselected`。
  - Docker/app：selector repair 固定目标回归 `30 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_flow_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py docs/tech_debt_governance.md` passed，仅 CRLF/LF warning。

### `run_stock_selector_quality_repair.py` factor matrix 字段 / 状态壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_factor_matrix_record_has_factor_or_label_delta`、`_resolve_factor_matrix_record_status`、`_extract_factor_matrix_paired_control_identity`、`_build_factor_matrix_final_score_snapshot` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 这四个 helper 只在内存中判断 report 是否包含 factor/label delta、映射 experiment record status、抽取 paired-control run/role、裁剪 final score 快照字段；它们不读取或写入 factor matrix、不重建 history、不触发 retrain/adopt、不写 selector registry、不改 manifest/latest/history、不改变 recommendation_status 或 next_action。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair` 同名私有入口仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - factor/label delta 判定、record_status 六种映射、retrain_result 优先于 inputs 的 paired-control 身份读取、final score 快照字段保持不变；
  - Docker/app 目标 ruff 与 selector repair 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取调用方传入的 dict payload。
  - 消费者：factor matrix experiment record 组装与 rebuild/update 流程中的字段快照；旧 CLI/helper import surface 保持。
  - 确认不受影响：factor matrix 实际写盘、history rebuild、paired-control pruning、LGBM retrain、auto adopt、selector registry 写入、manifest/latest/history 路径、训练参数、adopt readiness、recommendation_status 和 next_action 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：factor matrix shell helper 窄测 `1 passed, 31 deselected`。
  - Docker/app：selector repair 目标回归 `32 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_flow_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py docs/tech_debt_governance.md` passed，仅 CRLF/LF warning。

### `run_stock_selector_quality_repair.py` factor matrix manifest 只读读取壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_load_report_manifest_for_factor_matrix` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 该 helper 只按 `adopt_result.manifest_path -> retrain_result.manifest_path -> inputs.manifest_path` 的顺序读取第一个存在且可解析的 manifest JSON，用于 factor matrix record 组装；它不写 factor matrix、不重建 history、不触发 retrain/adopt、不写 selector registry、不改 manifest/latest/history、不改变 recommendation_status 或 next_action。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._load_report_manifest_for_factor_matrix` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - manifest 读取优先级和缺失返回 `({}, "")` 的语义保持不变；
  - Docker/app 目标 ruff 与 selector repair 目标回归通过。

- 影响面结论
  - 数据源：只读调用方传入 report 中声明的 manifest path；无新增数据源。
  - 消费者：factor matrix update/rebuild 的 experiment record 组装；旧 CLI/helper import surface 保持。
  - 确认不受影响：factor matrix 实际写盘、history rebuild、paired-control pruning、LGBM retrain、auto adopt、selector registry 写入、manifest/latest/history 路径、训练参数、adopt readiness、recommendation_status 和 next_action 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：factor matrix manifest loader 窄测 `1 passed, 32 deselected`。
  - Docker/app：selector repair 目标回归 `33 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_flow_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py docs/tech_debt_governance.md` passed，仅 CRLF/LF warning。

### `run_stock_selector_quality_repair.py` factor matrix scope details 只读读取壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_extract_scope_details_by_trader` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 该 helper 只从 manifest payload 与 current metadata 中抽取 4 trader 的 feature scope、signature、excluded features/groups 与 feature_count，用于 factor matrix 的 active/per-trader scope 展示；它不写 factor matrix、不重建 history、不触发 retrain/adopt、不写 selector registry、不改 manifest/latest/history、不改变 recommendation_status 或 next_action。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._extract_scope_details_by_trader` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - manifest detail 优先、current metadata 兜底、缺失 trader 使用 shared scope 的语义保持不变；
  - Docker/app 目标 ruff 与 selector repair 目标回归通过。

- 影响面结论
  - 数据源：只读调用方传入的 manifest payload 与 current metadata；无新增数据源。
  - 消费者：factor matrix current production 同步、experiment record 组装与 rebuild/update 流程中的 scope 展示；旧 CLI/helper import surface 保持。
  - 确认不受影响：factor matrix 实际写盘、history rebuild、paired-control pruning、LGBM retrain、auto adopt、selector registry 写入、manifest/latest/history 路径、训练参数、adopt readiness、recommendation_status 和 next_action 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：factor matrix scope details 窄测 `1 passed, 33 deselected`。
  - Docker/app：selector repair 目标回归 `34 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_flow_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py docs/tech_debt_governance.md` passed，仅 CRLF/LF warning。

### `run_stock_selector_quality_repair.py` factor matrix review 只读 helper 下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_extract_matrix_trader_final_score` 与 `_matrix_pair_record_map` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 这两个 helper 只从 factor matrix record 中读取某个 trader 的 final score，以及把已存在 records 建成 `(paired_control_run_id, paired_control_role)` 索引；它们不改变 `_matrix_review_record` 判定、不改变 pending/rejected 分桶、不写 factor matrix、不重建 history、不触发 retrain/adopt、不写 selector registry。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._extract_matrix_trader_final_score / _matrix_pair_record_map` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - trader final score 提取和空 pair/role 过滤语义保持不变；
  - Docker/app 目标 ruff 与 selector repair 目标回归通过。

- 影响面结论
  - 数据源：只读调用方传入的 record/list payload；无新增数据源。
  - 消费者：factor matrix review 的 baseline/candidate 分数读取与 pair-role 查找；旧 CLI/helper import surface 保持。
  - 确认不受影响：review status 判定、pending/rejected 分桶、factor matrix 实际写盘、history rebuild、paired-control pruning、LGBM retrain、auto adopt、selector registry 写入、manifest/latest/history 路径、训练参数、adopt readiness、recommendation_status 和 next_action 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：factor matrix review helper 窄测 `1 passed, 34 deselected`。
  - Docker/app：selector repair 目标回归 `35 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_flow_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py docs/tech_debt_governance.md` passed，仅 CRLF/LF warning。

### `run_stock_selector_quality_repair.py` factor matrix review status 只读壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_matrix_record_matches_current_production` 与 `_matrix_review_record` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 这两个 helper 只基于内存中的 factor matrix record、paired baseline record 与 current production metadata 判断 review status；它们不写 factor matrix、不重建 history、不触发 retrain/adopt、不写 selector registry、不改 manifest/latest/history。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._matrix_record_matches_current_production / _matrix_review_record` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - adopted、old pending evidence insufficient、material negative rejected、weak observe、positive pending review 五类 review 输出保持不变；
  - Docker/app 目标 ruff 与 selector repair 目标回归通过。

- 影响面结论
  - 数据源：只读调用方传入的 record、pair-role index 与 current production dict；无新增数据源。
  - 消费者：factor matrix pending/rejected 分桶前的 review status 判定；旧 CLI/helper import surface 保持。
  - 确认不受影响：factor matrix 实际写盘、history rebuild、paired-control pruning、LGBM retrain、auto adopt、selector registry 写入、manifest/latest/history 路径、训练参数、adopt readiness、recommendation_status 和 next_action 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：factor matrix review 窄测 `2 passed, 40 deselected`。
  - Docker/app：selector repair 目标回归 `42 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_flow_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py docs/tech_debt_governance.md` passed，仅 CRLF/LF warning。

### `run_stock_selector_quality_repair.py` factor matrix header / result 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_initialize_factor_matrix_header` 与 `_build_factor_matrix_update_result` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 这两个 helper 只负责设置 factor matrix 固定 header 字段和组装 update 返回摘要；它们不改变 experiment record 生成、不改变 review status 判定、不改变 pending/rejected 分桶、不写 factor matrix、不重建 history、不触发 retrain/adopt、不写 selector registry。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._initialize_factor_matrix_header / _build_factor_matrix_update_result` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - schema、file_role、human_readable_contract、update result 摘要字段保持不变；
  - Docker/app 目标 ruff 与 selector repair 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取调用方传入的 matrix/record/path payload。
  - 消费者：factor matrix update/rebuild 返回摘要与矩阵固定头字段；旧 CLI/helper import surface 保持。
  - 确认不受影响：experiment record 组装、review status 判定、pending/rejected 分桶、factor matrix 实际写盘、history rebuild、paired-control pruning、LGBM retrain、auto adopt、selector registry 写入、manifest/latest/history 路径、训练参数、adopt readiness、recommendation_status 和 next_action 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：factor matrix header/result helper 窄测 `1 passed, 35 deselected`。
  - Docker/app：selector repair 目标回归 `36 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_flow_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py docs/tech_debt_governance.md` passed，仅 CRLF/LF warning。

### `run_stock_selector_quality_repair.py` factor matrix update context 只读壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_collect_factor_matrix_update_context` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 该 helper 只读取 existing matrix、report manifest、adopt current metadata，并组装 factor matrix update 前的 context；它不写 factor matrix、不生成 experiment record、不改变 review status 判定、不改变 pending/rejected 分桶、不重建 history、不触发 retrain/adopt、不写 selector registry。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._collect_factor_matrix_update_context` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - existing matrix、manifest payload/path、adopt current metadata、scope details 和 generated_at 字段保持原语义；
  - Docker/app 目标 ruff 与 selector repair 目标回归通过。

- 影响面结论
  - 数据源：只读 matrix path 与 report 中声明的 manifest path；无新增数据源。
  - 消费者：`_update_stock_selector_factor_matrix` 的上下文准备；旧 CLI/helper import surface 保持。
  - 确认不受影响：experiment record 组装、review status 判定、pending/rejected 分桶、factor matrix 实际写盘、history rebuild、paired-control pruning、LGBM retrain、auto adopt、selector registry 写入、manifest/latest/history 路径、训练参数、adopt readiness、recommendation_status 和 next_action 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：factor matrix update context 窄测 `1 passed, 36 deselected`。
  - Docker/app：selector repair 目标回归 `37 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_flow_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py docs/tech_debt_governance.md` passed，仅 CRLF/LF warning。

### `run_stock_selector_quality_repair.py` factor matrix rebuild history rows 只读壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_collect_factor_matrix_rebuild_history_rows` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 该 helper 只扫描 `stock_selector_quality_repair_history/*.json`，过滤无 `run_id` 或非法 JSON，返回 rebuild 前的内存行列表；它不写 factor matrix、不启动 rebuild、不生成 experiment record、不刷新 pending/rejected 分桶、不触发 retrain/adopt、不写 selector registry。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._collect_factor_matrix_rebuild_history_rows` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - 有 `run_id` 的 history 被保留，缺 `run_id` 或非法 JSON 被忽略，缺 `generated_at` 时仍用文件名作为排序键；
  - Docker/app 目标 ruff 与 selector repair 目标回归通过。

- 影响面结论
  - 数据源：只读 `runtime_data/stock_selector_quality_repair_history/*.json`；无新增数据源。
  - 消费者：`_rebuild_stock_selector_factor_matrix_from_history` 的历史行输入；旧 CLI/helper import surface 保持。
  - 确认不受影响：factor matrix 实际写盘、staging replace、experiment record 组装、review status 判定、pending/rejected 分桶、paired-control pruning、LGBM retrain、auto adopt、selector registry 写入、manifest/latest/history 路径、训练参数、adopt readiness、recommendation_status 和 next_action 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：factor matrix rebuild history rows 窄测 `1 passed, 42 deselected`。
  - Docker/app：selector repair 目标回归 `43 passed`。

### `run_stock_selector_quality_repair.py` factor matrix rebuild result 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 factor matrix rebuild 的 `no_history / failed / rebuilt` 返回摘要组装下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 这三个 helper 只根据 matrix path、history rows、staging payload 与 last update result 组装返回 dict；它们不扫描 history、不写 staging、不 replace 正式 matrix、不刷新 pending/rejected 分桶、不触发 retrain/adopt、不写 selector registry。下沉后主 CLI 少承担 rebuild 报告字段细节。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._build_factor_matrix_rebuild_no_history_result / _build_factor_matrix_rebuild_failed_result / _build_factor_matrix_rebuild_success_result` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - `no_history / failed / rebuilt` 三类返回字段保持不变；
  - Docker/app 目标 ruff 与 selector repair 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 matrix path、history rows、staging payload 和 update result。
  - 消费者：`_rebuild_stock_selector_factor_matrix_from_history` 的返回摘要；旧 CLI/helper import surface 保持。
  - 确认不受影响：factor matrix 实际写盘、staging replace、history 扫描、experiment record 组装、review status 判定、pending/rejected 分桶、paired-control pruning、LGBM retrain、auto adopt、selector registry 写入、manifest/latest/history 路径、训练参数、adopt readiness、recommendation_status 和 next_action 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：factor matrix rebuild result helper 窄测 `1 passed, 43 deselected`。
  - Docker/app：selector repair 目标回归 `44 passed`。

### `run_stock_selector_quality_repair.py` factor matrix current production artifact 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_apply_factor_matrix_current_production` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 该 helper 只把当前 selector registry / manifest metadata 已有事实组装进内存中的 factor matrix artifact，包括 `current_production`、`active_scopes_by_trader`、`shared_scopes` 与 `per_trader_scopes`。下沉后主 CLI 少承担 artifact 结构细节，后续维护 factor matrix 展示字段时不必进入 CLI 编排脚本。
- 做完如何判断有没有用
  - 旧 `tools.run_stock_selector_quality_repair._apply_factor_matrix_current_production` 可调用；
  - 单测确认旧入口真实指向 flow helper；
  - current production、active scope、shared scope、per-trader scope 关键字段保持原语义；
  - 不写 factor matrix、不 replace staging、不重建 history、不触发 retrain/adopt、不写 selector registry、不改 manifest/latest/history。
- 影响面结论
  - 数据源：无新增数据源；只读取调用方传入的 `adopt_result / current / current_metadata / scope_details_by_trader`。
  - 消费者：factor matrix current production 同步、adopt 成功后的 matrix artifact 展示、旧 CLI/helper import surface。
  - 确认不受影响：factor matrix 实际写盘、staging replace、history rebuild、experiment record 组装、review status 判定、pending/rejected 分桶、paired-control pruning、LGBM retrain、auto adopt、selector registry 写入、manifest/latest/history 路径、训练参数、adopt readiness、recommendation_status 和 next_action 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：factor matrix current production artifact 窄测 `1 passed, 44 deselected`。
  - Docker/app：selector repair 目标单测 `45 passed`。

### `run_stock_selector_quality_repair.py` factor matrix experiment record / bucket 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_apply_factor_matrix_experiment_record` 与 `_refresh_factor_matrix_experiment_buckets` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 这两个 helper 只维护内存中的 `experiment_records / pending_review_experiments / rejected_experiments`，属于 factor matrix artifact 组装与分桶细节。下沉后主 CLI 少承担矩阵结构维护，后续修改 review 分桶时也不用进入 CLI 编排脚本。
- 做完如何判断有没有用
  - 旧 `tools.run_stock_selector_quality_repair._apply_factor_matrix_experiment_record` 与 `_refresh_factor_matrix_experiment_buckets` 可调用；
  - 单测确认旧入口真实指向 flow helper；
  - experiment record 应用、去重排序、pending/rejected 分桶关键字段保持原语义；
  - 不写 factor matrix、不 replace staging、不扫描/rebuild history、不触发 retrain/adopt、不写 selector registry、不改 manifest/latest/history。
- 影响面结论
  - 数据源：无新增数据源；只读取调用方传入的 `matrix / report / manifest_payload / manifest_path`。
  - 消费者：factor matrix update/rebuild 的 experiment record 应用与 pending/rejected 分桶；旧 CLI/helper import surface。
  - 确认不受影响：factor matrix 实际写盘、staging replace、history rebuild、current production 同步、paired-control pruning、LGBM retrain、auto adopt、selector registry 写入、manifest/latest/history 路径、训练参数、adopt readiness、recommendation_status 和 next_action 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：factor matrix experiment record 窄测 `1 passed, 45 deselected`。
  - Docker/app：selector repair 目标单测 `46 passed`。

### `run_stock_selector_quality_repair.py` factor matrix current production registry sync 只读壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_sync_factor_matrix_current_production_from_registry` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 该 helper 只读取 `stock_selector_registry__global.json` 当前版本 metadata 与其 manifest，组装 factor matrix 内存里的 current production 展示字段。下沉后，CLI 主脚本少承担 registry/manifest metadata 读法细节，factor matrix artifact 逻辑继续收口到 flow helper。
- 做完如何判断有没有用
  - 旧 `tools.run_stock_selector_quality_repair._sync_factor_matrix_current_production_from_registry` 可调用；
  - 单测确认旧入口真实指向 flow helper；
  - registry current version、manifest path、feature scope 与 per-trader active scope 同步语义保持不变；
  - 不写 factor matrix、不 replace staging、不写 selector registry、不改 manifest/latest/history、不触发 retrain/adopt。
- 影响面结论
  - 数据源：只读 `runtime_dir / stock_selector_registry__global.json` 与 registry metadata 指向的 manifest。
  - 消费者：factor matrix rebuild 末尾的 current production 同步、旧 CLI/helper import surface。
  - 确认不受影响：factor matrix 实际写盘、staging replace、history rebuild 主流程、experiment record 组装、review status 判定、pending/rejected 分桶、paired-control pruning、LGBM retrain、auto adopt、selector registry 写入、manifest/latest/history 路径、训练参数、adopt readiness、recommendation_status 和 next_action 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：factor matrix registry sync 窄测 `1 passed, 46 deselected`。
  - Docker/app：selector repair 目标单测 `47 passed`。

### `run_stock_selector_quality_repair.py` factor matrix adopted current production 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_apply_factor_matrix_current_production_when_adopted` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 该 helper 只判断 `adopt_result.success` 后，把已构造好的 context 交给 current production artifact helper。它不执行 adopt、不读写 registry、不写 factor matrix，只是内存 artifact wrapper。下沉后，factor matrix current production 相关组装逻辑更集中。
- 做完如何判断有没有用
  - 旧 `tools.run_stock_selector_quality_repair._apply_factor_matrix_current_production_when_adopted` 可调用；
  - 单测确认旧入口真实指向 flow helper；
  - adopt_result false 时不改矩阵，true 时 current production 字段保持原语义；
  - 不写 factor matrix、不 replace staging、不写 selector registry、不改 manifest/latest/history、不触发 retrain/adopt。
- 影响面结论
  - 数据源：无新增数据源；只读取调用方传入的内存 context。
  - 消费者：factor matrix update 中 adopt 成功后的 current production artifact 展示；旧 CLI/helper import surface。
  - 确认不受影响：factor matrix 实际写盘、staging replace、history rebuild 主流程、registry current 指针、manifest/latest/history、LGBM retrain、auto adopt、训练参数、adopt readiness、recommendation_status 和 next_action 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：factor matrix adopted current production 窄测 `1 passed, 47 deselected`。
  - Docker/app：selector repair 目标单测 `48 passed`。

### `run_stock_selector_quality_repair.py` priority label context / delta status 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_priority_repair_delta_status` 与 `_build_priority_repair_label_context` 下沉到已有 `tools/stock_selector_quality_repair_priority_plan_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 这两个 helper 只负责把 paired-control delta 映射为 `missing/negative/flat/positive`，以及根据当前 label version 生成 priority label context；它们不计算 `recommendation_status`、不生成 `next_action`、不触发 retrain/adopt、不写 selector registry、不改 factor matrix、不改变 manifest/latest/history。放到 priority helper 后，CLI 主脚本少承担 priority plan 的只读上下文字段细节。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._priority_repair_delta_status` 与 `_build_priority_repair_label_context` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_priority_plan_helpers.py`；
  - delta status 映射和 opportunistic priority label active match 语义保持不变；
  - Docker/app 目标 ruff 与 selector repair 固定目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 delta、trader_type 与 current_label_versions。
  - 消费者：priority repair plan 的 label context、paired-control delta summary；旧 CLI/helper import surface 保持。
  - 确认不受影响：priority recommendation status、next_action、follow-up command、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径、训练参数、factor matrix 写盘和 adopt readiness 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_priority_plan_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：priority label context 窄测 `1 passed, 30 deselected`。
  - Docker/app：selector repair 固定目标回归 `31 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_priority_plan_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py docs/tech_debt_governance.md` passed，仅 CRLF/LF warning。

### `stock_selector_quality_repair_flow_helpers.py` paired-control effective scope helper 拆薄（2026-06-20，北京时间）

- 我们想做什么
  - 避免 selector repair 治理从“胖 CLI”变成“胖 flow helper”，将 paired-control effective scope / scope audit / metadata merge 这一组纯内存 helper 从 `tools/stock_selector_quality_repair_flow_helpers.py` 拆到专用模块 `tools/stock_selector_quality_repair_paired_scope_helpers.py`，原 flow helper 继续 re-export 旧函数名。
- 为什么要做
  - 这组函数只负责根据 paired-control role、target trader 和 feature scope override 计算公平对照用的 effective scope 与审计说明；它不执行 LGBM retrain、不触发 adopt、不写 selector registry、不改 manifest/latest/history、不改 factor matrix。拆成独立模块后，后续维护 paired-control scope 规则时不用进入 3000+ 行 flow helper，也减少误碰 retrain/adopt 路径的概率。
- 做完如何判断有没有用
  - 旧 `tools.run_stock_selector_quality_repair._build_effective_paired_control_scope_spec` 和 `_effective_scope_ids_by_trader` 仍可调用；
  - `flow_helpers` 仍保留旧 re-export，单测确认旧入口与 flow helper 都真实指向新 paired scope helper；
  - effective scope payload、ignored override、warning 文案和 audit 字段保持不变；
  - Docker/app 目标 ruff 与 selector repair 固定目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 trader、scope spec 和 paired-control role。
  - 消费者：selector repair 报告中的 paired-control effective scope / audit、旧 CLI helper import surface、相关单测。
  - 确认不受影响：CLI 参数、report schema、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径、训练参数、factor matrix 写入、recommendation_status 和 next_action 均不变。
  - 回滚方式：还原 `tools/stock_selector_quality_repair_flow_helpers.py`、删除 `tools/stock_selector_quality_repair_paired_scope_helpers.py`、还原 `tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：effective scope 窄测 `1 passed, 27 deselected`。
  - Docker/app：selector repair 固定目标回归 `28 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_flow_helpers.py tools/stock_selector_quality_repair_paired_scope_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py docs/tech_debt_governance.md` passed。

### `stock_selector_quality_repair_flow_helpers.py` paired-control report extractor 拆薄（2026-06-20，北京时间）

- 我们想做什么
  - 继续避免 selector repair 治理从“胖 CLI”转移成“胖 flow helper”，把 `_extract_paired_control_identity` 与 `_collect_report_frozen_snapshot_paths` 从 `tools/stock_selector_quality_repair_flow_helpers.py` 迁到 `tools/stock_selector_quality_repair_paired_scope_helpers.py`，flow helper 和旧 CLI 入口继续 re-export 旧函数名。
- 为什么要做
  - 这两个 helper 只从 selector repair report dict 中读取 paired-control run/role 与 frozen snapshot 路径，并做空值过滤和去重；它们不删除文件、不决定保留数量、不触发 retrain/adopt、不写 selector registry、不改 factor matrix、不改变 manifest/latest/history。放到 paired scope helper 后，paired-control 相关报告读取和 effective scope 规则集中在同一专用模块。
- 做完如何判断有没有用
  - 旧 `tools.run_stock_selector_quality_repair._extract_paired_control_identity` 与 `_collect_report_frozen_snapshot_paths` 仍可调用；
  - `flow_helpers` 仍保留旧 re-export，单测确认旧 CLI 入口与 flow helper 都真实指向 `paired_scope_helpers`；
  - paired-control identity 优先 retrain_result、snapshot path 去重顺序和空值过滤口径保持不变；
  - Docker/app 目标 ruff 与 selector repair 目标单测通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 selector repair report dict。
  - 消费者：paired-control retention/prune 前的 report identity/path 读取、旧 CLI helper import surface、相关单测。
  - 确认不受影响：prune/delete 实际逻辑、CLI 参数、report schema、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径、训练参数、factor matrix 写入、recommendation_status 和 next_action 均不变。
  - 回滚方式：还原 `tools/stock_selector_quality_repair_flow_helpers.py`、`tools/stock_selector_quality_repair_paired_scope_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：paired-control report extractor 窄测 `1 passed, 48 deselected`。
  - Docker/app：`tests/unit/tools/test_run_stock_selector_quality_repair.py` 为 `49 passed`。

### `run_stock_selector_quality_repair.py` priority quality payload 只读读取壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_load_priority_repair_record_quality_payload` 下沉到已有 `tools/stock_selector_quality_repair_priority_plan_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 该 helper 只根据 priority repair 记录中的 `stock_selection_quality_history_path` 读取已有 quality history JSON，用于后续 paired delta / review context 读板；它不运行训练、不写 selector registry、不改 manifest/latest/history、不触碰 factor matrix 写入、adopt、`recommendation_status` 或 `next_action`。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._load_priority_repair_record_quality_payload` 仍可调用；
  - 单测确认旧入口真实指向 priority helper；
  - 相对路径读取、缺失路径和空记录返回 `{}` 的 fallback 口径不变；
  - Docker/app 目标 ruff 与 selector repair 目标回归通过。

- 影响面结论
  - 数据源：只读 `runtime_data/stock_selection_quality_history/*.json` 或记录中给出的既有 quality history 路径。
  - 消费者：priority repair paired delta summary / review context、旧 CLI helper import surface、相关单测。
  - 确认不受影响：CLI 参数、report schema、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径、训练参数、factor matrix 写入、`recommendation_status` 和 `next_action` 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_priority_plan_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：priority quality payload 窄测 `1 passed, 37 deselected`。
  - Docker/app：selector repair 固定目标回归 `38 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_priority_plan_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py docs/tech_debt_governance.md` passed，仅 CRLF/LF warning。

### `run_stock_selector_quality_repair.py` priority paired delta summary 只读壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_build_priority_repair_paired_delta_summary` 下沉到已有 `tools/stock_selector_quality_repair_priority_plan_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 该 helper 只读取 baseline/candidate 的 quality history 与 final score layer，组装 priority repair review 的 paired delta 摘要；它不运行 LGBM retrain、不触发 auto adopt、不写 selector registry、不改 manifest/latest/history、不改 factor matrix、不决定 `recommendation_status` 或 `next_action`。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._build_priority_repair_paired_delta_summary` 仍可调用；
  - 单测确认旧入口真实指向 priority helper；
  - positive delta、materiality、baseline/candidate run id、candidate metadata 输出口径不变；
  - Docker/app 目标 ruff 与 selector repair 目标回归通过。

- 影响面结论
  - 数据源：只读 priority repair 记录与其引用的既有 `stock_selection_quality_history` 文件。
  - 消费者：priority repair review context、priority repair recommendation row 的 paired delta readout、旧 CLI helper import surface、相关单测。
  - 确认不受影响：CLI 参数、report schema、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径、训练参数、factor matrix 写入、`recommendation_status` 和 `next_action` 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_priority_plan_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：priority paired delta summary 窄测 `1 passed, 38 deselected`。
  - Docker/app：selector repair 固定目标回归 `39 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_priority_plan_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py docs/tech_debt_governance.md` passed，仅 CRLF/LF warning。

### `run_stock_selector_quality_repair.py` priority review context 只读壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续 thin-wrapper 治理 `tools/run_stock_selector_quality_repair.py`，把 `_build_priority_repair_review_context` 下沉到已有 `tools/stock_selector_quality_repair_priority_plan_helpers.py`，主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 该 helper 只汇总 pending/history、paired delta summaries、latest scope summary 与 review_state，供后续 recommendation context 读取；它不运行 LGBM retrain、不触发 auto adopt、不写 selector registry、不改 manifest/latest/history、不改 factor matrix，也不直接决定 `recommendation_status` 或 `next_action`。
- 做完如何判断有没有用
  - 旧的 `tools.run_stock_selector_quality_repair._build_priority_repair_review_context` 仍可调用；
  - 单测确认旧入口真实指向 priority helper；
  - matching pending/history、paired_delta_summaries、latest_scope_summary、review_state 输出口径不变；
  - Docker/app 目标 ruff 与 selector repair 目标回归通过。

- 影响面结论
  - 数据源：只读 priority repair pending/history 记录与其引用的既有 quality history 文件。
  - 消费者：priority repair recommendation context 的 readout 输入、旧 CLI helper import surface、相关单测。
  - 确认不受影响：CLI 参数、report schema、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径、训练参数、factor matrix 写入、`recommendation_status` 和 `next_action` 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_priority_plan_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：priority review context 窄测 `1 passed, 39 deselected`。
  - Docker/app：selector repair 固定目标回归 `40 passed`。
  - `git diff --check -- tools/run_stock_selector_quality_repair.py tools/stock_selector_quality_repair_priority_plan_helpers.py tests/unit/tools/test_run_stock_selector_quality_repair.py docs/tech_debt_governance.md` passed，仅 CRLF/LF warning。

### `run_stock_selector_quality_repair.py` CLI kwargs 组装壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin-wrapper 化，把 `main()` 中从 argparse args 到 `run_stock_selector_quality_repair(...)` kwargs 的长参数映射下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py::_build_selector_repair_cli_kwargs`。
- 为什么要做
  - 这段逻辑只解析 CLI 字符串、JSON 文本/路径、默认值和 `history_only -> write` 映射。它不执行 retrain、不触发 auto adopt、不读写 selector registry、不改 manifest/latest/history、不改 factor matrix，也不改变 paired-control、`recommendation_status`、`next_action` 或训练参数。
- 做完如何判断有没有用
  - 主脚本 `main()` 只保留路径解析、factor-matrix rebuild 特例和一次 `run_stock_selector_quality_repair(**kwargs)` 调用；
  - 旧 `tools.run_stock_selector_quality_repair._build_selector_repair_cli_kwargs` 仍可调用；
  - 单测确认 trader CSV、JSON 文本/路径、exclude 列表、history-only、paired-control keep 默认值等映射保持。

- 影响面结论
  - 数据源：无新增数据源；只读取 CLI args 与传入的 runtime/model/as_of/manifest path。
  - 消费者：`run_stock_selector_quality_repair.py::main`、旧 CLI helper import surface、`tests/unit/tools/test_run_stock_selector_quality_repair.py`。
  - 确认不受影响：CLI 参数名、report schema、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径、训练参数、factor matrix 写入、`recommendation_status` 和 `next_action` 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：CLI kwargs 窄测 `1 passed, 48 deselected`。
  - Docker/app：`tests/unit/tools/test_run_stock_selector_quality_repair.py` 为 `49 passed`。

### `run_stock_selector_quality_repair.py` CLI parser 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin-wrapper 化，把 `_build_parser` 从 `tools/run_stock_selector_quality_repair.py` 下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py`；主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 这段逻辑只构造 argparse 参数定义与默认值。它不解析 runtime 数据、不执行 retrain、不触发 auto adopt、不写 selector registry、不改 manifest/latest/history、不改 factor matrix，也不改变 paired-control、`recommendation_status`、`next_action` 或训练参数。
- 做完如何判断有没有用
  - 旧 `tools.run_stock_selector_quality_repair._build_parser` 仍可调用；
  - 单测确认旧入口真实指向 `stock_selector_quality_repair_flow_helpers.py`；
  - trader 默认值、alignment mode、history-only、paired-control keep 默认值和核心参数解析保持不变。

- 影响面结论
  - 数据源：无新增数据源；只构造 CLI parser。
  - 消费者：`run_stock_selector_quality_repair.py::main`、旧 CLI helper import surface、`tests/unit/tools/test_run_stock_selector_quality_repair.py`。
  - 确认不受影响：CLI 参数名、report schema、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径、训练参数、factor matrix 写入、prune/delete、`recommendation_status` 和 `next_action` 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：CLI parser 窄测 `1 passed, 49 deselected`。
  - Docker/app：`tests/unit/tools/test_run_stock_selector_quality_repair.py` 为 `50 passed`。
  - Docker/app：diff check passed，仅 CRLF/LF warning。

### `run_stock_selector_quality_repair.py` request context 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续工具脚本 thin-wrapper 化，把 `run_stock_selector_quality_repair(...)` 末尾给 report 和 `inputs` 补 `alignment_mode / request_source` 的纯字段壳，下沉到已有 `tools/stock_selector_quality_repair_flow_helpers.py::_apply_selector_quality_repair_request_context`；主脚本仍通过旧同名入口暴露。
- 为什么要做
  - 这段逻辑只规范化 request context 并写入内存 report payload，便于后续读板区分正式当前、研究对照或历史基线请求来源。它不触发 retrain、不触发 auto adopt、不写 selector registry、不改 manifest/latest/history、不改 factor matrix，也不改变 paired-control、`recommendation_status`、`next_action` 或训练参数。
- 做完如何判断有没有用
  - 旧 `tools.run_stock_selector_quality_repair._apply_selector_quality_repair_request_context` 可调用；
  - 单测确认旧入口真实指向 flow helper；
  - `alignment_mode` 仍按 `_normalize_alignment_mode` 回退到 `formal-current`，空 `request_source` 仍回退到 `cli`；
  - `report["inputs"]` 中继续保留同名字段。

- 影响面结论
  - 数据源：无新增数据源；只处理函数入参中的内存 report、alignment mode 和 request source。
  - 消费者：`run_stock_selector_quality_repair(...)` 返回的 selector repair report、旧 CLI helper import surface、`tests/unit/tools/test_run_stock_selector_quality_repair.py`。
  - 确认不受影响：CLI 参数名、report schema 既有字段、LGBM retrain、auto adopt、registry 写入、manifest/latest/history 路径、训练参数、factor matrix 写入、prune/delete、`recommendation_status` 和 `next_action` 均不变。
  - 回滚方式：还原 `tools/run_stock_selector_quality_repair.py`、`tools/stock_selector_quality_repair_flow_helpers.py`、`tests/unit/tools/test_run_stock_selector_quality_repair.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/tools/test_run_stock_selector_quality_repair.py` 为 `51 passed`。

### `generate.py` runtime helper 解析壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `_GenerationRuntimeHelpers` 数据壳与 `_resolve_generation_runtime_helpers` 下沉到已有 `trading_plan_generation_shared.py`，并在 `_generate.py` 保留旧下划线别名。
- 为什么要做
  - 该 helper 只负责把 `TradingPlanGenerationRuntime` 中已经存在的依赖函数和 shared helper 打包给 `generate_trading_plan_for_date` 使用；它不生成订单、不计算仓位、不改写 `risk_hard_limits`、不决定 governance cap、Team Signals 或 Position Sizing 正常路径，也不写 latest/history/manifest。放到 shared 后，`_generate.py` 少维护一段 runtime 接线壳，后续主生成文件更集中于编排。
- 做完如何判断有没有用
  - 旧的 `gen._GenerationRuntimeHelpers` 和 `gen._resolve_generation_runtime_helpers` 仍可调用；
  - 单测确认旧入口真实指向 `trading_plan_generation_shared.GenerationRuntimeHelpers / resolve_generation_runtime_helpers`；
  - runtime fake 依赖仍能被完整解析，说明没有绕过 DI 或偷偷恢复主 facade 直连；
  - Docker/app 目标 ruff 与交易生成固定目标回归通过。

- 影响面结论
  - 数据源：无变化；只读取当前内存中的 `TradingPlanGenerationRuntime` 对象。
  - 消费者：`generate_trading_plan_for_date` 的 runtime helper 解包、runtime 依赖边界测试；旧 `_generate.py` helper import surface 保持。
  - 确认不受影响：正式订单、资金、仓位、risk hard limits、governance cap、Team Signals 正常路径、Position Sizing 正常路径、模型产物、latest/history/manifest、写盘路径均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_runtime.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：runtime helper 窄测 `4 passed`。
  - Docker/app：交易生成固定目标回归 `52 passed`。
  - `git diff --check -- zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py zservices/trading/trading_plan_generation_shared.py tests/unit/zservices/test_trading_plan_generation_runtime.py` passed。

### `generate.py` account cost price 提取壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `_extract_cost_price_by_symbol_from_account_config` 的真实实现下沉到 `trading_plan_generation_shared.py::extract_cost_price_by_symbol_from_account_config`，并在 `_generate.py` 保留旧下划线别名。
- 为什么要做
  - 该 helper 只从 `account_config.positions` 中提取正数 `cost_price` 字典，供 trading policy 读入已有成本价。它不读写文件、不生成订单、不计算仓位、不改 `risk_hard_limits`、不改变 trading policy 决策函数、不写 latest/history/manifest。放到 shared 后，`_generate.py` 少维护一段纯字段提取壳。
- 做完如何判断有没有用
  - 旧 `gen._extract_cost_price_by_symbol_from_account_config` 仍可调用；
  - 单测确认旧入口真实指向 shared helper；
  - 非 dict positions、缺失/负数/零/坏 `cost_price` 仍被过滤，只保留正数成本价。

- 影响面结论
  - 数据源：无新增数据源；只处理函数入参中的 `account_config` 内存字典。
  - 消费者：`_apply_trading_policy_to_canonical_default_team_signals` 调用前的成本价映射、旧 `_generate.py` helper import surface、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py`。
  - 确认不受影响：正式订单、资金、仓位、risk hard limits、governance cap、Team Signals 正常路径、Position Sizing 正常路径、trading policy apply 语义、模型产物、latest/history/manifest、写盘路径均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 为 `62 passed`。

### `generate.py` base plan diagnostics 只读壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把主函数中组合 `universe_exclusions / portfolio / risk_reentry_governance / executable_orders` 的 facts-only diagnostics 片段下沉到 `trading_plan_generation_service_team_diagnostics.py::_attach_base_plan_diagnostics`，并在 `_generate.py` 保留旧下划线入口。
- 为什么要做
  - 这段逻辑只把已经产生的快照、风控 evidence 和执行转换诊断放进 `plan_diagnostics`，不生成信号、不构建订单、不计算仓位、不决定 risk hard limits、不写 latest/history/manifest。下沉后，`generate_trading_plan_for_date` 主体少维护一段报告组装细节，更集中于编排。
- 做完如何判断有没有用
  - 旧 `gen._attach_base_plan_diagnostics` 可调用，并由单测确认真实指向 `team_diagnostics._attach_base_plan_diagnostics`；
  - 单测锁住 `portfolio`、`universe_exclusions`、`risk_reentry_governance`、`executable_orders.summary` 四个诊断字段；
  - Docker/app 目标 ruff 与交易生成 plan_inputs 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参中的 diagnostics、snapshot universe exclusions、portfolio diag、risk hard limits evidence 和 exec diag。
  - 消费者：正式计划 `diagnostics` 读板、交易生成 plan_inputs 单测、旧 `_generate.py` 私有 helper import surface。
  - 确认不受影响：正式订单、资金、仓位、risk hard limits 裁决、governance cap、Team Signals 正常路径、Position Sizing 正常路径、模型产物、latest/history/manifest、计划落盘路径均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_service_team_diagnostics.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：base plan diagnostics 窄测 `1 passed, 42 deselected`。
  - Docker/app：交易生成 plan_inputs 目标回归 `43 passed`。

### `generate.py` plan output paths 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 canonical / governed / formal baseline / formal default entry 的输出路径组合收口到 `trading_plan_generation_shared.py::resolve_plan_output_paths`，并在 `_generate.py` 保留旧下划线入口。
- 为什么要做
  - 这段逻辑只负责根据 `output_dir` 与 `trader_type` 计算现有 artifact 路径，不写文件、不决定 governed 是否采用、不改正式计划文件名、不改写盘顺序。放到 shared 后，`generate_trading_plan_for_date` 主体不再直接维护路径拼装细节，正式 final/baseline/default 兼容入口规则更集中。
- 做完如何判断有没有用
  - 旧 `gen._resolve_plan_output_paths` 可调用，并由单测确认真实指向 `shared.resolve_plan_output_paths`；
  - default 仍解析为 `trading_plan_final.json / trading_plan_governed_final.json / trading_plan_baseline.json / trading_plan_default.json`；
  - per-trader 仍解析为 `trading_plan_{trader}.json / trading_plan_governed_{trader}.json`，且不生成 formal baseline/default 兼容入口；
  - Docker/app 目标 ruff 与交易生成 plan_inputs 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参 `output_dir / trader_type`。
  - 消费者：正式计划写盘路径、governed artifact 写盘路径、formal default 兼容入口、offline eval / evidence 读取和相关单测。
  - 确认不受影响：正式订单、资金、仓位、risk hard limits、governance cap、Team Signals 正常路径、Position Sizing 正常路径、模型产物、latest/history/manifest、实际写盘 helper 均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：plan output paths 窄测 `1 passed, 43 deselected`。
  - Docker/app：交易生成 plan_inputs 目标回归 `44 passed`。

### `generate.py` per-trader no-signal fallback reason 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 per-trader fail-fast 无信号分支里的 fallback reason 解析收口到 `trading_plan_generation_service_team_diagnostics.py::_resolve_per_trader_no_signal_reason`，并在 `_generate.py` 保留旧下划线入口。
- 为什么要做
  - 这段逻辑只从已有 `symbols_for_orders / snapshot_path / plan_diagnostics` 中选择稳定 reason，用于生成 `no_signals` 计划的解释文本。它不生成订单、不读取或写入数据、不改变风险裁决、不计算仓位，也不影响 Team Signals 或 Position Sizing 正常路径。下沉后主生成函数少维护一段 fallback 解释壳，诊断/解释逻辑继续向 diagnostics helper 集中。
- 做完如何判断有没有用
  - 旧 `gen._resolve_per_trader_no_signal_reason` 可调用，并由单测确认真实指向 diagnostics helper；
  - `snapshot_path` 缺失时仍可输出 `no_candidates`；
  - trader diagnostics 中的精确 reason 优先，其次读取顶层 diagnostics reason；
  - Docker/app 目标 ruff 与交易生成 fallback 相关测试通过。

- 影响面结论
  - 数据源：无新增数据源；只读取函数入参与现有 diagnostics payload。
  - 消费者：per-trader `no_signals` 计划 reason、offline eval / evidence 的 no-signal 解释读板、相关单测。
  - 确认不受影响：正式订单、资金、仓位、risk hard limits、governance cap、Team Signals 正常路径、Position Sizing 正常路径、模型产物、latest/history/manifest、调度入口和写盘路径均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_service_team_diagnostics.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：fallback reason 窄测 `3 passed, 42 deselected`。
  - Docker/app：交易生成 plan_inputs 目标回归 `45 passed`。
  - Docker/app：empty candidates 目标回归 `2 passed`。

### `generate.py` plan artifact runtime context 拆包壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 `plan_artifact_context` 中 `generated_at / trader_type_label / metadata / artifact paths` 的类型收窄与字段拆包，下沉到 `trading_plan_generation_shared.py::unpack_plan_artifact_runtime_context`，并在 `_generate.py` 保留旧下划线入口。
- 为什么要做
  - 这段逻辑只把已经生成的 artifact runtime context 规范化为字符串路径和 dict metadata。它不读取或写入文件、不生成订单、不计算仓位、不改变 `risk_hard_limits`、不决定 governance cap、不进入 Team Signals 或 Position Sizing 正常路径，也不改变正式计划写盘选择。
- 做完如何判断有没有用
  - 旧 `gen._unpack_plan_artifact_runtime_context` 可调用，并由单测确认真实指向 shared helper；
  - 单测确认 `generated_at / trader_type_label / market_env_metadata / stock_selection_metadata / rl_runtime_metadata / canonical_path / governed_path / formal_*_path` 的收窄口径保持；
  - Docker/app 目标 ruff、窄测和交易生成 plan_inputs 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取内存中的 `plan_artifact_context`。
  - 消费者：`generate_trading_plan_for_date` 的 official/governed/held-add artifact 组装、旧 `_generate.py` 私有 helper import surface、相关单测。
  - 确认不受影响：正式订单、资金、仓位、risk hard limits、governance cap、Team Signals 正常路径、Position Sizing 正常路径、模型产物、latest/history/manifest、实际写盘 helper 和计划文件路径均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_shared.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：artifact runtime context 拆包窄测 `2 passed, 58 deselected`。
  - Docker/app：交易生成 plan_inputs 目标回归 `60 passed`。

### `generate.py` held-add 实验 runtime diagnostics 壳下沉（2026-06-20，北京时间）

- 我们想做什么
  - 继续低风险治理 `trading_plan_generation_service_generate.py`，把 held-add 实验分支中 `target_position_compare_preview` 与 `executable_orders` 诊断字段附加逻辑，下沉到 `trading_plan_generation_service_held_action_helpers.py::_attach_held_add_experiment_runtime_diagnostics`。
- 为什么要做
  - 这段逻辑只把已经生成的 baseline/experiment signals 和订单构建结果写入实验 diagnostics，用于 offline_eval / promotion evidence 读板解释。它不决定是否启用 held-add 实验、不生成信号、不构建订单、不改 risk hard limits、不计算仓位、不写 latest/history/manifest，也不改变正式计划写盘选择。
- 做完如何判断有没有用
  - 旧 `gen._attach_held_add_experiment_runtime_diagnostics` 可调用，并由单测确认真实指向 held-action helper；
  - 单测确认 compare preview 与 executable_orders 字段保持；
  - Docker/app 目标 ruff、窄测和交易生成 plan_inputs 目标回归通过。

- 影响面结论
  - 数据源：无新增数据源；只读取内存中的 baseline signals、experiment signals 与 exec diag。
  - 消费者：held-add 实验计划 diagnostics、offline_eval / promotion evidence 的实验解释读板、旧 `_generate.py` 私有 helper import surface、相关单测。
  - 确认不受影响：正式订单、资金、仓位、risk hard limits、governance cap、Team Signals 正常路径、Position Sizing 正常路径、模型产物、latest/history/manifest、实验触发条件、实验信号生成、订单构建和实际写盘 helper 均不变。
  - 回滚方式：还原 `trading_plan_generation_service_generate.py`、`trading_plan_generation_service_held_action_helpers.py`、`tests/unit/zservices/test_trading_plan_generation_service_generate_plan_inputs.py` 与本记录即可。
- 本轮验证结果
  - Docker/app：ruff passed。
  - Docker/app：held-add runtime diagnostics 窄测 `3 passed, 58 deselected`。
  - Docker/app：交易生成 plan_inputs 目标回归 `61 passed`。

### README：RL manual compat 重复口径下沉（2026-06-20，北京时间）

- 我们想做什么
  - 精简 README 中手工正式训练兼容外壳的重复说明，只保留当前入口、旧 high-budget 入口只是薄兼容壳、不得误读为第二条训练主链，并把并发、容器、续训护栏和旧别名细节下沉到既有权威文档。
- 为什么要做
  - `tools/run_rl_manual_compat_training.py` 的 thin-wrapper 治理和 `tests/unit/test_run_rl_high_budget_training.py` 已经锁住旧兼容面；README 继续展开同一段细节会让入口文档变成“补设计”的长说明。保留入口 + 禁止误读 + 权威链接更利于新 AI 快速找对正式链路。
- 做完如何判断有没有用
  - README 仍能回答当前正式手工训练入口是谁；
  - README 明确 `run_rl_high_budget_training.py` 只是兼容壳，不是第二条训练主链；
  - 细节统一指向 `docs/architecture/RL_TRAINING_GOVERNANCE.md` 与 `docs/howto/rl_training_workspace.md`，不新增第二套文档。

- 影响面结论
  - 数据源：无；纯文档。
  - 消费者：新 AI / 人工读 README、RL 训练入口读法；代码、CLI、manifest、latest/history、模型产物均不受影响。
  - 回滚方式：还原 `README.md` 与本治理记录的本次改动即可。
- 本轮验证结果
  - `git diff --check` passed。

### README：RL cache / container 训练细节压缩（2026-06-20，北京时间）

- 我们想做什么
  - 精简 README 中 RL 训练加速、缓存治理、Redis 试点、prepared cache 和容器路由的重复细节，只保留当前入口、关键红线和权威文档链接。
- 为什么要做
  - `TRAINING_CONTAINER_ROUTING.md` 已承接容器路由与重 I/O 存储分层；`RL_TRAINING_GOVERNANCE.md` 已承接 RL 训练治理；Redis readout cache 有只读诊断工具。README 继续展开缓存分类、试点实现、TTL、容器解释和 key 规则，会再次变成补设计文档。
- 做完如何判断有没有用
  - README 仍明确 RL 长跑优先 `scheduler_iofast`，正式下载和日常调度仍属 `scheduler`；
  - README 仍明确 Redis 只能做短 TTL、可丢弃、可重建的只读 readout cache，不能承载模型、训练样本、latest/history/manifest 或正式裁决输入；
  - README 仍保留 prepared cache 的红线：只缓存可再生中间物，不缓存模型、不改采样、不改 observation 契约。

- 影响面结论
  - 数据源：无；纯文档。
  - 消费者：新 AI / 人工读 README、RL 长跑容器和缓存读法；代码、CLI、训练 schedule、registry、manifest、latest/history、模型产物均不受影响。
  - 回滚方式：还原 `README.md` 与本治理记录的本次改动即可。
- 本轮验证结果
  - Docker/app：`git diff --check -- README.md docs/tech_debt_governance.md` passed。
  - README 当前 `1028` 行；RL cache / container 细节转看 `TRAINING_CONTAINER_ROUTING.md`、`RL_TRAINING_GOVERNANCE.md` 与 Redis 只读诊断工具；重复的 smoke / prepared cache 句已由 `最小 smoke` 与 `训练加速与缓存` 小节承接。

### README：RL manifest / smoke / cache 字段细节继续下沉（2026-06-20，北京时间）

- 我们想做什么
  - 在前序 README 瘦身基础上，继续压缩 `RL 训练产物` 段中 manifest 关键字段、最小 smoke、Redis / prepared cache / 容器路由的重复细节，只保留正式产物入口、训练入口、进度读板和权威文档链接。
- 为什么要做
  - 这些字段和运行细节已经由 `docs/architecture/RL_TRAINING_GOVERNANCE.md`、`docs/architecture/TRAINING_CONTAINER_ROUTING.md`、`docs/howto/rl_training_workspace.md` 与 `docs/architecture/RL_MAINLINE_GUIDE.md` 承接；README 继续维护字段清单和缓存细节，会让入口文档重新变成训练治理长文档。
- 做完如何判断有没有用
  - README 仍能回答 RL 正式训练主链、手工正式训练兼容入口、旧 high-budget 兼容别名、active task 进度读法；
  - 训练 manifest 字段、smoke 边界、缓存 key / TTL / 容器路由细节统一回到权威文档；
  - README 当前约 `552` 行。

- 影响面结论
  - 数据源：无；纯文档。
  - 消费者：新 AI / 人工读 README、RL 训练入口读法；代码、CLI、训练 schedule、registry、manifest、latest/history、模型产物均不受影响。
  - 回滚方式：还原 `README.md` 与本治理记录即可。
- 本轮验证结果
  - Docker/app：`git diff --check -- README.md docs/tech_debt_governance.md` passed。

### README：LGBM selector 实验细节重复口径下沉（2026-06-20，北京时间）

- 我们想做什么
  - 精简 README 中 LGBM selector 历史版本、paired-control、缓存加速、因子晋级、复跑纪律、selector 修题评价和 profitability_gate 的重复细节，只保留当前正式入口、正式读法和禁止误读。
- 为什么要做
  - 这些细节已经由 `docs/architecture/MODEL_VERSION_REGISTRY.md`、`docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md`、`docs/architecture/PROJECT_CONTRACTS.md` 和 `tools/run_stock_selector_quality_repair.py` 的目标测试承接。README 继续展开会让入口文档变成补设计文档，增加新 AI 误把历史实验流水当当前主链的风险。
- 做完如何判断有没有用
  - README 仍能回答当前 LGBM 正式特征、正式 registry / factor matrix 读法、统一修题入口；
  - README 明确 paired-control / 因子晋级 / 历史版本细节看权威文档；
  - README 保留 `profitability_gate` 只作软提醒的禁止误读口径；
  - 不新增第二套文档或第二套 selector 主链。

- 影响面结论
  - 数据源：无；纯文档。
  - 消费者：新 AI / 人工读 README、selector 修题入口读法；代码、CLI、registry、manifest、latest/history、模型产物均不受影响。
  - 回滚方式：还原 `README.md` 与本治理记录的本次改动即可。
- 本轮验证结果
  - `git diff --check -- README.md docs/tech_debt_governance.md` passed。
  - README 当前 `1169` 行；保留 `run_stock_selector_quality_repair.py`、`MODEL_VERSION_REGISTRY.md`、`STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md`、`PROJECT_CONTRACTS.md` 与 `profitability_gate` 软提醒入口。

### README：selector score-return 诊断长说明下沉（2026-06-20，北京时间）

- 我们想做什么
  - 精简 README 顶部 `build_selection_score_saturation_diagnostics.py` 与 `selector_score_return_blend_v1` 的长说明，只保留当前工具入口、正式 blend 当前事实和禁止误读。
- 为什么要做
  - selector score-return 诊断的参数、隔离输出、候选计划 diff、正式改分前置条件和版本留痕，已经由 `STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md`、`MODEL_VERSION_REGISTRY.md`、`PROJECT_CONTRACTS.md`、工具脚本与治理记录承接。README 继续展开会把入口文档变成补设计文档，也增加把只读诊断误读为正式改分许可的风险。
- 做完如何判断有没有用
  - README 仍保留 `tools/diagnostics/build_selection_score_saturation_diagnostics.py`；
  - README 仍明确 `selector_score_return_blend_v1` 当前正式 blend 口径与 4 trader 原子生效要求；
  - README 仍明确禁止静默回退原始 `scores`，并说明诊断不改 selector registry、订单、仓位、scheduler 或模型产物。

- 影响面结论
  - 数据源：无；纯文档。
  - 消费者：新 AI / 人工读 README、selector score-return 诊断入口读法；代码、CLI、registry、manifest、latest/history、模型产物均不受影响。
  - 回滚方式：还原 `README.md` 与本治理记录的本次改动即可。
- 本轮验证结果
  - `git diff --check -- README.md` passed。
  - README 当前 `1157` 行；score-return 细节转看 `STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md`、`MODEL_VERSION_REGISTRY.md`、`PROJECT_CONTRACTS.md` 与本治理记录。

### README：LGBM current / style_fit 动态细节压缩（2026-06-20，北京时间）

- 我们想做什么
  - 继续精简 README 中 LGBM current、targeted adopt、runtime override 和 `style_fit shadow` 的动态细节，只保留正式读法、禁止误读和权威文档入口。
- 为什么要做
  - `MODEL_VERSION_REGISTRY.md` 已记录 selector current、trader scope / label 与 `style_fit_shadow_supervised` 当前版本；`PROJECT_CONTRACTS.md` 已承接 style_fit metadata、refresh/retrain、缺证据处理和正式混分纪律；`STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md` 已承接 targeted adopt 历史。README 继续维护同一组字段清单和阶段流水，会让入口文档再次变成补设计文档。
- 做完如何判断有没有用
  - README 仍能回答正式 selector 读哪里：`stock_selector_registry__global.json` 与 `stock_selector_factor_matrix.json.current_production`；
  - README 仍保留 `stable_selector_rerank_v4` 不属于当前正式 runtime 能力的禁止误读；
  - `style_fit shadow` 只在 README 保留正式边界和权威文档入口，不再重复列 metadata 字段、训练权重、refresh/retrain 细节。

- 影响面结论
  - 数据源：无；纯文档。
  - 消费者：新 AI / 人工读 README、LGBM selector 与 style_fit 正式读法；代码、CLI、registry、manifest、latest/history、模型产物均不受影响。
  - 回滚方式：还原 `README.md` 与本治理记录的本次改动即可。
- 本轮验证结果
  - `git diff --check -- README.md docs/tech_debt_governance.md` passed。
  - README 当前 `1164` 行；动态细节转看 `MODEL_VERSION_REGISTRY.md`、`PROJECT_CONTRACTS.md`、`STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md` 与 `share/contracts/model_version_contracts.py`。

### README：held-action / H2-H3 动态流水压缩（2026-06-20，北京时间）

- 我们想做什么
  - 精简 README 中 `held_action_score / formal_candidate / H2-H3 / replay` 的动态推进流水，只保留边界读法、正式读板入口和禁止误读。
- 为什么要做
  - `PROJECT_CONTRACTS.md` 已承接 held-action 的 shadow、formal_candidate、H2 same_direction_assist、H3 owner handoff / apply 边界、replay 隔离、禁止回灌 RL 与最小验证入口；`RL_MAINLINE_GUIDE.md` 和 `FIX_JIAQIANG_STAGE1_STATUS_CHECKLIST.md` 已承接职责迁移当前读法。README 继续维护 H2/H3 阶段流水会增加新 AI 把旧阶段语义当当前真实契约的风险。
- 做完如何判断有没有用
  - README 仍能回答 held-action 正式读板看哪里：`formal_evidence_summary`、`trading_plan_brief_last.json`、`review_case_pack_last.json`；
  - README 仍明确 shadow / formal_candidate / replay / readiness 不得读成无边界订单、仓位、Team Gate、RL reward/observation/action/label 放权；
  - 详细 H2/H3 阶梯、固定 latest/history、消费者和验证命令转看权威文档，不在 README 重复展开。

- 影响面结论
  - 数据源：无；纯文档。
  - 消费者：新 AI / 人工读 README、held-action / H2-H3 当前读法；代码、CLI、正式计划、账本、registry、manifest、latest/history、模型产物均不受影响。
  - 回滚方式：还原 `README.md` 与本治理记录的本次改动即可。
- 本轮验证结果
  - `git diff --check -- README.md docs/tech_debt_governance.md` passed。
  - README 当前 `1157` 行；动态细节转看 `PROJECT_CONTRACTS.md`、`RL_MAINLINE_GUIDE.md`、`FIX_JIAQIANG_STAGE1_STATUS_CHECKLIST.md` 与运行态读板。

### README：TradingPolicy shadow / continuation 长说明下沉（2026-06-20，北京时间）

- 我们想做什么
  - 精简 README 中 `market_fact_shadow_advice`、`market_fact_shadow_advice_v2`、`market_fact_attack_quality_shadow_v3` 与 `continuation_policy_v1` 的长说明，只保留当前事实：它们是 diagnostics/readback / facts-only，不是正式调仓、下单或模型输入开关。
- 为什么要做
  - 这些细节已经由 `docs/architecture/PROJECT_CONTRACTS.md` 和本治理文档承接；README 继续维护阈值、pilot 统计、历史字段兼容和阶段流水，会让入口文档变成补设计文档，也增加新 AI 把只读 shadow 误接成正式行为的风险。
- 做完如何判断有没有用
  - README 仍能回答市场事实 shadow 与 continuation 当前不能做什么：不得改变正式 `target_position`、订单、仓位、RL、selector 或 PositionSizing；
  - README 仍明确 continuation 顶层固定 `used_for_behavior=false / formal_use_allowed=false / formal_use_scope=diagnostic_only`；
  - 详细阈值、pilot 统计、历史兼容字段和未来重启条件转看 `PROJECT_CONTRACTS.md` 与本治理记录，不在 README 重复展开。

- 影响面结论
  - 数据源：无；纯文档。
  - 消费者：新 AI / 人工读 README、TradingPolicy shadow / continuation 当前读法；代码、CLI、正式计划、账本、registry、manifest、latest/history、模型产物均不受影响。
  - 回滚方式：还原 `README.md` 与本治理记录的本次改动即可。
- 本轮验证结果
  - `git diff --check -- README.md docs/tech_debt_governance.md` passed。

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
