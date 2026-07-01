"""
文件路径：tests/unit/zservices/test_current_formal_consumer_no_default_fallback_guard.py
文件名：test_current_formal_consumer_no_default_fallback_guard.py
文件职责：防回流护栏；约束正式 current formal 消费者不得重新引入 default 别名的外部 fallback。
"""

from __future__ import annotations

from pathlib import Path


def test_current_formal_consumers_do_not_reference_default_alias_fallback() -> None:
    root = Path(__file__).resolve().parents[3]
    guarded_files = [
        "zservices/preflight/trading_plan_briefing_service.py",
        "zservices/preflight/review_case_pack_service.py",
        "zservices/preflight/evidence_chain_freshness_service.py",
        "zservices/preflight/paper_trading_feedback_service.py",
        "zservices/preflight/d1d2_evidence_chain_service.py",
        "zservices/preflight/rl_step_c_system_review_service.py",
        "zservices/jobs/data_update_scheduler/scheduler_core_mixin.py",
        "zservices/jobs/data_update_scheduler/scheduler_selection_mixin.py",
        "zui/pages/trade_switches_page.py",
        "zui/pages/trade_gate_review_page.py",
        "zui/pages/trading_plan_page.py",
    ]
    forbidden_markers = [
        '"trading_plan_default.json"',
        "'trading_plan_default.json'",
        "FORMAL_DEFAULT_PLAN_FILE",
    ]

    violations: list[str] = []
    for relative in guarded_files:
        text = (root / relative).read_text(encoding="utf-8", errors="ignore")
        for marker in forbidden_markers:
            if marker in text:
                violations.append(f"{relative}: contains forbidden current-formal fallback marker {marker}")

    assert violations == []


def test_replay_consumers_use_explicit_replay_helper_and_official_readback_is_retired() -> None:
    root = Path(__file__).resolve().parents[3]
    required_helper_markers = {
        "zservices/preflight/profit_path_diagnostics_service.py": "resolve_replay_team_plan_path",
        "zservices/trading/trading_plan_offline_evaluation_service.py": "resolve_replay_team_plan_path",
        "zservices/review/buy_path_compression_trace_service.py": "resolve_current_formal_team_plan_path",
        "zservices/preflight/review_case_pack_service.py": "resolve_workflow_visible_formal_team_plan_path",
        "zservices/trading/team_gate_long_window_compare_service.py": "resolve_workflow_visible_formal_team_plan_path",
        "zservices/preflight/fix_jiaqiang_stage1_rootcause_service.py": "resolve_workflow_visible_formal_team_plan_path",
        "zservices/preflight/held_action_h3_independent_override_readiness_service.py": "resolve_workflow_visible_formal_team_plan_path",
    }
    retired_markers = [
        "resolve_" + "official_" + "historical_" + "team_plan_path",
        "_iter_" + "legacy_" + "official_" + "readback_" + "plan_paths",
        "legacy_" + "official_" + "readback",
        "official " + "historical " + "readback",
    ]

    missing: list[str] = []
    for relative, marker in required_helper_markers.items():
        text = (root / relative).read_text(encoding="utf-8", errors="ignore")
        if marker not in text:
            missing.append(f"{relative}: missing explicit helper {marker}")

    retired_violations: list[str] = []
    guarded_roots = ["zservices", "tests"]
    for guarded_root in guarded_roots:
        for path in (root / guarded_root).rglob("*.py"):
            relative = path.relative_to(root).as_posix()
            text = path.read_text(encoding="utf-8", errors="ignore")
            for marker in retired_markers:
                if marker in text:
                    retired_violations.append(f"{relative}: contains retired official readback marker {marker}")

    assert missing == []
    assert retired_violations == []
