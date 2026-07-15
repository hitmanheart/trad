"""
文件路径：tests/unit/test_trading_test_governance_guard.py
文件名：test_trading_test_governance_guard.py
文件职责：防止交易测试风险矩阵及其关键分层验证入口被静默删除或降级为数量指标。
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_trading_risk_matrix_keeps_layered_contract_and_non_quantity_goal() -> None:
    workflow = (ROOT / "docs/quality/testing_workflow.md").read_text(encoding="utf-8")

    for required_text in (
        "交易风险覆盖矩阵",
        "不以 Hypothesis、`parametrize`、测试文件数或覆盖率百分比作为目标",
        "属性测试：只用于无外部 I/O 的确定性核心",
        "集成测试：使用真实本地文件实现",
        "E2E：只验证跨边界语义",
        "覆盖率只用于防退化，不能作为单一放行或阻断条件",
    ):
        assert required_text in workflow


def test_critical_trading_test_layers_keep_their_evidence_entrypoints() -> None:
    expected_test_names = {
        "tests/unit/zcore/execution/test_paper_trading_venue_rules.py": (
            "test_buy_fill_never_exceeds_cash_or_requested_lot_quantity",
            "test_t1_rule_never_consumes_locked_same_day_lots",
            "test_order_rule_decision_table",
        ),
        "tests/unit/zservices/accounting/test_account_snapshot_service.py": (
            "test_seat_holdings_preserve_t1_lot_partition",
            "test_seat_cash_round_trip_loses_only_declared_fees",
        ),
        "tests/integration/test_trading_persistence_recovery.py": (
            "test_task_request_inbox_recovers_claim_and_requires_new_request_after_failure",
            "test_ledger_fill_deduplication_and_snapshot_last_are_monotonic",
        ),
        "tests/e2e/test_formal_trading_execution_recovery_e2e.py": (
            "test_formal_plan_to_execution_ledger_snapshot_closes_single_day_loop",
        ),
    }
    for relative_path, test_names in expected_test_names.items():
        source = (ROOT / relative_path).read_text(encoding="utf-8")
        for test_name in test_names:
            assert f"def {test_name}" in source
