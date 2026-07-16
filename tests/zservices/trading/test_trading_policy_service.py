'''
文件路径: tests/zservices/trading/test_trading_policy_service.py
文件名: test_trading_policy_service.py
主要功能/职责: 验证 TradingPolicy 的 light formal 语义基线：
- 不机械清仓：未入选持仓不会被自动卖出，但当前 canonical 路径也不再由 TradingPolicy 补 missing-signal 旧仓行
- 买入表达默认保留：入场阈值只做 diagnostics，正式买入仍受预算/执行约束
- 卖出稍宽松：卖出预算独立于买入，硬风控优先
- 规则版止盈分批卖与 continuation 只保留 diagnostics/readback，不再直接改写正式 target
'''

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TypeAlias, TypeGuard

from tests.zservices.trading.trading_policy_test_helpers import (
    setup_structure_and_breadth_snapshot,
)
from zservices.trading.trading_policy_service import (
    apply_trading_policy,
    derive_policy_params,
    evaluate_stop_loss_signal,
)

SignalMap: TypeAlias = dict[str, dict[str, Any]]
DiagMap: TypeAlias = dict[str, Any]


@dataclass
class _Cfg:
    max_position_size: float = 0.6
    target_gross_exposure: float = 1.0


def _row(rows: SignalMap, symbol: str) -> DiagMap:
    row = rows.get(symbol)
    return row if isinstance(row, dict) else {}


def _section(mapping: object, key: str) -> DiagMap:
    if not isinstance(mapping, dict):
        return {}
    section = mapping.get(key)
    return section if isinstance(section, dict) else {}


def _subsection(mapping: object, key: str) -> DiagMap:
    if not isinstance(mapping, dict):
        return {}
    section = mapping.get(key)
    return section if isinstance(section, dict) else {}


def _is_json_object(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict) and all(isinstance(item_key, str) for item_key in value)


def _json_section(mapping: object, key: str) -> dict[str, object]:
    if not _is_json_object(mapping):
        return {}
    value = mapping.get(key)
    return value if _is_json_object(value) else {}


def _json_string_list(mapping: object, key: str) -> list[str]:
    if not _is_json_object(mapping):
        return []
    value = mapping.get(key)
    return value if isinstance(value, list) and all(isinstance(item, str) for item in value) else []


def _number(value: object, default: float = 0.0) -> float:
    if isinstance(value, str | int | float):
        return float(value)
    return default


def _target_position(rows: SignalMap, symbol: str, default: float = 0.0) -> float:
    return _number(_row(rows, symbol).get('target_position'), default)


def _row_text(rows: SignalMap, symbol: str, key: str) -> str:
    return str(_row(rows, symbol).get(key) or '')


def test_evaluate_stop_loss_signal_uses_formal_ladder_threshold() -> None:
    out = evaluate_stop_loss_signal(
        symbol='AAA',
        cost_price=10.0,
        current_price=9.49,
        market_env='unknown',
        closes=[10.0] * 60,
        plan_context='team',
    )

    assert out['status'] == 'success'
    assert out['signal'] == 'stop_loss'
    assert out['severity'] == 'mild'
    sell_fraction = out['sell_fraction']
    assert isinstance(sell_fraction, (int, float, str))
    assert abs(float(sell_fraction) - (1.0 / 3.0)) < 1e-9


def test_evaluate_stop_loss_signal_uses_frozen_override_without_derived_params(monkeypatch) -> None:
    policy_override = {
        'stop_loss_policy': {
            'enabled': True,
            'lookback_days': 60,
            'min_bars': 20,
            'trend_windows': {'short_ma_days': 5, 'long_ma_days': 20},
            'severity_ladders': [
                {'name': 'mild', 'loss_pct': 0.05, 'sell_fraction': 1.0 / 3.0},
                {'name': 'medium', 'loss_pct': 0.08, 'sell_fraction': 2.0 / 3.0},
            ],
            'thresholds_by_context': {'team': {'default': {'loss_pct_multiplier': 1.0}}},
        }
    }
    kwargs = {
        'symbol': 'AAA',
        'cost_price': 10.0,
        'current_price': 9.49,
        'market_env': 'unknown',
        'closes': [10.0] * 60,
        'plan_context': 'team',
        'policy_config_override': policy_override,
    }
    baseline = evaluate_stop_loss_signal(**kwargs)

    def _unexpected_derive_policy_params(**_kwargs: object) -> object:
        raise AssertionError('frozen override must not derive unrelated policy diagnostics')

    monkeypatch.setattr(
        'zservices.trading.trading_policy_service.derive_policy_params',
        _unexpected_derive_policy_params,
    )
    assert evaluate_stop_loss_signal(**kwargs) == baseline


def _held_keep_signal(*, owner_trader: str = 'stable', policy_entry_score: float = 0.70) -> DiagMap:
    return {
        'signal_action': 'hold',
        'seat_action_mode': 'held_keep',
        'owner_trader': owner_trader,
        'seat_id': owner_trader,
        'policy_entry_score': policy_entry_score,
    }


def test_policy_carry_forward_holdings_and_entry_threshold_diagnostics_only() -> None:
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

    signals: SignalMap = {
        'AAA': {'target_position': 0.5, 'team_score': 0.50},
        'BBB': _held_keep_signal(policy_entry_score=0.60),
        'DDD': {'target_position': 0.1, 'team_score': 0.90},
        'CCC': {'target_position': 0.1, 'team_score': 0.01},
    }

    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'medium': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.07,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': False,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'medium': 1.0},
            'max_gross_exposure_by_risk': {'medium': 1.0},
        },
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

    assert float(_row(adjusted, 'BBB').get('target_position') or 0.0) > 0.0
    assert float(_row(adjusted, 'CCC').get('target_position') or 0.0) > 0.0
    assert float(_row(adjusted, 'DDD').get('target_position') or 0.0) > 0.0

    bud = _section(diag, 'budgets')
    thr = _section(diag, 'thresholds')
    thr_behavior = _section(thr, 'entry_threshold_behavior')
    effects = _section(diag, 'effects')
    assert float(bud.get('max_daily_turnover_buy') or 0.0) <= float(bud.get('max_daily_turnover_sell') or 0.0)
    assert thr_behavior.get('status') == 'diagnostic_only'
    assert thr_behavior.get('reason') == 'formal_behavior_retired'
    assert thr_behavior.get('used_for_behavior') is False
    assert thr_behavior.get('no_behavior_change') is True
    assert thr_behavior.get('candidate_reject_symbols') == ['CCC']
    assert int(effects.get('entry_rejected') or 0) == 0
    assert int(effects.get('entry_threshold_candidate_rejected') or 0) == 1


def test_policy_non_default_team_plan_context_must_fail_closed_without_behavior_change() -> None:
    cfg = _Cfg()

    signals: SignalMap = {
        'AAA': {'target_position': 0.2, 'team_score': 0.8},
        'BBB': {'target_position': 0.1, 'team_score': 0.6},
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'medium'},
        portfolio={'cash': 100000.0, 'total_value': 100000.0, 'positions': {}},
        shares_by_symbol={},
        plan_context='stable',
    )

    boundary = _section(diag, 'formal_boundary')

    assert adjusted == signals
    assert diag.get('status') == 'skipped'
    assert diag.get('reason') == 'unsupported_plan_context_formal_boundary'
    assert diag.get('no_behavior_change') is True
    assert boundary.get('requested_plan_context') == 'stable'
    assert boundary.get('effective_plan_context') == 'unsupported'
    assert boundary.get('behavior_applied') is False


def test_policy_missing_signal_holding_is_soft_carried_forward_within_cap() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 60000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.4},
        'position_details': {
            'AAA': {
                'purchase_lots': [
                    {'buy_date': '2026-01-20', 'quantity': 600.0, 'cost_price': 9.8},
                    {'buy_date': '2026-01-24', 'quantity': 400.0, 'cost_price': 10.2},
                ],
            }
        },
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
        },
    }

    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': True,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 1.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals={'DDD': {'target_position': 0.01, 'policy_entry_score': 0.95}},
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    assert float(_row(adjusted, 'AAA').get('target_position') or 0.0) == 0.4
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') != 'global'
    assert float(_row(adjusted, 'DDD').get('target_position') or 0.0) == 0.01
    strategy = _section(_section(diag, 'budgets'), 'gross_exposure_cap_strategy')
    assert strategy.get('mode') == 'within_cap'
    assert strategy.get('carry_forward_soft_symbols') == ['AAA']
    assert strategy.get('cap_binding_with_explicit_targets') is False
    effects = _section(diag, 'effects')
    assert effects.get('carry_forward_without_exit_signal_symbols') == []
    assert int(effects.get('carry_forward_without_exit_signal_count') or 0) == 0
    aging = _section(effects, 'carry_forward_aging')
    assert aging.get('status') == 'diagnostic_only'
    assert aging.get('diagnostic_priority') == 'secondary'
    assert aging.get('not_primary_optimization_target') is True
    assert int(aging.get('sample_count') or 0) == 0
    assert int(_section(aging, 'latest_buy_trading_day_age').get('count') or 0) == 0


def test_policy_missing_signal_holding_is_retained_when_small_new_target_still_within_cap() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 55000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.4},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'DDD': {'close': 10.0, 'last_price': 10.0},
        },
    }

    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': True,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 1.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals={'DDD': {'target_position': 0.05, 'policy_entry_score': 0.95}},
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0, 'DDD': 10.0},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    assert float(_row(adjusted, 'AAA').get('target_position') or 0.0) == 0.4
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') != 'global'
    assert float(_row(adjusted, 'DDD').get('target_position') or 0.0) == 0.05
    strategy = _section(_section(diag, 'budgets'), 'gross_exposure_cap_strategy')
    assert strategy.get('mode') == 'within_cap'
    assert strategy.get('carry_forward_soft_symbols') == ['AAA']
    assert strategy.get('cap_binding_with_explicit_targets') is False
    effects = _section(diag, 'effects')
    assert effects.get('carry_forward_without_exit_signal_symbols') == []
    assert int(effects.get('carry_forward_without_exit_signal_count') or 0) == 0


def test_policy_missing_signal_holding_is_dropped_to_preserve_explicit_new_target_when_gross_exposure_is_tight() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=0.3)

    portfolio = {
        'cash': 60000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.4},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'DDD': {'close': 10.0, 'last_price': 10.0},
        },
    }
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': False,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 1.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals={'DDD': {'target_position': 0.3, 'policy_entry_score': 0.95}},
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        market_regime_evidence={
            'position_cap_4_state_read': {
                'bucket_4_state': 'normal',
                'used_for_behavior': True,
            }
        },
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0, 'DDD': 10.0},
        policy_config_override=policy_override,
    )

    strategy = _section(_section(diag, 'budgets'), 'gross_exposure_cap_strategy')
    assert diag.get('status') == 'success'
    assert strategy.get('mode') == 'explicit_targets_first_drop_soft_carry_forward'
    assert strategy.get('carry_forward_soft_symbols') == ['AAA']
    assert strategy.get('cap_binding_with_explicit_targets') is True
    assert float(_row(adjusted, 'DDD').get('target_position') or 0.0) == 0.3
    assert 'AAA' not in adjusted
    assert str(_row(adjusted, 'DDD').get('policy_scope') or '') != 'global'
    effects = _section(diag, 'effects')
    assert effects.get('carry_forward_without_exit_signal_symbols') == []
    assert int(effects.get('carry_forward_without_exit_signal_count') or 0) == 0


def test_policy_explicit_zero_target_must_not_be_carried_forward() -> None:
    cfg = _Cfg()

    portfolio = {
        'cash': 20000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.4, 'BBB': 0.2},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'BBB': {'close': 10.0, 'last_price': 10.0},
            'DDD': {'close': 10.0, 'last_price': 10.0},
        },
    }

    signals: SignalMap = {
        'AAA': {'target_position': 0.0, 'policy_entry_score': 0.90},
        'BBB': _held_keep_signal(policy_entry_score=0.80),
        'DDD': {'target_position': 0.1, 'policy_entry_score': 0.95},
    }

    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': True,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 1.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        market_regime_evidence={'position_cap_4_state_read': {'bucket_4_state': 'strong', 'used_for_behavior': True}},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0, 'BBB': 1000.0},
        cost_price_by_symbol={'AAA': 10.0, 'BBB': 10.0},
        policy_config_override=policy_override,
    )

    assert _target_position(adjusted, 'AAA', default=1.0) == 0.0
    assert float(_row(adjusted, 'BBB').get('target_position') or 0.0) > 0.0
    assert float(_row(adjusted, 'DDD').get('target_position') or 0.0) > 0.0

    turnover = _section(_section(diag, 'effects'), 'turnover_estimated')
    assert float(turnover.get('sell_forced') or 0.0) >= 0.39


def test_policy_explicit_sell_action_must_not_be_carried_forward_or_regrown() -> None:
    cfg = _Cfg(max_position_size=0.6, target_gross_exposure=1.0)

    portfolio = {
        'cash': 30000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.4},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'DDD': {'close': 10.0, 'last_price': 10.0},
        },
    }

    signals: SignalMap = {
        'AAA': {'signal_action': 'sell', 'policy_entry_score': 0.90},
        'DDD': {'target_position': 0.2, 'policy_entry_score': 0.95},
    }

    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': True,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 1.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0, 'DDD': 10.0},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    aaa_target = _row(adjusted, 'AAA').get('target_position')
    assert aaa_target is not None
    assert float(aaa_target) == 0.0
    assert float(_row(adjusted, 'DDD').get('target_position') or 0.0) == 0.2
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') != 'global'
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == ''
    effects = _section(diag, 'effects')
    assert effects.get('carry_forward_without_exit_signal_symbols') == []
    assert int(effects.get('carry_forward_without_exit_signal_count') or 0) == 0
    turnover = _section(effects, 'turnover_estimated')
    assert float(turnover.get('sell_forced') or 0.0) >= 0.39


def test_policy_explicit_sell_action_with_stale_positive_target_keeps_upstream_exit_owner_readout() -> None:
    cfg = _Cfg(max_position_size=0.6, target_gross_exposure=1.0)

    portfolio = {
        'cash': 30000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.4},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'DDD': {'close': 10.0, 'last_price': 10.0},
        },
    }

    signals: SignalMap = {
        'AAA': {
            'signal_action': 'sell',
            'target_position': 0.4,
            'policy_entry_score': 0.90,
            'policy_scope': 'global',
            'override_reason': 'trading_policy_target_gross_exposure_cap',
            'carry_forward_age_detail': {'status': 'ok', 'symbol': 'AAA'},
        },
        'DDD': {'target_position': 0.2, 'policy_entry_score': 0.95},
    }

    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': True,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 1.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0, 'DDD': 10.0},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    aaa_target = _row(adjusted, 'AAA').get('target_position')
    assert aaa_target is not None
    assert float(aaa_target) == 0.0
    assert float(_row(adjusted, 'DDD').get('target_position') or 0.0) == 0.2
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') != 'global'
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == ''
    assert 'carry_forward_age_detail' not in _row(adjusted, 'AAA')
    effects = _section(diag, 'effects')
    assert effects.get('carry_forward_without_exit_signal_symbols') == []
    assert int(effects.get('carry_forward_without_exit_signal_count') or 0) == 0


def test_policy_explicit_hold_without_target_keeps_upstream_hold_owner_readout() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 50000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.5},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
        },
    }

    signals: SignalMap = {
        'AAA': {
            'signal_action': 'hold',
            'seat_action_mode': 'held_keep',
            'owner_trader': 'stable',
            'seat_id': 'stable',
            'policy_entry_score': 0.70,
            'policy_scope': 'global',
            'override_reason': 'trading_policy_turnover_sell_budget_cap',
            'carry_forward_age_detail': {'status': 'ok', 'symbol': 'AAA'},
        }
    }

    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': False,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 1.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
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
    assert float(_row(adjusted, 'AAA').get('target_position') or 0.0) == 0.5
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') != 'global'
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == ''
    assert 'carry_forward_age_detail' not in _row(adjusted, 'AAA')
    effects = _section(diag, 'effects')
    assert effects.get('carry_forward_without_exit_signal_symbols') == []
    assert int(effects.get('carry_forward_without_exit_signal_count') or 0) == 0
    assert ((effects.get('unclassified_override_reason_symbols') or []) == [])
    assert int(effects.get('unclassified_override_reason_count') or 0) == 0


def test_policy_explicit_reduce_without_target_keeps_upstream_reduce_owner_readout() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 50000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.5},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
        },
    }

    signals: SignalMap = {
        'AAA': {
            'signal_action': 'reduce',
            'seat_action_mode': 'held_reduce',
            'owner_trader': 'stable',
            'seat_id': 'stable',
            'policy_entry_score': 0.70,
        }
    }

    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': False,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 1.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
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
    assert float(_row(adjusted, 'AAA').get('target_position') or 0.0) == 0.5
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') != 'global'
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == ''
    effects = _section(diag, 'effects')
    assert effects.get('carry_forward_without_exit_signal_symbols') == []
    assert int(effects.get('carry_forward_without_exit_signal_count') or 0) == 0
    assert ((effects.get('unclassified_override_reason_symbols') or []) == [])
    assert int(effects.get('unclassified_override_reason_count') or 0) == 0


def test_policy_idle_cash_deployment_reports_no_upstream_buy_intent_when_only_carry_forward_exists() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 60000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.4},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
        },
    }

    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 0.2,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': True,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 1.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals={'AAA': {'target_position': 0.4, 'policy_entry_score': 0.95}},
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    assert float(_row(adjusted, 'AAA').get('target_position') or 0.0) == 0.4
    cash_deployment = _section(_section(diag, 'effects'), 'cash_deployment')
    assert cash_deployment.get('reason') == 'no_upstream_buy_intent'
    assert int(cash_deployment.get('buy_request_symbol_count') or 0) == 0
    assert cash_deployment.get('buy_request_symbols_preview') == []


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
    signals: SignalMap = {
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
    thr = _section(diag, 'thresholds')
    thr_behavior = _section(thr, 'entry_threshold_behavior')
    assert float(thr.get('entry_threshold_effective') or 0.0) == 0.07

    assert float(_row(adjusted, 'AAA').get('target_position') or 0.0) > 0.0
    assert float(_row(adjusted, 'BBB').get('target_position') or 0.0) > 0.0
    assert thr_behavior.get('status') == 'diagnostic_only'
    assert thr_behavior.get('candidate_reject_symbols') == ['BBB']


def test_policy_entry_threshold_clamps_to_score_ceiling() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 50000.0,
        'total_value': 100000.0,
        'positions': {'HOLD': 0.5},
        'market_data': {
            'HOLD': {'close': 10.0, 'last_price': 10.0},
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'BBB': {'close': 10.0, 'last_price': 10.0},
        },
    }

    signals: SignalMap = {
        'HOLD': {'target_position': 0.5, 'policy_entry_score': 1.0},
        'AAA': {'target_position': 0.1, 'policy_entry_score': 1.0},
        'BBB': {'target_position': 0.1, 'policy_entry_score': 0.99},
    }

    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.05,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': True,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 1.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={'HOLD': 1000.0},
        cost_price_by_symbol={'HOLD': 10.0},
        policy_config_override=policy_override,
    )

    thr = _section(diag, 'thresholds')
    assert float(thr.get('entry_threshold_raw_before_ceiling') or 0.0) == 1.07
    assert float(thr.get('entry_threshold_ceiling') or 0.0) == 1.0
    assert thr.get('entry_threshold_ceiling_applied') is True
    assert float(thr.get('entry_threshold_effective') or 0.0) == 1.0
    assert (_section(thr, 'entry_threshold_behavior').get('candidate_reject_symbols') or []) == ['BBB']

    assert float(_row(adjusted, 'AAA').get('target_position') or 0.0) > 0.0
    assert float(_row(adjusted, 'BBB').get('target_position') or 0.0) > 0.0


def test_policy_entry_threshold_skips_held_symbols_without_comparable_score() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 30000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.4, 'LEGACY': 0.2},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'LEGACY': {'close': 10.0, 'last_price': 10.0},
            'NEW': {'close': 10.0, 'last_price': 10.0},
        },
    }

    signals: SignalMap = {
        'AAA': {'target_position': 0.4, 'policy_entry_score': 0.80},
        'NEW': {'target_position': 0.2, 'policy_entry_score': 0.75},
    }

    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'medium': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': True,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'medium': 1.0},
            'max_gross_exposure_by_risk': {'medium': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'medium'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0, 'LEGACY': 1000.0},
        cost_price_by_symbol={'AAA': 10.0, 'LEGACY': 10.0},
        policy_config_override=policy_override,
    )

    thr = _section(diag, 'thresholds')
    assert float(thr.get('entry_threshold_effective') or 0.0) == 0.8
    assert (_section(thr, 'entry_threshold_behavior').get('candidate_reject_symbols') or []) == ['NEW']
    assert float(_row(adjusted, 'NEW').get('target_position') or 0.0) > 0.0


def test_policy_take_profit_ladder_is_diagnostics_only() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 10000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.6},
        'market_data': {'AAA': {'close': 12.0, 'last_price': 12.0}},
    }
    signals: SignalMap = {'AAA': {'target_position': 0.6, 'team_score': 0.9}}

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

    thr = _section(diag, 'thresholds')
    tp_behavior = _section(thr, 'take_profit_ladder_behavior')
    effects = _section(diag, 'effects')
    tgt = float(_row(adjusted, 'AAA').get('target_position') or 0.0)
    assert abs(tgt - 0.6) < 1e-6
    assert tp_behavior.get('status') == 'diagnostic_only'
    assert tp_behavior.get('reason') == 'formal_behavior_retired'
    assert tp_behavior.get('used_for_behavior') is False
    assert tp_behavior.get('candidate_reduce_symbols') == ['AAA']
    assert int(effects.get('take_profit_applied_symbols') or 0) == 0
    assert effects.get('take_profit_candidate_reduced_symbols') == ['AAA']


def test_policy_v32_strong_confirmed_slows_take_profit_reduction(tmp_path, monkeypatch) -> None:
    import zservices.trading.trading_policy_service as m

    setup_structure_and_breadth_snapshot(
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        module=m,
        breadth=0.75,
        symbol_readout_map={
            'AAA': {
                'trade_date': '2026-05-13',
                'structure_scores': {
                    'pullback_quality': 0.52,
                    'distribution_risk_score': 0.21,
                },
            }
        },
    )

    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)
    portfolio = {
        'cash': 10000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.6},
        'market_data': {'AAA': {'close': 12.0, 'last_price': 12.0}},
    }
    signals: SignalMap = {'AAA': {'target_position': 0.6, 'policy_entry_score': 0.90}}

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
        as_of_date='2026-05-13',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        market_regime_evidence={'position_cap_4_state_read': {'bucket_4_state': 'strong', 'used_for_behavior': True}},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0},
        policy_config_override=policy_override,
    )

    tgt = float(_row(adjusted, 'AAA').get('target_position') or 0.0)
    thr = _section(diag, 'thresholds')
    tp_behavior = _section(thr, 'take_profit_ladder_behavior')
    assert abs(tgt - 0.6) < 1e-6
    effects = _section(diag, 'effects')
    assert tp_behavior.get('candidate_reduce_symbols') == ['AAA']
    assert tp_behavior.get('candidate_slowdown_symbols') == ['AAA']
    assert int(effects.get('take_profit_slowdown_applied_symbols') or 0) == 0
    assert effects.get('take_profit_slowdown_symbol_list') == []
    assert effects.get('take_profit_slowdown_candidate_symbols') == ['AAA']


def test_policy_v32_strong_confirmed_does_not_override_explicit_sell(tmp_path, monkeypatch) -> None:
    import zservices.trading.trading_policy_service as m

    setup_structure_and_breadth_snapshot(
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        module=m,
        breadth=0.75,
        symbol_readout_map={
            'AAA': {
                'trade_date': '2026-05-13',
                'structure_scores': {
                    'pullback_quality': 0.52,
                    'distribution_risk_score': 0.21,
                },
            }
        },
    )

    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)
    portfolio = {
        'cash': 10000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.6},
        'market_data': {'AAA': {'close': 12.0, 'last_price': 12.0}},
    }
    signals: SignalMap = {'AAA': {'target_position': 0.0, 'policy_entry_score': 0.90, 'signal_action': 'sell'}}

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
        as_of_date='2026-05-13',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        market_regime_evidence={'position_cap_4_state_read': {'bucket_4_state': 'strong', 'used_for_behavior': True}},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0},
        policy_config_override=policy_override,
    )

    tgt = float(_row(adjusted, 'AAA').get('target_position') or 0.0)
    assert tgt == 0.0
    effects = _section(diag, 'effects')
    assert int(effects.get('take_profit_slowdown_applied_symbols') or 0) == 0
    assert effects.get('take_profit_slowdown_symbol_list') == []


def test_policy_stop_loss_caps_to_mild_without_trend_evidence() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 10000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.5},
        'market_data': {
            'AAA': {'close': 9.0, 'last_price': 9.0},
            'DDD': {'close': 10.0, 'last_price': 10.0},
        },
    }
    signals: SignalMap = {'AAA': {'target_position': 0.5, 'team_score': 0.9}}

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
    sl = _section(diag, 'stop_loss')
    assert sl.get('status') == 'success'

    # Loss is 10%, but without trend evidence we cap to "mild" (1/3 sell).
    tgt = float(_row(adjusted, 'AAA').get('target_position') or 0.0)
    assert abs(tgt - (0.5 * (1.0 - 1.0 / 3.0))) < 1e-6
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') == 'global'
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == 'trading_policy_stop_loss_enforced'


def test_policy_stop_loss_allows_stronger_reduction_with_downtrend_evidence() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 10000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.5},
        'market_data': {'AAA': {'close': 9.0, 'last_price': 9.0}},
    }
    signals: SignalMap = {'AAA': {'target_position': 0.5, 'team_score': 0.9}}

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
    sl = _section(diag, 'stop_loss')
    assert sl.get('status') == 'success'

    # With downtrend evidence, the 10% loss can trigger "medium" (1/2 sell).
    tgt = float(_row(adjusted, 'AAA').get('target_position') or 0.0)
    assert abs(tgt - (0.5 * (1.0 - 0.5))) < 1e-6
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') == 'global'
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == 'trading_policy_stop_loss_enforced'


def test_policy_max_position_size_cap_uses_dedicated_override_reason() -> None:
    cfg = _Cfg(max_position_size=0.3, target_gross_exposure=1.0)

    portfolio = {
        'cash': 50000.0,
        'total_value': 100000.0,
        'positions': {},
        'market_data': {'AAA': {'close': 10.0, 'last_price': 10.0}},
    }
    signals: SignalMap = {'AAA': {'target_position': 0.6, 'policy_entry_score': 0.95}}
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': True,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 1.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        market_regime_evidence={
            'position_cap_4_state_read': {
                'bucket_4_state': 'normal',
                'used_for_behavior': True,
            }
        },
        portfolio=portfolio,
        shares_by_symbol={},
        cost_price_by_symbol={},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    assert float(_row(adjusted, 'AAA').get('target_position') or 0.0) == 0.3
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') == 'global'
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == 'trading_policy_max_position_size_cap'


def test_policy_target_gross_exposure_cap_uses_dedicated_override_reason() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=0.5)

    portfolio = {
        'cash': 100000.0,
        'total_value': 100000.0,
        'positions': {},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'BBB': {'close': 10.0, 'last_price': 10.0},
        },
    }
    signals: SignalMap = {
        'AAA': {'target_position': 0.3, 'policy_entry_score': 0.95},
        'BBB': {'target_position': 0.3, 'policy_entry_score': 0.20},
    }
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': False,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 1.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        market_regime_evidence={
            'position_cap_4_state_read': {
                'bucket_4_state': 'normal',
                'used_for_behavior': True,
            }
        },
        portfolio=portfolio,
        shares_by_symbol={},
        cost_price_by_symbol={},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    strategy = _section(_section(diag, 'budgets'), 'gross_exposure_cap_strategy')
    assert strategy.get('mode') == 'proportional_buy_delta_compress'
    assert float(_row(adjusted, 'AAA').get('target_position') or 0.0) == 0.25
    assert float(_row(adjusted, 'BBB').get('target_position') or 0.0) == 0.25
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') == 'global'
    assert str(_row(adjusted, 'BBB').get('policy_scope') or '') == 'global'
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == 'trading_policy_target_gross_exposure_cap'
    assert str(_row(adjusted, 'BBB').get('override_reason') or '') == 'trading_policy_target_gross_exposure_cap'


def test_policy_target_gross_exposure_cap_overwrites_stale_upstream_override_reason() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=0.5)

    portfolio = {
        'cash': 100000.0,
        'total_value': 100000.0,
        'positions': {},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'BBB': {'close': 10.0, 'last_price': 10.0},
        },
    }
    signals: SignalMap = {
        'AAA': {
            'target_position': 0.3,
            'policy_entry_score': 0.95,
            'policy_scope': 'seat',
            'override_reason': 'seat_local_budget_reduce',
        },
        'BBB': {'target_position': 0.3, 'policy_entry_score': 0.20},
    }
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': False,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 1.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        market_regime_evidence={
            'position_cap_4_state_read': {
                'bucket_4_state': 'normal',
                'used_for_behavior': True,
            }
        },
        portfolio=portfolio,
        shares_by_symbol={},
        cost_price_by_symbol={},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') == 'global'
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == 'trading_policy_target_gross_exposure_cap'
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') != 'seat_local_budget_reduce'


def test_policy_target_gross_exposure_cap_overwrites_stale_global_override_reason() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=0.5)

    portfolio = {
        'cash': 100000.0,
        'total_value': 100000.0,
        'positions': {},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'BBB': {'close': 10.0, 'last_price': 10.0},
        },
    }
    signals: SignalMap = {
        'AAA': {
            'target_position': 0.3,
            'policy_entry_score': 0.95,
            'policy_scope': 'global',
            'override_reason': 'legacy_global_reason_should_be_replaced',
        },
        'BBB': {'target_position': 0.3, 'policy_entry_score': 0.20},
    }
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': False,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 1.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        market_regime_evidence={
            'position_cap_4_state_read': {
                'bucket_4_state': 'normal',
                'used_for_behavior': True,
            }
        },
        portfolio=portfolio,
        shares_by_symbol={},
        cost_price_by_symbol={},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') == 'global'
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == 'trading_policy_target_gross_exposure_cap'
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') != 'legacy_global_reason_should_be_replaced'


def test_policy_turnover_buy_budget_cap_is_diagnostics_only_and_keeps_raw_target() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 100000.0,
        'total_value': 100000.0,
        'positions': {},
        'market_data': {'AAA': {'close': 10.0, 'last_price': 10.0}},
    }
    signals: SignalMap = {'AAA': {'target_position': 0.6, 'policy_entry_score': 0.95}}
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 0.2,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': False,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 0.2,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 0.2},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={},
        cost_price_by_symbol={},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    assert float(_row(adjusted, 'AAA').get('target_position') or 0.0) == 0.6
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') != 'global'
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == ''
    boundary = _section(_section(diag, 'budgets'), 'turnover_buy_budget_behavior_boundary')
    assert boundary.get('status') == 'diagnostic_only'
    assert boundary.get('used_for_behavior') is False


def test_policy_turnover_buy_budget_cap_zeroed_buy_stays_diagnostics_only() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 100000.0,
        'total_value': 100000.0,
        'positions': {},
        'market_data': {'AAA': {'close': 10.0, 'last_price': 10.0}},
    }
    signals: SignalMap = {'AAA': {'target_position': 0.2, 'policy_entry_score': 0.95}}
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 0.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': False,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 0.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 0.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        market_regime_evidence={
            'position_cap_4_state_read': {
                'bucket_4_state': 'normal',
                'used_for_behavior': True,
            }
        },
        portfolio=portfolio,
        shares_by_symbol={},
        cost_price_by_symbol={},
        policy_config_override=policy_override,
    )

    assert float(_row(adjusted, 'AAA').get('target_position') or 0.0) == 0.2
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == ''
    assert (_section(diag, 'effects').get('turnover_buy_budget_capped_symbols') or []) == ['AAA']
    boundary = _section(_section(diag, 'budgets'), 'turnover_buy_budget_behavior_boundary')
    assert boundary.get('status') == 'diagnostic_only'


def test_policy_turnover_buy_budget_cap_micro_buy_is_diagnostics_only() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 10000.0,
        'total_value': 10000.0,
        'positions': {},
        'market_data': {'AAA': {'close': 50.0, 'last_price': 50.0}},
    }
    signals: SignalMap = {'AAA': {'target_position': 0.3, 'policy_entry_score': 0.95}}
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 0.005,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': False,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 0.005,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 0.005},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={},
        cost_price_by_symbol={},
        policy_config_override=policy_override,
    )

    assert float(_row(adjusted, 'AAA').get('target_position') or 0.0) == 0.3
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == ''
    assert (_section(diag, 'effects').get('turnover_buy_micro_blocked_symbols') or []) == ['AAA']


def test_policy_turnover_sell_budget_cap_uses_dedicated_override_reason() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 40000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.6},
        'market_data': {'AAA': {'close': 10.0, 'last_price': 10.0}},
    }
    signals: SignalMap = {'AAA': {'target_position': 0.1, 'policy_entry_score': 0.40}}
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 0.2,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': False,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 1.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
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
    assert abs(float(_row(adjusted, 'AAA').get('target_position') or 0.0) - 0.4) < 1e-9
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') == 'global'
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == 'trading_policy_turnover_sell_budget_cap'
    boundary = _section(_section(diag, 'budgets'), 'turnover_sell_budget_behavior_boundary')
    assert boundary.get('status') == 'behavior_active'
    assert boundary.get('used_for_behavior') is True
    assert boundary.get('reason') == 'ordinary_non_forced_reduce_pacing_only'
    assert boundary.get('formal_target_owner') == 'upstream_raw_target_position'
    assert boundary.get('forced_sell_budget_bypassed') is True


def test_policy_explicit_sell_must_not_be_scaled_down_by_regular_sell_budget() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 0.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.6, 'BBB': 0.4},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'BBB': {'close': 10.0, 'last_price': 10.0},
        },
    }
    signals: SignalMap = {
        'AAA': {'target_position': 0.0, 'signal_action': 'sell', 'policy_entry_score': 0.95},
        'BBB': {'target_position': 0.1, 'policy_entry_score': 0.40},
    }
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 0.2,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': False,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 1.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0, 'BBB': 1000.0},
        cost_price_by_symbol={'AAA': 10.0, 'BBB': 10.0},
        policy_config_override=policy_override,
    )

    turnover = _section(_section(diag, 'effects'), 'turnover_estimated')
    assert diag.get('status') == 'success'
    assert float(_row(adjusted, 'AAA').get('target_position') or 0.0) == 0.0
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') != 'global'
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == ''
    assert abs(float(_row(adjusted, 'BBB').get('target_position') or 0.0) - 0.2) < 1e-9
    assert str(_row(adjusted, 'BBB').get('override_reason') or '') == 'trading_policy_turnover_sell_budget_cap'
    assert abs(float(turnover.get('sell_forced') or 0.0) - 0.6) < 1e-9
    assert abs(float(turnover.get('sell_raw') or 0.0) - 0.9) < 1e-9
    assert abs(float(turnover.get('sell') or 0.0) - 0.8) < 1e-9


def test_policy_explicit_zero_target_for_held_position_must_not_be_scaled_down_by_regular_sell_budget() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 0.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.6, 'BBB': 0.4},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'BBB': {'close': 10.0, 'last_price': 10.0},
        },
    }
    signals: SignalMap = {
        'AAA': {'target_position': 0.0, 'policy_entry_score': 0.95},
        'BBB': {'target_position': 0.1, 'policy_entry_score': 0.40},
    }
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 0.2,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': False,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 1.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0, 'BBB': 1000.0},
        cost_price_by_symbol={'AAA': 10.0, 'BBB': 10.0},
        policy_config_override=policy_override,
    )

    turnover = _section(_section(diag, 'effects'), 'turnover_estimated')
    assert diag.get('status') == 'success'
    assert float(_row(adjusted, 'AAA').get('target_position') or 0.0) == 0.0
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') != 'global'
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == ''
    assert abs(float(_row(adjusted, 'BBB').get('target_position') or 0.0) - 0.2) < 1e-9
    assert str(_row(adjusted, 'BBB').get('override_reason') or '') == 'trading_policy_turnover_sell_budget_cap'
    assert abs(float(turnover.get('sell_forced') or 0.0) - 0.6) < 1e-9
    assert abs(float(turnover.get('sell_raw') or 0.0) - 0.9) < 1e-9
    assert abs(float(turnover.get('sell') or 0.0) - 0.8) < 1e-9


def test_policy_carry_forward_with_stop_loss_uses_dedicated_override_reason() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 10000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.5},
        'market_data': {'AAA': {'close': 9.0, 'last_price': 9.0}},
    }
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
            'min_bars': 20,
            'trend_windows': {'short_ma_days': 5, 'long_ma_days': 20},
            'severity_ladders': [
                {'name': 'mild', 'loss_pct': 0.05, 'sell_fraction': 0.3333333333},
                {'name': 'medium', 'loss_pct': 0.08, 'sell_fraction': 0.5},
            ],
            'thresholds_by_context': {'team': {'default': {'loss_pct_multiplier': 1.0}}},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals={
            'AAA': _held_keep_signal(policy_entry_score=0.90),
            'DDD': {'target_position': 0.01, 'policy_entry_score': 0.95},
        },
        market_env_evidence={'status': 'success', 'environment': 'neutral', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0, 'DDD': 10.0},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    assert float(_row(adjusted, 'AAA').get('target_position') or 0.0) < 0.5
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') == 'global'
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == 'trading_policy_stop_loss_enforced'


def test_policy_carry_forward_with_max_position_cap_uses_dedicated_override_reason() -> None:
    cfg = _Cfg(max_position_size=0.3, target_gross_exposure=1.0)

    portfolio = {
        'cash': 70000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.5},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'DDD': {'close': 10.0, 'last_price': 10.0},
        },
    }
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': False,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 1.0,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 1.0},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals={
            'AAA': _held_keep_signal(policy_entry_score=0.90),
            'DDD': {'target_position': 0.01, 'policy_entry_score': 0.95},
        },
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0, 'DDD': 10.0},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    assert float(_row(adjusted, 'AAA').get('target_position') or 0.0) == 0.3
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') == 'global'
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == 'trading_policy_max_position_size_cap'


def test_policy_carry_forward_over_max_position_is_kept_at_max_pos_when_only_buy_budget_is_tight() -> None:
    cfg = _Cfg(max_position_size=0.3, target_gross_exposure=1.0)

    portfolio = {
        'cash': 70000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.5},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'DDD': {'close': 10.0, 'last_price': 10.0},
        },
    }
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 0.05,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': False,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 0.05,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 0.05},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals={
            'AAA': _held_keep_signal(policy_entry_score=0.90),
            'DDD': {'target_position': 0.2, 'policy_entry_score': 0.95},
        },
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0, 'DDD': 10.0},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    assert float(_row(adjusted, 'AAA').get('target_position') or 0.0) == 0.3
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == 'trading_policy_max_position_size_cap'
    assert (_section(diag, 'effects').get('carry_forward_max_position_dropped_symbols') or []) == []


def test_policy_current_formal_paths_do_not_emit_generic_target_reduce_or_raise() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 30000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.6, 'BBB': 0.2},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'BBB': {'close': 10.0, 'last_price': 10.0},
            'CCC': {'close': 10.0, 'last_price': 10.0},
        },
    }
    signals: SignalMap = {
        'AAA': {'target_position': 0.1, 'policy_entry_score': 0.40},
        'BBB': _held_keep_signal(policy_entry_score=0.60),
        'CCC': {'target_position': 0.6, 'policy_entry_score': 0.95},
    }
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.0,
                'max_daily_turnover_buy': 0.2,
                'max_daily_turnover_sell': 0.2,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
        'idle_cash_deployment': {
            'enabled': False,
            'min_cash_ratio_above_target': 0.0,
            'deployment_fraction': 1.0,
            'max_daily_turnover_buy_cap': 0.2,
            'min_cash_buffer_ratio': 0.0,
            'max_daily_turnover_buy_cap_by_risk': {'low': 0.2},
            'max_gross_exposure_by_risk': {'low': 1.0},
        },
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-01-26',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        market_regime_evidence={'position_cap_4_state_read': {'bucket_4_state': 'strong', 'used_for_behavior': True}},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0, 'BBB': 1000.0},
        cost_price_by_symbol={'AAA': 10.0, 'BBB': 10.0, 'CCC': 10.0},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    reasons = {
        str((row or {}).get('override_reason') or '')
        for row in adjusted.values()
        if isinstance(row, dict) and str((row or {}).get('override_reason') or '').strip()
    }
    assert 'trading_policy_target_reduced' not in reasons
    assert 'trading_policy_target_raised' not in reasons
    assert 'trading_policy_reason_unclassified_reduced' not in reasons
    assert 'trading_policy_reason_unclassified_raised' not in reasons
    assert 'trading_policy_hold_carry_forward_without_exit_signal' not in reasons
    assert 'trading_policy_turnover_sell_budget_cap' in reasons
    assert 'trading_policy_target_gross_exposure_cap' in reasons
    assert (_section(diag, 'effects').get('gross_exposure_capped_symbols') or []) == ['AAA', 'BBB', 'CCC']
    assert (_section(diag, 'effects').get('unclassified_override_reason_symbols') or []) == []
    assert int(_section(diag, 'effects').get('unclassified_override_reason_count') or 0) == 0
    assert str(_row(adjusted, 'AAA').get('override_reason') or '') == 'trading_policy_turnover_sell_budget_cap'
    assert str(_row(adjusted, 'BBB').get('override_reason') or '') == 'trading_policy_target_gross_exposure_cap'
    assert str(_row(adjusted, 'CCC').get('override_reason') or '') == 'trading_policy_target_gross_exposure_cap'
    assert (_section(diag, 'effects').get('turnover_buy_budget_capped_symbols') or []) == ['CCC']


def test_policy_preserves_trader_sell_as_seat_scope_when_target_unchanged() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)
    portfolio = {
        'cash': 10000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.5},
        'market_data': {'AAA': {'close': 9.0, 'last_price': 9.0}},
    }
    signals: SignalMap = {'AAA': {'target_position': 0.0, 'signal_action': 'sell', 'owner_trader': 'stable', 'seat_id': 'stable'}}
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
    assert float(_row(adjusted, 'AAA').get('target_position') or 0.0) == 0.0
    assert str(_row(adjusted, 'AAA').get('policy_scope') or '') != 'global'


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
    gate = _json_section(diag, 'market_env_behavior_gate')
    assert gate.get('allowed') is False
    assert gate.get('probability_top2_margin_scope') == 'direction_volatility_axis_combined'
    axis_read = _json_section(gate, 'probability_axis_read')
    assert axis_read.get('direction_top1') == 'trend_up'
    assert axis_read.get('volatility_top1') == 'high_volatility'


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
    regime = _json_section(diag, 'market_regime_position')
    assert regime.get('bucket_4_state') == 'strong'


def test_policy_keeps_behavior_gate_conservative_default_when_market_regime_4state_missing() -> None:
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
    assert diag.get('risk_level_source') == 'market_env_behavior_gate_conservative_default'
    gate = _json_section(diag, 'market_env_behavior_gate')
    assert gate.get('probability_top2_margin_scope') == 'direction_volatility_axis_combined'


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


def test_policy_records_market_fact_shadow_advice_without_changing_risk_level() -> None:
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
        market_env_evidence={'status': 'success'},
        market_regime_evidence={
            'position_cap_4_state_read': {
                'bucket_4_state': 'strong',
                'risk_floor_state': 'normal',
                'cap_if_promoted': 0.30,
                'used_for_behavior': True,
            },
            'multi_index_readonly_state': {
                'status': 'ready',
                'avg_returns': {
                    'ret_3d': -0.01,
                    'ret_10d': -0.03,
                    'ret_20d': -0.04,
                    'ret_60d': -0.06,
                },
                'avg_drawdowns': {
                    'drawdown_20d': -0.06,
                    'drawdown_60d': -0.09,
                },
                'avg_volatility': {
                    'volatility_20d': 0.02,
                    'volatility_60d': 0.021,
                },
                'avg_amount_percentiles': {
                    'amount_percentile_20d': 0.20,
                    'amount_percentile_60d': 0.30,
                },
            },
        },
        policy_config_override=policy_override,
    )

    assert params.risk_level == 'low'
    shadow = _json_section(diag, 'market_fact_shadow_advice')
    assert shadow.get('status') == 'ready'
    assert shadow.get('advice_level') == 'risk_reduce_shadow'
    assert shadow.get('used_for_behavior') is False
    assert shadow.get('no_behavior_change') is True
    shadow_suggestions = _json_section(shadow, 'shadow_suggestions')
    shadow_actions = _json_section(shadow_suggestions, 'actions')
    assert shadow_suggestions['target_cash_ratio_shadow'] == 0.35
    assert shadow_suggestions['max_daily_turnover_buy_shadow'] == 0.10
    assert shadow_actions['reduce_buy_budget_shadow'] is True
    shadow_v2 = _json_section(diag, 'market_fact_shadow_advice_v2')
    assert shadow_v2.get('status') == 'ready'
    assert shadow_v2.get('advice_level') == 'risk_reduce_shadow_v2_action'
    assert shadow_v2.get('used_for_behavior') is False
    assert shadow_v2.get('no_behavior_change') is True
    shadow_v2_suggestions = _json_section(shadow_v2, 'shadow_suggestions')
    shadow_v2_actions = _json_section(shadow_v2_suggestions, 'actions')
    assert shadow_v2_suggestions['target_cash_ratio_shadow'] == params.target_cash_ratio
    assert shadow_v2_suggestions['max_gross_exposure_shadow'] is None
    assert shadow_v2_suggestions['entry_delta_score_add_shadow'] == 0.0
    assert shadow_v2_actions['reduce_buy_budget_shadow'] is True
    assert shadow_v2_actions['cap_total_position_shadow'] is False
    shadow_v3 = _json_section(diag, 'market_fact_attack_quality_shadow_v3')
    assert shadow_v3.get('status') == 'ready'
    assert shadow_v3.get('advice_level') == 'neutral_shadow_v3'
    assert shadow_v3.get('used_for_behavior') is False
    assert shadow_v3.get('no_behavior_change') is True
    shadow_v3_suggestions = _json_section(shadow_v3, 'shadow_suggestions')
    shadow_v3_actions = _json_section(shadow_v3_suggestions, 'actions')
    assert shadow_v3_actions['reduce_existing_position_shadow'] is False


def test_policy_market_fact_shadow_v2_demotes_caution_when_long_trend_is_repairing() -> None:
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
        },
        'take_profit_ladder': [],
    }

    _params, diag, _cfg = derive_policy_params(
        market_env_evidence={'status': 'success'},
        market_regime_evidence={
            'position_cap_4_state_read': {'bucket_4_state': 'normal'},
            'multi_index_readonly_state': {
                'status': 'ready',
                'avg_returns': {
                    'ret_3d': 0.004,
                    'ret_10d': -0.026,
                    'ret_20d': -0.032,
                    'ret_60d': 0.060,
                },
                'avg_drawdowns': {
                    'drawdown_20d': -0.043,
                    'drawdown_60d': -0.052,
                },
                'avg_volatility': {
                    'volatility_20d': 0.011,
                    'volatility_60d': 0.014,
                },
                'avg_amount_percentiles': {
                    'amount_percentile_20d': 0.18,
                    'amount_percentile_60d': 0.13,
                },
            },
        },
        policy_config_override=policy_override,
    )

    shadow = _json_section(diag, 'market_fact_shadow_advice')
    assert shadow.get('advice_level') == 'caution_shadow'
    shadow_v2 = _json_section(diag, 'market_fact_shadow_advice_v2')
    assert shadow_v2.get('advice_level') == 'recovery_support_shadow_v2'
    condition_readout = _json_section(shadow_v2, 'condition_readout')
    shadow_suggestions = _json_section(shadow_v2, 'shadow_suggestions')
    shadow_actions = _json_section(shadow_suggestions, 'actions')
    assert condition_readout['repair_guard'] is True
    assert shadow_actions['reduce_buy_budget_shadow'] is False
    assert shadow_actions['cap_total_position_shadow'] is False


def test_policy_market_fact_attack_quality_v3_allows_only_shadow_attack_permission() -> None:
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
        },
        'take_profit_ladder': [],
    }

    params, diag, _cfg = derive_policy_params(
        market_env_evidence={'status': 'success'},
        market_regime_evidence={
            'position_cap_4_state_read': {'bucket_4_state': 'strong'},
            'multi_index_readonly_state': {
                'status': 'ready',
                'avg_returns': {
                    'ret_3d': 0.01,
                    'ret_10d': 0.02,
                    'ret_20d': 0.04,
                    'ret_60d': 0.08,
                },
                'avg_drawdowns': {
                    'drawdown_20d': -0.01,
                    'drawdown_60d': -0.02,
                },
                'avg_volatility': {
                    'volatility_20d': 0.015,
                    'volatility_60d': 0.014,
                },
                'avg_amount_percentiles': {
                    'amount_percentile_20d': 0.82,
                    'amount_percentile_60d': 0.78,
                },
            },
        },
        policy_config_override=policy_override,
    )

    assert params.risk_level == 'low'
    shadow_v3 = _json_section(diag, 'market_fact_attack_quality_shadow_v3')
    assert shadow_v3.get('status') == 'ready'
    assert shadow_v3.get('advice_level') == 'attack_support_v3'
    condition_readout = _json_section(shadow_v3, 'condition_readout')
    shadow_suggestions = _json_section(shadow_v3, 'shadow_suggestions')
    shadow_actions = _json_section(shadow_suggestions, 'actions')
    assert condition_readout['attack_support'] is True
    assert shadow_actions['allow_extra_buy_acceleration_shadow'] is True
    assert shadow_actions['release_idle_cash_buffer_shadow'] is True
    assert shadow_actions['reduce_existing_position_shadow'] is False
    max_daily_turnover_buy_shadow = shadow_suggestions['max_daily_turnover_buy_shadow']
    assert isinstance(max_daily_turnover_buy_shadow, (int, float))
    assert max_daily_turnover_buy_shadow > params.max_daily_turnover_buy
    assert shadow_v3.get('used_for_behavior') is False
    assert shadow_v3.get('no_behavior_change') is True


def test_policy_market_fact_attack_quality_v3_blocks_extra_acceleration_in_weak_short_risk() -> None:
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
        },
        'take_profit_ladder': [],
    }

    _params, diag, _cfg = derive_policy_params(
        market_env_evidence={'status': 'success'},
        market_regime_evidence={
            'position_cap_4_state_read': {'bucket_4_state': 'short_risk'},
            'multi_index_readonly_state': {
                'status': 'ready',
                'avg_returns': {
                    'ret_3d': -0.005,
                    'ret_10d': -0.02,
                    'ret_20d': -0.03,
                    'ret_60d': 0.02,
                },
                'avg_drawdowns': {
                    'drawdown_20d': -0.04,
                    'drawdown_60d': -0.06,
                },
                'avg_volatility': {
                    'volatility_20d': 0.013,
                    'volatility_60d': 0.014,
                },
                'avg_amount_percentiles': {
                    'amount_percentile_20d': 0.30,
                    'amount_percentile_60d': 0.40,
                },
            },
        },
        policy_config_override=policy_override,
    )

    shadow_v3 = _json_section(diag, 'market_fact_attack_quality_shadow_v3')
    assert shadow_v3.get('advice_level') == 'weak_no_accelerate_v3'
    condition_readout = _json_section(shadow_v3, 'condition_readout')
    shadow_suggestions = _json_section(shadow_v3, 'shadow_suggestions')
    shadow_actions = _json_section(shadow_suggestions, 'actions')
    assert condition_readout['weak_no_accelerate'] is True
    assert shadow_actions['block_extra_buy_acceleration_shadow'] is True
    assert shadow_actions['allow_extra_buy_acceleration_shadow'] is False
    assert shadow_actions['reduce_existing_position_shadow'] is False


def test_policy_market_fact_attack_quality_v3_keeps_extreme_as_probe_or_observe() -> None:
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'risk_level_defaults': {
            'high': {
                'target_cash_ratio': 0.35,
                'max_daily_turnover_buy': 0.10,
                'max_daily_turnover_sell': 0.15,
                'entry_delta_score': 0.10,
            },
        },
        'take_profit_ladder': [],
    }

    _params, diag, _cfg = derive_policy_params(
        market_env_evidence={'status': 'success'},
        market_regime_evidence={
            'position_cap_4_state_read': {'bucket_4_state': 'extreme_risk'},
            'multi_index_readonly_state': {
                'status': 'ready',
                'avg_returns': {
                    'ret_3d': 0.01,
                    'ret_10d': -0.05,
                    'ret_20d': -0.10,
                    'ret_60d': -0.12,
                },
                'avg_drawdowns': {
                    'drawdown_20d': -0.08,
                    'drawdown_60d': -0.12,
                },
                'avg_volatility': {
                    'volatility_20d': 0.02,
                    'volatility_60d': 0.022,
                },
                'avg_amount_percentiles': {
                    'amount_percentile_20d': 0.70,
                    'amount_percentile_60d': 0.45,
                },
            },
        },
        policy_config_override=policy_override,
    )

    shadow_v3 = _json_section(diag, 'market_fact_attack_quality_shadow_v3')
    assert shadow_v3.get('advice_level') == 'extreme_repair_probe_v3'
    condition_readout = _json_section(shadow_v3, 'condition_readout')
    shadow_suggestions = _json_section(shadow_v3, 'shadow_suggestions')
    shadow_actions = _json_section(shadow_suggestions, 'actions')
    assert condition_readout['extreme_repair_probe'] is True
    assert condition_readout['extreme_risk_default_mode'] == 'observe_only_until_repair_evidence'
    assert shadow_actions['probe_extreme_repair_shadow'] is True
    assert shadow_actions['allow_extra_buy_acceleration_shadow'] is False
    assert shadow_actions['reduce_existing_position_shadow'] is False
    semantics = _json_section(shadow_suggestions, 'extreme_risk_semantics')
    assert semantics['default_mode'] == 'observe_only'
    assert semantics['formal_buy_acceleration_allowed'] is False
    assert semantics['requires_repair_evidence_for_probe'] is True


def test_policy_extreme_observe_keeps_default_watch_semantics() -> None:
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'risk_level_defaults': {
            'high': {
                'target_cash_ratio': 0.35,
                'max_daily_turnover_buy': 0.10,
                'max_daily_turnover_sell': 0.15,
                'entry_delta_score': 0.10,
            },
        },
        'take_profit_ladder': [],
    }

    _params, diag, _cfg = derive_policy_params(
        market_env_evidence={'status': 'success'},
        market_regime_evidence={
            'position_cap_4_state_read': {'bucket_4_state': 'extreme_risk'},
            'multi_index_readonly_state': {
                'status': 'ready',
                'avg_returns': {
                    'ret_3d': -0.02,
                    'ret_10d': -0.07,
                    'ret_20d': -0.12,
                    'ret_60d': -0.18,
                },
                'avg_drawdowns': {
                    'drawdown_20d': -0.10,
                    'drawdown_60d': -0.18,
                },
                'avg_volatility': {
                    'volatility_20d': 0.013,
                    'volatility_60d': 0.018,
                },
                'avg_amount_percentiles': {
                    'amount_percentile_20d': 0.40,
                    'amount_percentile_60d': 0.35,
                },
            },
        },
        policy_config_override=policy_override,
    )

    shadow_v3 = _json_section(diag, 'market_fact_attack_quality_shadow_v3')
    assert shadow_v3.get('advice_level') == 'extreme_observe_v3'
    condition_readout = _json_section(shadow_v3, 'condition_readout')
    shadow_suggestions = _json_section(shadow_v3, 'shadow_suggestions')
    shadow_actions = _json_section(shadow_suggestions, 'actions')
    assert condition_readout['extreme_observe'] is True
    assert condition_readout['extreme_risk_default_mode'] == 'observe_only_until_repair_evidence'
    assert shadow_actions['probe_extreme_repair_shadow'] is False
    assert shadow_actions['allow_extra_buy_acceleration_shadow'] is False
    semantics = _json_section(shadow_suggestions, 'extreme_risk_semantics')
    assert semantics['default_mode'] == 'observe_only'


def test_policy_market_fact_shadow_degrades_when_required_fields_missing() -> None:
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
        },
        'take_profit_ladder': [],
    }

    _params, diag, _cfg = derive_policy_params(
        market_env_evidence={'status': 'success'},
        market_regime_evidence={
            'position_cap_4_state_read': {'bucket_4_state': 'normal'},
            'multi_index_readonly_state': {
                'status': 'ready',
                'avg_returns': {'ret_3d': 0.01},
            },
        },
        policy_config_override=policy_override,
    )

    shadow = _json_section(diag, 'market_fact_shadow_advice')
    assert shadow.get('status') == 'degraded'
    assert shadow.get('reason') == 'required_market_fact_missing'
    assert 'drawdown_20d' in _json_string_list(shadow, 'missing_fields')
    assert shadow.get('used_for_behavior') is False
    shadow_v2 = _json_section(diag, 'market_fact_shadow_advice_v2')
    assert shadow_v2.get('status') == 'degraded'
    assert shadow_v2.get('reason') == 'required_market_fact_missing'
    assert shadow_v2.get('used_for_behavior') is False
    shadow_v3 = _json_section(diag, 'market_fact_attack_quality_shadow_v3')
    assert shadow_v3.get('status') == 'degraded'
    assert shadow_v3.get('reason') == 'required_market_fact_missing'
    assert shadow_v3.get('used_for_behavior') is False


def test_policy_records_continuation_policy_v1_without_new_top_level_legacy_shadow_alias(tmp_path, monkeypatch) -> None:
    import zservices.trading.trading_policy_service as m

    setup_structure_and_breadth_snapshot(
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        module=m,
        breadth=0.75,
        symbol_readout_map={
            'AAA': {
                'trade_date': '2026-05-13',
                'structure_scores': {
                    'pullback_quality': 0.52,
                    'distribution_risk_score': 0.21,
                },
            },
            'BBB': {
                'trade_date': '2026-05-13',
                'structure_scores': {
                    'pullback_quality': 0.30,
                    'distribution_risk_score': 0.18,
                },
            },
            'CCC': {
                'trade_date': '2026-05-13',
                'structure_scores': {
                    'pullback_quality': 0.50,
                    'distribution_risk_score': 0.22,
                },
            },
        },
    )

    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)
    portfolio = {
        'cash': 10000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.4, 'BBB': 0.3, 'CCC': 0.2},
        'market_data': {
            'AAA': {'close': 12.0, 'last_price': 12.0},
            'BBB': {'close': 11.0, 'last_price': 11.0},
            'CCC': {'close': 10.5, 'last_price': 10.5},
        },
    }
    signals: SignalMap = {
        'AAA': {'target_position': 0.4, 'policy_entry_score': 0.90},
        'BBB': {'target_position': 0.3, 'policy_entry_score': 0.70},
        'CCC': {'target_position': 0.2, 'policy_entry_score': 0.82},
    }
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.10,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-05-13',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        market_regime_evidence={'position_cap_4_state_read': {'bucket_4_state': 'strong', 'used_for_behavior': True}},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0, 'BBB': 800.0, 'CCC': 500.0},
        cost_price_by_symbol={'AAA': 10.0, 'BBB': 10.0, 'CCC': 10.0},
        policy_config_override=policy_override,
    )

    assert _number(_json_section(adjusted, 'AAA')['target_position']) == 0.4
    assert _number(_json_section(adjusted, 'BBB')['target_position']) == 0.3
    assert _number(_json_section(adjusted, 'CCC')['target_position']) == 0.2
    policy = _json_section(diag, 'continuation_policy_v1')
    assert 'continuation_shadow_v1' not in diag
    assert policy.get('business_strategy_version') == 'v3.2'
    assert '买入加速重定向到仓位管理' in str(policy.get('business_strategy_definition') or '')
    compat = _json_section(policy, 'history_read_compatibility')
    assert compat.get('legacy_top_level_alias') == 'continuation_shadow_v1'
    assert compat.get('legacy_top_level_alias_new_write_stopped') is True
    assert compat.get('legacy_per_symbol_shadow_fields_retained') is True
    assert compat.get('history_read_scope') == 'historical_plan_readback_only'
    assert policy.get('used_for_behavior') is False
    assert policy.get('no_behavior_change') is True
    assert policy.get('formal_use_allowed') is False
    assert policy.get('formal_use_scope') == 'diagnostic_only'
    assert policy.get('parameterization_mode') == 'stable_not_market_4state_specific'
    thresholds = _json_section(policy, 'thresholds')
    strong_confirmed_continuation = _json_section(thresholds, 'strong_confirmed_continuation')
    normal_watch_continuation = _json_section(thresholds, 'normal_watch_continuation')
    assert strong_confirmed_continuation.get('breadth_gte') == 0.72
    assert normal_watch_continuation.get('breadth_gte') == 0.70
    per_symbol = _json_section(policy, 'per_symbol')
    aaa = _json_section(per_symbol, 'AAA')
    bbb = _json_section(per_symbol, 'BBB')
    ccc = _json_section(per_symbol, 'CCC')
    assert aaa.get('hold_extension_shadow') is True
    assert aaa.get('take_profit_slowdown_shadow') is True
    assert aaa.get('reduce_slowdown_shadow') is True
    assert aaa.get('continuation_shadow_status') == 'ready'
    assert aaa.get('continuation_shadow_tier') == 'strong_confirmed_continuation'
    assert aaa.get('continuation_shadow_tier_label') == 'strong_confirmed'
    assert aaa.get('hold_extension_policy_signal') is True
    assert aaa.get('take_profit_slowdown_policy_signal') is True
    assert aaa.get('reduce_slowdown_policy_signal') is True
    assert aaa.get('continuation_policy_status') == 'ready'
    assert aaa.get('continuation_policy_tier') == 'strong_confirmed_continuation'
    assert aaa.get('continuation_policy_tier_label') == 'strong_confirmed'
    assert aaa.get('formal_behavior_eligible') is False
    assert aaa.get('formal_behavior_scope') == 'diagnostic_only'
    assert aaa.get('candidate_formal_behavior_eligible') is True
    assert aaa.get('candidate_formal_behavior_scope') == 'take_profit_slowdown_only'
    assert bbb.get('continuation_shadow_status') == 'blocked'
    assert bbb.get('continuation_shadow_tier') == 'not_ready'
    assert ccc.get('continuation_shadow_status') == 'ready'
    assert ccc.get('continuation_shadow_tier') == 'strong_confirmed_continuation'
    assert ccc.get('reduce_slowdown_shadow') is True
    summary = _json_section(policy, 'summary')
    assert summary.get('strong_confirmed_count') == 2
    assert summary.get('candidate_watch_count') == 0
    assert summary.get('reduce_slowdown_count') == 2
    assert summary.get('strong_confirmed_symbols') == ['AAA', 'CCC']
    assert summary.get('candidate_watch_symbols') == []


def test_policy_records_continuation_policy_v1_candidate_watch_as_diagnostic_only(tmp_path, monkeypatch) -> None:
    import zservices.trading.trading_policy_service as m

    setup_structure_and_breadth_snapshot(
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
        module=m,
        breadth=0.71,
        symbol_readout_map={
            'AAA': {
                'trade_date': '2026-05-13',
                'structure_scores': {
                    'pullback_quality': 0.50,
                    'distribution_risk_score': 0.22,
                },
            }
        },
    )

    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)
    portfolio = {
        'cash': 10000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.4},
        'market_data': {'AAA': {'close': 12.0, 'last_price': 12.0}},
    }
    signals: SignalMap = {
        'AAA': {'target_position': 0.4, 'policy_entry_score': 0.90},
    }
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'risk_level_defaults': {
            'low': {
                'target_cash_ratio': 0.10,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 1.0,
                'entry_delta_score': 0.0,
            }
        },
        'take_profit_ladder': [],
    }

    adjusted, diag = apply_trading_policy(
        as_of_date='2026-05-13',
        cfg=cfg,
        signals=signals,
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        market_regime_evidence={'position_cap_4_state_read': {'bucket_4_state': 'strong', 'used_for_behavior': True}},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0},
        policy_config_override=policy_override,
    )

    assert _number(_json_section(adjusted, 'AAA')['target_position']) == 0.4
    shadow = _json_section(diag, 'continuation_policy_v1')
    assert shadow.get('business_strategy_version') == 'v3.2'
    per_symbol = _json_section(shadow, 'per_symbol')
    aaa = _json_section(per_symbol, 'AAA')
    assert aaa.get('hold_extension_shadow') is False
    assert aaa.get('take_profit_slowdown_shadow') is True
    assert aaa.get('reduce_slowdown_shadow') is True
    assert aaa.get('continuation_shadow_status') == 'watch'
    assert aaa.get('continuation_shadow_tier') == 'normal_watch_continuation'
    assert aaa.get('continuation_shadow_tier_label') == 'normal_watch'
    continuation_shadow_tier_thresholds = _json_section(aaa, 'continuation_shadow_tier_thresholds')
    assert continuation_shadow_tier_thresholds.get('breadth_gte') == 0.70
    assert aaa.get('take_profit_slowdown_policy_signal') is True
    assert aaa.get('continuation_policy_status') == 'watch'
    assert aaa.get('continuation_policy_tier') == 'normal_watch_continuation'
    assert aaa.get('formal_behavior_eligible') is False
    assert aaa.get('formal_behavior_scope') == 'diagnostic_only'
    assert aaa.get('candidate_formal_behavior_eligible') is False
    summary = _json_section(shadow, 'summary')
    assert summary.get('strong_confirmed_count') == 0
    assert summary.get('candidate_watch_count') == 1
    assert summary.get('reduce_slowdown_count') == 1
    assert summary.get('strong_confirmed_symbols') == []
    assert summary.get('candidate_watch_symbols') == ['AAA']
