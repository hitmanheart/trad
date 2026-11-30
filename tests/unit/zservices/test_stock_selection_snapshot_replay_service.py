"""Validate point-in-time stock-selection snapshot replay and alignment."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Protocol, TypeGuard, cast
from unittest.mock import Mock, call, patch

import pytest


class _ResearchPolicyGateConfigLike(Protocol):
    offline_eval_report_path: str
    offline_eval_horizon: int
    offline_eval_min_evidence_quality: float
    offline_eval_min_data_quality: float
    offline_eval_min_plan_coverage: float
    offline_eval_max_low_quality_traders: int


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
            "offline_eval_report_path",
            "offline_eval_horizon",
            "offline_eval_min_evidence_quality",
            "offline_eval_min_data_quality",
            "offline_eval_min_plan_coverage",
            "offline_eval_max_low_quality_traders",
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


def test_stock_selection_snapshot_replay_service_no_longer_imports_moe_weekly_compare_service() -> None:
    src = Path("zservices/trading/stock_selection_snapshot_replay_service.py").read_text(encoding="utf-8")
    assert "stock_selection_moe_weekly_compare_service" not in src


def test_pit_feature_input_issues_blocks_attribution_when_industry_snapshot_is_missing() -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    issues = m._pit_feature_input_issues(
        as_of_date="2026-07-17",
        trader_type="stable",
        diagnostics={
            "feature_cols": ["return_5d", "industry_code"],
            "stock_basic_snapshot": {"status": "missing", "path": ""},
        },
    )

    assert len(issues) == 1
    assert issues[0]["reason"] == "stock_basic_snapshot_missing_for_industry_code"
    assert m._pit_feature_input_issues(
        as_of_date="2026-07-20",
        trader_type="stable",
        diagnostics={
            "feature_cols": ["industry_code"],
            "stock_basic_snapshot": {"status": "ok", "path": "basic.csv"},
        },
    ) == []


def test_stock_selection_snapshot_replay_service_extracts_universe_from_stock_pool_dataframe() -> None:
    import pandas as pd

    from zservices.trading import stock_selection_snapshot_replay_service as m

    stock_pool = pd.DataFrame(
        {
            "ts_code": ["000001.SZ", "000002.SZ", "000001.SZ", ""],
            "symbol": ["000001", "000002", "000001", "000003"],
        }
    )

    assert m._symbols_from_stock_pool(stock_pool) == ["000001.SZ", "000002.SZ"]


def test_stock_selection_snapshot_replay_context_uses_injected_stock_pool_factory() -> None:
    import pandas as pd

    from zservices.trading import stock_selection_snapshot_replay_service as m

    stock_pool = pd.DataFrame({"ts_code": ["000001.SZ", "600000.SH"]})
    stock_pool_manager = Mock()
    stock_pool_manager.is_initialized = False
    stock_pool_manager.build_stock_pool.return_value = stock_pool
    stock_pool_factory = Mock()
    stock_pool_factory.get_stock_pool_manager.return_value = stock_pool_manager
    symbol_service = Mock()
    symbol_service.is_initialized = True
    symbol_service.get_stock_symbols.return_value = SimpleNamespace(symbols=["000001.SZ", "600000.SH"])
    local_data_manager = Mock()

    with (
        patch(
            "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
            return_value=local_data_manager,
        ) as local_getter,
        patch(
            "zinfra.persistence.unified_data_manager_factory.UnifiedDataManagerFactory.get_instance",
            side_effect=AssertionError("replay must not use the default manager"),
        ),
        patch("trad_data.stock_pool_factory.get_stock_pool_manager_factory") as global_getter,
    ):
        ctx = m._build_selection_runner_context(
            trace_id="unit-trace",
            symbol_service_provider=lambda: symbol_service,
            stock_pool_factory=stock_pool_factory,
        )

    assert ctx.data_manager is local_data_manager
    assert ctx.stock_pool_manager is stock_pool_manager
    assert ctx.stock_pool_by_as_of == {}
    assert ctx.stock_pool_source_by_as_of == {}
    stock_pool_factory.get_stock_pool_manager.assert_called_once_with(config_manager=None)
    stock_pool_manager.initialize.assert_called_once_with()
    stock_pool_manager.build_stock_pool.assert_not_called()
    stock_pool_manager.get_stock_pool.assert_not_called()
    symbol_service.get_stock_symbols.assert_not_called()
    local_getter.assert_called_once_with()
    global_getter.assert_not_called()


def test_stock_selection_snapshot_replay_reuses_stock_pool_only_within_replay_day() -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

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
    from zservices.trading import stock_selection_snapshot_replay_service as m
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
    from zservices.trading import candidate_generation_service, stock_selection_service, stock_selection_snapshot_replay_service as m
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

    def _load_config(
        base_config: Mapping[str, object], *, env_tag: str, **_kwargs: object
    ) -> tuple[dict[str, object], str]:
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
            selected_symbols=list(symbols[:20]),
            scores=[float(100 - index) for index in range(20)],
            ranked_symbols=list(symbols),
            ranked_scores=[float(100 - index) for index in range(len(symbols))],
            diagnostics={},
            used_moe=False,
        ),
    )
    monkeypatch.setattr(
        "zservices.preflight.local_data_coverage_service.classify_symbols_by_local_stock_daily_history_window",
        lambda *, symbols, window_end, calendar_lookback_days: {
            "status": "success",
            "excluded_symbols": [],
            "kept": list(symbols),
        },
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
    assert result["scores"] == [float(100 - index) for index in range(20)]
    assert result["ranked_symbols"] == symbols
    assert result["ranked_scores"] == [float(100 - index) for index in range(len(symbols))]
    assert result["ranked_score_schema_version"] == "v1_float_aligned"
    assert result["diagnostics"]["topk_policy"] == {
        "source": "model_version_contracts.STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK",
        "topk": 20,
        "effective_topk": 20,
        "selected_full": 25,
    }
    policy = result["diagnostics"]["candidate_generation"]["by_trader"]["opportunistic"]["policy"]
    assert policy["degraded"] is False
    assert policy["used_fields"] == loaded_config["per_trader"]["opportunistic"]["required_fields"]


def test_replay_execution_history_gate_matches_formal_ranked_fill(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.jobs.data_update_scheduler.scheduler_stock_selection import (
        _run_selection_for_traders,
    )
    from zservices.trading.stock_selection_service import (
        apply_execution_short_history_gate_to_ranked_symbols,
        build_execution_short_history_gate_policy,
    )

    def _classify(*, symbols, window_end, calendar_lookback_days):
        excluded = [str(symbols[0])] if symbols else []
        return {
            "status": "success",
            "excluded_symbols": excluded,
            "kept": [str(symbol) for symbol in symbols if str(symbol) not in excluded],
        }

    policy = build_execution_short_history_gate_policy(
        enabled=True,
        calendar_lookback_days=180,
    )
    selected, scores, diagnostics = apply_execution_short_history_gate_to_ranked_symbols(
        ranked_symbols=["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ"],
        ranked_scores=[4.0, 3.0, 2.0, 1.0],
        top_k=3,
        as_of_date="2026-08-14",
        policy=policy,
        classify_history_window=_classify,
    )

    assert selected == ["000002.SZ", "000003.SZ", "000004.SZ"]
    assert scores == [3.0, 2.0, 1.0]
    assert diagnostics["calendar_lookback_days"] == 180
    assert diagnostics["selected_excluded_short_history"] == 1

    monkeypatch.setattr(
        "zservices.preflight.local_data_coverage_service."
        "classify_symbols_by_local_stock_daily_history_window",
        _classify,
    )
    ranked_symbols = ["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ"]
    ranked_scores = [4.0, 3.0, 2.0, 1.0]
    by_trader, _shadow, _primary = _run_selection_for_traders(
        normalized_trader_types=["stable"],
        primary_trader_type="stable",
        universe=[f"X{index:04d}.SZ" for index in range(1201)],
        universe_source="stock_pool",
        candidate_universe_by_trader=None,
        challenger_candidate_universe_by_trader=None,
        selector=SimpleNamespace(),
        build_stock_selection_request=lambda **kwargs: kwargs,
        run_stock_selection=lambda *_args: SimpleNamespace(
            selected_symbols=ranked_symbols,
            scores=ranked_scores,
            diagnostics={},
            used_moe=False,
            trace_id="formal-fixture",
        ),
        as_of_date="2026-08-14",
        risk_profile="neutral",
        trace_id="formal-fixture",
        market_data=None,
        max_by_trader={},
        default_top_k=3,
        execution_short_history_calendar_lookback_days=180,
        enable_execution_short_history_filter=True,
    )
    formal = _mapping_or_empty(by_trader["stable"])
    assert formal["selected_symbols"] == selected
    assert formal["scores"] == scores
    assert _mapping_or_empty(formal["execution_history_gate"])[
        "contract_version"
    ] == diagnostics["contract_version"]


def test_shared_execution_history_gate_handles_disabled_and_shortfall() -> None:
    from zservices.trading.stock_selection_service import (
        apply_execution_short_history_gate_to_ranked_symbols,
        build_execution_short_history_gate_policy,
    )

    ranked_symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    ranked_scores = [3.0, 2.0, 1.0]
    disabled_policy = build_execution_short_history_gate_policy(
        enabled=False,
        calendar_lookback_days=180,
    )
    selected, scores, disabled_diagnostics = (
        apply_execution_short_history_gate_to_ranked_symbols(
            ranked_symbols=ranked_symbols,
            ranked_scores=ranked_scores,
            top_k=2,
            as_of_date="2026-08-14",
            policy=disabled_policy,
            classify_history_window=None,
        )
    )
    assert selected == ranked_symbols[:2]
    assert scores == ranked_scores[:2]
    assert disabled_diagnostics["enabled"] is False
    assert disabled_diagnostics["fill_iterations"] == 0

    enabled_policy = build_execution_short_history_gate_policy(
        enabled=True,
        calendar_lookback_days=180,
    )
    selected, scores, shortfall_diagnostics = (
        apply_execution_short_history_gate_to_ranked_symbols(
            ranked_symbols=ranked_symbols,
            ranked_scores=ranked_scores,
            top_k=3,
            as_of_date="2026-08-14",
            policy=enabled_policy,
            classify_history_window=lambda **_kwargs: {
                "status": "success",
                "excluded_symbols": ["000001.SZ", "000003.SZ"],
            },
        )
    )
    assert selected == ["000002.SZ"]
    assert scores == [2.0]
    assert shortfall_diagnostics["fill_status"] == "shortfall"


def test_replay_selector_lineage_uses_loaded_registry_metadata() -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    lineage = m._selector_lineage_from_context(
        SimpleNamespace(
            selector_config={
                "feature_set_version": "features_v11_1",
                "feature_set_version_by_trader": {"stable": "features_stable"},
                "feature_scope_by_trader": {"stable": "stable_scope"},
                "price_adjustment_semantics_by_trader": {"stable": "raw_ohlcv_v1"},
                "price_input_identity_by_trader": {"stable": {"digest": "abc"}},
                "manifest_path": "runtime_data/selector/manifest.json",
            }
        )
    )

    assert lineage["feature_set_version"] == "features_v11_1"
    assert lineage["feature_set_version_by_trader"] == {"stable": "features_stable"}
    assert lineage["price_adjustment_semantics_by_trader"] == {"stable": "raw_ohlcv_v1"}
    assert lineage["stock_selector_manifest_path"].endswith("manifest.json")
    assert lineage["selector_replay_identity"]["status"] == "blocked"


def test_replay_selector_lineage_accepts_prefixed_runtime_config() -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    lineage = m._selector_lineage_from_context(
        SimpleNamespace(
            selector_config={
                "lgbm_ranker_feature_set_version": "features_v12_adjusted",
                "lgbm_ranker_feature_set_version_by_trader": {"stable": "features_stable"},
                "lgbm_ranker_price_adjustment_semantics_by_trader": {
                    "stable": "raw_ohlc_times_same_day_adj_factor_v1"
                },
                "lgbm_ranker_price_input_identity_by_trader": {
                    "stable": {"identity_scope": "daily_snapshot_sha256_v1"}
                },
                "manifest_path": "runtime_data/selector/prefixed_manifest.json",
            }
        )
    )

    assert lineage["feature_set_version"] == "features_v12_adjusted"
    assert lineage["feature_set_version_by_trader"] == {"stable": "features_stable"}
    assert lineage["price_adjustment_semantics_by_trader"] == {
        "stable": "raw_ohlc_times_same_day_adj_factor_v1"
    }
    assert lineage["price_input_identity_by_trader"] == {
        "stable": {"identity_scope": "daily_snapshot_sha256_v1"}
    }


def test_replay_selector_lineage_freezes_candidate_generation_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m
    from zservices.training import rl_training_runtime_data

    manifest_path = tmp_path / "selector_manifest.json"
    manifest_path.write_text("{}\n", encoding="utf-8")
    model_paths = {}
    for trader in ("stable", "trend", "opportunistic", "explorer"):
        model_path = tmp_path / f"{trader}.pkl"
        model_path.write_bytes(trader.encode("ascii"))
        model_paths[trader] = str(model_path)

    lineage = m._selector_lineage_from_context(
        SimpleNamespace(
            selector_version_id="selector-v1",
            selector_config={
                "lgbm_ranker_model_paths": model_paths,
                "manifest_path": str(manifest_path),
            },
            candidate_generation_config_override={
                "config_version_id": "candidate-v1",
                "max_candidates": 28,
            },
        )
    )

    identity = lineage["selector_replay_identity"]
    assert identity["status"] == "ready"
    assert identity["candidate_generation_version_id"] == "candidate-v1"
    assert identity["candidate_generation_config"] == {
        "config_version_id": "candidate-v1",
        "max_candidates": 28,
    }
    assert identity["candidate_generation_config_digest"] == (
        m.calculate_stock_selection_replay_fingerprint(
            {"config_version_id": "candidate-v1", "max_candidates": 28}
        )
    )

    def reject_current_registry(*args: object, **kwargs: object) -> None:
        raise AssertionError("complete frozen identity must not read current registry")

    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        reject_current_registry,
    )
    monkeypatch.setattr(
        "zservices.trading.candidate_generation_config.index_service.load_effective_candidate_generation_config",
        reject_current_registry,
    )
    assert rl_training_runtime_data._build_selector_replay_identity(
        runtime_dir=tmp_path / "runtime_data",
        candidate_snapshot_facts={"selector_replay_identity": identity},
        required_traders=list(model_paths),
    ) == identity


def test_stock_selection_snapshot_replay_service_replay_writes_snapshots_without_moe_service(tmp_path, monkeypatch) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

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
            "ranked_symbols": ["000001.SZ", "000002.SZ", "000003.SZ"],
            "ranked_scores": [0.9, 0.8, 0.7],
            "ranked_score_schema_version": "v1_float_aligned",
            "diagnostics": {
                "topk_policy": {"topk": 2},
                "candidate_generation": {
                    "config": {"config_version_id": "cg_test_v1"},
                },
            },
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
    res = m.replay_stock_selection_history_for_days(
        trading_days=["2026-03-05", "2026-03-06"],
        trader_types=["stable", "trend"],
        snapshot_out_dir=snapshot_dir,
        overwrite=False,
        progress_path=progress_path,
        symbol_service_provider=lambda: Mock(),
        stage_input_fingerprint="fp_snapshot_replay",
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
    assert payload.get("candidate_generation_version_id") == "cg_test_v1"
    assert payload.get("candidate_generation_version_ids") == ["cg_test_v1"]
    assert set((payload.get("stock_selection_by_trader") or {}).keys()) == {"stable", "trend"}
    stable_payload = (payload.get("stock_selection_by_trader") or {}).get("stable") or {}
    assert stable_payload.get("scores") == [0.9, 0.8]
    assert stable_payload.get("score_schema_version") == "v2_float_aligned"
    assert stable_payload.get("ranked_symbols") == ["000001.SZ", "000002.SZ", "000003.SZ"]
    assert stable_payload.get("ranked_scores") == [0.9, 0.8, 0.7]
    assert stable_payload.get("ranked_score_schema_version") == "v1_float_aligned"
    assert payload.get("candidate_universe") == ["000001.SZ", "000002.SZ", "000003.SZ"]
    assert payload.get("universe_exclusions", {}).get("status") == "by_trader"
    progress = json.loads(progress_path.read_text(encoding="utf-8"))
    assert progress.get("stage") == "replay_stock_selection_history"
    assert progress.get("stage_input_fingerprint") == "fp_snapshot_replay"


def test_replay_does_not_write_partial_snapshot_when_candidate_generation_is_degraded(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    monkeypatch.setattr(
        m,
        "_build_selection_runner_context",
        lambda **_kwargs: SimpleNamespace(selector_version_id="selector_current"),
    )

    def _fake_run_sl_selection(**kwargs: object) -> dict[str, object]:
        return {
            "success": True,
            "trace_id": "trace",
            "selected_symbols": ["000001.SZ"],
            "scores": [0.9],
            "diagnostics": {
                "candidate_generation": {
                    "config": {"config_version_id": "cg_test_v1"},
                    "per_trader": {
                        "trend": {
                            "policy": {
                                "degraded": True,
                                "degrade_reason": "missing_column_for_weight:energy_confirm_uptrend",
                            }
                        }
                    },
                }
            },
            "candidate_pool_source": "historical_stock_pool_v1_replay_adapter",
            "candidate_universe_source": "stock_pool_as_of_symbols",
            "candidate_universe": ["000001.SZ"],
            "candidate_universe_tradable": ["000001.SZ"],
        }

    monkeypatch.setattr(m, "_run_sl_selection", _fake_run_sl_selection)
    snapshot_dir = tmp_path / "degraded_snapshots"
    result = m.replay_stock_selection_history_for_days(
        trading_days=["2026-08-25"],
        trader_types=["trend"],
        snapshot_out_dir=snapshot_dir,
        overwrite=False,
        progress_path=snapshot_dir / "progress.json",
        symbol_service_provider=lambda: Mock(),
    )

    assert result["success"] is False
    assert result["failed_days"] == 1
    assert _mapping_or_empty(result.get("written")).get("sl") == 0
    assert not (snapshot_dir / "2026-08-25_stock_selection_by_trader.json").exists()
    errors = result.get("errors")
    assert isinstance(errors, list)
    assert errors[0]["error"] == "candidate_generation_degraded_for_replay"


def test_replay_rejects_invalid_complete_rank_trace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    monkeypatch.setattr(
        m,
        "_build_selection_runner_context",
        lambda **_kwargs: SimpleNamespace(selector_version_id="selector_current"),
    )

    def _fake_run_sl_selection(**_kwargs: object) -> dict[str, object]:
        return {
            "success": True,
            "trace_id": "trace",
            "selected_symbols": ["000001.SZ"],
            "scores": [0.9],
            "ranked_symbols": ["000001.SZ", "000001.SZ"],
            "ranked_scores": [0.9, 0.8],
            "diagnostics": {},
            "candidate_pool_source": "historical_stock_pool_v1_replay_adapter",
            "candidate_universe_source": "stock_pool_as_of_symbols",
            "candidate_universe": ["000001.SZ"],
            "candidate_universe_tradable": ["000001.SZ"],
        }

    monkeypatch.setattr(m, "_run_sl_selection", _fake_run_sl_selection)
    snapshot_dir = tmp_path / "invalid_rank_trace"
    result = m.replay_stock_selection_history_for_days(
        trading_days=["2026-08-25"],
        trader_types=["stable"],
        snapshot_out_dir=snapshot_dir,
        overwrite=False,
        progress_path=snapshot_dir / "progress.json",
        symbol_service_provider=lambda: Mock(),
    )

    assert result["success"] is False
    assert result["failed_days"] == 1
    assert _mapping_or_empty(result.get("written")).get("sl") == 0
    assert not (snapshot_dir / "2026-08-25_stock_selection_by_trader.json").exists()
    errors = result.get("errors")
    assert isinstance(errors, list)
    assert errors[0]["error"] == "invalid_complete_rank_trace"


def test_replay_stock_selection_history_records_research_candidate_limits(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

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
    identity = {
        "alignment_mode": "research-compare",
        "trading_days": ["2026-07-01"],
        "trader_types": ["trend"],
        "max_candidates_by_trader": {"trend": 400},
    }
    result = m.replay_stock_selection_history_for_days(
        trading_days=["2026-07-01"],
        trader_types=["trend"],
        snapshot_out_dir=snapshot_dir,
        overwrite=False,
        progress_path=snapshot_dir / "progress.json",
        symbol_service_provider=lambda: Mock(),
        max_candidates_by_trader={"trend": 400},
        replay_request_identity=identity,
    )

    assert result["success"] is True
    payload = json.loads(
        (snapshot_dir / "2026-07-01_stock_selection_by_trader.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["replay"]["max_candidates_by_trader"] == {"trend": 400}
    assert payload["stock_selection_by_trader"]["trend"]["candidate_limit_requested"] == 400


def test_replay_stock_selection_history_persists_style_fit_research_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    identity = {
        "schema_version": "style_fit_selector_replay_identity_v2",
        "alignment_mode": "research-compare",
        "experiment_arm": "candidate_v2",
        "selector_market_env_model_version_ids": {"stable": "market_env_v1"},
        "lgbm_models": {"stable": {"sha256": "lgbm"}},
        "style_fit_models": {"stable": {"sha256": "style"}},
        "style_fit_formal_blend_weight": 0.1,
    }
    metadata = {
        "style_fit_source_mode": "supervised",
        "style_fit_shadow_version_id": "supervised_shadow::candidate_v2",
        "style_fit_shadow_label_version": "style_fit_shadow_label_trader_aligned_v1",
        "style_fit_shadow_artifact_path": "runtime_data/research/candidate.json",
        "style_fit_shadow_trained_at": "2026-08-20T22:00:00+08:00",
        "style_fit_shadow_status": "supervised_shadow_trained",
    }
    identity["style_fit_shadow_metadata_digest"] = m.calculate_stock_selection_replay_fingerprint(
        metadata
    )
    captured_context: dict[str, object] = {}

    def _fake_context(**kwargs: object) -> SimpleNamespace:
        captured_context.update(kwargs)
        return SimpleNamespace(selector_version_id="selector_current")

    monkeypatch.setattr(m, "_build_selection_runner_context", _fake_context)
    monkeypatch.setattr(
        m,
        "_run_sl_selection",
        lambda **_kwargs: {
            "success": True,
            "trace_id": "trace",
            "selected_symbols": ["000001.SZ"],
            "scores": [0.9],
            "diagnostics": {
                "market_env_daily_facts": {
                    "status": "ready",
                    "model_version_id": "market_env_v1",
                }
            },
            "candidate_pool_source": "historical_stock_pool_v1_replay_adapter",
            "candidate_universe_source": "stock_pool_as_of_symbols",
            "candidate_universe": ["000001.SZ"],
            "candidate_universe_tradable": ["000001.SZ"],
        },
    )
    snapshot_dir = tmp_path / "research" / "candidate_v2"
    progress_path = snapshot_dir / "progress.json"
    fingerprint = m.calculate_stock_selection_replay_fingerprint(identity)

    result = m.replay_stock_selection_history_for_days(
        trading_days=["2026-08-19"],
        trader_types=["stable"],
        snapshot_out_dir=snapshot_dir,
        overwrite=False,
        progress_path=progress_path,
        symbol_service_provider=lambda: Mock(),
        stage_input_fingerprint=fingerprint,
        selector_config_override={
            "lgbm_ranker_market_env_model_version_ids": {
                "stable": "market_env_v1"
            }
        },
        style_fit_shadow_metadata_override=metadata,
        style_fit_formal_blend_weight_override=0.10,
        replay_request_identity=identity,
    )

    snapshot = json.loads(
        (snapshot_dir / "2026-08-19_stock_selection_by_trader.json").read_text(
            encoding="utf-8"
        )
    )
    progress = json.loads(progress_path.read_text(encoding="utf-8"))
    assert result["replay_request_identity"] == identity
    assert result["replay_request_fingerprint"] == fingerprint
    assert snapshot["replay"]["request_identity"] == identity
    assert snapshot["replay"]["request_fingerprint"] == fingerprint
    assert progress["result"]["replay_request_identity"] == identity
    assert progress["stage_input_fingerprint"] == fingerprint
    assert captured_context["style_fit_shadow_metadata_override"] == metadata
    assert captured_context["style_fit_formal_blend_weight_override"] == 0.10


def test_replay_stock_selection_history_rejects_market_env_identity_config_mismatch(
    tmp_path: Path,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    with pytest.raises(
        ValueError,
        match="selector_research_market_env_identity_config_mismatch",
    ):
        m.replay_stock_selection_history_for_days(
            trading_days=["2026-08-19"],
            trader_types=["stable"],
            snapshot_out_dir=tmp_path / "research" / "candidate_v2",
            overwrite=False,
            progress_path=None,
            symbol_service_provider=lambda: Mock(),
            selector_config_override={
                "lgbm_ranker_market_env_model_version_ids": {
                    "stable": "market_env_config_v2"
                }
            },
            replay_request_identity={
                "selector_market_env_model_version_ids": {
                    "stable": "market_env_identity_v1"
                }
            },
        )


def test_replay_stock_selection_history_does_not_write_runtime_market_env_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    monkeypatch.setattr(
        m,
        "_build_selection_runner_context",
        lambda **_kwargs: SimpleNamespace(selector_version_id="selector_frozen"),
    )
    monkeypatch.setattr(
        m,
        "_run_sl_selection",
        lambda **_kwargs: {
            "success": True,
            "trace_id": "trace",
            "selected_symbols": ["000001.SZ"],
            "scores": [0.9],
            "diagnostics": {
                "market_env_daily_facts": {
                    "status": "ready",
                    "model_version_id": "market_env_runtime_wrong",
                }
            },
            "candidate_pool_source": "historical_stock_pool_v1_replay_adapter",
            "candidate_universe_source": "stock_pool_as_of_symbols",
            "candidate_universe": ["000001.SZ"],
            "candidate_universe_tradable": ["000001.SZ"],
        },
    )
    snapshot_dir = tmp_path / "research" / "candidate_v2"
    bindings = {"stable": "market_env_expected_v1"}

    result = m.replay_stock_selection_history_for_days(
        trading_days=["2026-08-19"],
        trader_types=["stable"],
        snapshot_out_dir=snapshot_dir,
        overwrite=False,
        progress_path=snapshot_dir / "progress.json",
        symbol_service_provider=lambda: Mock(),
        selector_config_override={
            "lgbm_ranker_market_env_model_version_ids": bindings
        },
        replay_request_identity={
            "selector_market_env_model_version_ids": bindings
        },
    )

    assert result["failed_days"] == 1
    assert result["written"] == {"sl": 0, "moe_shadow": 0}
    assert result["errors"][0]["error"] == (
        "selector_research_market_env_runtime_binding_mismatch"
    )
    assert not (
        snapshot_dir / "2026-08-19_stock_selection_by_trader.json"
    ).exists()


def test_replay_stock_selection_history_rejects_style_fit_override_on_formal_root() -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    with pytest.raises(
        ValueError,
        match="research_compare_requires_isolated_snapshot_root",
    ):
        m.replay_stock_selection_history_for_days(
            trading_days=["2026-08-19"],
            trader_types=["stable"],
            snapshot_out_dir=Path("runtime_data/stock_selection_history"),
            overwrite=False,
            progress_path=None,
            symbol_service_provider=lambda: Mock(),
            style_fit_shadow_metadata_override={},
            style_fit_formal_blend_weight_override=0.10,
            replay_request_identity={"alignment_mode": "research-compare"},
        )


def test_replay_stock_selection_history_rejects_incomplete_style_fit_metadata(
    tmp_path: Path,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    with pytest.raises(
        ValueError,
        match="style_fit_research_override_metadata_missing",
    ):
        m.replay_stock_selection_history_for_days(
            trading_days=["2026-08-19"],
            trader_types=["stable"],
            snapshot_out_dir=tmp_path / "research" / "candidate_v2",
            overwrite=False,
            progress_path=None,
            symbol_service_provider=lambda: Mock(),
            style_fit_shadow_metadata_override={"style_fit_source_mode": "supervised"},
            style_fit_formal_blend_weight_override=0.10,
            replay_request_identity={"alignment_mode": "research-compare"},
        )


def test_validate_stock_selection_snapshot_time_alignment_rejects_legacy_snapshot(tmp_path: Path) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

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
    from zservices.trading import stock_selection_snapshot_replay_service as m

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


def test_validate_stock_selection_snapshot_time_alignment_scopes_current_identity_to_required_dates(
    tmp_path: Path,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    snapshot_root = tmp_path / "scoped_snapshots"
    snapshot_root.mkdir()
    valid_payload = {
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
    }
    (snapshot_root / "2026-03-05_stock_selection_by_trader.json").write_text(
        json.dumps(valid_payload, ensure_ascii=False), encoding="utf-8"
    )
    (snapshot_root / "2026-03-06_stock_selection_by_trader.json").write_text(
        json.dumps({"as_of_date": "2026-03-06"}, ensure_ascii=False), encoding="utf-8"
    )

    result = m.validate_stock_selection_snapshot_time_alignment(
        snapshot_root=snapshot_root,
        required_as_of_dates=["2026-03-05"],
    )

    assert result["status"] == "ok"


def test_validate_stock_selection_snapshot_time_alignment_reports_invalid_pool_before_activation(
    tmp_path: Path,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    snapshot_root = tmp_path / "pre_activation_snapshots"
    snapshot_root.mkdir()
    (snapshot_root / "2026-08-09_stock_selection_by_trader.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-08-09",
                "stock_selector_version_id": "selector-current",
                "stock_selection_by_trader": {},
            }
        ),
        encoding="utf-8",
    )

    result = m.validate_stock_selection_snapshot_time_alignment(
        snapshot_root=snapshot_root,
        current_selector_activation={
            "status": "ok",
            "version_id": "selector-current",
            "registry_updated_at": "2026-08-09T17:00:31",
            "plan_dates_must_be_strictly_after": "2026-08-09",
            "model_path_by_trader": {},
        },
    )

    assert result["status"] == "rejected"
    assert result["reason"] == "candidate_pool_time_alignment_invalid"
    assert result["invalid_dates"] == ["2026-08-09"]


def test_validate_stock_selection_snapshot_time_alignment_rejects_legacy_k3_topk(tmp_path: Path) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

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
    from zservices.trading import stock_selection_snapshot_replay_service as m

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


def _write_selector_receipt_fixture(
    root: Path, *, include_extended_column: bool = True, day: str = "20260825"
) -> None:
    from zservices.data.stock_behavior_runtime import (
        STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS,
        STOCK_BEHAVIOR_FEATURE_VERSION,
        STOCK_BEHAVIOR_SCHEMA_VERSION,
    )

    files = {
        ".trad_snapshot_generation.json": json.dumps(
            {
                "schema_version": "trad_data_snapshot_generation_v1",
                "status": "ready",
                "generation_id": "fixture-generation",
                "required_end_ymd": day,
            }
        ),
        "trading_calendar.csv": "cal_date,is_open\n20260825,1\n",
        f"raw/stock/stock_daily/daily/{day}_stock_daily.csv": (
            "trade_date,symbol,open,high,low,close,volume,amount\n"
            "20260825,000001.SZ,10,11,9,10.5,100,1000\n"
        ),
        f"raw/index/daily/{day}_index_daily.csv": (
            "trade_date,symbol,open,high,low,close\n"
            "20260825,000001.SH,10,11,9,10.5\n"
        ),
        f"raw/stock/share_capital/daily/{day}_share_capital.csv": (
            "symbol,float_market_value\n000001.SZ,100000\n"
        ),
        f"raw/stock/adj_factor/daily/{day}_adj_factor.csv": (
            "symbol,date,adj_factor\n000001.SZ,20260825,1.0\n"
        ),
        f"raw/stock/stk_limit/daily/{day}_stk_limit.csv": (
            "symbol,date,up_limit,down_limit\n000001.SZ,20260825,11,9\n"
        ),
        f"raw/stock/suspend/daily/{day}_suspend.csv": (
            "symbol,date,suspend_timing\n000001.SZ,20260825,\n"
        ),
        f"derived/stock_behavior/manifest/{day}_stock_behavior_manifest.json": json.dumps(
            {
                "status": "ready",
                "schema_version": STOCK_BEHAVIOR_SCHEMA_VERSION,
                "feature_version": STOCK_BEHAVIOR_FEATURE_VERSION,
                "trade_date": day,
            }
        ),
    }
    behavior_columns = [
        "trade_date",
        "symbol",
        "feature_version",
        *STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS,
    ]
    if not include_extended_column:
        behavior_columns.remove(STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS[-1])
    files[f"derived/stock_behavior/daily/{day}_stock_behavior.csv"] = (
        ",".join(behavior_columns) + "\n"
    )
    for relative_path, content in files.items():
        path = root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def test_selector_replay_input_receipt_requires_generation_and_stock_behavior_schema(
    tmp_path: Path,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    _write_selector_receipt_fixture(tmp_path)
    ready = m.build_stock_selection_replay_input_receipt(
        unified_root=tmp_path,
        trading_days=["2026-08-25"],
    )
    assert ready["status"] == "ready"

    (tmp_path / "derived/stock_behavior/daily/20260825_stock_behavior.csv").unlink()
    missing = m.build_stock_selection_replay_input_receipt(
        unified_root=tmp_path,
        trading_days=["2026-08-25"],
    )
    assert missing["status"] == "not_ready"
    assert any(
        issue.get("reason") == "snapshot_input_file_missing"
        for issue in missing["issues"]
        if isinstance(issue, dict)
    )

    _write_selector_receipt_fixture(tmp_path, include_extended_column=False)
    invalid_schema = m.build_stock_selection_replay_input_receipt(
        unified_root=tmp_path,
        trading_days=["2026-08-25"],
    )
    assert invalid_schema["status"] == "not_ready"
    assert any(
        issue.get("reason") == "snapshot_input_columns_missing"
        for issue in invalid_schema["issues"]
        if isinstance(issue, dict)
    )

    _write_selector_receipt_fixture(tmp_path)
    marker_path = tmp_path / ".trad_snapshot_generation.json"
    marker = json.loads(marker_path.read_text(encoding="utf-8"))
    marker["required_end_ymd"] = "20260822"
    marker_path.write_text(json.dumps(marker), encoding="utf-8")
    stale_generation = m.build_stock_selection_replay_input_receipt(
        unified_root=tmp_path,
        trading_days=["2026-08-25"],
    )
    assert stale_generation["status"] == "not_ready"
    assert any(
        issue.get("reason")
        == "snapshot_generation_coverage_before_replay_end"
        for issue in stale_generation["issues"]
        if isinstance(issue, dict)
    )


def test_selector_replay_receipt_freezes_only_pre_cutoff_margin_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import hashlib

    from zservices.jobs.data_update_scheduler import defaults
    from zservices.trading import stock_selection_snapshot_replay_service as m

    days = ["2026-08-25", "2026-08-26"]
    unified = tmp_path / "unified"
    history = tmp_path / "history"
    history.mkdir()
    monkeypatch.setattr(defaults, "resolve_history_dir", lambda: str(history))
    date_index = {}
    margin_dir = unified / "raw/stock/margin/daily"
    margin_dir.mkdir(parents=True)
    data = b"symbol,trade_date,margin_balance,margin_buy\n000001.SZ,20260825,100,10\n"
    for day in days:
        ymd = day.replace("-", "")
        _write_selector_receipt_fixture(unified, day=ymd)
        workflow_id = f"daily_workflow_{ymd}"
        task_id = f"{workflow_id}_selection"
        (history / f"{task_id}.json").write_text(json.dumps({
            "task_id": task_id,
            "task_type": "stock_selection",
            "status": "completed",
            "started_at": f"{day}T20:00:00",
            "completed_at": f"{day}T20:07:00",
            "metadata": {"workflow_id": workflow_id, "as_of_date": day},
        }), encoding="utf-8")
        (margin_dir / f"{ymd}_margin.csv").write_bytes(data.replace(b"20260825", ymd.encode()))
        date_index[ymd] = {"file_path": f"stock/margin/daily/{ymd}_margin.csv"}

    # The first publication occurred at the first cutoff, but before the second.
    date_index["20260825"]["snapshot_publication"] = {
        "sha256": hashlib.sha256(data).hexdigest(),
        "committed_at_utc": "2026-08-25T12:00:00Z",
    }
    metadata = unified / "metadata/margin.meta.json"
    metadata.parent.mkdir()
    metadata.write_text(json.dumps({"date_index": date_index}), encoding="utf-8")
    frozen: dict[str, dict[str, bytes | None]] = {}
    receipt = m.build_stock_selection_replay_input_receipt(
        unified_root=unified, trading_days=days, _frozen_margin_bytes=frozen,
    )
    assert receipt["status"] == "ready"
    decisions = receipt["margin_point_in_time"]
    assert decisions[days[0]]["cutoff_utc"] == "2026-08-25T12:00:00+00:00"
    assert decisions[days[0]]["files"]["20260825"]["reason"] == "publication_after_cutoff"
    assert decisions[days[1]]["files"]["20260826"]["reason"] == "publication_unavailable"
    assert frozen == {
        "20260825": {"20260825": None},
        "20260826": {"20260825": data, "20260826": None},
    }
    repeated = m.build_stock_selection_replay_input_receipt(unified_root=unified, trading_days=days)
    assert repeated["content_digest"] == receipt["content_digest"]

    (margin_dir / "20260825_margin.csv").write_bytes(data.replace(b",100,", b",999,"))
    changed = m.build_stock_selection_replay_input_receipt(unified_root=unified, trading_days=days)
    assert changed["content_digest"] != receipt["content_digest"]
    assert changed["margin_point_in_time"][days[1]]["files"]["20260825"]["reason"] == (
        "publication_content_unavailable"
    )
    assert frozen["20260826"]["20260825"] == data
    assert "margin_point_in_time_unavailable" in m._replay_request_qualification(
        {"trad_data_input_receipt": receipt}
    )["missing_fields"]


def test_selector_replay_receipt_reads_common_margin_evidence_from_formal_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import hashlib

    from zservices.jobs.data_update_scheduler import defaults
    from zservices.trading import stock_selection_snapshot_replay_service as m

    day, ymd, previous = "2026-08-25", "20260825", "20260824"
    runtime = tmp_path / "runtime_data"
    history = tmp_path / "history"
    history.mkdir()
    monkeypatch.setattr(defaults, "resolve_history_dir", lambda: str(history))
    unified = tmp_path / "unified"
    _write_selector_receipt_fixture(unified, day=previous)
    _write_selector_receipt_fixture(unified, day=ymd)
    margin_dir = unified / "raw/stock/margin/daily"
    margin_dir.mkdir(parents=True)
    content = b"symbol,margin_balance,margin_buy\n000001.SZ,100,10\n"
    path = margin_dir / f"{previous}_margin.csv"
    path.write_bytes(content)
    # The current file became available only after the original read.
    (margin_dir / f"{ymd}_margin.csv").write_bytes(content)
    archive = runtime / f"stock_selection_history/{day}_stock_selection_by_trader.json"
    archive.parent.mkdir(parents=True)
    workflow = f"daily_workflow_{ymd}"
    task_id = f"{workflow}_selection"
    (history / f"{task_id}.json").write_text(json.dumps({
        "task_id": task_id, "task_type": "stock_selection", "status": "completed",
        "started_at": f"{day}T20:00:00", "completed_at": f"{day}T20:07:00",
        "metadata": {
            "workflow_id": workflow, "as_of_date": day,
            "stock_selection_snapshot_paths": {"runtime_history": str(archive), "latest_updated": "true"},
        },
    }), encoding="utf-8")

    def write_snapshot(*, trend_status: str = "missing", trace: str = "formal-trace") -> None:
        by_trader = {}
        for seat in ("stable", "trend", "opportunistic", "explorer"):
            read_at_utc = f"{day}T12:01:00+00:00"
            reads = [
                {"file_trade_date": previous, "purpose": "buy_history", "status": "read",
                 "sha256": hashlib.sha256(content).hexdigest(), "read_at_utc": read_at_utc},
                {"file_trade_date": ymd, "purpose": "buy_history", "status": "missing", "read_at_utc": read_at_utc},
                {"file_trade_date": ymd, "purpose": "balance", "status": trend_status if seat == "trend" else "missing",
                 "read_at_utc": read_at_utc},
            ]
            by_trader[seat] = {"trace_id": trace, "diagnostics": {"margin_input_reads": reads}}
        archive.write_text(json.dumps({
            "as_of_date": day, "snapshot_schema_version": "v2", "trace_id": trace,
            "stock_selection_by_trader": by_trader,
        }), encoding="utf-8")

    def read_receipt() -> tuple[dict[str, object], dict[str, dict[str, bytes | None]]]:
        frozen: dict[str, dict[str, bytes | None]] = {}
        receipt = m.build_stock_selection_replay_input_receipt(
            unified_root=unified, trading_days=[day], runtime_root=runtime, _frozen_margin_bytes=frozen,
        )
        return receipt, frozen

    write_snapshot()
    receipt, frozen = read_receipt()
    assert receipt["status"] == "ready"
    assert frozen == {ymd: {previous: content, ymd: None}}
    rows = receipt["margin_point_in_time"][day]["files"]
    assert rows[ymd]["status"] == "observed_missing"
    assert rows[ymd]["selection_task_id"] == task_id
    assert rows[previous]["status"] == "available"
    assert "margin_point_in_time_unavailable" not in m._replay_request_qualification(
        {"trad_data_input_receipt": receipt}
    )["missing_fields"]

    write_snapshot(trend_status="read_error")
    conflict, _ = read_receipt()
    assert conflict["margin_point_in_time"][day]["files"][ymd]["reason"] == "formal_read_evidence_unavailable"
    assert conflict["content_digest"] != receipt["content_digest"]
    write_snapshot(trace=f"startup_gap_repair_{ymd}_fixture")
    repaired, repaired_bytes = read_receipt()
    assert repaired["margin_point_in_time"][day]["files"][previous]["reason"] == "formal_read_evidence_unavailable"
    assert repaired_bytes == {ymd: {previous: None, ymd: None}}
    write_snapshot()
    path.write_bytes(content.replace(b",100,", b",999,"))
    changed, changed_bytes = read_receipt()
    assert changed["margin_point_in_time"][day]["files"][previous]["reason"] == "formal_read_content_unavailable"
    assert changed["content_digest"] != receipt["content_digest"]
    assert changed_bytes == {ymd: {previous: None, ymd: None}}


def test_selector_replay_receipt_uses_the_formal_ths_file_resolver(
    tmp_path: Path,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    _write_selector_receipt_fixture(tmp_path)
    ths_index_root = tmp_path / "raw" / "sector" / "ths_index"
    ths_member_root = tmp_path / "raw" / "sector" / "ths_member"
    ths_index_root.mkdir(parents=True)
    ths_member_root.mkdir(parents=True)
    (ths_index_root / "ths_index_20260820.csv").write_text(
        "ts_code,type\n881001.TI,N\n",
        encoding="utf-8",
    )
    (ths_index_root / "ths_index_20260830.csv").write_text(
        "ts_code,type\n881002.TI,N\n",
        encoding="utf-8",
    )
    (ths_member_root / "ths_member_20260820.csv").write_text(
        "ts_code,con_code\n881001.TI,000001.SZ\n",
        encoding="utf-8",
    )
    (ths_member_root / "ths_member_20260826.csv").write_text(
        "ts_code,con_code\n881002.TI,000001.SZ\n",
        encoding="utf-8",
    )

    receipt = m.build_stock_selection_replay_input_receipt(
        unified_root=tmp_path,
        trading_days=["2026-08-25"],
    )
    files = [row for row in receipt["files"] if isinstance(row, dict)]
    selected = {
        str(row.get("family")): str(row.get("relative_path"))
        for row in files
        if row.get("family") in {"ths_index", "ths_member"}
    }

    assert receipt["status"] == "ready"
    assert selected == {
        "ths_index": "raw/sector/ths_index/ths_index_20260820.csv",
        "ths_member": "raw/sector/ths_member/ths_member_20260820.csv",
    }
    (ths_index_root / "ths_index_20260830.csv").write_text("ts_code,type\n881002.TI,I\n", encoding="utf-8")
    repeated = m.build_stock_selection_replay_input_receipt(unified_root=tmp_path, trading_days=["2026-08-25"])
    assert repeated["content_digest"] == receipt["content_digest"]
    (ths_index_root / "ths_index_20260820.csv").write_text("ts_code,type\n881001.TI,I\n", encoding="utf-8")
    changed = m.build_stock_selection_replay_input_receipt(unified_root=tmp_path, trading_days=["2026-08-25"])
    assert changed["content_digest"] != receipt["content_digest"]


@pytest.mark.parametrize(
    "marker_change",
    [{"generation_id": ""}, {"required_end_ymd": "20260899"}],
)
def test_formal_current_identity_rejects_invalid_published_generation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    marker_change: dict[str, str],
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    _write_selector_receipt_fixture(tmp_path)
    marker_path = tmp_path / ".trad_snapshot_generation.json"
    marker = json.loads(marker_path.read_text(encoding="utf-8"))
    marker.update(marker_change)
    marker_path.write_text(json.dumps(marker), encoding="utf-8")

    with pytest.raises(ValueError, match="formal_current_replay_frozen_snapshot_generation_not_ready"):
        m.build_formal_current_replay_request_identity(
            trading_days=["2026-08-25"],
            trader_types=["stable"],
            unified_root=tmp_path,
        )


@pytest.mark.parametrize(
    ("generation_reason", "expected_error"),
    [
        (
            "snapshot_input_file_missing",
            "formal_current_replay_requires_scheduler_iofast_frozen_snapshot",
        ),
        (
            "snapshot_generation_coverage_before_replay_end",
            "formal_current_replay_frozen_snapshot_stale_for_requested_window",
        ),
    ],
)
def test_formal_current_identity_reports_the_required_frozen_snapshot_lane(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    generation_reason: str,
    expected_error: str,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    monkeypatch.setattr(
        m,
        "build_stock_selection_replay_input_receipt",
        lambda **_kwargs: {
            "status": "not_ready",
            "issues": [
                {
                    "family": "snapshot_generation",
                    "reason": generation_reason,
                }
            ],
        },
    )

    with pytest.raises(ValueError, match=expected_error):
        m.build_formal_current_replay_request_identity(
            trading_days=["2026-08-25"],
            trader_types=["stable"],
            unified_root=tmp_path,
        )


def test_formal_current_identity_rejects_a_non_frozen_execution_lane(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    monkeypatch.delenv("SCHEDULER_EXECUTION_LANE", raising=False)
    with pytest.raises(
        ValueError,
        match="formal_current_replay_requires_scheduler_iofast_frozen_snapshot",
    ):
        m.build_formal_current_replay_request_identity(
            trading_days=["2026-08-25"],
            trader_types=["stable"],
            unified_root=tmp_path,
        )


def test_formal_current_identity_fingerprints_execution_history_gate(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import config
    from zservices.trading import (
        stock_selection_service,
        stock_selection_snapshot_replay_service as m,
        stock_selector_config_registry,
    )
    from zservices.trading.candidate_generation_config import index_service

    model_path = tmp_path / "stable_selector.bin"
    model_path.write_bytes(b"selector-fixture")
    selector_config = {
        "lgbm_ranker_model_paths": {"stable": str(model_path)},
    }
    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    monkeypatch.setattr(config, "get_config_value", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(
        m,
        "build_stock_selection_replay_input_receipt",
        lambda **_kwargs: {"status": "ready", "content_digest": "trad-data"},
    )
    monkeypatch.setattr(
        m,
        "build_stock_selection_replay_runtime_inputs_identity",
        lambda **_kwargs: {"status": "ready", "content_digest": "runtime"},
    )
    monkeypatch.setattr(
        stock_selector_config_registry,
        "load_effective_stock_selector_config",
        lambda *_args, **_kwargs: (dict(selector_config), "selector-v1"),
    )
    monkeypatch.setattr(
        stock_selector_config_registry,
        "get_stock_selector_config_registry",
        lambda **_kwargs: SimpleNamespace(
            get_current=lambda _env: {
                "version_id": "selector-v1",
                "metadata": {},
            }
        ),
    )
    monkeypatch.setattr(
        index_service,
        "load_effective_candidate_generation_config",
        lambda *_args, **_kwargs: ({"per_trader": {}}, "candidate-v1"),
    )

    def _build(*, enabled: bool, lookback_days: int) -> dict[str, object]:
        return m.build_formal_current_replay_request_identity(
            trading_days=["2026-08-25"],
            trader_types=["stable"],
            unified_root=tmp_path,
            runtime_root=tmp_path / "runtime",
            execution_short_history_filter_enabled=enabled,
            execution_short_history_calendar_lookback_days=lookback_days,
        )

    baseline = _build(enabled=True, lookback_days=180)
    assert baseline["schema_version"] == "formal_current_selector_replay_identity_v2"
    disabled = _build(enabled=False, lookback_days=180)
    changed_lookback = _build(enabled=True, lookback_days=181)
    monkeypatch.setattr(
        stock_selection_service,
        "EXECUTION_SHORT_HISTORY_GATE_CONTRACT_VERSION",
        "execution_short_history_gate_v2_fixture",
    )
    changed_version = _build(enabled=True, lookback_days=180)

    gate = _mapping_or_empty(baseline["execution_short_history_gate"])
    assert gate == {
        "contract_version": "execution_short_history_gate_v1",
        "enabled": True,
        "calendar_lookback_days": 180,
        "bounded_universe_max_size": 1200,
        "fill_policy": "rank_preserving_expand_v1",
        "fill_multiplier": 3,
        "fill_max_scan": 1200,
    }
    fingerprints = {
        m.calculate_stock_selection_replay_fingerprint(identity)
        for identity in (baseline, disabled, changed_lookback, changed_version)
    }
    assert len(fingerprints) == 4


@pytest.mark.parametrize("current_available", [True, False])
def test_frozen_replay_identity_and_consumer_share_runtime_bindings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, current_available: bool,
) -> None:
    from contextlib import nullcontext

    from zservices.data import trad_data_snapshot_runtime
    from zservices.trading import stock_selection_snapshot_replay_service as m, stock_selector_config_registry as registry
    from zservices.trading.candidate_generation_config import index_service

    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    model = tmp_path / "selector.bin"
    manifest = tmp_path / "manifest.json"
    model.write_bytes(b"frozen-model")
    manifest.write_text("{}", encoding="utf-8")
    traders = ["stable", "trend", "opportunistic", "explorer"]
    bindings = {trader: "frozen-env" for trader in traders}
    config = {"lgbm_ranker_market_env_model_version_ids": bindings}
    candidate = {"config_version_id": "frozen-candidate"}
    frozen = {
        "status": "ready", "selector_version_id": "frozen-selector",
        "selector_config": config,
        "selector_config_digest": m.calculate_stock_selection_replay_fingerprint(config),
        "selector_manifest_content_identity": m._file_content_identity(manifest),
        "model_content_identities_by_trader": {trader: m._file_content_identity(model) for trader in traders},
        "candidate_generation_config": candidate,
        "candidate_generation_config_digest": m.calculate_stock_selection_replay_fingerprint(candidate),
        "candidate_generation_version_id": "frozen-candidate",
    }

    def _current(*_args: object, **_kwargs: object) -> tuple[dict[str, object], str]:
        if not current_available:
            raise RuntimeError("current registry unavailable")
        return {
            "lgbm_ranker_model_paths": {trader: str(model) for trader in traders},
            "lgbm_ranker_market_env_model_version_ids": {trader: "current-env" for trader in traders},
        }, "current-selector"

    monkeypatch.setattr(registry, "load_effective_stock_selector_config", _current)
    monkeypatch.setattr(registry, "get_stock_selector_config_registry", lambda **_kw: Mock())
    monkeypatch.setattr(index_service, "load_effective_candidate_generation_config", _current)
    receipt = {"status": "ready", "content_digest": "fixture-data"}
    monkeypatch.setattr(m, "build_stock_selection_replay_input_receipt", lambda **_kw: dict(receipt))
    monkeypatch.setattr(trad_data_snapshot_runtime, "hold_unified_snapshot_read_lease", lambda **_kw: nullcontext({}))
    bindings_seen: list[dict[str, object]] = []
    runtime_root = tmp_path / "runtime"
    env_file = runtime_root / "market_env_daily_facts" / "market_env_daily_facts__20260825__frozen-env.csv"
    env_file.parent.mkdir(parents=True)
    env_file.write_text("trade_date,value\n20260825,1\n", encoding="utf-8")
    structure = runtime_root / "tmp" / "structure_intent_fullscope" / "structure_intent_report_history" / "2026-08-25_fixture.json"
    structure.parent.mkdir(parents=True)
    structure.write_text(json.dumps({"results": {"windows": [{"status": "ready", "trade_date": "2026-08-25"}]}}), encoding="utf-8")
    runtime_builder = m.build_stock_selection_replay_runtime_inputs_identity

    def _runtime(**kwargs: object) -> dict[str, object]:
        bindings = kwargs["market_env_bindings"]
        assert isinstance(bindings, dict)
        bindings_seen.append(dict(bindings))
        return runtime_builder(**kwargs)

    monkeypatch.setattr(m, "build_stock_selection_replay_runtime_inputs_identity", _runtime)
    monkeypatch.setattr(m, "_build_selection_runner_context", lambda **_kw: SimpleNamespace(selector_version_id="frozen-selector"))
    def _selection(**kwargs: object) -> dict[str, object]:
        row = _successful_replay_row(**kwargs)
        row["diagnostics"] = {
            "market_env_daily_facts": {"status": "ready", "model_version_id": "frozen-env"},
            "candidate_generation": {"config": candidate},
        }
        return row

    monkeypatch.setattr(m, "_run_sl_selection", _selection)
    monkeypatch.setattr(m, "apply_score_return_blend_to_by_trader", lambda *_args, **_kw: {"status": "applied"})
    identity = m.build_formal_current_replay_request_identity(
        trading_days=["2026-08-25"], trader_types=traders, unified_root=tmp_path,
        runtime_root=runtime_root,
        selector_replay_identity=frozen, execution_short_history_calendar_lookback_days=180,
    )
    root = tmp_path / "replay"
    kwargs = {
        "trading_days": ["2026-08-25"], "trader_types": traders,
        "snapshot_out_dir": root, "overwrite": False,
        "progress_path": root / "progress.json", "symbol_service_provider": lambda: Mock(),
        "replay_request_identity": identity, "replay_unified_root": tmp_path,
        "replay_runtime_root": runtime_root,
        "selector_config_override": config, "selector_version_id_override": "frozen-selector",
        "candidate_generation_config_override": candidate,
    }
    result = m.replay_stock_selection_history_for_days(**kwargs)
    assert result["success"] is True, result.get("errors")
    snapshot_path = root / "2026-08-25_stock_selection_by_trader.json"
    snapshot_bytes = snapshot_path.read_bytes()
    output = json.loads(snapshot_bytes)
    assert output["replay"]["request_identity"] == identity
    assert bindings_seen and all(row == bindings for row in bindings_seen)
    assert m.replay_stock_selection_history_for_days(**kwargs)["resume_status"] == "completed_batch_reused"
    env_file.write_text("trade_date,value\n20260825,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="replay_runtime_inputs_changed_before_run"):
        m.replay_stock_selection_history_for_days(**{**kwargs, "snapshot_out_dir": tmp_path / "changed-env", "progress_path": tmp_path / "changed-env" / "progress.json"})
    env_file.write_text("trade_date,value\n20260825,1\n", encoding="utf-8")
    model.write_bytes(b"changed-model")
    changed_progress = tmp_path / "changed" / "progress.json"
    with pytest.raises(ValueError, match="replay_artifacts_changed_before_run"):
        m.replay_stock_selection_history_for_days(
            **{**kwargs, "snapshot_out_dir": changed_progress.parent, "progress_path": changed_progress}
        )
    assert json.loads(changed_progress.read_bytes())["status"] == "failed"
    progress = root / "progress.json"
    completed_progress = progress.read_bytes()
    with pytest.raises(ValueError, match="replay_artifacts_changed_before_run"):
        m.replay_stock_selection_history_for_days(**kwargs)
    assert progress.read_bytes() == completed_progress
    assert snapshot_path.read_bytes() == snapshot_bytes
    model.write_bytes(b"frozen-model")
    assert m.replay_stock_selection_history_for_days(**kwargs)["resume_status"] == "completed_batch_reused"


def test_formal_current_replay_preflight_does_not_bootstrap_selector_registry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m, stock_selector_config_registry

    registry = stock_selector_config_registry.StockSelectorConfigRegistry(base_dir=str(tmp_path))
    monkeypatch.setattr(stock_selector_config_registry, "_get_default_stock_selector_config_registry", lambda: registry)
    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    monkeypatch.setattr(m, "build_stock_selection_replay_input_receipt", lambda **_kw: {"status": "ready"})
    registry_path = tmp_path / "stock_selector_registry__global.json"
    with pytest.raises(ValueError, match="formal_current_selector_registry_entry_missing"):
        m.build_formal_current_replay_request_identity(
            trading_days=["2026-08-25"], trader_types=["stable"], unified_root=tmp_path, runtime_root=tmp_path,
            execution_short_history_calendar_lookback_days=180,
        )
    assert not registry_path.exists()


@pytest.mark.parametrize("identity", [{"status": "blocked"}, {"status": "ready"}])
def test_frozen_replay_identity_never_falls_back_to_current(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, identity: dict[str, object],
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    monkeypatch.setattr(m, "build_stock_selection_replay_input_receipt", lambda **_kw: {"status": "ready"})
    with pytest.raises(ValueError, match="formal_current_selector_replay_identity_(not_ready|incomplete)"):
        m.build_formal_current_replay_request_identity(
            trading_days=["2026-08-25"], trader_types=["stable"], unified_root=tmp_path,
            selector_replay_identity=identity,
        )


def test_replay_config_identity_is_resolved_once_and_frozen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import config
    from zservices.trading import (
        stock_selection_snapshot_replay_service as m,
        stock_selector_config_registry,
    )
    from zservices.trading.candidate_generation_config import index_service

    selector_config = {"lgbm_ranker_enabled": True, "selection_top_k": 8}
    candidate_config = {"per_trader": {"stable": {"top_n": 200}}}
    monkeypatch.setattr(
        config,
        "get_config_value",
        lambda *_args, **_kwargs: {},
    )
    monkeypatch.setattr(
        stock_selector_config_registry,
        "load_effective_stock_selector_config",
        lambda *_args, **_kwargs: (dict(selector_config), "selector-v1"),
    )
    monkeypatch.setattr(
        index_service,
        "load_effective_candidate_generation_config",
        lambda *_args, **_kwargs: (dict(candidate_config), "candidate-v1"),
    )
    expected_candidate = {
        **candidate_config,
        "config_version_id": "candidate-v1",
    }

    resolved_selector, resolved_version, resolved_candidate = (
        m._resolve_replay_configs_for_identity(
            request_identity={
                "selector_config_digest": m.calculate_stock_selection_replay_fingerprint(selector_config),
                "selector_version_id": "selector-v1",
                "candidate_generation_config_digest": m.calculate_stock_selection_replay_fingerprint(
                    expected_candidate
                ),
            },
            selector_config_override=None,
            selector_version_id_override=None,
            candidate_generation_config_override=None,
        )
    )

    assert resolved_selector == selector_config
    assert resolved_version == "selector-v1"
    assert resolved_candidate == expected_candidate


def test_replay_rejects_request_fingerprint_mismatch_before_writing(
    tmp_path: Path,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    output_root = tmp_path / "replay"
    with pytest.raises(ValueError, match="replay_request_fingerprint_mismatch"):
        m.replay_stock_selection_history_for_days(
            trading_days=["2026-08-25"],
            trader_types=["stable"],
            snapshot_out_dir=output_root,
            overwrite=False,
            progress_path=output_root / "progress.json",
            symbol_service_provider=lambda: Mock(),
            stage_input_fingerprint="not-the-request-fingerprint",
            replay_request_identity={
                "alignment_mode": "research-compare",
                "request": "fixture",
            },
        )

    assert not output_root.exists()


def _successful_replay_row(**_kwargs: object) -> dict[str, object]:
    return {
        "success": True,
        "trace_id": "trace",
        "selected_symbols": ["000001.SZ"],
        "scores": [0.9],
        "ranked_symbols": ["000001.SZ", "000002.SZ"],
        "ranked_scores": [0.9, 0.8],
        "ranked_score_schema_version": "v1_float_aligned",
        "diagnostics": {
            "candidate_generation": {
                "config": {"config_version_id": "candidate-fixture"},
                "per_trader": {},
            }
        },
        "candidate_pool_source": "historical_stock_pool_v1_replay_adapter",
        "candidate_universe_source": "stock_pool_as_of_symbols",
        "candidate_universe": ["000001.SZ"],
        "candidate_universe_tradable": ["000001.SZ"],
    }


def test_receipt_bound_replay_publishes_only_after_post_run_identity_check(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextlib import nullcontext

    from zservices.data import trad_data_snapshot_runtime
    from zservices.trading import stock_selection_snapshot_replay_service as m

    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    receipt = {"status": "ready", "content_digest": "receipt-a"}
    monkeypatch.setattr(
        trad_data_snapshot_runtime,
        "hold_unified_snapshot_read_lease",
        lambda **_kwargs: nullcontext({"status": "active"}),
    )
    monkeypatch.setattr(
        m,
        "build_stock_selection_replay_input_receipt",
        Mock(side_effect=[dict(receipt), {"status": "ready", "content_digest": "receipt-b"}]),
    )
    monkeypatch.setattr(
        m,
        "_build_selection_runner_context",
        lambda **_kwargs: SimpleNamespace(selector_version_id="selector-fixture"),
    )
    monkeypatch.setattr(m, "_run_sl_selection", _successful_replay_row)
    output_root = tmp_path / "replay"
    progress_path = output_root / "progress.json"

    with pytest.raises(ValueError, match="replay_inputs_changed_during_run"):
        m.replay_stock_selection_history_for_days(
            trading_days=["2026-08-25"],
            trader_types=["stable"],
            snapshot_out_dir=output_root,
            overwrite=False,
            progress_path=progress_path,
            symbol_service_provider=lambda: Mock(),
            replay_request_identity={
                "alignment_mode": "research-compare",
                "trad_data_input_receipt": receipt,
            },
            replay_unified_root=tmp_path,
        )

    assert not (output_root / "2026-08-25_stock_selection_by_trader.json").exists()
    assert json.loads(progress_path.read_text(encoding="utf-8"))["status"] == "failed"


def test_isolated_completed_replay_is_reused_but_never_overwritten(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    output_root = tmp_path / "replay"
    progress_path = output_root / "progress.json"
    identity = {"alignment_mode": "research-compare", "request": "same"}
    monkeypatch.setattr(
        m,
        "_build_selection_runner_context",
        lambda **_kwargs: SimpleNamespace(selector_version_id="selector-fixture"),
    )
    run_mock = Mock(side_effect=_successful_replay_row)
    monkeypatch.setattr(m, "_run_sl_selection", run_mock)

    first = m.replay_stock_selection_history_for_days(
        trading_days=["2026-08-25"],
        trader_types=["stable"],
        snapshot_out_dir=output_root,
        overwrite=False,
        progress_path=progress_path,
        symbol_service_provider=lambda: Mock(),
        replay_request_identity=identity,
    )
    second = m.replay_stock_selection_history_for_days(
        trading_days=["2026-08-25"],
        trader_types=["stable"],
        snapshot_out_dir=output_root,
        overwrite=False,
        progress_path=progress_path,
        symbol_service_provider=lambda: Mock(),
        replay_request_identity=identity,
    )

    assert first["success"] is True
    assert second["resume_status"] == "completed_batch_reused"
    assert run_mock.call_count == 1
    with pytest.raises(
        ValueError,
        match="isolated_replay_completed_batch_immutable_use_new_root",
    ):
        m.replay_stock_selection_history_for_days(
            trading_days=["2026-08-25"],
            trader_types=["stable"],
            snapshot_out_dir=output_root,
            overwrite=True,
            progress_path=progress_path,
            symbol_service_provider=lambda: Mock(),
            replay_request_identity=identity,
        )


def test_isolated_completed_replay_rejects_tampered_snapshot_content(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    output_root = tmp_path / "replay"
    progress_path = output_root / "progress.json"
    identity = {"alignment_mode": "research-compare", "request": "same"}
    monkeypatch.setattr(
        m,
        "_build_selection_runner_context",
        lambda **_kwargs: SimpleNamespace(selector_version_id="selector-fixture"),
    )
    monkeypatch.setattr(m, "_run_sl_selection", _successful_replay_row)
    m.replay_stock_selection_history_for_days(
        trading_days=["2026-08-25"],
        trader_types=["stable"],
        snapshot_out_dir=output_root,
        overwrite=False,
        progress_path=progress_path,
        symbol_service_provider=lambda: Mock(),
        replay_request_identity=identity,
    )
    snapshot_path = output_root / "2026-08-25_stock_selection_by_trader.json"
    snapshot_path.write_text(
        snapshot_path.read_text(encoding="utf-8") + "\n",
        encoding="utf-8",
    )

    with pytest.raises(
        ValueError,
        match="isolated_replay_completed_batch_invalid_use_new_root:"
        "completed_snapshot_content_changed",
    ):
        m.replay_stock_selection_history_for_days(
            trading_days=["2026-08-25"],
            trader_types=["stable"],
            snapshot_out_dir=output_root,
            overwrite=False,
            progress_path=progress_path,
            symbol_service_provider=lambda: Mock(),
            replay_request_identity=identity,
        )


def test_isolated_nonempty_root_without_progress_identity_is_rejected(
    tmp_path: Path,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    output_root = tmp_path / "replay"
    output_root.mkdir()
    unrelated = output_root / "unrelated.txt"
    unrelated.write_text("keep", encoding="utf-8")

    with pytest.raises(
        ValueError,
        match="isolated_replay_output_identity_missing_use_new_root",
    ):
        m.replay_stock_selection_history_for_days(
            trading_days=["2026-08-25"],
            trader_types=["stable"],
            snapshot_out_dir=output_root,
            overwrite=False,
            progress_path=output_root / "progress.json",
            symbol_service_provider=lambda: Mock(),
            replay_request_identity={
                "alignment_mode": "research-compare",
                "request": "new",
            },
        )

    assert unrelated.read_text(encoding="utf-8") == "keep"
    assert not (output_root / "progress.json").exists()


@pytest.mark.parametrize("overwrite", [False, True])
def test_isolated_root_rejects_a_different_fingerprint_for_resume_or_overwrite(
    tmp_path: Path,
    overwrite: bool,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    output_root = tmp_path / "replay"
    progress_path = output_root / "progress.json"
    old_identity = {"alignment_mode": "research-compare", "request": "old"}
    m._write_stage_progress(
        progress_path,
        stage="replay_stock_selection_history",
        status="failed",
        result={"success": False},
        stage_input_fingerprint=m.calculate_stock_selection_replay_fingerprint(old_identity),
    )

    with pytest.raises(
        ValueError,
        match="isolated_replay_output_fingerprint_mismatch_use_new_root",
    ):
        m.replay_stock_selection_history_for_days(
            trading_days=["2026-08-25"],
            trader_types=["stable"],
            snapshot_out_dir=output_root,
            overwrite=overwrite,
            progress_path=progress_path,
            symbol_service_provider=lambda: Mock(),
            replay_request_identity={
                "alignment_mode": "research-compare",
                "request": "new",
            },
        )


@pytest.mark.parametrize("previous_status", ["running", "failed"])
def test_isolated_incomplete_batch_resumes_only_missing_days(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    previous_status: str,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    output_root = tmp_path / "replay"
    progress_path = output_root / "progress.json"
    identity = {"alignment_mode": "research-compare", "request": "same"}
    fingerprint = m.calculate_stock_selection_replay_fingerprint(identity)
    m._write_stage_progress(
        progress_path,
        stage="replay_stock_selection_history",
        status=previous_status,
        result={"success": False},
        stage_input_fingerprint=fingerprint,
    )
    existing_path = output_root / "2026-08-25_stock_selection_by_trader.json"
    existing_content = json.dumps(
        {
            "as_of_date": "2026-08-25",
            "stock_selection_by_trader": {"stable": {}},
            "replay": {
                "request_identity": identity,
                "request_fingerprint": fingerprint,
            },
            "replay_layer_identity": {"schema_version": "fixture"},
            "marker": "keep",
        },
        sort_keys=True,
    )
    existing_path.write_text(existing_content, encoding="utf-8")
    monkeypatch.setattr(
        m,
        "_build_selection_runner_context",
        lambda **_kwargs: SimpleNamespace(selector_version_id="selector-fixture"),
    )
    run_mock = Mock(side_effect=_successful_replay_row)
    monkeypatch.setattr(m, "_run_sl_selection", run_mock)

    result = m.replay_stock_selection_history_for_days(
        trading_days=["2026-08-25", "2026-08-26"],
        trader_types=["stable"],
        snapshot_out_dir=output_root,
        overwrite=False,
        progress_path=progress_path,
        symbol_service_provider=lambda: Mock(),
        replay_request_identity=identity,
    )

    assert result["success"] is True
    skipped = result["skipped"]
    assert isinstance(skipped, dict)
    assert skipped["sl"] == 1
    assert skipped["moe_shadow"] == 0
    assert run_mock.call_count == 1
    assert existing_path.read_text(encoding="utf-8") == existing_content
    assert (output_root / "2026-08-26_stock_selection_by_trader.json").is_file()
    assert json.loads(progress_path.read_text(encoding="utf-8"))["status"] == "completed"


@pytest.mark.parametrize("schema_version", ["formal_current_selector_replay_identity_v1", None, "unknown-source-contract"])
@pytest.mark.parametrize("previous_status", ["completed", "failed"])
def test_formal_replay_rejects_old_source_contract_before_complete_or_partial_resume(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    schema_version: str | None,
    previous_status: str,
) -> None:
    from zservices.data import trad_data_snapshot_runtime as snapshot
    from zservices.trading import stock_selection_snapshot_replay_service as m

    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    days = ["2026-08-25", "2026-08-26"]
    identity: dict[str, object] = {
        "alignment_mode": "formal-current",
        "trading_days": days,
        "trader_types": ["stable"],
        "execution_short_history_gate": {"enabled": False},
        "trad_data_input_receipt": {"status": "ready", "content_digest": "previous-source"},
    }
    if schema_version is not None:
        identity["schema_version"] = schema_version
    fingerprint = m.calculate_stock_selection_replay_fingerprint(identity)
    output = tmp_path / "replay"
    output.mkdir()
    for day in days if previous_status == "completed" else days[:1]:
        (output / f"{day}_stock_selection_by_trader.json").write_text(
            json.dumps({
                "as_of_date": day,
                "stock_selection_by_trader": {"stable": {}},
                "replay": {"request_identity": identity, "request_fingerprint": fingerprint},
                "replay_layer_identity": {"schema_version": "fixture"},
            }),
            encoding="utf-8",
        )
    snapshot_identity = m._replay_snapshot_set_identity(snapshot_out_dir=output, trading_days=days)
    progress = output / "progress.json"
    m._write_stage_progress(
        progress,
        stage="replay_stock_selection_history",
        status=previous_status,
        result={"success": previous_status == "completed", "failed_days": 0},
        stage_input_fingerprint=fingerprint,
        artifact_summary={
            "snapshot_count": snapshot_identity["file_count"],
            "snapshot_content_digest": snapshot_identity["content_digest"],
            "snapshot_out_dir": output.as_posix(),
        },
    )
    original_files = {path: path.read_bytes() for path in output.iterdir()}
    lease = Mock(side_effect=AssertionError("old identity must not acquire a reader lease"))
    scorer = Mock(side_effect=AssertionError("old identity must not enter the selector"))
    runner = Mock(side_effect=AssertionError("old identity must not construct a selector"))
    monkeypatch.setattr(snapshot, "hold_unified_snapshot_read_lease", lease)
    monkeypatch.setattr(m, "_run_sl_selection", scorer)
    monkeypatch.setattr(m, "_build_selection_runner_context", runner)

    with pytest.raises(ValueError, match="formal_current_replay_source_contract_changed_use_new_identity"):
        m.replay_stock_selection_history_for_days(
            trading_days=days,
            trader_types=["stable"],
            snapshot_out_dir=output,
            overwrite=False,
            progress_path=progress,
            symbol_service_provider=lambda: Mock(),
            replay_request_identity=identity,
            replay_unified_root=tmp_path / "unified",
        )

    assert {path: path.read_bytes() for path in output.iterdir()} == original_files
    lease.assert_not_called()
    scorer.assert_not_called()
    runner.assert_not_called()


@pytest.mark.parametrize("phase", ["initial", "partial_resume", "empty_quarterly"])
def test_receipt_bound_replay_reads_frozen_quarterly_pit_instead_of_caches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, phase: str
) -> None:
    import hashlib
    from collections.abc import Iterator
    from contextlib import contextmanager

    from share.utils import fina_indicator_pit as pit
    from zservices.data import trad_data_snapshot_runtime as snapshot
    from zservices.trading import stock_selection_snapshot_replay_service as m

    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    unified = tmp_path / "unified"
    days = ["2026-08-25", "2026-08-26"]
    for day in days:
        _write_selector_receipt_fixture(unified, day=day.replace("-", ""))
    quarterly = unified / "raw/stock/fina_indicator/quarterly/20260630_fina_indicator.csv"
    if phase != "empty_quarterly":
        quarterly.parent.mkdir(parents=True)
        quarterly.write_text(
            "symbol,ann_date,end_date,roe\n000001.SZ,20260820,20260630,1.0\n", encoding="utf-8"
        )
    cache_root = tmp_path / "live_cache"
    cache_root.mkdir()
    legacy_root = unified / "raw/stock/fina_indicator/pit"
    legacy_root.mkdir(parents=True)
    cached_before: dict[Path, bytes] = {}
    for day in days:
        ymd = day.replace("-", "")
        for root, roe in ((cache_root, 99), (legacy_root, 77)):
            path = root / f"{ymd}_fina_pit.csv"
            path.write_text(
                f"symbol,pit_date,ann_date,end_date,roe\n000001.SZ,{ymd},20260820,20260630,{roe}\n",
                encoding="utf-8",
            )
            cached_before[path] = path.read_bytes()
    monkeypatch.setattr(
        pit, "_path_manager", lambda: SimpleNamespace(
            get_data_dir=lambda _subdir: unified / "raw",
            get_cache_dir=lambda _subdir: cache_root,
        ),
    )
    lease_active = False

    @contextmanager
    def hold_lease(**_kwargs: object) -> Iterator[dict[str, object]]:
        nonlocal lease_active
        assert not lease_active
        lease_active = True
        try:
            yield {"status": "active"}
        finally:
            lease_active = False

    monkeypatch.setattr(snapshot, "hold_unified_snapshot_read_lease", hold_lease)
    monkeypatch.setattr(
        m, "_build_selection_runner_context", lambda **_kwargs: SimpleNamespace(selector_version_id="selector-fixture")
    )
    observed: list[tuple[str, float | None]] = []

    def select_with_real_pit(**kwargs: object) -> dict[str, object]:
        assert lease_active
        day = str(kwargs["as_of_date"])
        frame = pit.build_fina_indicator_pit_snapshot(as_of_date=day)
        observed.append((day, None if frame.empty else float(frame.iloc[0]["roe"])))
        return _successful_replay_row(**kwargs)

    monkeypatch.setattr(m, "_run_sl_selection", select_with_real_pit)
    receipt = m.build_stock_selection_replay_input_receipt(unified_root=unified, trading_days=days)
    assert receipt["status"] == "ready"
    financial = [row for row in receipt["files"] if row["family"] == "fina_indicator_quarterly"]
    assert len(financial) == (0 if phase == "empty_quarterly" else 1)
    if financial:
        assert financial[0]["sha256"] == hashlib.sha256(quarterly.read_bytes()).hexdigest()
    identity = {"alignment_mode": "research-compare", "trad_data_input_receipt": receipt}
    output = tmp_path / "replay"
    progress = output / "progress.json"
    previous_snapshot: bytes | None = None
    if phase == "partial_resume":
        m._write_stage_progress(
            progress, stage="replay_stock_selection_history", status="failed", result={"success": False},
            stage_input_fingerprint=m.calculate_stock_selection_replay_fingerprint(identity),
        )
        previous_snapshot = json.dumps({
            "as_of_date": days[0], "stock_selection_by_trader": {"stable": {}},
            "replay": {"request_identity": identity, "request_fingerprint": m.calculate_stock_selection_replay_fingerprint(identity)},
            "replay_layer_identity": {"schema_version": "fixture"},
        }).encode("utf-8")
        (output / f"{days[0]}_stock_selection_by_trader.json").write_bytes(previous_snapshot)

    def run(root: Path, request_identity: dict[str, object]) -> dict[str, object]:
        return m.replay_stock_selection_history_for_days(
            trading_days=days, trader_types=["stable"], snapshot_out_dir=root, overwrite=False,
            progress_path=root / "progress.json", symbol_service_provider=lambda: Mock(),
            replay_request_identity=request_identity, replay_unified_root=unified,
        )

    first = run(output, identity)
    assert first["success"] is True
    expected_days = days[1:] if phase == "partial_resume" else days
    assert observed == [(day, None if phase == "empty_quarterly" else 1.0) for day in expected_days]
    if previous_snapshot is not None:
        assert (output / f"{days[0]}_stock_selection_by_trader.json").read_bytes() == previous_snapshot
    snapshots_before = {path: path.read_bytes() for path in output.glob("*_stock_selection_by_trader.json")}
    assert run(output, identity)["resume_status"] == "completed_batch_reused"
    assert len(observed) == len(expected_days)
    assert all(path.read_bytes() == data for path, data in cached_before.items())
    assert all(path.read_bytes() == data for path, data in snapshots_before.items())
    if phase != "initial":
        return

    quarterly.write_text(
        "symbol,ann_date,end_date,roe\n000001.SZ,20260820,20260630,2.0\n", encoding="utf-8"
    )
    changed_receipt = m.build_stock_selection_replay_input_receipt(unified_root=unified, trading_days=days)
    assert changed_receipt["content_digest"] != receipt["content_digest"]
    for _attempt in range(2):
        with pytest.raises(ValueError, match="replay_inputs_changed_before_run"):
            run(output, identity)
        assert all(path.read_bytes() == data for path, data in snapshots_before.items())
    assert len(observed) == len(days)
    changed_identity = {**identity, "trad_data_input_receipt": changed_receipt}
    with pytest.raises(ValueError, match="isolated_replay_output_fingerprint_mismatch_use_new_root"):
        run(output, changed_identity)
    assert all(path.read_bytes() == data for path, data in snapshots_before.items())
    assert run(tmp_path / "new_replay", changed_identity)["success"] is True
    assert observed[-2:] == [(day, 2.0) for day in days]
    assert all(path.read_bytes() == data for path, data in cached_before.items())


def test_runtime_identity_tracks_only_score_blend_calibration_window(
    tmp_path: Path,
) -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    runtime_root = tmp_path / "runtime_data"
    calibration_root = runtime_root / "stock_selection_history"
    calibration_root.mkdir(parents=True)
    past = calibration_root / "2026-08-22_stock_selection_by_trader.json"
    future = calibration_root / "2026-08-26_stock_selection_by_trader.json"
    past.write_text('{"score": 1}\n', encoding="utf-8")
    future.write_text('{"score": 2}\n', encoding="utf-8")

    def _identity() -> dict[str, object]:
        return m.build_stock_selection_replay_runtime_inputs_identity(
            trading_days=["2026-08-25"],
            market_env_bindings={},
            runtime_root=runtime_root,
            apply_formal_score_return_blend=True,
            score_return_blend_calibration_snapshot_root=calibration_root,
        )

    baseline = _identity()
    future.write_text('{"score": 3}\n', encoding="utf-8")
    after_future_change = _identity()
    assert after_future_change == baseline

    past.write_text('{"score": 4}\n', encoding="utf-8")
    after_calibration_change = _identity()
    assert after_calibration_change != baseline
    assert after_calibration_change["score_return_blend_calibration"] != (
        baseline["score_return_blend_calibration"]
    )


def test_replay_layer_comparison_reports_first_divergence() -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    base = {
        "stock_selector_version_id": "selector-a",
        "candidate_generation_version_ids": ["candidate-a"],
        "replay": {
            "request_identity": {
                "alignment_mode": "formal-current",
                "trading_days": ["2026-08-25"],
                "trader_types": ["stable"],
                "selector_config_digest": "selector-config-a",
                "candidate_generation_config_digest": "candidate-config-a",
                "lgbm_models": {"stable": {"sha256": "model-a"}},
                "execution_short_history_gate": {
                    "contract_version": "execution_short_history_gate_v1",
                    "enabled": True,
                    "calendar_lookback_days": 180,
                    "bounded_universe_max_size": 1200,
                    "fill_policy": "rank_preserving_expand_v1",
                    "fill_multiplier": 3,
                    "fill_max_scan": 1200,
                },
                "trad_data_input_receipt": {
                    "status": "ready",
                    "content_digest": "data-a",
                },
                "runtime_inputs_digest": "runtime-a",
            }
        },
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [0.9]}
        },
    }
    candidate_changed = json.loads(json.dumps(base))
    candidate_changed["candidate_generation_version_ids"] = ["candidate-b"]
    selector_changed = json.loads(json.dumps(base))
    selector_changed["stock_selection_by_trader"]["stable"]["scores"] = [0.8]

    assert m.compare_stock_selection_replay_layers(
        reference=base,
        candidate=candidate_changed,
    )["first_divergence_layer"] == "candidate_generation"
    assert m.compare_stock_selection_replay_layers(
        reference=base,
        candidate=selector_changed,
    )["first_divergence_layer"] == "selector"


def test_replay_layer_comparison_rejects_snapshots_without_full_identity() -> None:
    from zservices.trading import stock_selection_snapshot_replay_service as m

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [0.9]}
        }
    }

    comparison = m.compare_stock_selection_replay_layers(
        reference=snapshot,
        candidate=snapshot,
    )

    assert comparison["status"] == "not_comparable"
    assert comparison["first_divergence_layer"] == ""



