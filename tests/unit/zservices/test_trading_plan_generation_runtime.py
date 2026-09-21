"""
文件路径：tests/unit/zservices/test_trading_plan_generation_runtime.py
文件名：test_trading_plan_generation_runtime.py
文件职责：回归保护交易计划生成 runtime 依赖边界与 facade monkeypatch 兼容性。
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import fields, is_dataclass, replace
from functools import partial


def test_config_protocol_properties_keep_callable_getters() -> None:
    from zservices.trading.trading_plan_generation_runtime import (
        TradingPlanGenerationConfigLike,
    )

    for name in ("offline_eval_report_path", "commission"):
        descriptor = TradingPlanGenerationConfigLike.__dict__[name]
        assert isinstance(descriptor, property)
        assert callable(descriptor.fget)
        assert not isinstance(descriptor.fget, property)


def test_runtime_fields_cover_current_facade_runtime_dependencies() -> None:
    from zservices.trading.trading_plan_generation_runtime import TradingPlanGenerationRuntime

    expected = {
        "config_cls",
        "coordinator_cls",
        "apply_inverse_vol_governance",
        "apply_position_sizing",
        "build_executable_orders",
        "build_executable_orders_summary",
        "build_portfolio_snapshot",
        "build_trade_gate_fact",
        "build_trader_evidence_snapshot",
        "build_trader_signals_from_stock_selection_snapshot",
        "compute_auto_exclusions_for_snapshot",
        "compute_effective_generation_config_for_day",
        "compute_local_ohlcv_freshness",
        "compute_local_volatility_evidence",
        "derive_market_env_trader_suggestions_from_evidence",
        "extract_candidate_symbols_from_stock_selection_snapshot",
        "get_unified_data_manager",
        "merge_cap_factor",
        "suggest_cap_factor_from_market_env_evidence",
        "try_build_trading_plan_generation_config_from_ssot",
        "try_get_market_env_evidence",
        "try_load_local_ohlcv",
        "try_load_paper_active_trading_policy_override",
    }

    assert {field.name for field in fields(TradingPlanGenerationRuntime)} == expected


def test_default_runtime_factory_reads_current_facade_bindings(monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    from zservices.trading.trading_plan_generation_runtime import TradingPlanGenerationRuntime

    class FakeCoordinator:
        pass

    def fake_build_orders(*_args, **_kwargs):
        return []

    def fake_build_signals(*_args, **_kwargs):
        return {}, {"status": "fake"}

    def fake_market_env(*_args, **_kwargs):
        return {"status": "fake"}

    monkeypatch.setattr(m, "TeamDecisionCoordinator", FakeCoordinator)
    monkeypatch.setattr(m, "build_executable_orders_from_signals", fake_build_orders)
    monkeypatch.setattr(m, "build_trader_signals_from_stock_selection_snapshot", fake_build_signals)
    monkeypatch.setattr(m, "try_get_market_env_evidence", fake_market_env)

    runtime = m.build_default_trading_plan_generation_runtime()

    assert isinstance(runtime, TradingPlanGenerationRuntime)
    assert runtime.config_cls is m.TradingPlanGenerationConfig
    assert runtime.coordinator_cls is FakeCoordinator
    assert runtime.build_executable_orders is m.build_executable_orders_from_signals
    assert runtime.build_trader_signals_from_stock_selection_snapshot is (
        m.build_trader_signals_from_stock_selection_snapshot
    )
    assert isinstance(runtime.try_get_market_env_evidence, partial)
    assert runtime.try_get_market_env_evidence.func is m.try_get_market_env_evidence
    assert runtime.try_get_market_env_evidence.keywords == {"market_env_judge": None}
    assert runtime.apply_position_sizing is m.apply_position_sizing_to_signals
    assert runtime.get_unified_data_manager is m.get_unified_data_manager
    assert runtime.build_executable_orders(
        as_of_date="2025-01-01",
        cfg=m.TradingPlanGenerationConfig(),
        portfolio={},
        shares_by_symbol={},
        signals={},
    ) == []
    assert runtime.build_trader_signals_from_stock_selection_snapshot(
        {},
        trader_type="stable",
        as_of_date="2025-01-01",
        cfg=m.TradingPlanGenerationConfig(),
        data_manager=None,
        history_cache={},
    ) == ({}, {"status": "fake"})
    assert runtime.try_get_market_env_evidence(as_of_date="2025-01-01") == {"status": "fake"}


def test_default_runtime_factory_binds_all_facade_runtime_dependencies() -> None:
    from zservices.trading import trading_plan_generation_service as m

    runtime = m.build_default_trading_plan_generation_runtime()
    expected_facade_bindings = {
        "config_cls": "TradingPlanGenerationConfig",
        "coordinator_cls": "TeamDecisionCoordinator",
        "apply_inverse_vol_governance": "apply_inverse_vol_governance_to_signals",
        "apply_position_sizing": "apply_position_sizing_to_signals",
        "build_executable_orders": "build_executable_orders_from_signals",
        "build_executable_orders_summary": "build_executable_orders_summary",
        "build_portfolio_snapshot": "build_portfolio_snapshot",
        "build_trade_gate_fact": "build_trade_gate_fact",
        "build_trader_evidence_snapshot": "build_trader_evidence_snapshot",
        "build_trader_signals_from_stock_selection_snapshot": "build_trader_signals_from_stock_selection_snapshot",
        "compute_auto_exclusions_for_snapshot": "compute_auto_exclusions_for_snapshot",
        "compute_effective_generation_config_for_day": "compute_effective_generation_config_for_day",
        "compute_local_ohlcv_freshness": "compute_local_ohlcv_freshness",
        "compute_local_volatility_evidence": "compute_local_volatility_evidence",
        "derive_market_env_trader_suggestions_from_evidence": "derive_market_env_trader_suggestions_from_evidence",
        "extract_candidate_symbols_from_stock_selection_snapshot": (
            "extract_candidate_symbols_from_stock_selection_snapshot"
        ),
        "get_unified_data_manager": "get_unified_data_manager",
        "merge_cap_factor": "merge_cap_factor",
        "suggest_cap_factor_from_market_env_evidence": "suggest_cap_factor_from_market_env_evidence",
        "try_build_trading_plan_generation_config_from_ssot": (
            "try_build_trading_plan_generation_config_from_ssot"
        ),
        "try_get_market_env_evidence": "try_get_market_env_evidence",
        "try_load_local_ohlcv": "try_load_local_ohlcv",
        "try_load_paper_active_trading_policy_override": (
            "try_load_paper_active_trading_policy_override"
        ),
    }

    for runtime_field, facade_attr in expected_facade_bindings.items():
        binding = getattr(runtime, runtime_field)
        facade = getattr(m, facade_attr)
        if runtime_field == "try_get_market_env_evidence":
            assert isinstance(binding, partial)
            assert binding.func is facade
            assert binding.keywords == {"market_env_judge": None}
        else:
            assert binding is facade


def test_generate_runtime_helper_resolves_migrated_dependencies_through_runtime() -> None:
    from zservices.trading import trading_plan_generation_service as m, trading_plan_generation_shared as shared
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_generate as gen,
    )

    def fake_build_portfolio(*_args, **_kwargs):
        return {}, {}, {}

    def fake_try_build_config(*_args, **_kwargs):
        return object()

    def fake_try_get_market_env(*_args, **_kwargs):
        return {"status": "fake"}

    def fake_suggest_cap(*_args, **_kwargs):
        return 1.0

    def fake_derive_suggestions(*_args, **_kwargs):
        return {}

    def fake_compute_auto_exclusions(*_args, **_kwargs):
        return set(), {}

    def fake_compute_effective_config(*_args, **_kwargs):
        return object(), {}

    def fake_compute_freshness(*_args, **_kwargs):
        return {}

    def fake_compute_volatility(*_args, **_kwargs):
        return {}

    def fake_get_data_manager(*_args, **_kwargs):
        return object()

    def fake_load_ohlcv(*_args, **_kwargs):
        return None

    def fake_load_policy_override(*_args, **_kwargs):
        return None, ""

    class FakeConfig:
        total_value_default = 100000.0
        max_position_size = 0.1
        target_gross_exposure = 1.0
        exposure_cap = 0.9
        max_orders_per_trader = 3
        max_orders_per_trader_cap = 15
        max_candidate_eval_per_trader = 60
        candidate_ohlcv_lookback_days = 180
        offline_eval_report_path = "runtime_data/trading_plan_offline_eval_last.json"
        offline_eval_horizon = 25
        commission = None
        slippage = None
        cost_model_id = None

    class FakeCoordinator:
        def build_team_signals(
            self,
            snapshot: Mapping[str, object],
            *,
            as_of_date: str,
            market_env_trader_suggestions: Mapping[str, object] | None = None,
            plan_inputs: Mapping[str, object] | None = None,
            account_config: Mapping[str, object] | None = None,
        ) -> tuple[dict[str, dict[str, object]], dict[str, object]]:
            del snapshot, as_of_date, market_env_trader_suggestions, plan_inputs, account_config
            return {}, {}

    def fake_extract_candidates(*_args, **_kwargs):
        return []

    def fake_merge_cap(*_args, **_kwargs):
        return {}

    def fake_build_trade_gate(*_args, **_kwargs):
        return {}

    def fake_build_trader_evidence(*_args, **_kwargs):
        return {}

    def fake_build_orders_summary(*_args, **_kwargs):
        return {}

    def fake_apply_inverse_vol(*_args, **_kwargs):
        return {}, {}

    def fake_apply_position_sizing(*_args, **_kwargs):
        return {}, {}

    def fake_build_orders(*_args, **_kwargs):
        return [], {}

    def fake_build_trader_signals(*_args, **_kwargs):
        return {}, {}

    runtime = replace(
        m.build_default_trading_plan_generation_runtime(),
        config_cls=FakeConfig,
        coordinator_cls=FakeCoordinator,
        apply_inverse_vol_governance=fake_apply_inverse_vol,
        apply_position_sizing=fake_apply_position_sizing,
        build_executable_orders=fake_build_orders,
        build_executable_orders_summary=fake_build_orders_summary,
        build_portfolio_snapshot=fake_build_portfolio,
        build_trade_gate_fact=fake_build_trade_gate,
        build_trader_evidence_snapshot=fake_build_trader_evidence,
        build_trader_signals_from_stock_selection_snapshot=fake_build_trader_signals,
        try_build_trading_plan_generation_config_from_ssot=fake_try_build_config,
        try_get_market_env_evidence=fake_try_get_market_env,
        suggest_cap_factor_from_market_env_evidence=fake_suggest_cap,
        derive_market_env_trader_suggestions_from_evidence=fake_derive_suggestions,
        compute_auto_exclusions_for_snapshot=fake_compute_auto_exclusions,
        compute_effective_generation_config_for_day=fake_compute_effective_config,
        compute_local_ohlcv_freshness=fake_compute_freshness,
        compute_local_volatility_evidence=fake_compute_volatility,
        extract_candidate_symbols_from_stock_selection_snapshot=fake_extract_candidates,
        get_unified_data_manager=fake_get_data_manager,
        merge_cap_factor=fake_merge_cap,
        try_load_local_ohlcv=fake_load_ohlcv,
        try_load_paper_active_trading_policy_override=fake_load_policy_override,
    )

    resolved = gen._resolve_generation_runtime_helpers(runtime)

    assert gen._GenerationRuntimeHelpers is shared.GenerationRuntimeHelpers
    assert gen._resolve_generation_runtime_helpers is shared.resolve_generation_runtime_helpers
    assert is_dataclass(resolved)
    assert resolved.config_cls is FakeConfig
    assert resolved.coordinator_cls is FakeCoordinator
    assert resolved.apply_inverse_vol_governance_to_signals is fake_apply_inverse_vol
    assert resolved.apply_position_sizing_to_signals is fake_apply_position_sizing
    assert resolved.build_executable_orders_from_signals is fake_build_orders
    assert resolved.build_portfolio_snapshot is fake_build_portfolio
    assert resolved.try_build_trading_plan_generation_config_from_ssot is fake_try_build_config
    assert resolved.try_get_market_env_evidence is fake_try_get_market_env
    assert resolved.suggest_cap_factor_from_market_env_evidence is fake_suggest_cap
    assert resolved.derive_market_env_trader_suggestions_from_evidence is fake_derive_suggestions
    assert resolved.compute_auto_exclusions_for_snapshot is fake_compute_auto_exclusions
    assert resolved.compute_effective_generation_config_for_day is fake_compute_effective_config
    assert resolved.compute_local_ohlcv_freshness is fake_compute_freshness
    assert resolved.compute_local_volatility_evidence is fake_compute_volatility
    assert resolved.extract_candidate_symbols_from_stock_selection_snapshot is fake_extract_candidates
    assert resolved.get_unified_data_manager is fake_get_data_manager
    assert resolved.merge_cap_factor is fake_merge_cap
    assert resolved.build_executable_orders_summary is fake_build_orders_summary
    assert resolved.build_trade_gate_fact is fake_build_trade_gate
    assert resolved.build_trader_evidence_snapshot is fake_build_trader_evidence
    assert resolved.build_trader_signals_from_stock_selection_snapshot is fake_build_trader_signals
    assert resolved.try_load_local_ohlcv is fake_load_ohlcv
    assert resolved.try_load_paper_active_trading_policy_override is fake_load_policy_override
