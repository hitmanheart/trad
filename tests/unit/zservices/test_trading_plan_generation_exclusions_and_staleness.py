"""
文件路径：tests/unit/zservices/test_trading_plan_generation_exclusions_and_staleness.py
文件名：test_trading_plan_generation_exclusions_and_staleness.py
主要功能/职责：回归保护：交易计划生成应正确处理"短历史剔除(excluded_symbols)"与"离线评估证据过期(staleness)"。
"""

from __future__ import annotations

import json
from pathlib import Path


def _write_json(p: Path, obj: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def testfilter_stock_selection_snapshot_excluding_symbols_preserves_score_alignment() -> None:
    """Contract: filtering selected_symbols must keep scores aligned by original index."""
    from zservices.trading import trading_plan_generation_service as m

    snapshot = {
        "selected_symbols": ["000001.SZ", "000002.SZ", "000003.SZ"],
        "stock_selection_by_trader": {
            "stable": {
                "selected_symbols": ["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ"],
                "scores": [0.11, 0.22, 0.33, 0.44],
            },
            "trend": {
                "selected_symbols": ["000002.SZ", "000005.SZ"],
                "scores": [0.52, 0.55],
            },
        },
    }

    filtered = m.filter_stock_selection_snapshot_excluding_symbols(
        snapshot,
        excluded_symbols={"000002.SZ", "000004.SZ"},
    )

    stock_selection_by_trader = filtered["stock_selection_by_trader"]
    assert isinstance(stock_selection_by_trader, dict)
    stable = stock_selection_by_trader["stable"]
    trend = stock_selection_by_trader["trend"]
    assert isinstance(stable, dict)
    assert isinstance(trend, dict)
    assert stable["selected_symbols"] == ["000001.SZ", "000003.SZ"]
    assert stable["scores"] == [0.11, 0.33]
    assert trend["selected_symbols"] == ["000005.SZ"]
    assert trend["scores"] == [0.55]
    assert filtered["selected_symbols"] == ["000001.SZ", "000003.SZ"]


def test_excluded_symbols_are_filtered_out_before_team_plan_generation(tmp_path, monkeypatch) -> None:
    """Contract: candidate_pool.excluded_symbols must not appear in generated orders."""
    from zservices.trading import trading_plan_generation_service as m

    # Avoid any dependence on market_env/index data; keep deterministic.
    monkeypatch.setattr(m, "try_get_market_env_evidence", lambda **_kwargs: {"status": "skipped"})

    # Patch per-trader signal builder to be deterministic and purely snapshot-driven.
    def _fake_trader_signals(snapshot, *, trader_type, **_kwargs):  # noqa: ANN001
        syms = m.extract_candidate_symbols_from_stock_selection_snapshot(  # noqa: SLF001
            snapshot,
            trader_type=str(trader_type),
        )
        out = {s: {"raw_strength": 1.0} for s in syms}
        return out, {"reason": "ok", "candidate_count": int(len(syms))}

    monkeypatch.setattr(m, "build_trader_signals_from_stock_selection_snapshot", _fake_trader_signals)

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]},
            "trend": {"selected_symbols": ["000002.SZ"], "scores": [1.0]},
        }
    }
    snapshot_path = tmp_path / "snapshot.json"
    _write_json(snapshot_path, snapshot)

    plan_inputs = {
        "default": {
            "candidate_pool": {
                "stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)},
                "excluded_symbols": ["000001.SZ"],
                "excluded_reason": "local_market_data_preflight.insufficient_history",
            }
        }
    }

    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
        enable_offline_eval_weights=False,
        candidate_ohlcv_lookback_days=30,
        enable_local_market_data_preflight=False,
    )
    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=None,
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    payload = json.loads(Path(m.plan_path_for(str(out_dir), None)).read_text(encoding="utf-8"))
    # Prefer asserting on signals (SSOT for replay); orders may be empty in unit tests
    # due to missing local pricing snapshots.
    signals = payload.get("signals") or []
    syms = [str(s.get("symbol") or "") for s in signals if isinstance(s, dict)]
    assert "000001.SZ" not in syms
    assert "000002.SZ" in syms


def test_stale_offline_eval_report_is_ignored_by_weight_loader(tmp_path, monkeypatch) -> None:
    """If offline_eval.window_end is too old vs as_of_date, weights must be ignored (facts-only)."""
    from zservices.trading import trading_plan_generation_service as m

    # Local trading calendar SSOT for staleness computation (PathManager().get_data_dir()).
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))
    from config.path_manager import PathManager

    pm = PathManager()
    data_dir = pm.get_data_dir()
    (data_dir / "trading_calendar.csv").write_text(
        "cal_date,is_open\n"
        "2026-01-01,1\n"
        "2026-01-02,1\n"
        "2026-01-05,1\n"
        "2026-01-06,1\n"
        "2026-01-07,1\n"
        "2026-01-08,1\n"
        "2026-01-09,1\n"
        "2026-01-12,1\n"
        "2026-01-13,1\n"
        "2026-01-14,1\n"
        "2026-01-15,1\n"
        "2026-01-16,1\n"
        "2026-01-19,1\n"
        "2026-01-20,1\n",
        encoding="utf-8",
    )

    # Deterministic per-trader signals (avoid OHLCV / UDM dependencies).
    def _fake_trader_signals(snapshot, *, trader_type, **_kwargs):  # noqa: ANN001
        syms = m.extract_candidate_symbols_from_stock_selection_snapshot(  # noqa: SLF001
            snapshot,
            trader_type=str(trader_type),
        )
        out = {s: {"raw_strength": 1.0} for s in syms}
        return out, {"reason": "ok", "candidate_count": int(len(syms))}

    monkeypatch.setattr(m, "build_trader_signals_from_stock_selection_snapshot", _fake_trader_signals)

    # Offline eval report: window_end is far behind -> should be treated as stale.
    offline_eval = {
        "run_id": "offline_eval_2026-01-01",
        "generated_at": "2026-01-01T00:00:00",
        "window_end": "2026-01-01",
        "results": {
            # Values won't be used due to staleness, but keep schema non-empty.
            "stable__60": {
                "candidate": {"metrics": {"success": True, "total_return": 0.1, "max_drawdown": -0.1}},
                "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05, "max_drawdown": -0.1}}},
            }
        },
    }
    offline_path = tmp_path / "offline_eval.json"
    _write_json(offline_path, offline_eval)

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]},
        }
    }
    snapshot_path = tmp_path / "snapshot.json"
    _write_json(snapshot_path, snapshot)

    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}
        }
    }

    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(offline_path),
        offline_eval_horizon=60,
        offline_eval_max_staleness_trading_days=10,
        candidate_ohlcv_lookback_days=30,
        enable_local_market_data_preflight=False,
    )
    m.generate_trading_plan_for_date(
        as_of_date="2026-01-20",
        trader_types=None,
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    payload = json.loads(Path(m.plan_path_for(str(out_dir), None)).read_text(encoding="utf-8"))
    aw = (payload.get("diagnostics") or {}).get("arbitration_weights") or {}
    assert aw.get("enabled") is True
    assert str(aw.get("reason") or "") == "offline_eval_stale"


def test_offline_eval_future_window_end_is_rejected_for_historical_as_of(tmp_path, monkeypatch) -> None:
    from config.path_manager import PathManager
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(m, "try_get_market_env_evidence", lambda **_kwargs: {"status": "skipped"})

    pm = PathManager()
    data_dir = pm.get_data_dir()
    (data_dir / "trading_calendar.csv").write_text(
        "cal_date,is_open\n"
        "2026-01-01,1\n"
        "2026-01-02,1\n"
        "2026-01-05,1\n"
        "2026-01-06,1\n"
        "2026-01-07,1\n"
        "2026-01-08,1\n"
        "2026-01-09,1\n"
        "2026-01-12,1\n"
        "2026-01-13,1\n"
        "2026-01-14,1\n"
        "2026-01-15,1\n"
        "2026-01-16,1\n"
        "2026-01-19,1\n"
        "2026-01-20,1\n",
        encoding="utf-8",
    )

    def _fake_trader_signals(snapshot, *, trader_type, **_kwargs):  # noqa: ANN001
        syms = m.extract_candidate_symbols_from_stock_selection_snapshot(  # noqa: SLF001
            snapshot,
            trader_type=str(trader_type),
        )
        out = {s: {"raw_strength": 1.0} for s in syms}
        return out, {"reason": "ok", "candidate_count": int(len(syms))}

    monkeypatch.setattr(m, "build_trader_signals_from_stock_selection_snapshot", _fake_trader_signals)

    offline_eval = {
        "run_id": "offline_eval_2026-02-01",
        "generated_at": "2026-02-01T00:00:00",
        "window_end": "2026-02-01",
        "results": {
            "stable__60": {
                "candidate": {"metrics": {"success": True, "total_return": 0.1, "max_drawdown": -0.1}},
                "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05, "max_drawdown": -0.1}}},
            }
        },
    }
    offline_path = tmp_path / "offline_eval_future.json"
    _write_json(offline_path, offline_eval)
    weights_last_path = tmp_path / "runtime_data" / "trading_plan_arbitration_weights_last.json"
    _write_json(
        weights_last_path,
        {
            "generated_at": "2026-02-01T00:00:00Z",
            "window_end": "2026-02-01",
            "mode": "offline_eval_applied",
            "weights": {"stable": 1.0},
        },
    )

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]},
        }
    }
    snapshot_path = tmp_path / "snapshot.json"
    _write_json(snapshot_path, snapshot)

    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}
        }
    }

    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(offline_path),
        arbitration_weights_last_path_override=str(weights_last_path),
        offline_eval_horizon=60,
        offline_eval_max_staleness_trading_days=10,
        candidate_ohlcv_lookback_days=30,
        enable_local_market_data_preflight=False,
    )
    m.generate_trading_plan_for_date(
        as_of_date="2026-01-20",
        trader_types=None,
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    payload = json.loads(Path(m.plan_path_for(str(out_dir), None)).read_text(encoding="utf-8"))
    aw = (payload.get("diagnostics") or {}).get("arbitration_weights") or {}
    assert aw.get("enabled") is True
    assert str(aw.get("reason") or "") == "offline_eval_future_window_end"
    assert str(aw.get("mode") or "") == "equal_weight_fallback"
    fallback = aw.get("fallback") or {}
    assert fallback.get("applied") is True
    assert fallback.get("type") == "equal_weight"
    assert "carry_forward" not in aw
