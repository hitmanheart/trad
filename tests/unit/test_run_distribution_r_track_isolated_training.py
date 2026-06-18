"""
文件路径：tests/unit/test_run_distribution_r_track_isolated_training.py
文件名：test_run_distribution_r_track_isolated_training.py
文件职责：保护 `tools/run_distribution_r_track_isolated_training.py` 的最小 research-only 隔离训练入口契约。
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest

from share.contracts.model_version_contracts import RL_OBSERVATION_SCHEMA_VERSION_FORMAL
from zservices.preflight.distribution_r_track_isolated_training_runtime_service import (
    DEFAULT_OUTPUT_ROOT as DEFAULT_ISOLATED_OUTPUT_ROOT,
)
from zservices.preflight.distribution_r_track_isolated_training_spec_review_service import (
    DEFAULT_OUTPUT_ROOT as DEFAULT_RESEARCH_OUTPUT_ROOT,
)


def _load_module() -> ModuleType:
    path = Path("tools/run_distribution_r_track_isolated_training.py")
    spec = importlib.util.spec_from_file_location("run_distribution_r_track_isolated_training", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _ready_spec_review(*, output_root: str) -> dict[str, Any]:
    return {
        "status": "isolated_training_spec_ready",
        "isolated_training_spec": {
            "compare_scope": {
                "first_pass_traders": ["stable", "trend"],
                "expand_only_if_first_pass_not_clearly_negative": ["opportunistic", "explorer"],
            },
            "training_budget_draft": {
                "stage1_timesteps": 1000,
                "stage2_timesteps": 500,
                "eval_episodes": 3,
            },
            "candidate_versions": {
                "candidate_observation_schema_version_draft": "demo_distribution_risk_candidate_draft",
                "candidate_feature_set_id_draft": "distribution_risk_low_dim_v1_candidate",
            },
        },
        "runtime_artifacts": {
            "observation_runtime_last": f"{output_root}/distribution_r_track_observation_runtime_last.json",
            "manifest_last": f"{output_root}/distribution_r_track_isolated_training_manifest_last.json",
        },
        "shadow_run_preflight_readiness": {
            "status": "manual_isolated_run_approval_prereqs_ready",
            "blocking_reasons": [],
        },
    }


def _isolated_root_under(runtime_root: Path) -> Path:
    return runtime_root / DEFAULT_ISOLATED_OUTPUT_ROOT.relative_to("runtime_data")


def _research_root_under(runtime_root: Path) -> Path:
    return runtime_root / DEFAULT_RESEARCH_OUTPUT_ROOT.relative_to("runtime_data")


def _completed_manifest(*, trader_type: str) -> dict[str, Any]:
    return {
        "status": "completed",
        "feature_set_id": (
            "d1_observation_v10_3_raw_env_sector_facts__tech23__fund0__sector13__cyq4__market16__"
            "behavior5__drisk6__portfolio5__envseat_portfolio_v1__slots8__slotctx7__summary13__tb5"
        ),
        "metadata": {
            "training_mode": "scratch",
            "distribution_risk_candidate_features": {
                "enabled_requested": True,
                "enabled_effective": True,
            },
            "compare_score": 0.12,
            "compare_summary": {
                "quality_gate_passed": True,
                "status": "ready",
            },
            "promotion_decision": {
                "decision": "keep_incumbent",
                "reason": "",
                "promoted": False,
            },
            "registry_write_skipped": True,
            "registry_write_skip_reason": "registry_write_disabled",
            "registry_write_gate": {
                "allowed": False,
                "reason": "registry_write_disabled",
            },
            "serving_model_snapshots": {
                "status": "skipped",
                "reason": "registry_write_disabled",
                "trader_type": trader_type,
            },
        },
        "metrics": {
            "eval": {
                "profitability_after_fee": 0.018,
                "risk_adjusted_return_mean": 0.72,
                "max_drawdown_mean": -0.10,
                "turnover_cost_ratio": 0.0042,
            },
            "quality_gate": {
                "passed": True,
                "reasons": [],
            },
            "compare": {
                "challenger_summary": {
                    "quality_gate_passed": True,
                },
                "promotion_decision": {
                    "decision": "keep_incumbent",
                    "reason": "",
                    "promoted": False,
                },
            },
        },
    }


def test_run_distribution_r_track_isolated_training_blocks_when_preflight_not_ready(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    module = cast(Any, _load_module())
    monkeypatch.setattr(
        module,
        "generate_distribution_r_track_isolated_training_spec_review",
        lambda **kwargs: {
            "status": "isolated_training_spec_blocked",
            "shadow_run_preflight_readiness": {
                "status": "design_ready_pending_candidate_runtime",
                "blocking_reasons": ["isolated_candidate_manifest_writer_not_implemented"],
            },
        },
    )
    monkeypatch.setattr(
        module,
        "run_scheduled_trader_rl_training_job",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("blocked path should not run training")),
    )

    exit_code = module.main(["--as-of-date", "2026-05-30"])
    captured = capsys.readouterr().out

    assert exit_code == 4
    assert "distribution_r_track_isolated_training blocked" in captured
    assert "isolated_candidate_manifest_writer_not_implemented" in captured


def test_run_distribution_r_track_isolated_training_writes_report_under_isolated_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    module = cast(Any, _load_module())
    isolated_root = _isolated_root_under(tmp_path / "runtime_data")
    candidate_history_path = (
        tmp_path
        / "runtime_data"
        / "candidate_history"
        / "2026-05-30_candidate_symbols_by_trader.json"
    )
    candidate_history_path.parent.mkdir(parents=True, exist_ok=True)
    candidate_history_path.write_text(
        json.dumps(
            {
                "request": {"as_of_date": "2026-05-30", "trader_types": ["stable", "trend"]},
                "candidate_symbols_by_trader": {
                    "stable": ["AAA"],
                    "trend": ["BBB"],
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    captured_calls: list[dict[str, Any]] = []

    monkeypatch.setattr(
        module,
        "generate_distribution_r_track_isolated_training_spec_review",
        lambda **kwargs: _ready_spec_review(output_root=str(isolated_root).replace("\\", "/")),
    )
    monkeypatch.setattr(module, "best_effort_write_run_receipt", lambda **kwargs: None)

    def _fake_run(**kwargs: Any) -> dict[str, Any]:
        captured_calls.append(dict(kwargs))
        trader_type = str(kwargs["trader_type"])
        runtime_dir = Path(str(kwargs["extra_metadata"]["runtime_dir"]))
        manifest_path = runtime_dir / "training_runs" / f"rl_{trader_type}_demo" / "manifest.json"
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(_completed_manifest(trader_type=trader_type), ensure_ascii=False),
            encoding="utf-8",
        )
        return {
            "success": True,
            "run_id": f"rl_{trader_type}_demo",
            "manifest_path": manifest_path.as_posix(),
            "history_path": (runtime_dir / "training_history.json").as_posix(),
            "training_mode": "scratch",
            "promotion_decision": {"decision": "keep_incumbent"},
            "evidence_gate": {"passed": True},
            "quality_gate": {"passed": True},
        }

    monkeypatch.setattr(module, "run_scheduled_trader_rl_training_job", _fake_run)

    exit_code = module.main(
        [
            "--as-of-date",
            "2026-05-30",
            "--runtime-root",
            str(tmp_path / "runtime_data"),
            "--isolated-output-root",
            str(isolated_root),
        ]
    )
    captured = capsys.readouterr().out

    assert exit_code == 0
    assert len(captured_calls) == 2
    first_meta = captured_calls[0]["extra_metadata"]
    assert first_meta["registry_write_enabled"] is False
    assert first_meta["disable_incumbent_resolution"] is True
    assert first_meta["runtime_dir"] == isolated_root.as_posix()
    assert first_meta["observation_schema_version"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert first_meta["observation_profile"] == RL_OBSERVATION_SCHEMA_VERSION_FORMAL
    assert first_meta["enable_distribution_risk_candidate_features"] is True
    assert (
        first_meta["distribution_r_track_candidate_observation_schema_version_draft"]
        == "demo_distribution_risk_candidate_draft"
    )
    assert first_meta["candidate_snapshot_path"] == candidate_history_path.as_posix()

    last_path = isolated_root / "distribution_r_track_isolated_training_run_last.json"
    assert last_path.exists()
    payload = json.loads(last_path.read_text(encoding="utf-8"))
    assert payload["status"] == "completed"
    assert payload["model_artifact_root"] == (isolated_root / "model_artifacts").as_posix()
    assert payload["run_receipt_root"] == (isolated_root / "tmp" / "run_receipts").as_posix()
    assert payload["input_artifacts"]["candidate_snapshot_path"] == candidate_history_path.as_posix()
    assert payload["result_readout_path"].endswith(
        "distribution_r_track_isolated_training_result_readout_last.json"
    )
    assert payload["results_by_trader"]["stable"]["success"] is True
    assert payload["results_by_trader"]["trend"]["success"] is True
    readout_path = (
        _research_root_under(tmp_path / "runtime_data")
        / "distribution_r_track_isolated_training_result_readout_last.json"
    )
    spec_review_path = (
        _research_root_under(tmp_path / "runtime_data")
        / "distribution_r_track_isolated_training_spec_review_last.json"
    )
    assert spec_review_path.exists()
    assert readout_path.exists()
    readout = json.loads(readout_path.read_text(encoding="utf-8"))
    assert readout["status"] == "ready_for_manual_expansion_discussion"
    assert readout["review_summary"]["ready_for_manual_result_review"] is True
    assert "distribution_r_track_isolated_training ok" in captured
    assert f"isolated_output_root {isolated_root.as_posix()}" in captured


def test_run_distribution_r_track_isolated_training_rejects_non_first_pass_trader(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    module = cast(Any, _load_module())
    monkeypatch.setattr(
        module,
        "generate_distribution_r_track_isolated_training_spec_review",
        lambda **kwargs: _ready_spec_review(output_root=DEFAULT_ISOLATED_OUTPUT_ROOT.as_posix()),
    )

    exit_code = module.main(["--as-of-date", "2026-05-30", "--trader-types", "stable,opportunistic"])
    captured = capsys.readouterr().out

    assert exit_code == 4
    assert "expansion_scope_requires_allow_expansion" in captured


def test_run_distribution_r_track_isolated_training_supports_expansion_and_repeat_runs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    module = cast(Any, _load_module())
    isolated_root = _isolated_root_under(tmp_path / "runtime_data")
    runtime_root = tmp_path / "runtime_data"
    captured_calls: list[dict[str, Any]] = []

    monkeypatch.setattr(
        module,
        "generate_distribution_r_track_isolated_training_spec_review",
        lambda **kwargs: _ready_spec_review(output_root=isolated_root.as_posix()),
    )
    monkeypatch.setattr(module, "best_effort_write_run_receipt", lambda **kwargs: None)
    (
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_result_readout_last.json"
    ).parent.mkdir(parents=True, exist_ok=True)
    (
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_result_readout_last.json"
    ).write_text(
        json.dumps(
            {
                "review_summary": {
                    "ready_for_expansion_discussion": True,
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    def _fake_run(**kwargs: Any) -> dict[str, Any]:
        captured_calls.append(dict(kwargs))
        trader_type = str(kwargs["trader_type"])
        runtime_dir = Path(str(kwargs["extra_metadata"]["runtime_dir"]))
        seed = int(kwargs["extra_metadata"]["seed"])
        manifest_path = runtime_dir / "training_runs" / f"rl_{trader_type}_{seed}" / "manifest.json"
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(_completed_manifest(trader_type=trader_type), ensure_ascii=False),
            encoding="utf-8",
        )
        return {
            "success": True,
            "run_id": f"rl_{trader_type}_{seed}",
            "manifest_path": manifest_path.as_posix(),
            "history_path": (runtime_dir / "training_history.json").as_posix(),
            "training_mode": "scratch",
            "promotion_decision": {"decision": "keep_incumbent"},
            "evidence_gate": {"passed": True},
            "quality_gate": {"passed": True},
        }

    monkeypatch.setattr(module, "run_scheduled_trader_rl_training_job", _fake_run)

    exit_code = module.main(
        [
            "--as-of-date",
            "2026-05-30",
            "--runtime-root",
            str(runtime_root),
            "--isolated-output-root",
            str(isolated_root),
            "--trader-types",
            "stable,trend,opportunistic,explorer",
            "--allow-expansion",
            "--repeat-runs",
            "2",
            "--repeat-seed-stride",
            "7",
        ]
    )
    captured = capsys.readouterr().out

    assert exit_code == 0
    assert len(captured_calls) == 8
    seed_list = [int(item["extra_metadata"]["seed"]) for item in captured_calls if item["trader_type"] == "stable"]
    assert seed_list == [42, 49]
    payload = json.loads((isolated_root / "distribution_r_track_isolated_training_run_last.json").read_text(encoding="utf-8"))
    assert payload["expanded_scope_enabled"] is True
    assert payload["repeat_runs"] == 2
    stable = payload["results_by_trader"]["stable"]
    assert stable["repeat_runs_planned"] == 2
    assert stable["seed_list"] == [42, 49]
    assert len(stable["runs"]) == 2
    assert "distribution_r_track_isolated_training ok" in captured


def test_run_distribution_r_track_isolated_training_allows_repeat_runs_after_multi_trader_review(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    module = cast(Any, _load_module())
    isolated_root = _isolated_root_under(tmp_path / "runtime_data")
    runtime_root = tmp_path / "runtime_data"
    captured_calls: list[dict[str, Any]] = []

    monkeypatch.setattr(
        module,
        "generate_distribution_r_track_isolated_training_spec_review",
        lambda **kwargs: _ready_spec_review(output_root=isolated_root.as_posix()),
    )
    monkeypatch.setattr(module, "best_effort_write_run_receipt", lambda **kwargs: None)
    (
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_result_readout_last.json"
    ).parent.mkdir(parents=True, exist_ok=True)
    (
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_result_readout_last.json"
    ).write_text(
        json.dumps(
            {
                "status": "ready_for_manual_multi_trader_review",
                "review_summary": {
                    "review_status": "ready_for_manual_multi_trader_review",
                    "ready_for_expansion_discussion": False,
                },
                "first_pass_result_summary": {
                    "completed_traders": ["stable", "trend", "opportunistic", "explorer"],
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    def _fake_run(**kwargs: Any) -> dict[str, Any]:
        captured_calls.append(dict(kwargs))
        trader_type = str(kwargs["trader_type"])
        runtime_dir = Path(str(kwargs["extra_metadata"]["runtime_dir"]))
        seed = int(kwargs["extra_metadata"]["seed"])
        manifest_path = runtime_dir / "training_runs" / f"rl_{trader_type}_{seed}" / "manifest.json"
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(_completed_manifest(trader_type=trader_type), ensure_ascii=False),
            encoding="utf-8",
        )
        return {
            "success": True,
            "run_id": f"rl_{trader_type}_{seed}",
            "manifest_path": manifest_path.as_posix(),
            "history_path": (runtime_dir / "training_history.json").as_posix(),
            "training_mode": "scratch",
            "promotion_decision": {"decision": "keep_incumbent"},
            "evidence_gate": {"passed": True},
            "quality_gate": {"passed": True},
        }

    monkeypatch.setattr(module, "run_scheduled_trader_rl_training_job", _fake_run)

    exit_code = module.main(
        [
            "--as-of-date",
            "2026-05-30",
            "--runtime-root",
            str(runtime_root),
            "--isolated-output-root",
            str(isolated_root),
            "--trader-types",
            "stable,trend,opportunistic,explorer",
            "--allow-expansion",
            "--repeat-runs",
            "2",
        ]
    )
    captured = capsys.readouterr().out

    assert exit_code == 0
    assert len(captured_calls) == 8
    seed_list = [int(item["extra_metadata"]["seed"]) for item in captured_calls if item["trader_type"] == "stable"]
    assert seed_list == [42, 1042]
    assert "distribution_r_track_isolated_training ok" in captured


def test_run_distribution_r_track_isolated_training_allows_incremental_subset_after_multi_trader_review(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    module = cast(Any, _load_module())
    isolated_root = _isolated_root_under(tmp_path / "runtime_data")
    runtime_root = tmp_path / "runtime_data"
    captured_calls: list[dict[str, Any]] = []

    monkeypatch.setattr(
        module,
        "generate_distribution_r_track_isolated_training_spec_review",
        lambda **kwargs: _ready_spec_review(output_root=isolated_root.as_posix()),
    )
    monkeypatch.setattr(module, "best_effort_write_run_receipt", lambda **kwargs: None)
    (
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_result_readout_last.json"
    ).parent.mkdir(parents=True, exist_ok=True)
    (
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_result_readout_last.json"
    ).write_text(
        json.dumps(
            {
                "status": "ready_for_manual_multi_trader_review",
                "review_summary": {
                    "review_status": "ready_for_manual_multi_trader_review",
                    "ready_for_expansion_discussion": False,
                },
                "first_pass_result_summary": {
                    "completed_traders": ["stable", "trend", "opportunistic", "explorer"],
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    def _fake_run(**kwargs: Any) -> dict[str, Any]:
        captured_calls.append(dict(kwargs))
        trader_type = str(kwargs["trader_type"])
        runtime_dir = Path(str(kwargs["extra_metadata"]["runtime_dir"]))
        seed = int(kwargs["extra_metadata"]["seed"])
        manifest_path = runtime_dir / "training_runs" / f"rl_{trader_type}_{seed}" / "manifest.json"
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(_completed_manifest(trader_type=trader_type), ensure_ascii=False),
            encoding="utf-8",
        )
        return {
            "success": True,
            "run_id": f"rl_{trader_type}_{seed}",
            "manifest_path": manifest_path.as_posix(),
            "history_path": (runtime_dir / "training_history.json").as_posix(),
            "training_mode": "scratch",
            "promotion_decision": {"decision": "keep_incumbent"},
            "evidence_gate": {"passed": True},
            "quality_gate": {"passed": True},
        }

    monkeypatch.setattr(module, "run_scheduled_trader_rl_training_job", _fake_run)

    exit_code = module.main(
        [
            "--as-of-date",
            "2026-05-30",
            "--runtime-root",
            str(runtime_root),
            "--isolated-output-root",
            str(isolated_root),
            "--trader-types",
            "opportunistic",
            "--allow-expansion",
            "--seed",
            "1042",
        ]
    )
    captured = capsys.readouterr().out

    assert exit_code == 0
    assert len(captured_calls) == 1
    assert captured_calls[0]["trader_type"] == "opportunistic"
    assert int(captured_calls[0]["extra_metadata"]["seed"]) == 1042
    assert "distribution_r_track_isolated_training ok" in captured


def test_run_distribution_r_track_isolated_training_parallel_parent_merges_child_runs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    module = cast(Any, _load_module())
    isolated_root = _isolated_root_under(tmp_path / "runtime_data")
    runtime_root = tmp_path / "runtime_data"

    monkeypatch.setattr(
        module,
        "generate_distribution_r_track_isolated_training_spec_review",
        lambda **kwargs: _ready_spec_review(output_root=isolated_root.as_posix()),
    )
    monkeypatch.setattr(module, "best_effort_write_run_receipt", lambda **kwargs: None)
    (
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_result_readout_last.json"
    ).parent.mkdir(parents=True, exist_ok=True)
    (
        runtime_root
        / "research"
        / "distribution_r_track"
        / "distribution_r_track_isolated_training_result_readout_last.json"
    ).write_text(
        json.dumps(
            {"review_summary": {"ready_for_expansion_discussion": True}},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    def _fake_subprocess_run(command: list[str], **kwargs: Any) -> Any:
        assert "--parent-approved-scope" in command
        scope_idx = command.index("--parent-approved-scope")
        assert command[scope_idx + 1] == "expansion"
        trader_idx = command.index("--trader-types")
        trader = str(command[trader_idx + 1])
        root_idx = command.index("--isolated-output-root")
        child_root = Path(str(command[root_idx + 1]))
        manifest_path = child_root / "training_runs" / f"rl_{trader}_demo" / "manifest.json"
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(_completed_manifest(trader_type=trader), ensure_ascii=False),
            encoding="utf-8",
        )
        (child_root / "distribution_r_track_isolated_training_run_last.json").write_text(
            json.dumps(
                {
                    "status": "completed",
                    "run_id": f"child_{trader}",
                    "as_of_date": "2026-05-30",
                    "requested_traders": [trader],
                    "results_by_trader": {
                        trader: {
                            "success": True,
                            "run_id": f"rl_{trader}_demo",
                            "manifest_path": manifest_path.as_posix(),
                            "history_path": (child_root / "training_history.json").as_posix(),
                            "repeat_runs_planned": 1,
                            "repeat_seed_stride": 1000,
                            "seed_list": [42],
                            "runs": [
                                {
                                    "repeat_index": 0,
                                    "seed": 42,
                                    "success": True,
                                    "run_id": f"rl_{trader}_demo",
                                    "manifest_path": manifest_path.as_posix(),
                                    "history_path": (child_root / "training_history.json").as_posix(),
                                }
                            ],
                        }
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        class _Completed:
            returncode = 0
            stdout = "ok"
            stderr = ""

        return _Completed()

    monkeypatch.setattr(module.subprocess, "run", _fake_subprocess_run)

    exit_code = module.main(
        [
            "--as-of-date",
            "2026-05-30",
            "--runtime-root",
            str(runtime_root),
            "--isolated-output-root",
            str(isolated_root),
            "--trader-types",
            "stable,trend,opportunistic,explorer",
            "--allow-expansion",
            "--max-parallel-traders",
            "4",
        ]
    )
    captured = capsys.readouterr().out

    assert exit_code == 0
    payload = json.loads((isolated_root / "distribution_r_track_isolated_training_run_last.json").read_text(encoding="utf-8"))
    assert payload["status"] == "completed"
    assert payload["parallel_execution"]["enabled"] is True
    assert payload["parallel_execution"]["effective_max_parallel_traders"] == 4
    assert sorted(payload["results_by_trader"].keys()) == ["explorer", "opportunistic", "stable", "trend"]
    assert all(node["success"] is True for node in payload["results_by_trader"].values())
    assert "distribution_r_track_isolated_training ok" in captured
