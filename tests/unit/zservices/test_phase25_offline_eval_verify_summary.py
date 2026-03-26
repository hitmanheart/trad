"""
文件路径：tests/unit/zservices/test_phase25_offline_eval_verify_summary.py
文件名：test_phase25_offline_eval_verify_summary.py
文件职责：保护 Phase 2.5 中 offline_eval_verify_summary 的最小组装层契约，确保 per-trader readout 能稳定产出 `decision / business_readout / evidence_snapshot`，避免 explorer 评估口径继续脑裂。
"""

from __future__ import annotations

import json
from pathlib import Path


class _Cfg:
    def __init__(self, report_path: Path, *, horizon: int = 60) -> None:
        self.offline_eval_report_path = str(report_path)
        self.offline_eval_horizon = int(horizon)


def _write_report(path: Path, *, total_return: float | None, eq_return: float | None, success: bool = True, reason: str = "", max_drawdown: float | None = None, turnover: float | None = None, sharpe_ratio: float | None = None, win_rate: float | None = None, profit_factor: float | None = None, held_add_compare_preview: list[dict[str, object]] | None = None) -> None:
    payload = {
        "generated_at": "2026-03-10T10:00:00Z",
        "window_end": "2026-03-07",
        "results": {
            "explorer__60": {
                "window_end": "2026-03-07",
                "plan_coverage_ratio": 1.0,
                "candidate": {
                    "metrics": {
                        "success": bool(success),
                        "total_return": total_return,
                        "reason": reason,
                        "max_drawdown": max_drawdown,
                        "sharpe_ratio": sharpe_ratio,
                        "win_rate": win_rate,
                        "profit_factor": profit_factor,
                    },
                    "execution_diagnostics": {
                        "cost": {
                            "turnover": turnover,
                        }
                    },
                },
                "candidate_held_add_experiment": ({"target_position_compare_preview": list(held_add_compare_preview or [])} if held_add_compare_preview else {}),
                "baselines": {
                    "equal_weight": {
                        "metrics": {
                            "success": True,
                            "total_return": eq_return,
                        }
                    }
                },
            }
        },
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _write_report_for_trader(path: Path, *, trader_type: str, total_return: float | None, eq_return: float | None, success: bool = True, reason: str = "", max_drawdown: float | None = None, turnover: float | None = None, sharpe_ratio: float | None = None, win_rate: float | None = None, profit_factor: float | None = None) -> None:
    payload = {
        "generated_at": "2026-03-10T10:00:00Z",
        "window_end": "2026-03-07",
        "results": {
            f"{trader_type}__60": {
                "window_end": "2026-03-07",
                "plan_coverage_ratio": 1.0,
                "candidate": {
                    "metrics": {
                        "success": bool(success),
                        "total_return": total_return,
                        "reason": reason,
                        "max_drawdown": max_drawdown,
                        "sharpe_ratio": sharpe_ratio,
                        "win_rate": win_rate,
                        "profit_factor": profit_factor,
                    },
                    "execution_diagnostics": {
                        "cost": {
                            "turnover": turnover,
                        }
                    },
                },
                "baselines": {
                    "equal_weight": {
                        "metrics": {
                            "success": True,
                            "total_return": eq_return,
                        }
                    }
                },
            }
        },
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def test_offline_eval_verify_summary_emits_formal_profitability_metrics_for_core_non_explorer_traders(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_team_signals import (
        _load_team_offline_eval_verify_summary,
    )

    cases = [
        ("stable", "稳健席位"),
        ("trend", "趋势席位"),
        ("opportunistic", "机会席位"),
    ]

    for trader_type, trader_label in cases:
        report = tmp_path / f"offline_eval_{trader_type}.json"
        _write_report_for_trader(
            report,
            trader_type=trader_type,
            total_return=0.07,
            eq_return=0.02,
            success=True,
            max_drawdown=-0.08,
            turnover=0.35,
            sharpe_ratio=1.15,
            win_rate=0.57,
            profit_factor=1.42,
        )

        out = _load_team_offline_eval_verify_summary(cfg=_Cfg(report), per_trader_diag={trader_type: {}})
        item = (out.get("by_trader") or {}).get(trader_type) or {}
        assert item.get("decision") == "pass", trader_type
        readout = item.get("business_readout") if isinstance(item.get("business_readout"), dict) else {}
        assert str(readout.get("headline") or "") == f"{trader_label} 在 60 交易日窗口内暂时跑赢 equal_weight", trader_type
        note = str(readout.get("note") or "")
        assert "sharpe=1.15" in note, trader_type
        assert "win_rate=57.0%" in note, trader_type
        assert "profit_factor=1.42" in note, trader_type
        assert "C2结论=" not in note, trader_type
        assert "C2对照=" not in note, trader_type
        snap = item.get("evidence_snapshot") if isinstance(item.get("evidence_snapshot"), dict) else {}
        assert snap.get("preferred_horizon") == 60, trader_type
        assert snap.get("window_end") == "2026-03-07", trader_type
        assert abs(float(snap.get("delta_vs_equal_weight") or 0.0) - 0.05) < 1e-12, trader_type
        assert abs(float(snap.get("sharpe_ratio") or 0.0) - 1.15) < 1e-12, trader_type
        assert abs(float(snap.get("win_rate") or 0.0) - 0.57) < 1e-12, trader_type
        assert abs(float(snap.get("profit_factor") or 0.0) - 1.42) < 1e-12, trader_type
        assert snap.get("c2_eval_scope") is None, trader_type


def test_offline_eval_verify_summary_attaches_bucket_contract_identity_to_note_and_snapshot(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_team_signals import (
        _load_team_offline_eval_verify_summary,
    )

    report = tmp_path / "offline_eval_stable.json"
    _write_report_for_trader(
        report,
        trader_type="stable",
        total_return=0.04,
        eq_return=0.01,
        success=True,
        max_drawdown=-0.06,
        turnover=0.28,
        sharpe_ratio=1.05,
        win_rate=0.55,
        profit_factor=1.33,
    )

    out = _load_team_offline_eval_verify_summary(
        cfg=_Cfg(report),
        per_trader_diag={
            "stable": {
                "learned_fields_summary": {
                    "dominant_seat_target_bucket_count": "5",
                    "dominant_bucket_experiment_label": "stable_b5_default",
                }
            }
        },
    )
    item = (out.get("by_trader") or {}).get("stable") or {}
    readout = item.get("business_readout") if isinstance(item.get("business_readout"), dict) else {}
    note = str(readout.get("note") or "")
    assert "动作桶=5档（stable_b5_default）" in note
    snap = item.get("evidence_snapshot") if isinstance(item.get("evidence_snapshot"), dict) else {}
    assert bool(snap.get("bucket_contract_found")) is True
    assert int(snap.get("seat_target_bucket_count") or 0) == 5
    assert str(snap.get("bucket_experiment_label") or "") == "stable_b5_default"
    assert str(snap.get("bucket_contract_summary_line") or "") == "动作桶=5档（stable_b5_default）"
    assert str(snap.get("d1_v2_gate_decision") or "") == "default_bucket_keep"
    assert "D1-V2结论=5档（stable_b5_default） 当前已能跑赢基线" in str(snap.get("d1_v2_gate_summary_line") or "")
    assert "D1-V2结论=5档（stable_b5_default） 当前已能跑赢基线" in note


def test_offline_eval_verify_summary_attaches_action_space_identity_to_note_and_snapshot(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_team_signals import (
        _load_team_offline_eval_verify_summary,
    )

    report = tmp_path / "offline_eval_trend.json"
    _write_report_for_trader(
        report,
        trader_type="trend",
        total_return=0.06,
        eq_return=0.01,
        success=True,
        max_drawdown=-0.05,
        turnover=0.24,
        sharpe_ratio=1.21,
        win_rate=0.58,
        profit_factor=1.44,
    )

    out = _load_team_offline_eval_verify_summary(
        cfg=_Cfg(report),
        per_trader_diag={
            "trend": {
                "learned_fields_summary": {
                    "dominant_action_space_family": "continuous_target_position",
                    "dominant_action_space_version": "v1",
                    "dominant_action_space_projection_mode": "target_position_ratio_v1",
                    "dominant_action_space_summary_line": "动作空间=连续目标仓位(v1)｜投影=target_position_ratio_v1｜边界贴边占比=25.0%｜平均目标仓位=42.0%｜平均调仓幅度=18.0%",
                }
            }
        },
    )
    item = (out.get("by_trader") or {}).get("trend") or {}
    readout = item.get("business_readout") if isinstance(item.get("business_readout"), dict) else {}
    note = str(readout.get("note") or "")
    assert "动作空间=连续目标仓位(v1)" in note
    snap = item.get("evidence_snapshot") if isinstance(item.get("evidence_snapshot"), dict) else {}
    assert bool(snap.get("action_space_found")) is True
    assert str(snap.get("action_space_family") or "") == "continuous_target_position"
    assert str(snap.get("action_space_version") or "") == "v1"
    assert str(snap.get("action_space_projection_mode") or "") == "target_position_ratio_v1"
    assert "动作空间=连续目标仓位(v1)" in str(snap.get("action_space_summary_line") or "")


def test_offline_eval_verify_summary_attaches_optimization_context_to_note_and_snapshot(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_team_signals import (
        _load_team_offline_eval_verify_summary,
    )

    report = tmp_path / "offline_eval_stable_opt.json"
    _write_report_for_trader(
        report,
        trader_type="stable",
        total_return=0.05,
        eq_return=0.02,
        success=True,
        max_drawdown=-0.05,
        turnover=0.22,
        sharpe_ratio=1.18,
        win_rate=0.56,
        profit_factor=1.38,
    )

    out = _load_team_offline_eval_verify_summary(
        cfg=_Cfg(report),
        per_trader_diag={
            "stable": {
                "learned_fields_summary": {
                    "dominant_optimization_lane": "algo_tune",
                    "dominant_optimization_pack_id": "stable_algo_tune_v1",
                    "dominant_compare_baseline_run_id": "rl_stable_baseline_001",
                    "dominant_optimization_summary_line": "优化类型=算法调优｜优化包=stable_algo_tune_v1｜对照基线=rl_stable_baseline_001",
                }
            }
        },
    )
    item = (out.get("by_trader") or {}).get("stable") or {}
    readout = item.get("business_readout") if isinstance(item.get("business_readout"), dict) else {}
    note = str(readout.get("note") or "")
    assert "优化类型=算法调优｜优化包=stable_algo_tune_v1｜对照基线=rl_stable_baseline_001" in note
    snap = item.get("evidence_snapshot") if isinstance(item.get("evidence_snapshot"), dict) else {}
    assert bool(snap.get("optimization_context_found")) is True
    assert str(snap.get("optimization_lane") or "") == "algo_tune"
    assert str(snap.get("optimization_pack_id") or "") == "stable_algo_tune_v1"
    assert str(snap.get("compare_baseline_run_id") or "") == "rl_stable_baseline_001"
    assert "优化类型=算法调优" in str(snap.get("optimization_summary_line") or "")


def test_offline_eval_verify_summary_emits_d1_v2_stop_note_for_finer_bucket_without_gain(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_team_signals import (
        _load_team_offline_eval_verify_summary,
    )

    report = tmp_path / "offline_eval_trend.json"
    _write_report_for_trader(
        report,
        trader_type="trend",
        total_return=0.01,
        eq_return=0.02,
        success=True,
        max_drawdown=-0.07,
        turnover=0.31,
        sharpe_ratio=0.88,
        win_rate=0.49,
        profit_factor=0.96,
    )

    out = _load_team_offline_eval_verify_summary(
        cfg=_Cfg(report),
        per_trader_diag={
            "trend": {
                "learned_fields_summary": {
                    "dominant_seat_target_bucket_count": "7",
                    "dominant_bucket_experiment_label": "trend_b7_trader_like",
                }
            }
        },
    )
    item = (out.get("by_trader") or {}).get("trend") or {}
    readout = item.get("business_readout") if isinstance(item.get("business_readout"), dict) else {}
    note = str(readout.get("note") or "")
    assert "动作桶=7档（trend_b7_trader_like）" in note
    assert "D1-V2结论=7档（trend_b7_trader_like） 当前未证明更值钱，不建议继续长期细桶，可转 D2 评估" in note
    snap = item.get("evidence_snapshot") if isinstance(item.get("evidence_snapshot"), dict) else {}
    assert bool(snap.get("d1_v2_gate_found")) is True
    assert str(snap.get("d1_v2_gate_decision") or "") == "finer_bucket_stop_and_consider_d2"
    assert "不建议继续长期细桶，可转 D2 评估" in str(snap.get("d1_v2_gate_summary_line") or "")


def test_offline_eval_verify_summary_emits_pass_decision_for_explorer(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_team_signals import (
        _load_team_offline_eval_verify_summary,
    )

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "promotion_evidence_last.json").write_text(
        json.dumps(
            {
                "generated_at": "2026-03-10T11:00:00Z",
                "inputs": {
                    "offline_eval_window_end": "2026-03-07",
                    "preferred_horizon": 60,
                    "weekly_evidence_sources": {
                        "real_weekly_unique_window_ends": 5,
                        "unique_window_ends_total": 6,
                    },
                    "profitability_gate": {"min_weeks": 4, "horizons": [20, 60], "epsilon_ret": 0.0},
                },
                "recommendation": {
                    "decision": "propose_pause_and_investigate",
                    "reason": "profitability_gate_failed",
                    "profitability_gate_status": "fail",
                    "execution_sanity_status": "insufficient_data",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    report = tmp_path / "offline_eval.json"
    _write_report(
        report,
        total_return=0.07,
        eq_return=0.02,
        success=True,
        max_drawdown=-0.08,
        turnover=0.35,
        sharpe_ratio=1.25,
        win_rate=0.60,
        profit_factor=1.70,
        held_add_compare_preview=[
            {
                "symbol": "000004.SZ",
                "baseline_action": "hold",
                "experiment_action": "buy",
                "baseline_target_position": 0.00,
                "experiment_target_position": 0.05,
                "delta_target_position": 0.05,
            }
        ],
    )

    out = _load_team_offline_eval_verify_summary(cfg=_Cfg(report), per_trader_diag={"explorer": {}})
    item = (out.get("by_trader") or {}).get("explorer") or {}
    assert item.get("decision") == "pass"
    assert ((item.get("business_readout") or {}).get("headline") or "") == "探索席位 在 60 交易日窗口内暂时跑赢 equal_weight，可继续推进 held_add 准入评估"
    snap = item.get("evidence_snapshot") if isinstance(item.get("evidence_snapshot"), dict) else {}
    assert snap.get("preferred_horizon") == 60
    assert snap.get("window_end") == "2026-03-07"
    assert abs(float(snap.get("delta_vs_equal_weight") or 0.0) - 0.05) < 1e-12
    assert abs(float(snap.get("max_drawdown") or 0.0) - (-0.08)) < 1e-12
    assert abs(float(snap.get("turnover") or 0.0) - 0.35) < 1e-12
    assert abs(float(snap.get("sharpe_ratio") or 0.0) - 1.25) < 1e-12
    assert abs(float(snap.get("win_rate") or 0.0) - 0.60) < 1e-12
    assert abs(float(snap.get("profit_factor") or 0.0) - 1.70) < 1e-12
    note = str((item.get("business_readout") or {}).get("note") or "")
    assert "sharpe=1.25" in note
    assert "win_rate=60.0%" in note
    assert "profit_factor=1.70" in note
    assert "实验对照=000004.SZ：基线继续观察/0.0%，实验保守加仓/5.0%，差值=+5.0%" in note
    assert snap.get("c2_eval_scope") == "held_add_gate"
    note = str((item.get("business_readout") or {}).get("note") or "")
    assert "C2结论=当前可继续观察，不建议立即补 held_add" in note
    assert "C2样本(项目级)=5/3" in note


def test_offline_eval_verify_summary_emits_c2_defer_for_explorer_when_compare_incomplete(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_team_signals import (
        _load_team_offline_eval_verify_summary,
    )

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "promotion_evidence_last.json").write_text(
        json.dumps(
            {
                "generated_at": "2026-03-10T11:00:00Z",
                "inputs": {
                    "offline_eval_window_end": "2026-03-07",
                    "preferred_horizon": 60,
                    "weekly_evidence_sources": {
                        "real_weekly_unique_window_ends": 5,
                        "unique_window_ends_total": 6,
                    },
                    "profitability_gate": {"min_weeks": 4, "horizons": [20, 60], "epsilon_ret": 0.0},
                },
                "recommendation": {
                    "decision": "no_action",
                    "reason": "monitor_only",
                    "profitability_gate_status": "pass",
                    "execution_sanity_status": "pass",
                },
                "explorer_held_add_gate": {
                    "scope": "explorer_held_add_c2",
                    "sample_gate_status": "project_level_ready",
                    "risk_gate_status": "baseline_compare_incomplete",
                    "business_compare_status": "compare_metrics_missing",
                    "experiment_metrics_status": "incomplete",
                    "gate_decision": "defer",
                    "gate_headline": "探索席位 当前可继续观察，不建议立即补 held_add",
                    "gate_claim_boundary": "当前 held_add 实验对照指标还不完整，不能宣称已可进入最小实验",
                    "gate_next_focus": "先补齐 held_add 实验的收益/回撤/换手对照，再决定是否进入最小实验",
                    "gate_reason": "risk_compare_incomplete",
                    "observed_project_real_weekly_windows": 5,
                    "required_windows": 3,
                    "compare_summary": "实验收益=9.0% | 当前收益=8.0% | 回撤多1.0% | 换手多4.0%",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    report = tmp_path / "offline_eval.json"
    _write_report(report, total_return=0.07, eq_return=0.02, success=True, max_drawdown=-0.08, turnover=0.35)

    out = _load_team_offline_eval_verify_summary(cfg=_Cfg(report), per_trader_diag={"explorer": {}})
    item = (out.get("by_trader") or {}).get("explorer") or {}
    snap = item.get("evidence_snapshot") if isinstance(item.get("evidence_snapshot"), dict) else {}
    assert snap.get("preferred_horizon") == 60
    assert snap.get("window_end") == "2026-03-07"
    assert abs(float(snap.get("delta_vs_equal_weight") or 0.0) - 0.05) < 1e-12
    assert "C2结论=当前可继续观察，不建议立即补 held_add" in str((item.get("business_readout") or {}).get("note") or "")


def test_offline_eval_verify_summary_emits_defer_decision_for_explorer_when_underperforming(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_team_signals import (
        _load_team_offline_eval_verify_summary,
    )

    report = tmp_path / "offline_eval.json"
    _write_report(report, total_return=0.01, eq_return=0.03, success=True, max_drawdown=-0.05, turnover=0.12)

    out = _load_team_offline_eval_verify_summary(cfg=_Cfg(report), per_trader_diag={"explorer": {}})
    item = (out.get("by_trader") or {}).get("explorer") or {}
    assert item.get("decision") == "defer"
    assert ((item.get("business_readout") or {}).get("headline") or "") == "探索席位 在 60 交易日窗口内仍未跑赢 equal_weight，当前不建议立即补 held_add"
    snap = item.get("evidence_snapshot") if isinstance(item.get("evidence_snapshot"), dict) else {}
    assert snap.get("preferred_horizon") == 60
    assert snap.get("window_end") == "2026-03-07"
    assert abs(float(snap.get("delta_vs_equal_weight") or 0.0) - (-0.02)) < 1e-12
    assert snap.get("c2_eval_scope") == "held_add_gate"


def test_offline_eval_verify_summary_emits_fail_decision_for_explorer_when_empty_universe(tmp_path: Path) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_team_signals import (
        _load_team_offline_eval_verify_summary,
    )

    report = tmp_path / "offline_eval.json"
    _write_report(report, total_return=None, eq_return=0.02, success=False, reason="empty_universe", max_drawdown=None, turnover=None)

    out = _load_team_offline_eval_verify_summary(cfg=_Cfg(report), per_trader_diag={"explorer": {}})
    item = (out.get("by_trader") or {}).get("explorer") or {}
    assert item.get("decision") == "fail"
    readout = item.get("business_readout") if isinstance(item.get("business_readout"), dict) else {}
    assert readout.get("headline") == "探索席位 当前先卡在本地数据覆盖，当前不建议补 held_add"
    assert "empty_universe" in str(readout.get("claim_boundary") or "")
    snap = item.get("evidence_snapshot") if isinstance(item.get("evidence_snapshot"), dict) else {}
    assert snap.get("c2_eval_scope") == "held_add_gate"


def test_offline_eval_verify_summary_emits_c2_pass_for_explorer_when_risk_compare_ready(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_team_signals import (
        _load_team_offline_eval_verify_summary,
    )

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "promotion_evidence_last.json").write_text(
        json.dumps(
            {
                "generated_at": "2026-03-10T11:00:00Z",
                "inputs": {
                    "offline_eval_window_end": "2026-03-07",
                    "preferred_horizon": 60,
                    "weekly_evidence_sources": {
                        "real_weekly_unique_window_ends": 5,
                        "unique_window_ends_total": 6,
                    },
                    "profitability_gate": {"min_weeks": 4, "horizons": [20, 60], "epsilon_ret": 0.0},
                },
                "recommendation": {
                    "decision": "no_action",
                    "reason": "monitor_only",
                    "profitability_gate_status": "pass",
                    "execution_sanity_status": "pass",
                },
                "explorer_held_add_gate": {
                    "scope": "explorer_held_add_c2",
                    "sample_gate_status": "project_level_ready",
                    "risk_gate_status": "risk_within_limits",
                    "business_compare_status": "better_or_equal",
                    "gate_decision": "pass",
                    "gate_headline": "探索席位 可进入最小 held_add 实验",
                    "gate_claim_boundary": "当前仅表示可进入最小实验，不表示已证明长期更赚钱",
                    "gate_next_focus": "补 held_add 最小实现与对应 evidence 测试",
                    "gate_reason": "ready_for_minimal_experiment",
                    "observed_project_real_weekly_windows": 5,
                    "required_windows": 3,
                    "compare_summary": "实验收益=9.0% | 当前收益=8.0% | 回撤多1.0% | 换手多4.0%",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    report = tmp_path / "offline_eval.json"
    _write_report(report, total_return=0.07, eq_return=0.02, success=True, max_drawdown=-0.08, turnover=0.35)

    out = _load_team_offline_eval_verify_summary(cfg=_Cfg(report), per_trader_diag={"explorer": {}})
    item = (out.get("by_trader") or {}).get("explorer") or {}
    snap = item.get("evidence_snapshot") if isinstance(item.get("evidence_snapshot"), dict) else {}
    note = str((item.get("business_readout") or {}).get("note") or "")
    assert "C2对照=实验收益=9.0% | 当前收益=8.0% | 回撤多1.0% | 换手多4.0%" in note
    assert "C2结论=可进入最小 held_add 实验" in note




def test_offline_eval_verify_summary_prefers_formal_c2_gate_headline_over_local_recompute(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_team_signals import (
        _load_team_offline_eval_verify_summary,
    )

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "promotion_evidence_last.json").write_text(
        json.dumps(
            {
                "generated_at": "2026-03-10T11:00:00Z",
                "inputs": {
                    "offline_eval_window_end": "2026-03-07",
                    "preferred_horizon": 60,
                    "weekly_evidence_sources": {
                        "real_weekly_unique_window_ends": 5,
                        "unique_window_ends_total": 6,
                    },
                    "profitability_gate": {"min_weeks": 4, "horizons": [20, 60], "epsilon_ret": 0.0},
                },
                "recommendation": {
                    "decision": "no_action",
                    "reason": "monitor_only",
                    "profitability_gate_status": "pass",
                    "execution_sanity_status": "pass",
                },
                "explorer_held_add_gate": {
                    "scope": "explorer_held_add_c2",
                    "sample_gate_status": "project_level_ready",
                    "risk_gate_status": "baseline_compare_incomplete",
                    "business_compare_status": "compare_metrics_missing",
                    "gate_decision": "defer",
                    "gate_headline": "探索席位 正式 gate 结论优先",
                    "gate_claim_boundary": "正式 gate claim",
                    "gate_next_focus": "正式 gate next",
                    "gate_reason": "from_formal_gate",
                    "compare_summary": "实验对照未齐：缺收益/回撤/换手完整对照",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    report = tmp_path / "offline_eval.json"
    _write_report(report, total_return=0.07, eq_return=0.02, success=True, max_drawdown=-0.08, turnover=0.35)

    out = _load_team_offline_eval_verify_summary(cfg=_Cfg(report), per_trader_diag={"explorer": {}})
    item = (out.get("by_trader") or {}).get("explorer") or {}
    note = str((item.get("business_readout") or {}).get("note") or "")
    assert "C2结论=正式 gate 结论优先" in note


def test_offline_eval_verify_summary_emits_trend_formal_c2_note_when_gate_present(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_team_signals import (
        _load_team_offline_eval_verify_summary,
    )

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "promotion_evidence_last.json").write_text(
        json.dumps(
            {
                "generated_at": "2026-03-10T11:00:00Z",
                "inputs": {
                    "offline_eval_window_end": "2026-03-07",
                    "preferred_horizon": 60,
                    "weekly_evidence_sources": {
                        "real_weekly_unique_window_ends": 5,
                        "unique_window_ends_total": 6,
                    },
                    "profitability_gate": {"min_weeks": 4, "horizons": [20, 60], "epsilon_ret": 0.0},
                },
                "recommendation": {
                    "decision": "no_action",
                    "reason": "monitor_only",
                    "profitability_gate_status": "pass",
                    "execution_sanity_status": "pass",
                },
                "trend_held_add_gate": {
                    "scope": "trend_held_add_c2",
                    "sample_gate_status": "project_level_ready",
                    "risk_gate_status": "risk_within_limits",
                    "business_compare_status": "better_or_equal",
                    "gate_decision": "pass",
                    "gate_headline": "趋势席位 可进入最小 held_add 实验",
                    "gate_claim_boundary": "当前仅表示可进入最小实验，不表示已证明长期更赚钱",
                    "gate_next_focus": "补 held_add 最小实现与对应 evidence 测试",
                    "gate_reason": "ready_for_minimal_experiment",
                    "compare_summary": "实验收益=9.0% | 当前收益=8.0% | 回撤多1.0% | 换手多4.0%",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    report = tmp_path / "offline_eval_trend.json"
    _write_report_for_trader(
        report,
        trader_type="trend",
        total_return=0.08,
        eq_return=0.02,
        success=True,
        max_drawdown=-0.08,
        turnover=0.35,
        sharpe_ratio=1.15,
        win_rate=0.57,
        profit_factor=1.42,
    )

    out = _load_team_offline_eval_verify_summary(cfg=_Cfg(report), per_trader_diag={"trend": {}})
    item = (out.get("by_trader") or {}).get("trend") or {}
    note = str((item.get("business_readout") or {}).get("note") or "")
    assert "C2对照=实验收益=9.0% | 当前收益=8.0% | 回撤多1.0% | 换手多4.0%" in note
    assert "C2结论=可进入最小 held_add 实验" in note
    snap = item.get("evidence_snapshot") if isinstance(item.get("evidence_snapshot"), dict) else {}
    assert snap.get("c2_eval_scope") == "held_add_gate"



def test_offline_eval_verify_summary_emits_project_compare_note_for_opportunistic_when_not_ready(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_team_signals import (
        _load_team_offline_eval_verify_summary,
    )

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "promotion_evidence_last.json").write_text(
        json.dumps(
            {
                "generated_at": "2026-03-10T11:00:00Z",
                "inputs": {
                    "offline_eval_window_end": "2026-03-07",
                    "preferred_horizon": 60,
                    "weekly_evidence_sources": {
                        "real_weekly_unique_window_ends": 5,
                        "unique_window_ends_total": 6,
                    },
                    "profitability_gate": {"min_weeks": 4, "horizons": [20, 60], "epsilon_ret": 0.0},
                },
                "recommendation": {
                    "decision": "no_action",
                    "reason": "monitor_only",
                    "profitability_gate_status": "pass",
                    "execution_sanity_status": "pass",
                },
                "opportunistic_held_add_gate": {
                    "scope": "opportunistic_held_add_c2",
                    "sample_gate_status": "project_level_ready",
                    "risk_gate_status": "risk_within_limits",
                    "business_compare_status": "better_or_equal",
                    "project_compare_status": "insufficient_compare_windows",
                    "project_compare_ready_windows": 1,
                    "project_compare_positive_delta_windows": 1,
                    "project_compare_required_windows": 3,
                    "project_compare_required_positive_windows": 2,
                    "project_compare_summary": "多窗口对照仍不足：完整窗口 1/3",
                    "gate_decision": "defer",
                    "gate_headline": "机会席位 当前可继续观察，不建议立即补 held_add",
                    "gate_claim_boundary": "当前机会席位的多窗口 held_add 对照仍不够稳，不能宣称已可进入最小实验",
                    "gate_next_focus": "继续累计至少 3 个完整 compare 窗口，并确保至少 2 个窗口跑赢 equal_weight",
                    "gate_reason": "project_compare_not_ready",
                    "compare_summary": "实验收益=9.0% | 当前收益=8.0% | 回撤多1.0% | 换手多4.0%",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    report = tmp_path / "offline_eval_opportunistic.json"
    _write_report_for_trader(
        report,
        trader_type="opportunistic",
        total_return=0.08,
        eq_return=0.02,
        success=True,
        max_drawdown=-0.08,
        turnover=0.35,
        sharpe_ratio=1.11,
        win_rate=0.56,
        profit_factor=1.36,
    )

    out = _load_team_offline_eval_verify_summary(cfg=_Cfg(report), per_trader_diag={"opportunistic": {}})
    item = (out.get("by_trader") or {}).get("opportunistic") or {}
    note = str((item.get("business_readout") or {}).get("note") or "")
    assert "C2结论=当前可继续观察，不建议立即补 held_add" in note
    assert "C2对照=实验收益=9.0% | 当前收益=8.0% | 回撤多1.0% | 换手多4.0%" in note
    assert "C2多窗=多窗口对照仍不足：完整窗口 1/3" in note


def test_offline_eval_verify_summary_emits_c2_pass_note_for_opportunistic_when_gate_present(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_team_signals import (
        _load_team_offline_eval_verify_summary,
    )

    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "promotion_evidence_last.json").write_text(
        json.dumps(
            {
                "generated_at": "2026-03-10T11:00:00Z",
                "inputs": {
                    "offline_eval_window_end": "2026-03-07",
                    "preferred_horizon": 60,
                    "weekly_evidence_sources": {
                        "real_weekly_unique_window_ends": 5,
                        "unique_window_ends_total": 6,
                    },
                    "profitability_gate": {"min_weeks": 4, "horizons": [20, 60], "epsilon_ret": 0.0},
                },
                "recommendation": {
                    "decision": "no_action",
                    "reason": "monitor_only",
                    "profitability_gate_status": "pass",
                    "execution_sanity_status": "pass",
                },
                "opportunistic_held_add_gate": {
                    "scope": "opportunistic_held_add_c2",
                    "sample_gate_status": "project_level_ready",
                    "risk_gate_status": "risk_within_limits",
                    "business_compare_status": "better_or_equal",
                    "gate_decision": "pass",
                    "gate_headline": "机会席位 可进入最小 held_add 实验",
                    "gate_claim_boundary": "当前仅表示可进入最小实验，不表示已证明长期更赚钱",
                    "gate_next_focus": "补 held_add 最小实现与对应 evidence 测试",
                    "gate_reason": "ready_for_minimal_experiment",
                    "compare_summary": "实验收益=9.0% | 当前收益=8.0% | 回撤多1.0% | 换手多4.0%",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    report = tmp_path / "offline_eval_opportunistic.json"
    _write_report_for_trader(
        report,
        trader_type="opportunistic",
        total_return=0.08,
        eq_return=0.02,
        success=True,
        max_drawdown=-0.08,
        turnover=0.35,
        sharpe_ratio=1.11,
        win_rate=0.56,
        profit_factor=1.36,
    )

    out = _load_team_offline_eval_verify_summary(cfg=_Cfg(report), per_trader_diag={"opportunistic": {}})
    item = (out.get("by_trader") or {}).get("opportunistic") or {}
    note = str((item.get("business_readout") or {}).get("note") or "")
    assert "C2对照=实验收益=9.0% | 当前收益=8.0% | 回撤多1.0% | 换手多4.0%" in note
    assert "C2结论=可进入最小 held_add 实验" in note
    snap = item.get("evidence_snapshot") if isinstance(item.get("evidence_snapshot"), dict) else {}
    assert snap.get("c2_eval_scope") == "held_add_gate"

def test_offline_eval_verify_summary_downgrades_pass_when_window_end_missing(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_team_signals import (
        _load_team_offline_eval_verify_summary,
    )

    monkeypatch.chdir(tmp_path)
    report = tmp_path / "offline_eval.json"
    payload = {
        "generated_at": "2026-03-10T10:00:00Z",
        "window_end": "",
        "results": {
            "explorer__60": {
                "window_end": "",
                "plan_coverage_ratio": 1.0,
                "candidate": {
                    "metrics": {
                        "success": True,
                        "total_return": 0.07,
                        "reason": "",
                    },
                    "execution_diagnostics": {"cost": {"turnover": 0.35}},
                },
                "baselines": {
                    "equal_weight": {
                        "metrics": {
                            "success": True,
                            "total_return": 0.02,
                        }
                    }
                },
            }
        },
    }
    report.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    out = _load_team_offline_eval_verify_summary(cfg=_Cfg(report), per_trader_diag={"explorer": {}})
    item = (out.get("by_trader") or {}).get("explorer") or {}
    assert item.get("decision") == "defer"
    readout = item.get("business_readout") if isinstance(item.get("business_readout"), dict) else {}
    assert readout.get("headline") == "探索席位 当前证据窗口信息还不完整，先继续观察"
    assert readout.get("claim_boundary") == "当前缺少完整 window_end 或收益差摘要，不能宣称已通过赚钱验收"
    assert readout.get("next_focus") == "先补齐 window_end 与 delta_vs_equal_weight，再决定是否继续推进"
    assert "通过降级=关键证据缺失" in str(readout.get("note") or "")
