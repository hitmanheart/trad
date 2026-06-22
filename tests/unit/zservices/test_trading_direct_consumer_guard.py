"""
文件路径：tests/unit/zservices/test_trading_direct_consumer_guard.py
文件名：test_trading_direct_consumer_guard.py
文件职责：防回流护栏；约束 tools/zui 新消费者不得继续扩散 zservices.trading 底层 service 直连导入。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path


def test_trading_direct_service_consumers_stay_explicitly_allowlisted() -> None:
    root = Path(__file__).resolve().parents[3]
    allowed_direct_imports = {
        ("tools/audit_trading_plan_exposure.py", "zservices.trading.trading_policy_service"),
        ("tools/backfill_weekly_offline_eval_history.py", "zservices.trading.market_env_trader_weight_calibration_service"),
        ("tools/backfill_weekly_offline_eval_history.py", "zservices.trading.position_sizing_posterior_service"),
        ("tools/backfill_weekly_offline_eval_history.py", "zservices.trading.promotion_evidence_service"),
        ("tools/backfill_weekly_offline_eval_history.py", "zservices.trading.score_return_calibration_service"),
        ("tools/backfill_weekly_offline_eval_history.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/calibrate_score_return_once.py", "zservices.trading.score_return_calibration_service"),
        ("tools/checks/check_position_sizing_auto_once.py", "zservices.trading.trading_plan_generation_service"),
        ("tools/diagnostics/analyze_raw_vs_formal_research.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/diagnostics/build_light_formal_vs_raw_compare_attribution.py", "zservices.trading.calendar_service"),
        ("tools/diagnostics/build_raw_trader_plan_adapter_smoke.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/diagnostics/build_research_account_snapshots.py", "zservices.trading.max_position_size_offline_compare_service"),
        ("tools/diagnostics/build_selection_score_saturation_diagnostics.py", "zservices.trading.trading_plan_generation_service"),
        ("tools/diagnostics/compare_raw_vs_formal_plan_smoke.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/diagnostics/walk_forward_governance_report.py", "zservices.trading.trading_plan_generation_service"),
        ("tools/diagnostics/weekly_governance_review.py", "zservices.trading.market_env_trader_weight_calibration_service"),
        ("tools/diagnostics/weekly_governance_review.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/refresh_bayes_evidence_closure.py", "zservices.trading.position_sizing_mode_policy_service"),
        ("tools/refresh_bayes_evidence_closure.py", "zservices.trading.position_sizing_posterior_service"),
        ("tools/refresh_bayes_evidence_closure.py", "zservices.trading.score_return_calibration_service"),
        ("tools/replay_weekly_offline_eval_history.py", "zservices.trading.market_env_trader_weight_calibration_service"),
        ("tools/replay_weekly_offline_eval_history.py", "zservices.trading.position_sizing_posterior_service"),
        ("tools/replay_weekly_offline_eval_history.py", "zservices.trading.promotion_evidence_service"),
        ("tools/replay_weekly_offline_eval_history.py", "zservices.trading.score_return_calibration_service"),
        ("tools/replay_weekly_offline_eval_history.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/replay_weekly_stock_selection_history.py", "zservices.trading.team_gate_long_window_compare_service"),
        ("tools/rl_evaluation_p1_facts.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/rl_training_schedule_audit_helpers.py", "zservices.trading.trading_plan_backfill_service"),
        ("tools/rl_training_schedule_audit_helpers.py", "zservices.trading.trading_plan_generation_service"),
        ("tools/rl_training_schedule_audit_helpers.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/run_light_formal_vs_raw_compare_standard.py", "zservices.trading.production_aligned_replay_service"),
        ("tools/run_raw_intent_vs_formal_long_window_compare.py", "zservices.trading.calendar_service"),
        ("tools/run_raw_intent_vs_formal_long_window_compare.py", "zservices.trading.held_action_replay_sandbox_service"),
        ("tools/run_raw_intent_vs_formal_long_window_compare.py", "zservices.trading.max_position_size_offline_compare_service"),
        ("tools/run_raw_intent_vs_formal_long_window_compare.py", "zservices.trading.production_aligned_replay_service"),
        ("tools/run_raw_intent_vs_formal_long_window_compare.py", "zservices.trading.trading_plan_offline_evaluation_service"),
        ("tools/run_weekend_offline_eval_once.py", "zservices.trading.paper_auto_evolution_service"),
        ("tools/trade_gate/offline_compare.py", "zservices.trading.trade_gate_offline_compare_service"),
        ("tools/update_position_sizing_posterior_once.py", "zservices.trading.position_sizing_posterior_service"),
        ("zui/pages/data_management_page_modules/download_business_logic.py", "zservices.trading.calendar_service"),
        ("zui/pages/promotion_review_page.py", "zservices.trading.promotion_evidence_service"),
        ("zui/pages/system_overview_page.py", "zservices.trading.promotion_evidence_service"),
        ("zui/pages/trading_plan_page_modules/trading_plan_page_display_adapters.py", "zservices.trading.trading_policy_service"),
        ("zui/pages/trading_plan_page_modules/trading_plan_page_workflow_readouts.py", "zservices.trading.calendar_service"),
    }
    direct_service_pattern = re.compile(r"^zservices\.trading\.[A-Za-z0-9_]+_service$")
    scan_roots = [
        root / "tools",
        root / "zui",
    ]

    found: set[tuple[str, str]] = set()
    for scan_root in scan_roots:
        if not scan_root.exists():
            continue
        for path in sorted(scan_root.rglob("*.py")):
            src = path.read_text(encoding="utf-8", errors="ignore")
            if "zservices.trading" not in src:
                continue
            tree = ast.parse(src, filename=str(path))
            relative_path = path.relative_to(root).as_posix()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        module = str(alias.name or "")
                        if direct_service_pattern.match(module):
                            found.add((relative_path, module))
                elif isinstance(node, ast.ImportFrom):
                    module = str(node.module or "")
                    if direct_service_pattern.match(module):
                        found.add((relative_path, module))

    assert found == allowed_direct_imports
