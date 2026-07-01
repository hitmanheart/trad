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
