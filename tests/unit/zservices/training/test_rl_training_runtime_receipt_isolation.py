"""
文件路径：tests/unit/zservices/training/test_rl_training_runtime_receipt_isolation.py
文件名：test_rl_training_runtime_receipt_isolation.py
文件职责：验证 RL 训练回执跟随隔离 runtime_dir，不污染正式 runtime_data。
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from zservices.training.rl_training_runtime_finalize_helpers import (
    _finalize_completed_training_run,
)
from zservices.training.rl_training_runtime_run_context_helpers import (
    initialize_training_run_context,
)


def test_initialize_receipt_follows_runtime_dir(tmp_path: Path) -> None:
    calls: list[dict[str, object]] = []

    def build_progress_helpers(**_kwargs: object) -> dict[str, object]:
        return {
            "write_progress": lambda *_args, **_inner: None,
            "record_timing": lambda *_args, **_inner: None,
            "set_timing_segment": lambda *_args, **_inner: None,
            "append_vector_env_note": lambda *_args, **_inner: None,
            "record_vector_env_stage": lambda *_args, **_inner: None,
        }

    def write_receipt(**kwargs: object) -> None:
        calls.append(dict(kwargs))

    runtime_dir = tmp_path / "isolated-runtime"
    initialize_training_run_context(
        meta={},
        runtime_dir=runtime_dir,
        run_dir=runtime_dir / "training_runs" / "run-1",
        run_id="run-1",
        trader_type="stable",
        as_of_date="2026-09-11",
        window_days=25,
        env_family="formal",
        action_space_family="formal",
        started_at="2026-09-12T00:00:00Z",
        seed=1,
        device="cpu",
        disable_dynamic_risk_scaling=False,
        stage1_steps=1,
        stage2_steps=1,
        eval_episodes=1,
        enable_fundamental_requested=False,
        enable_fundamental_effective=False,
        enable_market_env_features_requested=False,
        enable_market_env_features_effective=False,
        enable_market_env_probe_features_requested=False,
        enable_market_env_probe_features_effective=False,
        enable_market_env_raw_facts_requested=False,
        enable_market_env_raw_facts_effective=False,
        enable_market_env_raw_breadth_requested=False,
        enable_market_env_raw_breadth_effective=False,
        vector_env_config={},
        build_training_runtime_progress_helpers_fn=build_progress_helpers,
        best_effort_write_run_receipt_fn=write_receipt,
        build_run_receipt_start_payload_fn=lambda **_kwargs: {},
        build_initial_progress_payload_fn=lambda **_kwargs: {},
    )

    assert calls[0]["root_dir"] == str(runtime_dir / "tmp" / "run_receipts")


def test_finalize_receipt_follows_run_runtime_dir(tmp_path: Path) -> None:
    calls: list[dict[str, object]] = []

    def write_receipt(**kwargs: object) -> None:
        calls.append(dict(kwargs))

    runtime_dir = tmp_path / "isolated-runtime"
    run_dir = runtime_dir / "training_runs" / "run-1"
    manifest = SimpleNamespace(
        status="completed",
        finished_at_utc="2026-09-12T00:01:00Z",
        metadata={},
    )
    result = _finalize_completed_training_run(
        manifest=manifest,
        runtime_metadata={},
        started_at_dt=datetime(2026, 9, 12, tzinfo=timezone.utc),
        started_at_utc="2026-09-12T00:00:00Z",
        run_id="run-1",
        trader_type="stable",
        window_days=25,
        as_of_date="2026-09-11",
        run_dir=run_dir,
        manifest_path=run_dir / "manifest.json",
        history_path=runtime_dir / "training_history.json",
        artifact_id="artifact-1",
        eval_metrics={},
        evidence_gate={},
        promotion_decision={},
        bootstrap_incumbent_decision={},
        selection_fact=None,
        receipt_id="receipt-1",
        progress_path=None,
        write_progress=lambda *_args, **_kwargs: None,
        stage1_steps=1,
        stage2_steps=1,
        eval_episodes=1,
        quality_passed=True,
        write_manifest_fn=lambda **_kwargs: None,
        build_completed_history_entry_from_context_fn=lambda **_kwargs: {},
        append_history_fn=lambda **_kwargs: None,
        resolve_training_finish_timing_fn=lambda **_kwargs: (
            "2026-09-12T00:01:00Z",
            60,
        ),
        best_effort_write_run_receipt_fn=write_receipt,
        build_run_receipt_finish_payload_fn=lambda **_kwargs: {},
        build_training_progress_finish_payload_fn=lambda **_kwargs: {},
        build_completed_training_result_payload_fn=lambda **_kwargs: {
            "success": True,
        },
        build_completed_training_history_entry_fn=lambda **_kwargs: {},
        registry_write_applied=True,
    )

    assert result["success"] is True
    assert calls[0]["root_dir"] == str(runtime_dir / "tmp" / "run_receipts")
