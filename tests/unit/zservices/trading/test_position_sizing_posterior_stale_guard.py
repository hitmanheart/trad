"""
文件路径：tests/unit/zservices/trading/test_position_sizing_posterior_stale_guard.py
文件名：test_position_sizing_posterior_stale_guard.py
文件职责：
- Phase 1.5：回归保护：当 posterior/calibration 证据对 as_of_date 过期时，bayes_kelly 必须显式降级，
  不得继续影响当日目标仓位（避免用旧证据害你亏钱）。
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

JsonDict = dict[str, object]


def test_position_sizing_posterior_rejects_retired_global_history() -> None:
    from zservices.trading.position_sizing_posterior_service import (
        PositionSizingPosteriorInputs,
        generate_position_sizing_posterior_report,
    )

    with pytest.raises(ValueError, match="legacy_global_offline_eval_history_retired"):
        generate_position_sizing_posterior_report(
            inputs=PositionSizingPosteriorInputs(
                offline_eval_history_dir="runtime_data/trading_plan_offline_eval_history"
            ),
            write=False,
        )


def test_position_sizing_posterior_rejects_retired_global_write() -> None:
    from zservices.trading.position_sizing_posterior_service import (
        PositionSizingPosteriorInputs,
        generate_position_sizing_posterior_report,
    )

    with pytest.raises(ValueError, match="legacy_global_position_sizing_posterior_write_retired"):
        generate_position_sizing_posterior_report(
            inputs=PositionSizingPosteriorInputs(offline_eval_history_dir="isolated"),
            write=True,
        )


def _dict_or_empty(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _require_json_dict(value: object) -> JsonDict:
    assert isinstance(value, dict)
    return {str(key): item for key, item in value.items()}


def _require_json_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def _require_float(value: object) -> float:
    assert isinstance(value, (int, float))
    return float(value)


def _require_int(value: object) -> int:
    assert isinstance(value, int)
    return value


def _recent_window_days(count: int) -> list[str]:
    end = datetime.now(tz=timezone.utc).date() - timedelta(days=7)
    start = end - timedelta(days=max(0, int(count) - 1))
    return [(start + timedelta(days=idx)).isoformat() for idx in range(int(count))]


class _Cfg:
    max_position_size = 0.4
    target_gross_exposure = 1.0
    position_sizing_candidate_behavior_allowed_override = True


def _vol_evidence() -> JsonDict:
    return {
        "status": "success",
        "lookback_days": 60,
        "annualized_volatility_by_symbol": {"AAA.SZ": 0.3},
    }


def test_bayes_kelly_degrades_when_posterior_stale_vs_as_of_date() -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    # as_of_date is "today" in this test; posterior is far in the past -> should stale.
    as_of = "2026-03-03"

    calibration = {
        "inputs": {
            "bucket_edges": [0.0, 1.0],
            "window_end_latest": "2026-03-02",
            "max_age_days": 21,
        },
        "results": {
            "default": {
                "20": {
                    "buckets": [
                        {
                            "bucket_id": "[0.00,1.00]",
                            "n_samples": 999,
                            "expected_net_return_mean": 0.05,
                            "expected_net_return_p10": -0.05,
                            "expected_net_return_p90": 0.20,
                            "uncertainty_se": 0.01,
                            "uncertainty_std": 0.10,
                        }
                    ]
                }
            }
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    posterior = {
        "inputs": {"max_age_days": 21},
        "governed": {
            "window_end_latest": "2026-01-01",  # stale vs as_of
            "posteriors": {
                "trend": {"20": {"edge": {"lcb": 0.03}}},
            },
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    signals = {
        "AAA.SZ": {
            "symbol": "AAA.SZ",
            "target_position": 0.3,
            "confidence": 0.9,
            "strength_explanation_owner": "effective_scores_rank_based_strength_supplier",
            "strength_explanation_owner_status": "replacement_strength_supplier_fields_retained",
            "strength_explanation_source": "effective_scores_rank_based",
            "effective_scores_strength_consumer_source": "effective_scores_rank_based_strength_fields_only",
            "effective_scores_strength_consumer_status": "rank_based_strength_fields_applied",
            "trader_weights": {"trend": 1.0},
        }
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date=as_of,
        cfg=_Cfg(),
        signals=signals,
        vol_evidence=_vol_evidence(),
        mode_requested="bayes_kelly",
        apply_mode_requested="enforce",
        calibration_evidence=calibration,
        posterior_evidence=posterior,
    )

    assert str(diag.get("status")) == "degraded"
    assert str(diag.get("mode_effective")) == "kelly_cap_only"
    assert "stale_posterior_by_as_of_date" in str(diag.get("reason") or "")

    per_symbol = _dict_or_empty(diag.get("per_symbol"))
    ps = _dict_or_empty(per_symbol.get("AAA.SZ"))
    assert ps.get("posterior_shrink") is None

    # Still deterministic cap behavior (kelly_cap_only path): should not amplify.
    signal = _require_json_dict(out["AAA.SZ"])
    assert _require_float(signal["target_position"]) <= 0.3 + 1e-12


def test_bayes_kelly_bucket_p10_can_shrink_without_claiming_low_posterior() -> None:
    """
    人话：当"分桶里最差的 10% 情况（p10）"显示可能亏钱时，应允许 bayes_kelly 少买一点，
    且 diagnostics 里要明确写"是分桶导致的收缩"，不能误写成"posterior 低"。
    """
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    as_of = "2026-03-02"

    calibration = {
        "inputs": {
            "bucket_edges": [0.0, 1.0],
            "window_end_latest": "2026-03-02",
            "max_age_days": 21,
        },
        "results": {
            "default": {
                "60": {
                    "buckets": [
                        {
                            "bucket_id": "[0.00,1.00]",
                            "n_samples": 999,
                            "expected_net_return_mean": 0.05,
                            "expected_net_return_p10": -0.05,
                            "expected_net_return_p90": 0.20,
                            "uncertainty_se": 0.01,
                            "uncertainty_std": 0.10,
                        }
                    ]
                }
            }
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    posterior = {
        "inputs": {"max_age_days": 21},
        "governed": {
            "window_end_latest": "2026-03-02",
            "posteriors": {
                "trend": {"60": {"edge": {"lcb": 0.03}}},
            },
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    signals = {
        "AAA.SZ": {
            "symbol": "AAA.SZ",
            "target_position": 0.3,
            "confidence": 0.9,
            "strength_explanation_owner": "effective_scores_rank_based_strength_supplier",
            "strength_explanation_owner_status": "replacement_strength_supplier_fields_retained",
            "strength_explanation_source": "effective_scores_rank_based",
            "effective_scores_strength_consumer_source": "effective_scores_rank_based_strength_fields_only",
            "effective_scores_strength_consumer_status": "rank_based_strength_fields_applied",
            "trader_weights": {"trend": 1.0},
        }
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date=as_of,
        cfg=_Cfg(),
        signals=signals,
        vol_evidence=_vol_evidence(),
        mode_requested="bayes_kelly",
        apply_mode_requested="enforce",
        calibration_evidence=calibration,
        posterior_evidence=posterior,
    )

    assert str(diag.get("status")) == "success"
    assert str(diag.get("mode_effective")) == "bayes_kelly"

    per_symbol = _dict_or_empty(diag.get("per_symbol"))
    ps = _dict_or_empty(per_symbol.get("AAA.SZ"))
    assert abs(_require_float(ps.get("posterior_shrink") or 0) - 1.0) < 1e-9
    assert abs(_require_float(ps.get("bucket_shrink") or 0) - 0.70) < 1e-9
    contract = _require_json_dict(ps["strength_explanation_contract"])
    bayes_edge = _require_json_dict(ps["bayes_edge"])
    reasons = _require_json_list(ps.get("reasons"))
    assert contract["consumer"] == "position_sizing_confidence_fallback"
    assert contract["status"] == "owner_source_contract_read_ready"
    assert bayes_edge["score_source"] == "confidence"
    assert bayes_edge["score_source_strength_contract_status"] == "owner_source_contract_read_ready"
    assert "shrink_by_low_bucket_p10" in reasons
    assert "shrink_by_low_posterior" not in reasons

    # bucket_shrink=0.70 should apply to base target.
    signal = _require_json_dict(out["AAA.SZ"])
    assert abs(_require_float(signal["target_position"]) - 0.21) < 1e-9


def test_bayes_kelly_strong_positive_posterior_stays_diagnostic_only_for_boost() -> None:
    """
    人话：当后验证据非常强时，正式层仍只允许把"想加仓"留在 diagnostics，
    不再直接把 raw baseline 往上放大。
    """
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_position_sizing import (
        _apply_position_sizing_to_signals,
    )

    as_of = "2026-03-02"

    calibration = {
        "inputs": {
            "bucket_edges": [0.0, 1.0],
            "window_end_latest": "2026-03-02",
            "max_age_days": 21,
        },
        "results": {
            "default": {
                "60": {
                    "buckets": [
                        {
                            "bucket_id": "[0.00,1.00]",
                            "n_samples": 999,
                            "expected_net_return_mean": 0.05,
                            # p10>0 => bucket 不触发 shrink
                            "expected_net_return_p10": 0.03,
                            "expected_net_return_p90": 0.20,
                            "uncertainty_se": 0.01,
                            "uncertainty_std": 0.10,
                        }
                    ]
                }
            }
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    posterior = {
        "inputs": {"max_age_days": 21},
        "governed": {
            "window_end_latest": "2026-03-02",
            "posteriors": {
                # lcb >= 2*target_edge(0.02) => should boost
                "trend": {"60": {"edge": {"lcb": 0.06}}},
            },
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    signals = {
        "AAA.SZ": {
            "symbol": "AAA.SZ",
            "target_position": 0.10,
            "policy_entry_score": 0.9,
            "confidence": 0.9,
            "trader_weights": {"trend": 1.0},
        }
    }

    out, diag = _apply_position_sizing_to_signals(
        as_of_date=as_of,
        cfg=_Cfg(),
        signals=signals,
        vol_evidence=_vol_evidence(),
        mode_requested="bayes_kelly",
        apply_mode_requested="enforce",
        calibration_evidence=calibration,
        posterior_evidence=posterior,
    )

    assert str(diag.get("status")) == "success"
    assert str(diag.get("mode_effective")) == "bayes_kelly"
    per_symbol = _dict_or_empty(diag.get("per_symbol"))
    ps = _dict_or_empty(per_symbol.get("AAA.SZ"))
    reasons = _require_json_list(ps.get("reasons"))
    assert abs(_require_float(ps.get("posterior_scale") or 0) - 1.05) < 1e-9
    assert abs(_require_float(ps.get("posterior_shrink") or 0) - 1.0) < 1e-9
    assert "boost_by_high_posterior_candidate_retired" in reasons

    # 正式层不再上调 baseline target。
    signal = _require_json_dict(out["AAA.SZ"])
    assert abs(_require_float(signal["target_position"]) - 0.10) < 1e-9


def test_bayes_kelly_sizing_overlay_caps_overheated_boost(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    人话：sizing overlay 不能变成新交易员；当 Bayes/Kelly 想小幅加仓但个股短期过热时，
    它只能把仓位缩回基线，并在 diagnostics 里解释原因。
    """
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_position_sizing as m,
    )

    daily_dir = tmp_path / "stock_daily" / "daily"
    breadth_dir = tmp_path / "market_breadth_daily_history"
    daily_dir.mkdir(parents=True)
    breadth_dir.mkdir(parents=True)
    monkeypatch.setattr(m, "STOCK_DAILY_DIR", daily_dir)
    monkeypatch.setattr(m, "MARKET_BREADTH_HISTORY_DIR", breadth_dir)

    start = 10.0
    for i in range(21):
        day = f"202602{10 + i:02d}" if i < 19 else f"202603{(i - 18):02d}"
        close = start * (1.02 ** i)
        (daily_dir / f"{day.replace('-', '')}_stock_daily.csv").write_text(
            "trade_date,symbol,open,high,low,close,pct_chg,volume,amount\n"
            f"{day[:4]}-{day[4:6]}-{day[6:]},AAA.SZ,{close:.4f},{close:.4f},{close * 0.99:.4f},{close:.4f},2.0,1000,100000\n",
            encoding="utf-8",
        )
    (breadth_dir / "2026-03-02_test_market_breadth_daily.json").write_text(
        json.dumps({"status": "ready", "as_of_date": "2026-03-02", "breadth": 0.65, "no_behavior_change": True}),
        encoding="utf-8",
    )

    calibration = {
        "inputs": {"bucket_edges": [0.0, 1.0], "window_end_latest": "2026-03-02", "max_age_days": 21},
        "results": {
            "default": {
                "60": {
                    "buckets": [
                        {
                            "bucket_id": "[0.00,1.00]",
                            "n_samples": 999,
                            "expected_net_return_mean": 0.05,
                            "expected_net_return_p10": 0.03,
                            "expected_net_return_p90": 0.20,
                        }
                    ]
                }
            }
        },
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }
    posterior = {
        "inputs": {"max_age_days": 21},
        "governed": {"window_end_latest": "2026-03-02", "posteriors": {"trend": {"60": {"edge": {"lcb": 0.06}}}}},
        "diagnostics": {"status": "success", "reason": "ok", "ready_for_governed_enforce": True},
    }

    out, diag = m._apply_position_sizing_to_signals(
        as_of_date="2026-03-02",
        cfg=_Cfg(),
        signals={
            "AAA.SZ": {
                "symbol": "AAA.SZ",
                "target_position": 0.10,
                "policy_entry_score": 0.92,
                "confidence": 0.92,
                "trader_weights": {"trend": 1.0},
            }
        },
        vol_evidence=_vol_evidence(),
        mode_requested="bayes_kelly_sizing_overlay_v0",
        apply_mode_requested="enforce",
        calibration_evidence=calibration,
        posterior_evidence=posterior,
    )

    assert str(diag.get("mode_effective")) == "bayes_kelly_sizing_overlay_v0"
    signal = _require_json_dict(out["AAA.SZ"])
    assert abs(_require_float(signal["target_position"]) - 0.10) < 1e-9
    per_symbol = _dict_or_empty(diag.get("per_symbol"))
    ps = _dict_or_empty(per_symbol.get("AAA.SZ"))
    overlay = _dict_or_empty(ps.get("sizing_overlay_v0"))
    price_flags = _require_json_list(overlay.get("price_flags"))
    assert overlay.get("decision") == "watch_only"
    assert overlay.get("not_trader_action_source") is True
    assert "short_term_overheat" in price_flags


def test_position_sizing_posterior_adds_readonly_trader_regime_and_rebalance_evidence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    人话：posterior 扩展只能多给 AI/人看"该信谁、哪个市场状态下更可信、换仓证据够不够"，
    不能另起第二套仓位主链，也不能直接触发换仓。
    """
    from zservices.trading.position_sizing_posterior_service import (
        PositionSizingPosteriorInputs,
        generate_position_sizing_posterior_report,
    )

    monkeypatch.chdir(tmp_path)
    hist = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    hist.mkdir(parents=True, exist_ok=True)

    def _write_window(day: str, edge: float) -> None:
        cand_ret = 0.10 + float(edge)
        eq_ret = 0.10
        payload = {
            "generated_at": f"{day}T01:00:00+00:00",
            "window_end": day,
                "inputs": {
                    "evidence_mode": "real_weekly",
                    "artifact_identity": "formal_official_historical",
                    "trader_evidence_window_end": {
                    "stable": {
                        "diagnostics": {
                            "market_env": {
                                "environment": "trend_up",
                            }
                        }
                    }
                },
            },
            "results": {
                "stable__20": {
                    "trader_type": "stable",
                    "horizon": 20,
                    "candidate": {"metrics": {"success": True, "total_return": cand_ret}},
                    "baselines": {
                        "equal_weight": {"metrics": {"success": True, "total_return": eq_ret}}
                    },
                }
            },
        }
        (hist / f"{day}_demo_trading_plan_offline_eval.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    recent_days = _recent_window_days(2)
    _write_window(recent_days[0], 0.04)
    _write_window(recent_days[1], 0.03)

    out = generate_position_sizing_posterior_report(
        inputs=PositionSizingPosteriorInputs(
            offline_eval_history_dir=hist.as_posix(),
            max_windows=8,
            retention_days=365,
            horizons_days=[20],
            trader_types=["stable"],
            min_windows_per_trader=2,
            max_age_days=60,
        ),
        write=False,
    )

    governed = _require_json_dict(out["governed"])
    diagnostics = _require_json_dict(out["diagnostics"])
    trader_credibility_summary = _require_json_dict(governed["trader_credibility_summary"])
    by_trader = _require_json_dict(trader_credibility_summary["by_trader"])
    stable_credibility = _require_json_dict(by_trader["stable"])
    regime_conditional_credibility = _require_json_dict(governed["regime_conditional_credibility"])
    by_regime = _require_json_dict(regime_conditional_credibility["by_regime"])
    rebalance_evidence_thresholds = _require_json_dict(governed["rebalance_evidence_thresholds"])
    assert trader_credibility_summary["status"] == "ready"
    assert stable_credibility["ready_horizons"] == 1
    assert regime_conditional_credibility["status"] == "ready"
    assert "trend_up" in by_regime
    assert diagnostics["windows_used"] == 2
    assert diagnostics["traders_ready_count"] == 1
    assert diagnostics["min_windows_per_trader"] == 2
    assert (
        rebalance_evidence_thresholds["policy"]
        == "只读诊断，不直接触发换仓、不替代 reentry/seat_budget/promotion_evidence"
    )


def test_position_sizing_posterior_ignores_research_replay_for_governed_samples(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading.position_sizing_posterior_service import (
        PositionSizingPosteriorInputs,
        generate_position_sizing_posterior_report,
    )

    monkeypatch.chdir(tmp_path)
    hist = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    hist.mkdir(parents=True, exist_ok=True)

    def _payload(day: str, edge: float, plan_root: str, generated_hour: int) -> JsonDict:
        return {
            "generated_at": f"{day}T{generated_hour:02d}:00:00+00:00",
            "window_end": day,
            "inputs": {
                "evidence_mode": "replay_weekly",
                "plan_root": plan_root,
                "artifact_identity": (
                    "formal_official_historical"
                    if plan_root == "reports/trader_plans"
                    else "research_sandbox"
                ),
            },
            "results": {
                "stable__20": {
                    "trader_type": "stable",
                    "horizon": 20,
                    "candidate": {"metrics": {"success": True, "total_return": 0.10 + float(edge)}},
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.10}}},
                }
            },
        }

    recent_days = _recent_window_days(2)
    for day, edge in zip(recent_days, [0.04, 0.03], strict=True):
        (hist / f"{day}_official_trading_plan_offline_eval.json").write_text(
            json.dumps(_payload(day, edge, "reports/trader_plans", 1), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (hist / f"{day}_research_trading_plan_offline_eval.json").write_text(
            json.dumps(
                _payload(
                    day,
                    -0.30,
                    "runtime_data/held_action_replay_sandboxes/demo/round2/generated_plans/abc",
                    2,
                ),
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    out = generate_position_sizing_posterior_report(
        inputs=PositionSizingPosteriorInputs(
            offline_eval_history_dir=hist.as_posix(),
            max_windows=8,
            retention_days=365,
            horizons_days=[20],
            trader_types=["stable"],
            min_windows_per_trader=2,
            max_age_days=60,
        ),
        write=False,
    )

    inputs = _dict_or_empty(out.get("inputs"))
    source_policy = _dict_or_empty(inputs.get("offline_eval_history_source_policy"))
    governed = _dict_or_empty(out.get("governed"))
    posteriors = _dict_or_empty(governed.get("posteriors"))
    stable_posterior = _dict_or_empty(posteriors.get("stable"))
    horizon_posterior = _dict_or_empty(stable_posterior.get("20"))
    edge_stats = _dict_or_empty(horizon_posterior.get("edge"))

    assert source_policy.get("formal_artifact_identities_only_for_governed") is True
    assert _require_int(source_policy.get("research_artifact_reports_total") or 0) == 2
    identity_counts = _dict_or_empty(source_policy.get("artifact_identity_counts"))
    assert "research_sandbox" in identity_counts
    assert _require_int(edge_stats.get("n") or 0) == 2
    assert _require_float(edge_stats.get("mean_shrunk") or 0) > 0.0


def test_position_sizing_posterior_merges_formal_samples_by_result_key_without_thinning(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    人话：同一个 window_end 可能先有四个单 trader 的厚样本，后补 default/team 样本。
    posterior 只能按 `trader__horizon` 补齐，不能让 default-only 新报告顶掉 stable 的旧样本。
    """
    from zservices.trading.position_sizing_posterior_service import (
        PositionSizingPosteriorInputs,
        generate_position_sizing_posterior_report,
    )

    monkeypatch.chdir(tmp_path)
    hist = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    hist.mkdir(parents=True, exist_ok=True)

    def _entry(trader: str, horizon: int, edge: float) -> JsonDict:
        return {
            "trader_type": trader,
            "horizon": horizon,
            "candidate": {"metrics": {"success": True, "total_return": 0.10 + float(edge)}},
            "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.10}}},
        }

    recent_days = _recent_window_days(2)
    for day, stable_edge, default_edge in zip(
        recent_days,
        [0.03, 0.04],
        [-0.01, -0.02],
        strict=True,
    ):
        stable_payload = {
            "generated_at": f"{day}T01:00:00+00:00",
            "window_end": day,
            "inputs": {
                "evidence_mode": "replay_weekly",
                "artifact_identity": "formal_reset_archive_historical",
                "plan_root": "runtime_data/reset_archives/trading_reset_demo/reports__trader_plans",
            },
            "results": {"stable__20": _entry("stable", 20, stable_edge)},
        }
        default_payload = {
            "generated_at": f"{day}T02:00:00+00:00",
            "window_end": day,
            "inputs": {
                "evidence_mode": "replay_weekly",
                "artifact_identity": "formal_reset_archive_historical",
                "plan_root": "runtime_data/reset_archives/trading_reset_demo/reports__trader_plans",
            },
            "results": {"default__20": _entry("default", 20, default_edge)},
        }
        (hist / f"{day}_stable_trading_plan_offline_eval.json").write_text(
            json.dumps(stable_payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (hist / f"{day}_default_later_trading_plan_offline_eval.json").write_text(
            json.dumps(default_payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    out = generate_position_sizing_posterior_report(
        inputs=PositionSizingPosteriorInputs(
            offline_eval_history_dir=hist.as_posix(),
            max_windows=8,
            retention_days=365,
            horizons_days=[20],
            trader_types=["default", "stable"],
            min_windows_per_trader=2,
            max_age_days=60,
        ),
        write=False,
    )

    governed = _require_json_dict(out["governed"])
    posteriors = _require_json_dict(governed["posteriors"])
    default_posterior = _require_json_dict(posteriors["default"])
    stable_posterior = _require_json_dict(posteriors["stable"])
    default_horizon = _require_json_dict(default_posterior["20"])
    stable_horizon = _require_json_dict(stable_posterior["20"])
    default_edge_stats = _require_json_dict(default_horizon["edge"])
    stable_edge_stats = _require_json_dict(stable_horizon["edge"])
    default_n = default_edge_stats["n"]
    stable_n = stable_edge_stats["n"]
    diagnostics = _require_json_dict(out["diagnostics"])

    assert _require_int(default_n) == 2
    assert _require_int(stable_n) == 2
    assert diagnostics["ready_for_governed_enforce"] is True
    assert diagnostics["traders_ready_count"] == 2


def test_position_sizing_posterior_prefers_valid_result_over_newer_empty_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    人话：同一个 window_end 的新 replay 可能只有周度薄样本，导致 candidate/equal_weight 为空。
    posterior 不能因为它更新，就把较早但有效的正式样本盖掉。
    """
    from zservices.trading.position_sizing_posterior_service import (
        PositionSizingPosteriorInputs,
        generate_position_sizing_posterior_report,
    )

    monkeypatch.chdir(tmp_path)
    hist = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    hist.mkdir(parents=True, exist_ok=True)

    def _entry(trader: str, horizon: int, edge: float) -> JsonDict:
        return {
            "trader_type": trader,
            "horizon": horizon,
            "candidate": {"metrics": {"success": True, "total_return": 0.10 + float(edge)}},
            "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.10}}},
        }

    recent_day = _recent_window_days(1)[0]
    thick = {
        "generated_at": f"{recent_day}T01:00:00+00:00",
        "window_end": recent_day,
        "inputs": {
            "evidence_mode": "replay_weekly",
            "artifact_identity": "formal_official_historical",
            "plan_root": "reports/trader_plans",
        },
        "results": {"stable__20": _entry("stable", 20, 0.03)},
    }
    thin = {
        "generated_at": f"{recent_day}T02:00:00+00:00",
        "window_end": recent_day,
        "inputs": {
            "evidence_mode": "replay_weekly",
            "artifact_identity": "formal_official_historical",
            "plan_root": "reports/trader_plans",
        },
        "results": {
            "stable__20": {
                "trader_type": "stable",
                "horizon": 20,
                "candidate": {"metrics": {"success": False, "reason": "empty_universe"}},
                "baselines": {"equal_weight": {"metrics": {"success": False, "reason": "empty_universe"}}},
            }
        },
    }
    (hist / f"{recent_day}_thick_trading_plan_offline_eval.json").write_text(
        json.dumps(thick, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (hist / f"{recent_day}_thin_later_trading_plan_offline_eval.json").write_text(
        json.dumps(thin, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    out = generate_position_sizing_posterior_report(
        inputs=PositionSizingPosteriorInputs(
            offline_eval_history_dir=hist.as_posix(),
            max_windows=8,
            retention_days=365,
            horizons_days=[20],
            trader_types=["stable"],
            min_windows_per_trader=1,
            max_age_days=60,
        ),
        write=False,
    )

    governed = _require_json_dict(out["governed"])
    posteriors = _require_json_dict(governed["posteriors"])
    stable_posterior = _require_json_dict(posteriors["stable"])
    horizon_posterior = _require_json_dict(stable_posterior["20"])
    edge = _require_json_dict(horizon_posterior["edge"])
    diagnostics = _require_json_dict(out["diagnostics"])
    assert _require_int(edge["n"]) == 1
    assert diagnostics["ready_for_governed_enforce"] is True


def test_position_sizing_posterior_ready_when_any_mature_horizon_ready(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading.position_sizing_posterior_service import (
        PositionSizingPosteriorInputs,
        generate_position_sizing_posterior_report,
    )

    monkeypatch.chdir(tmp_path)
    hist = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    hist.mkdir(parents=True, exist_ok=True)

    def _entry(trader: str, horizon: int, edge: float) -> JsonDict:
        return {
            "trader_type": trader,
            "horizon": horizon,
            "candidate": {"metrics": {"success": True, "total_return": 0.10 + float(edge)}},
            "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.10}}},
        }

    for day in _recent_window_days(2):
        payload = {
            "generated_at": f"{day}T01:00:00+00:00",
            "window_end": day,
            "inputs": {
                "evidence_mode": "replay_weekly",
                "artifact_identity": "formal_official_historical",
                "plan_root": "reports/trader_plans",
            },
            "results": {"stable__20": _entry("stable", 20, 0.03)},
        }
        (hist / f"{day}_stable_trading_plan_offline_eval.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    out = generate_position_sizing_posterior_report(
        inputs=PositionSizingPosteriorInputs(
            offline_eval_history_dir=hist.as_posix(),
            max_windows=8,
            retention_days=365,
            horizons_days=[20, 60],
            trader_types=["stable"],
            min_windows_per_trader=2,
            max_age_days=60,
        ),
        write=False,
    )

    diagnostics = _require_json_dict(out["diagnostics"])
    governed = _require_json_dict(out["governed"])
    governed_diag = _require_json_dict(governed["diagnostics"])
    insufficient_windows = _require_json_list(governed_diag["insufficient_windows"])
    assert diagnostics["ready_for_governed_enforce"] is True
    assert governed_diag["ready_horizons"] == [20]
    assert "stable__60:0<2" in insufficient_windows
