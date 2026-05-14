'''
文件路径: tests/zservices/trading/test_trading_policy_service.py
文件名: test_trading_policy_service.py
主要功能/职责: 验证 TradingPolicy 的赚钱语义基线：
- 不机械清仓：持仓默认可 carry-forward，仅在预算/约束触发时卖出
- 买入更严格：入场阈值 + 买入换手预算
- 卖出稍宽松：卖出预算独立于买入
- 规则版止盈分批卖：根据成本价与最新价下调目标仓位
'''

from __future__ import annotations

from dataclasses import dataclass

from zservices.trading.trading_policy_service import apply_trading_policy, derive_policy_params


@dataclass(frozen=True)
class _Cfg:
    max_position_size: float = 0.6
    target_gross_exposure: float = 1.0


def test_policy_carry_forward_holdings_and_entry_threshold() -> None:
    cfg = _Cfg()

    portfolio = {
        'cash': 20000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.5, 'BBB': 0.3},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'BBB': {'close': 10.0, 'last_price': 10.0},
            'DDD': {'close': 10.0, 'last_price': 10.0},
            'CCC': {'close': 10.0, 'last_price': 10.0},
        },
    }

    signals = {
        'AAA': {'target_position': 0.5, 'team_score': 0.50},
        'DDD': {'target_position': 0.1, 'team_score': 0.90},
        'CCC': {'target_position': 0.1, 'team_score': 0.01},
    }

    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'medium': {
                'target_cash_ratio': 0.20,
                'max_daily_turnover_buy': 0.15,
                'max_daily_turnover_sell': 0.20,
                'entry_delta_score': 0.07,
            }
        },
        'take_profit_ladder': [],
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'medium'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0, 'BBB': 1000.0},
        cost_price_by_symbol={'AAA': 10.0, 'BBB': 10.0},
        policy_config_override=policy_override,
    )

    assert isinstance(diag, dict)
    assert diag.get('status') == 'success'

    assert float(adjusted.get('BBB', {}).get('target_position') or 0.0) > 0.0
    assert float(adjusted.get('CCC', {}).get('target_position') or 0.0) == 0.0
    assert float(adjusted.get('DDD', {}).get('target_position') or 0.0) > 0.0
    assert str((adjusted.get('CCC') or {}).get('policy_scope') or '') == 'global'
    assert str((adjusted.get('CCC') or {}).get('override_reason') or '') == 'trading_policy_target_zeroed'

    bud = diag.get('budgets') if isinstance(diag.get('budgets'), dict) else {}
    assert float(bud.get('max_daily_turnover_buy') or 0.0) <= float(bud.get('max_daily_turnover_sell') or 0.0)


def test_policy_entry_threshold_prefers_policy_entry_score_contract() -> None:
    cfg = _Cfg()

    portfolio = {
        'cash': 100000.0,
        'total_value': 100000.0,
        'positions': {},  # no holdings => q20=0, entry_threshold=entry_delta_score
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'BBB': {'close': 10.0, 'last_price': 10.0},
        },
    }

    # Both have tiny team_score (selection_score/raw_strength scale), but policy_entry_score is comparable ([0,1]).
    signals = {
        'AAA': {'target_position': 0.1, 'team_score': 0.002, 'policy_entry_score': 0.80},
        'BBB': {'target_position': 0.1, 'team_score': 0.003, 'policy_entry_score': 0.01},
    }

    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'medium': {
                'target_cash_ratio': 0.20,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.07,
            }
        },
        'take_profit_ladder': [],
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'medium'},
        portfolio=portfolio,
        shares_by_symbol={},
        cost_price_by_symbol={},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    assert float((diag.get('thresholds') or {}).get('entry_threshold_effective') or 0.0) == 0.07

    assert float(adjusted.get('AAA', {}).get('target_position') or 0.0) > 0.0
    assert float(adjusted.get('BBB', {}).get('target_position') or 0.0) == 0.0


def test_policy_take_profit_ladder_reduces_target() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 10000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.6},
        'market_data': {'AAA': {'close': 12.0, 'last_price': 12.0}},
    }
    signals = {'AAA': {'target_position': 0.6, 'team_score': 0.9}}

    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.10,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [{'profit_pct': 0.15, 'sell_fraction': 0.3333333333}],
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0},
        policy_config_override=policy_override,
    )

    assert isinstance(diag, dict)
    assert diag.get('status') == 'success'

    tgt = float(adjusted.get('AAA', {}).get('target_position') or 0.0)
    assert tgt < 0.6
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') == 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == 'trading_policy_target_reduced'


def test_policy_stop_loss_caps_to_mild_without_trend_evidence() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 10000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.5},
        'market_data': {'AAA': {'close': 9.0, 'last_price': 9.0}},
    }
    signals = {'AAA': {'target_position': 0.5, 'team_score': 0.9}}

    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.10,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 0.01,  # very tight, should not cap forced stop-loss sells
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'stop_loss_policy': {
            'enabled': True,
            'baseline_price': 'cost_price',
            'lookback_days': 60,
            'min_bars': 20,
            'trend_windows': {'short_ma_days': 5, 'long_ma_days': 20},
            'severity_ladders': [
                {'name': 'mild', 'loss_pct': 0.05, 'sell_fraction': 0.3333333333},
                {'name': 'medium', 'loss_pct': 0.08, 'sell_fraction': 0.5},
                {'name': 'severe', 'loss_pct': 0.12, 'sell_fraction': 1.0},
            ],
            'thresholds_by_context': {'team': {'default': {'loss_pct_multiplier': 1.0}}},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'environment': 'neutral', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    sl = diag.get('stop_loss') if isinstance(diag.get('stop_loss'), dict) else {}
    assert sl.get('status') == 'success'

    # Loss is 10%, but without trend evidence we cap to "mild" (1/3 sell).
    tgt = float(adjusted.get('AAA', {}).get('target_position') or 0.0)
    assert abs(tgt - (0.5 * (1.0 - 1.0 / 3.0))) < 1e-6
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') == 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == 'trading_policy_target_reduced'


def test_policy_stop_loss_allows_stronger_reduction_with_downtrend_evidence() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 10000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.5},
        'market_data': {'AAA': {'close': 9.0, 'last_price': 9.0}},
    }
    signals = {'AAA': {'target_position': 0.5, 'team_score': 0.9}}

    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.10,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'stop_loss_policy': {
            'enabled': True,
            'baseline_price': 'cost_price',
            'lookback_days': 60,
            'min_bars': 5,
            'trend_windows': {'short_ma_days': 2, 'long_ma_days': 4},
            'severity_ladders': [
                {'name': 'mild', 'loss_pct': 0.05, 'sell_fraction': 0.3333333333},
                {'name': 'medium', 'loss_pct': 0.08, 'sell_fraction': 0.5},
                {'name': 'severe', 'loss_pct': 0.12, 'sell_fraction': 1.0},
            ],
            'thresholds_by_context': {'team': {'default': {'loss_pct_multiplier': 1.0}}},
        },
    }

    closes = [10.5, 10.2, 10.0, 9.8, 9.6, 9.4, 9.2]
    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'environment': 'trend_down', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0},
        closes_by_symbol={'AAA': closes},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    sl = diag.get('stop_loss') if isinstance(diag.get('stop_loss'), dict) else {}
    assert sl.get('status') == 'success'

    # With downtrend evidence, the 10% loss can trigger "medium" (1/2 sell).
    tgt = float(adjusted.get('AAA', {}).get('target_position') or 0.0)
    assert abs(tgt - (0.5 * (1.0 - 0.5))) < 1e-6


def test_policy_preserves_trader_sell_as_seat_scope_when_target_unchanged() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)
    portfolio = {
        'cash': 10000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.5},
        'market_data': {'AAA': {'close': 9.0, 'last_price': 9.0}},
    }
    signals = {'AAA': {'target_position': 0.0, 'signal_action': 'sell', 'owner_trader': 'stable', 'seat_id': 'stable'}}
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {'low': {'target_cash_ratio': 0.10, 'max_daily_turnover_buy': 1.0, 'max_daily_turnover_sell': 1.0, 'entry_delta_score': 0.0}},
        'take_profit_ladder': [],
    }
    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0},
        policy_config_override=policy_override,
    )
    assert diag.get('status') == 'success'
    assert float((adjusted.get('AAA') or {}).get('target_position') or 0.0) == 0.0
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') != 'global'


def test_policy_below_65_confidence_market_env_falls_back_to_medium_risk() -> None:
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'risk_level_defaults': {
            'medium': {
                'target_cash_ratio': 0.20,
                'max_daily_turnover_buy': 0.30,
                'max_daily_turnover_sell': 0.40,
                'entry_delta_score': 0.05,
            },
            'high': {
                'target_cash_ratio': 0.80,
                'max_daily_turnover_buy': 0.05,
                'max_daily_turnover_sell': 0.90,
                'entry_delta_score': 0.50,
            },
        },
        'take_profit_ladder': [],
    }

    params, diag, _cfg = derive_policy_params(
        market_env_evidence={
            'status': 'success',
            'risk_level': 'high',
            'confidence': 0.60,
            'probability_distribution': {
                'high_volatility': 0.60,
                'low_volatility': 0.10,
                'trend_up': 0.10,
                'trend_down': 0.10,
                'neutral': 0.10,
            },
        },
        policy_config_override=policy_override,
    )

    assert params.risk_level == 'medium'
    assert params.target_cash_ratio == 0.20
    gate = diag.get('market_env_behavior_gate') or {}
    assert gate.get('allowed') is False


def test_policy_prefers_market_regime_4state_over_low_confidence_market_env() -> None:
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.10,
                'max_daily_turnover_buy': 0.30,
                'max_daily_turnover_sell': 0.40,
                'entry_delta_score': 0.03,
            },
            'medium': {
                'target_cash_ratio': 0.20,
                'max_daily_turnover_buy': 0.15,
                'max_daily_turnover_sell': 0.20,
                'entry_delta_score': 0.07,
            },
        },
        'take_profit_ladder': [],
    }

    params, diag, _cfg = derive_policy_params(
        market_env_evidence={
            'status': 'success',
            'risk_level': 'high',
            'confidence': 0.30,
            'probability_distribution': {
                'low_volatility': 0.30,
                'trend_up': 0.28,
                'neutral': 0.20,
                'trend_down': 0.12,
                'high_volatility': 0.10,
            },
        },
        market_regime_evidence={
            'position_cap_4_state_read': {
                'bucket_4_state': 'strong',
                'risk_floor_state': 'normal',
                'cap_if_promoted': 0.30,
                'reason': 'compat_normal_split_to_multi_index_strong',
                'used_for_behavior': True,
                'source': 'market_index_risk_facts.multi_index_read',
            }
        },
        policy_config_override=policy_override,
    )

    assert params.risk_level == 'low'
    assert params.target_cash_ratio == 0.10
    assert diag.get('risk_level_source') == 'market_regime_4state'
    regime = diag.get('market_regime_position') or {}
    assert regime.get('bucket_4_state') == 'strong'


def test_policy_keeps_behavior_gate_fallback_when_market_regime_4state_missing() -> None:
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'risk_level_defaults': {
            'medium': {
                'target_cash_ratio': 0.20,
                'max_daily_turnover_buy': 0.30,
                'max_daily_turnover_sell': 0.40,
                'entry_delta_score': 0.05,
            },
            'high': {
                'target_cash_ratio': 0.80,
                'max_daily_turnover_buy': 0.05,
                'max_daily_turnover_sell': 0.90,
                'entry_delta_score': 0.50,
            },
        },
        'take_profit_ladder': [],
    }

    params, diag, _cfg = derive_policy_params(
        market_env_evidence={
            'status': 'success',
            'risk_level': 'high',
            'confidence': 0.60,
            'probability_distribution': {
                'high_volatility': 0.60,
                'low_volatility': 0.10,
                'trend_up': 0.10,
                'trend_down': 0.10,
                'neutral': 0.10,
            },
        },
        market_regime_evidence={},
        policy_config_override=policy_override,
    )

    assert params.risk_level == 'medium'
    assert diag.get('risk_level_source') == 'market_env_behavior_gate_fallback'


def test_policy_keeps_conservative_default_when_market_regime_and_behavior_gate_missing() -> None:
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'risk_level_defaults': {
            'medium': {
                'target_cash_ratio': 0.20,
                'max_daily_turnover_buy': 0.15,
                'max_daily_turnover_sell': 0.20,
                'entry_delta_score': 0.07,
            },
            'high': {
                'target_cash_ratio': 0.80,
                'max_daily_turnover_buy': 0.05,
                'max_daily_turnover_sell': 0.90,
                'entry_delta_score': 0.50,
            },
        },
        'take_profit_ladder': [],
    }

    params, diag, _cfg = derive_policy_params(
        market_env_evidence={
            'status': 'success',
            'risk_level': 'high',
            'confidence': 0.90,
            'environment': 'trend_up',
            'trend_direction': 'upward',
            'volatility_state': 'low',
        },
        market_regime_evidence={},
        policy_config_override=policy_override,
    )

    assert params.risk_level == 'medium'
    assert diag.get('risk_level_source') == 'market_regime_missing_conservative_default'
