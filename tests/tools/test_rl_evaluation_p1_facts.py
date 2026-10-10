"""
文件路径：tests/tools/test_rl_evaluation_p1_facts.py
文件名：test_rl_evaluation_p1_facts.py
文件职责：验证 RL 只读稳定性事实不会消费 PIT 不合规历史 manifest。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools.rl_evaluation_p1_facts import build_cross_seed_consistency


def _current_metadata() -> dict[str, object]:
    return {
        "as_of_date": "2026-09-23",
        "repeat_group_id": "fixed-experiment:trend",
        "observation_schema_version": "obs-v1",
        "feature_set_id": "features-v1",
        "training_mode": "research_only",
        "model_compatibility_signature": {"algo": "PPO", "action_space_family": "continuous"},
    }


def _write_manifest(
    root: Path,
    *,
    run_id: str,
    seed: int,
    as_of_date: str,
    candidate_snapshot_as_of_date: str,
) -> None:
    run_dir = root / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "manifest.json").write_text(
        json.dumps(
            {
                "status": "completed",
                "run_id": run_id,
                "trader_type": "trend",
                "seed": seed,
                "as_of_date": as_of_date,
                "selection": {
                    "candidate_snapshot_as_of_date": candidate_snapshot_as_of_date,
                },
                "metadata": _current_metadata(),
                "metrics": {
                    "eval": {
                        "profitability_after_fee_estimate": {
                            "realistic_with_min_commission": 0.01,
                        },
                        "trade_win_rate_mean": 0.5,
                        "max_drawdown_mean": -0.1,
                    }
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def test_cross_seed_consistency_excludes_future_candidate_snapshot(tmp_path: Path) -> None:
    _write_manifest(
        tmp_path,
        run_id="invalid_future_snapshot",
        seed=42,
        as_of_date="2026-09-23",
        candidate_snapshot_as_of_date="2026-09-30",
    )
    _write_manifest(
        tmp_path,
        run_id="valid_same_day_snapshot",
        seed=43,
        as_of_date="2026-09-23",
        candidate_snapshot_as_of_date="2026-09-23",
    )

    result = build_cross_seed_consistency(
        trader="trend",
        manifest_meta=_current_metadata(),
        training_runs_root=tmp_path,
    )

    assert result["status"] == "insufficient_runs"
    assert result["sample_runs"] == 1
    assert result["seed_list"] == [43]


@pytest.mark.parametrize("invalid_field", ["group", "date", "action", "missing_metrics", "nan", "inf", "missing_candidate_date"])
def test_cross_seed_rejects_incomparable_or_incomplete_run(tmp_path: Path, invalid_field: str) -> None:
    for seed in (42, 43):
        _write_manifest(
            tmp_path,
            run_id=f"run_{seed}",
            seed=seed,
            as_of_date="2026-09-23",
            candidate_snapshot_as_of_date="2026-09-23",
        )
    invalid_path = tmp_path / "run_43" / "manifest.json"
    invalid = json.loads(invalid_path.read_text(encoding="utf-8"))
    if invalid_field == "group":
        invalid["metadata"]["repeat_group_id"] = "other-experiment:trend"
    elif invalid_field == "date":
        invalid["as_of_date"] = "2026-09-30"
        invalid["selection"]["candidate_snapshot_as_of_date"] = "2026-09-30"
    elif invalid_field == "action":
        invalid["metadata"]["model_compatibility_signature"]["action_space_family"] = "bucketed"
    elif invalid_field == "missing_metrics":
        invalid["metrics"] = {}
    elif invalid_field == "missing_candidate_date":
        invalid["selection"] = {"candidate_snapshot_path": "/app/candidate.json"}
    else:
        invalid["metrics"]["eval"]["max_drawdown_mean"] = float(invalid_field)
    invalid_path.write_text(json.dumps(invalid), encoding="utf-8")

    result = build_cross_seed_consistency(
        trader="trend", manifest_meta=_current_metadata(), training_runs_root=tmp_path,
    )

    assert result["status"] == "insufficient_runs"
    assert result["seed_list"] == [42]


def test_cross_seed_stability_requires_valid_same_group_metrics(tmp_path: Path) -> None:
    for seed in (42, 43):
        _write_manifest(
            tmp_path,
            run_id=f"run_{seed}",
            seed=seed,
            as_of_date="2026-09-23",
            candidate_snapshot_as_of_date="2026-09-23",
        )
    result = build_cross_seed_consistency(
        trader="trend", manifest_meta=_current_metadata(), training_runs_root=tmp_path,
    )

    assert result["status"] == "stable"
    assert result["sample_runs"] == 2
    assert result["metric_spread"]["profitability_after_fee_spread"] == 0.0


def test_cross_seed_missing_group_is_insufficient(tmp_path: Path) -> None:
    meta = _current_metadata()
    meta.pop("repeat_group_id")
    result = build_cross_seed_consistency(trader="trend", manifest_meta=meta, training_runs_root=tmp_path)

    assert result["status"] == "insufficient_runs"
    assert result["sample_runs"] == 0
