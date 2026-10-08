"""
文件路径：tests/tools/test_rl_evaluation_p1_facts.py
文件名：test_rl_evaluation_p1_facts.py
文件职责：验证 RL 只读稳定性事实不会消费 PIT 不合规历史 manifest。
"""

from __future__ import annotations

import json
from pathlib import Path

from tools.rl_evaluation_p1_facts import build_cross_seed_consistency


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
                "metadata": {
                    "observation_schema_version": "obs-v1",
                    "feature_set_id": "features-v1",
                    "training_mode": "research_only",
                    "model_compatibility_signature": {"algo": "PPO"},
                },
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
        manifest_meta={
            "observation_schema_version": "obs-v1",
            "feature_set_id": "features-v1",
            "training_mode": "research_only",
            "model_compatibility_signature": {"algo": "PPO"},
        },
        training_runs_root=tmp_path,
    )

    assert result["status"] == "insufficient_runs"
    assert result["sample_runs"] == 1
    assert result["seed_list"] == [43]
