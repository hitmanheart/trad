'''
文件路径: tests/zservices/trading/test_trading_policy_service.py
文件名: test_trading_policy_service.py
主要功能/职责: 验证 TradingPolicy 的 light formal 语义基线：
- 不机械清仓：未入选持仓默认可 carry-forward，但显式 sell / target_position=0 必须被尊重
- 买入表达默认保留：入场阈值只做 diagnostics，正式买入仍受预算/执行约束
- 卖出稍宽松：卖出预算独立于买入，硬风控优先
- 规则版止盈分批卖与 continuation 只保留 diagnostics/readback，不再直接改写正式 target
'''

from __future__ import annotations

import json
from dataclasses import dataclass

from zservices.trading.trading_policy_service import apply_trading_policy, derive_policy_params


@dataclass(frozen=True)
class _Cfg:
    max_position_size: float = 0.6
    target_gross_exposure: float = 1.0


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

    assert float(adjusted.get('BBB', {}).get('target_position') or 0.0) > 0.0
    assert float(adjusted.get('CCC', {}).get('target_position') or 0.0) > 0.0
    assert float(adjusted.get('DDD', {}).get('target_position') or 0.0) > 0.0

    bud = diag.get('budgets') if isinstance(diag.get('budgets'), dict) else {}
    thr = diag.get('thresholds') if isinstance(diag.get('thresholds'), dict) else {}
    thr_behavior = thr.get('entry_threshold_behavior') if isinstance(thr.get('entry_threshold_behavior'), dict) else {}
    effects = diag.get('effects') if isinstance(diag.get('effects'), dict) else {}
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

    signals = {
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

    boundary = diag.get('formal_boundary') if isinstance(diag.get('formal_boundary'), dict) else {}

    assert adjusted == signals
    assert diag.get('status') == 'skipped'
    assert diag.get('reason') == 'unsupported_plan_context_formal_boundary'
    assert diag.get('no_behavior_change') is True
    assert boundary.get('requested_plan_context') == 'stable'
    assert boundary.get('effective_plan_context') == 'unsupported'
    assert boundary.get('behavior_applied') is False


def test_policy_carry_forward_without_exit_signal_uses_dedicated_override_reason() -> None:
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
    assert float((adjusted.get('AAA') or {}).get('target_position') or 0.0) == 0.4
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') == 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == (
        'trading_policy_hold_carry_forward_without_exit_signal'
    )
    effects = diag.get('effects') if isinstance(diag.get('effects'), dict) else {}
    assert effects.get('carry_forward_without_exit_signal_symbols') == ['AAA']
    assert int(effects.get('carry_forward_without_exit_signal_count') or 0) == 1
    aging = effects.get('carry_forward_aging') if isinstance(effects.get('carry_forward_aging'), dict) else {}
    assert aging.get('status') == 'diagnostic_only'
    assert aging.get('diagnostic_priority') == 'secondary'
    assert aging.get('not_primary_optimization_target') is True
    assert int(aging.get('sample_count') or 0) == 1
    assert int((aging.get('latest_buy_trading_day_age') or {}).get('count') or 0) == 1
    detail = ((adjusted.get('AAA') or {}).get('carry_forward_age_detail') or {})
    assert detail.get('latest_buy_date') == '2026-01-24'


def test_policy_missing_signal_carry_forward_must_not_exceed_current_weight() -> None:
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
    assert float((adjusted.get('AAA') or {}).get('target_position') or 0.0) == 0.4
    assert float((adjusted.get('DDD') or {}).get('target_position') or 0.0) == 0.05
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == (
        'trading_policy_hold_carry_forward_without_exit_signal'
    )
    effects = diag.get('effects') if isinstance(diag.get('effects'), dict) else {}
    assert effects.get('carry_forward_without_exit_signal_symbols') == ['AAA']
    assert int(effects.get('carry_forward_without_exit_signal_count') or 0) == 1


def test_policy_carry_forward_yields_to_explicit_new_raw_target_when_gross_exposure_is_tight() -> None:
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

    strategy = ((diag.get('budgets') or {}).get('gross_exposure_cap_strategy') or {})
    assert diag.get('status') == 'success'
    assert strategy.get('mode') == 'explicit_targets_first_drop_soft_carry_forward'
    assert float((adjusted.get('DDD') or {}).get('target_position') or 0.0) == 0.3
    assert float((adjusted.get('AAA') or {}).get('target_position') or 0.0) == 0.0
    assert str((adjusted.get('DDD') or {}).get('policy_scope') or '') != 'global'
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') == 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == 'trading_policy_target_gross_exposure_cap'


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

    signals = {
        'AAA': {'target_position': 0.0, 'policy_entry_score': 0.90},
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

    assert float(adjusted.get('AAA', {}).get('target_position') if adjusted.get('AAA', {}).get('target_position') is not None else 1.0) == 0.0
    assert float(adjusted.get('BBB', {}).get('target_position') or 0.0) > 0.0
    assert float(adjusted.get('DDD', {}).get('target_position') or 0.0) > 0.0

    turnover = diag.get('effects', {}).get('turnover_estimated', {})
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

    signals = {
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
    aaa_target = (adjusted.get('AAA') or {}).get('target_position')
    assert aaa_target is not None
    assert float(aaa_target) == 0.0
    assert float((adjusted.get('DDD') or {}).get('target_position') or 0.0) == 0.2
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') != 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == ''
    effects = diag.get('effects') if isinstance(diag.get('effects'), dict) else {}
    assert effects.get('carry_forward_without_exit_signal_symbols') == []
    assert int(effects.get('carry_forward_without_exit_signal_count') or 0) == 0
    turnover = effects.get('turnover_estimated') if isinstance(effects.get('turnover_estimated'), dict) else {}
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

    signals = {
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
    aaa_target = (adjusted.get('AAA') or {}).get('target_position')
    assert aaa_target is not None
    assert float(aaa_target) == 0.0
    assert float((adjusted.get('DDD') or {}).get('target_position') or 0.0) == 0.2
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') != 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == ''
    assert 'carry_forward_age_detail' not in (adjusted.get('AAA') or {})
    effects = diag.get('effects') if isinstance(diag.get('effects'), dict) else {}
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

    signals = {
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
    assert float((adjusted.get('AAA') or {}).get('target_position') or 0.0) == 0.5
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') != 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == ''
    assert 'carry_forward_age_detail' not in (adjusted.get('AAA') or {})
    effects = diag.get('effects') if isinstance(diag.get('effects'), dict) else {}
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

    signals = {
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
    assert float((adjusted.get('AAA') or {}).get('target_position') or 0.0) == 0.5
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') != 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == ''
    effects = diag.get('effects') if isinstance(diag.get('effects'), dict) else {}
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
    assert float((adjusted.get('AAA') or {}).get('target_position') or 0.0) == 0.4
    cash_deployment = ((diag.get('effects') or {}).get('cash_deployment') or {})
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
    thr = diag.get('thresholds') if isinstance(diag.get('thresholds'), dict) else {}
    thr_behavior = thr.get('entry_threshold_behavior') if isinstance(thr.get('entry_threshold_behavior'), dict) else {}
    assert float(thr.get('entry_threshold_effective') or 0.0) == 0.07

    assert float(adjusted.get('AAA', {}).get('target_position') or 0.0) > 0.0
    assert float(adjusted.get('BBB', {}).get('target_position') or 0.0) > 0.0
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

    signals = {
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

    thr = diag.get('thresholds') if isinstance(diag.get('thresholds'), dict) else {}
    assert float(thr.get('entry_threshold_raw_before_ceiling') or 0.0) == 1.07
    assert float(thr.get('entry_threshold_ceiling') or 0.0) == 1.0
    assert thr.get('entry_threshold_ceiling_applied') is True
    assert float(thr.get('entry_threshold_effective') or 0.0) == 1.0
    assert ((thr.get('entry_threshold_behavior') or {}).get('candidate_reject_symbols') or []) == ['BBB']

    assert float(adjusted.get('AAA', {}).get('target_position') or 0.0) > 0.0
    assert float(adjusted.get('BBB', {}).get('target_position') or 0.0) > 0.0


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

    signals = {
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

    thr = diag.get('thresholds') if isinstance(diag.get('thresholds'), dict) else {}
    assert float(thr.get('entry_threshold_effective') or 0.0) == 0.8
    assert ((thr.get('entry_threshold_behavior') or {}).get('candidate_reject_symbols') or []) == ['NEW']
    assert float(adjusted.get('NEW', {}).get('target_position') or 0.0) > 0.0


def test_policy_take_profit_ladder_is_diagnostics_only() -> None:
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

    thr = diag.get('thresholds') if isinstance(diag.get('thresholds'), dict) else {}
    tp_behavior = thr.get('take_profit_ladder_behavior') if isinstance(thr.get('take_profit_ladder_behavior'), dict) else {}
    effects = diag.get('effects') if isinstance(diag.get('effects'), dict) else {}
    tgt = float(adjusted.get('AAA', {}).get('target_position') or 0.0)
    assert abs(tgt - 0.6) < 1e-6
    assert tp_behavior.get('status') == 'diagnostic_only'
    assert tp_behavior.get('reason') == 'formal_behavior_retired'
    assert tp_behavior.get('used_for_behavior') is False
    assert tp_behavior.get('candidate_reduce_symbols') == ['AAA']
    assert int(effects.get('take_profit_applied_symbols') or 0) == 0
    assert effects.get('take_profit_candidate_reduced_symbols') == ['AAA']


def test_policy_v32_strong_confirmed_slows_take_profit_reduction(tmp_path, monkeypatch) -> None:
    import zservices.trading.trading_policy_service as m

    structure_dir = tmp_path / 'runtime_data' / 'tmp' / 'structure_intent_fullscope'
    structure_dir.mkdir(parents=True, exist_ok=True)
    structure_path = structure_dir / 'structure_intent_report_last.json'
    structure_path.write_text(
        json.dumps(
            {
                'status': 'ready',
                'research_only': True,
                'formal_use_allowed': False,
                'results': {
                    'windows': [
                        {
                            'status': 'ready',
                            'trade_date': '2026-05-13',
                            'symbol_readout_map': {
                                'AAA': {
                                    'trade_date': '2026-05-13',
                                    'structure_scores': {
                                        'pullback_quality': 0.52,
                                        'distribution_risk_score': 0.21,
                                    },
                                },
                            },
                        }
                    ]
                },
            },
            ensure_ascii=False,
        ),
        encoding='utf-8',
    )
    breadth_path = tmp_path / 'runtime_data' / 'market_breadth_daily_last.json'
    breadth_path.parent.mkdir(parents=True, exist_ok=True)
    breadth_path.write_text(
        json.dumps(
            {
                'status': 'ready',
                'source_trade_date': '2026-05-13',
                'breadth': 0.75,
                'no_behavior_change': True,
            },
            ensure_ascii=False,
        ),
        encoding='utf-8',
    )
    monkeypatch.setattr(m, 'STRUCTURE_INTENT_FULLSCOPE_LAST_PATH', structure_path)
    monkeypatch.setattr(m, 'MARKET_BREADTH_LAST_PATH', breadth_path)

    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)
    portfolio = {
        'cash': 10000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.6},
        'market_data': {'AAA': {'close': 12.0, 'last_price': 12.0}},
    }
    signals = {'AAA': {'target_position': 0.6, 'policy_entry_score': 0.90}}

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

    tgt = float(adjusted.get('AAA', {}).get('target_position') or 0.0)
    thr = diag.get('thresholds') if isinstance(diag.get('thresholds'), dict) else {}
    tp_behavior = thr.get('take_profit_ladder_behavior') if isinstance(thr.get('take_profit_ladder_behavior'), dict) else {}
    assert abs(tgt - 0.6) < 1e-6
    effects = diag.get('effects') if isinstance(diag.get('effects'), dict) else {}
    assert tp_behavior.get('candidate_reduce_symbols') == ['AAA']
    assert tp_behavior.get('candidate_slowdown_symbols') == ['AAA']
    assert int(effects.get('take_profit_slowdown_applied_symbols') or 0) == 0
    assert effects.get('take_profit_slowdown_symbol_list') == []
    assert effects.get('take_profit_slowdown_candidate_symbols') == ['AAA']


def test_policy_v32_strong_confirmed_does_not_override_explicit_sell(tmp_path, monkeypatch) -> None:
    import zservices.trading.trading_policy_service as m

    structure_dir = tmp_path / 'runtime_data' / 'tmp' / 'structure_intent_fullscope'
    structure_dir.mkdir(parents=True, exist_ok=True)
    structure_path = structure_dir / 'structure_intent_report_last.json'
    structure_path.write_text(
        json.dumps(
            {
                'status': 'ready',
                'research_only': True,
                'formal_use_allowed': False,
                'results': {
                    'windows': [
                        {
                            'status': 'ready',
                            'trade_date': '2026-05-13',
                            'symbol_readout_map': {
                                'AAA': {
                                    'trade_date': '2026-05-13',
                                    'structure_scores': {
                                        'pullback_quality': 0.52,
                                        'distribution_risk_score': 0.21,
                                    },
                                },
                            },
                        }
                    ]
                },
            },
            ensure_ascii=False,
        ),
        encoding='utf-8',
    )
    breadth_path = tmp_path / 'runtime_data' / 'market_breadth_daily_last.json'
    breadth_path.parent.mkdir(parents=True, exist_ok=True)
    breadth_path.write_text(
        json.dumps(
            {
                'status': 'ready',
                'source_trade_date': '2026-05-13',
                'breadth': 0.75,
                'no_behavior_change': True,
            },
            ensure_ascii=False,
        ),
        encoding='utf-8',
    )
    monkeypatch.setattr(m, 'STRUCTURE_INTENT_FULLSCOPE_LAST_PATH', structure_path)
    monkeypatch.setattr(m, 'MARKET_BREADTH_LAST_PATH', breadth_path)

    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)
    portfolio = {
        'cash': 10000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.6},
        'market_data': {'AAA': {'close': 12.0, 'last_price': 12.0}},
    }
    signals = {'AAA': {'target_position': 0.0, 'policy_entry_score': 0.90, 'signal_action': 'sell'}}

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

    tgt = float(adjusted.get('AAA', {}).get('target_position') or 0.0)
    assert tgt == 0.0
    effects = diag.get('effects') if isinstance(diag.get('effects'), dict) else {}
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
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == 'trading_policy_stop_loss_enforced'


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
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') == 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == 'trading_policy_stop_loss_enforced'


def test_policy_max_position_size_cap_uses_dedicated_override_reason() -> None:
    cfg = _Cfg(max_position_size=0.3, target_gross_exposure=1.0)

    portfolio = {
        'cash': 50000.0,
        'total_value': 100000.0,
        'positions': {},
        'market_data': {'AAA': {'close': 10.0, 'last_price': 10.0}},
    }
    signals = {'AAA': {'target_position': 0.6, 'policy_entry_score': 0.95}}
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
    assert float((adjusted.get('AAA') or {}).get('target_position') or 0.0) == 0.3
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') == 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == 'trading_policy_max_position_size_cap'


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
    signals = {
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
    strategy = ((diag.get('budgets') or {}).get('gross_exposure_cap_strategy') or {})
    assert strategy.get('mode') == 'proportional_buy_delta_compress'
    assert float((adjusted.get('AAA') or {}).get('target_position') or 0.0) == 0.25
    assert float((adjusted.get('BBB') or {}).get('target_position') or 0.0) == 0.25
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') == 'global'
    assert str((adjusted.get('BBB') or {}).get('policy_scope') or '') == 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == 'trading_policy_target_gross_exposure_cap'
    assert str((adjusted.get('BBB') or {}).get('override_reason') or '') == 'trading_policy_target_gross_exposure_cap'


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
    signals = {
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
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') == 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == 'trading_policy_target_gross_exposure_cap'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') != 'seat_local_budget_reduce'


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
    signals = {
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
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') == 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == 'trading_policy_target_gross_exposure_cap'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') != 'legacy_global_reason_should_be_replaced'


def test_policy_target_gross_exposure_cap_drops_soft_carry_forward_when_explicit_targets_need_room() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 20000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.5, 'BBB': 0.3},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'BBB': {'close': 10.0, 'last_price': 10.0},
            'CCC': {'close': 10.0, 'last_price': 10.0},
            'DDD': {'close': 10.0, 'last_price': 10.0},
        },
    }
    signals = {
        'AAA': {'target_position': 0.5, 'policy_entry_score': 0.95},
        'CCC': {'target_position': 0.1, 'policy_entry_score': 0.80},
        'DDD': {'target_position': 0.1, 'policy_entry_score': 0.70},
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
            'max_daily_turnover_buy_cap_by_risk': {'medium': 1.0},
            'max_gross_exposure_by_risk': {'medium': 0.8},
        },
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

    strategy = ((diag.get('budgets') or {}).get('gross_exposure_cap_strategy') or {})
    assert strategy.get('mode') == 'explicit_targets_first_drop_soft_carry_forward'
    assert abs(float((adjusted.get('BBB') or {}).get('target_position') or 0.0) - 0.0) < 1e-9
    assert abs(float((adjusted.get('CCC') or {}).get('target_position') or 0.0) - 0.1) < 1e-9
    assert abs(float((adjusted.get('DDD') or {}).get('target_position') or 0.0) - 0.1) < 1e-9
    assert str((adjusted.get('BBB') or {}).get('override_reason') or '') == 'trading_policy_target_gross_exposure_cap'


def test_policy_target_gross_exposure_cap_soft_carry_forward_sell_is_not_throttled_by_sell_budget() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 20000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.5, 'BBB': 0.3},
        'market_data': {
            'AAA': {'close': 10.0, 'last_price': 10.0},
            'BBB': {'close': 10.0, 'last_price': 10.0},
            'CCC': {'close': 10.0, 'last_price': 10.0},
            'DDD': {'close': 10.0, 'last_price': 10.0},
        },
    }
    signals = {
        'AAA': {'target_position': 0.5, 'policy_entry_score': 0.95},
        'CCC': {'target_position': 0.1, 'policy_entry_score': 0.80},
        'DDD': {'target_position': 0.1, 'policy_entry_score': 0.70},
    }
    policy_override = {
        'schema_version': 1,
        'policy_version': 'tp_policy_v1',
        'turnover_definition': 'daily_turnover = trade_value / nav',
        'risk_level_defaults': {
            'medium': {
                'target_cash_ratio': 0.20,
                'max_daily_turnover_buy': 1.0,
                'max_daily_turnover_sell': 0.1,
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
            'max_daily_turnover_buy_cap_by_risk': {'medium': 1.0},
            'max_gross_exposure_by_risk': {'medium': 0.8},
        },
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

    effects = (diag.get('effects') or {}) if isinstance(diag, dict) else {}
    assert abs(float((adjusted.get('BBB') or {}).get('target_position') or 0.0) - 0.0) < 1e-9
    assert ((effects.get('gross_exposure_priority_forced_sell_symbols') or []) == ['BBB'])
    assert str((adjusted.get('BBB') or {}).get('override_reason') or '') == 'trading_policy_target_gross_exposure_cap'


def test_policy_turnover_buy_budget_cap_is_diagnostics_only_and_keeps_raw_target() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 100000.0,
        'total_value': 100000.0,
        'positions': {},
        'market_data': {'AAA': {'close': 10.0, 'last_price': 10.0}},
    }
    signals = {'AAA': {'target_position': 0.6, 'policy_entry_score': 0.95}}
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
    assert float((adjusted.get('AAA') or {}).get('target_position') or 0.0) == 0.6
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') != 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == ''
    boundary = ((diag.get('budgets') or {}).get('turnover_buy_budget_behavior_boundary') or {})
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
    signals = {'AAA': {'target_position': 0.2, 'policy_entry_score': 0.95}}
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

    assert float((adjusted.get('AAA') or {}).get('target_position') or 0.0) == 0.2
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == ''
    assert ((diag.get('effects') or {}).get('turnover_buy_budget_capped_symbols') or []) == ['AAA']
    boundary = ((diag.get('budgets') or {}).get('turnover_buy_budget_behavior_boundary') or {})
    assert boundary.get('status') == 'diagnostic_only'


def test_policy_turnover_buy_budget_cap_micro_buy_is_diagnostics_only() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 10000.0,
        'total_value': 10000.0,
        'positions': {},
        'market_data': {'AAA': {'close': 50.0, 'last_price': 50.0}},
    }
    signals = {'AAA': {'target_position': 0.3, 'policy_entry_score': 0.95}}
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

    assert float((adjusted.get('AAA') or {}).get('target_position') or 0.0) == 0.3
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == ''
    assert ((diag.get('effects') or {}).get('turnover_buy_micro_blocked_symbols') or []) == ['AAA']


def test_policy_turnover_sell_budget_cap_uses_dedicated_override_reason() -> None:
    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)

    portfolio = {
        'cash': 40000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.6},
        'market_data': {'AAA': {'close': 10.0, 'last_price': 10.0}},
    }
    signals = {'AAA': {'target_position': 0.1, 'policy_entry_score': 0.40}}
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
    assert abs(float((adjusted.get('AAA') or {}).get('target_position') or 0.0) - 0.4) < 1e-9
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') == 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == 'trading_policy_turnover_sell_budget_cap'
    boundary = ((diag.get('budgets') or {}).get('turnover_sell_budget_behavior_boundary') or {})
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
    signals = {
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

    turnover = ((diag.get('effects') or {}).get('turnover_estimated') or {})
    assert diag.get('status') == 'success'
    assert float((adjusted.get('AAA') or {}).get('target_position') or 0.0) == 0.0
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') != 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == ''
    assert abs(float((adjusted.get('BBB') or {}).get('target_position') or 0.0) - 0.2) < 1e-9
    assert str((adjusted.get('BBB') or {}).get('override_reason') or '') == 'trading_policy_turnover_sell_budget_cap'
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
    signals = {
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

    turnover = ((diag.get('effects') or {}).get('turnover_estimated') or {})
    assert diag.get('status') == 'success'
    assert float((adjusted.get('AAA') or {}).get('target_position') or 0.0) == 0.0
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') != 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == ''
    assert abs(float((adjusted.get('BBB') or {}).get('target_position') or 0.0) - 0.2) < 1e-9
    assert str((adjusted.get('BBB') or {}).get('override_reason') or '') == 'trading_policy_turnover_sell_budget_cap'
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
        signals={'DDD': {'target_position': 0.01, 'policy_entry_score': 0.95}},
        market_env_evidence={'status': 'success', 'environment': 'neutral', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0, 'DDD': 10.0},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    assert float((adjusted.get('AAA') or {}).get('target_position') or 0.0) < 0.5
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') == 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == 'trading_policy_stop_loss_enforced'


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
        signals={'DDD': {'target_position': 0.01, 'policy_entry_score': 0.95}},
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0, 'DDD': 10.0},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    assert float((adjusted.get('AAA') or {}).get('target_position') or 0.0) == 0.3
    assert str((adjusted.get('AAA') or {}).get('policy_scope') or '') == 'global'
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == 'trading_policy_max_position_size_cap'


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
        signals={'DDD': {'target_position': 0.2, 'policy_entry_score': 0.95}},
        market_env_evidence={'status': 'success', 'risk_level': 'low'},
        portfolio=portfolio,
        shares_by_symbol={'AAA': 1000.0},
        cost_price_by_symbol={'AAA': 10.0, 'DDD': 10.0},
        policy_config_override=policy_override,
    )

    assert diag.get('status') == 'success'
    assert float((adjusted.get('AAA') or {}).get('target_position') or 0.0) == 0.3
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == 'trading_policy_max_position_size_cap'
    assert ((diag.get('effects') or {}).get('carry_forward_max_position_dropped_symbols') or []) == []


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
    signals = {
        'AAA': {'target_position': 0.1, 'policy_entry_score': 0.40},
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
    assert ((diag.get('effects') or {}).get('gross_exposure_capped_symbols') or []) == ['AAA', 'BBB', 'CCC']
    assert ((diag.get('effects') or {}).get('unclassified_override_reason_symbols') or []) == []
    assert int((diag.get('effects') or {}).get('unclassified_override_reason_count') or 0) == 0
    assert str((adjusted.get('AAA') or {}).get('override_reason') or '') == 'trading_policy_turnover_sell_budget_cap'
    assert str((adjusted.get('BBB') or {}).get('override_reason') or '') == 'trading_policy_target_gross_exposure_cap'
    assert str((adjusted.get('CCC') or {}).get('override_reason') or '') == 'trading_policy_target_gross_exposure_cap'
    assert ((diag.get('effects') or {}).get('turnover_buy_budget_capped_symbols') or []) == ['CCC']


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
    assert gate.get('probability_top2_margin_scope') == 'direction_volatility_axis_combined'
    axis_read = gate.get('probability_axis_read') or {}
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
    regime = diag.get('market_regime_position') or {}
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
    gate = diag.get('market_env_behavior_gate') or {}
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
    shadow = diag.get('market_fact_shadow_advice') or {}
    assert shadow.get('status') == 'ready'
    assert shadow.get('advice_level') == 'risk_reduce_shadow'
    assert shadow.get('used_for_behavior') is False
    assert shadow.get('no_behavior_change') is True
    assert shadow['shadow_suggestions']['target_cash_ratio_shadow'] == 0.35
    assert shadow['shadow_suggestions']['max_daily_turnover_buy_shadow'] == 0.10
    assert shadow['shadow_suggestions']['actions']['reduce_buy_budget_shadow'] is True
    shadow_v2 = diag.get('market_fact_shadow_advice_v2') or {}
    assert shadow_v2.get('status') == 'ready'
    assert shadow_v2.get('advice_level') == 'risk_reduce_shadow_v2_action'
    assert shadow_v2.get('used_for_behavior') is False
    assert shadow_v2.get('no_behavior_change') is True
    assert shadow_v2['shadow_suggestions']['target_cash_ratio_shadow'] == params.target_cash_ratio
    assert shadow_v2['shadow_suggestions']['max_gross_exposure_shadow'] is None
    assert shadow_v2['shadow_suggestions']['entry_delta_score_add_shadow'] == 0.0
    assert shadow_v2['shadow_suggestions']['actions']['reduce_buy_budget_shadow'] is True
    assert shadow_v2['shadow_suggestions']['actions']['cap_total_position_shadow'] is False
    shadow_v3 = diag.get('market_fact_attack_quality_shadow_v3') or {}
    assert shadow_v3.get('status') == 'ready'
    assert shadow_v3.get('advice_level') == 'neutral_shadow_v3'
    assert shadow_v3.get('used_for_behavior') is False
    assert shadow_v3.get('no_behavior_change') is True
    assert shadow_v3['shadow_suggestions']['actions']['reduce_existing_position_shadow'] is False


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

    shadow = diag.get('market_fact_shadow_advice') or {}
    assert shadow.get('advice_level') == 'caution_shadow'
    shadow_v2 = diag.get('market_fact_shadow_advice_v2') or {}
    assert shadow_v2.get('advice_level') == 'recovery_support_shadow_v2'
    assert shadow_v2['condition_readout']['repair_guard'] is True
    assert shadow_v2['shadow_suggestions']['actions']['reduce_buy_budget_shadow'] is False
    assert shadow_v2['shadow_suggestions']['actions']['cap_total_position_shadow'] is False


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
    shadow_v3 = diag.get('market_fact_attack_quality_shadow_v3') or {}
    assert shadow_v3.get('status') == 'ready'
    assert shadow_v3.get('advice_level') == 'attack_support_v3'
    assert shadow_v3['condition_readout']['attack_support'] is True
    assert shadow_v3['shadow_suggestions']['actions']['allow_extra_buy_acceleration_shadow'] is True
    assert shadow_v3['shadow_suggestions']['actions']['release_idle_cash_buffer_shadow'] is True
    assert shadow_v3['shadow_suggestions']['actions']['reduce_existing_position_shadow'] is False
    assert shadow_v3['shadow_suggestions']['max_daily_turnover_buy_shadow'] > params.max_daily_turnover_buy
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

    shadow_v3 = diag.get('market_fact_attack_quality_shadow_v3') or {}
    assert shadow_v3.get('advice_level') == 'weak_no_accelerate_v3'
    assert shadow_v3['condition_readout']['weak_no_accelerate'] is True
    assert shadow_v3['shadow_suggestions']['actions']['block_extra_buy_acceleration_shadow'] is True
    assert shadow_v3['shadow_suggestions']['actions']['allow_extra_buy_acceleration_shadow'] is False
    assert shadow_v3['shadow_suggestions']['actions']['reduce_existing_position_shadow'] is False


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

    shadow_v3 = diag.get('market_fact_attack_quality_shadow_v3') or {}
    assert shadow_v3.get('advice_level') == 'extreme_repair_probe_v3'
    assert shadow_v3['condition_readout']['extreme_repair_probe'] is True
    assert shadow_v3['condition_readout']['extreme_risk_default_mode'] == 'observe_only_until_repair_evidence'
    assert shadow_v3['shadow_suggestions']['actions']['probe_extreme_repair_shadow'] is True
    assert shadow_v3['shadow_suggestions']['actions']['allow_extra_buy_acceleration_shadow'] is False
    assert shadow_v3['shadow_suggestions']['actions']['reduce_existing_position_shadow'] is False
    semantics = shadow_v3['shadow_suggestions']['extreme_risk_semantics']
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

    shadow_v3 = diag.get('market_fact_attack_quality_shadow_v3') or {}
    assert shadow_v3.get('advice_level') == 'extreme_observe_v3'
    assert shadow_v3['condition_readout']['extreme_observe'] is True
    assert shadow_v3['condition_readout']['extreme_risk_default_mode'] == 'observe_only_until_repair_evidence'
    assert shadow_v3['shadow_suggestions']['actions']['probe_extreme_repair_shadow'] is False
    assert shadow_v3['shadow_suggestions']['actions']['allow_extra_buy_acceleration_shadow'] is False
    semantics = shadow_v3['shadow_suggestions']['extreme_risk_semantics']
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

    shadow = diag.get('market_fact_shadow_advice') or {}
    assert shadow.get('status') == 'degraded'
    assert shadow.get('reason') == 'required_market_fact_missing'
    assert 'drawdown_20d' in shadow.get('missing_fields', [])
    assert shadow.get('used_for_behavior') is False
    shadow_v2 = diag.get('market_fact_shadow_advice_v2') or {}
    assert shadow_v2.get('status') == 'degraded'
    assert shadow_v2.get('reason') == 'required_market_fact_missing'
    assert shadow_v2.get('used_for_behavior') is False
    shadow_v3 = diag.get('market_fact_attack_quality_shadow_v3') or {}
    assert shadow_v3.get('status') == 'degraded'
    assert shadow_v3.get('reason') == 'required_market_fact_missing'
    assert shadow_v3.get('used_for_behavior') is False


def test_policy_records_continuation_policy_v1_without_new_top_level_legacy_shadow_alias(tmp_path, monkeypatch) -> None:
    import zservices.trading.trading_policy_service as m

    structure_dir = tmp_path / 'runtime_data' / 'tmp' / 'structure_intent_fullscope'
    structure_dir.mkdir(parents=True, exist_ok=True)
    structure_path = structure_dir / 'structure_intent_report_last.json'
    structure_path.write_text(
        json.dumps(
            {
                'status': 'ready',
                'research_only': True,
                'formal_use_allowed': False,
                'results': {
                    'windows': [
                        {
                            'status': 'ready',
                            'trade_date': '2026-05-13',
                            'symbol_readout_map': {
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
                        }
                    ]
                },
            },
            ensure_ascii=False,
        ),
        encoding='utf-8',
    )
    breadth_path = tmp_path / 'runtime_data' / 'market_breadth_daily_last.json'
    breadth_path.parent.mkdir(parents=True, exist_ok=True)
    breadth_path.write_text(
        json.dumps(
            {
                'status': 'ready',
                'source_trade_date': '2026-05-13',
                'breadth': 0.75,
                'no_behavior_change': True,
            },
            ensure_ascii=False,
        ),
        encoding='utf-8',
    )
    monkeypatch.setattr(m, 'STRUCTURE_INTENT_FULLSCOPE_LAST_PATH', structure_path)
    monkeypatch.setattr(m, 'MARKET_BREADTH_LAST_PATH', breadth_path)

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
    signals = {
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

    assert float(adjusted['AAA']['target_position']) == 0.4
    assert float(adjusted['BBB']['target_position']) == 0.3
    assert float(adjusted['CCC']['target_position']) == 0.2
    policy = diag.get('continuation_policy_v1') or {}
    assert 'continuation_shadow_v1' not in diag
    assert policy.get('business_strategy_version') == 'v3.2'
    assert '买入加速重定向到仓位管理' in str(policy.get('business_strategy_definition') or '')
    compat = policy.get('history_read_compatibility') or {}
    assert compat.get('legacy_top_level_alias') == 'continuation_shadow_v1'
    assert compat.get('legacy_top_level_alias_new_write_stopped') is True
    assert compat.get('legacy_per_symbol_shadow_fields_retained') is True
    assert compat.get('history_read_scope') == 'historical_plan_readback_only'
    assert policy.get('used_for_behavior') is False
    assert policy.get('no_behavior_change') is True
    assert policy.get('formal_use_allowed') is False
    assert policy.get('formal_use_scope') == 'diagnostic_only'
    assert policy.get('parameterization_mode') == 'stable_not_market_4state_specific'
    thresholds = policy.get('thresholds') or {}
    assert (thresholds.get('strong_confirmed_continuation') or {}).get('breadth_gte') == 0.72
    assert (thresholds.get('normal_watch_continuation') or {}).get('breadth_gte') == 0.70
    aaa = (policy.get('per_symbol') or {}).get('AAA', {})
    bbb = (policy.get('per_symbol') or {}).get('BBB', {})
    ccc = (policy.get('per_symbol') or {}).get('CCC', {})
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
    summary = policy.get('summary') or {}
    assert summary.get('strong_confirmed_count') == 2
    assert summary.get('candidate_watch_count') == 0
    assert summary.get('reduce_slowdown_count') == 2
    assert summary.get('strong_confirmed_symbols') == ['AAA', 'CCC']
    assert summary.get('candidate_watch_symbols') == []


def test_policy_records_continuation_policy_v1_candidate_watch_as_diagnostic_only(tmp_path, monkeypatch) -> None:
    import zservices.trading.trading_policy_service as m

    structure_dir = tmp_path / 'runtime_data' / 'tmp' / 'structure_intent_fullscope'
    structure_dir.mkdir(parents=True, exist_ok=True)
    structure_path = structure_dir / 'structure_intent_report_last.json'
    structure_path.write_text(
        json.dumps(
            {
                'status': 'ready',
                'research_only': True,
                'formal_use_allowed': False,
                'results': {
                    'windows': [
                        {
                            'status': 'ready',
                            'trade_date': '2026-05-13',
                            'symbol_readout_map': {
                                'AAA': {
                                    'trade_date': '2026-05-13',
                                    'structure_scores': {
                                        'pullback_quality': 0.50,
                                        'distribution_risk_score': 0.22,
                                    },
                                },
                            },
                        }
                    ]
                },
            },
            ensure_ascii=False,
        ),
        encoding='utf-8',
    )
    breadth_path = tmp_path / 'runtime_data' / 'market_breadth_daily_last.json'
    breadth_path.parent.mkdir(parents=True, exist_ok=True)
    breadth_path.write_text(
        json.dumps(
            {
                'status': 'ready',
                'source_trade_date': '2026-05-13',
                'breadth': 0.71,
                'no_behavior_change': True,
            },
            ensure_ascii=False,
        ),
        encoding='utf-8',
    )
    monkeypatch.setattr(m, 'STRUCTURE_INTENT_FULLSCOPE_LAST_PATH', structure_path)
    monkeypatch.setattr(m, 'MARKET_BREADTH_LAST_PATH', breadth_path)

    cfg = _Cfg(max_position_size=0.9, target_gross_exposure=1.0)
    portfolio = {
        'cash': 10000.0,
        'total_value': 100000.0,
        'positions': {'AAA': 0.4},
        'market_data': {'AAA': {'close': 12.0, 'last_price': 12.0}},
    }
    signals = {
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

    assert float(adjusted['AAA']['target_position']) == 0.4
    shadow = diag.get('continuation_policy_v1') or {}
    assert shadow.get('business_strategy_version') == 'v3.2'
    per_symbol = shadow.get('per_symbol') or {}
    aaa = per_symbol.get('AAA') or {}
    assert aaa.get('hold_extension_shadow') is False
    assert aaa.get('take_profit_slowdown_shadow') is True
    assert aaa.get('reduce_slowdown_shadow') is True
    assert aaa.get('continuation_shadow_status') == 'watch'
    assert aaa.get('continuation_shadow_tier') == 'normal_watch_continuation'
    assert aaa.get('continuation_shadow_tier_label') == 'normal_watch'
    assert (aaa.get('continuation_shadow_tier_thresholds') or {}).get('breadth_gte') == 0.70
    assert aaa.get('take_profit_slowdown_policy_signal') is True
    assert aaa.get('continuation_policy_status') == 'watch'
    assert aaa.get('continuation_policy_tier') == 'normal_watch_continuation'
    assert aaa.get('formal_behavior_eligible') is False
    assert aaa.get('formal_behavior_scope') == 'diagnostic_only'
    assert aaa.get('candidate_formal_behavior_eligible') is False
    summary = shadow.get('summary') or {}
    assert summary.get('strong_confirmed_count') == 0
    assert summary.get('candidate_watch_count') == 1
    assert summary.get('reduce_slowdown_count') == 1
    assert summary.get('strong_confirmed_symbols') == []
    assert summary.get('candidate_watch_symbols') == ['AAA']
