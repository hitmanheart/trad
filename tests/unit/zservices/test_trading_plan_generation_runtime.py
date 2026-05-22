"""
文件路径：tests/unit/zservices/test_trading_plan_generation_runtime.py
文件名：test_trading_plan_generation_runtime.py
文件职责：回归保护交易计划生成 runtime 依赖边界与 facade monkeypatch 兼容性。
"""

from __future__ import annotations

from dataclasses import fields, replace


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
        "risk_thresholds_from_ssot",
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
    monkeypatch.setattr(m, "_build_executable_orders_from_signals", fake_build_orders)
    monkeypatch.setattr(m, "_build_trader_signals_from_stock_selection_snapshot", fake_build_signals)
    monkeypatch.setattr(m, "_try_get_market_env_evidence", fake_market_env)

    runtime = m.build_default_trading_plan_generation_runtime()

    assert isinstance(runtime, TradingPlanGenerationRuntime)
    assert runtime.config_cls is m.TradingPlanGenerationConfig
    assert runtime.coordinator_cls is FakeCoordinator
    assert runtime.build_executable_orders is fake_build_orders
    assert runtime.build_trader_signals_from_stock_selection_snapshot is fake_build_signals
    assert runtime.try_get_market_env_evidence is fake_market_env
    assert runtime.apply_position_sizing is m._apply_position_sizing_to_signals
    assert runtime.get_unified_data_manager is m._get_unified_data_manager


def test_generate_runtime_helper_resolves_migrated_dependencies_through_runtime(monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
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
        pass

    class FakeCoordinator:
        pass

    def fake_extract_candidates(*_args, **_kwargs):
        return []

    def fake_merge_cap(*_args, **_kwargs):
        return {}

    def fake_risk_thresholds(*_args, **_kwargs):
        return {}

    runtime = replace(
        m.build_default_trading_plan_generation_runtime(),
        config_cls=FakeConfig,
        coordinator_cls=FakeCoordinator,
        build_portfolio_snapshot=fake_build_portfolio,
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
        risk_thresholds_from_ssot=fake_risk_thresholds,
        try_load_local_ohlcv=fake_load_ohlcv,
        try_load_paper_active_trading_policy_override=fake_load_policy_override,
    )
    monkeypatch.setattr(m, "build_default_trading_plan_generation_runtime", lambda: runtime)

    resolved = gen._resolve_generation_service_runtime_helpers(m)

    assert FakeConfig in resolved
    assert FakeCoordinator in resolved
    assert fake_build_portfolio in resolved
    assert fake_try_build_config in resolved
    assert fake_try_get_market_env in resolved
    assert fake_suggest_cap in resolved
    assert fake_derive_suggestions in resolved
    assert fake_compute_auto_exclusions in resolved
    assert fake_compute_effective_config in resolved
    assert fake_compute_freshness in resolved
    assert fake_compute_volatility in resolved
    assert fake_extract_candidates in resolved
    assert fake_get_data_manager in resolved
    assert fake_merge_cap in resolved
    assert fake_risk_thresholds in resolved
    assert fake_load_ohlcv in resolved
    assert fake_load_policy_override in resolved
