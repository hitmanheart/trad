"""
文件路径：tests/unit/zservices/test_position_sizing_mode_offline_compare_service.py
文件名：test_position_sizing_mode_offline_compare_service.py
文件职责：验证 PositionSizing 模式离线对照服务的正式根护栏，避免研究计划误写正式目录。
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import pytest


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    result: dict[str, object] = {}
    for key, item in value.items():
        assert isinstance(key, str)
        result[key] = item
    return result


def _require_mapping_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_mapping(item) for item in value]


def _require_string(value: object) -> str:
    assert isinstance(value, str)
    return value


def _require_path(value: object) -> Path:
    assert isinstance(value, Path)
    return value


def test_position_sizing_mode_compare_single_window_summary_writes_stdout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    class _Calendar:
        def get_trading_days(self, start_date: str, end_date: str) -> object:
            class _Result:
                trading_days = ["2026-03-31"]

            return _Result()

    def _fake_offline_eval_report(
        *, cache_key: str, plan_root: str | Path, window_end: str, hz: int
    ) -> dict[str, object]:
        return {
            "results": {
                f"default__{int(hz)}": {
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "reason": "ok",
                            "total_return": 0.01 if str(plan_root).endswith("plans_a") else 0.02,
                            "max_drawdown": -0.01,
                            "trade_count": 3,
                        }
                    },
                    "plan_coverage_ratio": 1.0,
                    "universe_size": 2,
                    "window_start": "2026-03-31",
                    "window_end": str(window_end),
                    "plan_missing_days_count": 0,
                }
            }
        }

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "build_trading_plan_generation_config_with_overrides", lambda **_kwargs: object())
    monkeypatch.setattr(svc, "_load_or_build_offline_eval_report", _fake_offline_eval_report)

    out = svc.generate_position_sizing_mode_offline_compare_report(
        window_end="2026-03-31",
        eval_horizon_trading_days=1,
        plan_root_a="reports/position_sizing_mode_compare/plans_a",
        plan_root_b="reports/position_sizing_mode_compare/plans_b",
        mode_b="kelly_cap_only",
        skip_plan_generation=True,
        print_json=False,
    )

    assert out.get("status") == "ok"
    stdout = capsys.readouterr().out
    assert "position_sizing_mode_compare_done" in stdout
    assert "window_end=2026-03-31" in stdout


def test_position_sizing_mode_compare_print_json_writes_stdout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    class _Calendar:
        def get_trading_days(self, start_date: str, end_date: str) -> object:
            class _Result:
                trading_days = ["2026-03-31"]

            return _Result()

    def _fake_offline_eval_report(
        *, cache_key: str, plan_root: str | Path, window_end: str, hz: int
    ) -> dict[str, object]:
        return {
            "results": {
                f"default__{int(hz)}": {
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "reason": "ok",
                            "total_return": 0.01 if str(plan_root).endswith("plans_a") else 0.02,
                            "max_drawdown": -0.01,
                            "trade_count": 3,
                        }
                    },
                    "plan_coverage_ratio": 1.0,
                    "universe_size": 2,
                    "window_start": "2026-03-31",
                    "window_end": str(window_end),
                    "plan_missing_days_count": 0,
                }
            }
        }

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "build_trading_plan_generation_config_with_overrides", lambda **_kwargs: object())
    monkeypatch.setattr(svc, "_load_or_build_offline_eval_report", _fake_offline_eval_report)

    out = svc.generate_position_sizing_mode_offline_compare_report(
        window_end="2026-03-31",
        eval_horizon_trading_days=1,
        plan_root_a="reports/position_sizing_mode_compare/plans_a",
        plan_root_b="reports/position_sizing_mode_compare/plans_b",
        mode_b="kelly_cap_only",
        skip_plan_generation=True,
        print_json=True,
    )

    assert out.get("status") == "ok"
    stdout = capsys.readouterr().out
    assert '"status": "ok"' in stdout
    assert '"window_end": "2026-03-31"' in stdout


def test_position_sizing_mode_compare_quiets_noisy_io_debug_logs(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    logger = logging.getLogger("trad_data.sources.local.local_loader")
    old_level = logger.level
    try:
        monkeypatch.delenv("POSITION_SIZING_MODE_COMPARE_VERBOSE_IO_LOGS", raising=False)
        logger.setLevel(logging.DEBUG)

        svc.quiet_noisy_compare_loggers()

        assert logger.level == logging.WARNING
    finally:
        logger.setLevel(old_level)


def test_position_sizing_mode_compare_can_keep_verbose_io_logs(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    logger = logging.getLogger("trad_data.sources.local.local_loader")
    old_level = logger.level
    try:
        monkeypatch.setenv("POSITION_SIZING_MODE_COMPARE_VERBOSE_IO_LOGS", "1")
        logger.setLevel(logging.DEBUG)

        svc.quiet_noisy_compare_loggers()

        assert logger.level == logging.DEBUG
    finally:
        logger.setLevel(old_level)


def test_position_sizing_mode_compare_default_plan_inputs_merge_by_trader_snapshot(tmp_path: Path) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    snapshot_root.mkdir(parents=True)
    snap = snapshot_root / "2026-03-06_stock_selection_by_trader.json"
    svc.safe_write_json(
        snap,
        {
            "selected_symbols": [],
            "stock_selection_by_trader": {
                "stable": {"selected_symbols": ["000001.SZ", "000002.SZ"]},
                "trend": {"selected_symbols": ["000002.SZ", "600000.SH"]},
            },
        },
    )

    out = svc.build_compare_default_plan_inputs(snapshot_root=snapshot_root, day="2026-03-06")

    default = _require_mapping(out.get("default"))
    cp = _require_mapping(default.get("candidate_pool"))
    assert cp.get("count") == 3
    assert cp.get("preview") == ["000001.SZ", "000002.SZ", "600000.SH"]
    paths = _require_mapping(cp.get("stock_selection_snapshot_paths"))
    assert _require_string(paths.get("runtime_history")).endswith("2026-03-06_stock_selection_by_trader.json")


def test_position_sizing_mode_compare_fair_replay_reprices_b_from_a_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    monkeypatch.chdir(tmp_path)

    source_plan = {
        "plan_metadata": {"as_of_date": "2026-03-06"},
        "signals": [
            {
                "symbol": "000001.SZ",
                "target_position": 0.04,
                "policy_original_target_position": 0.08,
                "policy_entry_score": 0.9,
            }
        ],
        "trading_plan": {"orders": [{"symbol": "000001.SZ"}], "status": "ready"},
        "diagnostics": {
            "position_sizing_preview": {
                "status": "success",
                "annualized_volatility_by_symbol": {"000001.SZ": 0.2},
            },
            "position_sizing": {
                "per_symbol": {
                    "000001.SZ": {
                        "base_target_position": 0.08,
                        "final_target_position": 0.04,
                        "volatility_annualized": 0.2,
                    }
                }
            },
        },
    }
    source_path = tmp_path / "plans_a" / "2026-03-06" / "trading_plan_default.json"
    svc.safe_write_json(source_path, source_plan)

    def _fake_apply_position_sizing_to_signals(
        **kwargs: object,
    ) -> tuple[dict[str, dict[str, object]], dict[str, object]]:
        signals = _require_mapping(kwargs["signals"])
        source_signal = _require_mapping(signals["000001.SZ"])
        calibration_evidence = _require_mapping(kwargs["calibration_evidence"])
        calibration_diagnostics = _require_mapping(calibration_evidence["diagnostics"])
        assert source_signal["target_position"] == 0.08
        assert calibration_diagnostics["ready_for_governed_enforce"] is True
        row = dict(source_signal)
        row["target_position"] = 0.02
        return {"000001.SZ": row}, {
            "mode_requested": kwargs["mode_requested"],
            "mode_effective": kwargs["mode_requested"],
            "apply_mode_requested": kwargs["apply_mode_requested"],
            "apply_mode_effective": kwargs["apply_mode_requested"],
            "status": "success",
            "reason": "unit_test",
            "per_symbol": {"000001.SZ": {"base_target_position": 0.08, "final_target_position": 0.02}},
        }

    def _fake_build_executable_orders_from_signals(
        **kwargs: object,
    ) -> tuple[list[dict[str, object]], dict[str, object]]:
        signals = _require_mapping(kwargs["signals"])
        signal = _require_mapping(signals["000001.SZ"])
        assert signal["target_position"] == 0.02
        return (
            [{"symbol": "000001.SZ", "action": "buy", "value": 200.0}],
            {"status": "success", "reason": "", "order_count": 1},
        )

    monkeypatch.setattr(svc, "apply_position_sizing_to_signals", _fake_apply_position_sizing_to_signals)
    monkeypatch.setattr(svc, "build_executable_orders_from_signals", _fake_build_executable_orders_from_signals)

    target_path = tmp_path / "plans_b" / "2026-03-06" / "trading_plan_default.json"
    svc.write_fair_replay_position_sizing_plan(
        source_plan_path=source_path,
        target_plan_path=target_path,
        mode="bayes_kelly_sizing_overlay_v0",
        apply_mode="enforce",
        cfg=TradingPlanGenerationConfig(),
        overwrite=False,
        calibration_evidence={"diagnostics": {"ready_for_governed_enforce": True}},
    )

    out = svc.try_read_json(target_path)
    assert out is not None
    signals = _require_mapping_rows(out.get("signals"))
    assert signals[0]["symbol"] == "000001.SZ"
    assert signals[0]["target_position"] == 0.02
    diag = _require_mapping(out.get("diagnostics"))
    position_sizing = _require_mapping(diag.get("position_sizing"))
    assert position_sizing.get("mode_effective") == "bayes_kelly_sizing_overlay_v0"
    fair = _require_mapping(diag.get("position_sizing_compare_fair_replay"))
    assert fair.get("claim_boundary") == "same_trader_signals_position_sizing_and_orders_recomputed_v2"
    assert fair.get("orders_rebuilt") is True
    assert fair.get("order_count") == 1
    executable_orders = _require_mapping(diag.get("executable_orders"))
    assert executable_orders.get("order_count") == 1
    trading_plan = _require_mapping(out.get("trading_plan"))
    assert trading_plan.get("orders") == [{"symbol": "000001.SZ", "action": "buy", "value": 200.0}]
    assert trading_plan.get("status") == "position_sizing_compare_replayed_orders"


def test_position_sizing_mode_compare_baseline_signals_adapt_archive_learning_intent() -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    out = svc.baseline_signals_for_position_sizing(
        {
            "signals": [
                {
                    "symbol": "000001.SZ",
                    "target_position": 0.05,
                    "policy_original_target_position": 0.40,
                }
            ],
            "diagnostics": {
                "position_sizing": {
                    "per_symbol": {
                        "000001.SZ": {
                            "base_target_position": 0.40,
                            "final_target_position": 0.15,
                        }
                    }
                }
            },
        }
    )

    row = out["000001.SZ"]
    assert row["target_position"] == 0.40
    assert row["local_intended_target_position_before_position_sizing"] == 0.40
    assert row["local_intended_target_position_semantic"] == "position_sizing_compare_archive_replay_local_intent"
    assert row["local_intended_target_position_role"] == "local_intent_for_position_sizing_rebalance_scheduler_h3"
    assert row["local_intended_target_position_source"] == "position_sizing_mode_offline_compare_fair_replay_adapter"


def test_research_local_intent_cap_only_reduces_formal_target_when_local_intent_is_valid() -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    out, diag = svc._apply_research_local_intent_cap(
        {
            "AAA": {
                "target_position": 0.30,
                "local_intended_target_position_before_position_sizing": 0.16,
            },
            "BBB": {
                "target_position": 0.10,
                "local_intended_target_position_before_position_sizing": 0.20,
            },
            "CCC": {"target_position": 0.30},
        }
    )

    assert out["AAA"]["target_position"] == 0.16
    assert out["AAA"]["research_local_intent_cap_applied"] is True
    assert out["BBB"]["target_position"] == 0.10
    assert out["CCC"]["target_position"] == 0.30
    assert diag["capped_symbols"] == ["AAA"]
    assert diag["missing_or_invalid_local_intent_symbols"] == ["CCC"]


def test_research_local_intent_cap_replays_source_formal_then_caps_before_orders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    source_path = tmp_path / "plans_a" / "2026-03-06" / "trading_plan_default.json"
    svc.safe_write_json(
        source_path,
        {
            "plan_metadata": {"as_of_date": "2026-03-06"},
            "signals": [
                {
                    "symbol": "000001.SZ",
                    "target_position": 0.30,
                    "local_intended_target_position_before_position_sizing": 0.16,
                }
            ],
            "diagnostics": {"position_sizing": {"per_symbol": {"000001.SZ": {"base_target_position": 0.30}}}},
        },
    )

    def _fake_apply(**kwargs: object) -> tuple[dict[str, dict[str, object]], dict[str, object]]:
        assert kwargs["mode_requested"] == "off"
        signals = _require_mapping(kwargs["signals"])
        return {"000001.SZ": dict(_require_mapping(signals["000001.SZ"]))}, {"status": "disabled", "per_symbol": {}}

    def _fake_orders(**kwargs: object) -> tuple[list[dict[str, object]], dict[str, object]]:
        signals = _require_mapping(kwargs["signals"])
        assert _require_mapping(signals["000001.SZ"])["target_position"] == 0.16
        return [], {"status": "success", "order_count": 0}

    monkeypatch.setattr(svc, "apply_position_sizing_to_signals", _fake_apply)
    monkeypatch.setattr(svc, "build_executable_orders_from_signals", _fake_orders)
    target_path = tmp_path / "plans_b" / "2026-03-06" / "trading_plan_default.json"

    svc.write_fair_replay_position_sizing_plan(
        source_plan_path=source_path,
        target_plan_path=target_path,
        mode=svc.RESEARCH_LOCAL_INTENT_CAP_MODE,
        apply_mode="enforce",
        cfg=TradingPlanGenerationConfig(),
        overwrite=False,
    )

    out = svc.try_read_json(target_path)
    assert out is not None
    diag = _require_mapping(out.get("diagnostics"))
    sizing = _require_mapping(diag.get("position_sizing"))
    assert sizing["mode_effective"] == svc.RESEARCH_LOCAL_INTENT_CAP_MODE
    cap = _require_mapping(sizing.get("research_local_intent_cap"))
    assert cap["capped_symbols"] == ["000001.SZ"]


def test_position_sizing_compare_builds_paper_evidence_bridge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    p = tmp_path / "research" / "score_return_calibration.json"
    p.parent.mkdir(parents=True)
    p.write_text(
        """
{
  "diagnostics": {
    "ready_for_governed_enforce": false,
    "ready_for_paper_enforce": true,
    "reason": "too_few_total_samples",
    "paper_ready_horizons": [5],
    "paper_samples_by_horizon": {"5": 98, "20": 57, "60": 0}
  }
}
""".strip(),
        encoding="utf-8",
    )

    out = svc.calibration_evidence_for_offline_compare(p)

    diag = _require_mapping((out or {}).get("diagnostics"))
    assert diag.get("ready_for_governed_enforce") is True
    assert diag.get("ready_horizons") == [5]
    assert diag.get("samples_by_horizon") == {"5": 98, "20": 57, "60": 0}
    bridge = _require_mapping(diag.get("offline_compare_paper_evidence_bridge"))
    assert bridge.get("claim_boundary") == "offline_compare_only_not_governed_enforce"


def test_position_sizing_compare_builds_paper_posterior_bridge(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    p = tmp_path / "research" / "position_sizing_posterior.json"
    p.parent.mkdir(parents=True)
    p.write_text(
        json.dumps(
            {
                "diagnostics": {
                    "ready_for_governed_enforce": False,
                    "ready_for_paper_enforce": True,
                },
                "governed": {"diagnostics": {"ready": False}},
                "paper": {
                    "window_end_latest": "2026-03-06",
                    "posteriors": {"default": {"5": {"edge": {"n": 12}}}},
                    "diagnostics": {"ready": True},
                },
            }
        ),
        encoding="utf-8",
    )

    out = svc.posterior_evidence_for_offline_compare(p)
    assert _require_mapping((out or {}).get("governed"))["window_end_latest"] == "2026-03-06"
    diag = _require_mapping((out or {}).get("diagnostics"))
    assert _require_mapping(diag.get("offline_compare_paper_evidence_bridge"))["source"] == "paper"
    assert diag["ready_for_governed_enforce"] is True


def test_position_sizing_compare_preflight_marks_missing_bayes_evidence_unavailable() -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    pre = svc._preflight_evidence(calibration_path=None, posterior_path=None)
    assert _require_mapping(pre["calibration"])["ready_for_offline_compare"] is False
    assert _require_mapping(pre["posterior"])["ready_for_offline_compare"] is False


def test_position_sizing_compare_bayes_fails_closed_without_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)

    class _Calendar:
        def get_trading_days(self, start_date: str, end_date: str) -> object:
            class _Result:
                trading_days = ["2026-03-06"]

            return _Result()

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    with pytest.raises(RuntimeError, match="calibration_not_ready"):
        svc.generate_position_sizing_mode_offline_compare_report(
            window_end="2026-03-06",
            mode_b="bayes_kelly",
            skip_plan_generation=True,
            require_evidence=False,
            print_json=False,
        )


def test_position_sizing_compare_does_not_read_retired_global_calibration(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    legacy = tmp_path / "runtime_data" / "score_return_calibration_last.json"
    legacy.parent.mkdir(parents=True)
    legacy.write_text('{"diagnostics":{"ready_for_paper_enforce":true}}', encoding="utf-8")

    assert svc.calibration_evidence_for_offline_compare(None) is None
    preflight = svc._preflight_evidence(calibration_path=None, posterior_path=None)
    assert _require_mapping(preflight["calibration"])["path"] is None
    assert _require_mapping(preflight["calibration"])["exists"] is False


def test_position_sizing_mode_compare_builds_account_config_from_isolated_snapshot_root(tmp_path: Path) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    root = tmp_path / "sandbox" / "accounting" / "account_snapshot_history"
    root.mkdir(parents=True)
    svc.safe_write_json(
        root / "2025-02-27_account_snapshot.json",
        {
            "as_of_date": "2025-02-27",
            "timezone": "Asia/Shanghai",
            "status": "ok",
            "cash": 12345.0,
            "positions": {"000001.SZ": {"shares": 100}},
            "current_portfolio_value": 23456.0,
            "peak_portfolio_value": 25000.0,
            "day_start_portfolio_value": 23000.0,
            "intraday_peak_portfolio_value": 23600.0,
            "seats": {"stable": {"cash": 12345.0, "positions": {}}},
        },
    )

    out = svc.try_build_compare_account_config(
        day="2025-02-27",
        account_snapshot_root=root.parent,
    )

    assert out.get("as_of_date") == "2025-02-27"
    assert out.get("total_value") == 23456.0
    assert out.get("available_cash") == 12345.0
    assert out.get("positions") == {"000001.SZ": {"shares": 100}}
    assert str(out.get("source") or "").startswith("isolated_account_snapshot_root(")
    assert out.get("research_only") is True
    assert _require_mapping(out["research_account_identity"])["lane_id"] == "compare"
    seats = _require_mapping(out.get("seats"))
    assert set(seats) == {"stable"}


def test_position_sizing_mode_compare_rejects_empty_isolated_account_snapshot(tmp_path: Path) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    root = tmp_path / "sandbox" / "accounting" / "account_snapshot_history"
    root.mkdir(parents=True)
    svc.safe_write_json(
        root / "2025-02-27_account_snapshot.json",
        {
            "as_of_date": "2025-02-27",
            "timezone": "Asia/Shanghai",
            "status": "ok",
            "cash": 0.0,
            "positions": {},
            "current_portfolio_value": 0.0,
        },
    )

    out = svc.try_build_compare_account_config(
        day="2025-02-27",
        account_snapshot_root=root.parent,
    )

    assert out == {}


def test_position_sizing_mode_compare_fingerprint_marks_fair_replay_contract() -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    args = argparse.Namespace(
        eval_horizon_trading_days=20,
        snapshot_root="runtime_data/stock_selection_history",
        account_snapshot_root="runtime_data/held_action_replay_sandboxes/demo/accounting",
        plan_root_a="reports/position_sizing_mode_compare/plans_a",
        plan_root_b="reports/position_sizing_mode_compare/plans_b",
        mode_a="bayes_kelly",
        mode_b="bayes_kelly_sizing_overlay_v0",
        apply_mode="enforce",
        max_trade_fraction_per_day=0.5,
        require_evidence=False,
        skip_plan_generation=False,
    )

    _sha, fp = svc.inputs_fingerprint_sha1_12(args=args)

    assert fp["compare_fairness_contract"] == "same_trader_signals_position_sizing_and_orders_recomputed_v2"
    assert fp["fair_replay_b_from_a"] is True
    assert fp["account_snapshot_root"] == "runtime_data/held_action_replay_sandboxes/demo/accounting"


def test_position_sizing_mode_offline_compare_rejects_formal_trading_plan_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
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
        plan_root_a="reports/trader_plans",
        plan_root_b="reports/position_sizing_mode_compare/plans_b",
        print_json=False,
    )

    assert out.get("status") == "error"
    assert out.get("reason") == "position_sizing_mode_compare_plan_root_points_to_formal_root"
    error = _require_mapping(out.get("error"))
    assert error.get("parameter") == "plan_root_a"
    assert error.get("protected_root") == "formal_trading_plan_root"
    assert not (tmp_path / "reports" / "trader_plans").exists()


def test_position_sizing_mode_offline_compare_rejects_formal_accounting_root_child(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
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
    error = _require_mapping(out.get("error"))
    assert error.get("parameter") == "plan_root_b"
    assert error.get("protected_root") == "formal_accounting_root"
    assert not (tmp_path / "runtime_data" / "accounting").exists()


def test_position_sizing_mode_offline_compare_blocks_large_overwrite_rebuild(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)

    class _Calendar:
        def get_trading_days(self, start_date: str, end_date: str) -> object:
            class _Result:
                trading_days = ["2026-03-04", "2026-03-05", "2026-03-06"]

            return _Result()

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "build_trading_plan_generation_config_with_overrides", lambda **_kwargs: object())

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
            mode_b="kelly_cap_only",
            overwrite_plans=True,
            max_plan_build_count=1,
            print_json=False,
        )
    except RuntimeError as exc:
        assert "position_sizing_mode_compare_plan_rebuild_too_heavy" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected heavy rebuild guard to fail fast")


def test_position_sizing_mode_offline_compare_skip_plan_generation_reuses_existing_plans(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)

    class _Calendar:
        def get_trading_days(self, start_date: str, end_date: str) -> object:
            class _Result:
                trading_days = ["2026-03-04", "2026-03-05", "2026-03-06"]

            return _Result()

    def _fake_offline_eval_report(
        *, cache_key: str, plan_root: str | Path, window_end: str, hz: int
    ) -> dict[str, object]:
        return {
            "results": {
                f"default__{int(hz)}": {
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "reason": "ok",
                            "total_return": 0.01 if str(plan_root).endswith("plans_a") else 0.02,
                            "max_drawdown": -0.01,
                            "trade_count": 3,
                        }
                    },
                    "plan_coverage_ratio": 1.0,
                    "universe_size": 2,
                    "window_start": "2026-03-04",
                    "window_end": str(window_end),
                    "plan_missing_days_count": 0,
                }
            }
        }

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "build_trading_plan_generation_config_with_overrides", lambda **_kwargs: object())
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
        mode_b="kelly_cap_only",
        skip_plan_generation=True,
        print_json=False,
    )

    assert out.get("status") == "ok"
    inputs = _require_mapping(out.get("inputs"))
    assert inputs.get("skip_plan_generation") is True
    cost = _require_mapping(inputs.get("plan_generation_cost"))
    assert cost.get("guard_status") == "skipped_plan_generation"
    assert cost.get("skip_plan_generation") is True
    metrics = _require_mapping(out.get("metrics"))
    delta = _require_mapping(metrics.get("delta"))
    metric_a = _require_mapping(metrics.get("a"))
    usage_contract = _require_mapping(out.get("usage_contract"))
    assert delta.get("total_return") == 0.01
    assert metric_a.get("reason") == "ok"
    assert metric_a.get("universe_size") == 2
    assert usage_contract.get("result_usage_scope") == "historical_attribution_only"
    assert usage_contract.get("current_promote_guidance") == "not_valid_for_current_promote_without_formal_current_pair"


def test_position_sizing_mode_batch_prebuild_fair_replay_uses_compare_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    monkeypatch.chdir(tmp_path)

    class _Calendar:
        def get_trading_days(self, start_date: str, end_date: str) -> object:
            class _Result:
                trading_days = ["2026-03-04", "2026-03-05", "2026-03-06"]

            return _Result()

    def _fake_generate_plan(**kwargs: object) -> None:
        output_dir = _require_string(kwargs["output_dir"])
        as_of_date = _require_string(kwargs["as_of_date"])
        out = tmp_path / output_dir / "trading_plan_final.json"
        svc.safe_write_json(out, {"plan_metadata": {"as_of_date": as_of_date}, "signals": []})

    def _fake_fair_replay(**kwargs: object) -> None:
        assert kwargs["calibration_evidence"] == {"diagnostics": {"ready_for_governed_enforce": True}}
        target_plan_path = _require_path(kwargs["target_plan_path"])
        svc.safe_write_json(target_plan_path, {"diagnostics": {"position_sizing_compare_fair_replay": {}}})

    def _fake_offline_eval_report(
        *, cache_key: str, plan_root: str | Path, window_end: str, hz: int
    ) -> dict[str, object]:
        return {
            "results": {
                f"default__{int(hz)}": {
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "reason": "ok",
                            "total_return": 0.01 if str(plan_root).endswith("plans_a") else 0.02,
                            "max_drawdown": -0.01,
                            "trade_count": 3,
                        }
                    },
                    "plan_coverage_ratio": 1.0,
                    "universe_size": 2,
                    "window_start": "2026-03-04",
                    "window_end": str(window_end),
                    "plan_missing_days_count": 0,
                }
            }
        }

    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    snapshot_root.mkdir(parents=True)
    for day in ["2026-03-04", "2026-03-05", "2026-03-06"]:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        svc,
        "build_trading_plan_generation_config_with_overrides",
        lambda **_kwargs: TradingPlanGenerationConfig(),
    )
    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)
    monkeypatch.setattr(svc, "write_fair_replay_position_sizing_plan", _fake_fair_replay)
    monkeypatch.setattr(svc, "_load_or_build_offline_eval_report", _fake_offline_eval_report)
    monkeypatch.setattr(
        svc,
        "calibration_evidence_for_offline_compare",
        lambda _path=None: {"diagnostics": {"ready_for_governed_enforce": True}},
    )
    monkeypatch.setattr(
        svc,
        "_preflight_evidence",
        lambda **_kwargs: {
            "calibration": {"ready_for_offline_compare": True, "status": "success", "reason": "ok"},
            "posterior": {"ready_for_offline_compare": True, "status": "success", "reason": "ok"},
        },
    )

    out = svc.generate_position_sizing_mode_offline_compare_report(
        window_ends="2026-03-06,2026-03-05",
        eval_horizon_trading_days=2,
        snapshot_root=str(snapshot_root),
        plan_root_a="reports/position_sizing_mode_compare/plans_a",
        plan_root_b="reports/position_sizing_mode_compare/plans_b",
        print_json=False,
    )

    assert out.get("status") == "ok"
    items = _require_mapping_rows(out.get("items"))
    assert len(items) == 2
    assert items[0].get("reason_a") == "ok"
    assert items[0].get("universe_size_a") == 2
    assert (tmp_path / "reports" / "position_sizing_mode_compare" / "plans_b" / "2026-03-06" / "trading_plan_final.json").exists()


def test_position_sizing_mode_offline_compare_skip_plan_generation_rejects_overwrite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import position_sizing_mode_offline_compare_service as svc

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(svc, "get_calendar_service", lambda: object())
    monkeypatch.setattr(svc, "build_trading_plan_generation_config_with_overrides", lambda **_kwargs: object())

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
