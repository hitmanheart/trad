import json
from pathlib import Path

from zservices.preflight.d1d2_evidence_chain_service import (
    generate_d1d2_evidence_chain_report,
    summarize_d1d2_evidence_chain_issues,
)


def _write_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_final_only_plan(day: str) -> None:
    _write_json(
        Path("reports") / "trader_plans" / day / "trading_plan_final.json",
        {
            "window_end": day,
            "plan_metadata": {
                "as_of_date": day,
                "trader_type": "default",
                "generator_id": "test",
                "cost_model": {
                    "model_id": "cn_a_stock_v0",
                    "commission": 0.00012,
                    "slippage": 0.0002,
                    "transaction_cost_rate": 0.00032,
                    "source": "test",
                },
            },
            "diagnostics": {
                "universe_exclusions": {"status": "success", "excluded_total": 0, "excluded_by_reason": {}},
                "executable_orders": {
                    "status": "success",
                    "reason": "ok",
                    "summary": {"status": "success", "reason_code": "ok", "order_count": 0},
                },
            },
        },
    )


def test_d1d2_evidence_chain_ok_but_offline_eval_missing_is_warning(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    as_of = "2026-01-30"

    _write_json(
        Path("runtime_data")
        / "stock_selection_history"
        / f"{as_of}_stock_selection_by_trader.json",
        {
            "as_of_date": as_of,
            "universe_exclusions": {"status": "success", "excluded_total": 0, "excluded_by_reason": {}},
            "stock_selection_by_trader": {"default": {"selected_symbols": ["000001.SZ"], "scores": [0.5]}},
        },
    )
    _write_json(
        Path("reports") / "trader_plans" / as_of / "trading_plan_default.json",
        {
            "window_end": as_of,
            "plan_metadata": {
                "as_of_date": as_of,
                "trader_type": "default",
                "generator_id": "test",
                "cost_model": {
                    "model_id": "cn_a_stock_v0",
                    "commission": 0.00012,
                    "slippage": 0.0002,
                    "transaction_cost_rate": 0.00032,
                    "source": "test",
                },
            },
            "diagnostics": {
                "universe_exclusions": {"status": "success", "excluded_total": 0, "excluded_by_reason": {}},
                "executable_orders": {
                    "status": "success",
                    "reason": "ok",
                    "summary": {"status": "success", "reason_code": "ok", "order_count": 0},
                },
            },
        },
    )

    report = generate_d1d2_evidence_chain_report(
        plan_root="reports/trader_plans",
        offline_eval_last="runtime_data/trading_plan_offline_eval_last.json",
        as_of_date=as_of,
        write=False,
    )
    issues = summarize_d1d2_evidence_chain_issues(report)

    assert issues["hard_failed"] is False
    assert "offline_eval_exists" in issues["warnings"]


def test_d1d2_evidence_chain_missing_snapshot_is_hard_fail(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    as_of = "2026-01-30"

    _write_json(
        Path("reports") / "trader_plans" / as_of / "trading_plan_default.json",
        {
            "window_end": as_of,
            "plan_metadata": {
                "as_of_date": as_of,
                "trader_type": "default",
                "generator_id": "test",
                "cost_model": {
                    "model_id": "cn_a_stock_v0",
                    "commission": 0.00012,
                    "slippage": 0.0002,
                    "transaction_cost_rate": 0.00032,
                    "source": "test",
                },
            },
            "diagnostics": {
                "universe_exclusions": {"status": "success", "excluded_total": 0, "excluded_by_reason": {}},
                "executable_orders": {
                    "status": "success",
                    "reason": "ok",
                    "summary": {"status": "success", "reason_code": "ok", "order_count": 0},
                },
            },
        },
    )

    report = generate_d1d2_evidence_chain_report(
        plan_root="reports/trader_plans",
        offline_eval_last="runtime_data/trading_plan_offline_eval_last.json",
        as_of_date=as_of,
        write=False,
    )
    issues = summarize_d1d2_evidence_chain_issues(report)

    assert issues["hard_failed"] is True
    assert "snapshot_exists" in issues["hard_missing"]


def test_d1d2_evidence_chain_missing_exec_summary_is_hard_fail(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    as_of = "2026-01-30"

    _write_json(
        Path("runtime_data")
        / "stock_selection_history"
        / f"{as_of}_stock_selection_by_trader.json",
        {
            "as_of_date": as_of,
            "universe_exclusions": {"status": "success", "excluded_total": 0, "excluded_by_reason": {}},
            "stock_selection_by_trader": {"default": {"selected_symbols": ["000001.SZ"], "scores": [0.5]}},
        },
    )
    _write_json(
        Path("reports") / "trader_plans" / as_of / "trading_plan_default.json",
        {
            "window_end": as_of,
            "plan_metadata": {
                "as_of_date": as_of,
                "trader_type": "default",
                "generator_id": "test",
                "cost_model": {
                    "model_id": "cn_a_stock_v0",
                    "commission": 0.00012,
                    "slippage": 0.0002,
                    "transaction_cost_rate": 0.00032,
                    "source": "test",
                },
            },
            "diagnostics": {
                "universe_exclusions": {"status": "success", "excluded_total": 0, "excluded_by_reason": {}},
                "executable_orders": {"status": "success", "reason": "ok"},
            },
        },
    )

    report = generate_d1d2_evidence_chain_report(
        plan_root="reports/trader_plans",
        offline_eval_last="runtime_data/trading_plan_offline_eval_last.json",
        as_of_date=as_of,
        write=False,
    )
    issues = summarize_d1d2_evidence_chain_issues(report)

    assert issues["hard_failed"] is True
    assert "plan_diag_exec_has_summary" in issues["hard_missing"]


def test_d1d2_evidence_chain_marks_explicit_non_trading_day_as_readback_only(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    requested_as_of = "2026-02-01"
    resolved_as_of = "2026-01-30"

    class _StubCalendar:
        def is_trading_day(self, day: str) -> bool:
            return day == resolved_as_of

    monkeypatch.setattr(
        "zservices.preflight.d1d2_evidence_chain_service.get_calendar_service",
        lambda: _StubCalendar(),
    )

    _write_json(
        Path("runtime_data")
        / "stock_selection_history"
        / f"{resolved_as_of}_stock_selection_by_trader.json",
        {
            "as_of_date": resolved_as_of,
            "universe_exclusions": {"status": "success", "excluded_total": 0, "excluded_by_reason": {}},
            "stock_selection_by_trader": {"default": {"selected_symbols": ["000001.SZ"], "scores": [0.5]}},
        },
    )
    _write_json(
        Path("reports") / "trader_plans" / resolved_as_of / "trading_plan_default.json",
        {
            "window_end": resolved_as_of,
            "plan_metadata": {
                "as_of_date": resolved_as_of,
                "trader_type": "default",
                "generator_id": "test",
                "cost_model": {
                    "model_id": "cn_a_stock_v0",
                    "commission": 0.00012,
                    "slippage": 0.0002,
                    "transaction_cost_rate": 0.00032,
                    "source": "test",
                },
            },
            "diagnostics": {
                "universe_exclusions": {"status": "success", "excluded_total": 0, "excluded_by_reason": {}},
                "executable_orders": {
                    "status": "success",
                    "reason": "ok",
                    "summary": {"status": "success", "reason_code": "ok", "order_count": 0},
                },
            },
        },
    )

    report = generate_d1d2_evidence_chain_report(
        plan_root="reports/trader_plans",
        offline_eval_last="runtime_data/trading_plan_offline_eval_last.json",
        as_of_date=requested_as_of,
        write=False,
    )

    resolution = report.get("resolution") if isinstance(report.get("resolution"), dict) else {}
    assert resolution.get("status") == "degraded_read_from_explicit_non_trading_day"
    assert resolution.get("resolved_window_end_day") == resolved_as_of
    assert "只回退到目录最新交易日做只读检查" in str(resolution.get("business_read") or "")


def test_d1d2_evidence_chain_accepts_final_only_current_formal_plan(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    as_of = "2026-01-30"

    _write_json(
        Path("runtime_data") / "stock_selection_history" / f"{as_of}_stock_selection_by_trader.json",
        {
            "as_of_date": as_of,
            "universe_exclusions": {"status": "success", "excluded_total": 0, "excluded_by_reason": {}},
            "stock_selection_by_trader": {"default": {"selected_symbols": ["000001.SZ"], "scores": [0.5]}},
        },
    )
    _write_final_only_plan(as_of)

    report = generate_d1d2_evidence_chain_report(
        plan_root="reports/trader_plans",
        offline_eval_last="runtime_data/trading_plan_offline_eval_last.json",
        as_of_date=as_of,
        write=False,
    )
    issues = summarize_d1d2_evidence_chain_issues(report)

    assert issues["hard_failed"] is False
    assert report["evidence"]["trading_plan_default"]["path"].endswith("/trading_plan_final.json")
