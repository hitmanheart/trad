"""
文件路径：tests/unit/tools/test_rl_training_schedule_audit_reports.py
文件名：test_rl_training_schedule_audit_reports.py
文件职责：验证正式 RL schedule CLI 的审计、风格分歧与报告输出。
"""

import json

import pytest

from tools.run_rl_training_from_schedule import (
    _apply_style_divergence_manifest_metadata,
    _build_behavior_profile_from_style_metrics,
    _build_behavior_profile_summary_line,
    _build_compare_score_weight_audit,
    _build_style_divergence_report,
    _build_training_preflight_summary,
    _build_training_schedule_profile_audit,
    _role_contract_fields_for_trader,
    _validate_selected_schedule_entries_for_mode,
)


def test_schedule_preflight_rejects_unknown_formal_trader_type() -> None:
    with pytest.raises(ValueError, match="unsupported_formal_trader_type:legacy_aggressive"):
        _validate_selected_schedule_entries_for_mode(
            sched={"legacy_aggressive": {}},
            traders=["legacy_aggressive"],
            mode="formal",
            dry_run=True,
        )


def test_build_training_preflight_summary_uses_market_env_status_ready_when_ready_flag_absent() -> None:
    out = _build_training_preflight_summary(
        {
            "index_daily": {
                "status": "ready",
                "calendar_gap_days_vs_as_of_date": 1,
            },
            "market_env_cache_targets": {
                "index_symbols": ["000001.SH"],
                "lookback_days": 120,
            },
            "market_env_daily_facts": {
                "status": "ready",
                "success": True,
                "source": "existing_cache",
            },
        }
    )

    assert out["index_daily_status"] == "ready"
    assert out["market_env_ready"] is True
    assert out["market_env_status"] == "ready"
    assert out["market_env_effective_source"] == "existing_cache"


def test_build_style_divergence_report_includes_topn_candidate_overlap(tmp_path) -> None:
    def _write_manifest(run_id: str, fine_symbols: list[str]) -> str:
        run_dir = tmp_path / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        selection_path = run_dir / "selection_symbols.json"
        selection_path.write_text(
            json.dumps({"fine_symbols": fine_symbols}, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        manifest_path = run_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps({"metadata": {"selection_artifact_path": selection_path.as_posix()}}, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return manifest_path.as_posix()

    manifest_a = _write_manifest("run_a", [f"A{i:03d}" for i in range(1, 81)])
    manifest_b = _write_manifest("run_b", [f"A{i:03d}" for i in range(1, 21)] + [f"B{i:03d}" for i in range(21, 81)])
    report = _build_style_divergence_report(
        batch_id="batch_topn",
        mode="formal",
        as_of_date="2026-03-23",
        results_by_trader_type={
            "trend": {
                "status": "done",
                "result": {
                    "manifest_path": manifest_a,
                    "metrics": {"eval": {"action_diagnostics": {"action_rates": {"hold": 0.5, "buy": 0.3, "sell": 0.2}}}},
                },
            },
            "explorer": {
                "status": "done",
                "result": {
                    "manifest_path": manifest_b,
                    "metrics": {"eval": {"action_diagnostics": {"action_rates": {"hold": 0.4, "buy": 0.3, "sell": 0.3}}}},
                },
            },
        },
    )

    pair = report["pairwise"][0]
    assert pair["trader_a"] == "explorer" or pair["trader_a"] == "trend"
    assert "fine_top20_jaccard" in pair
    assert pair["fine_top20_jaccard"] == 1.0
    assert 0.0 < float(pair["fine_top50_jaccard"]) < 1.0
    assert "fine_top20_jaccard" in report["summary"]


def test_build_style_divergence_report_sets_critical_alert_when_overlap_too_high() -> None:
    report = _build_style_divergence_report(
        batch_id="batch_alert",
        mode="formal",
        as_of_date="2026-03-23",
        results_by_trader_type={
            "trend": {
                "status": "done",
                "result": {
                    "manifest_path": "runtime_data/training_runs/rl_trend_x/manifest.json",
                    "metrics": {
                        "eval": {
                            "action_diagnostics": {
                                "action_rates": {"hold": 0.40, "buy": 0.40, "sell": 0.20},
                                "symbol_diagnostics": {"symbols_traded": ["000001.SZ", "000002.SZ"]},
                            }
                        }
                    },
                },
            },
            "explorer": {
                "status": "done",
                "result": {
                    "manifest_path": "runtime_data/training_runs/rl_explorer_x/manifest.json",
                    "metrics": {
                        "eval": {
                            "action_diagnostics": {
                                "action_rates": {"hold": 0.41, "buy": 0.39, "sell": 0.20},
                                "symbol_diagnostics": {"symbols_traded": ["000001.SZ", "000002.SZ"]},
                            }
                        }
                    },
                },
            },
        },
    )

    assert report["summary"]["divergence_alert_level"] == "critical"
    reasons = report["summary"]["divergence_alert_reasons"]
    assert isinstance(reasons, list)
    assert any("avg_symbols_traded_overlap_high" in str(x) for x in reasons)
    assert report["summary"]["research_gate_status"] == "restricted_independent_alpha_claim"
    assert report["summary"]["can_claim_independent_alpha_leg"] is False
    assert "不得宣称新增独立赚钱腿" in str(report["summary"]["research_gate_summary_line"])


def test_build_style_divergence_report_downgrades_smoke_overlap_to_insufficient_sample() -> None:
    report = _build_style_divergence_report(
        batch_id="batch_smoke_overlap",
        mode="smoke",
        as_of_date="2026-08-14",
        results_by_trader_type={
            "trend": {
                "status": "done",
                "result": {
                    "manifest_path": "runtime_data/training_runs/rl_trend_smoke/manifest.json",
                    "metrics": {
                        "eval": {
                            "action_diagnostics": {
                                "action_rates": {"hold": 0.40, "buy": 0.40, "sell": 0.20},
                                "symbol_diagnostics": {"symbols_traded": ["000001.SZ", "000002.SZ"]},
                            }
                        }
                    },
                },
            },
            "explorer": {
                "status": "done",
                "result": {
                    "manifest_path": "runtime_data/training_runs/rl_explorer_smoke/manifest.json",
                    "metrics": {
                        "eval": {
                            "action_diagnostics": {
                                "action_rates": {"hold": 0.41, "buy": 0.39, "sell": 0.20},
                                "symbol_diagnostics": {"symbols_traded": ["000001.SZ", "000002.SZ"]},
                            }
                        }
                    },
                },
            },
        },
    )

    assert report["summary"]["divergence_alert_level"] == "insufficient"
    assert report["summary"]["research_gate_status"] == "insufficient_sample"
    assert report["summary"]["can_claim_independent_alpha_leg"] is False
    reasons = report["summary"]["divergence_alert_reasons"]
    assert "smoke_behavior_divergence_sample_insufficient" in reasons
    assert any("avg_symbols_traded_overlap_high" in str(x) for x in reasons)


def test_build_style_divergence_report_never_claims_alpha_from_low_overlap_smoke() -> None:
    report = _build_style_divergence_report(
        batch_id="batch_smoke_low_overlap",
        mode="smoke",
        as_of_date="2026-08-14",
        results_by_trader_type={
            "trend": {
                "status": "done",
                "result": {
                    "manifest_path": "runtime_data/training_runs/rl_trend_smoke/manifest.json",
                    "metrics": {
                        "eval": {
                            "action_diagnostics": {
                                "action_rates": {"hold": 0.80, "buy": 0.10, "sell": 0.10},
                                "symbol_diagnostics": {"symbols_traded": ["000001.SZ"]},
                            }
                        }
                    },
                },
            },
            "explorer": {
                "status": "done",
                "result": {
                    "manifest_path": "runtime_data/training_runs/rl_explorer_smoke/manifest.json",
                    "metrics": {
                        "eval": {
                            "action_diagnostics": {
                                "action_rates": {"hold": 0.10, "buy": 0.80, "sell": 0.10},
                                "symbol_diagnostics": {"symbols_traded": ["300001.SZ"]},
                            }
                        }
                    },
                },
            },
        },
    )

    assert report["summary"]["divergence_alert_level"] == "insufficient"
    assert report["summary"]["research_gate_status"] == "insufficient_sample"
    assert report["summary"]["can_claim_independent_alpha_leg"] is False
    assert "smoke_behavior_divergence_sample_insufficient" in report["summary"][
        "divergence_alert_reasons"
    ]


def test_build_style_divergence_report_marks_single_trader_batch_as_insufficient() -> None:
    report = _build_style_divergence_report(
        batch_id="batch_single_trader",
        mode="formal",
        as_of_date="2026-03-23",
        results_by_trader_type={
            "explorer": {
                "status": "done",
                "result": {
                    "manifest_path": "runtime_data/training_runs/rl_explorer_x/manifest.json",
                    "metrics": {
                        "eval": {
                            "action_diagnostics": {
                                "action_rates": {"hold": 0.30, "buy": 0.50, "sell": 0.20},
                                "symbol_diagnostics": {"symbols_traded": ["000001.SZ", "000002.SZ"]},
                            }
                        }
                    },
                },
            },
        },
    )

    assert report["pairwise"] == []
    assert report["summary"]["divergence_alert_level"] == "insufficient"
    assert report["summary"]["research_gate_status"] == "insufficient_sample"
    assert report["summary"]["can_claim_independent_alpha_leg"] is False
    reasons = report["summary"]["divergence_alert_reasons"]
    assert isinstance(reasons, list)
    assert "insufficient_trader_sample:1" in reasons


def test_build_compare_score_weight_audit_groups_shared_weight_signatures() -> None:
    audit = _build_compare_score_weight_audit(
        sched={
            "stable": {"compare_score_weights": {"profitability": 0.45, "max_drawdown": 0.15}},
            "trend": {"compare_score_weights": {"profitability": 0.45, "max_drawdown": 0.15}},
            "explorer": {"compare_score_weights": {"profitability": 0.55, "max_drawdown": 0.10}},
        },
        traders=["stable", "trend", "explorer"],
    )

    assert audit["status"] == "shared_weights_detected"
    assert audit["configured_trader_count"] == 3
    assert audit["distinct_signature_count"] == 2
    assert audit["all_distinct"] is False
    identical_groups = audit["identical_groups"]
    assert len(identical_groups) == 1
    assert identical_groups[0]["traders"] == ["stable", "trend"]


def test_build_training_schedule_profile_audit_groups_shared_profiles() -> None:
    audit = _build_training_schedule_profile_audit(
        sched={
            "stable": {
                "turnover_penalty_coef": 0.0005,
                "holding_count_penalty_coef": 0.006,
                "risk_pressure_reward_scale": 0.25,
                "formal_repeat_runs": 2,
                "formal_repeat_selection_mode": "same_pool",
                "repeat_seed_stride": 1,
                "fine_selection_priority_ratio": 0.45,
                "algo_overrides": {"ent_coef": 0.004},
            },
            "trend": {
                "turnover_penalty_coef": 0.0005,
                "holding_count_penalty_coef": 0.006,
                "risk_pressure_reward_scale": 0.25,
                "formal_repeat_runs": 2,
                "formal_repeat_selection_mode": "same_pool",
                "repeat_seed_stride": 1,
                "fine_selection_priority_ratio": 0.45,
                "algo_overrides": {"ent_coef": 0.004},
            },
            "explorer": {
                "turnover_penalty_coef": 0.0001,
                "holding_count_penalty_coef": 0.004,
                "risk_pressure_reward_scale": 0.25,
                "formal_repeat_runs": 2,
                "formal_repeat_selection_mode": "same_pool",
                "repeat_seed_stride": 1,
                "fine_selection_priority_ratio": 0.2,
                "algo_overrides": {"ent_coef": 0.04},
            },
        },
        traders=["stable", "trend", "explorer"],
    )

    assert audit["status"] == "shared_profiles_detected"
    assert audit["configured_trader_count"] == 3
    assert audit["distinct_signature_count"] == 2
    assert audit["all_distinct"] is False
    assert "ent_coef" in audit["differing_fields"]
    assert "formal_repeat_runs" in audit["shared_fields"]
    assert audit["identical_groups"][0]["traders"] == ["stable", "trend"]
    assert audit["by_trader"]["explorer"]["profile"]["fine_selection_priority_ratio"] == 0.2


def test_build_style_divergence_report_includes_training_schedule_profile_audit() -> None:
    schedule_audit = _build_training_schedule_profile_audit(
        sched={
            "stable": {
                "turnover_penalty_coef": 0.0005,
                "holding_count_penalty_coef": 0.006,
                "risk_pressure_reward_scale": 0.25,
                "formal_repeat_runs": 2,
                "formal_repeat_selection_mode": "same_pool",
                "repeat_seed_stride": 1,
                "fine_selection_priority_ratio": 0.45,
                "algo_overrides": {"ent_coef": 0.004},
            },
            "trend": {
                "turnover_penalty_coef": 0.00035,
                "holding_count_penalty_coef": 0.006,
                "risk_pressure_reward_scale": 0.25,
                "formal_repeat_runs": 2,
                "formal_repeat_selection_mode": "same_pool",
                "repeat_seed_stride": 1,
                "fine_selection_priority_ratio": 0.35,
                "algo_overrides": {"ent_coef": 0.012},
            },
        },
        traders=["stable", "trend"],
    )
    report = _build_style_divergence_report(
        batch_id="batch_profile_audit",
        mode="formal",
        as_of_date="2026-03-23",
        results_by_trader_type={
            "stable": {
                "status": "done",
                "result": {
                    "manifest_path": "runtime_data/training_runs/rl_stable_x/manifest.json",
                    "metrics": {"eval": {"action_diagnostics": {"action_rates": {"hold": 0.4, "buy": 0.4, "sell": 0.2}}}},
                },
            },
            "trend": {
                "status": "done",
                "result": {
                    "manifest_path": "runtime_data/training_runs/rl_trend_x/manifest.json",
                    "metrics": {"eval": {"action_diagnostics": {"action_rates": {"hold": 0.5, "buy": 0.3, "sell": 0.2}}}},
                },
            },
        },
        training_schedule_profile_audit=schedule_audit,
    )

    assert report["summary"]["training_schedule_profile_audit"]["configured_trader_count"] == 2
    assert report["by_trader"]["stable"]["training_schedule_profile"]["ent_coef"] == 0.004
    assert report["by_trader"]["trend"]["training_schedule_profile"]["fine_selection_priority_ratio"] == 0.35


def test_role_contract_fields_for_trader_returns_documented_identity() -> None:
    opp = _role_contract_fields_for_trader("opportunistic")
    assert opp["role_contract_version"] == "controlled_offensive_v2"
    assert "受控进攻型" in opp["role_identity"]
    assert "逆风更快收手" in opp["role_identity"]
    assert opp["role_source"] == "docs/architecture/RL_TRAINING_GOVERNANCE.md"
    assert "高赔率机会窗口" in opp["role_profit_style_summary_line"]
    assert "轻仓乱试" in opp["role_profit_style_card"]["forbidden_pattern"]

    explorer = _role_contract_fields_for_trader("explorer")
    assert explorer["role_contract_version"] == "explorer_repair_v1"
    assert "修复探索型" in explorer["role_identity"]
    assert explorer["role_source"] == "docs/architecture/RL_TRAINING_GOVERNANCE.md"
    assert "结构修复确认" in explorer["role_profit_style_summary_line"]


def test_apply_style_divergence_manifest_metadata_writes_role_contract_fields(tmp_path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"metadata": {}}, ensure_ascii=False) + "\n", encoding="utf-8")
    homo_path = tmp_path / "homo.json"
    homo_path.write_text(json.dumps({"ok": True}, ensure_ascii=False) + "\n", encoding="utf-8")

    ok = _apply_style_divergence_manifest_metadata(
        manifest_path=manifest_path,
        trader_type="opportunistic",
        batch_id="batch_1",
        as_of_date="2026-03-23",
        mode="formal",
        homo_path=homo_path,
        own_metrics={"manifest_path": manifest_path.as_posix()},
        pairs=[{"a": "opportunistic", "b": "trend", "action_rates_cosine": 0.99}],
        research_gate={"status": "review_required", "can_claim_independent_alpha_leg": False},
        training_schedule_profile={"ent_coef": 0.015, "turnover_penalty_coef": 0.00018},
        result_node={
            "metrics": {
                "eval": {
                    "buy_execution_diagnostics": {
                        "buy_partial_fill_count_mean": 1.5,
                        "buy_lot_size_blocked_count_mean": 0.5,
                        "buy_fill_ratio_total_mean": 0.82,
                    },
                    "action_diagnostics": {
                        "trade_execution": {
                            "buy": {
                                "blocked": 3,
                                "block_reasons": {
                                    "insufficient_cash_with_fee": 2,
                                    "insufficient_cash": 1,
                                },
                            },
                            "sell": {"blocked": 1, "block_reasons": {"no_position": 1}},
                        }
                    },
                }
            }
        },
    )

    assert ok is True
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    meta = payload["metadata"]
    assert meta["role_contract_version"] == "controlled_offensive_v2"
    assert "受控进攻型" in meta["role_identity"]
    assert meta["role_source"] == "docs/architecture/RL_TRAINING_GOVERNANCE.md"
    assert "高赔率机会窗口" in meta["role_profit_style_summary_line"]
    assert "profit_source" in meta["role_profit_style_card"]
    assert meta["training_schedule_profile"]["ent_coef"] == 0.015
    assert meta["homogeneity_report"]["role_contract_version"] == "controlled_offensive_v2"
    assert meta["homogeneity_report"]["role_source"] == "docs/architecture/RL_TRAINING_GOVERNANCE.md"
    assert "高赔率机会窗口" in meta["homogeneity_report"]["role_profit_style_summary_line"]
    assert meta["homogeneity_report"]["training_schedule_profile"]["turnover_penalty_coef"] == 0.00018
    assert meta["research_divergence_gate"]["status"] == "review_required"
    assert meta["style_divergence_report"]["research_gate"]["status"] == "review_required"
    assert meta["style_divergence_report"]["report_path"] == homo_path.as_posix()
    assert meta["role_observation_fit_audit"]["status"] == "fit_with_limits"
    assert "价格/量能机会腿" in meta["role_observation_fit_audit"]["summary_line"]
    assert meta["execution_friction_summary"]["blocked_total"] == 4
    assert meta["execution_friction_summary"]["buy_insufficient_cash_count"] == 3
    assert "执行摩擦可见" in meta["execution_friction_summary"]["summary_line"]


def test_behavior_profile_summary_line_describes_entry_holding_and_risk_modes() -> None:
    profile = _build_behavior_profile_from_style_metrics(
        {
            "action_rates": {"hold": 0.50, "buy": 0.45, "sell": 0.05},
            "avg_target_position_ratio": 0.18,
            "avg_target_position_delta_abs": 0.10,
            "upper_boundary_hit_rate": 0.40,
            "risk_response": {
                "stop_loss_de_risk_rate": 0.70,
                "take_profit_de_risk_rate": 0.10,
                "take_profit_adding_risk_rate": 0.20,
            },
        }
    )
    summary = _build_behavior_profile_summary_line(profile)

    assert profile["entry_mode"] == "主动进攻"
    assert profile["holding_mode"] == "耐心持有"
    assert profile["sizing_mode"] == "高仓位冲击"
    assert "主动进攻" in summary
    assert "止损快降风险" in summary
