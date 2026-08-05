"""
文件路径：tests/unit/test_build_model_asset_retention_index.py
文件名：test_build_model_asset_retention_index.py
文件职责：保护模型资产只读保留索引脚本的最小分类契约，避免当前正式/影子引用被误标为清理候选。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, cast

from tools.build_model_asset_retention_index import build_index


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def test_build_index_protects_current_formal_and_shadow_references(tmp_path: Path) -> None:
    current_lgbm = tmp_path / "models" / "stock_selection_lgbm_ranker" / "stable__current.pkl"
    old_lgbm = tmp_path / "models" / "stock_selection_lgbm_ranker" / "stable__old.pkl"
    current_style = tmp_path / "models" / "style_fit_shadow_supervised" / "stable__style_current.pkl"
    current_held = tmp_path / "models" / "held_action_shadow_supervised" / "stable__held_current.pkl"
    current_rl_run = tmp_path / "runtime_data" / "training_runs" / "rl_stable_20260503_010000_1"
    old_rl_runs = [
        tmp_path / "runtime_data" / "training_runs" / f"rl_stable_2026040{i}_010000_1"
        for i in range(1, 6)
    ]

    for path in (current_lgbm, old_lgbm, current_style, current_held):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("model", encoding="utf-8")
    for path in (current_rl_run, *old_rl_runs):
        path.mkdir(parents=True, exist_ok=True)
        (path / "manifest.json").write_text("{}", encoding="utf-8")
    for idx, path in enumerate(old_rl_runs, start=1):
        os.utime(path, (1000 + idx, 1000 + idx))
    os.utime(current_rl_run, (2000, 2000))

    _write_json(
        tmp_path / "runtime_data" / "stock_selector_registry__global.json",
        {
            "current": {
                "config": {
                    "lgbm_ranker_model_paths": {
                        "stable": "/app/models/stock_selection_lgbm_ranker/stable__current.pkl",
                    }
                },
                "metadata": {
                    "style_fit_shadow_artifact_path": (
                        "runtime_data/style_fit_shadow_supervised/"
                        "2026-05-03_style_fit_shadow_manifest__job.json"
                    )
                },
            }
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "style_fit_shadow_supervised" / "2026-05-03_style_fit_shadow_manifest__job.json",
        {"models": [{"model_path": "models/style_fit_shadow_supervised/stable__style_current.pkl"}]},
    )
    _write_json(
        tmp_path / "runtime_data" / "tmp" / "held_action_shadow_training_last.json",
        {
            "resolved_shadow_metadata": {
                "held_action_shadow_artifact_path": (
                    "runtime_data/held_action_shadow_supervised/"
                    "2026-05-03_held_action_shadow_manifest__job.json"
                )
            }
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "held_action_shadow_supervised" / "2026-05-03_held_action_shadow_manifest__job.json",
        {"models": [{"model_path": "models/held_action_shadow_supervised/stable__held_current.pkl"}]},
    )
    _write_json(
        tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json",
        {
            "incumbents": {
                "stable": {
                    "artifact_id": "trader_rl_stable_20260503",
                    "manifest_path": "/app/runtime_data/training_runs/rl_stable_20260503_010000_1/manifest.json",
                }
            }
        },
    )

    payload = build_index(tmp_path)

    def _status(family: str, suffix: str) -> str:
        for row in payload["families"][family]["assets"]:
            if row["path"].endswith(suffix):
                return cast(str, row["status"])
        raise AssertionError(f"missing asset ending with {suffix}")

    assert _status("stock_selection_lgbm_ranker", "stable__current.pkl") == "current_protected_reference"
    assert _status("style_fit_shadow_supervised", "stable__style_current.pkl") == "current_shadow_reference"
    assert _status("held_action_shadow_supervised", "stable__held_current.pkl") == "current_shadow_reference"
    assert _status("rl_training_runs", "rl_stable_20260503_010000_1") == "current_protected_reference"
    assert _status("rl_training_runs", "rl_stable_20260401_010000_1") == "unreferenced_cleanup_candidate"
    assert payload["facts_only"] is True
    assert payload["dry_run"] is True


def test_build_index_tracks_research_replay_inputs_referenced_by_a_training_run(tmp_path: Path) -> None:
    run_manifest = tmp_path / "runtime_data" / "training_runs" / "rl_opportunistic_demo" / "manifest.json"
    selector_snapshot = tmp_path / "runtime_data" / "research_current_selector_snapshots" / "fair25d_demo"
    account_root = tmp_path / "runtime_data" / "research_accounts" / "cash_200000_demo"
    replay_history = tmp_path / "runtime_data" / "production_aligned_replay_history__research_demo"
    generated_plans = tmp_path / "runtime_data" / "production_aligned_replay_generated_plans__research_demo"

    for path in (selector_snapshot, account_root, replay_history, generated_plans):
        path.mkdir(parents=True, exist_ok=True)

    _write_json(
        run_manifest,
        {
            "selector_snapshot_root": "runtime_data/research_current_selector_snapshots/fair25d_demo",
            "account_snapshot_root": "runtime_data/research_accounts/cash_200000_demo",
            "formal_reference_eval": {
                "history_root": "runtime_data/production_aligned_replay_history__research_demo",
                "generated_plan_root": "runtime_data/production_aligned_replay_generated_plans__research_demo",
            },
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json",
        {
            "incumbents": {
                "opportunistic": {
                    "manifest_path": "runtime_data/training_runs/rl_opportunistic_demo/manifest.json"
                }
            }
        },
    )

    payload = build_index(tmp_path)

    def _status(family: str, suffix: str) -> str:
        for row in payload["families"][family]["assets"]:
            if row["path"].endswith(suffix):
                return cast(str, row["status"])
        raise AssertionError(f"missing asset ending with {suffix}")

    assert _status("research_selector_snapshots", "fair25d_demo") == "current_protected_reference"
    assert _status("research_accounts", "cash_200000_demo") == "current_protected_reference"
    assert _status("research_replay_history", "production_aligned_replay_history__research_demo") == "current_protected_reference"
    assert _status("research_replay_generated_plans", "production_aligned_replay_generated_plans__research_demo") == "current_protected_reference"


def test_build_index_protects_current_policy_raw_fair25d_replay_closure(tmp_path: Path) -> None:
    channel = "research_current_incumbents_policy_raw_fair25d_20260804_200kacct"
    selector_snapshot = tmp_path / "runtime_data" / "research_current_selector_snapshots" / "fair25d_current"
    account_root = tmp_path / "runtime_data" / "research_accounts" / "cash_200000_current"
    replay_history = tmp_path / "runtime_data" / f"production_aligned_replay_history__{channel}"
    generated_plans = tmp_path / "runtime_data" / "production_aligned_replay_generated_plans" / "fingerprint"
    for path in (selector_snapshot, account_root, replay_history, generated_plans):
        path.mkdir(parents=True, exist_ok=True)

    last_path = tmp_path / "runtime_data" / f"production_aligned_replay_last__{channel}.json"
    _write_json(
        last_path,
        {
            "request": {
                "snapshot_root": "runtime_data/research_current_selector_snapshots/fair25d_current",
                "account_snapshot_root": "runtime_data/research_accounts/cash_200000_current",
            },
            "artifacts": {
                "history_dir": f"runtime_data/production_aligned_replay_history__{channel}",
            },
            "results": {
                "effective_plan_root": "runtime_data/production_aligned_replay_generated_plans/fingerprint",
            },
        },
    )

    payload = build_index(tmp_path)

    def _status(family: str, suffix: str) -> str:
        for row in payload["families"][family]["assets"]:
            if row["path"].endswith(suffix):
                return cast(str, row["status"])
        raise AssertionError(f"missing asset ending with {suffix}")

    assert _status("research_selector_snapshots", "fair25d_current") == "current_protected_reference"
    assert _status("research_accounts", "cash_200000_current") == "current_protected_reference"
    assert _status("research_replay_history", f"production_aligned_replay_history__{channel}") == "current_protected_reference"
    assert _status("research_replay_generated_plans", "fingerprint") == "current_protected_reference"
