"""
文件路径：tests/unit/zservices/test_exit_policy_offline_compare_service.py
文件名：test_exit_policy_offline_compare_service.py
文件职责：验证 ExitPolicy 离线对照服务的正式根护栏，避免研究计划误写正式目录。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pytest


def _require_json_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def test_exit_policy_offline_compare_requires_isolated_history_before_calendar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import exit_policy_offline_compare_service as svc

    monkeypatch.setattr(
        svc,
        "get_calendar_service",
        lambda: (_ for _ in ()).throw(AssertionError("must reject before calendar")),
    )

    with pytest.raises(ValueError, match="isolated_offline_eval_history_dir_required"):
        svc.generate_exit_policy_offline_compare_report(
            window_end="2026-03-06",
            offline_eval_history_dir="",
        )


def test_exit_policy_offline_compare_rejects_retired_global_history_before_calendar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import exit_policy_offline_compare_service as svc

    monkeypatch.setattr(
        svc,
        "get_calendar_service",
        lambda: (_ for _ in ()).throw(AssertionError("must reject before calendar")),
    )

    with pytest.raises(
        ValueError,
        match="offline_eval_history_dir_points_to_legacy_global_offline_eval_history",
    ):
        svc.generate_exit_policy_offline_compare_report(
            window_end="2026-03-06",
            offline_eval_history_dir="runtime_data/trading_plan_offline_eval_history",
        )


def test_exit_policy_offline_compare_rejects_formal_trading_plan_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import exit_policy_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        svc,
        "get_calendar_service",
        lambda: (_ for _ in ()).throw(AssertionError("must reject before calendar")),
    )

    out = svc.generate_exit_policy_offline_compare_report(
        window_end="2026-03-06",
        offline_eval_history_dir=str(tmp_path / "isolated_offline_eval_history"),
        plan_root_off="reports/trader_plans",
        plan_root_on="reports/exit_policy_compare/plans_on",
        print_json=False,
    )

    assert out.get("status") == "error"
    assert out.get("reason") == "exit_policy_compare_plan_root_points_to_formal_root"
    error = cast(dict[str, Any], out.get("error") or {})
    assert error.get("parameter") == "plan_root_off"
    assert error.get("protected_root") == "formal_trading_plan_root"
    assert not (tmp_path / "reports" / "trader_plans").exists()


def test_exit_policy_offline_compare_rejects_formal_accounting_root_child(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import exit_policy_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        svc,
        "get_calendar_service",
        lambda: (_ for _ in ()).throw(AssertionError("must reject before calendar")),
    )

    out = svc.generate_exit_policy_offline_compare_report(
        window_end="2026-03-06",
        offline_eval_history_dir=str(tmp_path / "isolated_offline_eval_history"),
        plan_root_off="reports/exit_policy_compare/plans_off",
        plan_root_on="runtime_data/accounting/exit_policy_compare",
        print_json=False,
    )

    assert out.get("status") == "error"
    assert out.get("reason") == "exit_policy_compare_plan_root_points_to_formal_root"
    error = cast(dict[str, Any], out.get("error") or {})
    assert error.get("parameter") == "plan_root_on"
    assert error.get("protected_root") == "formal_accounting_root"
    assert not (tmp_path / "runtime_data" / "accounting").exists()


def test_exit_policy_offline_compare_report_contains_usage_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import exit_policy_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)

    class _Calendar:
        def get_trading_days(self, start_date: str, end_date: str) -> Any:
            class _Result:
                trading_days = ["2026-03-04", "2026-03-05", "2026-03-06"]

            return _Result()

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "_ensure_calibration_asof_cached", lambda **_kwargs: None)
    monkeypatch.setattr(
        svc,
        "_load_or_build_off_eval_report",
        lambda **kwargs: {
            "results": {
                "default__3": {
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "total_return": 0.01 if "off" in str(kwargs.get("plan_root")) else 0.02,
                            "max_drawdown": -0.01,
                            "sharpe_ratio": 1.0,
                            "volatility": 0.2,
                            "trade_count": 2,
                        }
                    },
                    "plan_coverage_ratio": 1.0,
                    "window_start": "2026-03-04",
                    "window_end": "2026-03-06",
                    "plan_missing_days_count": 0,
                }
            }
        },
    )
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {
            "results": {
                "default__3": {
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "total_return": 0.02,
                            "max_drawdown": -0.01,
                            "sharpe_ratio": 1.0,
                            "volatility": 0.2,
                            "trade_count": 2,
                        }
                    },
                    "plan_coverage_ratio": 1.0,
                    "window_start": "2026-03-04",
                    "window_end": "2026-03-06",
                    "plan_missing_days_count": 0,
                }
            }
        },
    )
    monkeypatch.setattr(
        svc,
        "_summarize_exit_effects",
        lambda **_kwargs: {"exit_policy_applied_symbols_count": 1, "by_action": {"sell": 1}},
    )
    generated: list[dict[str, object]] = []
    monkeypatch.setattr(
        svc,
        "_generate_plans_for_days",
        lambda **kwargs: generated.append(dict(kwargs)),
    )

    out = svc.generate_exit_policy_offline_compare_report(
        window_end="2026-03-06",
        offline_eval_history_dir=str(tmp_path / "isolated_offline_eval_history"),
        eval_horizon_trading_days=3,
        snapshot_root="runtime_data/stock_selection_history",
        account_snapshot_root="runtime_data/research_accounts/current_200k",
        position_sizing_mode_requested="market_regime_position_overlay_v1",
        plan_root_off="reports/exit_policy_compare/plans_off",
        plan_root_on="reports/exit_policy_compare/plans_on",
        overwrite_plans=False,
        print_json=False,
    )

    assert out.get("status") == "ok"
    usage_contract = _require_json_dict(out.get("usage_contract"))
    assert usage_contract.get("result_usage_scope") == "historical_attribution_only"
    assert (
        usage_contract.get("current_promote_guidance")
        == "not_valid_for_current_promote_without_formal_current_pair"
    )
    assert len(generated) == 2
    assert all(
        item.get("account_snapshot_root") == "runtime_data/research_accounts/current_200k"
        for item in generated
    )
    assert all(
        item.get("position_sizing_mode_requested") == "market_regime_position_overlay_v1"
        for item in generated
    )
    inputs = _require_json_dict(out.get("inputs"))
    assert inputs.get("account_snapshot_root") == "runtime_data/research_accounts/current_200k"
    assert inputs.get("position_sizing_mode_requested") == "market_regime_position_overlay_v1"


def test_exit_policy_offline_compare_print_json_writes_stdout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from zservices.trading import exit_policy_offline_compare_service as svc

    class _Calendar:
        def get_trading_days(self, start_date: str, end_date: str) -> Any:
            class _Result:
                trading_days = ["2026-03-06"]

            return _Result()

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "_ensure_calibration_asof_cached", lambda **_kwargs: None)
    monkeypatch.setattr(
        svc,
        "_load_or_build_off_eval_report",
        lambda **kwargs: {
            "results": {
                "default__1": {
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "total_return": 0.01 if "plans_off" in str(kwargs.get("plan_root")) else 0.02,
                            "max_drawdown": -0.01,
                            "sharpe_ratio": 1.0,
                            "volatility": 0.2,
                            "trade_count": 2,
                        }
                    },
                    "plan_coverage_ratio": 1.0,
                    "window_start": "2026-03-06",
                    "window_end": "2026-03-06",
                    "plan_missing_days_count": 0,
                }
            }
        },
    )
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **_kwargs: {
            "results": {
                "default__1": {
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "total_return": 0.02,
                            "max_drawdown": -0.01,
                            "sharpe_ratio": 1.0,
                            "volatility": 0.2,
                            "trade_count": 2,
                        }
                    },
                    "plan_coverage_ratio": 1.0,
                    "window_start": "2026-03-06",
                    "window_end": "2026-03-06",
                    "plan_missing_days_count": 0,
                }
            }
        },
    )
    monkeypatch.setattr(
        svc,
        "_summarize_exit_effects",
        lambda **_kwargs: {"exit_policy_applied_symbols_count": 1, "by_action": {"sell": 1}},
    )

    svc.generate_exit_policy_offline_compare_report(
        window_end="2026-03-06",
        offline_eval_history_dir=str(tmp_path / "isolated_offline_eval_history"),
        eval_horizon_trading_days=1,
        snapshot_root="runtime_data/stock_selection_history",
        plan_root_off="reports/exit_policy_compare/plans_off",
        plan_root_on="reports/exit_policy_compare/plans_on",
        overwrite_plans=False,
        print_json=True,
    )

    out = capsys.readouterr().out
    assert '"status": "ok"' in out
    assert '"window_end": "2026-03-06"' in out
