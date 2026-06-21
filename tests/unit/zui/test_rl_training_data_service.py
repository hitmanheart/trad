import json
from pathlib import Path

from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from zui.services.rl_training_data_service import (
    _build_incumbent_rows,
    _build_offline_eval_rows,
    _build_rl_root_cause_rows,
    build_rl_training_workspace_view_model,
)


def test_build_incumbent_rows_reads_core_registry_fields() -> None:
    rows = _build_incumbent_rows(
        {
            "incumbents": {
                "stable": {
                    "updated_at_utc": "2026-04-07T02:00:16Z",
                    "compare_score": 0.1234,
                    "signature": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL},
                    "summary": {
                        "status": "ready",
                        "profitability_mean": 0.031,
                        "approx_window_profitability_after_fee_20d": 0.0101,
                        "max_drawdown_mean": -0.082,
                    },
                }
            }
        }
    )

    stable = next(row for row in rows if row["Trader"] == "stable")
    trend = next(row for row in rows if row["Trader"] == "trend")

    assert stable["状态"] == "ready"
    assert stable["观察版本"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert stable["收益均值"] == "3.10%"
    assert stable["滚动20日真钱能力（中位）"] == "-"
    assert stable["滚动20日真钱能力（均值）"] == "-"
    assert stable["最大回撤均值"] == "-8.20%"
    assert stable["训练晋级综合分（仅同trader横向比较）"] == "0.1234"
    assert trend["状态"] == "缺失"


def test_build_offline_eval_rows_prefers_60d_then_20d_then_5d() -> None:
    rows = _build_offline_eval_rows(
        {
            "results": {
                "stable__20": {
                    "candidate": {"metrics": {"success": True, "total_return": 0.04, "sharpe_ratio": 1.2, "max_drawdown": -0.03, "trade_count": 8}},
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.01}}},
                },
                "trend__60": {
                    "candidate": {"metrics": {"success": True, "total_return": 0.08, "sharpe_ratio": 1.8, "max_drawdown": -0.06, "trade_count": 9}},
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}},
                },
            }
        }
    )

    stable = next(row for row in rows if row["Trader"] == "stable")
    trend = next(row for row in rows if row["Trader"] == "trend")

    assert stable["窗口"] == 20
    assert stable["超额收益"] == "3.00%"
    assert trend["窗口"] == 60
    assert trend["计划收益"] == "8.00%"


def test_build_rl_root_cause_rows_humanizes_weights() -> None:
    rows = _build_rl_root_cause_rows(
        {
            "root_cause_priority": [
                {"code": "selection_quality_weak", "weight": 0.5, "summary": "先回看ICIR"},
            ]
        }
    )

    assert rows == [
        {
            "根因代码": "selection_quality_weak",
            "权重": "50.00%",
            "摘要": "先回看ICIR",
        }
    ]


def test_build_rl_training_workspace_view_model_reads_training_post_eval(tmp_path: Path, monkeypatch) -> None:
    runtime_root = tmp_path / "runtime_data"
    review_root = runtime_root / "review" / "cloud_review_scene_last"
    review_root.mkdir(parents=True, exist_ok=True)
    (runtime_root / "trader_rl_incumbent_registry.json").write_text(
        json.dumps({"updated_at_utc": "2026-04-07T02:00:16Z", "incumbents": {}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (runtime_root / "training_history.json").write_text("[]", encoding="utf-8")
    (review_root / "training_post_eval.json").write_text(
        json.dumps(
            {
                "status": "ok",
                "scene_label": "训练后复盘",
                "generated_at": "2026-04-09T10:00:00Z",
                "as_of_date": "2026-04-08",
                "window_end": "2026-04-08",
                "scene_context": {
                    "training_tool": "run_rl_training_from_schedule",
                    "trader_types": ["stable"],
                    "completed_traders": ["stable"],
                    "training_review_target": {
                        "source_boundary": "formal_training_batch_latest",
                        "source_path": "runtime_data/tmp/rl_training_batch_last.json",
                    },
                    "latest_research_training_hint": {
                        "generated_at": "2026-04-09T11:00:00Z",
                        "source_path": "runtime_data/research/distribution_r_track/distribution_r_track_isolated_training_result_readout_last.json",
                        "completed_traders": ["stable", "trend", "opportunistic", "explorer"],
                        "is_newer_than_reviewed_training": True,
                    },
                },
                "primary_cause": {"summary": "训练方向需要先补正式证据"},
                "recommendations": ["先看offline_eval", "再看promotion_evidence"],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zui.services.rl_training_data_service.list_active_training_tasks", lambda: [])

    view = build_rl_training_workspace_view_model(runtime_root=runtime_root)

    training_post_eval = view["training_post_eval_cloud_review"]
    assert training_post_eval["status"] == "ok"
    assert training_post_eval["primary_cause"] == "训练方向需要先补正式证据"
    assert training_post_eval["recommendations"] == ["先看offline_eval", "再看promotion_evidence"]
    assert training_post_eval["training_source_boundary"] == "formal_training_batch_latest"
    assert training_post_eval["training_report_path"] == "runtime_data/tmp/rl_training_batch_last.json"
    assert training_post_eval["completed_traders"] == ["stable"]
    assert training_post_eval["latest_research_training_hint"]["completed_traders"] == [
        "stable",
        "trend",
        "opportunistic",
        "explorer",
    ]


def test_build_rl_training_workspace_view_model_exposes_training_window_rows(tmp_path: Path, monkeypatch) -> None:
    runtime_root = tmp_path / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)
    (runtime_root / "trader_rl_incumbent_registry.json").write_text(
        json.dumps({"updated_at_utc": "2026-04-07T02:00:16Z", "incumbents": {}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (runtime_root / "training_history.json").write_text(
        json.dumps(
            [
                {
                    "trainer": "trader_rl_runtime",
                    "trader_type": "stable",
                    "status": "completed",
                    "timestamp": "2026-05-10T09:26:18Z",
                    "run_id": "rl_stable_demo",
                    "metadata": {
                        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
                    },
                    "metrics": {
                        "compare": {
                            "challenger_summary": {
                                "profitability_mean": 0.45,
                                "profitability_after_fee": 0.24,
                                "rolling_20d_profitability_after_fee_p50": 0.014,
                                "rolling_20d_profitability_after_fee_mean": 0.022,
                                "rolling_20d_profitability_after_fee": {"sample_count": 7},
                                "position_holding_days": {"p50": 6.0, "mean": 7.5},
                            }
                        }
                    },
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (runtime_root / "trading_plan_offline_eval_last.json").write_text(
        json.dumps(
            {
                "results": {
                    "stable__20": {
                        "candidate": {
                            "metrics": {
                                "success": True,
                                "total_return": 0.03,
                            }
                        }
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zui.services.rl_training_data_service.list_active_training_tasks", lambda: [])

    view = build_rl_training_workspace_view_model(runtime_root=runtime_root)

    row = next(item for item in view["training_window_rows"] if item["Trader"] == "stable")
    latest_row = next(item for item in view["latest_training_rows"] if item["Trader"] == "stable")
    assert latest_row["滚动20日真钱能力（中位）"] == "1.40%"
    assert latest_row["滚动20日真钱能力（均值）"] == "2.20%"
    assert row["滚动20日真钱能力（中位）"] == "1.40%"
    assert row["滚动20日真钱能力（均值）"] == "2.20%"
    assert row["最近20交易日正式离线收益"] == "3.00%"
    assert row["离线评估窗口"] == 20
    assert "近似20日窗口收益" not in row
    assert "近似窗口范围" not in row
    assert "近似窗口说明" not in row


def test_build_rl_training_workspace_view_model_exposes_manual_training_alias(tmp_path: Path, monkeypatch) -> None:
    runtime_root = tmp_path / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)
    (runtime_root / "trader_rl_incumbent_registry.json").write_text(
        json.dumps({"updated_at_utc": "2026-04-07T02:00:16Z", "incumbents": {}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (runtime_root / "training_history.json").write_text("[]", encoding="utf-8")
    (runtime_root / "tmp").mkdir(parents=True, exist_ok=True)
    (runtime_root / "tmp" / "rl_training_batch_last.json").write_text(
        json.dumps(
            {
                "status": "success",
                "started_at_utc": "2026-05-27T10:00:00Z",
                "finished_at_utc": "2026-05-27T12:00:00Z",
                "_report_path": "runtime_data/tmp/rl_training_batch_last.json",
                "results_by_trader_type": {},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zui.services.rl_training_data_service.list_active_training_tasks", lambda: [])

    view = build_rl_training_workspace_view_model(runtime_root=runtime_root)

    assert view["manual_training"]["status"] == "success"
    assert str(view["manual_training"]["report_path"]).endswith("runtime_data/tmp/rl_training_batch_last.json")
    assert "high_budget" not in view


def test_build_rl_training_workspace_view_model_prefers_formal_mainline_batch_over_evidence_latest(
    tmp_path: Path, monkeypatch
) -> None:
    runtime_root = tmp_path / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)
    (runtime_root / "trader_rl_incumbent_registry.json").write_text(
        json.dumps({"updated_at_utc": "2026-04-07T02:00:16Z", "incumbents": {}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (runtime_root / "training_history.json").write_text("[]", encoding="utf-8")
    batch_dir = runtime_root / "tmp" / "rl_training_batch"
    batch_dir.mkdir(parents=True, exist_ok=True)
    (runtime_root / "tmp" / "rl_training_batch_last.json").write_text(
        json.dumps(
            {
                "status": "finished",
                "batch_id": "evidence-batch",
                "mode": "formal",
                "results_by_trader_type": {
                    "explorer": {
                        "planned": {"meta": {"request_purpose": "explorer_same_day_current_formal_baseline_evidence"}}
                    }
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (batch_dir / "mainline.json").write_text(
        json.dumps(
            {
                "status": "finished",
                "batch_id": "mainline-batch",
                "mode": "formal",
                "results_by_trader_type": {
                    "stable": {
                        "status": "done",
                        "planned": {"meta": {"request_purpose": "periodic_scratch_challenger"}},
                        "result": {},
                    }
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zui.services.rl_training_data_service.list_active_training_tasks", lambda: [])

    view = build_rl_training_workspace_view_model(runtime_root=runtime_root)

    assert view["manual_training"]["status"] == "finished"
    assert str(view["manual_training"]["report_path"]).endswith("runtime_data/tmp/rl_training_batch/mainline.json")
