"""
文件路径：tests/unit/zservices/test_position_sizing_mode_offline_compare_service.py
文件名：test_position_sizing_mode_offline_compare_service.py
文件职责：验证 PositionSizing 模式离线对照服务的正式根护栏，避免研究计划误写正式目录。
"""

from __future__ import annotations


def test_position_sizing_mode_offline_compare_rejects_formal_trading_plan_root(tmp_path, monkeypatch) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        svc,
        "get_calendar_service",
        lambda: (_ for _ in ()).throw(AssertionError("must reject before calendar")),
    )

    out = svc.generate_position_sizing_mode_offline_compare_report(
        window_end="2026-03-06",
        plan_root_a="reports/trader_plans",
        plan_root_b="reports/position_sizing_mode_compare/plans_b",
        print_json=False,
    )

    assert out.get("status") == "error"
    assert out.get("reason") == "position_sizing_mode_compare_plan_root_points_to_formal_root"
    error = out.get("error") or {}
    assert error.get("parameter") == "plan_root_a"
    assert error.get("protected_root") == "formal_trading_plan_root"
    assert not (tmp_path / "reports" / "trader_plans").exists()


def test_position_sizing_mode_offline_compare_rejects_formal_accounting_root_child(
    tmp_path,
    monkeypatch,
) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        svc,
        "get_calendar_service",
        lambda: (_ for _ in ()).throw(AssertionError("must reject before calendar")),
    )

    out = svc.generate_position_sizing_mode_offline_compare_report(
        window_end="2026-03-06",
        plan_root_a="reports/position_sizing_mode_compare/plans_a",
        plan_root_b="runtime_data/accounting/position_sizing_mode_compare",
        print_json=False,
    )

    assert out.get("status") == "error"
    assert out.get("reason") == "position_sizing_mode_compare_plan_root_points_to_formal_root"
    error = out.get("error") or {}
    assert error.get("parameter") == "plan_root_b"
    assert error.get("protected_root") == "formal_accounting_root"
    assert not (tmp_path / "runtime_data" / "accounting").exists()
