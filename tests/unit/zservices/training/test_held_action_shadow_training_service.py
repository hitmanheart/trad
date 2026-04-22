"""
文件路径：tests/unit/zservices/training/test_held_action_shadow_training_service.py
文件名：test_held_action_shadow_training_service.py
文件职责：
- 验证监督式 `held_action_score shadow` 能基于归档/official 样本训练最小模型；
- 验证训练失败时会保留上一版成功 shadow 元数据，避免读板消费者失明。
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from zservices.training.held_action_shadow_training_service import (
    discover_default_reports_roots,
    train_held_action_shadow_supervised,
)


def _fake_report(as_of_date: str, trader_type: str, symbol: str, action_hint: str) -> dict:
    return {
        "status": "ok",
        "per_trader": {
            trader_type: {
                "actions": [
                    {
                        "symbol": symbol,
                        "action_hint": action_hint,
                        "confidence_0_1": 0.7,
                        "urgency_0_1": 0.4,
                        "snapshot_metrics": {
                            "current_position_ratio": 0.15,
                            "avg_cost": 10.0,
                            "sellable_shares": 1000.0,
                            "style_metrics": {"trend_strength": 0.2, "repair_bias": 0.1},
                        },
                    }
                ]
            }
        },
    }


def test_train_held_action_shadow_supervised_trains_models_and_writes_manifest(tmp_path, monkeypatch) -> None:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    reports_root = tmp_path / "reports" / "trader_plans"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    for day in range(1, 31):
        (reports_root / f"2026-03-{day:02d}").mkdir(parents=True, exist_ok=True)

    def _fake_generate(**kwargs):  # noqa: ANN003
        assert kwargs["evidence_mode"] == "diagnostic"
        as_of_date = str(kwargs["as_of_date"])
        if int(as_of_date[-2:]) % 2 == 0:
            return {
                "per_trader": {
                    "trend": _fake_report(as_of_date, "trend", f"600{as_of_date[-2:]}.SH", "keep")["per_trader"]["trend"],
                    "explorer": _fake_report(as_of_date, "explorer", f"300{as_of_date[-2:]}.SZ", "exit")["per_trader"]["explorer"],
                }
            }
        return {
            "per_trader": {
                "trend": _fake_report(as_of_date, "trend", f"600{as_of_date[-2:]}.SH", "reduce")["per_trader"]["trend"],
                "explorer": _fake_report(as_of_date, "explorer", f"300{as_of_date[-2:]}.SZ", "keep")["per_trader"]["explorer"],
            }
        }

    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.generate_held_action_score_report",
        _fake_generate,
    )
    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.load_ohlcv_df_for_shadow",
        lambda **kwargs: pd.DataFrame(
            {
                "close": [10 + i * 0.05 for i in range(80)],
                "high": [10.2 + i * 0.05 for i in range(80)],
                "low": [9.8 + i * 0.05 for i in range(80)],
                "volume": [1000 + i * 10 for i in range(80)],
                "amount": [5000 + i * 30 for i in range(80)],
            },
            index=pd.date_range("2026-01-01", periods=80, freq="B"),
        ),
    )

    result = train_held_action_shadow_supervised(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        reports_roots=[reports_root],
        job_id="held_shadow_job_demo",
        selected_traders=["trend", "explorer"],
        sample_window_months=18,
        min_train_rows_per_trader=8,
    )

    assert result["success"] is True
    assert result["status"] == "supervised_shadow_trained"
    meta = result["resolved_shadow_metadata"]
    assert meta["held_action_source_mode"] == "supervised_shadow"
    assert meta["held_action_shadow_version_id"] == "supervised_shadow::held_shadow_job_demo"
    artifact_path = runtime_dir / meta["held_action_shadow_artifact_path"].replace("runtime_data/", "", 1)
    assert artifact_path.exists()
    artifact_payload = json.loads(artifact_path.read_text(encoding="utf-8"))
    assert artifact_payload["label_version"] == "held_action_shadow_label_hold_quality_v1"
    assert any(item["trader_type"] == "trend" and item["success"] for item in result["models"])
    assert any(item["trader_type"] == "explorer" and item["success"] for item in result["models"])
    assert (runtime_dir / "tmp" / "held_action_shadow_training_last.json").exists()


def test_train_held_action_shadow_supervised_unifies_four_traders_with_readiness(tmp_path, monkeypatch) -> None:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    reports_root = tmp_path / "reports" / "trader_plans"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    for day in range(1, 21):
        (reports_root / f"2026-03-{day:02d}").mkdir(parents=True, exist_ok=True)

    def _fake_generate(**kwargs):  # noqa: ANN003
        assert kwargs["evidence_mode"] == "diagnostic"
        as_of_date = str(kwargs["as_of_date"])
        return {
            "per_trader": {
                "trend": _fake_report(as_of_date, "trend", f"600{as_of_date[-2:]}.SH", "keep")["per_trader"]["trend"],
                "explorer": _fake_report(as_of_date, "explorer", f"300{as_of_date[-2:]}.SZ", "exit")["per_trader"]["explorer"],
                "stable": {"actions": []},
                "opportunistic": {"actions": []},
            }
        }

    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.generate_held_action_score_report",
        _fake_generate,
    )
    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.load_ohlcv_df_for_shadow",
        lambda **kwargs: pd.DataFrame(
            {
                "close": [10 + i * 0.05 for i in range(80)],
                "high": [10.2 + i * 0.05 for i in range(80)],
                "low": [9.8 + i * 0.05 for i in range(80)],
                "volume": [1000 + i * 10 for i in range(80)],
                "amount": [5000 + i * 30 for i in range(80)],
            },
            index=pd.date_range("2026-01-01", periods=80, freq="B"),
        ),
    )

    result = train_held_action_shadow_supervised(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        reports_roots=[reports_root],
        job_id="held_shadow_job_all4",
        min_train_rows_per_trader=8,
    )

    assert result["success"] is True
    readiness = result["model_readiness_by_trader"]
    assert readiness["trend"] == "trained"
    assert readiness["explorer"] == "trained"
    assert readiness["stable"] == "insufficient_samples"
    assert readiness["opportunistic"] == "insufficient_samples"
    artifact_path = runtime_dir / result["resolved_shadow_metadata"]["held_action_shadow_artifact_path"].replace("runtime_data/", "", 1)
    artifact_payload = json.loads(artifact_path.read_text(encoding="utf-8"))
    assert artifact_payload["model_readiness_by_trader"]["stable"] == "insufficient_samples"
    assert artifact_payload["model_readiness_by_trader"]["trend"] == "trained"


def test_train_held_action_shadow_supervised_keeps_previous_metadata_on_failure(tmp_path, monkeypatch) -> None:
    runtime_dir = tmp_path / "runtime_data"
    model_dir = tmp_path / "models"
    reports_root = tmp_path / "reports" / "trader_plans"
    runtime_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    (reports_root / "2026-03-01").mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(
        "zservices.training.held_action_shadow_training_service.generate_held_action_score_report",
        lambda **kwargs: {"per_trader": {"trend": {"actions": []}}},
    )

    result = train_held_action_shadow_supervised(
        runtime_dir=runtime_dir,
        model_dir=model_dir,
        reports_roots=[reports_root],
        job_id="held_shadow_job_fail",
        selected_traders=["trend"],
        min_train_rows_per_trader=4,
        previous_training_metadata={
            "held_action_shadow_version_id": "supervised_shadow::prev_held",
            "held_action_shadow_label_version": "held_action_shadow_label_hold_quality_v1",
            "held_action_shadow_artifact_path": "runtime_data/held_action_shadow_supervised/prev.json",
            "held_action_shadow_trained_at": "2026-04-19T10:00:00+08:00",
        },
    )

    assert result["success"] is False
    assert result["status"] == "stale_previous_version_kept"
    meta = result["resolved_shadow_metadata"]
    assert meta["held_action_shadow_version_id"] == "supervised_shadow::prev_held"


def test_discover_default_reports_roots_includes_production_aligned_replay_plan_root(tmp_path) -> None:
    repo_root = tmp_path / "repo"
    runtime_dir = repo_root / "runtime_data"
    official = repo_root / "reports" / "trader_plans"
    replay_root = repo_root / "runtime_data" / "production_aligned_replay_generated_plans" / "demo_run"
    official.mkdir(parents=True, exist_ok=True)
    replay_root.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "production_aligned_replay_history").mkdir(parents=True, exist_ok=True)
    (runtime_dir / "production_aligned_replay_last.json").write_text(
        json.dumps(
            {
                "request": {
                    "account_snapshot_root": "runtime_data/held_action_replay_sandboxes/demo/accounting/account_snapshot_history"
                },
                "results": {"effective_plan_root": "runtime_data/production_aligned_replay_generated_plans/demo_run"},
            }
        ),
        encoding="utf-8",
    )

    roots = discover_default_reports_roots(repo_root=repo_root, runtime_dir=runtime_dir)

    assert official in roots
    assert replay_root in roots
