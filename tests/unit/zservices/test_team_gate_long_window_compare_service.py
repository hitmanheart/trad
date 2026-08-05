from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Protocol, TypeGuard, cast
from unittest.mock import Mock, call, patch

import pytest


class _ResearchPolicyGateConfigLike(Protocol):
    market_env_weight_policy_mode: str
    market_env_weight_policy_min_samples: int
    offline_eval_min_evidence_quality: float
    offline_eval_min_data_quality: float
    offline_eval_min_plan_coverage: float
    offline_eval_max_low_quality_traders: int
    arbitration_weights_last_path_override: str | None
    arbitration_weights_history_dir_override: str | None


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _float_or_zero(value: object) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return 0.0


def _is_research_policy_gate_config_like(value: object) -> TypeGuard[_ResearchPolicyGateConfigLike]:
    return all(
        hasattr(value, attr)
        for attr in (
            "market_env_weight_policy_mode",
            "market_env_weight_policy_min_samples",
            "offline_eval_min_evidence_quality",
            "offline_eval_min_data_quality",
            "offline_eval_min_plan_coverage",
            "offline_eval_max_low_quality_traders",
            "arbitration_weights_last_path_override",
            "arbitration_weights_history_dir_override",
        )
    )


def _write_default_plan_with_order(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "signals": [{"symbol": "000001.SZ", "score": 0.8}],
                "trading_plan": {
                    "status": "ok",
                    "orders": [{"symbol": "000001.SZ", "side": "buy", "target_position": 0.1}],
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def test_team_gate_long_window_compare_service_no_longer_imports_moe_weekly_compare_service() -> None:
    src = Path("zservices/trading/team_gate_long_window_compare_service.py").read_text(encoding="utf-8")
    assert "stock_selection_moe_weekly_compare_service" not in src


def test_team_gate_long_window_compare_service_extracts_universe_from_stock_pool_dataframe() -> None:
    import pandas as pd

    from zservices.trading import team_gate_long_window_compare_service as m

    stock_pool = pd.DataFrame(
        {
            "ts_code": ["000001.SZ", "000002.SZ", "000001.SZ", ""],
            "symbol": ["000001", "000002", "000001", "000003"],
        }
    )

    assert m._symbols_from_stock_pool(stock_pool) == ["000001.SZ", "000002.SZ"]


def test_team_gate_long_window_compare_context_uses_injected_stock_pool_factory() -> None:
    import pandas as pd

    from zservices.trading import team_gate_long_window_compare_service as m

    stock_pool = pd.DataFrame({"ts_code": ["000001.SZ", "600000.SH"]})
    stock_pool_manager = Mock()
    stock_pool_manager.is_initialized = False
    stock_pool_manager.build_stock_pool.return_value = stock_pool
    stock_pool_factory = Mock()
    stock_pool_factory.get_stock_pool_manager.return_value = stock_pool_manager
    symbol_service = Mock()
    symbol_service.is_initialized = True
    symbol_service.get_stock_symbols.return_value = SimpleNamespace(symbols=["000001.SZ", "600000.SH"])
    data_manager_factory = Mock()
    data_manager_factory.get_instance.return_value = object()

    with (
        patch(
            "zinfra.persistence.unified_data_manager_factory.get_unified_data_manager_factory",
            return_value=data_manager_factory,
        ),
        patch("trad_data.stock_pool_factory.get_stock_pool_manager_factory") as global_getter,
    ):
        ctx = m._build_selection_runner_context(
            trace_id="unit-trace",
            symbol_service_provider=lambda: symbol_service,
            stock_pool_factory=stock_pool_factory,
        )

    assert ctx.universe == ["000001.SZ", "600000.SH"]
    assert ctx.stock_pool is None
    assert ctx.stock_pool_manager is stock_pool_manager
    assert ctx.stock_pool_by_as_of == {}
    assert ctx.stock_pool_source_by_as_of == {}
    stock_pool_factory.get_stock_pool_manager.assert_called_once_with(config_manager=None)
    stock_pool_manager.initialize.assert_called_once_with()
    stock_pool_manager.build_stock_pool.assert_not_called()
    stock_pool_manager.get_stock_pool.assert_not_called()
    global_getter.assert_not_called()


def test_team_gate_long_window_compare_reuses_stock_pool_only_within_replay_day() -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    stock_pool_manager = Mock()
    first_pool = object()
    second_pool = object()
    stock_pool_manager.build_stock_pool.side_effect = [first_pool, second_pool]
    ctx = SimpleNamespace(
        stock_pool_manager=stock_pool_manager,
        stock_pool_by_as_of={},
    )

    first = m._resolve_stock_pool_for_as_of(runner_ctx=ctx, as_of_date="2026-06-18")
    same_day = m._resolve_stock_pool_for_as_of(runner_ctx=ctx, as_of_date="2026-06-18")
    next_day = m._resolve_stock_pool_for_as_of(runner_ctx=ctx, as_of_date="2026-06-19")

    assert first is first_pool
    assert same_day is first_pool
    assert next_day is second_pool
    assert stock_pool_manager.build_stock_pool.call_args_list == [
        call(as_of_date="2026-06-18"),
        call(as_of_date="2026-06-19"),
    ]


def test_build_historical_replay_stock_pool_uses_only_date_aligned_inputs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import pandas as pd

    from zservices.data import stock_behavior_runtime
    from zservices.trading import team_gate_long_window_compare_service as m
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as dataset_module

    current_path = Path("20260724_stock_daily.csv")
    manager = Mock()
    manager._get_unified_stock_daily_dir.return_value = Path("daily")
    manager._list_snapshot_files.return_value = [Path("20260723_stock_daily.csv"), current_path]
    manager._compute_local_market_features.return_value = pd.DataFrame(
        {"symbol": ["000001.SZ", "000002.SZ"], "avg_amount_60d": [1.0, 2.0]}
    )
    evaluator = Mock()
    evaluator.eligible_symbols.return_value = (
        {"000001.SZ"},
        {"eligible_count": 1, "share_capital_snapshot_status": "ok"},
    )
    monkeypatch.setattr(
        dataset_module,
        "_build_historical_stock_pool_evaluator",
        lambda **_kwargs: (evaluator, {"status": "ready"}),
    )
    monkeypatch.setattr(
        stock_behavior_runtime,
        "load_stock_behavior_daily_frame",
        lambda *, trade_date: (
            pd.DataFrame(
                {
                    "symbol": ["000001.SZ"],
                    "amount_ratio_10v10": [1.2],
                    "volume_ratio_10v10": [1.1],
                    "energy_confirm_uptrend": [0.3],
                    "relative_strength_20d": [0.2],
                }
            ),
            {"status": "ready", "trade_date": trade_date},
        ),
    )
    monkeypatch.setattr(
        pd,
        "read_csv",
        lambda path, **_kwargs: pd.DataFrame(
            {"symbol": ["000001.SZ", "000002.SZ"], "amount": [100.0, 100.0], "close": [5.0, 6.0]}
        )
        if path == current_path
        else (_ for _ in ()).throw(AssertionError(f"unexpected read: {path}")),
    )

    pool, diag = m._build_historical_replay_stock_pool(
        runner_ctx=SimpleNamespace(stock_pool_manager=manager),
        as_of_date="2026-07-24",
    )

    assert diag["status"] == "ok"
    assert diag["source"] == "historical_stock_pool_v1_replay_adapter"
    assert diag["stock_behavior"]["status"] == "ready"
    assert list(pool["symbol"]) == ["000001.SZ"]
    assert float(pool.loc[0, "amount_ratio_10v10"]) == 1.2
    manager._compute_local_market_features.assert_called_once_with(
        symbols=["000001.SZ"],
        as_of_yyyymmdd="20260724",
    )


def test_run_sl_selection_uses_global_candidate_config_and_preserves_diagnostics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Historical replay must use the same candidate policy identity as production."""
    import pandas as pd

    from share.contracts.candidate_generation_contracts import CandidateGenerationRequest
    from strategies import stock_selector
    from zservices.trading import candidate_generation_service, stock_selection_service, team_gate_long_window_compare_service as m
    from zservices.trading.candidate_generation_config import index_service

    loaded_config = {
        "per_trader": {
            "opportunistic": {
                "required_fields": [
                    "amount_ratio_10v10",
                    "avg_amount_60d",
                    "energy_confirm_uptrend",
                    "relative_strength_20d",
                    "return_20d",
                    "volatility_20d",
                    "volume_ratio_10v10",
                ]
            }
        }
    }
    symbols = [f"{index:06d}.SZ" for index in range(1, 26)]
    captured_config: dict[str, object] = {}
    captured_universe: list[str] = []
    captured_limits: dict[str, int] = {}

    def _load_config(base_config: Mapping[str, object], *, env_tag: str) -> tuple[dict[str, object], str]:
        assert dict(base_config) == {}
        assert env_tag == "global"
        return loaded_config, "cg_formal_v1"

    def _generate_candidates(*args: object, **kwargs: object) -> SimpleNamespace:
        request = cast(CandidateGenerationRequest, args[0])
        captured_universe.extend(request.universe_symbols)
        captured_limits.update(request.max_candidates_by_trader)
        config = kwargs.get("config")
        assert isinstance(config, dict)
        captured_config.update(config)
        return SimpleNamespace(
            candidate_symbols_by_trader={"opportunistic": list(symbols)},
            diagnostics={
                "by_trader": {
                    "opportunistic": {
                        "effective_config": {"config_version_id": "cg_formal_v1"},
                        "policy": {
                            "used_fields": list(
                                loaded_config["per_trader"]["opportunistic"]["required_fields"]
                            ),
                            "degraded": False,
                        },
                    }
                }
            },
        )

    monkeypatch.setattr(index_service, "load_effective_candidate_generation_config", _load_config)
    monkeypatch.setattr(candidate_generation_service, "generate_candidates_by_trader", _generate_candidates)
    monkeypatch.setattr(
        m,
        "_resolve_stock_pool_for_as_of",
        lambda **_kwargs: pd.DataFrame({"symbol": list(symbols)}),
    )
    monkeypatch.setattr(stock_selection_service, "coerce_market_snapshot_df", lambda value: value)
    monkeypatch.setattr(
        stock_selection_service,
        "filter_universe_tradable_as_of_snapshot",
        lambda **_kwargs: (list(symbols), {"status": "ok"}),
    )
    monkeypatch.setattr(stock_selector, "create_stock_selector", lambda *_args, **_kwargs: object())
    monkeypatch.setattr(stock_selection_service, "build_stock_selection_request", lambda **_kwargs: object())
    monkeypatch.setattr(
        stock_selection_service,
        "run_stock_selection",
        lambda *_args, **_kwargs: SimpleNamespace(
            selected_symbols=list(symbols),
            scores=[float(100 - index) for index in range(len(symbols))],
            diagnostics={},
            used_moe=False,
        ),
    )

    result = m._run_sl_selection(
        as_of_date="2026-06-18",
        trader_type="opportunistic",
        trace_id="unit-trace",
        runner_ctx=SimpleNamespace(
            universe=["000001.SZ", "600000.SH"],
            stock_pool_by_as_of={},
            stock_pool_source_by_as_of={},
            selector_cache={},
            selector_config={},
            data_manager=SimpleNamespace(load_equity_market_data=lambda **_kwargs: object()),
        ),
        max_candidates_by_trader={"opportunistic": 400},
    )

    assert result["success"] is True
    assert captured_universe == symbols
    assert captured_config["config_version_id"] == "cg_formal_v1"
    assert captured_limits == {"opportunistic": 400}
    assert result["candidate_limit_requested"] == 400
    assert result["selected_symbols"] == symbols[:20]
    assert result["diagnostics"]["topk_policy"] == {
        "source": "model_version_contracts.STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK",
        "topk": 20,
        "effective_topk": 20,
        "selected_full": 25,
    }
    policy = result["diagnostics"]["candidate_generation"]["by_trader"]["opportunistic"]["policy"]
    assert policy["degraded"] is False
    assert policy["used_fields"] == loaded_config["per_trader"]["opportunistic"]["required_fields"]


def test_team_gate_long_window_compare_service_replay_writes_snapshots_without_moe_service(tmp_path, monkeypatch) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    monkeypatch.setattr(
        m,
        "_build_selection_runner_context",
        lambda **kwargs: SimpleNamespace(selector_version_id="selector_v_registry_current"),
    )

    def _fake_run_sl_selection(**kwargs):
        return {
            "success": True,
            "trace_id": f"trace:{kwargs['as_of_date']}:{kwargs['trader_type']}",
            "selected_symbols": ["000001.SZ", "000002.SZ"],
            "scores": [0.9, 0.8],
            "diagnostics": {"topk_policy": {"topk": 2}},
            "used_moe": False,
            "candidate_pool_source": "historical_stock_pool_v1_replay_adapter",
            "candidate_universe_source": "stock_pool_as_of_symbols",
            "candidate_universe": ["000001.SZ", "000002.SZ", "000003.SZ"],
            "candidate_universe_tradable": ["000001.SZ", "000002.SZ"],
            "universe_size_raw": 3,
            "universe_excluded_not_tradable": 1,
            "universe_exclusions": {"status": "ok", "excluded": ["000003.SZ"]},
        }

    monkeypatch.setattr(m, "_run_sl_selection", _fake_run_sl_selection)

    snapshot_dir = tmp_path / "snapshots"
    progress_path = tmp_path / "progress" / "01_replay.json"
    res = m._replay_stock_selection_history_for_days(
        trading_days=["2026-03-05", "2026-03-06"],
        trader_types=["stable", "trend"],
        snapshot_out_dir=snapshot_dir,
        overwrite=False,
        progress_path=progress_path,
        symbol_service_provider=lambda: Mock(),
        stage_input_fingerprint="fp_team_gate_replay",
    )

    assert res.get("success") is True
    written = _mapping_or_empty(res.get("written"))
    assert written.get("sl") == 2
    payload = json.loads((snapshot_dir / "2026-03-05_stock_selection_by_trader.json").read_text(encoding="utf-8"))
    assert payload.get("replay", {}).get("mode") == "sl"
    assert payload.get("snapshot_schema_version") == "v2"
    assert payload.get("candidate_pool_time_alignment", {}).get("status") == "ok"
    assert payload.get("candidate_pool_time_alignment", {}).get("as_of_date") == "2026-03-05"
    assert payload.get("candidate_pool_time_alignment", {}).get("universe_source") == "stock_pool_as_of_symbols"
    assert payload.get("stock_selector_version_id") == "selector_v_registry_current"
    assert set((payload.get("stock_selection_by_trader") or {}).keys()) == {"stable", "trend"}
    stable_payload = (payload.get("stock_selection_by_trader") or {}).get("stable") or {}
    assert stable_payload.get("scores") == [0.9, 0.8]
    assert stable_payload.get("score_schema_version") == "v2_float_aligned"
    assert payload.get("candidate_universe") == ["000001.SZ", "000002.SZ", "000003.SZ"]
    assert payload.get("universe_exclusions", {}).get("status") == "by_trader"
    progress = json.loads(progress_path.read_text(encoding="utf-8"))
    assert progress.get("stage") == "replay_stock_selection_history"
    assert progress.get("stage_input_fingerprint") == "fp_team_gate_replay"


def test_replay_stock_selection_history_records_research_candidate_limits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    monkeypatch.setattr(
        m,
        "_build_selection_runner_context",
        lambda **_kwargs: SimpleNamespace(selector_version_id="selector_current"),
    )

    def _fake_run_sl_selection(**kwargs: object) -> dict[str, object]:
        limits = kwargs.get("max_candidates_by_trader")
        assert limits == {"trend": 400}
        return {
            "success": True,
            "trace_id": "trace",
            "selected_symbols": ["000001.SZ"],
            "scores": [0.9],
            "diagnostics": {},
            "candidate_pool_source": "historical_stock_pool_v1_replay_adapter",
            "candidate_universe_source": "stock_pool_as_of_symbols",
            "candidate_universe": ["000001.SZ"],
            "candidate_universe_tradable": ["000001.SZ"],
            "candidate_limit_requested": 400,
        }

    monkeypatch.setattr(m, "_run_sl_selection", _fake_run_sl_selection)
    snapshot_dir = tmp_path / "research_snapshots"
    result = m._replay_stock_selection_history_for_days(
        trading_days=["2026-07-01"],
        trader_types=["trend"],
        snapshot_out_dir=snapshot_dir,
        overwrite=False,
        progress_path=None,
        symbol_service_provider=lambda: Mock(),
        max_candidates_by_trader={"trend": 400},
    )

    assert result["success"] is True
    payload = json.loads(
        (snapshot_dir / "2026-07-01_stock_selection_by_trader.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["replay"]["max_candidates_by_trader"] == {"trend": 400}
    assert payload["stock_selection_by_trader"]["trend"]["candidate_limit_requested"] == 400


def test_validate_stock_selection_snapshot_time_alignment_rejects_legacy_snapshot(tmp_path: Path) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    legacy_root = tmp_path / "legacy_snapshots"
    legacy_root.mkdir()
    (legacy_root / "2026-03-05_stock_selection_by_trader.json").write_text(
        json.dumps({"as_of_date": "2026-03-05"}, ensure_ascii=False),
        encoding="utf-8",
    )

    result = m.validate_stock_selection_snapshot_time_alignment(snapshot_root=legacy_root)

    assert result["status"] == "rejected"
    assert result["reason"] == "candidate_pool_time_alignment_invalid"
    assert result["invalid_dates"] == ["2026-03-05"]


def test_validate_stock_selection_snapshot_time_alignment_accepts_historical_pool_adapter(tmp_path: Path) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    snapshot_root = tmp_path / "historical_adapter_snapshots"
    snapshot_root.mkdir()
    (snapshot_root / "2026-03-05_stock_selection_by_trader.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-03-05",
                "candidate_pool_time_alignment": {
                    "status": "ok",
                    "policy_version": "candidate_pool_point_in_time_v1",
                    "as_of_date": "2026-03-05",
                    "stock_pool_source": "historical_stock_pool_v1_replay_adapter",
                    "universe_source": "stock_pool_as_of_symbols",
                },
                "stock_selection_by_trader": {
                    "stable": {
                        "diagnostics": {
                            "topk_policy": {
                                "source": "model_version_contracts.STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK",
                                "topk": 20,
                            }
                        }
                    }
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = m.validate_stock_selection_snapshot_time_alignment(snapshot_root=snapshot_root)

    assert result["status"] == "ok"
    assert result["formal_selection_topk"] == 20


def test_validate_stock_selection_snapshot_time_alignment_rejects_legacy_k3_topk(tmp_path: Path) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    snapshot_root = tmp_path / "legacy_k3_snapshots"
    snapshot_root.mkdir()
    (snapshot_root / "2026-03-05_stock_selection_by_trader.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-03-05",
                "candidate_pool_time_alignment": {
                    "status": "ok",
                    "policy_version": "candidate_pool_point_in_time_v1",
                    "as_of_date": "2026-03-05",
                    "stock_pool_source": "historical_stock_pool_v1_replay_adapter",
                    "universe_source": "stock_pool_as_of_symbols",
                },
                "stock_selection_by_trader": {
                    "opportunistic": {
                        "diagnostics": {
                            "topk_policy": {"source": "fix-xuangu-1.K3", "topk": 25}
                        }
                    }
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = m.validate_stock_selection_snapshot_time_alignment(snapshot_root=snapshot_root)

    assert result["status"] == "rejected"
    assert result["reason"] == "formal_selection_topk_invalid"
    assert result["invalid_dates"] == ["2026-03-05"]


def test_validate_stock_selection_snapshot_time_alignment_rejects_current_universe_intersection_provenance(
    tmp_path: Path,
) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    snapshot_root = tmp_path / "legacy_current_universe_intersection"
    snapshot_root.mkdir()
    (snapshot_root / "2026-03-05_stock_selection_by_trader.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-03-05",
                "candidate_pool_time_alignment": {
                    "status": "ok",
                    "policy_version": "candidate_pool_point_in_time_v1",
                    "as_of_date": "2026-03-05",
                    "stock_pool_source": "historical_stock_pool_v1_replay_adapter",
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = m.validate_stock_selection_snapshot_time_alignment(snapshot_root=snapshot_root)

    assert result["status"] == "rejected"
    assert result["reason"] == "candidate_pool_time_alignment_invalid"
    assert result["invalid_dates"] == ["2026-03-05"]


def test_team_gate_long_window_compare_load_latest_phase25_note_accepts_final_only_official_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    monkeypatch.chdir(tmp_path)
    plan_dir = tmp_path / "reports" / "trader_plans" / "2026-06-18"
    plan_dir.mkdir(parents=True, exist_ok=True)
    (tmp_path / "runtime_data" / "accounting").mkdir(parents=True, exist_ok=True)
    (tmp_path / "runtime_data" / "accounting" / "account_epoch.json").write_text(
        json.dumps({"reset_at": "2026-06-18"}, ensure_ascii=False),
        encoding="utf-8",
    )
    (plan_dir / "trading_plan_final.json").write_text(
        json.dumps(
            {
                "diagnostics": {
                    "phase25_verify_summary": {
                        "offline_eval_verify_summary": {
                            "by_trader": {
                                "stable": {
                                    "business_readout": {
                                        "headline": "headline_demo",
                                        "note": "note_demo",
                                    }
                                }
                            }
                        }
                    }
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    note = m._load_latest_phase25_note(trader_type="stable")

    assert note["found"] is True
    assert note["latest_plan_date"] == "2026-06-18"
    assert str(note["path"]).endswith("trading_plan_final.json")
    assert note["headline"] == "headline_demo"
    assert note["note"] == "note_demo"


def test_team_gate_long_window_compare_service_preset_enables_opportunistic_held_add_experiment_flag(tmp_path) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    snap = tmp_path / "2026-03-11_stock_selection_by_trader.json"
    snap.write_text("{}", encoding="utf-8")

    plan_inputs = m._mk_plan_inputs_for_snapshot(
        snap,
        trader_type="opportunistic",
        request_preset="opportunistic_held_add_c2",
    )

    opportunistic_inputs = _mapping_or_empty(plan_inputs.get("opportunistic"))
    candidate_pool = _mapping_or_empty(opportunistic_inputs.get("candidate_pool"))
    snapshot_paths = _mapping_or_empty(candidate_pool.get("stock_selection_snapshot_paths"))
    assert snapshot_paths.get("runtime_history")
    default_inputs = _mapping_or_empty(plan_inputs.get("default"))
    portfolio_context = _mapping_or_empty(default_inputs.get("portfolio_context"))
    experiment_flags = _mapping_or_empty(portfolio_context.get("experiment_flags"))
    assert experiment_flags.get("opportunistic_held_add") is True


def test_team_gate_long_window_compare_main_cli_writes_stdout(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    monkeypatch.setattr(
        m.argparse.ArgumentParser,
        "parse_args",
        lambda self: SimpleNamespace(
            sandbox_root="temp/team_gate_apply_18m",
            months=18,
            start_date=None,
            end_date="2026-05-08",
            update_every_trading_days=5,
            warmup_trading_days=60,
            traders="stable,trend",
            mode="summary_only",
            resume=False,
            reuse_existing_artifacts=False,
            stop_after_stage=None,
        ),
        raising=True,
    )
    monkeypatch.setattr(
        m,
        "generate_team_gate_long_window_compare_report",
        lambda **_kwargs: {"status": "ok", "window_end": "2026-05-08"},
    )
    initialize_services = Mock()
    monkeypatch.setattr(m, "initialize_services", initialize_services)

    m.main_cli()

    initialize_services.assert_called_once_with()
    out = capsys.readouterr().out
    assert '"status": "ok"' in out
    assert '"window_end": "2026-05-08"' in out


def test_team_gate_long_window_compare_per_trader_plans_use_historical_account_config(tmp_path, monkeypatch) -> None:
    import zservices.trading.production_aligned_replay_service as replay
    import zservices.trading.trading_plan_generation_service as plan_gen
    from zservices.trading import team_gate_long_window_compare_service as m

    snapshot_dir = tmp_path / "snapshots"
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    (snapshot_dir / "2026-03-05_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    captured: list[dict[str, object]] = []

    def _fake_build_account(**kwargs):
        return {
            "as_of_date": kwargs["as_of_date"],
            "cash": 100000.0,
            "available_cash": 100000.0,
            "positions": {},
        }

    def _fake_generate(**kwargs):
        captured.append(dict(kwargs))
        out_dir = Path(kwargs["output_dir"])
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "trading_plan_stable.json").write_text("{}", encoding="utf-8")

    monkeypatch.setattr(replay, "build_historical_account_config_for_replay_day", _fake_build_account)
    monkeypatch.setattr(plan_gen, "generate_trading_plan_for_date", _fake_generate)

    res = m._generate_per_trader_plans(
        trading_days=["2026-03-05"],
        trader_types=["stable"],
        snapshot_dir=snapshot_dir,
        plan_root=tmp_path / "plans",
        overwrite=True,
        progress_path=tmp_path / "progress.json",
        stage_input_fingerprint="fp",
    )

    counts = _mapping_or_empty(res.get("counts"))
    assert counts.get("written") == 1
    assert captured
    assert captured[0]["account_config"] == {
        "as_of_date": "2026-03-05",
        "cash": 100000.0,
        "available_cash": 100000.0,
        "positions": {},
    }
    plan_inputs = captured[0]["plan_inputs"]
    assert isinstance(plan_inputs, dict)
    default_inputs = _mapping_or_empty(plan_inputs.get("default"))
    portfolio_context = _mapping_or_empty(default_inputs.get("portfolio_context"))
    seat_snapshot = _mapping_or_empty(portfolio_context.get("seat_state_snapshot"))
    seats = _mapping_or_empty(seat_snapshot.get("seats"))
    stable = _mapping_or_empty(seats.get("stable"))
    assert seat_snapshot.get("as_of_date") == "2026-03-05"
    assert _mapping_or_empty(seat_snapshot.get("source_versions")).get("budget_version") == "team_gate_long_window_research_account_equal_cash_v1"
    assert _float_or_zero(stable.get("deployable_cash")) == 100000.0
    assert _float_or_zero(stable.get("approved_buying_power")) == 100000.0


def test_team_gate_long_window_compare_default_plans_use_fair25d_current_no_market_env_policy(tmp_path, monkeypatch) -> None:
    import zservices.trading.production_aligned_replay_service as replay
    import zservices.trading.trading_plan_generation_service as plan_gen
    from zservices.trading import team_gate_long_window_compare_service as m

    snapshot_dir = tmp_path / "snapshots"
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    (snapshot_dir / "2026-03-05_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    captured: dict[str, _ResearchPolicyGateConfigLike] = {}

    monkeypatch.setattr(
        replay,
        "build_historical_account_config_for_replay_day",
        lambda **kwargs: {"as_of_date": kwargs["as_of_date"], "cash": 100000.0, "available_cash": 100000.0, "positions": {}},
    )

    def _fake_generate(**kwargs):
        config = kwargs["config"]
        assert _is_research_policy_gate_config_like(config)
        captured["config"] = config
        out_dir = Path(kwargs["output_dir"])
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "trading_plan_final.json").write_text("{}", encoding="utf-8")

    monkeypatch.setattr(plan_gen, "generate_trading_plan_for_date", _fake_generate)

    res = m._generate_default_plans_for_days(
        trading_days=["2026-03-05"],
        start_idx=0,
        end_idx_exclusive=1,
        snapshot_dir=snapshot_dir,
        plan_root_out=tmp_path / "plans",
        mode="off",
        offline_eval_last_path=tmp_path / "offline_eval_last.json",
        policy_last_path=None,
        progress_path=tmp_path / "progress.json",
    )

    counts = _mapping_or_empty(res.get("counts"))
    assert counts.get("written") == 1
    cfg = captured["config"]
    assert cfg.market_env_weight_policy_mode == "off"
    assert cfg.market_env_weight_policy_min_samples == 1
    assert str(getattr(cfg, "market_env_weight_policy_path", "")) == ""
    assert cfg.offline_eval_min_evidence_quality == 0.0
    assert cfg.offline_eval_min_data_quality == 0.0
    assert cfg.offline_eval_min_plan_coverage == 0.0
    assert cfg.offline_eval_max_low_quality_traders == 9999
    assert cfg.arbitration_weights_last_path_override is not None
    assert cfg.arbitration_weights_last_path_override.endswith(
        "plans/runtime_data/trading_plan_arbitration_weights_last.json"
    )
    assert cfg.arbitration_weights_history_dir_override is not None
    assert cfg.arbitration_weights_history_dir_override.endswith(
        "plans/runtime_data/trading_plan_arbitration_weights_history"
    )


def test_team_gate_long_window_compare_service_writes_final_summary(tmp_path, monkeypatch) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    monkeypatch.setattr(m, "_resolve_local_stock_daily_end_date", lambda: "2026-03-06")
    captured_days: dict[str, list[str]] = {}

    def _fake_days(*, start_date, end_date):
        captured_days["args"] = [start_date, end_date]
        return ["2026-03-03", "2026-03-04", "2026-03-05", "2026-03-06"]

    monkeypatch.setattr(
        m,
        "_ensure_trading_days",
        _fake_days,
    )
    monkeypatch.setattr(m, "_migrate_snapshots_to_v2", lambda **kwargs: {"status": "ok"})
    monkeypatch.setattr(m, "_replay_stock_selection_history_for_days", lambda **kwargs: {"status": "ok", "days": 4})
    monkeypatch.setattr(m, "_generate_per_trader_plans", lambda **kwargs: {"status": "ok", "written_days": 4})
    monkeypatch.setattr(
        m,
        "_generate_offline_eval_and_policy",
        lambda **kwargs: (tmp_path / "offline_eval_last.json", None),
    )
    def _fake_default_with_order(**kwargs):
        plan_path = Path(kwargs["plan_root_out"]) / "2026-03-06" / "trading_plan_final.json"
        _write_default_plan_with_order(plan_path)
        return {"status": "ok", "mode": kwargs.get("mode"), "counts": {"written": 1}}

    monkeypatch.setattr(m, "_generate_default_plans_for_days", _fake_default_with_order)

    def _fake_paper(**kwargs):
        out_path = Path(kwargs["out_path"])
        payload = {
            "status": "ok",
            "result": {
                "metrics_basic": {
                    "final_value": 101000.0 if "apply" in out_path.name else 100500.0,
                    "total_return": 0.01 if "apply" in out_path.name else 0.005,
                    "sharpe_ratio": 1.40 if "apply" in out_path.name else 1.10,
                    "max_drawdown": -0.03,
                    "trade_count": 12,
                },
                "execution_diagnostics": {
                    "cost": {
                        "turnover": 0.16 if "apply" in out_path.name else 0.20,
                        "fees_total": 120.0 if "apply" in out_path.name else 140.0,
                        "slippage_cost_abs": 35.0 if "apply" in out_path.name else 45.0,
                    },
                    "cash_utilization": {"avg_invested_ratio": 0.78 if "apply" in out_path.name else 0.70},
                    "signals_window": {"avg_sum_target_position": 0.82 if "apply" in out_path.name else 0.76},
                },
            },
        }
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")
        return payload

    monkeypatch.setattr(m, "_paper_trading_replay", _fake_paper)

    summary = m.generate_team_gate_long_window_compare_report(
        sandbox_root=str(tmp_path / "sandbox"),
        months=1,
        start_date="2026-03-03",
        end_date="2026-03-06",
        update_every_trading_days=2,
        warmup_trading_days=1,
        trader_types=["stable", "trend"],
        request_id="req_summary_1",
        request_source="cli:team_gate_long_window_compare",
    )

    final_summary_path = tmp_path / "sandbox" / "runtime_data" / "experiments" / "team_gate_apply_18m" / "final_summary.json"
    assert final_summary_path.exists()
    assert summary.get("status") == "ok"
    results = _mapping_or_empty(summary.get("results"))
    diff = _mapping_or_empty(results.get("diff"))
    assert diff.get("total_return_delta") is None

    payload = json.loads(final_summary_path.read_text(encoding="utf-8"))
    assert payload.get("artifacts", {}).get("final_summary_path")
    assert payload.get("inputs", {}).get("request_id") == "req_summary_1"
    assert payload.get("inputs", {}).get("start_date") == "2026-03-03"
    assert captured_days["args"] == ["2026-03-03", "2026-03-06"]
    assert payload.get("inputs", {}).get("request_source") == "cli:team_gate_long_window_compare"
    assert payload.get("usage_contract", {}).get("result_usage_scope") == "historical_attribution_only"
    assert payload.get("usage_contract", {}).get("current_promote_guidance") == "not_valid_for_current_promote_without_formal_current_pair"
    assert payload.get("results", {}).get("apply", {}).get("final_value") == 101000.0
    assert payload.get("results", {}).get("apply", {}).get("net_total_return_after_cost") == 0.01
    assert payload.get("results", {}).get("apply", {}).get("sharpe_ratio") == 1.4
    assert payload.get("results", {}).get("apply", {}).get("turnover") == 0.16
    assert payload.get("results", {}).get("apply", {}).get("avg_invested_ratio") == 0.78
    assert payload.get("results", {}).get("apply", {}).get("avg_sum_target_position") == 0.82
    assert payload.get("results", {}).get("execution_diagnostics", {}).get("stage_timings", {}).get("window_loop_seconds") is not None
    assert payload.get("results", {}).get("execution_diagnostics", {}).get("total_elapsed_seconds") is not None
    assert payload.get("results", {}).get("diff", {}).get("sharpe_ratio_delta") is None
    assert payload.get("results", {}).get("diff", {}).get("turnover_delta") is None
    assert payload.get("results", {}).get("decision") == "observe_fair25d_current_only"
    assert "fair25d 当前链路" in str(payload.get("results", {}).get("summary_headline") or "")
    assert (((payload.get("results") or {}).get("compare_scorecard") or {}).get("mode") or "") == "fair25d_current_only"
    assert (((payload.get("results") or {}).get("execution_profile") or {}).get("profile_name") or "") == "fair25d_current_review"


def test_team_gate_long_window_compare_service_blocks_paper_replay_without_trade_evidence(tmp_path, monkeypatch) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    monkeypatch.setattr(m, "_resolve_local_stock_daily_end_date", lambda: "2026-03-06")
    monkeypatch.setattr(
        m,
        "_ensure_trading_days",
        lambda *, start_date, end_date: ["2026-03-03", "2026-03-04", "2026-03-05", "2026-03-06"],
    )
    monkeypatch.setattr(m, "_migrate_snapshots_to_v2", lambda **kwargs: {"status": "ok"})
    monkeypatch.setattr(m, "_replay_stock_selection_history_for_days", lambda **kwargs: {"status": "ok", "days": 4})
    monkeypatch.setattr(m, "_generate_per_trader_plans", lambda **kwargs: {"status": "ok", "written_days": 4})
    monkeypatch.setattr(
        m,
        "_generate_offline_eval_and_policy",
        lambda **kwargs: (tmp_path / "offline_eval_last.json", None),
    )

    def _fake_default(**kwargs):
        mode = str(kwargs.get("mode") or "")
        plan_root = Path(kwargs["plan_root_out"])
        day = "2026-03-06"
        out_dir = plan_root / day
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "trading_plan_final.json").write_text(
            json.dumps(
                {
                    "signals": [],
                    "trading_plan": {
                        "status": "no_signals",
                        "reason": "no_trader_signals",
                        "orders": [],
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        return {"status": "ok", "mode": mode, "counts": {"written": 1}}

    monkeypatch.setattr(m, "_generate_default_plans_for_days", _fake_default)
    monkeypatch.setattr(m, "_paper_trading_replay", lambda **kwargs: (_ for _ in ()).throw(AssertionError("paper replay should be blocked")))

    summary = m.generate_team_gate_long_window_compare_report(
        sandbox_root=str(tmp_path / "sandbox"),
        months=1,
        end_date="2026-03-06",
        update_every_trading_days=2,
        warmup_trading_days=1,
        trader_types=["stable", "trend"],
        request_id="req_no_trade_evidence",
        request_source="cli:team_gate_long_window_compare",
    )

    final_summary_path = tmp_path / "sandbox" / "runtime_data" / "experiments" / "team_gate_apply_18m" / "final_summary.json"
    payload = json.loads(final_summary_path.read_text(encoding="utf-8"))

    assert summary.get("status") == "insufficient_trade_evidence"
    assert payload.get("reason") == "default_plans_have_no_signals_or_orders"
    assert payload.get("results", {}).get("decision") == "blocked_insufficient_trade_evidence"
    assert payload.get("results", {}).get("execution_diagnostics", {}).get("stage_timings", {}).get("plan_trade_evidence_seconds") is not None
    evidence = payload.get("results", {}).get("plan_trade_evidence") or {}
    assert evidence.get("apply", {}).get("days") == 1
    assert evidence.get("apply", {}).get("total_orders") == 0
    assert evidence.get("apply", {}).get("sample_no_signal_reasons", {}).get("no_trader_signals") == 1
    assert payload.get("progress", {}).get("paper_trading_replay", {}).get("status") == "skipped"
    assert not (tmp_path / "sandbox" / "runtime_data" / "experiments" / "team_gate_apply_18m" / "runtime_data" / "paper" / "paper_apply.json").exists()


def test_team_gate_long_window_compare_service_does_not_block_when_market_env_policy_retired(tmp_path, monkeypatch) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    monkeypatch.setattr(m, "_resolve_local_stock_daily_end_date", lambda: "2026-03-06")
    monkeypatch.setattr(
        m,
        "_ensure_trading_days",
        lambda *, start_date, end_date: ["2026-03-03", "2026-03-04", "2026-03-05", "2026-03-06"],
    )
    monkeypatch.setattr(m, "_migrate_snapshots_to_v2", lambda **kwargs: {"status": "ok"})
    monkeypatch.setattr(m, "_replay_stock_selection_history_for_days", lambda **kwargs: {"status": "ok", "days": 4})
    monkeypatch.setattr(m, "_generate_per_trader_plans", lambda **kwargs: {"status": "ok", "written_days": 4})

    def _fake_offline_eval_only(**kwargs):
        offline_dir = Path(kwargs["offline_eval_out_dir"])
        offline_dir.mkdir(parents=True, exist_ok=True)
        offline_last = offline_dir / "trading_plan_offline_eval_last.json"
        offline_payload = {
            "window_end": kwargs["window_end"],
            "results": {
                "stable__60": {
                    "universe": ["000001.SZ"],
                    "candidate": {"metrics": {"success": True, "total_return": 0.02}},
                    "baselines": {
                        "equal_weight": {"metrics": {"success": True, "total_return": 0.01}}
                    },
                },
                "trend__60": {
                    "universe": ["000002.SZ"],
                    "candidate": {"metrics": {"success": True, "total_return": 0.015}},
                    "baselines": {
                        "equal_weight": {"metrics": {"success": True, "total_return": 0.01}}
                    },
                },
            },
        }
        offline_last.write_text(json.dumps(offline_payload, ensure_ascii=False), encoding="utf-8")
        return offline_last, None

    monkeypatch.setattr(m, "_generate_offline_eval_and_policy", _fake_offline_eval_only)

    def _fake_default_with_order(**kwargs):
        assert kwargs.get("policy_last_path") is None
        assert kwargs.get("mode") == "off"
        plan_path = Path(kwargs["plan_root_out"]) / "2026-03-06" / "trading_plan_final.json"
        _write_default_plan_with_order(plan_path)
        return {"status": "ok", "mode": kwargs.get("mode"), "counts": {"written": 1}}

    monkeypatch.setattr(m, "_generate_default_plans_for_days", _fake_default_with_order)
    monkeypatch.setattr(
        m,
        "_paper_trading_replay",
        lambda **kwargs: {
            "status": "ok",
            "result": {
                "metrics_basic": {"final_value": 101000.0, "total_return": 0.01, "sharpe_ratio": 1.0, "max_drawdown": -0.02, "trade_count": 1},
                "execution_diagnostics": {"cost": {"turnover": 0.1, "fees_total": 1.0, "slippage_cost_abs": 1.0}, "cash_utilization": {"avg_invested_ratio": 0.5}, "signals_window": {"avg_sum_target_position": 0.5}},
            },
        },
    )

    summary = m.generate_team_gate_long_window_compare_report(
        sandbox_root=str(tmp_path / "sandbox"),
        months=1,
        end_date="2026-03-06",
        update_every_trading_days=2,
        warmup_trading_days=1,
        trader_types=["stable", "trend"],
        request_id="req_policy_retired",
        request_source="cli:team_gate_long_window_compare",
    )

    final_summary_path = tmp_path / "sandbox" / "runtime_data" / "experiments" / "team_gate_apply_18m" / "final_summary.json"
    payload = json.loads(final_summary_path.read_text(encoding="utf-8"))

    assert summary.get("status") == "ok"
    assert payload.get("artifacts", {}).get("policy_last_path") is None
    assert payload.get("results", {}).get("diff", {}).get("compare_mode") == "fair25d_current_only"
    assert payload.get("results", {}).get("decision") == "observe_fair25d_current_only"


def test_team_gate_long_window_compare_service_fair25d_current_uses_latest_window_without_policy(tmp_path, monkeypatch) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    monkeypatch.setattr(m, "_resolve_local_stock_daily_end_date", lambda: "2026-04-24")
    monkeypatch.setattr(
        m,
        "_ensure_trading_days",
        lambda *, start_date, end_date: [
            "2026-04-13",
            "2026-04-14",
            "2026-04-15",
            "2026-04-16",
            "2026-04-17",
            "2026-04-20",
            "2026-04-21",
            "2026-04-22",
            "2026-04-23",
            "2026-04-24",
        ],
    )
    monkeypatch.setattr(m, "_migrate_snapshots_to_v2", lambda **kwargs: {"status": "ok"})
    monkeypatch.setattr(m, "_replay_stock_selection_history_for_days", lambda **kwargs: {"status": "ok", "days": 10})
    monkeypatch.setattr(m, "_generate_per_trader_plans", lambda **kwargs: {"status": "ok", "written_days": 10})

    calls: list[str] = []

    def _fake_offline_eval_only(**kwargs):
        window_end = str(kwargs["window_end"])
        calls.append(window_end)
        offline_dir = Path(kwargs["offline_eval_out_dir"])
        offline_dir.mkdir(parents=True, exist_ok=True)
        offline_last = offline_dir / "trading_plan_offline_eval_last.json"
        offline_payload = {
            "window_end": window_end,
            "results": {
                "stable__5": {
                    "universe": ["000001.SZ"],
                    "candidate": {"metrics": {"success": True, "total_return": 0.02}},
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.01}}},
                }
            },
        }
        offline_last.write_text(json.dumps(offline_payload, ensure_ascii=False), encoding="utf-8")
        return offline_last, None

    monkeypatch.setattr(m, "_generate_offline_eval_and_policy", _fake_offline_eval_only)

    def _fake_default_with_order(**kwargs):
        plan_path = Path(kwargs["plan_root_out"]) / "2026-04-24" / "trading_plan_final.json"
        _write_default_plan_with_order(plan_path)
        return {"status": "ok", "mode": kwargs.get("mode"), "counts": {"written": 1}}

    monkeypatch.setattr(m, "_generate_default_plans_for_days", _fake_default_with_order)
    monkeypatch.setattr(
        m,
        "_paper_trading_replay",
        lambda **kwargs: {
            "status": "ok",
            "result": {
                "metrics_basic": {"final_value": 101000.0, "total_return": 0.01, "sharpe_ratio": 1.0, "max_drawdown": -0.02, "trade_count": 1},
                "execution_diagnostics": {"cost": {"turnover": 0.1, "fees_total": 1.0, "slippage_cost_abs": 1.0}, "cash_utilization": {"avg_invested_ratio": 0.5}, "signals_window": {"avg_sum_target_position": 0.5}},
            },
        },
    )

    summary = m.generate_team_gate_long_window_compare_report(
        sandbox_root=str(tmp_path / "sandbox"),
        months=1,
        start_date="2026-04-13",
        end_date="2026-04-24",
        update_every_trading_days=4,
        warmup_trading_days=3,
        trader_types=["stable"],
        request_id="req_skip_early_empty",
        request_source="cli:team_gate_long_window_compare",
    )

    assert summary.get("status") == "ok"
    assert calls == ["2026-04-24"]
    results = _mapping_or_empty(summary.get("results"))
    diff = _mapping_or_empty(results.get("diff"))
    assert diff.get("compare_mode") == "fair25d_current_only"
    execution_diagnostics = _mapping_or_empty(results.get("execution_diagnostics"))
    invalid = execution_diagnostics.get("invalid_policy_windows") or []
    assert invalid == []


def test_team_gate_long_window_compare_readout_handles_all_tie_as_no_observed_effect() -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    out = m._build_full_research_compare_readout(
        results={
            "diff": {
                "net_total_return_after_cost_delta": 0.0,
                "sharpe_ratio_delta": 0.0,
                "max_drawdown_delta": 0.0,
                "turnover_delta": 0.0,
                "fees_total_delta": 0.0,
                "slippage_cost_abs_delta": 0.0,
                "avg_invested_ratio_delta": 0.0,
                "avg_sum_target_position_delta": 0.0,
            }
        },
        compare_required=True,
    )

    readout = _mapping_or_empty(out)
    assert readout.get("decision") == "no_observed_effect"
    assert "无差异" in str(readout.get("summary_headline") or "")
    assert "policy" in str(readout.get("next_focus") or "")


def test_team_gate_long_window_compare_order_sensitivity_detects_unchanged_orders(tmp_path) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    off_root = tmp_path / "off"
    apply_root = tmp_path / "apply"
    day = "2026-04-28"
    for root, stable_weight, trend_weight, team_score in [
        (off_root, 0.25, 0.35, 0.20),
        (apply_root, 0.40, 0.50, 0.32),
    ]:
        plan_dir = root / day
        plan_dir.mkdir(parents=True, exist_ok=True)
        (plan_dir / "trading_plan_final.json").write_text(
            json.dumps(
                {
                    "signals": [
                        {
                            "symbol": "000001.SZ",
                            "target_position": 0.02745,
                            "local_intended_target_position_before_position_sizing": 0.18,
                            "team_score": team_score,
                        }
                    ],
                    "diagnostics": {
                        "team_gate": {
                            "weights_by_trader": {
                                "stable": stable_weight,
                                "trend": trend_weight,
                            }
                        }
                    },
                    "trading_plan": {
                        "status": "ok",
                        "orders": [
                            {
                                "symbol": "000001.SZ",
                                "action": "buy",
                                "quantity": 100,
                                "price": 10.0,
                            }
                        ],
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    summary = m._summarize_team_gate_order_sensitivity(plan_root_off=off_root, plan_root_apply=apply_root)

    assert summary["status"] == "weights_changed_but_orders_identical"
    assert summary["conclusion"] == "not_trade_sensitive"
    assert summary["compared_days"] == 1
    assert summary["identical_order_days"] == 1
    assert summary["changed_order_days"] == 0
    assert summary["max_weight_delta"] == pytest.approx(0.15)
    assert summary["max_team_score_delta"] == pytest.approx(0.12)


def test_team_gate_long_window_compare_readout_prioritizes_order_insensitive_tie() -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    out = m._build_full_research_compare_readout(
        results={
            "diff": {
                "net_total_return_after_cost_delta": 0.0,
                "sharpe_ratio_delta": 0.0,
                "max_drawdown_delta": 0.0,
                "turnover_delta": 0.0,
                "fees_total_delta": 0.0,
                "slippage_cost_abs_delta": 0.0,
                "avg_invested_ratio_delta": 0.0,
                "avg_sum_target_position_delta": 0.0,
            },
            "order_sensitivity": {
                "status": "weights_changed_but_orders_identical",
                "conclusion": "not_trade_sensitive",
                "compared_days": 5,
                "identical_order_days": 5,
                "facts_only": True,
            },
        },
        compare_required=True,
    )

    readout = _mapping_or_empty(out)
    assert readout.get("decision") == "no_trade_sensitive_effect"
    assert "未传导到订单" in str(readout.get("summary_headline") or "")
    scorecard = _mapping_or_empty(readout.get("compare_scorecard"))
    order_sensitivity = _mapping_or_empty(scorecard.get("order_sensitivity"))
    assert order_sensitivity.get("conclusion") == "not_trade_sensitive"


def test_team_gate_long_window_compare_service_rejects_formal_trading_plan_sandbox_root(tmp_path, monkeypatch) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        m,
        "_ensure_trading_days",
        lambda *, start_date, end_date: (_ for _ in ()).throw(AssertionError("must reject before generating")),
    )

    summary = m.generate_team_gate_long_window_compare_report(
        sandbox_root="reports/trader_plans/subdir",
        months=1,
        end_date="2026-03-06",
    )

    assert summary.get("status") == "error"
    assert summary.get("reason") == "sandbox_root_points_to_formal_root"
    error = _mapping_or_empty(summary.get("error"))
    assert error.get("protected_root") == "formal_trading_plan_root"
    assert not (tmp_path / "reports" / "trader_plans" / "subdir").exists()


def test_team_gate_long_window_compare_service_rejects_formal_accounting_sandbox_root(tmp_path, monkeypatch) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        m,
        "_ensure_trading_days",
        lambda *, start_date, end_date: (_ for _ in ()).throw(AssertionError("must reject before generating")),
    )

    summary = m.generate_team_gate_long_window_compare_report(
        sandbox_root="runtime_data/accounting",
        months=1,
        end_date="2026-03-06",
    )

    assert summary.get("status") == "error"
    assert summary.get("reason") == "sandbox_root_points_to_formal_root"
    error = _mapping_or_empty(summary.get("error"))
    assert error.get("protected_root") == "formal_accounting_root"
    assert not (tmp_path / "runtime_data" / "accounting").exists()


def test_team_gate_long_window_compare_service_capability_profile_runs_fair25d_current_only(tmp_path, monkeypatch) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    monkeypatch.setattr(m, "_resolve_local_stock_daily_end_date", lambda: "2026-03-06")
    monkeypatch.setattr(
        m,
        "_ensure_trading_days",
        lambda *, start_date, end_date: ["2026-03-03", "2026-03-04", "2026-03-05", "2026-03-06"],
    )
    monkeypatch.setattr(m, "_migrate_snapshots_to_v2", lambda **kwargs: {"status": "ok"})
    monkeypatch.setattr(m, "_replay_stock_selection_history_for_days", lambda **kwargs: {"status": "ok", "days": len(kwargs.get("trading_days") or [])})
    plan_calls: list[dict[str, object]] = []
    def _fake_generate_per_trader_plans(**kwargs):
        plan_calls.append({"trader_types": list(kwargs.get("trader_types") or [])})
        return {"status": "ok", "written_days": 4}

    monkeypatch.setattr(m, "_generate_per_trader_plans", _fake_generate_per_trader_plans)
    window_calls: list[str] = []
    def _fake_generate_offline_eval_and_policy(**kwargs):
        window_calls.append(str(kwargs.get("window_end")))
        return tmp_path / "offline_eval_last.json", None

    monkeypatch.setattr(m, "_generate_offline_eval_and_policy", _fake_generate_offline_eval_and_policy)
    default_modes: list[str] = []

    def _fake_default_with_order(**kwargs):
        default_modes.append(str(kwargs.get("mode")))
        plan_path = Path(kwargs["plan_root_out"]) / "2026-03-06" / "trading_plan_final.json"
        _write_default_plan_with_order(plan_path)
        return {"status": "ok", "mode": kwargs.get("mode"), "counts": {"written": 1}}

    monkeypatch.setattr(m, "_generate_default_plans_for_days", _fake_default_with_order)

    def _fake_paper(**kwargs):
        out_path = Path(kwargs["out_path"])
        payload = {
            "status": "ok",
            "result": {
                "metrics_basic": {
                    "final_value": 101000.0,
                    "total_return": 0.01,
                    "sharpe_ratio": 1.2,
                    "max_drawdown": -0.03,
                    "trade_count": 12,
                },
                "execution_diagnostics": {
                    "cost": {"turnover": 0.2, "fees_total": 123.0, "slippage_cost_abs": 44.0},
                    "cash_utilization": {"avg_invested_ratio": 0.74},
                    "signals_window": {"avg_sum_target_position": 0.79},
                },
            },
        }
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return payload

    monkeypatch.setattr(m, "_paper_trading_replay", _fake_paper)

    summary = m.generate_team_gate_long_window_compare_report(
        sandbox_root=str(tmp_path / "sandbox"),
        months=1,
        end_date="2026-03-06",
        update_every_trading_days=2,
        warmup_trading_days=1,
        trader_types=["stable", "trend", "opportunistic"],
        request_purpose="opportunistic_held_add_c2",
        request_preset="opportunistic_held_add_c2",
    )

    assert summary.get("status") == "ok"
    assert plan_calls[0]["trader_types"] == ["opportunistic"]
    assert window_calls == ["2026-03-06"]
    assert default_modes == ["off"]
    results = _mapping_or_empty(summary.get("results"))
    execution_profile = _mapping_or_empty(results.get("execution_profile"))
    diff = _mapping_or_empty(results.get("diff"))
    off = _mapping_or_empty(results.get("off"))
    assert str(execution_profile.get("profile_name") or "") == "capability_validation"
    assert str(diff.get("compare_mode") or "") == "fair25d_current_only"
    assert str(off.get("status") or "") == "skipped_compare_not_requested"
    assert str(results.get("decision") or "") == "observe_fair25d_current_only"
    assert "fair25d 当前链路" in str(results.get("summary_headline") or "")


def test_team_gate_long_window_compare_service_supports_summary_only_partial(tmp_path, monkeypatch) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    monkeypatch.chdir(tmp_path)
    exp_root = tmp_path / "sandbox" / "runtime_data" / "experiments" / "team_gate_apply_18m"
    progress_dir = exp_root / "progress"
    snapshot_dir = exp_root / "stock_selection_history"
    plan_dir = exp_root / "reports" / "trader_plans_traders" / "2026-03-06"
    progress_dir.mkdir(parents=True, exist_ok=True)
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    plan_dir.mkdir(parents=True, exist_ok=True)
    (progress_dir / "01_replay_stock_selection_history.json").write_text(
        json.dumps({"stage": "replay_stock_selection_history", "generated_at": "2026-03-12T01:00:00Z", "result": {"counts": {"days": 4}, "status": "ok"}}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (snapshot_dir / "2026-03-06_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    (plan_dir / "trading_plan_opportunistic.json").write_text("{}", encoding="utf-8")

    summary = m.generate_team_gate_long_window_compare_report(
        sandbox_root=str(tmp_path / "sandbox"),
        end_date="2026-03-06",
        trader_types=["opportunistic"],
        mode="summary_only",
        reuse_existing_artifacts=True,
        request_preset="opportunistic_held_add_c2",
    )

    final_summary_path = exp_root / "final_summary.json"
    assert final_summary_path.exists()
    assert summary.get("status") == "partial"
    inputs = _mapping_or_empty(summary.get("inputs"))
    assert inputs.get("mode") == "summary_only"
    results = _mapping_or_empty(summary.get("results"))
    partial = _mapping_or_empty(results.get("summary_only"))
    assert partial.get("stock_selection_snapshot_count") == 1
    assert partial.get("trader_plan_file_count") == 1


def test_team_gate_long_window_compare_service_supports_decision_fast(tmp_path, monkeypatch) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    reports_dir = tmp_path / "reports" / "trader_plans" / "2026-03-07"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    (runtime_dir / "trading_plan_offline_eval_last.json").write_text(
        json.dumps(
            {
                "generated_at": "2026-03-12T01:00:00Z",
                "window_end": "2026-03-07",
                "results": {
                    "opportunistic__25": {
                        "window_end": "2026-03-07",
                        "plan_coverage_ratio": 1.0,
                        "candidate": {
                            "metrics": {
                                "success": True,
                                "total_return": 0.08,
                                "max_drawdown": -0.05,
                                "sharpe_ratio": 1.2,
                                "win_rate": 0.6,
                                "profit_factor": 1.5,
                            },
                            "execution_diagnostics": {"cost": {"turnover": 0.2}},
                        },
                        "baselines": {
                            "equal_weight": {
                                "metrics": {
                                    "success": True,
                                    "total_return": 0.03,
                                }
                            }
                        },
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (runtime_dir / "promotion_evidence_last.json").write_text(
        json.dumps(
            {
                "generated_at": "2026-03-12T01:10:00Z",
                "opportunistic_held_add_gate": {
                    "gate_decision": "defer",
                    "project_compare_status": "insufficient_compare_windows",
                    "project_compare_ready_windows": 2,
                    "project_compare_positive_delta_windows": 1,
                    "gate_headline": "机会席位 当前可继续观察",
                },
                "recommendation": {
                    "decision": "propose_pause_and_investigate",
                    "reason": "profitability_gate_failed",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (runtime_dir / "paper_trading_last.json").write_text(
        json.dumps(
            {
                "status": "ok",
                "window_end": "2026-03-07",
                "plan_coverage_ratio": 1.0,
                "result": {
                    "metrics_basic": {
                        "final_value": 108000.0,
                        "total_return": 0.08,
                        "sharpe_ratio": 1.3,
                        "max_drawdown": -0.06,
                        "trade_count": 12,
                    },
                    "execution_diagnostics": {
                        "cost": {"turnover": 0.2, "fees_total": 130.0, "slippage_cost_abs": 50.0},
                        "cash_utilization": {"avg_invested_ratio": 0.72},
                        "signals_window": {"avg_sum_target_position": 0.75},
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (reports_dir / "trading_plan_final.json").write_text(
        json.dumps(
            {
                "diagnostics": {
                    "phase25_verify_summary": {
                        "offline_eval_verify_summary": {
                            "by_trader": {
                                "opportunistic": {
                                    "business_readout": {
                                        "headline": "机会席位 在 60 交易日窗口内暂时跑赢 equal_weight",
                                        "note": "C2多窗=多窗口对照仍不足，但当前收益为正",
                                    }
                                }
                            }
                        }
                    }
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    summary = m.generate_team_gate_long_window_compare_report(
        sandbox_root=str(tmp_path / "sandbox"),
        end_date="2026-03-07",
        trader_types=["opportunistic"],
        mode="decision_fast",
        resume=True,
        reuse_existing_artifacts=True,
        request_id="req_fast_1",
        request_preset="opportunistic_held_add_c2",
        offline_eval_report_path=str(runtime_dir / "trading_plan_offline_eval_last.json"),
    )

    final_summary_path = tmp_path / "sandbox" / "runtime_data" / "experiments" / "team_gate_apply_18m" / "final_summary.json"
    assert final_summary_path.exists()
    assert summary.get("status") == "decision_fast"
    inputs = _mapping_or_empty(summary.get("inputs"))
    assert inputs.get("request_id") == "req_fast_1"
    assert inputs.get("mode") == "decision_fast"
    results = _mapping_or_empty(summary.get("results"))
    decision_fast = _mapping_or_empty(results.get("decision_fast"))
    assert decision_fast.get("focus_trader") == "opportunistic"
    assert decision_fast.get("recommendation") == "continue_observe"
    offline_eval_verify = _mapping_or_empty(decision_fast.get("offline_eval_verify"))
    business_readout = _mapping_or_empty(offline_eval_verify.get("business_readout"))
    phase25_by_trader = _mapping_or_empty(decision_fast.get("phase25_by_trader"))
    assert str(business_readout.get("headline") or "") == "机会席位 在 25 交易日窗口内暂时跑赢 equal_weight"
    assert str(phase25_by_trader.get("note") or "") == "C2多窗=多窗口对照仍不足，但当前收益为正"
    assert str(results.get("summary_headline") or "") == "机会席位 当前可继续观察"
    assert "C2多窗=多窗口对照仍不足，但当前收益为正" in str(results.get("summary_note") or "")
    assert str(results.get("decision") or "") == "continue_observe"
    promotion_compare = _mapping_or_empty(results.get("promotion_compare"))
    assert promotion_compare.get("project_compare_positive_delta_windows") == 1
    assert promotion_compare.get("project_compare_positive_windows") == 1


def test_team_gate_long_window_compare_service_resume_backfills_request_identity_on_existing_full_summary(tmp_path, monkeypatch) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    monkeypatch.chdir(tmp_path)
    sandbox = tmp_path / "sandbox"
    final_summary_path = sandbox / "runtime_data" / "experiments" / "team_gate_apply_18m" / "final_summary.json"
    final_summary_path.parent.mkdir(parents=True, exist_ok=True)
    final_summary_path.write_text(
        json.dumps(
            {
                "status": "ok",
                "inputs": {
                    "mode": "full_research",
                    "resume": False,
                    "reuse_existing_artifacts": False,
                    "request_id": None,
                    "request_source": None,
                    "request_purpose": None,
                    "request_preset": None,
                },
                "results": {"diff": {"total_return_delta": 0.01}},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    summary = m.generate_team_gate_long_window_compare_report(
        sandbox_root=str(sandbox),
        months=1,
        end_date="2026-03-07",
        update_every_trading_days=5,
        warmup_trading_days=20,
        trader_types=["opportunistic"],
        mode="full_research",
        resume=True,
        reuse_existing_artifacts=True,
        request_id="req_resume_1",
        request_source="cli:team_gate_long_window_compare:opportunistic_held_add_c2",
        request_purpose="opportunistic_held_add_c2",
        request_preset="opportunistic_held_add_c2",
    )

    inputs = _mapping_or_empty(summary.get("inputs"))
    assert inputs.get("request_id") == "req_resume_1"
    assert inputs.get("request_source") == "cli:team_gate_long_window_compare:opportunistic_held_add_c2"
    assert inputs.get("request_purpose") == "opportunistic_held_add_c2"
    assert inputs.get("request_preset") == "opportunistic_held_add_c2"


def test_team_gate_long_window_compare_service_resume_reuses_completed_stage_progress(tmp_path, monkeypatch) -> None:
    from zservices.trading import team_gate_long_window_compare_service as m

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        m,
        "_ensure_trading_days",
        lambda *, start_date, end_date: ["2026-03-05", "2026-03-06"],
    )

    sandbox = tmp_path / "sandbox"
    exp_root = sandbox / "runtime_data" / "experiments" / "team_gate_apply_18m"
    progress_dir = exp_root / "progress"
    snapshot_dir = exp_root / "stock_selection_history"
    backup_dir = exp_root / "snapshot_backups"
    trader_plan_dir = exp_root / "reports" / "trader_plans_traders"
    offline_eval_dir = exp_root / "runtime_data" / "offline_eval"
    paper_dir = exp_root / "runtime_data" / "paper"

    for day in ["2026-03-05", "2026-03-06"]:
        (snapshot_dir / f"{day}_stock_selection_by_trader.json").parent.mkdir(parents=True, exist_ok=True)
        (snapshot_dir / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
        (backup_dir / f"{day}_stock_selection_by_trader.json").parent.mkdir(parents=True, exist_ok=True)
        (backup_dir / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
        out_dir = trader_plan_dir / day
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "trading_plan_opportunistic.json").write_text("{}", encoding="utf-8")
        (out_dir / "trading_plan_held_add_experiment_opportunistic.json").write_text("{}", encoding="utf-8")

    replay_fp = m._fingerprint_payload(
        {
            "stage": "replay_stock_selection_history",
            "trading_days": ["2026-03-05", "2026-03-06"],
            "trader_types": ["opportunistic"],
            "snapshot_out_dir": str(snapshot_dir).replace("\\", "/"),
        }
    )
    migrate_fp = m._fingerprint_payload(
        {
            "stage": "migrate_snapshots_to_v2",
            "snapshot_count": 2,
            "snapshot_root": str(snapshot_dir).replace("\\", "/"),
        }
    )
    trader_fp = m._fingerprint_payload(
        {
            "stage": "generate_per_trader_plans",
            "trading_days": ["2026-03-05", "2026-03-06"],
            "trader_types": ["opportunistic"],
            "request_preset": "opportunistic_held_add_c2",
            "plan_root": str(trader_plan_dir).replace("\\", "/"),
        }
    )

    m._write_stage_progress(progress_dir / "01_replay_stock_selection_history.json", stage="replay_stock_selection_history", result={"status": "ok"}, stage_input_fingerprint=replay_fp)
    m._write_stage_progress(progress_dir / "02_migrate_snapshots_to_v2.json", stage="migrate_snapshots_to_v2", result={"status": "ok"}, stage_input_fingerprint=migrate_fp)
    m._write_stage_progress(progress_dir / "03_generate_per_trader_plans.json", stage="generate_per_trader_plans", result={"status": "ok"}, stage_input_fingerprint=trader_fp)

    offline_eval_dir.mkdir(parents=True, exist_ok=True)
    offline_last = offline_eval_dir / "trading_plan_offline_eval_last.json"
    offline_last.write_text("{}", encoding="utf-8")
    offline_fp = m._fingerprint_payload(
        {
            "stage": "generate_offline_eval_and_policy",
            "window_end": "2026-03-06",
            "trader_types": ["opportunistic"],
            "horizons": [5, 20, 60],
            "plan_root_traders": str(trader_plan_dir).replace("\\", "/"),
        }
    )
    m._write_stage_progress(
        progress_dir / "04_generate_offline_eval_and_policy_2026-03-06.json",
        stage="generate_offline_eval_and_policy",
        result={"window_end": "2026-03-06"},
        stage_input_fingerprint=offline_fp,
        artifact_summary={
            "offline_last_path": str(offline_last).replace("\\", "/"),
            "policy_last_path": None,
        },
    )

    def _fake_default(**kwargs):
        out_dir = Path(kwargs["plan_root_out"]) / "2026-03-06"
        out_dir.mkdir(parents=True, exist_ok=True)
        _write_default_plan_with_order(out_dir / "trading_plan_final.json")
        return {"status": "ok", "counts": {"written": 1}}

    monkeypatch.setattr(m, "_generate_default_plans_for_days", _fake_default)
    monkeypatch.setattr(m, "_replay_stock_selection_history_for_days", lambda **kwargs: (_ for _ in ()).throw(AssertionError("replay should be reused")))
    monkeypatch.setattr(m, "_migrate_snapshots_to_v2", lambda **kwargs: (_ for _ in ()).throw(AssertionError("migrate should be reused")))
    monkeypatch.setattr(m, "_generate_per_trader_plans", lambda **kwargs: (_ for _ in ()).throw(AssertionError("trader plans should be reused")))
    monkeypatch.setattr(m, "_generate_offline_eval_and_policy", lambda **kwargs: (_ for _ in ()).throw(AssertionError("offline_eval should be reused")))

    paper_dir.mkdir(parents=True, exist_ok=True)
    out_apply = paper_dir / "paper_apply.json"
    out_apply.write_text(json.dumps({"status": "ok", "result": {"metrics_basic": {"final_value": 101000.0, "total_return": 0.01, "max_drawdown": -0.01, "trade_count": 2}}}, ensure_ascii=False), encoding="utf-8")
    apply_fp = m._fingerprint_payload({"stage": "paper_trading_replay", "mode": "apply", "plan_root": str(exp_root / "reports" / "trader_plans_apply").replace("\\", "/"), "window_end": "2026-03-06", "horizon_trading_days": 2})
    m._write_stage_progress(progress_dir / "07_paper_trading_replay_apply.json", stage="paper_trading_replay", result={"status": "ok"}, stage_input_fingerprint=apply_fp, artifact_summary={"out_path": str(out_apply).replace("\\", "/")})
    monkeypatch.setattr(m, "_paper_trading_replay", lambda **kwargs: (_ for _ in ()).throw(AssertionError("paper replay should be reused")))

    summary = m.generate_team_gate_long_window_compare_report(
        sandbox_root=str(sandbox),
        months=1,
        end_date="2026-03-06",
        update_every_trading_days=5,
        warmup_trading_days=20,
        trader_types=["opportunistic"],
        mode="full_research",
        resume=True,
        reuse_existing_artifacts=True,
        request_preset="opportunistic_held_add_c2",
    )

    assert summary.get("status") == "ok"
    results = _mapping_or_empty(summary.get("results"))
    diff = _mapping_or_empty(results.get("diff"))
    progress = _mapping_or_empty(summary.get("progress"))
    replay_progress = _mapping_or_empty(progress.get("replay_stock_selection_history"))
    plan_progress = _mapping_or_empty(progress.get("generate_per_trader_plans"))
    assert diff.get("compare_mode") == "fair25d_current_only"
    assert replay_progress.get("reused_from_progress") is True
    assert plan_progress.get("reused_from_progress") is True
