"""
文件路径：tests/tools/test_rl_learning_fields_shadow_report.py
文件名：test_rl_learning_fields_shadow_report.py
文件职责：验证 RL learning_fields shadow 报告的核心口径，确保只统计合格 run、兼容 /app 路径、并按最新 finished_at 选择 run。

我们想做什么（目标）：
- 不跑真实长训练，也能验证 shadow 稳定性/覆盖率报告不会选错 run、不会被容器路径误导。

为什么要做（贴近炒股赚钱）：
- 如果报告把旧 run、错 trader、或错误路径当成最新证据，业务上就会误判"建议稳不稳、值不值钱"。

做完如何判断有没有用（验收）：
- 报告必须能选到最新合格 run，能计算 stability，对 /app 路径能正确回退到本地 sibling artifact。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import cast

from tests.fixtures.common import write_json_test_file as _write_json
from tools import write_rl_learning_fields_shadow_report as tool

JsonDict = dict[str, object]


def _as_json_dict(value: object) -> JsonDict:
    assert isinstance(value, dict)
    return cast(JsonDict, value)


def _as_json_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return cast(list[object], value)


def _as_floatable(value: object) -> float | int | str:
    assert isinstance(value, (float, int, str))
    return value


def _json_dict_item(payload: JsonDict, key: str) -> JsonDict:
    return _as_json_dict(payload[key])


def _summary_for_trader(report: JsonDict, trader_type: str) -> JsonDict:
    return _json_dict_item(_json_dict_item(report, 'summary_by_trader'), trader_type)


def test_build_shadow_report_selects_latest_ready_run_and_cross_trader(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path('runtime_data/training_runs/rl_stable_latest/manifest.json'),
        {
            'run_id': 'rl_stable_latest',
            'status': 'completed',
            'trader_type': 'stable',
            'as_of_date': '2026-03-06',
            'finished_at_utc': '2026-03-07T00:39:11Z',
            'metrics': {
                'quality_gate': {'passed': True},
                'evidence_gate': {'passed': True},
                'eval': {
                    'action_diagnostics': {
                        'bucket_action_usage': {
                            'configured_bucket_count': 5,
                            'configured_target_position_buckets': [0.0, 0.25, 0.5, 0.75, 1.0],
                            'bucket_action_counts': {'bucket_0': 9, 'bucket_1': 0, 'bucket_2': 0, 'bucket_3': 0, 'bucket_4': 11},
                            'edge_bucket_rate': 1.0,
                            'distinct_bucket_count': 2,
                            'avg_target_position_ratio': 0.65,
                            'bucket_saturation_suspected': True,
                        }
                    },
                    'buy_execution_diagnostics': {
                        'buy_request_count_mean': 2.0,
                        'buy_trade_count_mean': 1.0,
                        'buy_partial_fill_count_mean': 1.0,
                        'buy_reallocation_fill_count_mean': 1.0,
                        'buy_reallocated_value_total_mean': 100.0,
                        'buy_fill_ratio_total_mean': 0.625,
                    },
                    'cash_reserve_diagnostics': {
                        'cash_reserve_step_count_mean': 6.0,
                        'cash_reserve_pressured_step_count_mean': 2.0,
                        'cash_reserve_ratio_mean': 0.2,
                        'reserved_cash_target_mean': 2000.0,
                        'deployable_cash_target_hint_mean': 8000.0,
                    },
                    'sell_execution_diagnostics': {
                        'sell_trade_count_mean': 2.0,
                        'sell_stop_loss_count_mean': 1.0,
                        'sell_take_profit_count_mean': 1.0,
                        'sell_rebalance_count_mean': 0.0,
                        'sell_realized_pnl_ratio_mean': -0.05,
                        'sell_stop_loss_realized_pnl_ratio_mean': -0.20,
                        'sell_take_profit_realized_pnl_ratio_mean': 0.10,
                        'sell_rebalance_realized_pnl_ratio_mean': None,
                    },
                    'risk_response_diagnostics': {
                        'by_signal': {
                            'stop_loss': {
                                'seen_count_total': 3,
                                'de_risking_count_total': 2,
                                'holding_risk_count_total': 0,
                                'adding_risk_count_total': 1,
                                'de_risk_rate': 2.0 / 3.0,
                                'adding_risk_rate': 1.0 / 3.0,
                                'avg_de_risk_ratio': 0.7,
                            },
                            'take_profit': {
                                'seen_count_total': 1,
                                'de_risking_count_total': 1,
                                'holding_risk_count_total': 0,
                                'adding_risk_count_total': 0,
                                'de_risk_rate': 1.0,
                                'adding_risk_rate': 0.0,
                                'avg_de_risk_ratio': 0.5,
                            },
                        }
                    },
                },
            },
            'selection': {'fine_symbol_count': 20, 'broad_symbol_count': 20},
            'metadata': {
                'learned_fields_artifact_path': '/app/runtime_data/training_runs/rl_stable_latest/learning_fields_shadow.json',
                'homogeneity_report': {'mode': 'formal'},
                'observation_schema_version': 'd1_observation_v1',
                'feature_set_id': 'd1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5',
                'latest_complete_trade_date': '20260306',
            },
        },
    )
    _write_json(
        Path('runtime_data/training_runs/rl_stable_latest/learning_fields_shadow.json'),
        {
            'mode': 'shadow',
            'trader_type': 'stable',
            'ready_for_learned_fields': True,
            'symbols': {
                '000001.SZ': {'local_intended_target_position_before_position_sizing': 0.30, 'local_urgency_before_rebalance_scheduler': 0.75, 'action_name': 'buy'},
                '000002.SZ': {'local_intended_target_position_before_position_sizing': 0.20, 'local_urgency_before_rebalance_scheduler': 0.50, 'action_name': 'buy'},
            },
        },
    )

    _write_json(
        Path('runtime_data/training_runs/rl_trend_old/manifest.json'),
        {
            'run_id': 'rl_trend_old',
            'status': 'completed',
            'trader_type': 'trend',
            'as_of_date': '2026-03-06',
            'finished_at_utc': '2026-03-07T00:54:02Z',
            'metrics': {'quality_gate': {'passed': True}, 'evidence_gate': {'passed': True}},
            'selection': {'fine_symbol_count': 20, 'broad_symbol_count': 20},
            'metadata': {'homogeneity_report': {'mode': 'formal'}},
        },
    )
    _write_json(
        Path('runtime_data/training_runs/rl_trend_old/learning_fields_shadow.json'),
        {
            'mode': 'shadow',
            'trader_type': 'trend',
            'ready_for_learned_fields': True,
            'symbols': {
                '000001.SZ': {'local_intended_target_position_before_position_sizing': 0.10, 'local_urgency_before_rebalance_scheduler': 0.20, 'action_name': 'hold'},
                '000002.SZ': {'local_intended_target_position_before_position_sizing': 0.00, 'local_urgency_before_rebalance_scheduler': 0.00, 'action_name': 'hold'},
            },
        },
    )

    _write_json(
        Path('runtime_data/training_runs/rl_trend_new/manifest.json'),
        {
            'run_id': 'rl_trend_new',
            'status': 'completed',
            'trader_type': 'trend',
            'as_of_date': '2026-03-06',
            'finished_at_utc': '2026-03-07T00:57:18Z',
            'metrics': {'quality_gate': {'passed': True}, 'evidence_gate': {'passed': True}},
            'selection': {'fine_symbol_count': 20, 'broad_symbol_count': 20},
            'metadata': {
                'learned_fields_artifact_path': '/app/runtime_data/training_runs/rl_trend_new/learning_fields_shadow.json',
                'homogeneity_report': {'mode': 'formal'},
                'observation_schema_version': 'd1_observation_v1',
                'feature_set_id': 'd1_observation_v1__tech21__fund0__sector7__cyq0__portfolio5',
                'latest_complete_trade_date': '20260306',
            },
        },
    )
    _write_json(
        Path('runtime_data/training_runs/rl_trend_new/learning_fields_shadow.json'),
        {
            'mode': 'shadow',
            'trader_type': 'trend',
            'ready_for_learned_fields': True,
            'symbols': {
                '000001.SZ': {'local_intended_target_position_before_position_sizing': 0.00, 'local_urgency_before_rebalance_scheduler': 0.00, 'action_name': 'hold'},
                '000002.SZ': {'local_intended_target_position_before_position_sizing': 0.35, 'local_urgency_before_rebalance_scheduler': 0.88, 'action_name': 'buy'},
            },
        },
    )

    rep = tool.build_shadow_report(
        training_runs_root=Path('runtime_data/training_runs'),
        trader_types=['stable', 'trend'],
        max_runs_per_trader=5,
    )

    stable = _summary_for_trader(rep, 'stable')
    trend = _summary_for_trader(rep, 'trend')
    cross = _json_dict_item(_json_dict_item(rep, 'cross_trader'), 'stable__trend')
    stable_latest = _json_dict_item(stable, 'latest')
    trend_latest = _json_dict_item(trend, 'latest')
    trend_stability = _json_dict_item(trend, 'stability_vs_previous')
    stable_biz = _json_dict_item(stable, 'business_acceptance_summary')
    stable_biz_readout = _json_dict_item(stable_biz, 'business_readout')
    overall_biz = _json_dict_item(rep, 'business_acceptance_summary')
    overall_biz_readout = _json_dict_item(overall_biz, 'business_readout')

    assert stable_latest['run_id'] == 'rl_stable_latest'
    assert stable_latest['coverage_vs_fine'] == 0.1
    assert trend_latest['run_id'] == 'rl_trend_new'
    assert trend_stability['status'] == 'ok'
    assert trend_stability['latest_run_id'] == 'rl_trend_new'
    assert stable_latest['observation_summary'] == '输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260306'
    assert bool(stable_biz['bucket_saturation_suspected']) is True
    stable_note = str(stable_biz_readout.get('note') or '')
    assert '动作桶=5档' in stable_note
    assert '止损响应=3次' in stable_note
    assert '二次回填=1.0次' in stable_note
    assert '现金保留提示=20.0%' in stable_note
    assert '卖出执行=2.0笔' in stable_note
    assert bool(stable_biz['risk_response_observed']) is True
    assert bool(stable_biz['buy_reallocation_observed']) is True
    assert bool(stable_biz['cash_reserve_observed']) is True
    assert bool(stable_biz['sell_execution_observed']) is True
    assert abs(float(_as_floatable(stable_biz.get('stop_loss_adding_risk_rate') or 0.0)) - (1.0 / 3.0)) < 1e-6
    overall_note = str(overall_biz_readout.get('note') or '')
    assert '疑似桶位贴边的 trader=stable' in overall_note
    assert '止损压力下仍出现逆势加仓的 trader=stable' in overall_note
    assert _as_json_list(overall_biz.get('traders_with_risk_response_observed') or []) == ['stable']
    assert _as_json_list(overall_biz.get('traders_with_buy_reallocation_observed') or []) == ['stable']
    assert _as_json_list(overall_biz.get('traders_with_cash_reserve_observed') or []) == ['stable']
    assert _as_json_list(overall_biz.get('traders_with_stop_loss_adding_risk') or []) == ['stable']
    assert '输入配方出现 2 套' in overall_note
    assert cross['status'] == 'ok'
    assert cross['overlap_count'] == 2
    action_pair_mix = _json_dict_item(cross, 'action_pair_mix')
    assert 'buy__buy' in action_pair_mix or 'buy__hold' in action_pair_mix


def test_build_shadow_report_observation_summary_surfaces_suspend_exemption(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path('runtime_data/training_runs/rl_stable_suspend/manifest.json'),
        {
            'run_id': 'rl_stable_suspend',
            'status': 'completed',
            'trader_type': 'stable',
            'as_of_date': '2026-03-06',
            'finished_at_utc': '2026-03-07T00:39:11Z',
            'metrics': {'quality_gate': {'passed': True}, 'evidence_gate': {'passed': True}},
            'selection': {'fine_symbol_count': 20, 'broad_symbol_count': 20},
            'metadata': {
                'learned_fields_artifact_path': '/app/runtime_data/training_runs/rl_stable_suspend/learning_fields_shadow.json',
                'homogeneity_report': {'mode': 'formal'},
                'observation_schema_version': 'd1_observation_v1',
                'feature_set_id': 'd1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5',
                'latest_complete_trade_date': '20260306',
                'observation_preflight': {
                    'latest_date_based_complete_trade_date': '20260306',
                    'latest_complete_trade_date_resolution_status': 'exact_date_based_with_suspend_exemption',
                    'cyq_suspend_exempt_symbol_count': 1,
                    'cyq_suspend_exempt_symbols_sample': ['600673.SH'],
                },
            },
        },
    )
    _write_json(
        Path('runtime_data/training_runs/rl_stable_suspend/learning_fields_shadow.json'),
        {
            'mode': 'shadow',
            'trader_type': 'stable',
            'ready_for_learned_fields': True,
            'symbols': {
                '600673.SH': {'local_intended_target_position_before_position_sizing': 0.0, 'local_urgency_before_rebalance_scheduler': 0.1, 'action_name': 'hold'},
            },
        },
    )

    rep = tool.build_shadow_report(
        training_runs_root=Path('runtime_data/training_runs'),
        trader_types=['stable'],
        max_runs_per_trader=5,
    )

    stable = _summary_for_trader(rep, 'stable')
    latest = _json_dict_item(stable, 'latest')
    assert latest['observation_summary'] == '输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260306｜停牌豁免=1只（样本=600673.SH）'


def test_build_shadow_report_surfaces_action_space_identity_note(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path('runtime_data/training_runs/rl_stable_continuous/manifest.json'),
        {
            'run_id': 'rl_stable_continuous',
            'status': 'completed',
            'trader_type': 'stable',
            'as_of_date': '2026-03-06',
            'finished_at_utc': '2026-03-07T01:11:11Z',
            'metrics': {
                'quality_gate': {'passed': True},
                'evidence_gate': {'passed': True},
                'eval': {
                    'episodes': 6,
                    'action_diagnostics': {
                        'action_space_summary': {
                            'family': 'continuous_target_position',
                            'version': 'v1',
                            'projection_mode': 'target_position_ratio_v1',
                            'summary_line': '动作空间=连续目标仓位(v1)｜投影=target_position_ratio_v1｜边界贴边占比=25.0%｜平均目标仓位=42.0%｜平均调仓幅度=18.0%',
                        }
                    },
                },
            },
            'selection': {'fine_symbol_count': 20, 'broad_symbol_count': 20},
            'metadata': {
                'learned_fields_artifact_path': '/app/runtime_data/training_runs/rl_stable_continuous/learning_fields_shadow.json',
                'homogeneity_report': {'mode': 'formal'},
                'observation_schema_version': 'd1_observation_v1',
                'feature_set_id': 'd1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5',
                'latest_complete_trade_date': '20260306',
            },
        },
    )
    _write_json(
        Path('runtime_data/training_runs/rl_stable_continuous/learning_fields_shadow.json'),
        {
            'mode': 'shadow',
            'trader_type': 'stable',
            'ready_for_learned_fields': True,
            'symbols': {
                '000001.SZ': {'local_intended_target_position_before_position_sizing': 0.42, 'local_urgency_before_rebalance_scheduler': 0.66, 'action_name': 'buy'},
            },
        },
    )

    rep = tool.build_shadow_report(
        training_runs_root=Path('runtime_data/training_runs'),
        trader_types=['stable'],
        max_runs_per_trader=5,
    )

    stable = _summary_for_trader(rep, 'stable')
    stable_biz = _json_dict_item(stable, 'business_acceptance_summary')
    stable_biz_readout = _json_dict_item(stable_biz, 'business_readout')
    note = str(stable_biz_readout.get('note') or '')
    assert '动作空间=连续目标仓位(v1)' in note
    assert bool(stable_biz.get('action_space_found')) is True
    assert '动作空间=连续目标仓位(v1)' in str(stable_biz.get('action_space_summary_line') or '')


def test_build_shadow_report_skips_smoke_runs_by_default(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path('runtime_data/training_runs/rl_stable_smoke/manifest.json'),
        {
            'run_id': 'rl_stable_smoke',
            'status': 'completed',
            'trader_type': 'stable',
            'as_of_date': '2026-03-06',
            'finished_at_utc': '2026-03-07T00:59:59Z',
            'metrics': {'quality_gate': {'passed': True}, 'evidence_gate': {'passed': True}},
            'metadata': {'homogeneity_report': {'mode': 'smoke'}},
        },
    )
    _write_json(
        Path('runtime_data/training_runs/rl_stable_smoke/learning_fields_shadow.json'),
        {
            'mode': 'shadow',
            'trader_type': 'stable',
            'ready_for_learned_fields': True,
            'symbols': {'000001.SZ': {'local_intended_target_position_before_position_sizing': 0.3, 'local_urgency_before_rebalance_scheduler': 0.7, 'action_name': 'buy'}},
        },
    )

    _write_json(
        Path('runtime_data/training_runs/rl_stable_formal/manifest.json'),
        {
            'run_id': 'rl_stable_formal',
            'status': 'completed',
            'trader_type': 'stable',
            'as_of_date': '2026-03-06',
            'finished_at_utc': '2026-03-07T00:58:58Z',
            'metrics': {'quality_gate': {'passed': True}, 'evidence_gate': {'passed': True}},
            'metadata': {'homogeneity_report': {'mode': 'formal'}},
        },
    )
    _write_json(
        Path('runtime_data/training_runs/rl_stable_formal/learning_fields_shadow.json'),
        {
            'mode': 'shadow',
            'trader_type': 'stable',
            'ready_for_learned_fields': True,
            'symbols': {'000001.SZ': {'local_intended_target_position_before_position_sizing': 0.1, 'local_urgency_before_rebalance_scheduler': 0.2, 'action_name': 'hold'}},
        },
    )

    rep = tool.build_shadow_report(
        training_runs_root=Path('runtime_data/training_runs'),
        trader_types=['stable'],
        max_runs_per_trader=5,
    )

    node = _summary_for_trader(rep, 'stable')
    latest = _json_dict_item(node, 'latest')
    assert node['ready_run_count'] == 1
    assert latest['run_id'] == 'rl_stable_formal'
    assert latest['run_mode'] == 'formal'


def test_build_shadow_report_exposes_previous_distinct_as_of(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    payloads = [
        (
            'rl_stable_latest_same_day',
            '2026-03-06',
            '2026-03-07T01:56:00Z',
            {'000001.SZ': {'local_intended_target_position_before_position_sizing': 0.30, 'local_urgency_before_rebalance_scheduler': 0.70, 'action_name': 'buy'}},
        ),
        (
            'rl_stable_prev_same_day',
            '2026-03-06',
            '2026-03-07T00:56:00Z',
            {'000001.SZ': {'local_intended_target_position_before_position_sizing': 0.30, 'local_urgency_before_rebalance_scheduler': 0.70, 'action_name': 'buy'}},
        ),
        (
            'rl_stable_prev_window',
            '2026-02-27',
            '2026-03-07T00:20:00Z',
            {'000001.SZ': {'local_intended_target_position_before_position_sizing': 0.10, 'local_urgency_before_rebalance_scheduler': 0.20, 'action_name': 'hold'}},
        ),
    ]
    for run_id, as_of_date, finished_at_utc, symbols in payloads:
        _write_json(
            Path(f'runtime_data/training_runs/{run_id}/manifest.json'),
            {
                'run_id': run_id,
                'status': 'completed',
                'trader_type': 'stable',
                'as_of_date': as_of_date,
                'finished_at_utc': finished_at_utc,
                'metrics': {'quality_gate': {'passed': True}, 'evidence_gate': {'passed': True}},
                'metadata': {'homogeneity_report': {'mode': 'formal'}},
            },
        )
        _write_json(
            Path(f'runtime_data/training_runs/{run_id}/learning_fields_shadow.json'),
            {
                'mode': 'shadow',
                'trader_type': 'stable',
                'ready_for_learned_fields': True,
                'symbols': symbols,
            },
        )

    rep = tool.build_shadow_report(
        training_runs_root=Path('runtime_data/training_runs'),
        trader_types=['stable'],
        max_runs_per_trader=5,
    )

    node = _summary_for_trader(rep, 'stable')
    stability = _json_dict_item(node, 'stability_vs_previous')
    stability_distinct_as_of = _json_dict_item(node, 'stability_vs_previous_distinct_as_of')
    assert stability['previous_run_id'] == 'rl_stable_prev_same_day'
    assert stability_distinct_as_of['previous_run_id'] == 'rl_stable_prev_window'
    assert stability_distinct_as_of['action_changed_count'] == 1


def test_build_shadow_report_exposes_same_input_and_design_flags(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    payloads = [
        ('rl_stable_seed42', 42, '2026-03-06', '2026-03-07T01:00:00Z'),
        ('rl_stable_seed7', 7, '2026-03-06', '2026-03-07T02:00:00Z'),
    ]
    for run_id, seed, as_of_date, finished_at_utc in payloads:
        _write_json(
            Path(f'runtime_data/training_runs/{run_id}/manifest.json'),
            {
                'run_id': run_id,
                'status': 'completed',
                'trader_type': 'stable',
                'seed': seed,
                'as_of_date': as_of_date,
                'finished_at_utc': finished_at_utc,
                'metrics': {'quality_gate': {'passed': True}, 'evidence_gate': {'passed': True}},
                'selection': {
                    'broad_symbols_hash': 'b1',
                    'fine_symbols_hash': 'f1',
                    'broad_symbol_count': 20,
                    'fine_symbol_count': 20,
                    'holdout_count': 4,
                    'candidate_snapshot_path': '/app/runtime_data/candidate_symbols_by_trader.json',
                    'universe_source': 'local_daily_dir',
                },
                'metadata': {
                    'homogeneity_report': {'mode': 'formal'},
                    'seed': seed,
                    'window_days': 730,
                    'eval_episodes': 25,
                    'reward_mode_effective': 'log_return',
                    'turnover_penalty_coef': 0.00025,
                    'invalid_action_penalty': 0.001,
                    'state_standardization_mode_effective': 'window',
                    'enable_fundamental': False,
                    'fundamental': {
                        'enabled_requested': False,
                        'enabled_effective': False,
                        'mode': 'disabled_by_request',
                        'compatibility_boundary': 'historical_optional_only',
                        'formal_mainline_dependency': 'not_required',
                    },
                    'sector_features': {'coverage': {'member_snapshot_fallback_used': False}},
                },
            },
        )
        _write_json(
            Path(f'runtime_data/training_runs/{run_id}/learning_fields_shadow.json'),
            {
                'mode': 'shadow',
                'trader_type': 'stable',
                'ready_for_learned_fields': True,
                'symbols': {'000001.SZ': {'local_intended_target_position_before_position_sizing': 0.3, 'local_urgency_before_rebalance_scheduler': 0.7, 'action_name': 'buy'}},
            },
        )

    rep = tool.build_shadow_report(
        training_runs_root=Path('runtime_data/training_runs'),
        trader_types=['stable'],
        max_runs_per_trader=5,
    )

    node = _summary_for_trader(rep, 'stable')
    cross_seed = _json_dict_item(node, 'stability_vs_previous_distinct_seed')
    latest = _json_dict_item(node, 'latest')
    assert cross_seed['previous_run_id'] == 'rl_stable_seed42'
    assert cross_seed['same_seed'] is False
    assert cross_seed['same_selection_signature'] is True
    assert cross_seed['same_design_signature'] is True
    zero_diff_context_flags = _as_json_list(cross_seed['zero_diff_context_flags'])
    assert 'same_selection_signature' in zero_diff_context_flags
    assert 'same_design_signature' in zero_diff_context_flags
    assert latest['fundamental_runtime_summary'] == (
        'req=0 eff=0 mode=disabled_by_request boundary=historical_optional_only dep=not_required'
    )


def test_build_shadow_report_exposes_eval_and_warm_start_profiles(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path('runtime_data/training_runs/rl_stable_profiled/manifest.json'),
        {
            'run_id': 'rl_stable_profiled',
            'status': 'completed',
            'trader_type': 'stable',
            'seed': 42,
            'as_of_date': '2026-03-06',
            'finished_at_utc': '2026-03-07T03:00:00Z',
            'metrics': {
                'quality_gate': {'passed': True},
                'evidence_gate': {'passed': True},
                'eval': {
                    'action_diagnostics': {
                        'action_rates': {'hold': 0.55, 'buy': 0.35, 'sell': 0.10},
                        'episodes_total': 15,
                        'episodes_with_non_hold': 15,
                        'symbol_diagnostics': {'episodes_with_executed_trade': 5},
                        'hold_collapse_suspected': False,
                        'action_collapse_suspected': False,
                        'action_collapse_action': 'hold',
                        'trade_execution': {'buy': {'attempts': 10, 'executed': 7, 'blocked': 3}},
                    },
                },
            },
            'warm_start': {
                'enabled': True,
                'source': 'autogen_champion',
                'strategy_id': 'autogen_research:stable:p1',
                'teacher_source_used': 'production',
                'imitation_metrics': {
                    'n_samples': 128,
                    'teacher_hold_rate': 0.72,
                    'teacher_buy_rate': 0.26,
                    'teacher_sell_rate': 0.02,
                    'pred_hold_rate': 0.46,
                    'pred_buy_rate': 0.52,
                    'pred_sell_rate': 0.02,
                    'action_acc_overall': 0.71,
                    'action_acc_non_hold': 0.94,
                    'rolled_back': False,
                    'failed_reason': None,
                },
            },
            'metadata': {'homogeneity_report': {'mode': 'formal'}},
        },
    )
    _write_json(
        Path('runtime_data/training_runs/rl_stable_profiled/learning_fields_shadow.json'),
        {
            'mode': 'shadow',
            'trader_type': 'stable',
            'ready_for_learned_fields': True,
            'symbols': {'000001.SZ': {'local_intended_target_position_before_position_sizing': 0.3, 'local_urgency_before_rebalance_scheduler': 0.7, 'action_name': 'buy'}},
        },
    )

    rep = tool.build_shadow_report(
        training_runs_root=Path('runtime_data/training_runs'),
        trader_types=['stable'],
        max_runs_per_trader=5,
    )

    latest = _json_dict_item(_summary_for_trader(rep, 'stable'), 'latest')
    eval_action_profile = _json_dict_item(latest, 'eval_action_profile')
    trade_execution = _json_dict_item(eval_action_profile, 'trade_execution')
    buy_execution = _json_dict_item(trade_execution, 'buy')
    warm_start_profile = _json_dict_item(latest, 'warm_start_profile')
    assert eval_action_profile['hold_rate'] == 0.55
    assert buy_execution['executed'] == 7
    assert warm_start_profile['enabled'] is True
    assert warm_start_profile['teacher_sell_rate'] == 0.02
    assert warm_start_profile['pred_buy_rate'] == 0.52


def test_build_shadow_report_exposes_cross_seed_transition_and_top_movers(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    payloads = [
        (
            'rl_stable_seed42',
            42,
            '2026-03-06',
            '2026-03-07T01:00:00Z',
            {
                '000001.SZ': {'local_intended_target_position_before_position_sizing': 0.30, 'local_urgency_before_rebalance_scheduler': 0.70, 'action_name': 'buy'},
                '000002.SZ': {'local_intended_target_position_before_position_sizing': 0.20, 'local_urgency_before_rebalance_scheduler': 0.60, 'action_name': 'buy'},
            },
        ),
        (
            'rl_stable_seed7',
            7,
            '2026-03-06',
            '2026-03-07T02:00:00Z',
            {
                '000001.SZ': {'local_intended_target_position_before_position_sizing': 0.00, 'local_urgency_before_rebalance_scheduler': 0.00, 'action_name': 'hold'},
                '000002.SZ': {'local_intended_target_position_before_position_sizing': 0.15, 'local_urgency_before_rebalance_scheduler': 0.40, 'action_name': 'buy'},
            },
        ),
    ]
    for run_id, seed, as_of_date, finished_at_utc, symbols in payloads:
        _write_json(
            Path(f'runtime_data/training_runs/{run_id}/manifest.json'),
            {
                'run_id': run_id,
                'status': 'completed',
                'trader_type': 'stable',
                'seed': seed,
                'as_of_date': as_of_date,
                'finished_at_utc': finished_at_utc,
                'metrics': {'quality_gate': {'passed': True}, 'evidence_gate': {'passed': True}},
                'selection': {
                    'broad_symbols_hash': 'b1',
                    'fine_symbols_hash': 'f1',
                    'broad_symbol_count': 20,
                    'fine_symbol_count': 20,
                    'holdout_count': 4,
                    'candidate_snapshot_path': '/app/runtime_data/candidate_symbols_by_trader.json',
                    'universe_source': 'local_daily_dir',
                },
                'metadata': {
                    'homogeneity_report': {'mode': 'formal'},
                    'seed': seed,
                    'window_days': 730,
                    'eval_episodes': 25,
                    'reward_mode_effective': 'log_return',
                    'turnover_penalty_coef': 0.00025,
                    'invalid_action_penalty': 0.001,
                    'state_standardization_mode_effective': 'window',
                    'enable_fundamental': False,
                    'sector_features': {'coverage': {'member_snapshot_fallback_used': False}},
                },
            },
        )
        _write_json(
            Path(f'runtime_data/training_runs/{run_id}/learning_fields_shadow.json'),
            {
                'mode': 'shadow',
                'trader_type': 'stable',
                'ready_for_learned_fields': True,
                'symbols': symbols,
            },
        )

    rep = tool.build_shadow_report(
        training_runs_root=Path('runtime_data/training_runs'),
        trader_types=['stable'],
        max_runs_per_trader=5,
    )

    node = _summary_for_trader(rep, 'stable')
    cross_seed = _json_dict_item(node, 'stability_vs_previous_distinct_seed')
    transition_mix = _json_dict_item(cross_seed, 'action_transition_mix_previous_to_latest')
    top_delta_target = _as_json_dict(_as_json_list(cross_seed['top_delta_target_symbols'])[0])
    top_delta_urgency = _as_json_dict(_as_json_list(cross_seed['top_delta_urgency_symbols'])[0])
    assert transition_mix['buy__hold'] == 1
    assert transition_mix['buy__buy'] == 1
    assert top_delta_target['symbol'] == '000001.SZ'
    assert top_delta_target['previous_action_name'] == 'buy'
    assert top_delta_target['latest_action_name'] == 'hold'
    assert abs(float(_as_floatable(top_delta_target['abs_delta_target'])) - 0.3) < 1e-9
    assert top_delta_urgency['symbol'] == '000001.SZ'
    assert abs(float(_as_floatable(top_delta_urgency['abs_delta_urgency'])) - 0.7) < 1e-9


def test_build_shadow_report_includes_blocked_formal_runs(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path('runtime_data/training_runs/rl_stable_failed/manifest.json'),
        {
            'run_id': 'rl_stable_failed',
            'status': 'completed',
            'trader_type': 'stable',
            'seed': 7,
            'as_of_date': '2026-03-06',
            'finished_at_utc': '2026-03-07T03:00:00Z',
            'metrics': {
                'quality_gate': {'passed': False, 'reasons': ['profitability_below_min']},
                'evidence_gate': {'passed': True, 'facts_only': True, 'reasons': []},
                'eval': {'profitability_mean': -0.05, 'win_rate_mean': 0.43, 'max_drawdown_mean': -0.27},
            },
            'metadata': {'homogeneity_report': {'mode': 'formal'}},
        },
    )

    rep = tool.build_shadow_report(
        training_runs_root=Path('runtime_data/training_runs'),
        trader_types=['stable'],
        max_runs_per_trader=5,
    )

    node = _summary_for_trader(rep, 'stable')
    blocked_run = _as_json_dict(_as_json_list(node['blocked_recent_runs'])[0])
    blocked_reasons = _as_json_list(blocked_run['blocked_reasons'])
    assert node['blocked_run_count'] == 1
    assert blocked_run['run_id'] == 'rl_stable_failed'
    assert 'quality_gate_failed' in blocked_reasons
    assert 'profitability_below_min' in blocked_reasons
    assert blocked_run['seed'] == 7


def test_build_shadow_report_skips_unready_or_blocked_runs(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path('runtime_data/training_runs/rl_stable_blocked/manifest.json'),
        {
            'run_id': 'rl_stable_blocked',
            'status': 'completed',
            'trader_type': 'stable',
            'as_of_date': '2026-03-06',
            'finished_at_utc': '2026-03-07T00:39:11Z',
            'metrics': {'quality_gate': {'passed': False}, 'evidence_gate': {'passed': True}},
        },
    )
    _write_json(
        Path('runtime_data/training_runs/rl_stable_blocked/learning_fields_shadow.json'),
        {
            'mode': 'shadow',
            'trader_type': 'stable',
            'ready_for_learned_fields': True,
            'symbols': {'000001.SZ': {'local_intended_target_position_before_position_sizing': 0.3, 'local_urgency_before_rebalance_scheduler': 0.7, 'action_name': 'buy'}},
        },
    )

    rep = tool.build_shadow_report(
        training_runs_root=Path('runtime_data/training_runs'),
        trader_types=['stable'],
        max_runs_per_trader=3,
    )

    node = _summary_for_trader(rep, 'stable')
    stability = _json_dict_item(node, 'stability_vs_previous')
    assert node['ready_run_count'] == 0
    assert node['latest'] is None
    assert stability['status'] == 'insufficient_history'



def test_build_shadow_report_exposes_business_acceptance_summary_for_min_shadow_only(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path('runtime_data/training_runs/rl_stable_min_shadow/manifest.json'),
        {
            'run_id': 'rl_stable_min_shadow',
            'status': 'completed',
            'trader_type': 'stable',
            'seed': 42,
            'as_of_date': '2026-03-06',
            'finished_at_utc': '2026-03-07T03:00:00Z',
            'metrics': {
                'quality_gate': {'passed': True},
                'evidence_gate': {'passed': True},
                'eval': {
                    'action_diagnostics': {
                        'action_rates': {'hold': 0.60, 'buy': 0.40, 'sell': 0.10},
                        'episodes_total': 15,
                        'episodes_with_non_hold': 15,
                        'symbol_diagnostics': {'episodes_with_executed_trade': 5},
                        'hold_collapse_suspected': False,
                        'action_collapse_suspected': False,
                        'action_collapse_action': None,
                    },
                    'buy_execution_diagnostics': {
                        'buy_request_count_mean': 2.0,
                        'buy_trade_count_mean': 1.0,
                        'buy_partial_fill_count_mean': 1.0,
                        'buy_reallocation_fill_count_mean': 1.0,
                        'buy_reallocated_value_total_mean': 100.0,
                        'buy_fill_ratio_total_mean': 0.625,
                    },
                    'sell_execution_diagnostics': {
                        'sell_trade_count_mean': 1.0,
                        'sell_stop_loss_count_mean': 1.0,
                        'sell_take_profit_count_mean': 0.0,
                        'sell_rebalance_count_mean': 0.0,
                        'sell_realized_pnl_ratio_mean': -0.08,
                        'sell_stop_loss_realized_pnl_ratio_mean': -0.08,
                        'sell_take_profit_realized_pnl_ratio_mean': None,
                        'sell_rebalance_realized_pnl_ratio_mean': None,
                    },
                    'risk_response_diagnostics': {
                        'by_signal': {
                            'stop_loss': {
                                'seen_count_total': 2,
                                'de_risking_count_total': 1,
                                'holding_risk_count_total': 1,
                                'adding_risk_count_total': 0,
                                'de_risk_rate': 0.5,
                                'adding_risk_rate': 0.0,
                                'avg_de_risk_ratio': 0.4,
                            },
                            'take_profit': {
                                'seen_count_total': 0,
                                'de_risking_count_total': 0,
                                'holding_risk_count_total': 0,
                                'adding_risk_count_total': 0,
                                'de_risk_rate': None,
                                'adding_risk_rate': None,
                                'avg_de_risk_ratio': None,
                            },
                        }
                    },
                },
            },
            'metadata': {
                'homogeneity_report': {'mode': 'formal'},
                'observation_schema_version': 'd1_observation_v1',
                'feature_set_id': 'd1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5',
                'observation_builder_id': 'stable_env_v4',
                'latest_complete_trade_date': '20260306',
            },
        },
    )
    _write_json(
        Path('runtime_data/training_runs/rl_stable_min_shadow/learning_fields_shadow.json'),
        {
            'mode': 'shadow',
            'trader_type': 'stable',
            'ready_for_learned_fields': True,
            'symbols': {
                '000001.SZ': {'local_intended_target_position_before_position_sizing': 0.30, 'local_urgency_before_rebalance_scheduler': 0.70, 'action_name': 'buy'},
                '000002.SZ': {'local_intended_target_position_before_position_sizing': 0.20, 'local_urgency_before_rebalance_scheduler': 0.50, 'action_name': 'buy'},
            },
        },
    )

    rep = tool.build_shadow_report(
        training_runs_root=Path('runtime_data/training_runs'),
        trader_types=['stable'],
        max_runs_per_trader=5,
    )

    node = _summary_for_trader(rep, 'stable')
    biz = _json_dict_item(node, 'business_acceptance_summary')
    biz_readout = _json_dict_item(biz, 'business_readout')
    latest = _json_dict_item(node, 'latest')
    overall = _json_dict_item(rep, 'business_acceptance_summary')
    overall_readout = _json_dict_item(overall, 'business_readout')
    assert biz['stage'] == 'shadow_target_position_only'
    assert biz['claim_boundary'] == 'minimum_shadow_closed_loop_only'
    assert biz['training_evidence_sufficient_for_shadow_verify'] is True
    assert biz['shadow_sell_distribution_observed'] is False
    assert biz['eval_sell_execution_observed'] is True
    assert 'shadow_sell_distribution_missing' in _as_json_list(biz['reasons'])
    biz_note = str(biz_readout.get('note') or '')
    assert str(biz_readout.get('headline') or '') == '最小目标仓位闭环已跑通，但卖出证据仍不足'
    assert '不能宣称已具备成熟卖出或止盈止损能力' in str(biz_readout.get('claim_boundary') or '')
    assert '空仓视角生成' in biz_note
    assert '输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260306' in biz_note
    assert '止损响应=2次' in biz_note
    assert '二次回填=1.0次' in biz_note
    assert '卖出执行=1.0笔' in biz_note
    assert latest['observation_builder_id'] == 'stable_env_v4'
    assert overall['traders_total'] == 1
    assert overall['traders_ready_for_min_shadow_verify'] == 1
    assert overall['traders_with_shadow_sell_path_observed'] == 0
    assert overall['traders_with_risk_response_observed_count'] == 1
    assert overall['traders_missing_sell_side_evidence'] == ['stable']
    assert str(overall_readout.get('headline') or '') == '已有最小 shadow 闭环，但卖出路径证据整体仍不足'
    assert '输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260306' in str(overall_readout.get('note') or '')



def test_build_shadow_report_exposes_business_acceptance_summary_for_shadow_sell_path(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path('runtime_data/training_runs/rl_trend_sell_path/manifest.json'),
        {
            'run_id': 'rl_trend_sell_path',
            'status': 'completed',
            'trader_type': 'trend',
            'seed': 42,
            'as_of_date': '2026-03-06',
            'finished_at_utc': '2026-03-07T04:00:00Z',
            'metrics': {
                'quality_gate': {'passed': True},
                'evidence_gate': {'passed': True},
                'eval': {
                    'action_diagnostics': {
                        'action_rates': {'hold': 0.50, 'buy': 0.30, 'sell': 0.20},
                        'episodes_total': 15,
                        'episodes_with_non_hold': 15,
                        'symbol_diagnostics': {'episodes_with_executed_trade': 6},
                        'hold_collapse_suspected': False,
                        'action_collapse_suspected': False,
                        'action_collapse_action': None,
                    },
                },
            },
            'metadata': {'homogeneity_report': {'mode': 'formal'}},
        },
    )
    _write_json(
        Path('runtime_data/training_runs/rl_trend_sell_path/learning_fields_shadow.json'),
        {
            'mode': 'shadow',
            'trader_type': 'trend',
            'ready_for_learned_fields': True,
            'symbols': {
                '000001.SZ': {'local_intended_target_position_before_position_sizing': 0.00, 'local_urgency_before_rebalance_scheduler': 0.20, 'action_name': 'sell'},
                '000002.SZ': {'local_intended_target_position_before_position_sizing': 0.35, 'local_urgency_before_rebalance_scheduler': 0.88, 'action_name': 'buy'},
            },
        },
    )

    rep = tool.build_shadow_report(
        training_runs_root=Path('runtime_data/training_runs'),
        trader_types=['trend'],
        max_runs_per_trader=5,
    )

    biz = _json_dict_item(_summary_for_trader(rep, 'trend'), 'business_acceptance_summary')
    biz_readout = _json_dict_item(biz, 'business_readout')
    overall = _json_dict_item(rep, 'business_acceptance_summary')
    overall_readout = _json_dict_item(overall, 'business_readout')
    assert biz['stage'] == 'shadow_sell_path_observed'
    assert biz['claim_boundary'] == 'shadow_sell_path_observed_not_full_trader_acceptance'
    assert biz['training_evidence_sufficient_for_shadow_verify'] is True
    assert biz['shadow_sell_distribution_observed'] is True
    assert biz['eval_sell_execution_observed'] is True
    assert str(biz_readout.get('headline') or '') == '已观察到卖出路径，但仍未到成熟交易员验收'
    assert overall['traders_with_shadow_sell_path_observed'] == 1
    assert overall['traders_missing_sell_side_evidence'] == []
    assert str(overall_readout.get('headline') or '') == '报告内 trader 均已观察到卖出路径'



def test_main_defaults_to_all_four_traders(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        'sys.argv',
        ['write_rl_learning_fields_shadow_report.py', '--out-last', 'runtime_data/tmp/out.json', '--out-hist-dir', 'runtime_data/tmp/hist'],
    )

    rc = tool.main()
    assert rc == 0

    payload = json.loads(Path('runtime_data/tmp/out.json').read_text(encoding='utf-8'))
    assert payload['inputs']['trader_types'] == ['stable', 'trend', 'opportunistic', 'explorer']
    assert set((payload.get('summary_by_trader') or {}).keys()) == {'stable', 'trend', 'opportunistic', 'explorer'}
