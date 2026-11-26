"""
文件路径：tests/unit/test_build_model_asset_retention_index.py
文件名：test_build_model_asset_retention_index.py
文件职责：保护模型资产只读保留索引脚本的最小分类契约，避免当前正式/影子引用被误标为清理候选。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import cast

from tools.build_model_asset_retention_index import (
    _collect_training_manifest_candidate_references,
    _reference_rows_by_asset,
    build_index,
)


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def test_reference_rows_by_asset_matches_exact_and_descendant_paths() -> None:
    rows = {
        "runtime_data/training_runs/run1/manifest.json": [{"source_path": "job.json"}],
        "runtime_data/training_runs/run10/manifest.json": [{"source_path": "other.json"}],
        "models/current.pkl": [{"source_path": "registry.json"}],
    }

    indexed = _reference_rows_by_asset(
        asset_paths={
            "runtime_data/training_runs/run1",
            "runtime_data/training_runs/run10",
            "models/current.pkl",
            "models/current.pkl.backup",
        },
        references=rows,
    )

    assert indexed["runtime_data/training_runs/run1"] == rows[
        "runtime_data/training_runs/run1/manifest.json"
    ]
    assert indexed["runtime_data/training_runs/run10"] == rows[
        "runtime_data/training_runs/run10/manifest.json"
    ]
    assert indexed["models/current.pkl"] == rows["models/current.pkl"]
    assert indexed["models/current.pkl.backup"] == []


def test_candidate_references_match_overlapping_candidates_and_ignore_replay_self_reference(
    tmp_path: Path,
) -> None:
    parent = "runtime_data/research_accounts/account_demo"
    child = f"{parent}/snapshot"
    replay_root = "runtime_data/production_aligned_replay_history__demo"
    job = tmp_path / "runtime_data" / "research_runner" / "jobs" / "job.json"
    replay_report = (
        tmp_path
        / "runtime_data"
        / "production_aligned_replay_history__demo"
        / "account_demo"
        / "report.json"
    )
    _write_json(job, {"references": [parent, child]})
    _write_json(replay_report, {"replay_root": replay_root})

    references = _collect_training_manifest_candidate_references(
        project_root=tmp_path,
        candidate_paths={parent, child, replay_root},
    )

    assert references[parent] == [
        {
            "source_path": "runtime_data/research_runner/jobs/job.json",
            "source_type": "research_job_candidate_reference",
        }
    ]
    assert references[child] == [
        {
            "source_path": "runtime_data/research_runner/jobs/job.json",
            "source_type": "research_job_candidate_reference",
        }
    ]
    assert replay_root not in references


def test_build_index_protects_inputs_referenced_only_by_paired_raw_requests(tmp_path: Path) -> None:
    account_root = "runtime_data/research_accounts/old_account"
    selector_root = "runtime_data/research_current_selector_snapshots/old_selector"
    formal_run = "runtime_data/training_runs/old_formal_run"
    requests = {
        f"{formal_run}/policy_raw_compare/recheck/policy_raw_compare_request.json": {
            "account_snapshot_root": f"/app/{account_root}",
            "snapshot_root": f"{formal_run}/policy_raw_compare/local_snapshots",
        },
        "runtime_data/research/rl_training_batches/batch/trend/training_runs/run/"
        "policy_raw_compare/policy_raw_compare_request.json": {
            "snapshot_root": f"{selector_root}/selection_job",
        },
    }
    for path, payload in requests.items():
        _write_json(tmp_path / path, payload)

    for root in (account_root, selector_root, formal_run):
        directory = tmp_path / root
        directory.mkdir(parents=True, exist_ok=True)
        os.utime(directory, (1, 1))
        for index in range(3):
            (directory.parent / f"newer_{index}").mkdir()

    families = build_index(tmp_path)["families"]
    for family, path, request_path in zip(
        ("research_accounts", "research_selector_snapshots"), (account_root, selector_root), requests, strict=True,
    ):
        asset = next(row for row in families[family]["assets"] if row["path"] == path)
        assert asset["status"] == "historical_reference_rebuildable"
        assert asset["references"] == [{"source_path": request_path, "source_type": "policy_raw_compare_request"}]

    run = next(row for row in families["rl_training_runs"]["assets"] if row["path"] == formal_run)
    assert run["status"] == "unreferenced_cleanup_candidate"


def test_build_index_keeps_exact_market_env_facts_from_paired_raw_request(tmp_path: Path) -> None:
    request_path = (
        "runtime_data/training_runs/rl_trend_owner/policy_raw_compare/recheck/policy_raw_compare_request.json"
    )
    binding = {"index_symbol": "000001.SH", "model_version_id": "old_version"}
    _write_json(tmp_path / request_path, {"bound_market_env": {
        "incumbent": {"trend": binding},
        "challenger": {"trend": binding, "stable": {"status": "disabled"}},
    }})

    facts_dir = tmp_path / "runtime_data/market_env_daily_facts"
    facts_dir.mkdir(parents=True)
    referenced = "market_env_daily_facts__000001.SH__old_version.csv"
    unreferenced = "market_env_daily_facts__000300.SH__old_version.csv"
    for name in (referenced, unreferenced, *(f"newer_{index}.csv" for index in range(8))):
        (facts_dir / name).write_text("trade_date\n20260105\n", encoding="utf-8")
    for name in (referenced, unreferenced):
        os.utime(facts_dir / name, (1, 1))

    assets = build_index(tmp_path)["families"]["market_env_daily_facts"]["assets"]
    indexed = {Path(row["path"]).name: row for row in assets}
    assert indexed[referenced]["status"] == "historical_reference_rebuildable"
    assert indexed[referenced]["references"] == [
        {"source_path": request_path, "source_type": "policy_raw_compare_request"}
    ]
    assert indexed[unreferenced]["status"] == "unreferenced_cleanup_candidate"


def test_build_index_follows_paired_raw_registries_after_current_pointer_moves(
    tmp_path: Path,
) -> None:
    run_root = "runtime_data/training_runs"
    owner = f"{run_root}/rl_trend_owner"
    challenger = f"{run_root}/rl_trend_challenger"
    incumbent = f"{run_root}/rl_trend_incumbent"
    unrelated = f"{run_root}/rl_trend_unrelated"
    sidecar = f"{owner}/policy_raw_compare"
    request = f"{sidecar}/policy_raw_compare_request.json"
    challenger_registry = f"{sidecar}/challenger.json"
    incumbent_registry = f"{sidecar}/incumbent.json"
    _write_json(
        tmp_path / challenger_registry,
        {"incumbents": {
            "trend": {"manifest_path": f"{owner}/manifest.json"},
            "stable": {"manifest_path": f"{challenger}/manifest.json"},
        }},
    )
    _write_json(
        tmp_path / incumbent_registry,
        {"incumbents": {"trend": {"manifest_path": f"/app/{incumbent}/manifest.json"}}},
    )
    _write_json(
        tmp_path / sidecar / "unreferenced.json",
        {"incumbents": {"trend": {"manifest_path": f"{unrelated}/manifest.json"}}},
    )
    for run in (owner, challenger, incumbent, unrelated):
        _write_json(tmp_path / run / "manifest.json", {"status": "ready"})
        os.utime(tmp_path / run, (1, 1))
    current = f"{run_root}/rl_trend_current"
    for run in (current, f"{run_root}/rl_trend_newer_a", f"{run_root}/rl_trend_newer_b"):
        (tmp_path / run).mkdir()
    _write_json(
        tmp_path / "runtime_data/trader_rl_incumbent_registry.json",
        {"incumbents": {"trend": {"manifest_path": f"{current}/manifest.json"}}},
    )
    _write_json(
        tmp_path / request,
        {
            "trader_rl_serving_registry_override_path": challenger_registry,
            "incumbent_trader_rl_serving_registry_override_path": f"/app/{incumbent_registry}",
        },
    )

    assets = build_index(tmp_path)["families"]["rl_training_runs"]["assets"]
    by_path = {asset["path"]: asset for asset in assets}
    for run in (incumbent, challenger):
        assert by_path[run]["status"] == "historical_reference_rebuildable"
        assert {
            "source_path": request,
            "source_type": "policy_raw_compare_request",
        } in by_path[run]["references"]
    assert by_path[current]["status"] == "current_protected_reference"
    for run in (owner, unrelated):
        assert by_path[run]["status"] == "unreferenced_cleanup_candidate"


def test_build_index_protects_current_formal_and_shadow_references(tmp_path: Path) -> None:
    current_lgbm = tmp_path / "models" / "stock_selection_lgbm_ranker" / "stable__current.pkl"
    promotion_lgbm = tmp_path / "models" / "stock_selection_lgbm_ranker" / "stable__promotion.pkl"
    old_lgbm = tmp_path / "models" / "stock_selection_lgbm_ranker" / "stable__old.pkl"
    current_style = tmp_path / "models" / "style_fit_shadow_supervised" / "stable__style_current.pkl"
    current_held = tmp_path / "models" / "held_action_shadow_supervised" / "stable__held_current.pkl"
    current_rl_run = tmp_path / "runtime_data" / "training_runs" / "rl_stable_20260503_010000_1"
    old_rl_runs = [
        tmp_path / "runtime_data" / "training_runs" / f"rl_stable_2026040{i}_010000_1"
        for i in range(1, 6)
    ]

    for path in (current_lgbm, promotion_lgbm, old_lgbm, current_style, current_held):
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
            },
            "history": [
                {
                    "config": {
                        "lgbm_ranker_model_paths": {
                            "stable": "/app/models/stock_selection_lgbm_ranker/stable__old.pkl",
                        }
                    }
                }
            ],
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "stock_selector_auto_promotion_last.json",
        {"model_path": "/app/models/stock_selection_lgbm_ranker/stable__promotion.pkl"},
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
                    "summary": {
                        "historical_compare_manifest_path": (
                            "/app/runtime_data/training_runs/rl_stable_20260401_010000_1/manifest.json"
                        )
                    },
                }
            }
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json",
        {
            "runs": [
                "/app/runtime_data/training_runs/rl_stable_20260401_010000_1/manifest.json"
            ]
        },
    )

    payload = build_index(tmp_path)

    def _status(family: str, suffix: str) -> str:
        for row in payload["families"][family]["assets"]:
            if row["path"].endswith(suffix):
                return cast(str, row["status"])
        raise AssertionError(f"missing asset ending with {suffix}")

    assert _status("stock_selection_lgbm_ranker", "stable__current.pkl") == "current_protected_reference"
    assert _status("stock_selection_lgbm_ranker", "stable__promotion.pkl") == "current_protected_reference"
    assert _status("stock_selection_lgbm_ranker", "stable__old.pkl") != "current_protected_reference"
    assert _status("style_fit_shadow_supervised", "stable__style_current.pkl") == "current_shadow_reference"
    assert _status("held_action_shadow_supervised", "stable__held_current.pkl") == "current_shadow_reference"
    assert _status("rl_training_runs", "rl_stable_20260503_010000_1") == "current_protected_reference"
    assert _status("rl_training_runs", "rl_stable_20260401_010000_1") == "unreferenced_cleanup_candidate"
    assert payload["facts_only"] is True
    assert payload["dry_run"] is True


def test_build_index_keeps_training_run_history_out_of_current_closure(tmp_path: Path) -> None:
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

    assert _status("research_selector_snapshots", "fair25d_demo") == "recent_candidate"
    assert _status("research_accounts", "cash_200000_demo") == "recent_candidate"
    assert _status("research_replay_history", "production_aligned_replay_history__research_demo") == "recent_candidate"
    assert _status("research_replay_generated_plans", "production_aligned_replay_generated_plans__research_demo") == "recent_candidate"


def test_build_index_protects_market_env_facts_referenced_by_research_batch(tmp_path: Path) -> None:
    facts = (
        tmp_path
        / "runtime_data"
        / "market_env_daily_facts"
        / "market_env_daily_facts__000001.SH__model_v1.csv"
    )
    facts.parent.mkdir(parents=True, exist_ok=True)
    facts.write_text("trade_date,probability\n2026-10-18,0.5\n", encoding="utf-8")
    # Exceed recent_keep=8 so this input is a real deletion candidate until
    # its isolated research manifest is considered.
    os.utime(facts, (1000, 1000))
    for idx in range(9):
        newer = facts.parent / f"market_env_daily_facts__000001.SH__newer_{idx}.csv"
        newer.write_text("trade_date\n2026-10-26\n", encoding="utf-8")
        os.utime(newer, (2000 + idx, 2000 + idx))
    before = build_index(tmp_path)
    assert next(
        row["status"] for row in before["families"]["market_env_daily_facts"]["assets"]
        if row["path"].endswith("model_v1.csv")
    ) == "unreferenced_cleanup_candidate"
    manifest = (
        tmp_path
        / "runtime_data"
        / "research"
        / "rl_training_batches"
        / "batch_demo"
        / "stable"
        / "training_runs"
        / "rl_stable_demo"
        / "manifest.json"
    )
    _write_json(manifest, {"metadata": {"market_env_daily_facts_path": facts.relative_to(tmp_path).as_posix()}})

    payload = build_index(tmp_path)
    rows = payload["families"]["market_env_daily_facts"]["assets"]
    row = next(item for item in rows if item["path"].endswith("model_v1.csv"))

    assert row["status"] == "historical_reference_rebuildable"
    assert any(
        ref["source_path"] == manifest.relative_to(tmp_path).as_posix()
        and ref["source_type"] == "training_manifest_candidate_reference"
        for ref in row["references"]
    )


def test_build_index_protects_market_env_facts_referenced_by_market_env_manifest(tmp_path: Path) -> None:
    facts_root = tmp_path / "runtime_data" / "market_env_daily_facts"
    facts_root.mkdir(parents=True, exist_ok=True)
    old_facts = facts_root / "market_env_daily_facts__000300.SH__model_v1.csv"
    old_facts.write_text("trade_date,probability\n2026-10-04,0.5\n", encoding="utf-8")
    os.utime(old_facts, (1000, 1000))
    for idx in range(9):
        newer = facts_root / f"market_env_daily_facts__000300.SH__newer_{idx}.csv"
        newer.write_text("trade_date\n2026-10-26\n", encoding="utf-8")
        os.utime(newer, (2000 + idx, 2000 + idx))

    manifest = (
        tmp_path
        / "runtime_data"
        / "market_env_training_runs"
        / "market_env_demo"
        / "manifest.json"
    )
    _write_json(
        manifest,
        {
            "files_by_index_symbol": {
                "000300.SH": {"path": old_facts.relative_to(tmp_path).as_posix()}
            }
        },
    )

    payload = build_index(tmp_path)
    row = next(
        item
        for item in payload["families"]["market_env_daily_facts"]["assets"]
        if item["path"] == old_facts.relative_to(tmp_path).as_posix()
    )

    assert row["status"] == "historical_reference_rebuildable"
    assert any(
        ref["source_path"] == manifest.relative_to(tmp_path).as_posix()
        and ref["source_type"] == "training_manifest_candidate_reference"
        for ref in row["references"]
    )


def test_build_index_protects_current_fair25d_replay_closures(tmp_path: Path) -> None:
    channels = (
        "research_current_incumbents_fair25d_20260804_200kacct",
        "research_current_incumbents_policy_raw_fair25d_20260804_200kacct",
    )
    selector_snapshot = tmp_path / "runtime_data" / "research_current_selector_snapshots" / "fair25d_current"
    account_root = tmp_path / "runtime_data" / "research_accounts" / "cash_200000_current"
    generated_plans = tmp_path / "runtime_data" / "production_aligned_replay_generated_plans" / "fingerprint"
    replay_histories = [
        tmp_path / "runtime_data" / f"production_aligned_replay_history__{channel}"
        for channel in channels
    ]
    for path in (selector_snapshot, account_root, generated_plans, *replay_histories):
        path.mkdir(parents=True, exist_ok=True)

    for channel in channels:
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
    for channel in channels:
        assert _status("research_replay_history", f"production_aligned_replay_history__{channel}") == (
            "current_protected_reference"
        )
    assert _status("research_replay_generated_plans", "fingerprint") == "current_protected_reference"


def test_build_index_does_not_treat_non_200k_policy_raw_channel_as_current(tmp_path: Path) -> None:
    current_channel = "research_current_incumbents_policy_raw_fair25d_20260817_200kacct"
    historical_channel = "research_current_incumbents_policy_raw_fair25d_frequency_window1"
    current_snapshot = tmp_path / "runtime_data" / "research_current_selector_snapshots" / "current"
    historical_snapshot = tmp_path / "runtime_data" / "research_current_selector_snapshots" / "historical"
    current_history = tmp_path / "runtime_data" / f"production_aligned_replay_history__{current_channel}"
    historical_history = tmp_path / "runtime_data" / f"production_aligned_replay_history__{historical_channel}"
    for path in (current_snapshot, historical_snapshot, current_history, historical_history):
        path.mkdir(parents=True, exist_ok=True)

    for channel, snapshot, history in (
        (current_channel, current_snapshot, current_history),
        (historical_channel, historical_snapshot, historical_history),
    ):
        _write_json(
            tmp_path / "runtime_data" / f"production_aligned_replay_last__{channel}.json",
            {
                "request": {"snapshot_root": str(snapshot), "account_snapshot_root": "runtime_data/research_accounts/cash_200000"},
                "artifacts": {"history_dir": str(history)},
            },
        )

    payload = build_index(tmp_path)
    assets = payload["families"]["research_replay_history"]["assets"]
    status_by_name = {Path(str(row["path"])).name: row["status"] for row in assets}

    assert status_by_name[f"production_aligned_replay_history__{current_channel}"] == "current_protected_reference"
    assert status_by_name[f"production_aligned_replay_history__{historical_channel}"] == (
        "historical_reference_rebuildable"
    )


def test_build_index_protects_noncanonical_replay_pointer_targets(tmp_path: Path) -> None:
    channel = "research_budget_prelimit_demo"
    history = tmp_path / "runtime_data" / f"production_aligned_replay_history__{channel}"
    history.mkdir(parents=True, exist_ok=True)
    os.utime(history, (1000, 1000))
    for index in range(3):
        newer = tmp_path / "runtime_data" / f"production_aligned_replay_history__newer_{index}"
        newer.mkdir(parents=True, exist_ok=True)
        os.utime(newer, (2000 + index, 2000 + index))

    pointer = tmp_path / "runtime_data" / f"production_aligned_replay_runtime__{channel}.json"
    _write_json(
        pointer,
        {
            "status": "error",
            "phase": "finished",
            "report_history_dir": f"runtime_data/production_aligned_replay_history__{channel}",
            "report_last_path": f"runtime_data/production_aligned_replay_last__{channel}.json",
        },
    )

    payload = build_index(tmp_path)
    row = next(
        item
        for item in payload["families"]["research_replay_history"]["assets"]
        if item["path"] == history.relative_to(tmp_path).as_posix()
    )

    assert row["status"] == "historical_reference_rebuildable"
    assert any(
        ref["source_path"] == pointer.relative_to(tmp_path).as_posix()
        and ref["source_type"] == "replay_pointer_reference"
        for ref in row["references"]
    )


def test_build_index_protects_exact_legacy_rn_fair25d_pointer(tmp_path: Path) -> None:
    channel = "research_current_incumbents_policy_raw_fair25d_20261023_r1"
    selector_snapshot = tmp_path / "runtime_data" / "research_current_selector_snapshots" / "current"
    account_root = tmp_path / "runtime_data" / "research_accounts" / "cash_200000_current"
    history = tmp_path / "runtime_data" / f"production_aligned_replay_history__{channel}"
    for path in (selector_snapshot, account_root, history):
        path.mkdir(parents=True, exist_ok=True)

    _write_json(
        tmp_path / "runtime_data" / f"production_aligned_replay_last__{channel}.json",
        {
            "request": {
                "snapshot_root": "runtime_data/research_current_selector_snapshots/current",
                "account_snapshot_root": "runtime_data/research_accounts/cash_200000_current",
            },
            "artifacts": {"history_dir": f"runtime_data/production_aligned_replay_history__{channel}"},
        },
    )

    payload = build_index(tmp_path)
    assets = payload["families"]["research_replay_history"]["assets"]
    status_by_name = {Path(str(row["path"])).name: row["status"] for row in assets}

    assert status_by_name[f"production_aligned_replay_history__{channel}"] == "current_protected_reference"


def test_build_index_includes_legacy_single_underscore_replay_plan_roots(tmp_path: Path) -> None:
    old_roots = [
        tmp_path
        / "runtime_data"
        / f"production_aligned_replay_generated_plans_account_isolation_v{index}"
        for index in range(1, 5)
    ]
    for index, path in enumerate(old_roots, start=1):
        path.mkdir(parents=True, exist_ok=True)
        os.utime(path, (1000 + index, 1000 + index))

    payload = build_index(tmp_path)
    assets = payload["families"]["research_replay_generated_plans"]["assets"]
    status_by_name = {Path(str(row["path"])).name: row["status"] for row in assets}

    assert status_by_name["production_aligned_replay_generated_plans_account_isolation_v1"] == (
        "unreferenced_cleanup_candidate"
    )
    assert status_by_name["production_aligned_replay_generated_plans_account_isolation_v4"] == (
        "recent_candidate"
    )


def test_build_index_reverse_checks_cleanup_candidates_against_training_manifests(tmp_path: Path) -> None:
    referenced = tmp_path / "runtime_data" / "production_aligned_replay_generated_plans_referenced"
    unreferenced = tmp_path / "runtime_data" / "production_aligned_replay_generated_plans_unreferenced"
    newer = [
        tmp_path / "runtime_data" / f"production_aligned_replay_generated_plans_newer_{index}"
        for index in range(4)
    ]
    for index, path in enumerate((referenced, unreferenced, *newer), start=1):
        path.mkdir(parents=True, exist_ok=True)
        os.utime(path, (1000 + index, 1000 + index))
    _write_json(
        tmp_path / "runtime_data" / "training_runs" / "rl_stable_history" / "manifest.json",
        {
            "formal_reference_eval": {
                "generated_plan_root": (
                    "runtime_data/production_aligned_replay_generated_plans_referenced/fingerprint"
                )
            }
        },
    )

    payload = build_index(tmp_path)
    assets = payload["families"]["research_replay_generated_plans"]["assets"]
    status_by_name = {Path(str(row["path"])).name: row["status"] for row in assets}

    assert status_by_name[referenced.name] == "historical_reference_rebuildable"
    assert status_by_name[unreferenced.name] == "unreferenced_cleanup_candidate"


def test_build_index_protects_frozen_incumbents_before_a_sidecar_exists(tmp_path: Path) -> None:
    runs = tmp_path / "runtime_data" / "training_runs"
    protected = runs / "rl_explorer_prior"
    unrelated = runs / "rl_explorer_unrelated"
    batch = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    frozen = batch / "run_incumbent_registry_snapshot.json"
    source = runs / "rl_opportunistic_owner" / "manifest.json"
    _write_json(source, {"metadata": {"frozen_incumbent_registry_path": frozen.relative_to(tmp_path).as_posix()}})
    _write_json(frozen, {"incumbents": {"explorer": {"manifest_path": "/app/runtime_data/training_runs/rl_explorer_prior/manifest.json"}}})
    _write_json(batch / "unused_registry.json", {"incumbents": {"explorer": {"manifest_path": str(unrelated / "manifest.json")}}})
    for path in (protected, unrelated):
        _write_json(path / "manifest.json", {"status": "completed"})
        os.utime(path, (1000, 1000))
    for index in range(30):
        (runs / f"rl_explorer_newer_{index}").mkdir()

    rows = {row["path"]: row for row in build_index(tmp_path)["families"]["rl_training_runs"]["assets"]}
    row = rows[protected.relative_to(tmp_path).as_posix()]
    assert row["status"] == "historical_reference_rebuildable"
    assert {"source_path": source.relative_to(tmp_path).as_posix(), "source_type": "training_manifest_candidate_reference"} in row["references"]
    assert rows[unrelated.relative_to(tmp_path).as_posix()]["status"] == "unreferenced_cleanup_candidate"


def test_build_index_reverse_checks_replay_history_and_research_jobs(tmp_path: Path) -> None:
    candidate = tmp_path / "runtime_data" / "production_aligned_replay_generated_plans" / "old_plan"
    newer = [
        tmp_path / "runtime_data" / "production_aligned_replay_generated_plans" / f"newer_{index}"
        for index in range(3)
    ]
    for index, path in enumerate((candidate, *newer), start=1):
        path.mkdir(parents=True, exist_ok=True)
        os.utime(path, (1000 + index, 1000 + index))

    history_report = (
        tmp_path
        / "runtime_data"
        / "production_aligned_replay_history__research_demo"
        / "offline_eval_reports"
        / "2026-10-20_report.json"
    )
    job = tmp_path / "runtime_data" / "research_runner" / "jobs" / "job-1.json"
    plan_root = "runtime_data/production_aligned_replay_generated_plans/old_plan"
    _write_json(history_report, {"results": {"effective_plan_root": plan_root}})
    _write_json(job, {"task": {"metadata": {"research": {"plan_root": plan_root}}}})

    payload = build_index(tmp_path)
    row = next(
        item
        for item in payload["families"]["research_replay_generated_plans"]["assets"]
        if item["path"] == candidate.relative_to(tmp_path).as_posix()
    )

    assert row["status"] == "historical_reference_rebuildable"
    sources = {str(ref["source_path"]) for ref in row["references"]}
    assert (
        "runtime_data/production_aligned_replay_history__research_demo/"
        "offline_eval_reports/2026-10-20_report.json"
    ) in sources
    assert "runtime_data/research_runner/jobs/job-1.json" in sources


def test_build_index_reverse_checks_research_selector_snapshots(tmp_path: Path) -> None:
    candidate = tmp_path / "runtime_data" / "stock_selector_prequential_oos" / "old_evidence"
    newer = [
        tmp_path / "runtime_data" / "stock_selector_prequential_oos" / f"newer_{index}"
        for index in range(4)
    ]
    for index, path in enumerate((candidate, *newer), start=1):
        path.mkdir(parents=True, exist_ok=True)
        os.utime(path, (1000 + index, 1000 + index))

    snapshot = (
        tmp_path
        / "runtime_data"
        / "research"
        / "stylefit_demo"
        / "fold_01"
        / "snapshots"
        / "candidate_off"
        / "2026-07-08_stock_selection_by_trader.json"
    )
    _write_json(
        snapshot,
        {
            "replay": {
                "request_identity": {
                    "selector_manifest_path": f"{candidate.as_posix()}/manifest.json",
                    "selector_model_path": f"{candidate.as_posix()}/model.pkl",
                }
            }
        },
    )

    payload = build_index(tmp_path)
    row = next(
        item
        for item in payload["families"]["stock_selector_prequential_oos"]["assets"]
        if item["path"] == candidate.relative_to(tmp_path).as_posix()
    )

    assert row["status"] == "historical_reference_rebuildable"
    assert row["references"] == [
        {
            "source_path": snapshot.relative_to(tmp_path).as_posix(),
            "source_type": "research_selector_snapshot_reference",
        }
    ]


def test_build_index_protects_running_prequential_checkpoint(tmp_path: Path) -> None:
    candidate = tmp_path / "runtime_data" / "stock_selector_prequential_oos" / "running_evidence"
    newer = [
        tmp_path / "runtime_data" / "stock_selector_prequential_oos" / f"newer_{index}"
        for index in range(4)
    ]
    for index, path in enumerate((candidate, *newer), start=1):
        path.mkdir(parents=True, exist_ok=True)
        os.utime(path, (1000 + index, 1000 + index))
    checkpoint = candidate / "run_state__snapshot_demo.json"
    _write_json(checkpoint, {"status": "running", "evidence_id": "running_evidence"})

    payload = build_index(tmp_path)
    row = next(
        item
        for item in payload["families"]["stock_selector_prequential_oos"]["assets"]
        if item["path"] == candidate.relative_to(tmp_path).as_posix()
    )

    assert row["status"] == "historical_reference_rebuildable"
    assert row["references"] == [
        {
            "source_path": checkpoint.relative_to(tmp_path).as_posix(),
            "source_type": "running_prequential_checkpoint",
        }
    ]


def test_build_index_tracks_legacy_research_models_with_their_manifest_closure(tmp_path: Path) -> None:
    candidate = (
        tmp_path
        / "models"
        / "research"
        / "selector_short_confirmation_current_20260723_r2"
        / "candidate"
        / "stock_selection_lgbm_ranker"
        / "explorer__candidate.pkl"
    )
    unreferenced = (
        tmp_path
        / "models"
        / "research"
        / "selector_short_confirmation_current_20260723_r3"
        / "candidate"
        / "stock_selection_lgbm_ranker"
        / "explorer__candidate.pkl"
    )
    for path in (candidate, unreferenced):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"model")

    manifest = (
        tmp_path
        / "runtime_data"
        / "research"
        / "selector_short_confirmation_current_20260723_r2"
        / "runtime"
        / "stock_selection_lgbm_ranker"
        / "manifest.json"
    )
    _write_json(
        manifest,
        {"models": [{"model_path": candidate.relative_to(tmp_path).as_posix()}]},
    )

    payload = build_index(tmp_path)
    assets = payload["families"]["legacy_research_models"]["assets"]
    status_by_path = {str(row["path"]): row["status"] for row in assets}

    assert status_by_path[candidate.relative_to(tmp_path).as_posix()] == (
        "historical_reference_rebuildable"
    )
    assert status_by_path[unreferenced.relative_to(tmp_path).as_posix()] == (
        "unreferenced_cleanup_candidate"
    )
    referenced_row = next(
        row for row in assets if row["path"] == candidate.relative_to(tmp_path).as_posix()
    )
    assert referenced_row["references"] == [
        {
            "source_path": manifest.relative_to(tmp_path).as_posix(),
            "source_type": "legacy_research_manifest_reference",
        }
    ]


def test_build_index_does_not_protect_replay_history_from_its_own_report(tmp_path: Path) -> None:
    history = tmp_path / "runtime_data" / "production_aligned_replay_history__old"
    _write_json(
        history / "report.json",
        {"artifacts": {"history_dir": history.relative_to(tmp_path).as_posix()}},
    )
    os.utime(history, (1000, 1000))
    for index in range(3):
        newer = tmp_path / "runtime_data" / f"production_aligned_replay_history__newer_{index}"
        newer.mkdir(parents=True)
        os.utime(newer, (2000 + index, 2000 + index))

    payload = build_index(tmp_path)
    row = next(
        item
        for item in payload["families"]["research_replay_history"]["assets"]
        if item["path"] == history.relative_to(tmp_path).as_posix()
    )

    assert row["status"] == "unreferenced_cleanup_candidate"
    assert row["references"] == []


def test_build_index_consumes_top_level_market_and_sector_training_histories(tmp_path: Path) -> None:
    market_run = tmp_path / "runtime_data" / "market_env_training_runs" / "market_env_20260829_194000_082991_1"
    market_model = tmp_path / "models" / "registry" / "models" / "kmeans_transformer_20260829_034000_demo.pkl"
    sector_run = tmp_path / "runtime_data" / "sector_env_training_runs" / "sector_env_calibration_20260829_194036_160150_1"
    for path in (market_run, sector_run):
        path.mkdir(parents=True, exist_ok=True)
        (path / "manifest.json").write_text("{}", encoding="utf-8")
    market_model.parent.mkdir(parents=True, exist_ok=True)
    market_model.write_text("model", encoding="utf-8")

    _write_json(
        tmp_path / "runtime_data" / "market_env_training_history.json",
        [
            {
                "job_id": market_run.name,
                "model_path": f"models/registry/models/{market_model.name}",
                "run_dir": f"runtime_data/market_env_training_runs/{market_run.name}",
            }
        ],
    )
    _write_json(
        tmp_path / "runtime_data" / "sector_env_training_history.json",
        [{"model_version_id": sector_run.name}],
    )

    payload = build_index(tmp_path)
    status_by_path = {
        str(row["path"]): row["status"]
        for family in ("market_env_registry_models", "market_env_training_runs", "sector_env_training_runs")
        for row in payload["families"][family]["assets"]
    }

    assert status_by_path["models/registry/models/" + market_model.name] == "historical_reference_rebuildable"
    assert status_by_path["runtime_data/market_env_training_runs/" + market_run.name] == "historical_reference_rebuildable"
    assert status_by_path["runtime_data/sector_env_training_runs/" + sector_run.name] == "historical_reference_rebuildable"
