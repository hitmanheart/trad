from __future__ import annotations

import json
from pathlib import Path

import pytest


def test_market_env_trader_weight_policy_report_basic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.market_env_trader_weight_calibration_service as svc

    # Patch MarketEnv lookup to be deterministic and independent of local index data.
    monkeypatch.setattr(svc, "_get_market_env_key_for_date", lambda as_of_date: ("trend_down", {"status": "success"}))

    hist_dir = tmp_path / "hist"
    hist_dir.mkdir(parents=True, exist_ok=True)
    p = hist_dir / "2026-01-16_deadbeef_trading_plan_offline_eval.json"
    payload = {
        "window_end": "2026-01-16",
        "results": {
            "stable__60": {
                "candidate": {"metrics": {"success": True, "total_return": 0.10, "max_drawdown": -0.10}},
                "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.00, "max_drawdown": -0.10}}},
                "universe_drop_ratio": 0.0,
            },
            "trend__60": {
                "candidate": {"metrics": {"success": True, "total_return": 0.01, "max_drawdown": -0.10}},
                "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.00, "max_drawdown": -0.10}}},
                "universe_drop_ratio": 0.0,
            },
        },
    }
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    out = svc.generate_market_env_trader_weight_policy_report(
        offline_eval_history_dir=str(hist_dir),
        trader_types=["stable", "trend"],
        horizons=[60],
        write=False,
    )
    assert out.get("status") == "ok"
    pol = (out.get("policy") or {}).get("by_environment") if isinstance(out.get("policy"), dict) else {}
    assert isinstance(pol, dict) and "trend_down" in pol
    env = pol["trend_down"]
    assert isinstance(env, dict)
    mult = env.get("multipliers")
    assert isinstance(mult, dict)
    assert float(mult.get("stable") or 0.0) > 1.0
    assert float(mult.get("trend") or 0.0) < 1.0


def test_market_env_trader_weight_policy_defaults_to_fair25d(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.market_env_trader_weight_calibration_service as svc

    monkeypatch.setattr(svc, "_get_market_env_key_for_date", lambda as_of_date: ("trend_up", {"status": "success"}))

    hist_dir = tmp_path / "hist"
    hist_dir.mkdir(parents=True, exist_ok=True)
    p = hist_dir / "2026-01-16_deadbeef_trading_plan_offline_eval.json"
    payload = {
        "window_end": "2026-01-16",
        "results": {
            "stable__25": {
                "candidate": {"metrics": {"success": True, "total_return": 0.10, "max_drawdown": -0.10}},
                "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.00}}},
                "universe_drop_ratio": 0.0,
            },
            "trend__60": {
                "candidate": {"metrics": {"success": True, "total_return": 0.30, "max_drawdown": -0.10}},
                "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.00}}},
                "universe_drop_ratio": 0.0,
            },
        },
    }
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    out = svc.generate_market_env_trader_weight_policy_report(
        offline_eval_history_dir=str(hist_dir),
        trader_types=["stable", "trend"],
        write=False,
    )

    assert ((out.get("inputs") or {}).get("horizons") if isinstance(out.get("inputs"), dict) else None) == [25]
    quality = out.get("quality") if isinstance(out.get("quality"), dict) else {}
    sample_count_by_trader = quality.get("sample_count_by_trader") if isinstance(quality, dict) else {}
    assert sample_count_by_trader == {"stable": 1, "trend": 0}
