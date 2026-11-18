from pathlib import Path

import pytest

from share.contracts.model_version_contracts import (
    RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE,
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
)
from tests.fixtures.common import write_json_test_file
from zui.services.rl_training_data_service import (
    _build_incumbent_rows,
    _build_offline_eval_rows,
    _build_rl_root_cause_rows,
    _build_rl_trader_hint_rows,
    _load_latest_trader_rl_training_entries,
    build_rl_training_workspace_view_model,
)


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_mapping_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_mapping(item) for item in value]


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
        },
        {
            "results": {
                "stable__25": {
                    "trader_type": "stable",
                    "window_start": "2026-07-16",
                    "window_end": "2026-08-19",
                    "candidate": {
                        "metrics": {
                            "success": True,
                            "total_return": 0.021,
                            "sharpe_ratio": 1.25,
                            "max_drawdown": -0.041,
                            "trade_count": 12,
                        },
                        "execution_diagnostics": {
                            "cost": {"fees_total": 12.5, "turnover": 3456.0},
                            "cash_utilization": {"avg_invested_ratio": 0.42},
                        },
                    },
                    "baselines": {"index": {"metrics": {"success": True, "total_return": -0.01}}},
                }
            }
        },
    )

    stable = next(row for row in rows if row["Trader"] == "stable")
    trend = next(row for row in rows if row["Trader"] == "trend")

    assert stable["状态"] == "ready"
    assert stable["观察版本"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert stable["同窗窗口"] == "2026-07-16 -> 2026-08-19"
    assert stable["费后收益（同窗25d）"] == "2.10%"
    assert stable["最大回撤（同窗25d）"] == "-4.10%"
    assert stable["夏普（同窗25d）"] == "1.250"
    assert stable["交易次数（同窗25d）"] == 12
    assert stable["费用总额（同窗25d）"] == "12.50"
    assert stable["换手（同窗25d）"] == "3456.00"
    assert stable["平均投资比例（同窗25d）"] == "42.00%"
    assert "收益均值" not in stable
    assert "最大回撤均值" not in stable
    assert stable["训练晋级综合分（仅同trader横向比较）"] == "0.1234"
    assert trend["状态"] == "缺失"


def test_training_history_lifecycle_is_resolved_per_trader(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    write_json_test_file(
        runtime_root / "training_history.json",
        [
            {
                "trainer": "trader_rl_runtime",
                "trader_type": "trend",
                "timestamp": "2026-11-18T00:00:00Z",
                "metadata": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE},
            },
            {
                "trainer": "trader_rl_runtime",
                "trader_type": "stable",
                "timestamp": "2026-11-18T00:00:00Z",
                "metadata": {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_EXECUTION_QUANTITY_CANDIDATE},
            },
        ],
    )

    entries = _load_latest_trader_rl_training_entries(runtime_root)
    trend_meta = entries["trend"]["metadata"]
    stable_meta = entries["stable"]["metadata"]

    assert isinstance(trend_meta, dict)
    assert trend_meta["observation_schema_lifecycle"] == "formal"
    assert trend_meta["observation_schema_history_only"] is False
    assert isinstance(stable_meta, dict)
    assert stable_meta["observation_schema_lifecycle"] == "candidate"
    assert stable_meta["observation_schema_history_only"] is False

def test_build_offline_eval_rows_accepts_only_current_fair25d() -> None:
    rows = _build_offline_eval_rows(
        {
            "results": {
                "stable__20": {
                    "candidate": {"metrics": {"success": True, "total_return": 0.04, "sharpe_ratio": 1.2, "max_drawdown": -0.03, "trade_count": 8}},
                    "baselines": {"index": {"metrics": {"success": True, "total_return": 0.01}}},
                },
                "trend__25": {
                    "window_start": "2026-07-16",
                    "window_end": "2026-08-19",
                    "candidate": {
                        "metrics": {"success": True, "total_return": 0.08, "sharpe_ratio": 1.8, "max_drawdown": -0.06, "trade_count": 9},
                        "execution_diagnostics": {"cost": {"fees_total": 4.0, "turnover": 1234.0}, "cash_utilization": {"avg_invested_ratio": 0.33}},
                    },
                    "baselines": {"index": {"metrics": {"success": True, "total_return": -0.02}}},
                },
            }
        }
    )

    stable = next(row for row in rows if row["Trader"] == "stable")
    trend = next(row for row in rows if row["Trader"] == "trend")

    assert stable["同窗窗口"] == "-"
    assert stable["费后收益（同窗25d）"] == "-"
    assert trend["同窗窗口"] == "2026-07-16 -> 2026-08-19"
    assert trend["费后收益（同窗25d）"] == "8.00%"
    assert trend["指数收益（同窗25d）"] == "-2.00%"
    assert trend["相对指数（同窗25d）"] == "10.00%"
    assert trend["费用总额（同窗25d）"] == "4.00"
    assert trend["换手（同窗25d）"] == "1234.00"
    assert trend["平均投资比例（同窗25d）"] == "33.00%"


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


def test_build_rl_trader_hint_rows_labels_research_execution_source() -> None:
    rows = _build_rl_trader_hint_rows(
        {
            "by_trader": {
                "trend": {
                    "root_cause_code": "evidence_still_incomplete",
                    "execution_quality_summary": {
                        "evidence_source": "research_policy_raw_seat_local",
                    },
                    "recommended_next_focus": "先核对当前窗口，再决定是否需要第二窗口。",
                    "current_claim_boundary": "不能外推为正式收益损耗。",
                }
            }
        }
    )

    trend = next(row for row in rows if row["Trader"] == "trend")
    assert trend["执行证据来源"] == "research-only policy RAW 回放"
    assert trend["当前根因"] == "evidence_still_incomplete"
    assert trend["结论边界"] == "不能外推为正式收益损耗。"


def test_build_rl_training_workspace_view_model_ignores_retired_cloud_review(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    review_root = runtime_root / "review" / "cloud_review_scene_last"
    review_root.mkdir(parents=True, exist_ok=True)
    write_json_test_file(
        runtime_root / "trader_rl_incumbent_registry.json",
        {"updated_at_utc": "2026-04-07T02:00:16Z", "incumbents": {}},
    )
    write_json_test_file(runtime_root / "training_history.json", [])
    write_json_test_file(
        review_root / "training_post_eval.json",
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
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zui.services.rl_training_data_service.list_active_training_tasks", lambda: [])

    view = build_rl_training_workspace_view_model(runtime_root=runtime_root)

    assert "training_post_eval_cloud_review" not in view
    assert str(view["incumbent_registry_path"]).endswith("trader_rl_incumbent_registry.json")
    assert "incumbent_rows" in view
    assert "active_training_rows" in view


def test_build_rl_training_workspace_view_model_exposes_promotion_window_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)
    write_json_test_file(
        runtime_root / "trader_rl_incumbent_registry.json",
        {"updated_at_utc": "2026-04-07T02:00:16Z", "incumbents": {}},
    )
    write_json_test_file(runtime_root / "training_history.json", [])
    report_path = runtime_root / "fair25d.json"
    write_json_test_file(report_path, {"window_end": "2026-09-29", "results": {}})
    write_json_test_file(
        runtime_root / "promotion_evidence_last.json",
        {
            "window_end": "2026-08-14",
            "recommendation": {"decision": "hold", "status": "warn"},
        },
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zui.services.rl_training_data_service.list_active_training_tasks", lambda: [])
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.resolve_current_research_fair25d_evidence",
        lambda **_kwargs: {"status": "ok", "window_end": "2026-09-29", "offline_eval_report_path": str(report_path)},
    )

    view = build_rl_training_workspace_view_model(runtime_root=runtime_root)
    promotion_summary = _require_mapping(view["promotion_summary"])

    assert promotion_summary["window_end"] == "2026-08-14"
    assert promotion_summary["current_fair25d_window_end"] == "2026-09-29"


def test_build_rl_training_workspace_view_model_exposes_latest_training_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)
    write_json_test_file(
        runtime_root / "trader_rl_incumbent_registry.json",
        {"updated_at_utc": "2026-04-07T02:00:16Z", "incumbents": {}},
    )
    write_json_test_file(
        runtime_root / "training_history.json",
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
                                "position_holding_days": {"p50": 6.0, "mean": 7.5},
                            }
                        }
                    },
                }
            ],
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zui.services.rl_training_data_service.list_active_training_tasks", lambda: [])

    view = build_rl_training_workspace_view_model(runtime_root=runtime_root)

    latest_row = next(item for item in _require_mapping_rows(view["latest_training_rows"]) if item["Trader"] == "stable")
    assert "滚动20日真钱能力（中位）" not in latest_row
    assert latest_row["实际持仓中位数"] == "6.00天"
    assert "training_window_rows" not in view


def test_build_rl_training_workspace_view_model_exposes_manual_training_alias(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)
    write_json_test_file(
        runtime_root / "trader_rl_incumbent_registry.json",
        {"updated_at_utc": "2026-04-07T02:00:16Z", "incumbents": {}},
    )
    write_json_test_file(runtime_root / "training_history.json", [])
    (runtime_root / "tmp").mkdir(parents=True, exist_ok=True)
    write_json_test_file(
        runtime_root / "tmp" / "rl_training_batch_last.json",
            {
                "status": "success",
                "started_at_utc": "2026-05-27T10:00:00Z",
                "finished_at_utc": "2026-05-27T12:00:00Z",
                "_report_path": "runtime_data/tmp/rl_training_batch_last.json",
                "results_by_trader_type": {},
            },
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zui.services.rl_training_data_service.list_active_training_tasks", lambda: [])

    view = build_rl_training_workspace_view_model(runtime_root=runtime_root)

    manual_training = _require_mapping(view["manual_training"])
    assert manual_training["status"] == "success"
    assert str(manual_training["report_path"]).endswith("runtime_data/tmp/rl_training_batch_last.json")
    assert "high_budget" not in view


def test_build_rl_training_workspace_view_model_marks_stale_running_batch_without_active_task(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)
    write_json_test_file(
        runtime_root / "trader_rl_incumbent_registry.json",
        {"updated_at_utc": "2026-04-07T02:00:16Z", "incumbents": {}},
    )
    write_json_test_file(runtime_root / "training_history.json", [])
    (runtime_root / "tmp").mkdir(parents=True, exist_ok=True)
    batch_path = runtime_root / "tmp" / "rl_training_batch_last.json"
    write_json_test_file(
        batch_path,
        {
            "status": "running",
            "started_at_utc": "2026-05-27T10:00:00Z",
            "_report_path": "runtime_data/tmp/rl_training_batch_last.json",
            "results_by_trader_type": {},
        },
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zui.services.rl_training_data_service.list_active_training_tasks", lambda: [])

    view = build_rl_training_workspace_view_model(runtime_root=runtime_root)

    manual_training = _require_mapping(view["manual_training"])
    assert manual_training["status"] == "stale_running_without_active_task"
    assert manual_training["status_raw"] == "running"
    assert manual_training["status_reason"] == "running_batch_without_active_task"


def test_build_rl_training_workspace_view_model_prefers_formal_mainline_batch_over_evidence_latest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)
    write_json_test_file(
        runtime_root / "trader_rl_incumbent_registry.json",
        {"updated_at_utc": "2026-04-07T02:00:16Z", "incumbents": {}},
    )
    write_json_test_file(runtime_root / "training_history.json", [])
    batch_dir = runtime_root / "tmp" / "rl_training_batch"
    batch_dir.mkdir(parents=True, exist_ok=True)
    write_json_test_file(
        runtime_root / "tmp" / "rl_training_batch_last.json",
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
    )
    write_json_test_file(
        batch_dir / "mainline.json",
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
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zui.services.rl_training_data_service.list_active_training_tasks", lambda: [])

    view = build_rl_training_workspace_view_model(runtime_root=runtime_root)

    manual_training = _require_mapping(view["manual_training"])
    assert manual_training["status"] == "finished"
    assert str(manual_training["report_path"]).endswith("runtime_data/tmp/rl_training_batch/mainline.json")


def test_build_rl_training_workspace_ignores_explicit_smoke_latest_pointer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)
    write_json_test_file(
        runtime_root / "trader_rl_incumbent_registry.json",
        {"incumbents": {}},
    )
    write_json_test_file(runtime_root / "training_history.json", [])
    batch_dir = runtime_root / "tmp" / "rl_training_batch"
    batch_dir.mkdir(parents=True, exist_ok=True)
    write_json_test_file(
        runtime_root / "tmp" / "rl_training_batch_last.json",
        {
            "status": "finished",
            "batch_id": "smoke-batch",
            "mode": "smoke",
            "results_by_trader_type": {},
        },
    )
    write_json_test_file(
        batch_dir / "formal.json",
        {
            "status": "finished",
            "batch_id": "formal-batch",
            "mode": "formal",
            "results_by_trader_type": {},
        },
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "zui.services.rl_training_data_service.list_active_training_tasks",
        lambda: [],
    )

    view = build_rl_training_workspace_view_model(runtime_root=runtime_root)

    manual_training = _require_mapping(view["manual_training"])
    assert manual_training["status_raw"] == "finished"
    assert str(manual_training["report_path"]).endswith("runtime_data/tmp/rl_training_batch/formal.json")


def test_build_rl_training_workspace_counts_only_registry_committed_promotions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    runtime_root.mkdir(parents=True, exist_ok=True)
    write_json_test_file(runtime_root / "trader_rl_incumbent_registry.json", {"incumbents": {}})
    write_json_test_file(runtime_root / "training_history.json", [])
    write_json_test_file(
        runtime_root / "tmp" / "rl_training_batch_last.json",
        {
            "status": "finished",
            "batch_id": "formal-batch",
            "mode": "formal",
            "results_by_trader_type": {
                "stable": {
                    "status": "done",
                    "result": {
                        "registry_write_applied": False,
                        "promotion_decision": {"promoted": True},
                    },
                },
                "trend": {
                    "status": "done",
                    "result": {
                        "registry_write_applied": True,
                        "promotion_decision": {"promoted": False},
                    },
                },
                "explorer": {
                    "status": "done",
                    "result": {"promotion_decision": {"promoted": True}},
                },
            },
        },
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zui.services.rl_training_data_service.list_active_training_tasks", lambda: [])

    view = build_rl_training_workspace_view_model(runtime_root=runtime_root)

    manual_training = _require_mapping(view["manual_training"])
    assert manual_training["promoted_traders"] == ["trend"]
