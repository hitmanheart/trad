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
                        "eval_profitability_after_fee_20d_equivalent": 0.0125,
                        "fixed_window_profitability_after_fee_20d": 0.0101,
                        "max_drawdown_mean": -0.082,
                    },
                }
            }
        }
    )

    stable = next(row for row in rows if row["交易员"] == "stable")
    trend = next(row for row in rows if row["交易员"] == "trend")

    assert stable["状态"] == "ready"
    assert stable["观察版本"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert stable["收益均值"] == "3.10%"
    assert stable["20交易日等效收益"] == "1.25%"
    assert stable["近似20日窗口收益"] == "1.01%"
    assert stable["近似窗口说明"] == "18-22日邻域平均（近似20日）"
    assert stable["最大回撤均值"] == "-8.20%"
    assert stable["compare_score"] == "0.1234"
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

    stable = next(row for row in rows if row["交易员"] == "stable")
    trend = next(row for row in rows if row["交易员"] == "trend")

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
                                "eval_profitability_after_fee_20d_equivalent": 0.018,
                                "eval_profitability_after_fee_20d_equivalent_base_trading_days": 365,
                                "eval_profitability_after_fee_20d_equivalent_target_trading_days": 20,
                                "fixed_window_profitability_after_fee_20d": 0.014,
                                "fixed_window_profitability_after_fee_20d_window_days": 20,
                                "recent_horizon_window_days": 120,
                                "recent_profitability_mean": 0.11,
                                "recent_profitability_after_fee": 0.06,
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

    row = next(item for item in view["training_window_rows"] if item["交易员"] == "stable")
    latest_row = next(item for item in view["latest_training_rows"] if item["交易员"] == "stable")
    assert latest_row["20交易日等效收益"] == "1.80%"
    assert latest_row["近似20日窗口收益"] == "1.40%"
    assert latest_row["近似窗口说明"] == "18-22日邻域平均（近似20日）"
    assert row["当前模型20交易日等效收益"] == "1.80%"
    assert row["等效收益基准窗口"] == 365
    assert row["近似20日窗口收益"] == "1.40%"
    assert row["近似窗口范围"] == "18-22"
    assert row["近似窗口说明"] == "18-22日邻域平均（近似20日）"
    assert row["正式离线评估20交易日收益"] == "3.00%"
    assert row["离线评估窗口"] == 20
    assert "730天收益" not in row
    assert "120天收益" not in row
    assert "长期窗口" not in row
    assert "近期窗口" not in row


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
    assert view["high_budget"]["report_path"] == view["manual_training"]["report_path"]
