"""
文件路径：tests/unit/zui/test_icir_tools_and_quality_pages.py
文件名：test_icir_tools_and_quality_pages.py
文件职责：
- 验证工具总览与 ICIR 页面使用的只读数据服务；
- 验证页面工厂已注册新页面入口。
"""

import json
from pathlib import Path

import zui.services.system_tools_data_service as data_service
from zui.page_factory import PageFactory


def test_get_tools_readme_snapshot_reads_registered_markdown(tmp_path, monkeypatch) -> None:
    tools_path = tmp_path / "tools" / "readme-tools.md"
    tools_path.parent.mkdir(parents=True, exist_ok=True)
    tools_path.write_text("# 工具目录\n\n- demo\n", encoding="utf-8")
    monkeypatch.setattr(data_service, "_resolve_project_file", lambda _path: tools_path)

    out = data_service.get_tools_readme_snapshot()

    assert out["status"] == "ready"
    assert "demo" in out["content"]
    assert out["path"].endswith("readme-tools.md")


def test_build_stock_selection_quality_view_model_reads_snapshot(tmp_path, monkeypatch) -> None:
    snapshot_path = tmp_path / "runtime_data" / "stock_selection_quality_last.json"
    weekly_rollup_path = tmp_path / "runtime_data" / "stock_selection_quality_weekly_rollup_last.json"
    regime_slice_path = tmp_path / "runtime_data" / "stock_selection_quality_regime_slice_last.json"
    factor_governance_path = tmp_path / "runtime_data" / "stock_selection_factor_governance_last.json"
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_text(
        json.dumps(
            {
                "as_of_date": "2026-04-05",
                "window_start": "2026-03-28",
                "window_end": "2026-04-04",
                "feature_set_version": "stock_selection_features_v5",
                "label_family_version": "label_v7",
                "training_profile_id": "profile_demo",
                "by_trader": {
                    "stable": {
                        "candidate_pool_stats": {
                            "avg_candidate_count": 10.0,
                            "min_candidate_count": 10,
                            "max_candidate_count": 10,
                            "coverage_days": 2,
                        },
                        "rank_ic_by_horizon": {
                            "5d": {
                                "rank_ic_mean": 0.31,
                                "ic_ir": 2.2,
                                "positive_rate": 1.0,
                                "coverage": 1.0,
                                "sample_days": 2,
                            }
                        },
                        "decile_spread_by_horizon": {"5d": {"spread": 0.07}},
                        "topk_quality_by_horizon": {"5d": {"avg_return": 0.03, "q10_return": 0.01, "max_loss": -0.02}},
                        "feature_group_ic_by_horizon": {
                            "5d": {
                                "stock_daily_state": {
                                    "feature_count": 2,
                                    "rank_ic_mean": 0.2,
                                    "ic_ir": 1.1,
                                    "positive_rate": 1.0,
                                }
                            }
                        },
                        "ic_decay_summary": "5d=0.31 | decay=mixed",
                    }
                },
                "metadata": {"quality_window_splits": ["val"]},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    weekly_rollup_path.write_text(
        json.dumps(
            {
                "status": "ok",
                "summary": {
                    "included_snapshot_count": 3,
                    "lane_snapshot_counts": {"real_weekly": 2, "replay_weekly": 1},
                },
                "weekly_rows": [
                    {
                        "lane_label": "真实周度",
                        "week_key": "2026-W14",
                        "trader_type": "stable",
                        "horizon": "5d",
                        "rank_ic_mean": 0.28,
                    }
                ],
                "window_summaries": [
                    {
                        "lane_label": "真实周度",
                        "trader_type": "stable",
                        "horizon": "5d",
                        "weeks_requested": 4,
                        "avg_rank_ic_mean": 0.29,
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    regime_slice_path.write_text(
        json.dumps(
            {
                "status": "ok",
                "summary": {
                    "included_snapshot_count": 2,
                    "deduped_snapshot_count": 2,
                    "slice_row_count": 1,
                },
                "kind_summaries": [
                    {
                        "slice_kind_label": "市场环境",
                        "slice_value_count": 1,
                        "row_count": 1,
                        "avg_rank_ic_mean": 0.3,
                        "avg_ic_ir": 2.1,
                    }
                ],
                "slice_rows": [
                    {
                        "slice_kind_label": "市场环境",
                        "slice_value": "trend_up",
                        "trader_type": "stable",
                        "horizon": "5d",
                        "rank_ic_mean": 0.3,
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    factor_governance_path.write_text(
        json.dumps(
            {
                "status": "ok",
                "summary": {
                    "feature_group_snapshot_count": 1,
                    "group_rollup_count": 1,
                    "claim_boundary": "只读",
                },
                "group_rollups": [
                    {
                        "group_name": "stock_daily_state",
                        "readonly_governance_code": "keep_observe",
                        "avg_rank_ic_mean": 0.04,
                        "avg_ic_ir": 0.8,
                        "latest_as_of_date": "2026-04-05",
                    }
                ],
                "detail_rows": [
                    {
                        "group_name": "stock_daily_state",
                        "trader_type": "stable",
                        "horizon": "5d",
                        "readonly_governance_code": "keep_observe",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        data_service,
        "_resolve_project_file",
        lambda _path: factor_governance_path
        if "factor_governance" in str(_path)
        else regime_slice_path
        if "regime_slice" in str(_path)
        else weekly_rollup_path
        if "weekly_rollup" in str(_path)
        else snapshot_path,
    )

    out = data_service.build_stock_selection_quality_view_model()

    assert out["status"] == "ready"
    assert out["feature_set_lifecycle"] == "history_only"
    assert out["feature_set_history_only"] is True
    assert out["traders"][0]["trader_type"] == "stable"
    assert out["horizons"][0]["rank_ic_mean"] == 0.31
    assert out["feature_groups"][0]["group_name"] == "stock_daily_state"
    assert out["weekly_rollup_status"] == "ok"
    assert out["weekly_rollup_windows"][0]["weeks_requested"] == 4
    assert out["weekly_rollup_rows"][0]["lane_label"] == "真实周度"
    assert out["regime_slice_status"] == "ok"
    assert out["regime_slice_kinds"][0]["slice_kind_label"] == "市场环境"
    assert out["regime_slice_rows"][0]["slice_value"] == "trend_up"
    assert out["factor_governance_status"] == "ok"
    assert out["factor_governance_groups"][0]["group_name"] == "stock_daily_state"
    assert out["factor_governance_details"][0]["readonly_governance_code"] == "keep_observe"
    assert "继续研究谁" in out["factor_governance_human_summary"]["headline"]
    assert "stock_daily_state" in out["factor_governance_human_summary"]["quick_takeaways"][0]


def test_build_production_aligned_replay_view_model_reads_runtime_and_history(tmp_path, monkeypatch) -> None:
    runtime_path = tmp_path / "runtime_data" / "production_aligned_replay_runtime.json"
    last_path = tmp_path / "runtime_data" / "production_aligned_replay_last.json"
    history_dir = tmp_path / "runtime_data" / "production_aligned_replay_history"
    lock_path = tmp_path / "runtime_data" / "locks" / "production_aligned_replay.lock"
    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    plan_root = tmp_path / "reports" / "trader_plans"
    runtime_path.parent.mkdir(parents=True, exist_ok=True)
    history_dir.mkdir(parents=True, exist_ok=True)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_root.mkdir(parents=True, exist_ok=True)
    (snapshot_root / "2026-04-01_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    (snapshot_root / "2026-04-03_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    (plan_root / "2026-04-02").mkdir(parents=True, exist_ok=True)
    (plan_root / "2026-04-03").mkdir(parents=True, exist_ok=True)
    runtime_path.write_text(
        json.dumps({"status": "ok", "phase": "finished", "progress": {"completed_windows": 1}}, ensure_ascii=False),
        encoding="utf-8",
    )
    last_path.write_text(
        json.dumps(
            {
                "status": "ok",
                "duration_seconds": 12.3,
                "request": {
                    "start_date": "2026-04-02",
                    "end_date": "2026-04-03",
                    "replay_mode": "rebuild_all_with_current_incumbents",
                    "window_sampling": "latest_only",
                },
                "results": {"offline_eval_replay": {"resume_hits": 1}},
                "artifacts": {"history": "runtime_data/production_aligned_replay_history/demo.json"},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (history_dir / "demo.json").write_text(
        json.dumps(
            {
                "generated_at": "2026-04-07T10:00:00+00:00",
                "status": "ok",
                "request": {
                    "start_date": "2026-04-02",
                    "end_date": "2026-04-03",
                    "replay_mode": "rebuild_all_with_current_incumbents",
                    "window_sampling": "latest_only",
                },
                "results": {"effective_plan_root": "runtime_data/production_aligned_replay_generated_plans/demo"},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    def _resolve(relative_path: str):
        mapping = {
            "runtime_data/production_aligned_replay_runtime.json": runtime_path,
            "runtime_data/production_aligned_replay_last.json": last_path,
            "runtime_data/production_aligned_replay_history": history_dir,
            "runtime_data/locks/production_aligned_replay.lock": lock_path,
            "runtime_data/stock_selection_history": snapshot_root,
            "reports/trader_plans": plan_root,
        }
        return mapping[str(relative_path)]

    monkeypatch.setattr(data_service, "_resolve_project_file", _resolve)

    out = data_service.build_production_aligned_replay_view_model()

    assert out["status"] == "ok"
    assert out["default_start_date"] == "2026-04-01"
    assert out["default_end_date"] == "2026-04-03"
    assert out["history_rows"][0]["replay_mode"] == "rebuild_all_with_current_incumbents"
    assert out["last"]["duration_seconds"] == 12.3


def test_page_factory_registers_tools_catalog_icir_and_production_replay_pages() -> None:
    factory = PageFactory()
    pages = factory.get_available_pages()

    assert "tools_catalog" in pages
    assert "stock_selection_quality" in pages
    assert "production_replay" in pages
