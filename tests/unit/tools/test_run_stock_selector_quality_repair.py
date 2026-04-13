"""
文件路径：tests/unit/tools/test_run_stock_selector_quality_repair.py
文件名：test_run_stock_selector_quality_repair.py
文件职责：验证选股修复编排入口会复用既有证据链，而不是另起第二套 selector 主链。
"""

from __future__ import annotations

import json
from pathlib import Path


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_run_stock_selector_quality_repair_builds_review_report(tmp_path: Path) -> None:
    from tools.run_stock_selector_quality_repair import run_stock_selector_quality_repair

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)

    _write_json(
        runtime_dir / "stock_selection_quality_last.json",
        {
            "by_trader": {
                "stable": {
                    "rank_ic_by_horizon": {"20d": {"sample_days": 12, "rank_ic_mean": -0.05, "ic_ir": -0.4}},
                    "topk_quality_by_horizon": {"20d": {"avg_return": -0.02}},
                    "decile_spread_by_horizon": {"20d": {"spread": -0.03}},
                },
                "trend": {
                    "rank_ic_by_horizon": {"20d": {"sample_days": 12, "rank_ic_mean": 0.04, "ic_ir": 0.2}},
                    "topk_quality_by_horizon": {"20d": {"avg_return": 0.02}},
                    "decile_spread_by_horizon": {"20d": {"spread": 0.03}},
                },
            }
        },
    )
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(
        runtime_dir / "stock_selection_factor_governance_last.json",
        {
            "status": "ok",
            "group_rollups": [
                {
                    "group_name": "fundamental_snapshot",
                    "readonly_governance_code": "degrade_watch",
                    "avg_rank_ic_mean": -0.06,
                    "avg_ic_ir": -0.7,
                    "latest_as_of_date": "2026-04-13",
                    "detail_row_count": 3,
                }
            ],
        },
    )
    _write_json(
        runtime_dir / "promotion_evidence_last.json",
        {
            "profitability_gate": {
                "status": "fail",
                "reason": "candidate_worse_than_equal_weight: horizons=[20, 60]",
            }
        },
    )

    out = run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=False,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=True,
    )

    assert out["status"] == "review_required"
    assert out["decision"]["manual_review_required"] is True
    assert out["weak_traders"][0]["trader_type"] == "stable"
    assert out["group_candidates"]["risk_groups"][0]["group_name"] == "fundamental_snapshot"
    assert (runtime_dir / "stock_selector_quality_repair_last.json").exists()


def test_run_stock_selector_quality_repair_can_retrain_and_adopt(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "2026-04-13_lgbm_ranker_manifest__demo.json"
    _write_json(manifest_path, {"as_of_date": "2026-04-13", "models": []})

    monkeypatch.setattr(
        repair_tool,
        "_run_lgbm_retrain",
        lambda **kwargs: {
            "success": True,
            "manifest_path": str(manifest_path.as_posix()),
            "training_profile_id": "profile_demo",
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        },
    )
    monkeypatch.setattr(
        repair_tool,
        "_adopt_manifest",
        lambda **kwargs: {"success": True, "manifest_path": str(manifest_path.as_posix()), "version_id_after": "selector_v2"},
    )

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable", "trend"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=True,
        env_tag="global",
        note="demo",
        write=False,
    )

    assert out["status"] == "adopted"
    assert out["retrain_result"]["success"] is True
    assert out["adopt_result"]["version_id_after"] == "selector_v2"


def test_run_stock_selector_quality_repair_passes_retrain_scope(tmp_path: Path, monkeypatch) -> None:
    import tools.run_stock_selector_quality_repair as repair_tool

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    _write_json(runtime_dir / "stock_selection_quality_last.json", {"by_trader": {}})
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "pass", "reason": "ok"}})

    captured: dict[str, object] = {}

    def _fake_retrain(**kwargs):  # noqa: ANN003
        captured.update(kwargs)
        return {
            "success": True,
            "manifest_path": "runtime_data/stock_selection_lgbm_ranker/demo.json",
            "training_profile_id": "profile_demo__fgx_stock_behavior_daily_frame",
            "training_parameter_snapshot": {"excluded_feature_groups": ["stock_behavior_daily_frame"]},
            "stock_selection_quality_snapshot_path": "runtime_data/stock_selection_quality_last.json",
            "stock_selection_quality_summary_by_trader": {},
            "models": [],
        }

    monkeypatch.setattr(repair_tool, "_run_lgbm_retrain", _fake_retrain)

    out = repair_tool.run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=True,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
        retrain_exclude_feature_groups=["stock_behavior_daily_frame"],
        retrain_exclude_features=[],
        retrain_new_feature_coverage_gate_mode="repair_soft_drop",
    )

    assert captured["excluded_feature_groups"] == ["stock_behavior_daily_frame"]
    assert captured["new_feature_coverage_gate_mode"] == "repair_soft_drop"
    assert out["inputs"]["retrain_exclude_feature_groups"] == ["stock_behavior_daily_frame"]
    assert out["inputs"]["retrain_new_feature_coverage_gate_mode"] == "repair_soft_drop"
    assert out["retrain_result"]["training_parameter_snapshot"]["excluded_feature_groups"] == ["stock_behavior_daily_frame"]


def test_run_stock_selector_quality_repair_reuses_training_snapshot_without_polluting_live_latest(tmp_path: Path) -> None:
    from tools.run_stock_selector_quality_repair import run_stock_selector_quality_repair

    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    model_dir.mkdir(parents=True, exist_ok=True)

    live_latest = {
        "source": "candidate_history_live_scores",
        "by_trader": {
            "stable": {
                "rank_ic_by_horizon": {"20d": {"sample_days": 12, "rank_ic_mean": -0.05, "ic_ir": -0.4}},
                "topk_quality_by_horizon": {"20d": {"avg_return": -0.02}},
                "decile_spread_by_horizon": {"20d": {"spread": -0.03}},
            }
        },
    }
    _write_json(runtime_dir / "stock_selection_quality_last.json", live_latest)
    _write_json(runtime_dir / "stock_selection_quality_weekly_rollup_last.json", {"status": "ok"})
    _write_json(runtime_dir / "stock_selection_factor_governance_last.json", {"status": "ok", "group_rollups": []})
    _write_json(runtime_dir / "promotion_evidence_last.json", {"profitability_gate": {"status": "fail", "reason": "candidate_worse_than_equal_weight"}})

    manifest_path = runtime_dir / "stock_selection_lgbm_ranker" / "2026-04-03_lgbm_ranker_manifest__demo.json"
    _write_json(manifest_path, {"as_of_date": "2026-04-03"})
    training_snapshot = {
        "source": "training_manifest_full_features",
        "as_of_date": "2026-04-03",
        "metadata": {"source_manifest_name": manifest_path.name},
        "by_trader": {
            "stable": {
                "feature_group_ic_by_horizon": {
                    "10d": {
                        "stock_daily_state": {"rank_ic_mean": -0.12, "ic_ir": -1.2, "feature_count": 3},
                        "fina_indicator_pit_provider": {"rank_ic_mean": 0.08, "ic_ir": 0.7, "feature_count": 2},
                    }
                }
            }
        },
    }
    hist_path = runtime_dir / "stock_selection_quality_history" / "2026-04-03_stock_selection_quality__training_manifest__demo.json"
    _write_json(hist_path, training_snapshot)
    # 更新一份“时间更近但分组更差”的快照，验证工具会优先选择分组更完整的那份。
    downgraded_snapshot = {
        "source": "training_manifest_full_features",
        "as_of_date": "2026-04-03",
        "metadata": {"source_manifest_name": manifest_path.name},
        "by_trader": {
            "stable": {
                "feature_group_ic_by_horizon": {
                    "10d": {
                        "ungrouped": {"rank_ic_mean": 0.2, "ic_ir": 2.0, "feature_count": 10},
                    }
                }
            }
        },
    }
    downgraded_path = runtime_dir / "stock_selection_quality_history" / "2026-04-03_stock_selection_quality__selector_quality_repair__demo.json"
    _write_json(downgraded_path, downgraded_snapshot)

    out = run_stock_selector_quality_repair(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        as_of_date="2026-04-13",
        trader_types=["stable"],
        refresh_training_manifest_snapshot=False,
        manifest_path=None,
        run_retrain=False,
        auto_adopt=False,
        env_tag="global",
        note="demo",
        write=False,
    )

    assert out["refresh_training_manifest_snapshot_result"]["mode"] == "reuse_existing_training_snapshot"
    assert out["group_candidates"]["risk_groups"][0]["group_name"] == "stock_daily_state"
    assert out["decision"]["should_refresh_training_manifest_snapshot"] is False
    assert out["refresh_training_manifest_snapshot_result"]["stock_selection_quality_snapshot_path"].endswith(
        "2026-04-03_stock_selection_quality__training_manifest__demo.json"
    )
    latest_after = json.loads((runtime_dir / "stock_selection_quality_last.json").read_text(encoding="utf-8"))
    assert latest_after["source"] == "candidate_history_live_scores"
