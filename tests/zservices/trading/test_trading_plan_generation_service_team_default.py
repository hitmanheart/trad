from __future__ import annotations

import json
from pathlib import Path

import pytest

from zservices.trading.trading_plan_generation_service import (
    TradingPlanGenerationConfig,
    generate_trading_plan_for_date,
)


def _write_stock_selection_snapshot(
    *,
    path: Path,
    by_trader: dict[str, tuple[list[str], list[float]]],
) -> None:
    snapshot = {"stock_selection_by_trader": {}}
    for trader_type, (symbols, scores) in by_trader.items():
        snapshot["stock_selection_by_trader"][trader_type] = {
            "selected_symbols": list(symbols),
            "scores": list(scores),
        }
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")


def test_default_team_plan_uses_fused_signals_and_is_long_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Patch local market data + trader prediction to keep this test deterministic and
    # independent from the real local data store.
    import pandas as pd
    import zservices.trading.trading_plan_generation_service as tpg
    import zinfra.persistence.unified_data_manager as udm

    class _DummyDM:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            n = 80
            close = pd.Series(range(1, n + 1), dtype="float64")
            return pd.DataFrame({"close": close, "volume": 1000.0})

    def _fake_predict(*, trader, trader_type: str, ohlcv):  # noqa: ANN001
        _ = (trader, trader_type, ohlcv)
        return {"action": "buy", "position": 1.0, "confidence": 0.8}

    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda: _DummyDM())
    monkeypatch.setattr(tpg, "_predict_trader_decision", _fake_predict)
    out_dir = tmp_path / "plans"
    snapshot_path = tmp_path / "stock_selection_snapshot.json"
    _write_stock_selection_snapshot(
        path=snapshot_path,
        by_trader={
            "stable": (["AAPL", "MSFT", "NVDA"], [0.9, 0.2, 0.1]),
            "trend": (["AAPL", "TSLA", "META"], [0.7, 0.8, 0.05]),
        },
    )

    plan_inputs = {
        "default": {
            "as_of_date": "2025-01-03",
            "trader_type": "default",
            "candidate_pool": {
                "stock_selection_snapshot_paths": {"runtime_history": str(snapshot_path)}
            },
        }
    }

    cfg = TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(tmp_path / "offline_eval_missing.json"),
        offline_eval_horizon=60,
        enable_local_market_data_preflight=False,
    )
    generate_trading_plan_for_date(
        as_of_date="2025-01-03",
        trader_types=None,
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    plan_path = out_dir / "trading_plan_default.json"
    assert plan_path.exists()
    full_plan = json.loads(plan_path.read_text(encoding="utf-8"))
    assert (full_plan.get("plan_metadata") or {}).get("trader_type") == "default"

    trade_gate = full_plan.get("trade_gate")
    assert isinstance(trade_gate, dict)
    assert trade_gate.get("gate_version_id") == "gate_v0"

    diag = full_plan.get("diagnostics") or {}
    assert (diag.get("arbitration_weights") or {}).get("reason") == "offline_eval_missing"

    signals = full_plan.get("signals") or []
    assert isinstance(signals, list)
    # Evidence fields should exist for the fused default plan.
    for row in signals:
        assert float(row.get("target_position") or 0.0) >= 0.0
        assert "source_traders" in row
        assert "team_score" in row
        assert "rank_reason" in row

    # Sanity: highest-score symbols should appear in fused signals.
    symbols = {str(r.get("symbol")) for r in signals}
    assert "AAPL" in symbols
    assert "TSLA" in symbols


def test_default_team_plan_uses_offline_eval_weights_when_present(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import pandas as pd
    import zservices.trading.trading_plan_generation_service as tpg
    import zinfra.persistence.unified_data_manager as udm

    class _DummyDM:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            n = 80
            close = pd.Series(range(1, n + 1), dtype="float64")
            return pd.DataFrame({"close": close, "volume": 1000.0})

    def _fake_predict(*, trader, trader_type: str, ohlcv):  # noqa: ANN001
        _ = (trader, trader_type, ohlcv)
        return {"action": "buy", "position": 1.0, "confidence": 0.8}

    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda: _DummyDM())
    monkeypatch.setattr(tpg, "_predict_trader_decision", _fake_predict)
    out_dir = tmp_path / "plans"
    snapshot_path = tmp_path / "stock_selection_snapshot.json"
    _write_stock_selection_snapshot(
        path=snapshot_path,
        by_trader={
            "stable": (["AAPL"], [1.0]),
            "trend": (["AAPL"], [1.0]),
        },
    )

    offline_eval_path = tmp_path / "offline_eval.json"
    offline_eval_path.write_text(
        json.dumps(
            {
                # Contract: offline_eval SSOT 必须包含 window_end，供计划生成做“证据新鲜度”判定。
                # 缺失 window_end 将触发保守策略（carry-forward last weights），导致本用例无法验证“权重更新”逻辑。
                "window_end": "2025-01-03",
                "results": {
                    "stable__60": {
                        "candidate": {
                            "metrics": {
                                "success": True,
                                "total_return": 0.20,
                                "max_drawdown": -0.10,
                            }
                        },
                        "baselines": {
                            "equal_weight": {
                                "metrics": {
                                    "success": True,
                                    "total_return": 0.05,
                                    "max_drawdown": -0.20,
                                }
                            }
                        },
                    },
                    "trend__60": {
                        "candidate": {
                            "metrics": {
                                "success": True,
                                "total_return": 0.05,
                                "max_drawdown": -0.10,
                            }
                        },
                        "baselines": {
                            "equal_weight": {
                                "metrics": {
                                    "success": True,
                                    "total_return": 0.05,
                                    "max_drawdown": -0.10,
                                }
                            }
                        },
                    },
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    plan_inputs = {
        "default": {
            "as_of_date": "2025-01-03",
            "trader_type": "default",
            "candidate_pool": {
                "stock_selection_snapshot_paths": {"runtime_history": str(snapshot_path)}
            },
        }
    }

    cfg = TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(offline_eval_path),
        offline_eval_horizon=60,
        enable_local_market_data_preflight=False,
        # 测试语义：验证“离线评估证据能驱动权重更新”，不验证“平滑/限幅”机制本身。
        # 由于权重会落盘到 runtime_data/trading_plan_arbitration_weights_last.json，
        # 其他用例可能留下历史权重，导致平滑/限幅让本用例无法体现新证据的方向。
        offline_eval_weight_ema_alpha=1.0,
        offline_eval_weight_max_delta_per_update=1.0,
    )
    generate_trading_plan_for_date(
        as_of_date="2025-01-03",
        trader_types=None,
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    plan_path = out_dir / "trading_plan_default.json"
    assert plan_path.exists()
    full_plan = json.loads(plan_path.read_text(encoding="utf-8"))

    diag = full_plan.get("diagnostics") or {}
    w = (diag.get("arbitration_weights") or {}).get("weights") or {}
    assert float(w.get("stable") or 0.0) > float(w.get("trend") or 0.0)

    signals = full_plan.get("signals") or []
    assert isinstance(signals, list) and signals
    row0 = signals[0]
    assert "trader_weights" in row0


def test_offline_eval_weights_penalize_missing_key_horizons(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression: missing 20/60 horizons must not be treated as neutral evidence."""
    import pandas as pd
    import zservices.trading.trading_plan_generation_service as tpg
    import zinfra.persistence.unified_data_manager as udm

    class _DummyDM:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,  # noqa: FBT001
        ) -> pd.DataFrame:
            _ = (symbol, start_date, end_date, with_indicators)
            n = 80
            close = pd.Series(range(1, n + 1), dtype="float64")
            return pd.DataFrame({"close": close, "volume": 1000.0})

    def _fake_predict(*, trader, trader_type: str, ohlcv):  # noqa: ANN001
        _ = (trader, trader_type, ohlcv)
        return {"action": "buy", "position": 1.0, "confidence": 0.8}

    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda: _DummyDM())
    monkeypatch.setattr(tpg, "_predict_trader_decision", _fake_predict)

    snapshot_path = tmp_path / "stock_selection_snapshot.json"
    _write_stock_selection_snapshot(
        path=snapshot_path,
        by_trader={
            "stable": (["AAPL"], [1.0]),
            "explorer": (["AAPL"], [1.0]),
        },
    )

    # stable has 60d evidence; explorer has only 5d evidence and fails at 20/60.
    offline_eval_path = tmp_path / "offline_eval.json"
    offline_eval_path.write_text(
        json.dumps(
            {
                # Contract: offline_eval SSOT 必须包含 window_end，供计划生成做“证据新鲜度”判定。
                "window_end": "2025-01-03",
                "results": {
                    "stable__60": {
                        "candidate": {"metrics": {"success": True, "total_return": 0.10, "max_drawdown": -0.10}},
                        "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.00, "max_drawdown": -0.10}}},
                        "universe_drop_ratio": 0.0,
                    },
                    "explorer__5": {
                        "candidate": {"metrics": {"success": True, "total_return": 0.02, "max_drawdown": -0.05}},
                        "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.01, "max_drawdown": -0.05}}},
                        "universe_drop_ratio": 0.0,
                    },
                    "explorer__20": {
                        "candidate": {"metrics": {"success": False, "reason": "market_data_missing_trading_days"}},
                        "baselines": {"equal_weight": {"metrics": {"success": False, "reason": "market_data_missing_trading_days"}}},
                        "universe_drop_ratio": 0.5,
                    },
                    "explorer__60": {
                        "candidate": {"metrics": {"success": False, "reason": "market_data_missing_trading_days"}},
                        "baselines": {"equal_weight": {"metrics": {"success": False, "reason": "market_data_missing_trading_days"}}},
                        "universe_drop_ratio": 0.5,
                    },
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    plan_inputs = {
        "default": {
            "as_of_date": "2025-01-03",
            "trader_type": "default",
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_history": str(snapshot_path)}},
        }
    }

    cfg = TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(offline_eval_path),
        offline_eval_horizon=60,
        enable_local_market_data_preflight=False,
        offline_eval_weight_ema_alpha=1.0,
        offline_eval_weight_max_delta_per_update=1.0,
    )
    out_dir = tmp_path / "plans"
    generate_trading_plan_for_date(
        as_of_date="2025-01-03",
        trader_types=None,
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    full_plan = json.loads((out_dir / "trading_plan_default.json").read_text(encoding="utf-8"))
    w = ((full_plan.get("diagnostics") or {}).get("arbitration_weights") or {}).get("weights") or {}
    assert float(w.get("stable") or 0.0) > float(w.get("explorer") or 0.0)


def test_per_trader_plan_no_signals_when_scores_non_positive(tmp_path: Path) -> None:
    out_dir = tmp_path / "plans"
    snapshot_path = tmp_path / "stock_selection_snapshot.json"
    _write_stock_selection_snapshot(
        path=snapshot_path,
        by_trader={"stable": (["AAPL", "MSFT"], [0.0, -1.0])},
    )

    plan_inputs = {
        "stable": {
            "as_of_date": "2025-01-03",
            "trader_type": "stable",
            "candidate_pool": {
                "stock_selection_snapshot_paths": {"runtime_history": str(snapshot_path)}
            },
        }
    }

    cfg = TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(tmp_path / "offline_eval_missing.json"),
        offline_eval_horizon=60,
    )
    generate_trading_plan_for_date(
        as_of_date="2025-01-03",
        trader_types=["stable"],
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    plan_path = out_dir / "trading_plan_stable.json"
    assert plan_path.exists()
    full_plan = json.loads(plan_path.read_text(encoding="utf-8"))
    tp = full_plan.get("trading_plan") or {}
    assert tp.get("status") == "no_signals"
    assert tp.get("orders") == []
    assert "no_positive_scores" in str(tp.get("reason") or "")
