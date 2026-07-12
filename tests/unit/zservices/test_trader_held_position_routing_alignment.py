"""
文件路径：tests/unit/zservices/test_trader_held_position_routing_alignment.py
文件名：test_trader_held_position_routing_alignment.py
文件职责：保护 stable / trend / opportunistic / explorer 4 个 trader，在 trader snapshot 主链里继续统一保留 shared reduce 语义与核心归属字段；各自的专项买入、held_add、exit 细节仍由对应专项测试补充保护。
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _float_or_zero(value: object) -> float:
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        return float(value)
    return 0.0


def _int_or_zero(value: object) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (str, int, float)):
        return int(value)
    return 0


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _make_rows(close_values: list[float], *, open_offset: float = 0.01, high_offset: float = 0.03, low_offset: float = 0.03) -> pd.DataFrame:
    rows = []
    for idx, price in enumerate(close_values):
        rows.append(
            {
                "trade_date": f"2026-01-{idx + 1:02d}",
                "symbol": "000001.SZ",
                "open": price + open_offset,
                "high": price + high_offset,
                "low": price - low_offset,
                "close": price,
                "volume": 1_000_000 + idx * 500,
            }
        )
    return pd.DataFrame(rows)


def _patch_rl_serving_row(
    monkeypatch: pytest.MonkeyPatch,
    *,
    symbol: str = "000001.SZ",
    action_hint: str,
    target_position: float,
    current_position: float,
    seat_action_mode: str,
    has_position: bool = True,
    training_run_id: str = "rl_test_held_position",
    training_manifest_path: str = "runtime_data/training_runs/rl_test_held_position/manifest.json",
) -> None:
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_trader_rl_serving as rl_mod,
    )

    def _predict(**kwargs: Any) -> dict[str, Any]:
        return {
            "status": "ready",
            "rows": [
                {
                    "symbol": symbol,
                    "action_hint": action_hint,
                    "target_position": float(target_position),
                    "target_position_ratio_raw": float(target_position),
                    "target_bucket_id": 1,
                    "current_position": float(current_position),
                    "delta_target_position": float(target_position - current_position),
                    "raw_strength": 0.7,
                    "confidence": 0.8,
                    "effective_selection_score": 0.9,
                    "selection_score_raw": 0.5,
                    "seat_action_mode": seat_action_mode,
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 8000.0,
                    "deployable_cash": 8000.0,
                    "sellable_shares": 100.0 if has_position else 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 10.0,
                    "has_position": bool(has_position),
                    "local_urgency_before_rebalance_scheduler": 0.8,
                    "local_urgency_source": "rl_target_gap_v1",
                    "reasoning": f"rl_incumbent_target(slot=0,delta={float(target_position - current_position):.4f})",
                    "training_run_id": training_run_id,
                    "training_manifest_path": training_manifest_path,
                }
            ],
            "diagnostics": {
                "status": "ready",
                "decision_source": "trader_rl_incumbent_serving",
                "training_run_id": training_run_id,
                "manifest_path": training_manifest_path,
                "rl_manifest_path": training_manifest_path,
                "artifact_id": "artifact-test-held-position",
                "rl_artifact_id": "artifact-test-held-position",
            },
        }

    monkeypatch.setattr(rl_mod, "predict_trader_rl_target_rows", _predict)


def _stable_case() -> tuple[pd.DataFrame, dict, str, list[str], list[float]]:
    return (
        _make_rows([10.0 + idx * 0.05 for idx in range(30)] + [11.50, 11.52, 11.50, 11.45, 11.40, 11.36, 11.33, 11.30, 11.26, 11.22]),
        {
            "seat_ledger": {
                "seat_key": "stable",
                "position": {
                    "owner_trader": "stable",
                    "shares_total": 200.0,
                    "sellable_shares": 200.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 10.8,
                },
            },
            "team_seat_budget": {
                "seat_key": "stable",
                "seat_snapshot": {
                    "status": "active",
                    "approved_buying_power": 0.0,
                    "deployable_cash": 0.0,
                    "reserved_cash": 0.0,
                    "committed_capital": 10_000.0,
                },
            },
        },
        "stable",
        ["000001.SZ"],
        [1.0],
    )


def _trend_case() -> tuple[pd.DataFrame, dict, str, list[str], list[float]]:
    return (
        _make_rows([10.0 + idx * 0.04 for idx in range(34)] + [11.30, 11.24, 11.18, 11.12, 11.06, 11.00]),
        {
            "seat_ledger": {
                "seat_key": "trend",
                "position": {
                    "owner_trader": "trend",
                    "shares_total": 600.0,
                    "sellable_shares": 600.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 10.2,
                },
            },
            "team_seat_budget": {
                "seat_key": "trend",
                "seat_snapshot": {
                    "status": "active",
                    "approved_buying_power": 8_000.0,
                    "deployable_cash": 20_000.0,
                    "reserved_cash": 10_000.0,
                    "committed_capital": 70_000.0,
                },
            },
        },
        "trend",
        [],
        [],
    )


def _opportunistic_case() -> tuple[pd.DataFrame, dict, str, list[str], list[float]]:
    return (
        _make_rows([10.0 + idx * 0.05 for idx in range(35)] + [11.78, 11.70, 11.62, 11.55, 11.49]),
        {
            "seat_ledger": {
                "seat_key": "opportunistic",
                "position": {
                    "owner_trader": "opportunistic",
                    "shares_total": 600.0,
                    "sellable_shares": 600.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 10.2,
                },
            },
            "team_seat_budget": {
                "seat_key": "opportunistic",
                "seat_snapshot": {
                    "status": "active",
                    "approved_buying_power": 8_000.0,
                    "deployable_cash": 20_000.0,
                    "reserved_cash": 10_000.0,
                    "committed_capital": 70_000.0,
                },
            },
        },
        "opportunistic",
        [],
        [],
    )


def _explorer_case() -> tuple[pd.DataFrame, dict, str, list[str], list[float]]:
    return (
        _make_rows([10.0 + idx * 0.05 for idx in range(34)] + [11.74, 11.72, 11.70, 11.69, 11.68, 11.69]),
        {
            "seat_ledger": {
                "seat_key": "explorer",
                "position": {
                    "owner_trader": "explorer",
                    "shares_total": 600.0,
                    "sellable_shares": 600.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 10.2,
                },
            },
            "team_seat_budget": {
                "seat_key": "explorer",
                "seat_snapshot": {
                    "status": "active",
                    "approved_buying_power": 0.0,
                    "deployable_cash": 0.0,
                    "reserved_cash": 0.0,
                    "committed_capital": 100_000.0,
                },
            },
        },
        "explorer",
        [],
        [],
    )


CASE_BUILDERS = [_stable_case, _trend_case, _opportunistic_case, _explorer_case]


@pytest.mark.parametrize("case_builder", CASE_BUILDERS, ids=["stable", "trend", "opportunistic", "explorer"])
def test_trader_snapshot_preserves_shared_reduce_contract(monkeypatch, tmp_path: Path, case_builder: Callable[[], tuple[pd.DataFrame, dict, str, list[str], list[float]]]) -> None:
    import zservices.trading.trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    class _DM:
        pass

    df, cfg_payload, trader_type, selected_symbols, scores = case_builder()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(m, "try_load_local_ohlcv", lambda **kwargs: df)
    _patch_rl_serving_row(
        monkeypatch,
        action_hint="reduce",
        target_position=0.05,
        current_position=0.15,
        seat_action_mode="held_reduce",
    )

    seat_key = str(cfg_payload["seat_ledger"]["seat_key"])
    seat_ledger_path = tmp_path / "runtime_data" / "seat_ledger_last.json"
    _write_json(
        seat_ledger_path,
        {
            "seats": {
                seat_key: {
                    "positions": {
                        "000001.SZ": dict(cfg_payload["seat_ledger"]["position"]),
                    }
                }
            }
        },
    )

    sigs, diag = m.build_trader_signals_from_stock_selection_snapshot(
        {"stock_selection_by_trader": {trader_type: {"selected_symbols": list(selected_symbols), "scores": list(scores)}}},
        trader_type=trader_type,
        as_of_date="2026-01-23",
        cfg=TradingPlanGenerationConfig(),
        data_manager=_DM(),
        history_cache={},
        account_config={
            "seat_ledger": {"path": str(seat_ledger_path)},
            "team_seat_budget": {
                "snapshot": {
                    "seats": {
                        seat_key: dict(cfg_payload["team_seat_budget"]["seat_snapshot"]),
                    }
                }
            },
        },
    )

    row = sigs["000001.SZ"]
    assert 0.0 < _float_or_zero(row.get("target_position"))
    assert row.get("local_intended_target_position_before_position_sizing") is not None
    assert "trader_intended_target_position" not in row
    assert str(row.get("signal_action") or "") == "reduce"
    assert str(row.get("owner_trader") or "") == trader_type
    assert str(row.get("seat_id") or "") == trader_type
    assert bool(row.get("has_position")) is True
    assert str(row.get("rank_reason") or "") == "rl_incumbent_target_position"
    assert str(diag.get("reason") or "") == "ok"
    lfs = _mapping_or_empty(diag.get("learned_fields_summary"))
    assert _int_or_zero(lfs.get("learning_fields_emitted_symbol_count")) == 0
    assert _int_or_zero(lfs.get("local_intended_target_position_before_position_sizing_count")) == 0


def _write_ready_learning_fields_manifest(tmp_path: Path, *, run_id: str, symbol: str) -> Path:
    run_dir = tmp_path / "runtime_data" / "training_runs" / run_id
    shadow_path = run_dir / "learning_fields_shadow.json"
    manifest_path = run_dir / "manifest.json"
    _write_json(
        shadow_path,
        {
            "mode": "shadow",
            "trader_type": "stable",
            "symbols": {
                symbol: {
                    "action_name": "hold",
                    "observation_builder_id": "d1_builder",
                    "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                    "feature_set_id": "feature_set_v9",
                }
            },
        },
    )
    _write_json(
        manifest_path,
        {
            "run_id": run_id,
            "status": "completed",
            "metadata": {
                "learned_fields_artifact_path": str(shadow_path.as_posix()),
                "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                "feature_set_id": "feature_set_v9",
            },
            "metrics": {
                "eval": {"episodes": 20, "episode_metrics": [{"episode": 1}]},
                "quality_gate": {"passed": True, "reasons": []},
                "evidence_gate": {"passed": True, "reasons": []},
            },
            "stages": {"stage1": {"timesteps": 1000}, "stage2": {"timesteps": 1000}},
        },
    )
    return manifest_path


def test_ready_learning_fields_override_routes_owned_position_to_reduce(monkeypatch, tmp_path: Path) -> None:
    import zservices.trading.trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    class _DM:
        pass

    symbol = "000001.SZ"
    manifest_path = _write_ready_learning_fields_manifest(tmp_path, run_id="rl_stable_ready_reduce", symbol=symbol)
    monkeypatch.chdir(tmp_path)
    _patch_rl_serving_row(
        monkeypatch,
        symbol=symbol,
        action_hint="reduce",
        target_position=0.05,
        current_position=0.20,
        seat_action_mode="held_reduce",
        training_run_id="rl_stable_ready_reduce",
        training_manifest_path=str(manifest_path.as_posix()),
    )
    monkeypatch.setattr(
        m,
        "try_load_local_ohlcv",
        lambda **kwargs: _make_rows([10.0 + idx * 0.05 for idx in range(40)]),
    )

    seat_ledger_path = tmp_path / "runtime_data" / "seat_ledger_last.json"
    _write_json(
        seat_ledger_path,
        {
            "seats": {
                "stable": {
                    "positions": {
                        symbol: {
                            "owner_trader": "stable",
                            "shares_total": 200.0,
                            "sellable_shares": 200.0,
                            "locked_shares_today": 0.0,
                            "avg_cost": 10.0,
                        }
                    }
                }
            }
        },
    )

    sigs, diag = m.build_trader_signals_from_stock_selection_snapshot(
        {"stock_selection_by_trader": {"stable": {"selected_symbols": [], "scores": []}}},
        trader_type="stable",
        as_of_date="2026-01-23",
        cfg=TradingPlanGenerationConfig(),
        data_manager=_DM(),
        history_cache={},
        plan_inputs={
            "default": {
                "portfolio_context": {
                    "seat_state_snapshot": {
                        "seats": {
                            "stable": {
                                "status": "active",
                                "deployable_cash": 5000.0,
                                "reserved_cash": 1000.0,
                                "committed_capital": 10000.0,
                                "approved_buying_power": 5000.0,
                            }
                        }
                    }
                }
            }
        },
        account_config={"seat_ledger": {"path": str(seat_ledger_path)}},
    )

    row = sigs[symbol]
    assert _float_or_zero(row.get("target_position")) == pytest.approx(0.05)
    assert str(row.get("signal_action") or "") == "reduce"
    assert str(row.get("seat_action_mode") or "") == "held_reduce"
    assert str(row.get("reasoning") or "").startswith("rl_incumbent_target(")
    assert str(row.get("decision_source") or "") == "trader_rl_incumbent_serving"
    lfs = _mapping_or_empty(diag.get("learned_fields_summary"))
    assert _int_or_zero(lfs.get("training_evidence_ready_count")) == 0


def test_ready_learning_fields_override_routes_owned_position_to_buy(monkeypatch, tmp_path: Path) -> None:
    import zservices.trading.trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

    class _DM:
        pass

    symbol = "000001.SZ"
    manifest_path = _write_ready_learning_fields_manifest(tmp_path, run_id="rl_stable_ready_add", symbol=symbol)
    monkeypatch.chdir(tmp_path)
    _patch_rl_serving_row(
        monkeypatch,
        symbol=symbol,
        action_hint="buy",
        target_position=0.18,
        current_position=0.10,
        seat_action_mode="active_buy",
        training_run_id="rl_stable_ready_add",
        training_manifest_path=str(manifest_path.as_posix()),
    )
    monkeypatch.setattr(
        m,
        "try_load_local_ohlcv",
        lambda **kwargs: _make_rows([10.0 + idx * 0.04 for idx in range(40)]),
    )

    seat_ledger_path = tmp_path / "runtime_data" / "seat_ledger_last.json"
    _write_json(
        seat_ledger_path,
        {
            "seats": {
                "stable": {
                    "positions": {
                        symbol: {
                            "owner_trader": "stable",
                            "shares_total": 100.0,
                            "sellable_shares": 100.0,
                            "locked_shares_today": 0.0,
                            "avg_cost": 10.0,
                        }
                    }
                }
            }
        },
    )

    sigs, diag = m.build_trader_signals_from_stock_selection_snapshot(
        {"stock_selection_by_trader": {"stable": {"selected_symbols": [], "scores": []}}},
        trader_type="stable",
        as_of_date="2026-01-23",
        cfg=TradingPlanGenerationConfig(),
        data_manager=_DM(),
        history_cache={},
        plan_inputs={
            "default": {
                "portfolio_context": {
                    "seat_state_snapshot": {
                        "seats": {
                            "stable": {
                                "status": "active",
                                "deployable_cash": 8000.0,
                                "reserved_cash": 1000.0,
                                "committed_capital": 10000.0,
                                "approved_buying_power": 8000.0,
                            }
                        }
                    }
                }
            }
        },
        account_config={"seat_ledger": {"path": str(seat_ledger_path)}},
    )

    row = sigs[symbol]
    assert _float_or_zero(row.get("target_position")) == pytest.approx(0.18)
    assert str(row.get("signal_action") or "") == "buy"
    assert str(row.get("seat_action_mode") or "") == "active_buy"
    assert str(row.get("rank_reason") or "") == "rl_incumbent_target_position"
    assert str(row.get("reasoning") or "").startswith("rl_incumbent_target(")
    assert str(row.get("decision_source") or "") == "trader_rl_incumbent_serving"
    lfs = _mapping_or_empty(diag.get("learned_fields_summary"))
    assert _int_or_zero(lfs.get("training_evidence_ready_count")) == 0
