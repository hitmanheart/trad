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


def test_position_sizing_mode_offline_compare_blocks_large_overwrite_rebuild(
    tmp_path,
    monkeypatch,
) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)

    class _Calendar:
        def get_trading_days(self, start_date, end_date):  # noqa: ANN001
            class _Result:
                trading_days = ["2026-03-04", "2026-03-05", "2026-03-06"]

            return _Result()

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "_build_trading_plan_generation_config_with_overrides", lambda **_kwargs: object())

    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    snapshot_root.mkdir(parents=True)
    for day in ["2026-03-04", "2026-03-05", "2026-03-06"]:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")

    try:
        svc.generate_position_sizing_mode_offline_compare_report(
            window_end="2026-03-06",
            eval_horizon_trading_days=3,
            snapshot_root=str(snapshot_root),
            plan_root_a="reports/position_sizing_mode_compare/plans_a",
            plan_root_b="reports/position_sizing_mode_compare/plans_b",
            overwrite_plans=True,
            max_plan_build_count=1,
            print_json=False,
        )
    except RuntimeError as exc:
        assert "position_sizing_mode_compare_plan_rebuild_too_heavy" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected heavy rebuild guard to fail fast")


def test_position_sizing_mode_offline_compare_skip_plan_generation_reuses_existing_plans(
    tmp_path,
    monkeypatch,
) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)

    class _Calendar:
        def get_trading_days(self, start_date, end_date):  # noqa: ANN001
            class _Result:
                trading_days = ["2026-03-04", "2026-03-05", "2026-03-06"]

            return _Result()

    def _fake_offline_eval_report(*, cache_key, plan_root, window_end, hz):  # noqa: ANN001
        return {
            "results": {
                f"default__{int(hz)}": {
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "total_return": 0.01 if str(plan_root).endswith("plans_a") else 0.02,
                            "max_drawdown": -0.01,
                            "trade_count": 3,
                        }
                    },
                    "plan_coverage_ratio": 1.0,
                    "window_start": "2026-03-04",
                    "window_end": str(window_end),
                    "plan_missing_days_count": 0,
                }
            }
        }

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "_build_trading_plan_generation_config_with_overrides", lambda **_kwargs: object())
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_for_date",
        lambda **_kwargs: (_ for _ in ()).throw(AssertionError("must not generate plans when skipped")),
    )
    monkeypatch.setattr(svc, "_load_or_build_offline_eval_report", _fake_offline_eval_report)

    out = svc.generate_position_sizing_mode_offline_compare_report(
        window_end="2026-03-06",
        eval_horizon_trading_days=3,
        plan_root_a="reports/position_sizing_mode_compare/plans_a",
        plan_root_b="reports/position_sizing_mode_compare/plans_b",
        skip_plan_generation=True,
        print_json=False,
    )

    assert out.get("status") == "ok"
    assert (out.get("inputs") or {}).get("skip_plan_generation") is True
    cost = (out.get("inputs") or {}).get("plan_generation_cost") or {}
    assert cost.get("guard_status") == "skipped_plan_generation"
    assert cost.get("skip_plan_generation") is True
    assert ((out.get("metrics") or {}).get("delta") or {}).get("total_return") == 0.01


def test_position_sizing_mode_offline_compare_skip_plan_generation_rejects_overwrite(
    tmp_path,
    monkeypatch,
) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(svc, "get_calendar_service", lambda: object())
    monkeypatch.setattr(svc, "_build_trading_plan_generation_config_with_overrides", lambda **_kwargs: object())

    try:
        svc.generate_position_sizing_mode_offline_compare_report(
            window_end="2026-03-06",
            plan_root_a="reports/position_sizing_mode_compare/plans_a",
            plan_root_b="reports/position_sizing_mode_compare/plans_b",
            overwrite_plans=True,
            skip_plan_generation=True,
            print_json=False,
        )
    except RuntimeError as exc:
        assert "skip_plan_generation_conflicts_with_overwrite_plans" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected skip/overwrite conflict to fail fast")
