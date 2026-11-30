"""
文件路径：tests/unit/zservices/test_training_jobs_direct_consumer_guard.py
文件名：test_training_jobs_direct_consumer_guard.py
文件职责：约束 tools、zui 和其他 zservices 模块对 training/jobs 的直接依赖。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path


def _collect_imports(
    *,
    module_prefix: str,
    pattern: re.Pattern[str],
    scan_root_names: tuple[str, ...] = ("tools", "zui"),
) -> set[tuple[str, str]]:
    root = Path(__file__).resolve().parents[3]
    scan_roots = [root / name for name in scan_root_names]
    found: set[tuple[str, str]] = set()
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in sorted(scan_root.rglob("*.py")):
            src = path.read_text(encoding="utf-8", errors="ignore")
            if module_prefix not in src:
                continue
            tree = ast.parse(src, filename=str(path))
            relative_path = path.relative_to(root).as_posix()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        module = str(alias.name or "")
                        if pattern.match(module):
                            found.add((relative_path, module))
                elif isinstance(node, ast.ImportFrom):
                    module = str(node.module or "")
                    if module == module_prefix:
                        for alias in node.names:
                            imported_module = f"{module}.{alias.name}"
                            if pattern.match(imported_module):
                                found.add((relative_path, imported_module))
                    elif pattern.match(module):
                        found.add((relative_path, module))
    return found


def test_training_direct_consumers_stay_explicitly_allowlisted() -> None:
    allowed_direct_imports = {
        ("tools/build_sector_moneyflow_feature_research.py", "zservices.training.sector_moneyflow_feature_research_service"),
        ("tools/build_stock_selection_factor_governance.py", "zservices.training.stock_selection_factor_governance_service"),
        ("tools/build_stock_selection_quality_regime_slice.py", "zservices.training.stock_selection_quality_regime_slice_service"),
        ("tools/build_stock_selection_quality_snapshot.py", "zservices.training.stock_selection_factor_governance_service"),
        ("tools/build_stock_selection_quality_snapshot.py", "zservices.training.stock_selection_quality_regime_slice_service"),
        ("tools/build_stock_selection_quality_snapshot.py", "zservices.training.stock_selection_quality_service"),
        ("tools/build_stock_selection_quality_snapshot.py", "zservices.training.stock_selection_quality_weekly_rollup_service"),
        ("tools/build_stock_selection_quality_weekly_rollup.py", "zservices.training.stock_selection_quality_weekly_rollup_service"),
        ("tools/diagnostics/build_selector_pair_top10_symbol_diff.py", "zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service"),
        ("tools/diagnostics/build_selector_pair_top10_symbol_diff.py", "zservices.training.stock_selection_quality_service"),
        ("tools/diagnostics/check_rl_optuna_batch_readiness.py", "zservices.training.training_activity_runtime"),
        ("tools/diagnostics/show_rl_optuna_batch_progress.py", "zservices.training.training_activity_runtime"),
        ("tools/diagnostics/train_held_action_shadow_supervised.py", "zservices.training.held_action_shadow_training_service"),
        ("tools/replay_model_gate_v3.py", "zservices.training.rl_training_runtime_incumbent"),
        ("tools/replay_model_gate_v3.py", "zservices.training.rl_training_runtime_promotion"),
        ("tools/rl_manual_compat_registry_helpers.py", "zservices.training.rl_training_runtime_schedule"),
        ("tools/rl_manual_compat_runtime_helpers.py", "zservices.training.rl_training_runtime_schedule"),
        ("tools/rl_manual_compat_runtime_helpers.py", "zservices.training.training_activity_runtime"),
        # Batch repeats must use the same exact-date window and frozen incumbent as the training runtime.
        ("tools/rl_training_schedule_batch_helpers.py", "zservices.training.rl_training_runtime_eval_flow_helpers"),
        ("tools/rl_training_schedule_batch_helpers.py", "zservices.training.rl_training_runtime_registry"),
        ("tools/rl_training_schedule_batch_helpers.py", "zservices.training.rl_training_runtime_schedule"),
        # Resuming seed 2 checks the same frozen snapshot receipt as the evaluation sidecar.
        ("tools/rl_training_schedule_batch_helpers.py", "zservices.training.rl_training_runtime_training_setup_helpers"),
        ("tools/run_optuna_lgbm_research_once.py", "zservices.training.lgbm_training_runtime"),
        ("tools/run_optuna_research_once.py", "zservices.training.rl_training_runtime"),
        ("tools/run_rl_manual_compat_training.py", "zservices.training.training_activity_runtime"),
        ("tools/run_rl_training_from_schedule.py", "zservices.training.rl_training_runtime"),
        ("tools/run_rl_training_from_schedule.py", "zservices.training.rl_training_runtime_data"),
        ("tools/run_rl_training_from_schedule.py", "zservices.training.rl_training_runtime_eval_flow_helpers"),
        # The CLI and scheduler stamp the same release-lane metadata before either launches training.
        ("tools/run_rl_training_from_schedule.py", "zservices.training.rl_training_runtime_metadata"),
        ("tools/run_rl_training_from_schedule.py", "zservices.training.rl_training_runtime_observation"),
        ("tools/run_rl_training_from_schedule.py", "zservices.training.rl_training_runtime_schedule"),
        ("tools/run_rl_training_from_schedule.py", "zservices.training.training_activity_runtime"),
        ("tools/show_rl_training_batch_summary.py", "zservices.training.rl_training_runtime_schedule"),
        ("tools/show_rl_training_progress.py", "zservices.training.training_activity_runtime"),
        ("tools/stock_selector_quality_repair_flow_helpers.py", "zservices.training.lgbm_training_runtime"),
        ("tools/stock_selector_quality_repair_flow_helpers.py", "zservices.training.stock_selection_quality_service"),
        ("tools/stock_selector_quality_repair_paired_scope_helpers.py", "zservices.training.lgbm_training_runtime_ranker_config"),
        ("tools/train_stock_selection_lgbm_ranker_ssot_p0.py", "zservices.training.lgbm_training_runtime"),
        ("tools/write_rl_training_handoff.py", "zservices.training.rl_training_runtime_schedule"),
        ("zui/services/rl_training_data_service.py", "zservices.training.training_activity_runtime"),
        ("zui/services/system_overview_operations.py", "zservices.training.training_activity_runtime"),
    }

    found = _collect_imports(
        module_prefix="zservices.training",
        pattern=re.compile(r"^zservices\.training\.[A-Za-z0-9_]+$"),
    )

    assert found == allowed_direct_imports


def test_jobs_direct_consumers_stay_explicitly_allowlisted() -> None:
    allowed_direct_imports = {
        ("tools/diagnostics/daily_workflow_smoke.py", "zservices.jobs.data_update_scheduler"),
        ("tools/run_distribution_t_track_adjustment_once.py", "zservices.jobs.data_update_scheduler"),
        ("tools/run_research_iofast_runner.py", "zservices.jobs.data_update_scheduler.research_iofast_runner"),
        ("tools/run_distribution_t_track_adjustment_once.py", "zservices.jobs.data_update_scheduler.task_defs"),
        ("tools/run_trader_plan_export_once.py", "zservices.jobs.data_update_scheduler.task_request_inbox"),
        ("tools/submit_offline_compare_request_common.py", "zservices.jobs.data_update_scheduler.task_request_inbox"),
        ("tools/submit_trading_policy_tuning_batch_request.py", "zservices.jobs.data_update_scheduler.task_request_inbox"),
        ("zui/services/data_management_operations.py", "zservices.jobs.data_update_scheduler.task_request_inbox"),
        ("zui/services/data_management_operations.py", "zservices.jobs.task_queue_manager"),
        ("zui/services/data_management_operations.py", "zservices.jobs.unified_data_download_job"),
        ("zui/services/system_tools_data_service.py", "zservices.jobs.data_update_scheduler.defaults"),
        ("zui/services/trading_plan_operations.py", "zservices.jobs.data_update_scheduler.defaults"),
        ("zui/services/trading_plan_operations.py", "zservices.jobs.data_update_scheduler.task_request_inbox"),
            ("tools/run_ai_data_health_check.py", "zservices.jobs.data_update_scheduler.task_request_inbox"),
            ("tools/run_ai_data_health_check.py", "zservices.jobs.data_update_scheduler.margin_retry_timing"),
        }

    found = _collect_imports(
        module_prefix="zservices.jobs",
        pattern=re.compile(r"^zservices\.jobs\.[A-Za-z0-9_\.]+$"),
    )

    assert found == allowed_direct_imports


def test_training_runtime_external_consumers_stay_explicitly_allowlisted() -> None:
    allowed_direct_imports = {
        ("zservices/bootstrap/training_contract_registration.py", "zservices.training.news_feature_provider_impl"),
        # The scheduler owns boot recovery and delegates orphan reconciliation to the training owner.
        ("zservices/jobs/data_update_scheduler/__main__.py", "zservices.training.training_activity_runtime"),
        # The selection job orchestrates these existing producers after selection completes.
        ("zservices/jobs/data_update_scheduler/scheduler_stock_selection.py", "zservices.training.stock_selection_factor_governance_service"),
        ("zservices/jobs/data_update_scheduler/scheduler_stock_selection.py", "zservices.training.stock_selection_quality_regime_slice_service"),
        ("zservices/jobs/data_update_scheduler/scheduler_stock_selection.py", "zservices.training.stock_selection_quality_service"),
        ("zservices/jobs/data_update_scheduler/scheduler_stock_selection.py", "zservices.training.stock_selection_quality_weekly_rollup_service"),
        ("zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_lgbm_weekly_training.py", "zservices.training.lgbm_training_runtime"),
        ("zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_lgbm_weekly_training.py", "zservices.training.lgbm_training_runtime_ranker_config"),
        ("zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_lgbm_weekly_training.py", "zservices.training.style_fit_shadow_training_service"),
        ("zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_rl_training.py", "zservices.training.rl_training_runtime"),
        # The training task freezes candidate provenance, release metadata and incumbent before the repeats.
        ("zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_rl_training.py", "zservices.training.rl_training_runtime_data"),
        ("zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_rl_training.py", "zservices.training.rl_training_runtime_metadata"),
        ("zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_rl_training.py", "zservices.training.rl_training_runtime_registry"),
        ("zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_rl_training.py", "zservices.training.rl_training_runtime_schedule"),
        ("zservices/preflight/held_action_formal_candidate_evidence_service.py", "zservices.training.held_action_shadow_shared"),
        ("zservices/preflight/held_action_score_report_service.py", "zservices.training.held_action_shadow_shared"),
        ("zservices/preflight/style_fit_shadow_report_service.py", "zservices.training.style_fit_shadow_training_service"),
        # Both replay lanes share the serving policy/risk snapshots and manifest-bound input identities.
        # Keep the setup helper dependency scoped here until those bindings have a stable owner.
        ("zservices/trading/production_aligned_replay_service.py", "zservices.training.rl_serving_runtime_observation"),
        ("zservices/trading/production_aligned_replay_service.py", "zservices.training.rl_training_runtime_training_setup_helpers"),
        ("zservices/trading/stock_selector_config_registry.py", "zservices.training.lgbm_training_runtime_ranker_config"),
        ("zservices/trading/stock_selector_auto_promotion_service.py", "zservices.training.lgbm_training_runtime_ranker_config"),
        ("zservices/trading/trading_plan_generation_service.py", "zservices.training.rl_serving_runtime"),
        ("zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py", "zservices.training.rl_serving_runtime"),
        ("zservices/trading/stock_selection_snapshot_replay_service.py", "zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service"),
    }

    found = _collect_imports(
        module_prefix="zservices.training",
        pattern=re.compile(r"^zservices\.training\.[A-Za-z0-9_]+$"),
        scan_root_names=("zservices",),
    )
    found = {row for row in found if not row[0].startswith("zservices/training/")}

    assert found == allowed_direct_imports
