from __future__ import annotations

from dataclasses import dataclass
from typing import Self

import numpy as np
import pandas as pd
from stable_baselines3.common.base_class import BaseAlgorithm

from share.contracts.model_version_contracts import (
    RL_OBSERVATION_SCHEMA_VERSION_BASE,
    RL_OBSERVATION_SCHEMA_VERSION_BEHAVIOR_MARKET4,
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE,
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH,
    RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH_SECTOR_RAW,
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


def test_trading_env_sector_feature_names_exclude_weak_moneyflow_dims_in_formal_mainline() -> None:
    from strategies.ai_traders.trader_stable_observation import build_trading_env_feature_names

    feature_names = build_trading_env_feature_names(enable_sector_features=True)

    assert "industry_net_amount" in feature_names
    assert "concept_net_amount" in feature_names
    assert "industry_net_amount_rate" not in feature_names
    assert "concept_net_amount_rate" not in feature_names
    assert "industry_moneyflow_strength" not in feature_names
    assert "concept_moneyflow_strength" not in feature_names


def test_trading_env_d1_observation_contract_is_frozen() -> None:
    from share.contracts.market_env_contracts import D1_MARKET_ENV_AXIS_CANDIDATE_FEATURE_NAMES
    from strategies.ai_traders.trader_stable_observation import (
        D1_CYQ_FEATURE_NAMES,
        D1_DISTRIBUTION_RISK_CANDIDATE_FEATURE_NAMES,
        D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES,
        D1_SECTOR_FEATURE_NAMES,
        FUNDAMENTAL_FEATURE_NAMES,
        PORTFOLIO_FEATURE_NAMES,
        TECHNICAL_FEATURE_NAMES,
        TRADING_ENV_OBSERVATION_SCHEMA_VERSION,
        build_trading_env_feature_names,
        build_trading_env_feature_set_id,
        build_trading_env_observation_contract,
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
        "volume_ratio_10d",
        "relative_strength_20d",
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
    assert D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES == (
        "market_env_prob_high_volatility",
        "market_env_prob_low_volatility",
        "market_env_prob_trend_up",
        "market_env_prob_trend_down",
        "market_env_prob_neutral",
        "market_env_probability_top1",
        "market_env_probability_top2_margin",
        "market_env_probability_entropy",
        "market_env_probability_missing_flag",
    )
    assert D1_MARKET_ENV_AXIS_CANDIDATE_FEATURE_NAMES == (
        "market_env_trend_axis_score_candidate",
        "market_env_volatility_axis_score_candidate",
        "market_env_location_axis_score_candidate",
        "market_env_transition_axis_score_candidate",
        "market_env_confidence_stability_axis_score_candidate",
    )
    assert D1_DISTRIBUTION_RISK_CANDIDATE_FEATURE_NAMES == (
        "distribution_risk_score",
        "confidence_score",
        "rolling_3d_distribution_risk_score_mean",
        "rolling_3d_distribution_risk_score_max",
        "rolling_3d_confidence_score_mean",
        "rolling_3d_high_or_critical_days",
    )
    assert PORTFOLIO_FEATURE_NAMES == (
        "has_position",
        "position_ratio",
        "cash_ratio",
        "max_position_size",
        "position_room_ratio",
    )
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
    ) == f"{RL_OBSERVATION_SCHEMA_VERSION_BASE}__tech23__fund0__sector13__cyq4__market9__portfolio5"
    assert build_trading_env_observation_contract(
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
    ) == {
        "schema_version": RL_OBSERVATION_SCHEMA_VERSION_BASE,
        "feature_set_id": f"{RL_OBSERVATION_SCHEMA_VERSION_BASE}__tech23__fund0__sector13__cyq4__market9__portfolio5",
        "feature_names": list(expected_feature_names),
        "feature_count": len(expected_feature_names),
        "feature_groups": {
            "technical": list(TECHNICAL_FEATURE_NAMES),
            "fundamental": [],
            "sector": list(D1_SECTOR_FEATURE_NAMES),
            "cyq": list(D1_CYQ_FEATURE_NAMES),
            "market_env": list(D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES),
            "stock_behavior": [],
            "distribution_risk_candidate": [],
            "portfolio": list(PORTFOLIO_FEATURE_NAMES),
        },
        "feature_group_counts": {
            "technical": 23,
            "fundamental": 0,
            "sector": 13,
            "cyq": 4,
            "market_env": 9,
            "stock_behavior": 0,
            "distribution_risk_candidate": 0,
            "portfolio": 5,
        },
        "enable_sector_features": True,
        "enable_sector_weak_moneyflow_features": False,
        "enable_sector_raw_facts": False,
        "enable_cyq_features": True,
        "enable_market_env_features": True,
        "enable_market_env_raw_facts": False,
        "enable_market_env_raw_breadth": False,
        "enable_stock_behavior_features": False,
        "enable_distribution_risk_candidate_features": False,
    }


def test_trading_env_feature_contract_includes_stock_behavior_when_enabled() -> None:
    from strategies.ai_traders.trader_stable_observation import (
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
    ) == f"{RL_OBSERVATION_SCHEMA_VERSION_FORMAL}__tech23__fund0__sector13__cyq4__market9__behavior5__portfolio5"
    assert contract["schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert contract["feature_group_counts"]["stock_behavior"] == len(D1_STOCK_BEHAVIOR_FEATURE_NAMES)
    assert contract["feature_group_counts"]["sector"] == 13
    assert contract["feature_groups"]["stock_behavior"] == list(D1_STOCK_BEHAVIOR_FEATURE_NAMES)
    assert contract["enable_sector_weak_moneyflow_features"] is False
    assert contract["enable_stock_behavior_features"] is True
    assert contract["enable_distribution_risk_candidate_features"] is False


def test_trading_env_feature_contract_includes_distribution_risk_candidate_when_enabled() -> None:
    from strategies.ai_traders.trader_stable_observation import (
        D1_DISTRIBUTION_RISK_CANDIDATE_FEATURE_NAMES,
        build_trading_env_feature_set_id,
        build_trading_env_observation_contract,
    )

    contract = build_trading_env_observation_contract(
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_raw_facts=True,
        enable_stock_behavior_features=True,
        enable_distribution_risk_candidate_features=True,
    )

    assert build_trading_env_feature_set_id(
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_raw_facts=True,
        enable_stock_behavior_features=True,
        enable_distribution_risk_candidate_features=True,
    ) == (
        f"{RL_OBSERVATION_SCHEMA_VERSION_FORMAL}"
        "__tech23__fund0__sector13__cyq4__market16__behavior5__drisk6__portfolio5"
    )
    assert contract["schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert contract["feature_group_counts"]["distribution_risk_candidate"] == len(
        D1_DISTRIBUTION_RISK_CANDIDATE_FEATURE_NAMES
    )
    assert contract["feature_groups"]["distribution_risk_candidate"] == list(
        D1_DISTRIBUTION_RISK_CANDIDATE_FEATURE_NAMES
    )
    assert contract["enable_distribution_risk_candidate_features"] is True


def test_trading_env_feature_contract_uses_raw_env_facts_profile_when_enabled() -> None:
    from share.contracts.market_env_contracts import D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES
    from strategies.ai_traders.trader_stable_observation import build_trading_env_feature_set_id, build_trading_env_observation_contract

    contract = build_trading_env_observation_contract(
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_raw_facts=True,
        enable_stock_behavior_features=True,
    )

    assert build_trading_env_feature_set_id(
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_raw_facts=True,
        enable_stock_behavior_features=True,
    ) == f"{RL_OBSERVATION_SCHEMA_VERSION_FORMAL}__tech23__fund0__sector13__cyq4__market16__behavior5__portfolio5"
    assert contract["schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert contract["feature_group_counts"]["market_env"] == len(D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES)
    assert contract["feature_groups"]["market_env"] == list(D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES)
    assert contract["enable_market_env_raw_facts"] is True


def test_trading_env_feature_contract_uses_raw_env_facts_breadth_profile_when_enabled() -> None:
    from share.contracts.market_env_contracts import D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES
    from strategies.ai_traders.trader_stable_observation import build_trading_env_feature_set_id, build_trading_env_observation_contract

    contract = build_trading_env_observation_contract(
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_raw_facts=True,
        enable_market_env_raw_breadth=True,
        enable_stock_behavior_features=True,
    )

    assert build_trading_env_feature_set_id(
        enable_sector_features=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_raw_facts=True,
        enable_market_env_raw_breadth=True,
        enable_stock_behavior_features=True,
    ) == (
        f"{RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH}"
        "__tech23__fund0__sector13__cyq4__market21__behavior5__portfolio5"
    )
    assert contract["schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH
    assert contract["feature_group_counts"]["market_env"] == len(D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES)
    assert contract["feature_groups"]["market_env"] == list(D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES)
    assert contract["enable_market_env_raw_facts"] is True
    assert contract["enable_market_env_raw_breadth"] is True


def test_trading_env_feature_contract_uses_v10_2_sector_raw_no_state_profile_when_enabled() -> None:
    from share.contracts.market_env_contracts import D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES
    from strategies.ai_traders.trader_stable_observation import (
        D1_SECTOR_RAW_FACT_FEATURE_NAMES,
        build_trading_env_feature_set_id,
        build_trading_env_observation_contract,
    )

    contract = build_trading_env_observation_contract(
        enable_sector_features=True,
        enable_sector_raw_facts=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_raw_facts=True,
        enable_market_env_raw_breadth=True,
        enable_stock_behavior_features=True,
    )

    assert build_trading_env_feature_set_id(
        enable_sector_features=True,
        enable_sector_raw_facts=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_raw_facts=True,
        enable_market_env_raw_breadth=True,
        enable_stock_behavior_features=True,
    ) == (
        f"{RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH_SECTOR_RAW}"
        "__tech23__fund0__sector7__cyq4__market21__behavior5__portfolio5"
    )
    assert contract["schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_RAW_ENV_FACTS_BREADTH_SECTOR_RAW
    assert contract["feature_group_counts"]["sector"] == len(D1_SECTOR_RAW_FACT_FEATURE_NAMES)
    assert contract["feature_groups"]["sector"] == list(D1_SECTOR_RAW_FACT_FEATURE_NAMES)
    assert contract["feature_group_counts"]["market_env"] == len(D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES)
    assert contract["enable_sector_raw_facts"] is True
    forbidden = {
        "industry_net_amount",
        "concept_net_amount",
        "industry_flow_balance_ratio",
        "concept_flow_balance_ratio",
        "industry_net_amount_per_company",
        "sector_heat_level_code",
        "sector_heat_resonance_level_code",
        "sector_heat_trend_phase_code",
    }
    assert forbidden.isdisjoint(set(contract["feature_groups"]["sector"]))


def test_learning_fields_shadow_uses_v10_2_sector_raw_profile(monkeypatch, tmp_path) -> None:  # noqa: ANN001
    from zservices.training import rl_training_runtime as runtime

    contract = runtime._build_runtime_observation_contract(
        enable_fundamental=False,
        enable_sector_features=True,
        enable_sector_weak_moneyflow_features=False,
        enable_sector_raw_facts=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_raw_facts=True,
        enable_market_env_raw_breadth=True,
        enable_stock_behavior_features=True,
        env_family="seat_portfolio_v1",
        seat_symbol_count=8,
        seat_target_position_buckets=[0.0, 0.25, 0.5, 0.75, 1.0],
    )
    observed: dict[str, bool] = {}

    def fake_shadow_observation(**kwargs):  # noqa: ANN003
        observed["enable_sector_raw_facts"] = bool(kwargs.get("enable_sector_raw_facts"))
        return np.zeros(int(contract["feature_count"]), dtype=np.float32), {}, ["000001.SZ"]

    class DummyModel(BaseAlgorithm):
        def __init__(self) -> None:
            pass

        def _setup_model(self) -> None:
            pass

        def learn(
            self,
            total_timesteps: int,
            callback: object = None,
            log_interval: int = 100,
            tb_log_name: str = "run",
            reset_num_timesteps: bool = True,
            progress_bar: bool = False,
        ) -> Self:
            del total_timesteps, callback, log_interval, tb_log_name, reset_num_timesteps, progress_bar
            return self

        def predict(self, obs, deterministic=True):  # noqa: ANN001
            assert deterministic is True
            assert np.asarray(obs).shape == (int(contract["feature_count"]),)
            return np.asarray([0.5], dtype=np.float32), None

    monkeypatch.setattr(runtime, "_build_latest_seat_shadow_observation", fake_shadow_observation)

    out = runtime._build_learning_fields_shadow_artifact(
        model=DummyModel(),
        symbol_to_df={"000001.SZ": _make_ohlcv_df()},
        trader_type="stable",
        run_id="rl_stable_v10_2_shadow_test",
        as_of_date="2026-05-07",
        manifest_path=tmp_path / "manifest.json",
        out_path=tmp_path / "learning_fields_shadow.json",
        artifact_id="artifact_v10_2_shadow_test",
        initial_balance=100000.0,
        window_size=20,
        risk_params_override={},
        disable_dynamic_risk_scaling=True,
        enable_fundamental=False,
        enable_sector_features=True,
        enable_sector_raw_facts=True,
        enable_cyq_features=True,
        enable_market_env_features=True,
        enable_market_env_probe_features=False,
        enable_market_env_raw_facts=True,
        enable_market_env_raw_breadth=True,
        enable_stock_behavior_features=True,
        fundamental_analyzer=None,
        fundamental_config=None,
        state_standardization_mode="window",
        ready_for_learned_fields=False,
        blocked_reasons=["quality_gate_not_passed"],
        env_family="seat_portfolio_v1",
        seat_symbol_count=8,
        action_space_family="continuous_target_position",
        seat_target_position_buckets=[0.0, 0.25, 0.5, 0.75, 1.0],
    )

    assert out["status"] == "success"
    assert observed["enable_sector_raw_facts"] is True


def test_trading_env_feature_contract_includes_market12_probe_when_enabled() -> None:
    from strategies.ai_traders.trader_stable_observation import (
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
    ) == f"{RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE}__tech23__fund0__sector14__cyq4__market9__marketprobe4__portfolio5"
    assert contract["schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_MARKET4_PROBE
    assert contract["feature_group_counts"]["market_env_probe"] == len(D1_MARKET_ENV_PROBE_FEATURE_NAMES)
    assert contract["feature_groups"]["market_env_probe"] == list(D1_MARKET_ENV_PROBE_FEATURE_NAMES)
    assert contract["enable_market_env_probe_features"] is True


def test_trading_env_feature_contract_includes_behavior_and_market12_probe_when_both_enabled() -> None:
    from strategies.ai_traders.trader_stable_observation import (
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
        "__tech23__fund0__sector14__cyq4__market9__marketprobe4__behavior5__portfolio5"
    )
    assert contract["schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_BEHAVIOR_MARKET4
    assert contract["feature_group_counts"]["market_env_probe"] == len(D1_MARKET_ENV_PROBE_FEATURE_NAMES)
    assert contract["feature_group_counts"]["stock_behavior"] == len(D1_STOCK_BEHAVIOR_FEATURE_NAMES)
    assert contract["feature_groups"]["market_env_probe"] == list(D1_MARKET_ENV_PROBE_FEATURE_NAMES)
    assert contract["feature_groups"]["stock_behavior"] == list(D1_STOCK_BEHAVIOR_FEATURE_NAMES)
    assert contract["enable_market_env_probe_features"] is True
    assert contract["enable_stock_behavior_features"] is True
