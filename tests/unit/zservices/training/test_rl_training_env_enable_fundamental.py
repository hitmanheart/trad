from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from share.contracts.model_version_contracts import (
    RL_OBSERVATION_SCHEMA_VERSION_BASE,
    RL_OBSERVATION_SCHEMA_VERSION_BEHAVIOR_MARKET4,
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE,
    RL_OBSERVATION_SCHEMA_VERSION_STOCK_BEHAVIOR,
)

def _make_ohlcv_df(n: int = 120) -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=int(n), freq="D")
    base = np.linspace(100.0, 110.0, int(n))
    df = pd.DataFrame(
        {
            "open": base,
            "high": base * 1.01,
            "low": base * 0.99,
            "close": base * 1.001,
            "volume": np.full(int(n), 1_000_000.0),
        },
        index=idx,
    )
    df.index.name = "date"
    return df


@dataclass
class _DummyFundamentalAnalyzer:
    def get_fundamental_data(self, _symbols, start_date=None, end_date=None):  # noqa: ANN001
        _ = start_date, end_date
        return pd.DataFrame([{"symbol": "000001", "date": "2026-01-01"}])

    def analyze_valuation(self, _symbol):  # noqa: ANN001
        return {"pe_ratio": 10.0, "pb_ratio": 1.2, "ps_ratio": 2.3}

    def comprehensive_analysis(self, _symbol):  # noqa: ANN001
        return {"overall_score": 80.0}


def test_resolve_optional_fundamental_analyzer_marks_legacy_injected_mode() -> None:
    from zservices.training.rl_training_runtime import _resolve_optional_fundamental_analyzer

    enabled, analyzer, disabled_reason, resolution_mode = _resolve_optional_fundamental_analyzer(
        enable_requested=True,
        fundamental_analyzer=_DummyFundamentalAnalyzer(),
        fundamental_config=None,
    )

    assert enabled is True
    assert analyzer is not None
    assert disabled_reason is None
    assert resolution_mode == "legacy_injected_analyzer"


def test_resolve_optional_fundamental_analyzer_disables_runtime_auto_init_by_default() -> None:
    from zservices.training.rl_training_runtime import _resolve_optional_fundamental_analyzer

    enabled, analyzer, disabled_reason, resolution_mode = _resolve_optional_fundamental_analyzer(
        enable_requested=True,
        fundamental_analyzer=None,
        fundamental_config={"mode": "legacy"},
    )

    assert enabled is False
    assert analyzer is None
    assert disabled_reason == "fundamental_analyzer_runtime_auto_init_disabled"
    assert resolution_mode == "legacy_runtime_auto_init_disabled"


def test_build_fundamental_runtime_metadata_marks_historical_optional_boundary() -> None:
    from zservices.training.rl_training_runtime import _build_fundamental_runtime_metadata

    out = _build_fundamental_runtime_metadata(
        enabled_requested=True,
        enabled_effective=True,
        disabled_reason=None,
        resolution_mode="legacy_injected_analyzer",
    )

    assert out["enabled_requested"] is True
    assert out["enabled_effective"] is True
    assert out["mode"] == "legacy_injected_analyzer"
    assert out["mode_note"] == "legacy_mode_name_retained_for_manifest_compatibility"
    assert out["analyzer_source"] == "historical_injected_analyzer"
    assert out["compatibility_boundary"] == "historical_optional_only"
    assert out["formal_mainline_dependency"] == "not_required"
    assert out["formal_mainline_default"] == "disabled"
    assert out["mainline_policy"] == "default_off_legacy_opt_in"


def test_build_fundamental_runtime_metadata_marks_runtime_auto_init_disabled_source() -> None:
    from zservices.training.rl_training_runtime import _build_fundamental_runtime_metadata

    out = _build_fundamental_runtime_metadata(
        enabled_requested=True,
        enabled_effective=False,
        disabled_reason="fundamental_analyzer_runtime_auto_init_disabled",
        resolution_mode="legacy_runtime_auto_init_disabled",
    )

    assert out["enabled_requested"] is True
    assert out["enabled_effective"] is False
    assert out["mode"] == "legacy_runtime_auto_init_disabled"
    assert out["analyzer_source"] == "historical_runtime_auto_init_disabled"
    assert out["compatibility_boundary"] == "historical_optional_only"


def test_multi_symbol_env_fundamental_flag_changes_observation_dim() -> None:
    from zservices.training.rl_training_runtime import _MultiSymbolTradingEnv

    df = _make_ohlcv_df()
    sym_map = {"000001": df}

    env0 = _MultiSymbolTradingEnv(
        symbol_to_df=sym_map,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        enable_fundamental=False,
    )

    env1 = _MultiSymbolTradingEnv(
        symbol_to_df=sym_map,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        enable_fundamental=True,
        fundamental_analyzer=_DummyFundamentalAnalyzer(),
    )

    assert int(env1.observation_space.shape[0]) > int(env0.observation_space.shape[0])


def test_multi_symbol_env_cyq_flag_changes_observation_dim() -> None:
    from zservices.training.rl_training_runtime import _MultiSymbolTradingEnv

    df = _make_ohlcv_df()
    df["cyq_winner_rate"] = 0.6
    df["cyq_cost_50pct"] = 101.0
    df["cyq_cost_band_width"] = 5.0
    df["cyq_price_to_cost50"] = 0.01
    sym_map = {"000001": df}

    env0 = _MultiSymbolTradingEnv(
        symbol_to_df=sym_map,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        enable_cyq_features=False,
    )

    env1 = _MultiSymbolTradingEnv(
        symbol_to_df=sym_map,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        enable_cyq_features=True,
    )

    assert int(env1.observation_space.shape[0]) > int(env0.observation_space.shape[0])


def test_multi_symbol_env_sector_flag_changes_observation_dim() -> None:
    from zservices.training.rl_training_runtime import _MultiSymbolTradingEnv

    df = _make_ohlcv_df()
    df["sector_pct_change"] = 0.01
    df["sector_turnover_rate"] = 1.2
    df["sector_count"] = 3.0
    df["industry_net_amount"] = 1.0e8
    df["industry_net_amount_rate"] = 0.08
    df["concept_net_amount"] = 8.0e7
    df["concept_net_amount_rate"] = 0.06
    sym_map = {"000001": df}

    env0 = _MultiSymbolTradingEnv(
        symbol_to_df=sym_map,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        enable_sector_features=False,
    )

    env1 = _MultiSymbolTradingEnv(
        symbol_to_df=sym_map,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        enable_sector_features=True,
    )

    assert int(env1.observation_space.shape[0]) > int(env0.observation_space.shape[0])


def test_multi_symbol_env_market_env_flag_changes_observation_dim() -> None:
    from zservices.training.rl_training_runtime import _MultiSymbolTradingEnv

    df = _make_ohlcv_df()
    df["market_environment_code"] = np.linspace(-1.0, 1.0, len(df), dtype=float)
    df["market_env_confidence"] = np.linspace(0.4, 0.9, len(df), dtype=float)
    df["market_risk_level_code"] = np.linspace(-1.0, 1.0, len(df), dtype=float)
    df["market_trend_direction_code"] = np.linspace(-1.0, 1.0, len(df), dtype=float)
    df["market_trend_strength"] = np.linspace(-0.6, 0.8, len(df), dtype=float)
    df["market_volatility_state_code"] = np.linspace(-1.0, 1.0, len(df), dtype=float)
    sym_map = {"000001": df}

    env0 = _MultiSymbolTradingEnv(
        symbol_to_df=sym_map,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        enable_market_env_features=False,
    )

    env1 = _MultiSymbolTradingEnv(
        symbol_to_df=sym_map,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        seed=42,
        enable_market_env_features=True,
    )

    assert int(env1.observation_space.shape[0]) > int(env0.observation_space.shape[0])


def test_trading_env_sector_feature_names_exclude_weak_moneyflow_dims_in_formal_mainline() -> None:
    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    df = _make_ohlcv_df()
    df["sector_pct_change"] = 0.01
    df["sector_turnover_rate"] = 1.2
    df["sector_count"] = 3.0
    df["industry_net_amount"] = 1.0e8
    df["industry_net_amount_rate"] = 0.08
    df["concept_net_amount"] = 8.0e7
    df["concept_net_amount_rate"] = 0.06

    env = TradingEnv(
        data=df,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_sector_features=True,
        enable_fundamental=False,
        state_standardization_mode="window",
    )

    assert "industry_net_amount" in env.feature_names
    assert "concept_net_amount" in env.feature_names
    assert "industry_net_amount_rate" not in env.feature_names
    assert "concept_net_amount_rate" not in env.feature_names
    assert "industry_moneyflow_strength" not in env.feature_names
    assert "concept_moneyflow_strength" not in env.feature_names


def test_trading_env_d1_observation_contract_is_frozen() -> None:
    from strategies.ai_traders.trader_stable import (
        D1_CYQ_FEATURE_NAMES,
        D1_MARKET_ENV_FEATURE_NAMES,
        D1_SECTOR_FEATURE_NAMES,
        FUNDAMENTAL_FEATURE_NAMES,
        PORTFOLIO_FEATURE_NAMES,
        TRADING_ENV_OBSERVATION_SCHEMA_VERSION,
        TECHNICAL_FEATURE_NAMES,
        build_trading_env_feature_set_id,
        build_trading_env_feature_names,
        build_trading_env_observation_contract,
    )
    from strategies.ai_traders.trader_stable_legacy_env import TradingEnv

    df = _make_ohlcv_df()
    df["sector_pct_change"] = 0.01
    df["sector_turnover_rate"] = 1.2
    df["sector_count"] = 3.0
    df["industry_net_amount"] = 1.0e8
    df["industry_net_amount_rate"] = 0.08
    df["concept_net_amount"] = 8.0e7
    df["concept_net_amount_rate"] = 0.06
    df["cyq_winner_rate"] = 0.6
    df["cyq_cost_50pct"] = 101.0
    df["cyq_cost_band_width"] = 5.0
    df["cyq_price_to_cost50"] = 0.01
    df["market_environment_code"] = 1.0
    df["market_env_confidence"] = 0.9
    df["market_risk_level_code"] = -1.0
    df["market_trend_direction_code"] = 1.0
    df["market_trend_strength"] = 0.8
    df["market_volatility_state_code"] = -1.0

    env = TradingEnv(
        data=df,
        window_size=30,
        initial_balance=100000.0,
        trader_id="stable_rl_trainer",
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_fundamental=False,
        state_standardization_mode="window",
    )

    expected_feature_names = build_trading_env_feature_names(
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
    )

    assert TECHNICAL_FEATURE_NAMES == (
        "open",
        "high",
        "low",
        "close",
        "volume",
        "ma5",
        "ma10",
        "ma20",
        "ma60",
        "macd",
        "macdsignal",
        "macdhist",
        "rsi14",
        "slowk",
        "slowd",
        "fastj",
        "upperband",
        "middleband",
        "lowerband",
        "volume_ma5",
        "volume_ma10",
    )
    assert D1_SECTOR_FEATURE_NAMES == (
        "sector_pct_change",
        "sector_turnover_rate",
        "sector_count",
        "industry_net_amount",
        "concept_net_amount",
        "industry_flow_balance_ratio",
        "concept_flow_balance_ratio",
        "industry_net_amount_per_company",
        "sector_heat_level_code",
        "sector_heat_strength",
        "sector_heat_persistence",
        "sector_breadth_ratio",
        "sector_concentration_hhi",
    )
    assert D1_CYQ_FEATURE_NAMES == (
        "cyq_winner_rate",
        "cyq_cost_50pct",
        "cyq_cost_band_width",
        "cyq_price_to_cost50",
    )
    assert D1_MARKET_ENV_FEATURE_NAMES == (
        "market_environment_code",
        "market_env_confidence",
        "market_risk_level_code",
        "market_trend_direction_code",
        "market_trend_strength",
        "market_volatility_state_code",
    )
    assert PORTFOLIO_FEATURE_NAMES == (
        "has_position",
        "position_ratio",
        "cash_ratio",
        "max_position_size",
        "position_room_ratio",
    )
    assert env.feature_names == expected_feature_names
    assert int(env.observation_space.shape[0]) == len(expected_feature_names)
    assert str(TRADING_ENV_OBSERVATION_SCHEMA_VERSION) == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert FUNDAMENTAL_FEATURE_NAMES == (
        "pe_ratio",
        "pb_ratio",
        "ps_ratio",
        "fundamental_score",
    )
    assert build_trading_env_feature_set_id(
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
    ) == f"{RL_OBSERVATION_SCHEMA_VERSION_BASE}__tech21__fund0__sector13__cyq4__market6__portfolio5"
    assert build_trading_env_observation_contract(
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
    ) == {
        "schema_version": RL_OBSERVATION_SCHEMA_VERSION_BASE,
        "feature_set_id": f"{RL_OBSERVATION_SCHEMA_VERSION_BASE}__tech21__fund0__sector13__cyq4__market6__portfolio5",
        "feature_names": list(expected_feature_names),
        "feature_count": len(expected_feature_names),
        "feature_groups": {
            "technical": list(TECHNICAL_FEATURE_NAMES),
            "fundamental": [],
            "sector": list(D1_SECTOR_FEATURE_NAMES),
            "cyq": list(D1_CYQ_FEATURE_NAMES),
            "market_env": list(D1_MARKET_ENV_FEATURE_NAMES),
            "stock_behavior": [],
            "portfolio": list(PORTFOLIO_FEATURE_NAMES),
        },
        "feature_group_counts": {
            "technical": 21,
            "fundamental": 0,
            "sector": 13,
            "cyq": 4,
            "market_env": 6,
            "stock_behavior": 0,
            "portfolio": 5,
        },
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": False,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_stock_behavior_features": False,
    }


def test_trading_env_feature_contract_includes_stock_behavior_when_enabled() -> None:
    from strategies.ai_traders.trader_stable import (
        D1_STOCK_BEHAVIOR_FEATURE_NAMES,
        build_trading_env_feature_set_id,
        build_trading_env_observation_contract,
    )

    contract = build_trading_env_observation_contract(
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_stock_behavior_features=True,
    )

    assert build_trading_env_feature_set_id(
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_stock_behavior_features=True,
    ) == f"{RL_OBSERVATION_SCHEMA_VERSION_FORMAL}__tech21__fund0__sector13__cyq4__market6__behavior5__portfolio5"
    assert contract["schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert contract["feature_group_counts"]["stock_behavior"] == len(D1_STOCK_BEHAVIOR_FEATURE_NAMES)
    assert contract["feature_group_counts"]["sector"] == 13
    assert contract["feature_groups"]["stock_behavior"] == list(D1_STOCK_BEHAVIOR_FEATURE_NAMES)
    assert contract["enable_sector_weak_moneyflow_features"] is False
    assert contract["enable_stock_behavior_features"] is True


def test_trading_env_feature_contract_includes_market12_probe_when_enabled() -> None:
    from strategies.ai_traders.trader_stable import (
        D1_MARKET_ENV_PROBE_FEATURE_NAMES,
        build_trading_env_feature_set_id,
        build_trading_env_observation_contract,
    )

    contract = build_trading_env_observation_contract(
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_probe_features=True,
        enable_sector_weak_moneyflow_features=True,
    )

    assert build_trading_env_feature_set_id(
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_probe_features=True,
        enable_sector_weak_moneyflow_features=True,
    ) == f"{RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE}__tech21__fund0__sector14__cyq4__market6__marketprobe4__portfolio5"
    assert contract["schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE
    assert contract["feature_group_counts"]["market_env_probe"] == len(D1_MARKET_ENV_PROBE_FEATURE_NAMES)
    assert contract["feature_groups"]["market_env_probe"] == list(D1_MARKET_ENV_PROBE_FEATURE_NAMES)
    assert contract["enable_market_env_probe_features"] is True


def test_trading_env_feature_contract_includes_behavior_and_market12_probe_when_both_enabled() -> None:
    from strategies.ai_traders.trader_stable import (
        D1_MARKET_ENV_PROBE_FEATURE_NAMES,
        D1_STOCK_BEHAVIOR_FEATURE_NAMES,
        build_trading_env_feature_set_id,
        build_trading_env_observation_contract,
    )

    contract = build_trading_env_observation_contract(
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_probe_features=True,
        enable_stock_behavior_features=True,
        enable_sector_weak_moneyflow_features=True,
    )

    assert build_trading_env_feature_set_id(
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_probe_features=True,
        enable_stock_behavior_features=True,
        enable_sector_weak_moneyflow_features=True,
    ) == (
        f"{RL_OBSERVATION_SCHEMA_VERSION_BEHAVIOR_MARKET4}"
        "__tech21__fund0__sector14__cyq4__market6__marketprobe4__behavior5__portfolio5"
    )
    assert contract["schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_BEHAVIOR_MARKET4
    assert contract["feature_group_counts"]["market_env_probe"] == len(D1_MARKET_ENV_PROBE_FEATURE_NAMES)
    assert contract["feature_group_counts"]["stock_behavior"] == len(D1_STOCK_BEHAVIOR_FEATURE_NAMES)
    assert contract["feature_groups"]["market_env_probe"] == list(D1_MARKET_ENV_PROBE_FEATURE_NAMES)
    assert contract["feature_groups"]["stock_behavior"] == list(D1_STOCK_BEHAVIOR_FEATURE_NAMES)
    assert contract["enable_market_env_probe_features"] is True
    assert contract["enable_stock_behavior_features"] is True
