# 文件路径：docs/architecture/zservices_three_layer_map.md
# 文件名：zservices_three_layer_map.md
# 文件职责：记录 `zservices/preflight` 与 `zservices/trading` 的第一层语义分层地图，供后续入口收口与低风险迁移复用。

## 第一层分层结论

## 当前治理状态

- 已完成 `preflight` 低风险 canonical 入口收口的契约保护：
  - `asset_manifest`：`zservices/preflight/asset_manifest/index_service.py`
  - `coverage_readiness`：`zservices/preflight/coverage_readiness/index_service.py`
  - `governance_inventory`：`zservices/preflight/governance_inventory/index_service.py`
  - `offline_eval_compare`：`zservices/preflight/offline_eval_compare/index_service.py`
  - `readout`：`zservices/preflight/readout/index_service.py`
  - `research_replay_sandbox`：`zservices/preflight/research_replay_sandbox/index_service.py`（仅覆盖 readout-only 子集）
- 已补入口回归测试：
  - `tests/unit/zservices/preflight/test_asset_manifest_index_service.py`
  - `tests/unit/zservices/preflight/test_coverage_readiness_index_service.py`
  - `tests/unit/zservices/preflight/test_governance_inventory_index_service.py`
  - `tests/unit/zservices/preflight/test_offline_eval_compare_index_service.py`
  - `tests/unit/zservices/preflight/test_readout_index_service.py`
  - `tests/unit/zservices/preflight/test_research_replay_sandbox_index_service.py`
- 当前仍按低风险路线继续：
  - 只收 import surface 与 dispatcher/shim 契约；
  - 不改任何输出路径、schema、写盘语义、调度入口、latest/history/manifest；
  - 不自动深入 `formal_active`、`promotion_evidence`、`mixed_unclear` 或正式交易主链。
  - `research_replay_sandbox` 当前只收 `structure_intent_research_readout`、`theme_structure_research_readout`、`theme_structure_forward_validation` 三个 readout-only 入口；`distribution_*_backfill`、`distribution_r_track_isolated_training_*`、`distribution_t_track_plan_adjustment` 暂不纳入。
- 停止条件：
  - 需要移动正式消费者、修改调度主链、改变模型产物、改变数据 SSOT、改变交易/资金/仓位语义时，必须先单独做高风险方案与用户确认。

### preflight

- `formal_active`
  - 无。
- `read_only_review`
  - `cloud_review_payload_service.py`
  - `d1_observation_preflight_service.py`
  - `d1d2_evidence_chain_service.py`
  - `evidence_chain_freshness_service.py`
  - `fix_jiaqiang_stage1_rootcause_service.py`
  - `held_action_score_report_service.py`
  - `held_quality_for_team_gate_shadow_service.py`
  - `paper_trading_feedback_service.py`
  - `redis_readout_cache_service.py`
  - `review_case_pack_service.py`
  - `review_memory_service.py`
  - `rl_attribution_service.py`
  - `rl_step_c_system_review_service.py`
  - `stable_env_shadow_summary.py`
  - `strategy_quality_service.py`
  - `weekly_evidence_progress_service.py`
  - `weekly_governance_review_service.py`
  - `weekly_s1_s3_readonly_probe_service.py`
- `offline_eval_compare`
  - `distribution_d_track_exit_compare_service.py`
  - `distribution_r_track_baseline_compare_readout_service.py`
  - `held_action_same_direction_assist_apply_candidate_compare_service.py`
  - `profit_path_diagnostics_result_builders.py`
  - `profit_path_diagnostics_service.py`
- `research_replay_sandbox`
  - `distribution_d_track_backfill_service.py`
  - `distribution_r_track_backfill_service.py`
  - `distribution_r_track_isolated_ablation_pre_review_service.py`
  - `distribution_r_track_isolated_training_result_readout_service.py`
  - `distribution_r_track_isolated_training_runtime_service.py`
  - `distribution_r_track_isolated_training_spec_review_service.py`
  - `distribution_r_track_no_write_ablation_readout_service.py`
  - `distribution_r_track_observation_candidate_service.py`
  - `distribution_risk_daily_snapshot_service.py`
  - `distribution_risk_fact_service.py`
  - `distribution_risk_shared_loader.py`
  - `distribution_s_track_backfill_service.py`
  - `distribution_s_track_selector_compare_service.py`
  - `distribution_t_track_backfill_service.py`
  - `distribution_t_track_long_window_eval_service.py`
  - `distribution_t_track_plan_adjustment_service.py`
  - `structure_intent_phase1a_probe_service.py`
  - `structure_intent_research_readout_service.py`
  - `style_fit_shadow_report_service.py`
  - `theme_structure_forward_validation_service.py`
  - `theme_structure_research_readout_service.py`
- `promotion_evidence`
  - `distribution_d_track_formal_pre_review_service.py`
  - `distribution_phase5_gate_review_service.py`
  - `distribution_t_track_formal_pre_review_service.py`
  - `held_action_formal_candidate_evidence_service.py`
  - `held_action_h3_independent_override_readiness_service.py`
- `manifest_inventory_coverage`
  - `cache_governance_inventory_service.py`
  - `cognitive_asset_manifest_service.py`
  - `context_hub_manifest_service.py`
  - `context_hub_mongo_index_service.py`
  - `data_readiness_service.py`
  - `evaluation_asset_manifest_service.py`
  - `formal_fallback_inventory_service.py`
  - `import_surface_audit_service.py`
  - `invisible_mainline_scan_service.py`
  - `local_data_coverage_service.py`
  - `raw_snapshot_coverage_audit_service.py`
- `mixed_unclear`
  - `__init__.py`
  - `data_update_scheduler_preflight.py`
  - `formal_evidence_summary_core_compacts.py`
  - `formal_evidence_summary_held_action.py`
  - `formal_evidence_summary_layers.py`
  - `formal_evidence_summary_payload.py`
  - `formal_evidence_summary_profit.py`
  - `formal_evidence_summary_rl_mainline_io.py`
  - `formal_evidence_summary_rl_migration.py`
  - `formal_evidence_summary_service.py`
  - `formal_evidence_summary_step_c.py`
  - `formal_evidence_summary_team_gate.py`
  - `formal_evidence_summary_utils.py`
  - `trading_plan_briefing_helpers.py`
  - `trading_plan_briefing_service.py`

### trading

- `formal_active`
  - `calendar_service.py`
  - `market_env_behavior_gate.py`
  - `position_sizing_mode_governance_contract.py`
  - `position_sizing_mode_policy_service.py`
  - `signal_generation_service.py`
  - `team_account_exposure_service.py`
  - `team_seat_budget_snapshot_service.py`
  - `trade_gate_service.py`
  - `trader_universe_policy.py`
  - `trading_plan_generation_runtime.py`
  - `trading_plan_generation_service.py`
  - `trading_plan_generation_shared.py`
  - `trading_policy_service.py`
  - `universe_resolver.py`
- `offline_eval_compare`
  - `exit_policy_offline_compare_service.py`
  - `market_env_trader_weight_calibration_service.py`
  - `max_position_size_offline_compare_service.py`
  - `offline_eval_history_source_policy.py`
  - `phase0_offline_compare_service.py`
  - `position_sizing_mode_offline_compare_service.py`
  - `position_sizing_posterior_service.py`
  - `score_return_calibration_service.py`
  - `team_gate_long_window_compare_service.py`
  - `trade_gate_offline_compare_service.py`
  - `trading_plan_offline_evaluation_service.py`
  - `trading_policy_tuning_batch_service.py`
- `research_replay_sandbox`
  - `held_action_replay_sandbox_service.py`
  - `production_aligned_replay_service.py`
  - `trading_plan_backfill_service.py`
- `promotion_evidence`
  - `paper_auto_evolution_service.py`
  - `paper_risk_management_promotion_service.py`
  - `promotion_evidence_service.py`
  - `stock_selector_auto_promotion_service.py`
  - `trading_policy_chain_evidence_service.py`
- `manifest_inventory_coverage`
  - 无。
- `mixed_unclear`
  - `__init__.py`
  - `candidate_generation_config_registry.py`
  - `candidate_generation_governance_service.py`
  - `candidate_generation_service.py`
  - `stock_selection_service.py`
  - `stock_selector_config_registry.py`
  - `team_gate_long_window_compare_summary_helpers.py`

## 后续治理优先级

1. 先从 `manifest_inventory_coverage` 与 `read_only_review` 做第二层入口收口。
2. `research_replay_sandbox` 已先完成 readout-only 薄入口收口；后续只读盘点 research write / isolated training / formal candidate adjacent 子车道，不急着扩大入口。
3. `mixed_unclear` 仅做入口整理，不急着物理迁移。
4. `formal_active` 与 `promotion_evidence` 默认不碰，除非已有明确低风险局部目标。
