#!/usr/bin/env python3
"""
文件路径：tools/checks/quality_governance_gate.py
文件名：quality_governance_gate.py
文件职责：只读盘点 coverage/mypy/mutation/logging 测试治理口径，防止长期质量目标被误接成不可用全仓硬门禁。
"""

from __future__ import annotations

import argparse
import configparser
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import cast

import tomllib

JsonObject = dict[str, object]
MYPY_STRICT_ISLAND_FILES = (
    "tools/checks/quality_governance_gate.py",
    "tools/checks/run_mutation_profile.py",
)
MYPY_STRICT_ISLAND_COMMAND = "mypy --strict " + " ".join(MYPY_STRICT_ISLAND_FILES)
MYPY_LOCAL_DEFAULT_STRICT_MODULE_PATTERNS = (
    "share.contracts.*",
    "zservices.preflight.*",
    "zservices.training.*",
)
MYPY_PRODUCTION_TRUE_STRICT_FILES = (
    "share/interfaces/i_indicator_calculator.py",
    "share/interfaces/i_gap_analysis_service.py",
    "share/interfaces/i_cache_manager.py",
    "share/interfaces/i_config_manager.py",
    "share/interfaces/i_data_integrity_service.py",
    "share/interfaces/__init__.py",
    "share/interfaces/i_audit_service.py",
    "share/interfaces/i_catalog_service.py",
    "share/interfaces/i_command_bus.py",
    "share/interfaces/i_data_manager.py",
    "share/interfaces/i_data_manager_factory.py",
    "share/interfaces/i_market_data_provider.py",
    "share/interfaces/i_market_env_judge.py",
    "share/interfaces/i_model_artifact_store.py",
    "share/interfaces/i_model_evaluator.py",
    "share/interfaces/i_logger.py",
    "share/interfaces/i_news_feature_provider.py",
    "share/interfaces/i_service_factory.py",
    "share/interfaces/i_service_locator.py",
    "share/interfaces/i_ui_component.py",
    "share/interfaces/i_unified_data_download_service.py",
    "share/interfaces/i_unified_data_manager.py",
    "share/interfaces/i_unified_data_validation_service.py",
    "share/interfaces/i_validation_cache_manager.py",
    "share/interfaces/i_validation_framework.py",
    "zinfra/di/container.py",
    "share/contracts/__init__.py",
    "share/contracts/candidate_generation_contracts.py",
    "share/contracts/cost_assumptions_contract.py",
    "share/contracts/distribution_risk_contracts.py",
    "share/contracts/evaluation_enums.py",
    "share/contracts/evaluation_contracts.py",
    "share/contracts/fund_behavior_analysis_contract.py",
    "share/contracts/market_env_contracts.py",
    "share/contracts/model_version_contracts.py",
    "share/contracts/reward_function_contracts.py",
    "share/contracts/rl_environment_contracts.py",
    "share/contracts/sector_moneyflow_feature_contracts.py",
    "share/contracts/stock_selection_contracts.py",
    "share/contracts/stock_selection_feature_supply_registry.py",
    "share/contracts/stock_selection_quality_contracts.py",
    "share/contracts/symbol_service_contracts.py",
    "share/contracts/tradability_contracts.py",
    "share/contracts/training_contracts.py",
    "share/contracts/ui_components.py",
    "share/contracts/evolution_monitoring_contracts.py",
    "share/contracts/unified_evaluator_schema.py",
    "share/contracts/unified_storage_layout.py",
    "share/types/business_types.py",
    "share/types/config_types.py",
    "share/types/__init__.py",
    "share/types/business/__init__.py",
    "share/types/business/data_types.py",
    "share/types/business/market_types.py",
    "share/types/contracts/__init__.py",
    "share/types/contracts/data_contracts.py",
    "share/types/contracts/field_contracts.py",
    "share/types/core/__init__.py",
    "share/types/core/base_enums.py",
    "share/types/core/base_fields.py",
    "share/types/error_types.py",
    "share/types/governance_types.py",
    "share/types/market_environment_types.py",
    "share/types/performance_types.py",
    "share/types/system/__init__.py",
    "share/types/system/monitoring_types.py",
    "share/types/system/service_types.py",
    "share/types/system_types.py",
    "share/types/trading_types.py",
    "share/types/training_types.py",
    "share/types/ui_types.py",
    "share/types/validation_types.py",
    "config/config_utils.py",
    "config/config_validator.py",
    "config/config_validation/backtest_config_validator.py",
    "config/path_manager.py",
    "config/unified_config_v2.py",
    "share/__init__.py",
    "share/exceptions/__init__.py",
    "share/exceptions/core_exceptions.py",
    "share/exceptions/error_response.py",
    "share/governance/__init__.py",
    "share/tasks/__init__.py",
    "share/tasks/task_scheduler.py",
    "share/utils/__init__.py",
    "share/utils/runtime_parse_utils.py",
    "share/utils/asof_window_utils.py",
    "share/utils/daily_basic_fundamental_service.py",
    "share/utils/fina_indicator_pit.py",
    "share/utils/market_env_gating_adapter.py",
    "share/utils/stock_basic_snapshot.py",
    "share/utils/stock_selection_feature_builders.py",
    "share/utils/stock_selection_feature_builders_archive.py",
    "share/utils/stock_selection_supervised_features.py",
    "share/utils/structure_intent_runtime_resolver.py",
    "share/utils/trace_utils.py",
    "share/utils/tradability_checks.py",
    "share/utils/tradability_snapshot_loaders.py",
    "share/validation/__init__.py",
    "share/validation/pandera_contracts.py",
    "share/validation/pandera_observability.py",
    "share/validation/pandera_report_adapter.py",
    "share/validation/pandera_runtime.py",
    "share/validation/pandera_schema_registry.py",
    "zinfra/__init__.py",
    "zinfra/adapters/__init__.py",
    "zinfra/base/__init__.py",
    "zinfra/base/audit.py",
    "zinfra/base/base_data_loader.py",
    "zinfra/base/enhanced_data_loader.py",
    "zinfra/base/factory_testing.py",
    "zinfra/bootstrap_seed_policy.py",
    "zinfra/config/__init__.py",
    "zinfra/config/config_validator.py",
    "zinfra/config/data_source_helper.py",
    "zinfra/config/mongo_settings.py",
    "zinfra/config/path_settings.py",
    "zinfra/config/redis_settings.py",
    "zinfra/config/secret_provider.py",
    "zinfra/di/__init__.py",
    "zinfra/di/bootstrap.py",
    "zinfra/di/contract_placeholders.py",
    "zinfra/interfaces/__init__.py",
    "zinfra/interfaces/data_catalog_service.py",
    "zinfra/interfaces/i_data_download_service.py",
    "zinfra/interfaces/i_data_integrity_service.py",
    "zinfra/interfaces/i_data_manager.py",
    "zinfra/interfaces/i_data_operation_service.py",
    "zinfra/di/exceptions.py",
    "zinfra/external/__init__.py",
    "zinfra/external/implementations/__init__.py",
    "zinfra/external/implementations/config/__init__.py",
    "zinfra/external/implementations/config/yaml_config_manager.py",
    "zinfra/logging/__init__.py",
    "zinfra/logging/log_config.py",
    "zinfra/persistence/catalog_service.py",
    "zinfra/persistence/data_types.py",
    "zinfra/persistence/event_aware_unified_cache_manager.py",
    "zinfra/persistence/model_artifact_utils.py",
    "zinfra/persistence/validation_cache_manager.py",
    "zinfra/persistence/validation_rules/__init__.py",
    "zinfra/persistence/validation_rules/basic_validation_rules.py",
    "zinfra/persistence/validation_rules/business_validation_rules.py",
    "zinfra/persistence/validation_rules/quality_validation_rules.py",
    "zinfra/registry/__init__.py",
    "zinfra/registry/service_registry.py",
    "zinfra/utils/atomic_file_writer.py",
    "zinfra/utils/decorators.py",
    "zinfra/utils/fallback_evidence.py",
    "zinfra/utils/file_utils.py",
    "zinfra/utils/offline_mode.py",
    "zinfra/utils/performance_timer.py",
    "zinfra/utils/process_lock.py",
    "zinfra/utils/run_receipts.py",
    "zinfra/web_performance/contracts/i_optimizer.py",
    "zinfra/web_performance/contracts/__init__.py",
    "zinfra/web_performance/contracts/i_performance_monitor.py",
    "zinfra/web_performance/contracts/i_refresh_manager.py",
    "zinfra/web_performance/contracts/i_web_performance_manager.py",
    "zinfra/web_performance/contracts/optimization_types.py",
    "zinfra/web_performance/__init__.py",
    "zinfra/web_performance/core_engine/__init__.py",
    "zinfra/web_performance/smart_refresh_engine/__init__.py",
    "zinfra/web_performance/unified_cache_engine/__init__.py",
    "trad_data/__init__.py",
    "trad_data/cache_decorators.py",
    "trad_data/data_cache.py",
    "trad_data/data_interface.py",
    "trad_data/quality_report.py",
    "trad_data/loader/__init__.py",
    "trad_data/sources/__init__.py",
    "trad_data/sources/akshare/__init__.py",
    "trad_data/sources/baostock/__init__.py",
    "trad_data/sources/local/__init__.py",
    "trad_data/sources/tushare/__init__.py",
    "zapi/__init__.py",
    "zapi/adapters/__init__.py",
    "zapi/endpoints/__init__.py",
    "zapi/middleware/__init__.py",
    "zapi/models/__init__.py",
    "strategies/capital/fund_event_listener.py",
    "strategies/risk/risk_manager.py",
    "strategies/stock_selector.py",
    "strategies/stock_selector_lgbm_feature_sets.py",
    "strategies/stock_selector_modules/stock_selector_fundamental_filters.py",
    "strategies/stock_selector_modules/stock_selector_trader_lane_selectors.py",
    "zcore/__init__.py",
    "zcore/algorithms/__init__.py",
    "zcore/algorithms/performance/__init__.py",
    "zcore/algorithms/strategies/__init__.py",
    "zcore/domain/__init__.py",
    "zcore/evaluation/reward_factory.py",
    "zcore/evaluation/reward_functions.py",
    "zcore/evaluation/reward_registry.py",
    "zcore/execution/__init__.py",
    "zcore/interfaces/i_strategy_service.py",
    "zcore/introspection/__init__.py",
    "zcore/kernel/exceptions.py",
    "zcore/kernel/contracts_validation/__init__.py",
    "zcore/kernel/interfaces/__init__.py",
    "zcore/kernel/interfaces/technical_indicators.py",
    "zcore/market_state/__init__.py",
    "zcore/position_sizing/bayes_posterior.py",
    "zcore/rules/__init__.py",
    "zcore/rules/governance/__init__.py",
    "zcore/rules/governance/interfaces/__init__.py",
    "zcore/strategy/__init__.py",
    "zcore/utils/__init__.py",
    "zcore/utils/random_utils.py",
    "zcore/utils/trace_utils.py",
    "indicators/__init__.py",
    "indicators/base.py",
    "indicators/atr.py",
    "indicators/bb.py",
    "indicators/cci.py",
    "indicators/kdj.py",
    "indicators/macd.py",
    "indicators/manager.py",
    "indicators/momentum.py",
    "indicators/obv.py",
    "indicators/roc.py",
    "indicators/rsi.py",
    "indicators/sma.py",
    "indicators/sma_crossover.py",
    "indicators/volatility.py",
    "indicators/wr.py",
    "news/__init__.py",
    "news/ab_testing/__init__.py",
    "news/ab_testing/news_policy_ab_tester.py",
    "news/adaptive_news_weight_engine.py",
    "news/analyzers/__init__.py",
    "news/analyzers/news_policy_analyzer.py",
    "news/analyzers/news_policy_baseloader.py",
    "news/entity_relation_extractor.py",
    "news/event_chain_tracker.py",
    "news/feature_bus.py",
    "news/loaders/__init__.py",
    "news/loaders/akshare_news_loader.py",
    "news/loaders/baidu_economic_loader.py",
    "news/loaders/base_news_loader.py",
    "news/loaders/cls_xinhua_loader.py",
    "news/loaders/eastmoney_news_loader.py",
    "news/loaders/nbs_news_loader.py",
    "news/loaders/nda_policy_loader.py",
    "news/loaders/tushare_news_loader.py",
    "news/news_audit_trail.py",
    "news/policy_impact_evaluator.py",
    "news/signal_fuser.py",
    "news/structured_news_analyzer.py",
    "zservices/__init__.py",
    "zservices/adapters/__init__.py",
    "zservices/adapters/data_integrity_service_impl.py",
    "zservices/adapters/market_data_provider_impl.py",
    "zservices/accounting/__init__.py",
    "zservices/accounting/account_ledger.py",
    "zservices/accounting/seat_ledger_service.py",
    "zservices/accounting/trading_account_reset_service.py",
    "zservices/ai/__init__.py",
    "zservices/ai/ai_role_manager.py",
    "zservices/bootstrap/__init__.py",
    "zservices/bootstrap/training_contract_registration.py",
    "zservices/data/__init__.py",
    "zservices/data/core/__init__.py",
    "zservices/data/core/gap_detector.py",
    "zservices/data/core/download_types.py",
    "zservices/data/core/metadata_manager.py",
    "zservices/data/core/unified_storage_layout.py",
    "zservices/data/data_baseline_service.py",
    "zservices/data/data_download_web_service_helpers.py",
    "zservices/data/download_status_manager.py",
    "zservices/data/error_status_handler.py",
    "zservices/data/gap_analysis/__init__.py",
    "zservices/data/gap_analysis/audit.py",
    "zservices/data/gap_analysis/defaults.py",
    "zservices/data/gap_analysis/types.py",
    "zservices/data/stock_behavior_runtime.py",
    "zservices/data/trad_data_snapshot_runtime.py",
    "zservices/data/unified_symbol_service.py",
    "zservices/data/trad_data_asset_index/__init__.py",
    "zservices/data/trad_data_asset_index/index_service.py",
    "zservices/events/__init__.py",
    "zservices/events/cache_event_manager.py",
    "zservices/events/event_queue.py",
    "zservices/events/event_types.py",
    "zservices/events/events.py",
    "zservices/events/fingerprint_manager.py",
    "zservices/events/unified_queue_processor.py",
    "zservices/facade/__init__.py",
    "zservices/facade/service_registry_facade.py",
    "zservices/governance/__init__.py",
    "zservices/governance/alerting/__init__.py",
    "zservices/governance/alerting/alert_ssot.py",
    "zservices/governance/interfaces/__init__.py",
    "zservices/governance/interfaces/i_service_orchestrator.py",
    "zservices/governance/manual_review_ack_service.py",
    "zservices/governance/service_base.py",
    "zservices/governance/service_factory.py",
    "zservices/governance/version_control.py",
    "zservices/interfaces/__init__.py",
    "zservices/interfaces/i_data_orchestrator.py",
    "zservices/interfaces/i_unified_service_registry.py",
    "zservices/market_env/data_adapters.py",
    "zservices/market_env/daily_facts_runtime.py",
    "zservices/market_env/market_breadth_service.py",
    "zservices/market_env/market_index_risk_facts_service.py",
    "zservices/market_env/market_env_rootcause_report_service.py",
    "zservices/market_env/model_feature_contract.py",
    "zservices/market_env/regime_similarity_service.py",
    "zservices/market_env/sector_env_training_runtime.py",
    "zservices/market_env/training_runtime.py",
    "zservices/market_env/validation_archived_low_volatility_reviews.py",
    "zservices/market_env/validation_report_service.py",
    "zservices/market_env/validation_report_low_volatility.py",
    "zservices/market_env/validation_report_multi_index_axis.py",
    "zservices/market_env/validation_report_multi_index_axis_boundary_helpers.py",
    "zservices/market_env/validation_report_multi_index_axis_consensus_helpers.py",
    "zservices/market_env/validation_report_multi_index_axis_contract_helpers.py",
    "zservices/market_env/validation_report_multi_index_axis_location_helpers.py",
    "zservices/market_env/validation_report_multi_index_axis_review_helpers.py",
    "zservices/market_env/validation_report_market_env_core.py",
    "zservices/market_env/validation_report_probability_boundary_helpers.py",
    "zservices/market_env/validation_report_probability_confidence.py",
    "zservices/market_env/validation_report_probability_confidence_review_helpers.py",
    "zservices/market_env/validation_report_probability_confidence_migration_helpers.py",
    "zservices/market_env/validation_report_semantic.py",
    "zservices/market_env/validation_report_utils.py",
    "zservices/monitoring/__init__.py",
    "zservices/monitoring/performance/__init__.py",
    "zservices/preflight/__init__.py",
    "zservices/preflight/asset_manifest/__init__.py",
    "zservices/preflight/asset_manifest/index_service.py",
    "zservices/preflight/cache_governance_inventory_service.py",
    "zservices/preflight/cloud_review_payload_service.py",
    "zservices/preflight/cognitive_asset_manifest_service.py",
    "zservices/preflight/context_hub_manifest_service.py",
    "zservices/preflight/context_hub_mongo/__init__.py",
    "zservices/preflight/context_hub_mongo/index_service.py",
    "zservices/preflight/coverage_readiness/__init__.py",
    "zservices/preflight/coverage_readiness/index_service.py",
    "zservices/preflight/data_readiness_service.py",
    "zservices/preflight/d1d2_evidence_chain_service.py",
    "zservices/preflight/d1_observation_preflight_service.py",
    "zservices/preflight/distribution_risk_daily_snapshot_service.py",
    "zservices/preflight/distribution_phase5_gate_review_service.py",
    "zservices/preflight/distribution_risk_fact_service.py",
    "zservices/preflight/distribution_risk_shared_loader.py",
    "zservices/preflight/distribution_t_track_backfill_service.py",
    "zservices/preflight/distribution_t_track_formal_pre_review_service.py",
    "zservices/preflight/distribution_t_track_long_window_eval_service.py",
    "zservices/preflight/evidence_chain_freshness_service.py",
    "zservices/preflight/evaluation_asset_manifest_service.py",
    "zservices/preflight/fix_jiaqiang_stage1_rootcause_service.py",
    "zservices/preflight/formal_evidence_summary_core_compacts.py",
    "zservices/preflight/formal_evidence_summary_held_action.py",
    "zservices/preflight/governance_inventory/__init__.py",
    "zservices/preflight/governance_inventory/index_service.py",
    "zservices/preflight/import_surface_audit_service.py",
    "zservices/preflight/invisible_mainline_scan_service.py",
    "zservices/preflight/offline_eval_compare/__init__.py",
    "zservices/preflight/offline_eval_compare/index_service.py",
    "zservices/preflight/paper_trading_feedback_service.py",
    "zservices/preflight/profit_path_diagnostics_service.py",
    "zservices/preflight/profit_path_diagnostics_result_builders.py",
    "zservices/preflight/formal_evidence_summary_layers.py",
    "zservices/preflight/formal_evidence_summary_payload.py",
    "zservices/preflight/formal_evidence_summary_profit.py",
    "zservices/preflight/formal_evidence_summary_rl_mainline_io.py",
    "zservices/preflight/formal_evidence_summary_rl_migration.py",
    "zservices/preflight/formal_evidence_summary_service.py",
    "zservices/preflight/formal_evidence_summary_step_c_contracts.py",
    "zservices/preflight/formal_evidence_summary_step_c.py",
    "zservices/preflight/formal_evidence_summary_team_gate.py",
    "zservices/preflight/formal_evidence_summary_utils.py",
    "zservices/preflight/formal_fallback_inventory_service.py",
    "zservices/preflight/held_action_formal_candidate_evidence_service.py",
    "zservices/preflight/held_action_h3_independent_override_readiness_service.py",
    "zservices/preflight/held_action_same_direction_assist_apply_candidate_compare_service.py",
    "zservices/preflight/held_action_score_report_service.py",
    "zservices/preflight/held_quality_for_team_gate_shadow_service.py",
    "zservices/preflight/local_data_coverage_service.py",
    "zservices/preflight/raw_snapshot_coverage_audit_service.py",
    "zservices/preflight/readout/__init__.py",
    "zservices/preflight/readout/index_service.py",
    "zservices/preflight/redis_readout_cache_service.py",
    "zservices/preflight/research_replay_sandbox/__init__.py",
    "zservices/preflight/research_replay_sandbox/index_service.py",
    "zservices/preflight/review_case_pack_service.py",
    "zservices/preflight/rl_attribution_service.py",
    "zservices/preflight/rl_step_c_system_review_service.py",
    "zservices/preflight/review_memory_service.py",
    "zservices/preflight/scheduler_preflight_guard/__init__.py",
    "zservices/preflight/scheduler_preflight_guard/index_service.py",
    "zservices/preflight/stable_env_shadow_summary.py",
    "zservices/preflight/style_fit_shadow_report_service.py",
    "zservices/preflight/structure_intent_phase1a_probe_service.py",
    "zservices/preflight/strategy_quality_service.py",
    "zservices/preflight/structure_intent_research_readout_service.py",
    "zservices/preflight/theme_structure_forward_validation_service.py",
    "zservices/preflight/theme_structure_research_readout_service.py",
    "zservices/preflight/weekly_evidence_progress_service.py",
    "zservices/preflight/weekly_governance_review_service.py",
    "zservices/preflight/weekly_s1_s3_readonly_probe_service.py",
    "zservices/registry/__init__.py",
    "zservices/review/__init__.py",
    "zservices/review/cloud_review_provider_config_service.py",
    "zservices/sector/__init__.py",
    "zservices/sector/sector_feature_provider.py",
    "zservices/sector/sector_resonance_daily_service.py",
    "zservices/sector/sector_validation_service.py",
    "zservices/services/__init__.py",
    "zservices/services/i_stock_basic_info_service.py",
    "zservices/services/background_service_manager.py",
    "zservices/services/stock_basic_info_service.py",
    "zservices/services/unified_service_registry.py",
    "zservices/session.py",
    "zservices/settings.py",
    "zservices/system/__init__.py",
    "zservices/utils/__init__.py",
    "zservices/utils/strategy_config_manager.py",
    "zservices/validation/__init__.py",
    "zservices/validation/validation_service_factory.py",
    "zservices/trading/__init__.py",
    "zservices/trading/calendar_service.py",
    "zservices/trading/candidate_generation_config/__init__.py",
    "zservices/trading/candidate_generation_config/index_service.py",
    "zservices/trading/candidate_generation_governance_service.py",
    "zservices/trading/candidate_generation_service.py",
    "zservices/trading/contracts/__init__.py",
    "zservices/trading/held_action_replay_sandbox_service.py",
    "zservices/trading/lgbm_ranker_runtime_adapters.py",
    "zservices/trading/market_env_behavior_gate.py",
    "zservices/trading/max_position_size_offline_compare_service.py",
    "zservices/trading/offline_eval_history_source_policy.py",
    "zservices/trading/exit_policy_offline_compare_service.py",
    "zservices/trading/phase0_offline_compare_service.py",
    "zservices/trading/paper_auto_evolution_service.py",
    "zservices/trading/paper_risk_management_promotion_service.py",
    "zservices/trading/position_sizing_mode_offline_compare_service.py",
    "zservices/trading/position_sizing_posterior_service.py",
    "zservices/trading/position_sizing_mode_governance_contract.py",
    "zservices/trading/position_sizing_mode_policy_service.py",
    "zservices/trading/promotion_evidence_service.py",
    "zservices/trading/production_aligned_replay_service.py",
    "zservices/trading/replay/__init__.py",
    "zservices/trading/replay/index_service.py",
    "zservices/trading/score_return_calibration_service.py",
    "zservices/trading/signal_generation_service.py",
    "zservices/trading/stock_selection_service.py",
    "zservices/trading/stock_selector_auto_promotion_service.py",
    "zservices/trading/stock_selector_config_registry.py",
    "zservices/trading/team_account_exposure_service.py",
    "zservices/trading/team_seat_budget_snapshot_service.py",
    "zservices/trading/team_gate_long_window_compare_service.py",
    "zservices/trading/team_gate_long_window_compare_summary/__init__.py",
    "zservices/trading/team_gate_long_window_compare_summary/index_service.py",
    "zservices/trading/trade_gate_offline_compare_service.py",
    "zservices/trading/trading_plan_backfill_service.py",
    "zservices/trading/contracts/trading_plan_contracts.py",
    "zservices/trading/trading_policy_chain_evidence_service.py",
    "zservices/trading/trading_policy_tuning_batch_service.py",
    "zservices/trading/trading_policy_service.py",
    "zservices/trading/trade_gate_service.py",
    "zservices/trading/trader_universe_policy.py",
    "zservices/trading/universe_resolver.py",
    "zservices/preflight/distribution_t_track_plan_adjustment_service.py",
    "zservices/preflight/trading_plan_briefing_service.py",
    "zservices/preflight/trading_plan_briefing_helpers.py",
    "zservices/trading/trading_plan_generation_runtime.py",
    "zservices/trading/trading_plan_generation_service.py",
    "zservices/trading/trading_plan_generation_shared.py",
    "zservices/trading/trading_plan_generation_service_modules/__init__.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_arbitration_weights.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_auto_exclusions.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_effective_limits.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_exit_policy.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate_plan_inputs.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_held_action_helpers.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_inverse_vol_governance.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_market_env.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_portfolio_snapshot.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_diagnostics.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_rebalance_scheduler.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals_verify.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_evidence_snapshot.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_signals_snapshot.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py",
    "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_volatility_evidence.py",
    "zservices/trading/trading_plan_offline_evaluation_service.py",
    "zservices/trading/trading_plan_offline_evaluation_service_modules/__init__.py",
    "zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_execution_diagnostics.py",
    "zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_policy_tuning_support.py",
    "zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py",
    "zservices/training/__init__.py",
    "zservices/training/rl_training_runtime_broad_attach_helpers.py",
    "zservices/training/rl_training_runtime_data.py",
    "zservices/training/rl_training_runtime_diagnostics_helpers.py",
    "zservices/training/rl_training_runtime_eval.py",
    "zservices/training/rl_training_runtime_eval_diagnostics.py",
    "zservices/training/rl_training_runtime_eval_flow_helpers.py",
    "zservices/training/rl_serving_runtime.py",
    "zservices/training/rl_training_runtime.py",
    "zservices/training/rl_training_runtime_env.py",
    "zservices/training/rl_training_runtime_feature_runtime_helpers.py",
    "zservices/training/rl_training_runtime_finalize_helpers.py",
    "zservices/training/rl_training_runtime_fine_attach_helpers.py",
    "zservices/training/rl_training_runtime_helpers.py",
    "zservices/training/rl_training_runtime_incumbent.py",
    "zservices/training/rl_training_runtime_incumbent_runtime_helpers.py",
    "zservices/training/rl_training_runtime_market_env.py",
    "zservices/training/rl_training_runtime_metadata.py",
    "zservices/training/rl_training_runtime_observation.py",
    "zservices/training/rl_training_runtime_observation_helpers.py",
    "zservices/training/rl_training_runtime_progress.py",
    "zservices/training/rl_training_runtime_promotion.py",
    "zservices/training/rl_training_runtime_reset_helpers.py",
    "zservices/training/rl_training_runtime_risk_helpers.py",
    "zservices/training/rl_training_runtime_risk_pressure_helpers.py",
    "zservices/training/rl_training_runtime_reward_shaping_helpers.py",
    "zservices/training/rl_training_runtime_run_context_helpers.py",
    "zservices/training/rl_training_runtime_schedule.py",
    "zservices/training/rl_training_runtime_selection_helpers.py",
    "zservices/training/rl_training_runtime_seat_env.py",
    "zservices/training/rl_training_runtime_seat_env_support.py",
    "zservices/training/rl_training_runtime_shadow_helpers.py",
    "zservices/training/rl_training_runtime_state_helpers.py",
    "zservices/training/rl_training_runtime_step_helpers.py",
    "zservices/training/rl_training_runtime_symbol_view_helpers.py",
    "zservices/training/rl_training_runtime_tradability_helpers.py",
    "zservices/training/rl_training_runtime_training_flow_helpers.py",
    "zservices/training/rl_training_runtime_training_setup_helpers.py",
    "zservices/training/rl_training_runtime_registry.py",
    "zservices/training/rl_serving_runtime_observation.py",
    "zservices/training/serving_model_snapshots.py",
    "zservices/training/lgbm_training_runtime.py",
    "zservices/training/lgbm_training_runtime_ranker_config.py",
    "zservices/training/lgbm_training_runtime_shared_dataset_helpers.py",
    "zservices/training/lgbm_training_runtime_output_helpers.py",
    "zservices/training/held_action_shadow_shared.py",
    "zservices/training/held_action_shadow_training_service.py",
    "zservices/training/model_evaluator_impl.py",
    "zservices/training/news_feature_provider_impl.py",
    "zservices/training/rl_training_runtime_finalization.py",
    "zservices/training/training_activity_runtime.py",
    "zservices/training/sector_moneyflow_feature_research_service.py",
    "zservices/training/stock_selection_factor_governance_service.py",
    "zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py",
    "zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service_scan_helpers.py",
    "zservices/training/stock_selection_quality_service.py",
    "zservices/training/stock_selection_quality_regime_slice_service.py",
    "zservices/training/stock_selection_quality_weekly_rollup_service.py",
    "zservices/training/style_fit_shadow_training_service.py",
    "zservices/governance/manual_review_item_ids.py",
    "zservices/review/cloud_review_reasoning_service.py",
    "zservices/jobs/data_update_scheduler/task_request_inbox.py",
    "zservices/jobs/data_update_scheduler/task_defs.py",
    "zservices/jobs/data_update_scheduler/scheduler_task_registry.py",
    "tools/build_stock_selection_quality_snapshot.py",
    "tools/export_rl_optuna_batch_algo_overrides.py",
    "tools/checks/accounting_health_check.py",
    "tools/checks/check_index_minute_30m_backfill_plan.py",
    "tools/checks/check_position_sizing_auto_once.py",
    "tools/checks/check_utf8_readonly.py",
    "tools/checks/local_import_inventory.py",
    "tools/checks/no_pyc_syntax_gate.py",
    "tools/checks/no_scripts_imports_gate.py",
    "tools/checks/run_mutation_profile.py",
    "tools/checks/run_trading_plan_risk_obs.py",
    "tools/cleanup_rl_training_artifacts.py",
    "aicommit/commit_analyzer.py",
    "tools/diagnostics/build_cloud_review_payload.py",
    "tools/diagnostics/build_context_hub_manifest.py",
    "tools/diagnostics/build_cognitive_asset_manifest.py",
    "tools/diagnostics/build_evidence_chain_freshness.py",
    "tools/diagnostics/build_evaluation_asset_manifest.py",
    "tools/diagnostics/build_fix_jiaqiang_stage1_rootcause_review.py",
    "tools/diagnostics/build_held_action_formal_candidate_evidence.py",
    "tools/diagnostics/build_held_action_h3_independent_override_readiness.py",
    "tools/diagnostics/build_held_action_replay_sandbox.py",
    "tools/diagnostics/build_held_quality_for_team_gate_shadow.py",
    "tools/diagnostics/build_market_env_validation.py",
    "tools/diagnostics/build_raw_trader_plan_adapter_smoke.py",
    "tools/diagnostics/build_rl_step_d_candidate_lane_evidence.py",
    "tools/diagnostics/build_selection_score_saturation_diagnostics.py",
    "tools/diagnostics/build_sector_env_validation.py",
    "tools/diagnostics/build_structure_intent_phase1a_probe.py",
    "tools/diagnostics/build_structure_intent_research_readout.py",
    "tools/diagnostics/cognitive_review_smoke.py",
    "tools/diagnostics/formal_fallback_inventory.py",
    "tools/diagnostics/materialize_cloud_review_result.py",
    "tools/diagnostics/query_trad_data_asset_index.py",
    "tools/diagnostics/read_market_env_shadow_training.py",
    "tools/diagnostics/read_redis_readout_cache_status.py",
    "tools/diagnostics/rebuild_trad_data_asset_index.py",
    "tools/diagnostics/check_rl_optuna_batch_readiness.py",
    "tools/diagnostics/show_capability_status.py",
    "tools/diagnostics/show_pandera_alert_summary.py",
    "tools/diagnostics/show_rl_optuna_batch_progress.py",
    "tools/diagnostics/weekly_governance_review.py",
    "tools/optuna_research_runtime_helpers.py",
    "tools/refresh_bayes_evidence_closure.py",
    "tools/rl_manual_compat_registry_helpers.py",
    "tools/run_production_aligned_replay.py",
    "tools/run_weekend_offline_eval_once.py",
    "tools/submit_team_gate_long_window_compare_request.py",
    "tools/submit_trading_policy_tuning_batch_request.py",
    "tools/trade_gate/offline_compare.py",
    "tools/train_stock_selection_lgbm_ranker_ssot_p0.py",
    "tools/watch_rl_optuna_batch_to_challenger.py",
    "tools/watch_rl_periodic_scratch_challenger_finish.py",
    "tools/write_rl_learning_fields_shadow_report.py",
    "zui/base/__init__.py",
    "zui/pages/trading_plan_page_modules/trading_plan_page_seat_state_readouts.py",
    "zui/pages/stock_selection_info_loaders.py",
    "zui/pages/system_overview_periodic_workbench_helpers.py",
    "zui/models/catalog_ui_data_model.py",
    "zui/services/rl_research_data_service.py",
    "zui/services/rl_training_data_service.py",
    "zui/services/system_tools_data_service.py",
    "zui/utils/router.py",
    "zui/utils/ui_style.py",
)
MYPY_PRODUCTION_TRUE_STRICT_COMMAND = (
    "env MYPYPATH=. mypy --config-file /dev/null --namespace-packages "
    "--explicit-package-bases --strict "
    + " ".join(MYPY_PRODUCTION_TRUE_STRICT_FILES)
)
MYPY_PRODUCTION_STRICT_ISLAND_MINIMUM = 66
MYPY_PRODUCTION_PREFIXES = (
    "share.",
    "zinfra.",
    "zcore.",
    "zservices.",
    "strategies.",
    "traders.",
    "indicators.",
    "trad_data.",
    "zapi.",
)


@dataclass(frozen=True)
class MutationProfile:
    name: str
    paths_to_mutate: tuple[str, ...]
    runner: str
    intent: str
    use_coverage: bool = False
    timeout_seconds: int = 120
    coverage_command: str = ""
    enable_mutation_types: str = ""
    patch_lines: tuple[int, ...] = ()

    def command(self, patch_file: str = "") -> str:
        paths = " ".join(self.paths_to_mutate)
        use_coverage = " --use-coverage" if self.use_coverage else ""
        use_patch = f" --use-patch-file {patch_file}" if patch_file else ""
        enabled_types = f" --enable-mutation-types {self.enable_mutation_types}" if self.enable_mutation_types else ""
        return f'mutmut run --paths-to-mutate {paths} --tests-dir tests --runner "{self.runner}"{use_coverage}{use_patch}{enabled_types}'

    def safe_command(self) -> str:
        return f"python tools/checks/run_mutation_profile.py --profile {self.name} --timeout-seconds {self.timeout_seconds}"

    def as_dict(self) -> JsonObject:
        return {
            "name": self.name,
            "paths_to_mutate": list(self.paths_to_mutate),
            "runner": self.runner,
            "intent": self.intent,
            "use_coverage": self.use_coverage,
            "timeout_seconds": self.timeout_seconds,
            "coverage_command": self.coverage_command,
            "enable_mutation_types": self.enable_mutation_types,
            "patch_lines": list(self.patch_lines),
            "command": self.command(),
            "safe_command": self.safe_command(),
        }


MUTATION_PROFILES: tuple[MutationProfile, ...] = (
    MutationProfile(
        name="micro",
        paths_to_mutate=("trad_data/data_utils.py",),
        runner="pytest -q tests/unit/trad_data/test_data_utils_format_date.py",
        intent="最小纯函数 profile：只变异 symbol 规范化核心分支行，用于验证 mutation 工具链可完成且不污染源码。",
        timeout_seconds=300,
        enable_mutation_types="keyword",
        patch_lines=(68,),
    ),
    MutationProfile(
        name="smoke",
        paths_to_mutate=("trad_data/loader/loader_interface.py",),
        runner="pytest tests/unit/test_data_source_unified.py::TestDataSourceUnified::test_interface_consistency -q",
        intent="保持现有 loader interface smoke 口径，可快速确认 mutmut 命令健康。",
    ),
    MutationProfile(
        name="tools",
        paths_to_mutate=("tools/checks/quality_governance_gate.py",),
        runner="pytest -q tests/tools/test_quality_governance_gate.py",
        intent="覆盖只读质量治理工具，适合作为低风险 profile 扩展样本。",
    ),
    MutationProfile(
        name="readout",
        paths_to_mutate=("zservices/preflight/readout/index_service.py",),
        runner="pytest -q tests/unit/zservices/preflight/test_readout_index_service.py",
        intent="readout canonical 入口候选范围；运行前需确认相关测试在当前工作区稳定。",
    ),
    MutationProfile(
        name="core",
        paths_to_mutate=("share/contracts",),
        runner="pytest -q tests/contracts",
        intent="契约层候选范围；仅对已稳定 contracts 生效，不代表全仓 mutation。",
    ),
    MutationProfile(
        name="formal_trading_contracts",
        paths_to_mutate=("zservices/trading/contracts/trading_plan_contracts.py",),
        runner="pytest -q tests/unit/zservices/trading/test_trading_plan_artifact_contracts.py",
        intent="正式交易计划 artifact 最小契约 profile；保护 signals/orders/diagnostics 关键 schema 不被弱测试放过。",
        timeout_seconds=180,
    ),
)

LOGGING_OBSERVABILITY_MARKERS = (
    "caplog",
    "logrecord",
    "record.message",
    "print",
    "sensitive",
    "redact",
    "mask",
    "exception",
    "error",
    "warning",
)
LOGGING_CALL_ONLY_MARKERS = (
    "assert_called",
    "assert_any_call",
    "assert_called_once",
    "mock_logger",
    "patch(",
)


def _read_text(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def _read_json_object(path: Path) -> JsonObject:
    if not path.exists():
        return {}
    parsed = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return cast(JsonObject, parsed)


def _read_toml_object(path: Path) -> JsonObject:
    if not path.exists():
        return {}
    with path.open("rb") as fh:
        parsed = tomllib.load(fh)
    return cast(JsonObject, parsed)


def _get_mapping(mapping: JsonObject, key: str) -> JsonObject:
    value = mapping.get(key)
    if isinstance(value, dict):
        return cast(JsonObject, value)
    return {}


def _get_float(mapping: JsonObject, key: str) -> float | None:
    value = mapping.get(key)
    if isinstance(value, int | float):
        return float(value)
    return None


def _get_str(mapping: JsonObject, key: str) -> str:
    value = mapping.get(key)
    return value if isinstance(value, str) else ""


def _get_int(mapping: JsonObject, key: str) -> int:
    value = mapping.get(key)
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    return 0


def _get_number(mapping: JsonObject, key: str) -> float:
    value = mapping.get(key)
    if isinstance(value, int | float):
        return float(value)
    return 0.0


def _get_optional_float(mapping: JsonObject, key: str) -> float | None:
    value = mapping.get(key)
    if isinstance(value, int | float):
        return float(value)
    return None


def _get_list(mapping: JsonObject, key: str) -> list[object]:
    value = mapping.get(key)
    if isinstance(value, list):
        return value
    return []


def _coverage_ci_gate_mode(ci_text: str) -> str:
    normalized = ci_text.replace("\\\n", " ")
    has_baseline = "docs/quality/coverage_baseline.json" in normalized
    has_no_regression = "line >= base_line" in normalized and "branch >= base_branch" in normalized
    has_hard_fail_under = "coverage report --fail-under" in normalized or "--cov-fail-under" in normalized
    if has_baseline and has_no_regression and not has_hard_fail_under:
        return "baseline_no_regression"
    if has_hard_fail_under:
        return "hard_fail_under"
    return "unknown"


def _mutation_workflow_scope(workflow_text: str) -> str:
    normalized = re.sub(r"\s+", " ", workflow_text.replace("\\", " "))
    profile_match = re.search(r"--profile-command ([a-zA-Z0-9_-]+)", normalized)
    if profile_match is not None:
        return f"profile:{profile_match.group(1)}"
    if "mutmut run --paths-to-mutate ." in normalized:
        return "workflow_all_repo"
    match = re.search(r"mutmut run --paths-to-mutate ([^ ]+)", normalized)
    if match is not None:
        return str(match.group(1))
    return "unknown"


def _classify_logging_test(path: Path) -> str:
    text = _read_text(path).lower()
    if any(marker in text for marker in LOGGING_OBSERVABILITY_MARKERS):
        return "keep_observability"
    if any(marker in text for marker in LOGGING_CALL_ONLY_MARKERS):
        return "migration_candidate"
    return "needs_review"


def _pyproject_mutmut(pyproject: JsonObject) -> JsonObject:
    tool = _get_mapping(pyproject, "tool")
    mutmut = _get_mapping(tool, "mutmut")
    return {
        "paths_to_mutate": _get_str(mutmut, "paths_to_mutate"),
        "runner": _get_str(mutmut, "runner"),
    }


def _pyproject_coverage(pyproject: JsonObject) -> JsonObject:
    tool = _get_mapping(pyproject, "tool")
    coverage = _get_mapping(tool, "coverage")
    report = _get_mapping(coverage, "report")
    fail_under = _get_optional_float(report, "fail_under")
    return {
        "fail_under": fail_under,
        "is_full_repo_gate_source": False,
        "gate_source": "docs/quality/coverage_baseline.json",
    }


def _strict_island_modules(strict_sections: list[str]) -> list[str]:
    modules: list[str] = []
    for section in strict_sections:
        section_modules = section.removeprefix("mypy-").split(",")
        modules.extend(module.strip() for module in section_modules if module.strip())
    return sorted(modules)


def _ci_named_step_block(ci_text: str, step_name: str) -> str:
    marker = f"      - name: {step_name}"
    start = ci_text.find(marker)
    if start < 0:
        return ""
    next_step = ci_text.find("\n      - name:", start + len(marker))
    return ci_text[start:] if next_step < 0 else ci_text[start:next_step]


def _mypy_governance(repo_root: Path, ci_text: str) -> JsonObject:
    config = configparser.ConfigParser()
    config.read(repo_root / "mypy.ini", encoding="utf-8")
    strict_sections = [
        section
        for section in config.sections()
        if config.has_option(section, "ignore_errors")
        and config.getboolean(section, "ignore_errors", fallback=True) is False
    ]
    ci_mypy_command = ""
    if "mypy ." in ci_text:
        ci_mypy_command = "mypy ."
    elif MYPY_STRICT_ISLAND_COMMAND in ci_text:
        ci_mypy_command = MYPY_STRICT_ISLAND_COMMAND
    elif "mypy --strict ." in ci_text:
        ci_mypy_command = "mypy --strict ."
    production_true_strict_step = _ci_named_step_block(
        ci_text,
        "Type check (mypy production true-strict island)",
    )
    ci_production_true_strict_command = ""
    ci_production_true_strict_mode = "absent"
    if "--mypy-production-strict-command" in production_true_strict_step:
        ci_production_true_strict_command = MYPY_PRODUCTION_TRUE_STRICT_COMMAND
        ci_production_true_strict_mode = (
            "soft_diagnostic"
            if "continue-on-error: true" in production_true_strict_step
            else "hard_gate"
        )
    ci_semantics = "unknown"
    if "mypy ." in ci_text:
        ci_semantics = "full_repo_mypy_gate"
    elif MYPY_STRICT_ISLAND_COMMAND in ci_text:
        ci_semantics = "strict_island_gate"
    elif "not full strict type safety" in ci_text:
        ci_semantics = "migration_gate"
    strict_modules = _strict_island_modules(strict_sections)
    production_strict_modules = [
        module for module in strict_modules if module.startswith(MYPY_PRODUCTION_PREFIXES)
    ]
    local_default_strict_modules = [
        module
        for module in strict_modules
        if module in MYPY_LOCAL_DEFAULT_STRICT_MODULE_PATTERNS
    ]
    return {
        "global_ignore_errors": config.getboolean("mypy", "ignore_errors", fallback=False),
        "strict_island_count": len(strict_sections),
        "strict_island_sections": strict_sections,
        "production_strict_island_count": len(production_strict_modules),
        "production_strict_island_modules": production_strict_modules,
        "production_strict_island_minimum": MYPY_PRODUCTION_STRICT_ISLAND_MINIMUM,
        "production_strict_island_no_regression": len(production_strict_modules)
        >= MYPY_PRODUCTION_STRICT_ISLAND_MINIMUM,
        "production_true_strict_count": len(MYPY_PRODUCTION_TRUE_STRICT_FILES),
        "production_true_strict_files": list(MYPY_PRODUCTION_TRUE_STRICT_FILES),
        "local_default_strict_modules": local_default_strict_modules,
        "local_default_strict_module_count": len(local_default_strict_modules),
        "production_true_strict_command": MYPY_PRODUCTION_TRUE_STRICT_COMMAND,
        "ci_production_true_strict_command": ci_production_true_strict_command,
        "ci_production_true_strict_mode": ci_production_true_strict_mode,
        "ci_mypy_command": ci_mypy_command,
        "ci_semantics": ci_semantics,
        "strict_island_gate_files": list(MYPY_STRICT_ISLAND_FILES),
    }


def _logging_test_governance(repo_root: Path) -> JsonObject:
    unit_root = repo_root / "tests" / "unit"
    if not unit_root.exists():
        return {
            "unit_test_files": 0,
            "logging_test_files": 0,
            "logging_test_ratio": 0.0,
            "sample_logging_tests": [],
        }
    unit_files = sorted(unit_root.rglob("*.py"))
    logging_files = sorted(unit_root.rglob("*_logging.py"))
    ratio = len(logging_files) / len(unit_files) if unit_files else 0.0
    classified: dict[str, list[str]] = {
        "keep_observability": [],
        "migration_candidate": [],
        "needs_review": [],
    }
    for path in logging_files:
        category = _classify_logging_test(path)
        classified[category].append(str(path.relative_to(repo_root)).replace("\\", "/"))

    return {
        "unit_test_files": len(unit_files),
        "logging_test_files": len(logging_files),
        "logging_test_ratio": ratio,
        "sample_logging_tests": [str(path.relative_to(repo_root)).replace("\\", "/") for path in logging_files[:20]],
        "heuristic_classification": {
            key: {
                "count": len(paths),
                "samples": paths[:10],
            }
            for key, paths in classified.items()
        },
    }


def _mutation_governance(pyproject: JsonObject, workflow_text: str) -> JsonObject:
    pyproject_mutmut = _pyproject_mutmut(pyproject)
    workflow_scope = _mutation_workflow_scope(workflow_text)
    pyproject_scope = _get_str(pyproject_mutmut, "paths_to_mutate")
    workflow_profile_scope = ""
    if workflow_scope.startswith("profile:"):
        profile_name = workflow_scope.removeprefix("profile:")
        for profile in MUTATION_PROFILES:
            if profile.name == profile_name and len(profile.paths_to_mutate) == 1:
                workflow_profile_scope = profile.paths_to_mutate[0]
                break
    return {
        "pyproject": pyproject_mutmut,
        "workflow_scope": workflow_scope,
        "workflow_profile_scope": workflow_profile_scope,
        "scope_mismatch": bool(
            pyproject_scope
            and workflow_scope
            and workflow_scope != "unknown"
            and (workflow_profile_scope or workflow_scope) != pyproject_scope
        ),
        "kill_rate_threshold": 0.60 if "kill_rate >= 0.60" in workflow_text else None,
        "profiles": [profile.as_dict() for profile in MUTATION_PROFILES],
    }


def build_quality_governance_report(repo_root: Path) -> JsonObject:
    pyproject = _read_toml_object(repo_root / "pyproject.toml")
    coverage_baseline = _read_json_object(repo_root / "docs" / "quality" / "coverage_baseline.json")
    ci_text = _read_text(repo_root / ".github" / "workflows" / "ci.yml")
    mutation_workflow_text = _read_text(repo_root / ".github" / "workflows" / "mutation.yml")

    return {
        "coverage_governance": {
            "baseline": coverage_baseline,
            "pyproject": _pyproject_coverage(pyproject),
            "ci_gate_mode": _coverage_ci_gate_mode(ci_text),
            "long_term_target": {"line_rate": 0.85, "branch_rate": 0.70},
            "critical_path_target": {"line_rate": 0.85, "branch_rate": 0.70},
            "current_full_repo_gate": "baseline_no_regression",
        },
        "mypy_governance": _mypy_governance(repo_root, ci_text),
        "mutation_governance": _mutation_governance(pyproject, mutation_workflow_text),
        "logging_test_governance": _logging_test_governance(repo_root),
    }


def _summary(report: JsonObject) -> JsonObject:
    coverage = _get_mapping(report, "coverage_governance")
    mypy = _get_mapping(report, "mypy_governance")
    mutation = _get_mapping(report, "mutation_governance")
    logging_tests = _get_mapping(report, "logging_test_governance")
    logging_classification = _get_mapping(logging_tests, "heuristic_classification")
    migration_bucket = _get_mapping(logging_classification, "migration_candidate")
    return {
        "coverage_ci_gate_mode": _get_str(coverage, "ci_gate_mode"),
        "coverage_full_repo_gate": _get_str(coverage, "current_full_repo_gate"),
        "coverage_pyproject_fail_under": _get_mapping(coverage, "pyproject").get("fail_under"),
        "coverage_long_term_line_target": _get_mapping(coverage, "long_term_target").get("line_rate"),
        "coverage_long_term_branch_target": _get_mapping(coverage, "long_term_target").get("branch_rate"),
        "mypy_global_ignore_errors": bool(mypy.get("global_ignore_errors")),
        "mypy_strict_island_count": _get_int(mypy, "strict_island_count"),
        "mypy_production_strict_island_count": _get_int(
            mypy,
            "production_strict_island_count",
        ),
        "mypy_production_strict_no_regression": bool(
            mypy.get("production_strict_island_no_regression"),
        ),
        "mypy_production_true_strict_count": _get_int(
            mypy,
            "production_true_strict_count",
        ),
        "mypy_production_true_strict_in_ci": bool(
            mypy.get("ci_production_true_strict_command"),
        ),
        "mypy_production_true_strict_mode": _get_str(
            mypy,
            "ci_production_true_strict_mode",
        ),
        "mypy_ci_semantics": _get_str(mypy, "ci_semantics"),
        "mutation_scope_mismatch": bool(mutation.get("scope_mismatch")),
        "mutation_profile_count": len(_get_list(mutation, "profiles")),
        "logging_test_files": _get_int(logging_tests, "logging_test_files"),
        "logging_migration_candidates": _get_int(migration_bucket, "count"),
        "logging_test_ratio": _get_number(logging_tests, "logging_test_ratio"),
    }


def _profile_command(name: str) -> str:
    for profile in MUTATION_PROFILES:
        if profile.name == name:
            return profile.safe_command()
    known = ", ".join(profile.name for profile in MUTATION_PROFILES)
    raise ValueError(f"Unknown mutation profile: {name}; known={known}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only quality governance inventory.")
    parser.add_argument("--repo-root", default=".")
    parser.add_argument("--summary-only", action="store_true")
    parser.add_argument("--profile-command", choices=[profile.name for profile in MUTATION_PROFILES])
    parser.add_argument("--mypy-strict-island-command", action="store_true")
    parser.add_argument("--mypy-production-strict-command", action="store_true")
    args = parser.parse_args(argv)

    if args.mypy_strict_island_command:
        sys.stdout.write(MYPY_STRICT_ISLAND_COMMAND + "\n")
        return 0

    if args.mypy_production_strict_command:
        sys.stdout.write(MYPY_PRODUCTION_TRUE_STRICT_COMMAND + "\n")
        return 0

    if args.profile_command:
        sys.stdout.write(_profile_command(str(args.profile_command)) + "\n")
        return 0

    report = build_quality_governance_report(Path(str(args.repo_root)).resolve())
    payload = _summary(report) if args.summary_only else report
    sys.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
