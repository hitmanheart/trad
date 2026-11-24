"""
文件路径：tests/unit/test_trading_plan_briefing_service.py
文件名：test_trading_plan_briefing_service.py
文件职责：验证每日简报只读复用正式计划/选股快照，且不会把 signals 误当 orders。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.unit.trading_plan_briefing_test_helpers import write_json
from zservices.preflight import trading_plan_briefing_service
from zservices.preflight.trading_plan_briefing_service import generate_trading_plan_briefing_report


def _required_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return value


def _required_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def _required_dict_rows(value: object) -> list[dict[str, object]]:
    rows = _required_list(value)
    assert all(isinstance(row, dict) for row in rows)
    return [row for row in rows if isinstance(row, dict)]


def test_briefing_offline_eval_keeps_formal_and_isolated_sources_separate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-03"
    write_json(
        Path("reports/trader_plans") / as_of / "trading_plan_final.json",
        {"trading_plan": {"orders": [], "status": "ok"}},
    )
    legacy_name = "trading_plan_offline_eval_last.json"
    retired_global = Path("runtime_data") / legacy_name
    write_json(retired_global, {"status": "ok", "source": "retired_global"})
    original = retired_global.read_bytes()
    current_report = Path("runtime_data/replay/offline_eval_reports/scorecard.json")
    monkeypatch.setattr(
        trading_plan_briefing_service,
        "_load_current_fair25d_for_briefing",
        lambda: ({"status": "ok"}, current_report),
    )

    for formal_root in (Path("runtime_data"), tmp_path / "runtime_data"):
        report = generate_trading_plan_briefing_report(as_of_date=as_of, output_root=formal_root)
        assert _required_dict(report["input_sources"])["trading_plan_offline_eval"] == current_report.as_posix()

    isolated_root = tmp_path / "replay" / "runtime_data"
    report = generate_trading_plan_briefing_report(as_of_date=as_of, output_root=isolated_root)
    assert _required_dict(report["input_sources"])["trading_plan_offline_eval"] is None

    isolated_history = isolated_root / legacy_name
    write_json(isolated_history, {"status": "ok", "source": "isolated_history"})
    report = generate_trading_plan_briefing_report(as_of_date=as_of, output_root=isolated_root)
    assert _required_dict(report["input_sources"])["trading_plan_offline_eval"] == isolated_history.as_posix()
    assert retired_global.read_bytes() == original


@pytest.mark.parametrize(
    ("memory_date", "status", "history", "active"),
    [
        ("2026-03-03", "ok", False, True),
        ("2026-03-02", "ok", False, False),
        ("2026-03-04", "ok", False, False),
        (None, "ok", False, False),
        (20260303, "ok", False, False),
        ("2026-02-30", "ok", False, False),
        ("20260303", "ok", False, False),
        ("2026-03-03", "error", False, False),
        ("2026-03-02", "ok", True, False),
    ],
)
def test_briefing_only_activates_same_date_memory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    memory_date: object,
    status: str,
    history: bool,
    active: bool,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-03"
    plan_path = tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_final.json"
    write_json(plan_path, {"trading_plan": {"orders": [], "status": "ok"}})
    review_root = tmp_path / "runtime_data" / "test" / "review"
    memory_path = (
        review_root / "review_memory_history" / f"{as_of}__demo.json"
        if history
        else review_root / "review_memory_last.json"
    )
    memory: dict[str, object] = {
        "status": status,
        "as_of_date": memory_date,
        "active_experience_warnings": [{"code": "old_lesson", "last_hit_date": "2025-01-01"}],
    }
    write_json(memory_path, memory)
    original = memory_path.read_bytes()
    for _ in range(2):
        out = generate_trading_plan_briefing_report(as_of_date=as_of, write=False)
        warnings = _required_dict_rows(out["active_experience_warnings"])
        assert bool(warnings) is active
        assert _required_dict(out["input_sources"])["review_memory_last"] == memory_path.relative_to(tmp_path).as_posix()
        if active:
            assert warnings[0]["last_hit_date"] == "2025-01-01"
    assert memory_path.read_bytes() == original
    assert not (review_root.parent / "trading_plan_brief_last.json").exists()




def test_trading_plan_briefing_input_sources_expose_governed_final_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-03-03"
    write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_final.json",
        {
            "trading_plan": {
                "orders": [{"symbol": "600001.SH", "target_position": 0.2}],
                "total_value": 1000,
                "status": "ok",
                "reason": "ready",
            }
        },
    )
    write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_governed_final.json",
        {
            "trading_plan": {
                "orders": [{"symbol": "600001.SH", "target_position": 0.18}],
                "total_value": 1000,
                "status": "ok",
                "reason": "ready",
            }
        },
    )

    out = generate_trading_plan_briefing_report(as_of_date=as_of, write=False)

    input_sources = _required_dict(out["input_sources"])
    assert str(input_sources["trading_plan_governed_final"]).endswith(
        f"reports/trader_plans/{as_of}/trading_plan_governed_final.json"
    )
    assert "trading_plan_governed_default" not in input_sources


def test_trading_plan_briefing_report_reads_current_final_only_formal_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    as_of = "2026-06-18"
    write_json(
        tmp_path / "reports" / "trader_plans" / as_of / "trading_plan_final.json",
        {
            "trading_plan": {
                "orders": [{"symbol": "600001.SH", "target_position": 0.2}],
                "total_value": 1000,
                "status": "ok",
                "reason": "ready",
            },
            "signals": [],
            "trade_gate": {"trade_enabled": True, "decision": "allow", "reason": "ok"},
            "diagnostics": {
                "market_env": {"environment": "bull", "confidence": 0.8},
                "trade_gate": {"trade_enabled": True},
                "executable_orders": {"status": "ok"},
                "team_account_exposure": {"status": "ok"},
                "position_sizing": {
                    "mode_effective": "market_regime_position_overlay_v1",
                    "apply_mode_effective": "enforce",
                    "status": "success",
                    "reason": "ok",
                    "formal_boundary": {
                        "status": "active",
                        "behavior_scope_effective": "cap_shrink_fail_closed_only",
                        "no_amplify_above_baseline": True,
                    },
                },
                "exit_policy": {
                    "apply_mode_effective": "off",
                    "status": "off",
                    "effects": {"changed_symbols_count": 0},
                },
            },
        },
    )
    write_json(
        tmp_path / "runtime_data" / "stock_selection_history" / f"{as_of}_stock_selection_by_trader.json",
        {"stock_selection_by_trader": {}},
    )

    out = generate_trading_plan_briefing_report(as_of_date=as_of, write=False)

    assert out["status"] == "ok"
    input_sources = _required_dict(out["input_sources"])
    assert str(input_sources["formal_team_plan"]).endswith(f"reports/trader_plans/{as_of}/trading_plan_final.json")
    assert input_sources["formal_team_plan_role"] == "final"
    assert "当前正式计划" in str(input_sources["formal_team_plan_label"] or "")
