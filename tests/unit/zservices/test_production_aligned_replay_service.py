"""
文件路径：tests/unit/zservices/test_production_aligned_replay_service.py
文件名：test_production_aligned_replay_service.py
文件职责：
- 验证生产对齐回放外壳的最小契约：
  - 有完整历史计划时，能选择正确 window_end 做回放；
  - 允许补缺口时，会先走正式计划补齐再按周回放；
  - 不允许补缺口时，必须显式报错，不能静默给出误导性结果。
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
from tests.unit.zservices.market_env_training_runtime_test_helpers import install_market_env_test_calendar
from tests.unit.zservices.production_aligned_replay_test_helpers import (
    write_plan_file,
    write_valid_account_snapshots as _write_valid_account_snapshots,
)


def _require_json_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    result: dict[str, object] = {}
    for key, item in value.items():
        assert isinstance(key, str)
        result[key] = item
    return result


@pytest.mark.parametrize("target", ["selector_manifest", "selector_model", "rl_manifest", "rl_model", "rl_metadata"])
@pytest.mark.parametrize("change", ["unchanged", "same_stat", "missing", "missing_path"])
def test_frozen_incumbent_file_identity_rechecks_actual_content(
    tmp_path: Path, target: str, change: str,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    identities: dict[str, dict[str, object]] = {}
    paths: dict[str, Path] = {}
    for name in ("selector_manifest", "selector_model", "rl_manifest", "rl_model", "rl_metadata"):
        path = tmp_path / name
        path.write_bytes(b"original")
        paths[name] = path
        identities[name] = svc._file_content_identity(path)
    snapshot = {
        "stock_selector": {
            "status": "ok", "model_paths": {"stable": str(paths["selector_model"])},
            "manifest_content_identity": identities["selector_manifest"],
            "model_content_identities_by_trader": {"stable": identities["selector_model"]},
        },
        "rl_incumbents": {"status": "ok", "by_trader": {"stable": {
            "artifact_id": "stable", "run_id": "run", "manifest_path": str(paths["rl_manifest"]),
            "signature_digest": "signature", "manifest_content_identity": identities["rl_manifest"],
            "model_content_identity": identities["rl_model"],
            "metadata_content_identity": identities["rl_metadata"],
        }}},
    }
    frozen = json.dumps(snapshot, sort_keys=True)
    path = paths[target]
    if change == "same_stat":
        stat = path.stat()
        path.write_bytes(b"modified")
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        assert path.stat().st_size == stat.st_size
        assert path.stat().st_mtime_ns == stat.st_mtime_ns
    elif change == "missing":
        path.unlink()
    elif change == "missing_path":
        identities[target].pop("path")
        frozen = json.dumps(snapshot, sort_keys=True)
    for _ in range(2):
        issues = svc._validate_current_incumbents(snapshot)
        assert bool(issues) == (change != "unchanged")
        assert json.dumps(snapshot, sort_keys=True) == frozen


def test_challenger_snapshot_keeps_model_bytes_strict_and_allows_run_summary_updates(
    tmp_path: Path,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    paths = {name: tmp_path / name for name in ("manifest", "model", "metadata", "selector")}
    paths["model"].write_bytes(b"frozen model")
    paths["selector"].write_text("{}", encoding="utf-8")
    paths["manifest"].write_text(
        json.dumps({
            "run_id": "candidate-run",
            "trader_type": "stable",
            "as_of_date": "2026-10-26",
            "stages": {"artifact": {"artifact_id": "candidate"}},
        }),
        encoding="utf-8",
    )
    paths["metadata"].write_text(
        json.dumps({
            "model_id": "candidate",
            "run_id": "candidate-run",
            "trader_type": "stable",
            "as_of_date": "2026-10-26",
        }),
        encoding="utf-8",
    )
    snapshot = {
        "paired_lane": "challenger",
        "challenger_trader_type": "stable",
        "stock_selector": {
            "status": "ok",
            "model_paths": {},
            "manifest_path": str(paths["selector"]),
            "manifest_content_identity": svc._file_content_identity(paths["selector"]),
        },
        "rl_incumbents": {
            "status": "ok",
            "by_trader": {
                "stable": {
                    "artifact_id": "candidate",
                    "trader_type": "stable",
                    "run_id": "candidate-run",
                    "as_of_date": "2026-10-26",
                    "manifest_path": str(paths["manifest"]),
                    "signature_digest": "signature",
                    "manifest_content_identity": svc._file_content_identity(paths["manifest"]),
                    "model_content_identity": svc._file_content_identity(paths["model"]),
                    "metadata_content_identity": svc._file_content_identity(paths["metadata"]),
                }
            },
        },
    }

    manifest = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    manifest["policy_raw_compare"] = {"status": "completed"}
    paths["manifest"].write_text(json.dumps(manifest), encoding="utf-8")
    metadata = json.loads(paths["metadata"].read_text(encoding="utf-8"))
    metadata["policy_raw_compare"] = {"status": "completed"}
    paths["metadata"].write_text(json.dumps(metadata), encoding="utf-8")
    assert svc._validate_current_incumbents(snapshot) == []

    manifest["stages"]["artifact"]["artifact_id"] = "different-candidate"
    paths["manifest"].write_text(json.dumps(manifest), encoding="utf-8")
    assert "rl_incumbent_manifest_identity:stable:mismatch" in svc._validate_current_incumbents(snapshot)
    manifest["stages"]["artifact"]["artifact_id"] = "candidate"
    paths["manifest"].write_text(json.dumps(manifest), encoding="utf-8")

    paths["model"].write_bytes(b"changed model bytes")
    assert "rl_incumbent_content_identity:stable:model_content_identity:content_changed" in (
        svc._validate_current_incumbents(snapshot)
    )


@pytest.mark.parametrize("use_resume", [False, True])
@pytest.mark.parametrize("mode", ["dry_run", "prepare_only", "evaluation"])
@pytest.mark.parametrize("when", ["unchanged", "before", "during", "redirect_before", "registry_during", "signature_before", "run_before", "interrupt", "base_interruption", "unexpected", "partial"])
def test_replay_execution_rechecks_frozen_files_before_accepting_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str, when: str, use_resume: bool,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    base = tmp_path / "artifacts"
    (base / "models").mkdir(parents=True)
    (base / "metadata").mkdir()
    source = base / "models/stable.zip"
    source.write_bytes(b"original")
    identity = svc._file_content_identity(source)
    signature = {"observation_schema_version": "test"}
    signature_digest = hashlib.sha256(json.dumps(signature, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}", encoding="utf-8")
    metadata = base / "metadata/stable.json"
    metadata.write_text("{}", encoding="utf-8")
    snapshot = {
        "stock_selector": {"status": "ok", "version_id": "test-selector",
            "model_paths": {"stable": str(source)}, "manifest_content_identity": identity,
            "model_content_identities_by_trader": {"stable": identity}},
        "rl_incumbents": {"status": "ok", "by_trader": {"stable": {
            "artifact_id": "stable", "run_id": "run", "manifest_path": str(manifest),
            "signature_digest": signature_digest, "manifest_content_identity": svc._file_content_identity(manifest),
            "model_content_identity": identity, "metadata_content_identity": svc._file_content_identity(metadata),
        }}},
    }
    override = tmp_path / "override.json"
    override.write_text(json.dumps(snapshot), encoding="utf-8")
    registry = tmp_path / "registry.json"
    registry.write_text(json.dumps({"incumbents": {"stable": {
        "artifact_id": "stable", "manifest_path": str(manifest),
        "model_artifact_store_base_dir": str(base), "run_id": "run", "signature": signature,
    }}}), encoding="utf-8")
    if when == "redirect_before":
        wrong_base = tmp_path / "other_artifacts"
        (wrong_base / "models").mkdir(parents=True)
        (wrong_base / "metadata").mkdir()
        (wrong_base / "models/stable.zip").write_bytes(b"another!")
        (wrong_base / "metadata/stable.json").write_text("{}", encoding="utf-8")
        registry_payload = json.loads(registry.read_text(encoding="utf-8"))
        registry_payload["incumbents"]["stable"]["model_artifact_store_base_dir"] = str(wrong_base)
        registry.write_text(json.dumps(registry_payload), encoding="utf-8")
    if when in {"signature_before", "run_before"}:
        payload = json.loads(registry.read_text(encoding="utf-8"))
        if when == "signature_before":
            payload["incumbents"]["stable"]["signature"]["observation_schema_version"] = "other"
        else:
            payload["incumbents"]["stable"]["run_id"] = "other-run"
        registry.write_text(json.dumps(payload), encoding="utf-8")
    day = "2026-01-05"
    trading_days = [day, "2026-01-06"] if when == "partial" else [day]
    snapshots = tmp_path / "snapshots"
    snapshots.mkdir()
    for snapshot_day in trading_days:
        (snapshots / f"{snapshot_day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    write_valid_account_snapshots(tmp_path, trading_days)
    monkeypatch.setattr(svc, "get_calendar_service", lambda: SimpleNamespace(
        get_trading_days=lambda **kwargs: SimpleNamespace(trading_days=trading_days, error_message=None),
    ))
    monkeypatch.setattr(svc, "_load_replay_generation_base_config", lambda: svc.TradingPlanGenerationConfig())
    monkeypatch.setattr(svc, "_freeze_shared_execution_conditions", lambda **kwargs: ({"status": "unavailable"}, {}))
    monkeypatch.setattr(svc, "_validate_current_selector_snapshot_root", lambda **kwargs: {"status": "ok"})
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "status.json")
    calls: list[str] = []
    states: list[dict[str, object]] = []
    monkeypatch.setattr(svc, "_write_runtime_state", lambda state: states.append(dict(state)))
    original_coverage = svc._inspect_plan_coverage

    def mutate() -> None:
        if when == "registry_during":
            payload = json.loads(registry.read_text(encoding="utf-8"))
            payload["marker"] = "changed-during-run"
            registry.write_text(json.dumps(payload), encoding="utf-8")
        else:
            source.write_bytes(b"modified")

    def coverage(**kwargs: object) -> dict[str, object]:
        root = Path(str(kwargs["plan_root"]))
        write_plan_file(root, day, "stable")
        if when == "partial":
            return original_coverage(**kwargs)
        if when == "interrupt":
            raise KeyboardInterrupt
        if when == "base_interruption":
            raise GeneratorExit
        if mode == "dry_run" and when in {"during", "registry_during"}:
            mutate()
        return original_coverage(**kwargs)

    def rebuild(**kwargs: object) -> dict[str, object]:
        calls.append("rebuild")
        if mode == "prepare_only" and when in {"during", "registry_during"}:
            mutate()
        return {"status": "ok", "errors": 0}

    def evaluate(**kwargs: object) -> dict[str, object]:
        calls.append("evaluate")
        if mode == "evaluation" and when in {"during", "registry_during"}:
            mutate()
        return {"status": "ok", "artifacts": {}}

    monkeypatch.setattr(svc, "_inspect_plan_coverage", coverage)
    monkeypatch.setattr(svc, "_rebuild_all_plans_with_current_incumbents", rebuild)
    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", evaluate)
    if when == "unexpected":
        monkeypatch.setattr(
            svc,
            "_write_report_artifacts",
            lambda **_kwargs: (_ for _ in ()).throw(IndexError("unexpected replay failure")),
        )
    if when == "before":
        source.write_bytes(b"modified")
    replay_kwargs = {
        "start_date": day, "end_date": day, "trader_types": ["stable"], "horizons": [10],
        "replay_mode": "rebuild_all_with_current_incumbents", "alignment_mode": "formal-current",
        "snapshot_root": str(snapshots), "account_snapshot_root": str(tmp_path / "accounting"),
        "generated_plan_root_base": str(tmp_path / "plans"), "runtime_channel": "research_file_drift",
        "current_incumbents_snapshot_override_path": str(override), "use_resume": use_resume,
        "trader_rl_serving_registry_override_path": str(registry),
        "dry_run": mode == "dry_run", "prepare_only": mode == "prepare_only", "write_reports": False,
    }
    if when == "interrupt":
        with pytest.raises(KeyboardInterrupt):
            svc.generate_production_aligned_replay_report(**replay_kwargs)
        assert states[-1]["status"] == "interrupted"
        assert states[-1]["result_status"] == "interrupted"
        assert states[-1]["phase"] == "interrupted"
        lock = svc.try_acquire_process_lock(path=str(tmp_path / "replay.lock"))
        assert lock is not None
        lock.release()
        return

    if when == "base_interruption":
        with pytest.raises(GeneratorExit):
            svc.generate_production_aligned_replay_report(**replay_kwargs)
        assert states[-1]["status"] == "interrupted"
        assert states[-1]["result_status"] == "interrupted"
        assert states[-1]["result_reason"] == "replay_aborted:GeneratorExit"
        assert states[-1]["phase"] == "interrupted"
        lock = svc.try_acquire_process_lock(path=str(tmp_path / "replay.lock"))
        assert lock is not None
        lock.release()
        return

    if when == "partial":
        report = svc.generate_production_aligned_replay_report(**replay_kwargs)
        if mode != "evaluation":
            assert report["status"] == ("dry_run" if mode == "dry_run" else "prepare_only")
            return
        assert report["status"] == "error"
        assert report["reason"] == "incomplete_replay_window"
        completion = _require_json_path(report, "results", "completion_guard")
        assert completion["expected_days"] == 2
        assert completion["complete_days"] == 1
        assert completion["missing_days"] == [trading_days[-1]]
        assert states[-1]["status"] == "error"
        lock = svc.try_acquire_process_lock(path=str(tmp_path / "replay.lock"))
        assert lock is not None
        lock.release()
        return
    if when == "unexpected":
        with pytest.raises(IndexError, match="unexpected replay failure"):
            svc.generate_production_aligned_replay_report(**replay_kwargs)
        assert states[-1]["status"] == "error"
        assert states[-1]["result_status"] == "error"
        assert states[-1]["result_reason"] == "unexpected_exception:IndexError"
        assert states[-1]["phase"] == "finished"
        lock = svc.try_acquire_process_lock(path=str(tmp_path / "replay.lock"))
        assert lock is not None
        lock.release()
        return

    report = svc.generate_production_aligned_replay_report(**replay_kwargs)
    if when != "unchanged":
        assert report["status"] == "error"
        assert report["reason"] == "current_incumbents_invalid"
        expected_issue = {"redirect_before": "path_mismatch", "registry_during": "registry_content_changed",
                          "signature_before": "signature_mismatch", "run_before": "run_id_mismatch"}.get(when, "content_changed")
        assert any(expected_issue in str(issue) for issue in _require_json_path(report, "results", "current_incumbents_validation")["issues"])
        if when in {"before", "redirect_before", "signature_before", "run_before"}:
            assert calls == []
        fairness = _require_json_path(report, "results").get("replay_window_coverage_facts")
        if isinstance(fairness, dict):
            assert fairness["can_be_used_for_replace_decision"] is False
    else:
        assert report["status"] == ("ok" if mode == "evaluation" else mode)
        assert source.read_bytes() == b"original"
    assert states[-1]["phase"] == "finished"
    assert states[-1]["status"] == report["status"]
    lock = svc.try_acquire_process_lock(path=str(tmp_path / "replay.lock"))
    assert lock is not None
    lock.release()


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"start_date": "2026-01-05"}, "start_date and end_date are required"),
        ({"z_unknown": True, "a_unknown": True}, "unexpected replay request argument: a_unknown"),
    ],
)
def test_replay_entry_rejects_invalid_arguments_before_running(
    monkeypatch: pytest.MonkeyPatch, kwargs: dict[str, object], message: str,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    def unexpected_run(request: object) -> dict[str, object]:
        pytest.fail("Invalid arguments reached replay execution")

    monkeypatch.setattr(svc, "run_production_aligned_replay", unexpected_run)
    with pytest.raises(TypeError) as exc:
        svc.generate_production_aligned_replay_report(**kwargs)
    assert str(exc.value) == message


def test_window_progress_preserves_resume_success_and_failure_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    days = ["2026-01-05", "2026-01-06", "2026-01-07"]
    plan_root = tmp_path / "plans"
    for day in days:
        write_plan_file(plan_root, day, "stable")
    monkeypatch.setattr(svc, "get_calendar_service", lambda: SimpleNamespace(
        get_trading_days=lambda **kwargs: SimpleNamespace(trading_days=days, error_message=None),
    ))
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "replay.lock")
    monkeypatch.setattr(svc, "_pick_weekly_window_ends", lambda days: days)
    monkeypatch.setattr(svc, "_load_resume_items", lambda **kwargs: {
        days[0]: {"status": "ok", "summary": "resumed", "artifacts": {}},
    })
    monkeypatch.setattr(svc, "_estimate_eta_seconds", lambda **kwargs: 0)
    progress: list[dict[str, object]] = []

    def capture_state(state: Mapping[str, object]) -> None:
        if state.get("phase") == "offline_eval_replay":
            progress.append(dict(_require_json_dict(state["progress"])))

    calls: list[str] = []

    def evaluate(**kwargs: object) -> dict[str, object]:
        day = str(kwargs["window_end"])
        calls.append(day)
        if day == days[-1]:
            raise RuntimeError("isolated_evaluation_failure")
        return {"status": "ok", "summary": "new", "artifacts": {}}

    monkeypatch.setattr(svc, "_write_runtime_state", capture_state)
    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", evaluate)
    report = svc.generate_production_aligned_replay_report(
        start_date=days[0], end_date=days[-1], trader_types=["stable"],
        horizons=[10], window_sampling="weekly", plan_root=str(plan_root), write_reports=False,
    )
    expected = []
    for index, day in enumerate(days):
        for completed in (index, index + 1):
            expected.append({
                "completed_windows": completed, "total_windows": 3, "current_window_end": day,
                "resume_hits": 0 if index == 0 and completed == 0 else 1, "eta_seconds": 0,
            })
    assert progress == expected
    assert calls == days[1:]
    replay = _require_json_path(report, "results", "offline_eval_replay")
    assert replay["resume_hits"] == 1
    assert replay["ok_count"] == 2
    assert replay["error_count"] == 1


@pytest.mark.parametrize("case", ["resume", "missing_selector", "missing_account", "failure", "success"])
def test_day_progress_preserves_branch_field_presence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    day = "2026-01-05"
    snapshots = tmp_path / "snapshots"
    snapshots.mkdir()
    if case != "missing_selector":
        (snapshots / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(svc, "_plan_exists_for_all_traders", lambda **kwargs: case == "resume")
    monkeypatch.setattr(svc, "build_historical_account_config_for_replay_day",
                        lambda **kwargs: None if case == "missing_account" else {})
    monkeypatch.setattr(svc, "_build_replay_plan_generation_config", lambda **kwargs: svc.TradingPlanGenerationConfig())
    monkeypatch.setattr(svc, "build_plan_inputs_for_snapshot", lambda *args, **kwargs: {})
    monkeypatch.setattr(svc, "_estimate_eta_seconds", lambda **kwargs: 0)

    def generate(**kwargs: object) -> None:
        if case == "failure":
            raise RuntimeError("isolated_generation_failure")

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", generate)
    progress: list[dict[str, object]] = []
    monkeypatch.setattr(svc, "_write_runtime_state", lambda state: progress.append(
        dict(_require_json_dict(state["progress"]))
    ))
    svc._rebuild_all_plans_with_current_incumbents(
        plan_root=tmp_path / "plans", snapshot_root=snapshots, account_snapshot_root=None,
        trading_days=[day], trader_types=["stable"], use_resume=True,
        started_monotonic=0, runtime_state={},
    )
    expected: dict[str, object] = {
        "completed_days": 1, "total_days": 1, "current_day": day,
        "generated_days": int(case == "success"), "skipped_complete_days": int(case == "resume"),
        "eta_seconds": 0,
    }
    if case != "resume":
        expected["days_with_missing_snapshot"] = int(case == "missing_selector")
    if case in {"missing_account", "failure", "success"}:
        expected.update(days_with_missing_account_snapshot=int(case == "missing_account"), errors=int(case == "failure"))
    if case in {"failure", "success"}:
        expected.update(
            error_samples=[{"day": day, "error_type": "RuntimeError", "error_message": "isolated_generation_failure"}] if case == "failure" else [],
            error_type_counts={"RuntimeError": 1} if case == "failure" else {},
        )
    assert progress == [expected]
    if case in {"missing_selector", "missing_account"}:
        assert not (tmp_path / "plans" / day).exists()


@pytest.mark.parametrize(
    ("override_name", "summary_fields"),
    [
        ("trading_policy", ("policy_version", "schema_version")),
        ("offline_eval_report", ("run_id", "window_end")),
    ],
)
@pytest.mark.parametrize("case", ["absent", "official", "invalid", "loaded"])
def test_research_override_preserves_isolation_and_summary(
    tmp_path: Path, override_name: str, summary_fields: tuple[str, str], case: str,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    path = tmp_path / "override.json"
    payload = {summary_fields[0]: "验证版本", summary_fields[1]: 7}
    path.write_text("[]" if case == "invalid" else json.dumps(payload), encoding="utf-8")
    channel = svc.DEFAULT_RUNTIME_CHANNEL if case in {"absent", "official"} else "research_unit"
    if case in {"official", "invalid"}:
        expected = (
            f"official_runtime_channel_cannot_use_{override_name}_override_path"
            if case == "official" else f"invalid_{override_name}_override_path:{path}"
        )
        with pytest.raises(ValueError) as exc:
            svc._load_research_override(
                override_path=str(path), runtime_channel=channel,
                override_name=override_name, summary_fields=summary_fields,
            )
        assert str(exc.value) == expected
        return
    actual, summary = svc._load_research_override(
        override_path=None if case == "absent" else str(path), runtime_channel=channel,
        override_name=override_name, summary_fields=summary_fields,
    )
    if case == "absent":
        assert actual is None
        assert summary == {"status": "not_requested", "runtime_channel": channel, "facts_only": True}
    else:
        assert actual == payload
        assert summary == {
            "status": "loaded", "runtime_channel": channel, "path": path.as_posix(),
            **payload, "facts_only": True,
            "content_digest": hashlib.sha256(
                json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
            ).hexdigest()[:16],
        }


def _require_json_path(value: object, *keys: str) -> dict[str, object]:
    current = _require_json_dict(value)
    for key in keys:
        current = _require_json_dict(current[key])
    return current


def _require_json_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return list(value)


def _require_json_number(value: object) -> float:
    assert isinstance(value, (int, float, str))
    return float(value)


def _empty_formal_seats(*, cash: float = 25000.0) -> dict[str, object]:
    return {
        seat_id: {"cash": float(cash), "positions": {}}
        for seat_id in ("stable", "trend", "opportunistic", "explorer")
    }


def write_valid_account_snapshots(runtime_dir: Path, days: list[str]) -> None:
    """补齐统一 snapshot.seats 契约，避免研究测试恢复独立 seat ledger。"""
    _write_valid_account_snapshots(runtime_dir, days)
    history_dir = runtime_dir / "accounting" / "account_snapshot_history"
    for day in days:
        path = history_dir / f"{day}_account_snapshot.json"
        payload = _require_json_dict(json.loads(path.read_text(encoding="utf-8")))
        payload["seats"] = _empty_formal_seats()
        payload["seat_cash_by_id"] = {
            seat_id: _require_json_number(_require_json_dict(seat).get("cash") or 0.0)
            for seat_id, seat in _empty_formal_seats().items()
        }
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_replay_config_requires_an_isolated_plan_root() -> None:
    from zservices.trading import production_aligned_replay_service as svc

    with pytest.raises(ValueError, match="replay_plan_root_required_for_isolated_offline_eval"):
        svc._build_replay_plan_generation_config()


def test_public_replay_config_builder_delegates_without_changing_semantics(tmp_path: Path) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    base_config = svc.TradingPlanGenerationConfig(
        max_orders_per_trader=2,
        max_orders_per_trader_cap=4,
    )
    public_config = svc.build_replay_plan_generation_config(
        generated_plan_root=tmp_path / "plans",
        evaluation_target_source="policy_raw_seat_local",
        base_config=base_config,
    )
    private_config = svc._build_replay_plan_generation_config(
        generated_plan_root=tmp_path / "plans",
        evaluation_target_source="policy_raw_seat_local",
        base_config=base_config,
    )

    assert public_config == private_config
    assert public_config.max_orders_per_trader == 8


@pytest.mark.parametrize("target_source", ["formal_current", "policy_raw_seat_local"])
def test_replay_config_preserves_explicit_market_env_evidence_override(
    tmp_path: Path, target_source: str,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    evidence = {
        "status": "success",
        "as_of_date": "2026-01-05",
        "model_version": "market_env_v1",
        "replay_bound": True,
    }
    config = svc.build_replay_plan_generation_config(
        generated_plan_root=tmp_path / "plans",
        evaluation_target_source=target_source,
        market_env_evidence_override=evidence,
    )

    assert config.market_env_evidence_override == evidence


def test_replay_config_does_not_inherit_unbound_base_market_env_evidence(tmp_path: Path) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    config = svc.build_replay_plan_generation_config(
        generated_plan_root=tmp_path / "plans",
        base_config=svc.TradingPlanGenerationConfig(
            market_env_evidence_override={"source": "current_pointer", "status": "success"},
        ),
    )

    assert config.market_env_evidence_override is not None
    assert config.market_env_evidence_override["source"] == "replay_pit_evidence_required"


def test_policy_raw_replay_without_market_env_evidence_does_not_read_current_pointer() -> None:
    from zservices.trading import production_aligned_replay_service as svc

    config = svc.build_replay_plan_generation_config(
        generated_plan_root=Path("/tmp/replay-plans"),
        evaluation_target_source="policy_raw_seat_local",
    )

    assert config.market_env_evidence_override == {
        "status": "missing",
        "as_of_date": None,
        "source": "replay_pit_evidence_required",
        "replay_bound": True,
        "reason": "replay_market_env_evidence_not_supplied",
    }


def test_formal_current_replay_without_market_env_evidence_does_not_read_current_pointer() -> None:
    from zservices.trading import production_aligned_replay_service as svc

    config = svc.build_replay_plan_generation_config(
        generated_plan_root=Path("/tmp/replay-plans"),
        evaluation_target_source="formal_current",
    )

    assert config.market_env_evidence_override == {
        "status": "missing",
        "as_of_date": None,
        "source": "replay_pit_evidence_required",
        "replay_bound": True,
        "reason": "replay_market_env_evidence_not_supplied",
    }


def test_replay_bound_market_env_evidence_reuses_each_seat_frozen_fact(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import pandas as pd

    from zservices.trading import production_aligned_replay_service as svc

    def _load(**_kwargs: object) -> tuple[pd.DataFrame, dict[str, object]]:
        return pd.DataFrame(
            [{
                "market_env_model_version_id": "mv1",
                "market_env_probability_distribution_json": '{"neutral": 0.7, "high_volatility": 0.3}',
                "market_volatility_state": "medium",
                "market_trend_direction": "sideways",
                "market_trend_strength": 0.1,
            }],
            index=pd.to_datetime(["2026-01-05"]),
        ), {"status": "ready", "source": "bound_test"}

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.load_bound_market_env_daily_facts_frame",
        _load,
    )
    result = svc._build_replay_bound_market_env_evidence_by_date(
        bound_market_env_identity={
            "stable": {"status": "ready", "index_symbol": "000001.SH", "model_version_id": "mv1"},
            "trend": {"status": "ready", "index_symbol": "000001.SH", "model_version_id": "mv2"},
        },
        trading_days=["2026-01-05"],
    )

    assert result["2026-01-05"]["status"] == "success"
    assert result["2026-01-05"]["replay_bound"] is True
    assert set(result["2026-01-05"]["bound_by_trader"]) == {"stable", "trend"}


def test_replay_bound_market_env_evidence_fails_closed_on_missing_fact(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import pandas as pd

    from zservices.trading import production_aligned_replay_service as svc

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.load_bound_market_env_daily_facts_frame",
        lambda **_kwargs: (pd.DataFrame(), {"status": "bound_range_not_covered_end"}),
    )
    with pytest.raises(ValueError, match="replay_bound_market_env_evidence_unavailable:stable"):
        svc._build_replay_bound_market_env_evidence_by_date(
            bound_market_env_identity={
                "stable": {"status": "ready", "index_symbol": "000001.SH", "model_version_id": "mv1"},
            },
            trading_days=["2026-01-05"],
        )


def test_fair25d_replay_window_adds_one_preroll_day(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    evaluation_days = [f"2026-07-{day:02d}" for day in range(1, 26)]
    monkeypatch.setattr(
        svc,
        "_load_trading_days",
        lambda **_kwargs: ["2026-06-30", *evaluation_days],
    )

    replay_days, resolved_evaluation_days = svc._resolve_fair25d_replay_window(
        requested_days=evaluation_days,
        alignment_mode="formal-current",
        window_sampling="latest_only",
        horizons=[25],
    )

    assert replay_days == ["2026-06-30", *evaluation_days]
    assert resolved_evaluation_days == evaluation_days


def test_fair25d_replay_window_accepts_explicit_26_day_axis() -> None:
    from zservices.trading import production_aligned_replay_service as svc

    replay_days = ["2026-06-30"] + [f"2026-07-{day:02d}" for day in range(1, 26)]
    resolved_replay_days, evaluation_days = svc._resolve_fair25d_replay_window(
        requested_days=replay_days,
        alignment_mode="formal-current",
        window_sampling="latest_only",
        horizons=[25],
    )

    assert resolved_replay_days == replay_days
    assert evaluation_days == replay_days[1:]


def test_fair25d_replay_window_fails_closed_without_preroll(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    evaluation_days = [f"2026-07-{day:02d}" for day in range(1, 26)]
    monkeypatch.setattr(svc, "_load_trading_days", lambda **_kwargs: evaluation_days)

    with pytest.raises(RuntimeError, match="fair25d_preroll_trading_day_missing"):
        svc._resolve_fair25d_replay_window(
            requested_days=evaluation_days,
            alignment_mode="formal-current",
            window_sampling="latest_only",
            horizons=[25],
        )


def test_resume_reconstructs_complete_rolling_execution_timeline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc
    from zservices.trading.named_seat_order_execution import build_named_seat_plan_set_digest

    execution_dates = ["2026-01-06", "2026-01-07"]
    trader_types = ["default", "stable", "trend", "opportunistic", "explorer"]
    for plan_date in ("2026-01-05", "2026-01-06"):
        plan_day_root = tmp_path / "plans" / plan_date
        plan_day_root.mkdir(parents=True)
        for trader_type in trader_types[1:]:
            (plan_day_root / f"trading_plan_{trader_type}.json").write_text(
                json.dumps({"trading_plan": {"orders": []}}), encoding="utf-8",
            )
    resume_execution_days = [
        {
            "execution_date": execution_date,
            "execution_semantics": "named_seat_t1_open_paper_venue_v1", "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
            "appended_fill_count": 0,
            "execution_input_identity": {"plan_set_digest": build_named_seat_plan_set_digest([])},
            "facts_only": True,
        }
        for execution_date in execution_dates
    ]

    monkeypatch.setattr(svc, "prepare_rolling_research_account", lambda **_kwargs: {"status": "ok"})
    monkeypatch.setattr(svc, "_plan_exists_for_all_traders", lambda **_kwargs: True)
    monkeypatch.setattr(svc, "build_account_config_from_rolling_snapshot", lambda **_kwargs: {})
    monkeypatch.setattr(svc, "_write_runtime_state", lambda _payload: None)

    out = svc._rebuild_all_plans_with_current_incumbents(
        plan_root=tmp_path / "plans",
        snapshot_root=tmp_path / "snapshots",
        account_snapshot_root=None,
        trading_days=["2026-01-05", "2026-01-06", "2026-01-07"],
        trader_types=trader_types,
        use_resume=True,
        started_monotonic=0.0,
        runtime_state={},
        rolling_research_seed_account_root=tmp_path / "seed_account",
        evaluation_seat_allocation_mode="equal_seat",
        evaluation_target_source="policy_raw_seat_local",
        resume_execution_days=resume_execution_days,
    )

    rolling_account = _require_json_dict(out["rolling_research_account"])
    assert execution_dates == ["2026-01-06", "2026-01-07"]
    assert rolling_account["execution_day_count"] == 2
    execution_days = rolling_account["execution_days"]
    assert isinstance(execution_days, list)
    assert [
        _require_json_dict(item)["execution_date"]
        for item in execution_days
    ] == execution_dates


@pytest.mark.parametrize("resume", [False, True])
@pytest.mark.parametrize("source", ["frozen", "missing_day", "missing_symbol", "old_date", "old_schema", "suspended_unheld"])
def test_raw_rebuild_executes_frozen_market_through_rolling_account(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, resume: bool, source: str,
) -> None:
    import pandas as pd

    from zservices.trading import production_aligned_replay_service as svc

    class DataManager:
        def get_stock_data(self, *_args: object, **_kwargs: object) -> pd.DataFrame:
            raise AssertionError("frozen rolling valuation must not read mutable local prices")

    monkeypatch.setattr("zinfra.persistence.unified_data_manager.get_local_unified_data_manager", lambda: DataManager())
    monkeypatch.setattr(svc, "_write_runtime_state", lambda _payload: None)
    monkeypatch.setattr(svc, "_plan_exists_for_all_traders", lambda **_kwargs: resume)
    monkeypatch.setattr(svc, "_replace_generated_plan_orders_with_policy_raw", lambda **_kwargs: {})
    seed_root = tmp_path / "seed"
    history = seed_root / "account_snapshot_history"
    history.mkdir(parents=True)
    history.joinpath("2026-01-05_account_snapshot.json").write_text(json.dumps({
        "as_of_date": "2026-01-05", "status": "ok", "cash": 200000.0,
        "current_portfolio_value": 200000.0, "peak_portfolio_value": 200000.0,
        "day_start_portfolio_value": 200000.0, "intraday_peak_portfolio_value": 200000.0,
        "positions": {}, "seats": _empty_formal_seats(cash=50000.0),
        "seat_cash_by_id": {seat: 50000.0 for seat in ("stable", "trend", "opportunistic", "explorer")},
        "evidence": {"source": "max_position_size_offline_compare.research_initial_cash", "research_only": True, "not_governed_safe": True},
    }), encoding="utf-8")
    plans, snapshots = tmp_path / "plans", tmp_path / "selectors"
    snapshots.mkdir()
    for day in ("2026-01-05", "2026-01-06"):
        snapshots.joinpath(f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")

    def generate(**kwargs: object) -> None:
        day = str(kwargs["as_of_date"])
        root = plans / day
        root.mkdir(parents=True, exist_ok=True)
        root.joinpath("trading_plan_stable.json").write_text(json.dumps({
            "plan_metadata": {"cost_model": {"commission": 0.00012, "slippage": 0.0002}},
            "trading_plan": {"orders": [{"symbol": "000001.SZ", "action": "buy", "quantity": 100,
                "price": 10.0, "seat_id": "stable", "owner_trader": "stable"}] if day == "2026-01-05" else []},
        }), encoding="utf-8")

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", generate)
    if resume:
        for day in ("2026-01-05", "2026-01-06"):
            generate(as_of_date=day)
    market = _execution_alignment_fixture(svc)[1]
    daily = _require_json_dict(market["daily_by_symbol"])
    daily["000001.SZ"] = {"symbol": "000001.SZ", "open": 10.0, "high": 10.5, "low": 9.5, "close": 10.2, "volume": 100000.0, "previous_close": 10.0, "suspended_without_bar": False}
    daily.pop("000002.SZ")
    market["daily_by_symbol"] = daily
    # The mutable source changes after preloading; actual fills must retain the frozen open.
    live_daily = {**_require_json_dict(daily["000001.SZ"]), "open": 99.0, "high": 100.0, "low": 98.0, "close": 99.0}
    live_market = {**market, "daily_by_symbol": {"000001.SZ": live_daily}}
    live_reads: list[bool] = []

    def changed_source(**_kwargs: object) -> dict[str, object]:
        live_reads.append(True)
        return live_market

    monkeypatch.setattr("zservices.trading.named_seat_order_execution.build_named_seat_execution_market_snapshot", changed_source)
    if source == "missing_symbol":
        daily.pop("000001.SZ")
    if source == "old_date":
        market["execution_date"] = "2026-01-05"
    if source == "old_schema":
        market["schema_version"] = "retired"
    if source == "suspended_unheld":
        daily["000002.SZ"] = {"symbol": "000002.SZ", "open": 1.0, "high": 1.0, "low": 1.0,
            "close": 1.0, "volume": 0.0, "previous_close": 1.0, "suspended_without_bar": True}
        market["suspended_symbols"] = ["000002.SZ"]
    frozen = {} if source == "missing_day" else {"2026-01-06": market}

    def rebuild(resume_days: list[dict[str, object]]) -> dict[str, object]:
        return svc._rebuild_all_plans_with_current_incumbents(
            plan_root=plans, snapshot_root=snapshots, account_snapshot_root=None,
            trading_days=["2026-01-05", "2026-01-06"], trader_types=["stable"],
            use_resume=resume, started_monotonic=0.0, runtime_state={},
            rolling_research_seed_account_root=seed_root, evaluation_target_source="policy_raw_seat_local",
            frozen_execution_market_snapshots=frozen, resume_execution_days=resume_days,
        )

    if source not in {"frozen", "suspended_unheld"}:
        reason = {"missing_day": "frozen_execution_market_snapshot_missing", "missing_symbol": "symbol_coverage_missing",
            "old_date": "execution_date_mismatch", "old_schema": "schema_version_invalid"}[source]
        if resume:
            with pytest.raises(ValueError, match=reason):
                rebuild([])
        else:
            out = rebuild([])
            assert out["errors"] == 1
            assert reason in json.dumps(out["error_samples"])
        event_rows = [json.loads(row) for row in (plans / "research_accounting" / "account_events.jsonl").read_text(encoding="utf-8").splitlines()]
        assert not [row for row in event_rows if row["type"] == "fill"]
        assert not live_reads
        return
    if resume and source == "frozen":
        from zservices.accounting.account_snapshot_service import AccountSnapshotService

        build_snapshot = AccountSnapshotService.try_build_account_config

        def interrupt_snapshot(service: AccountSnapshotService, *, as_of_date: str, **kwargs):
            if as_of_date == "2026-01-06":
                raise RuntimeError("interrupted after ledger append")
            return build_snapshot(service, as_of_date=as_of_date, **kwargs)

        with monkeypatch.context() as interrupted:
            interrupted.setattr(AccountSnapshotService, "try_build_account_config", interrupt_snapshot)
            with pytest.raises(RuntimeError, match="interrupted after ledger append"):
                rebuild([])
        account_root = plans / "research_accounting"
        interrupted_ledger = (account_root / "account_events.jsonl").read_bytes()
        assert any(json.loads(row)["type"] == "fill" for row in interrupted_ledger.splitlines())
        interrupted_snapshot = account_root / "account_snapshot_history" / "2026-01-06_account_snapshot.json"
        assert not interrupted_snapshot.exists()
        plan_path = plans / "2026-01-05" / "trading_plan_stable.json"
        original_plan = plan_path.read_bytes()
        changed_plan = json.loads(original_plan)
        # A retry with no order never enters the ledger's event ID collision check.
        changed_plan["trading_plan"]["orders"] = []
        plan_path.write_text(json.dumps(changed_plan), encoding="utf-8")
        with pytest.raises(ValueError, match="rolling_research_resume_execution_input_mismatch:2026-01-06"):
            rebuild([])
        assert (account_root / "account_events.jsonl").read_bytes() == interrupted_ledger
        assert not interrupted_snapshot.exists()
        plan_path.write_bytes(original_plan)
    out = rebuild([])
    assert out["errors"] == 0
    event_path = plans / "research_accounting" / "account_events.jsonl"
    before = event_path.read_bytes()
    fills = [json.loads(row) for row in before.decode().splitlines() if json.loads(row)["type"] == "fill"]
    assert len(fills) == 1
    assert fills[0]["payload"]["price"] == pytest.approx(10.002)
    snapshot = json.loads((plans / "research_accounting" / "account_snapshot_history" / "2026-01-06_account_snapshot.json").read_text(encoding="utf-8"))
    assert snapshot["evidence"]["prices_used"] == {"000001.SZ": 10.2}
    assert snapshot["positions"]["000001.SZ"]["market_value"] == pytest.approx(1020.0)
    assert snapshot["current_portfolio_value"] == pytest.approx(snapshot["cash"] + 1020.0)
    rolling = _require_json_dict(out["rolling_research_account"])
    days = [_require_json_dict(row) for row in _require_json_list(rolling["execution_days"])]
    actual_identity = _require_json_dict(days[0]["execution_input_identity"])
    assert actual_identity["daily_digest"] == svc._canonical_payload_digest(daily)
    recovered_without_execution_history = rebuild([])
    assert recovered_without_execution_history["errors"] == 0
    recovered_rolling = _require_json_dict(
        recovered_without_execution_history["rolling_research_account"]
    )
    recovered_days = [
        _require_json_dict(row)
        for row in _require_json_list(recovered_rolling["execution_days"])
    ]
    assert len(recovered_days) == 1
    assert _require_json_dict(recovered_days[0]["execution_input_identity"]) == actual_identity
    assert event_path.read_bytes() == before
    repeated = rebuild(days)
    assert repeated["errors"] == 0
    assert event_path.read_bytes() == before
    assert not live_reads
    if resume and source == "frozen":
        plan_path = plans / "2026-01-05" / "trading_plan_stable.json"
        original_plan = plan_path.read_bytes()
        changed_plan = json.loads(original_plan)
        changed_plan["trading_plan"]["orders"][0]["quantity"] = 200
        plan_path.write_text(json.dumps(changed_plan), encoding="utf-8")
        snapshot_path = plans / "research_accounting" / "account_snapshot_history" / "2026-01-06_account_snapshot.json"
        original_snapshot = snapshot_path.read_bytes()
        with pytest.raises(ValueError, match="rolling_research_resume_plan_set_mismatch:2026-01-06"):
            rebuild(days)
        assert event_path.read_bytes() == before
        assert snapshot_path.read_bytes() == original_snapshot
        assert not live_reads
        with pytest.raises(ValueError, match="rolling_research_resume_execution_input_mismatch:2026-01-06"):
            rebuild([])
        assert event_path.read_bytes() == before
        assert snapshot_path.read_bytes() == original_snapshot
        plan_path.write_bytes(original_plan)
    # A held symbol cannot be valued from a suspension placeholder or a missing bar.
    next_market = {**market, "plan_date": "2026-01-06", "execution_date": "2026-01-07",
        "calendar": {"trading_days": ["2026-01-06", "2026-01-07"]},
        "suspended_symbols": ["000001.SZ"]}
    for next_daily, reason in (
        ({"000001.SZ": {**_require_json_dict(daily["000001.SZ"]), "suspended_without_bar": True,
            "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 0.0, "previous_close": 0.0}},
         "frozen_valuation_price_unavailable"),
        ({}, "symbol_coverage_missing"),
    ):
        with pytest.raises(ValueError, match=reason):
            svc.append_prior_plan_fills_and_build_next_account_config(
                account_root=plans / "research_accounting", prior_plan_day_root=plans / "2026-01-06",
                prior_snapshot_date="2026-01-06", execution_date="2026-01-07", trader_types=["stable"], lane_id="R",
                execution_market_snapshot={**next_market, "daily_by_symbol": next_daily},
            )
        assert event_path.read_bytes() == before
        assert not (plans / "research_accounting" / "account_snapshot_history" / "2026-01-07_account_snapshot.json").exists()
    if resume and source == "frozen":
        def retry_next_day() -> dict[str, object]:
            _, summary = svc.append_prior_plan_fills_and_build_next_account_config(
                account_root=plans / "research_accounting", prior_plan_day_root=plans / "2026-01-06",
                prior_snapshot_date="2026-01-06", execution_date="2026-01-07", trader_types=["stable"], lane_id="R",
                execution_market_snapshot={**next_market, "suspended_symbols": []},
            )
            return summary

        first = retry_next_day()
        assert first["appended_fill_count"] == 0
        next_snapshot_path = plans / "research_accounting" / "account_snapshot_history" / "2026-01-07_account_snapshot.json"
        next_snapshot = next_snapshot_path.read_bytes()
        assert retry_next_day()["execution_input_identity"] == first["execution_input_identity"]
        assert next_snapshot_path.read_bytes() == next_snapshot
        next_plan_path = plans / "2026-01-06" / "trading_plan_stable.json"
        original_next_plan = next_plan_path.read_bytes()
        next_plan = json.loads(original_next_plan)
        del next_plan["trading_plan"]["orders"]
        next_plan_path.write_text(json.dumps(next_plan), encoding="utf-8")
        with pytest.raises(ValueError, match="rolling_research_plan_orders_invalid:2026-01-06:stable"):
            retry_next_day()
        assert event_path.read_bytes() == before
        assert next_snapshot_path.read_bytes() == next_snapshot
        buy = json.loads(original_plan)["trading_plan"]["orders"][0]
        # A sell for more than the lane owns is rejected, so both runs would
        # leave exactly the same cash, positions, and fill ledger.
        next_plan["trading_plan"]["orders"] = [{**buy, "action": "sell", "quantity": 200}]
        next_plan_path.write_text(json.dumps(next_plan), encoding="utf-8")
        with pytest.raises(ValueError, match="rolling_research_resume_execution_input_mismatch:2026-01-07"):
            retry_next_day()
        assert event_path.read_bytes() == before
        assert next_snapshot_path.read_bytes() == next_snapshot
        next_plan_path.write_bytes(original_next_plan)
        legacy_snapshot = json.loads(next_snapshot)
        del legacy_snapshot["evidence"]["execution_input_digest"]
        legacy_bytes = json.dumps(legacy_snapshot).encode("utf-8")
        next_snapshot_path.write_bytes(legacy_bytes)
        with pytest.raises(ValueError, match="rolling_research_resume_execution_input_unavailable:2026-01-07"):
            retry_next_day()
        assert event_path.read_bytes() == before
        assert next_snapshot_path.read_bytes() == legacy_bytes
        next_snapshot_path.write_bytes(next_snapshot)
        next_plan["trading_plan"]["orders"] = json.loads(original_plan)["trading_plan"]["orders"]
        next_plan_path.write_text(json.dumps(next_plan), encoding="utf-8")
        with pytest.raises(ValueError, match="rolling_research_resume_execution_input_mismatch:2026-01-07"):
            retry_next_day()
        assert event_path.read_bytes() == before
        assert next_snapshot_path.read_bytes() == next_snapshot


def test_load_resume_execution_days_preserves_zero_fill_days(
    tmp_path: Path,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    history_dir = tmp_path / "history"
    history_dir.mkdir()
    account_root = tmp_path / "plans" / "research_accounting"
    snapshot_history = account_root / "account_snapshot_history"
    snapshot_history.mkdir(parents=True)
    expected_days = ["2026-01-06", "2026-01-07"]
    for day in expected_days:
        (snapshot_history / f"{day}_account_snapshot.json").write_text("{}", encoding="utf-8")
    execution_days = [
        {"execution_date": day, "appended_fill_count": 0, "facts_only": True}
        for day in expected_days
    ]
    (history_dir / "complete.json").write_text(
        json.dumps(
            {
                "request_fingerprint": "same-fingerprint",
                "results": {
                    "backfill": {
                        "rolling_research_account": {
                            "status": "ok",
                            "account_snapshot_root": str(account_root),
                            "execution_day_count": 2,
                            "execution_days": execution_days,
                        }
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    restored = svc._load_resume_execution_days(
        request_fingerprint="same-fingerprint",
        history_dir=history_dir,
        expected_execution_days=expected_days,
        expected_account_root=account_root,
    )

    assert restored == execution_days


@pytest.mark.parametrize(
    ("evaluation_target_source", "expected_target", "expected_role"),
    [
        (
            "policy_raw_seat_local",
            0.05,
            "paired_policy_raw_fair25d_execution_only",
        ),
        (
            "policy_raw_seat_local_after_budget",
            0.0125,
            "research_only_budget_scaled_policy_attribution_v1",
        ),
    ],
)
def test_build_policy_raw_signals_uses_requested_seat_target(
    evaluation_target_source: str,
    expected_target: float,
    expected_role: str,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    signals, shares = svc._build_policy_raw_signals(
        plan_payload={
            "diagnostics": {
                "trader": {
                    "rl_serving_summary": {
                        "active_symbols": ["000001.SZ"],
                        "policy_raw_target_rows": [
                            {
                                "symbol": "000001.SZ",
                                "target_position": 0.01,
                                "current_position": 0.02,
                                "delta_target_position": -0.01,
                                "rl_target_position_seat_local": 0.20,
                                "rl_target_position_seat_local_after_budget": 0.05,
                                "rl_current_position_seat_local": 0.10,
                                "seat_to_account_position_scale": 0.25,
                                "current_symbol_position": {"shares_total": 300},
                            }
                        ],
                    }
                }
            }
        },
        trader_type="trend",
        evaluation_target_source=evaluation_target_source,
    )

    assert signals["000001.SZ"]["target_position"] == pytest.approx(expected_target)
    assert signals["000001.SZ"]["current_position"] == pytest.approx(0.025)
    assert signals["000001.SZ"]["delta_target_position"] == pytest.approx(
        expected_target - 0.025
    )
    assert signals["000001.SZ"]["target_position_role"] == expected_role
    assert signals["000001.SZ"]["owner_trader"] == "trend"
    assert shares == {"000001.SZ": 300.0}


def test_build_policy_raw_signals_preserves_upstream_serving_error() -> None:
    from zservices.trading import production_aligned_replay_service as svc

    with pytest.raises(
        ValueError,
        match=(
            r"policy_raw_target_rows_upstream_error:stable:"
            r"market_env_bound_facts_not_ready:bound_range_not_covered_end"
        ),
    ):
        svc._build_policy_raw_signals(
            plan_payload={
                "diagnostics": {
                    "trader": {
                        "rl_serving_summary": {
                            "status": "error",
                            "error": "market_env_bound_facts_not_ready:bound_range_not_covered_end",
                        }
                    }
                }
            },
            trader_type="stable",
        )


@pytest.mark.parametrize("identity_available", [True, False])
@pytest.mark.parametrize("identity_fields", ["canonical", "legacy_alias"])
def test_policy_raw_signals_close_artifact_identity_without_inventing_missing_evidence(
    identity_available: bool, identity_fields: str,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc
    from zservices.trading.contracts.trading_plan_contracts import TradingPlanArtifact

    serving_identity: dict[str, object] = {}
    if identity_available:
        prefix = "rl_" if identity_fields == "canonical" else ""
        serving_identity = {
            f"{prefix}manifest_path": "runtime_data/research/run/manifest.json",
            f"{prefix}artifact_id": "artifact-trend-001",
            f"{prefix}signature_summary": {"observation_schema_version": "v1"},
        }
    payload: dict[str, object] = {
            "plan_metadata": {
                "as_of_date": "2026-10-09", "trader_type": "trend", "generator_id": "test",
            },
            "trading_plan": {"status": "no_orders", "orders": []},
            "diagnostics": {
                "trader": {
                    "rl_serving_summary": {
                        **serving_identity,
                        "active_symbols": ["000001.SZ"],
                        "policy_raw_target_rows": [
                            {
                                "symbol": "000001.SZ",
                                "decision_source": "trader_rl_incumbent_serving",
                                "seat_budget_ok": True,
                                "local_urgency_before_rebalance_scheduler": 0.3,
                                "local_urgency_source": "rl_target_gap_v1",
                                "training_run_id": "research-run",
                                "rl_target_position_seat_local": 0.20,
                                "rl_current_position_seat_local": 0.10,
                                "seat_to_account_position_scale": 0.25,
                            }
                        ],
                    }
                }
            }
    }
    before = json.dumps(payload, sort_keys=True)
    signals, shares = svc._build_policy_raw_signals(plan_payload=payload, trader_type="trend")
    repeated, repeated_shares = svc._build_policy_raw_signals(plan_payload=payload, trader_type="trend")
    assert (signals, shares) == (repeated, repeated_shares)
    assert json.dumps(payload, sort_keys=True) == before

    signal = signals["000001.SZ"]
    assert signal["target_position"] == pytest.approx(0.05)
    assert signal["delta_target_position"] == pytest.approx(0.025)
    assert "policy_entry_score" not in signal
    assert signal["policy_entry_score_source"] == "policy_raw_target_not_entry_scored_v1"
    artifact_payload = dict(payload)
    artifact_payload["signals"] = list(signals.values())
    issues = TradingPlanArtifact.from_dict(artifact_payload).validate_minimal()
    if identity_available:
        assert issues == []
        assert signal["rl_manifest_path"] == "runtime_data/research/run/manifest.json"
        assert signal["rl_artifact_id"] == "artifact-trend-001"
        assert signal["rl_signature_summary"] == {"observation_schema_version": "v1"}
    else:
        assert "signals_missing:rl_manifest_path:0" in issues
        assert "signals_missing:rl_artifact_id:0" in issues
        assert "signals_missing:rl_signature_summary:0" in issues


def test_build_policy_raw_signals_requires_same_source_current_position() -> None:
    from zservices.trading import production_aligned_replay_service as svc

    with pytest.raises(ValueError, match="policy_raw_target_rows_incomplete"):
        svc._build_policy_raw_signals(
            plan_payload={
                "diagnostics": {
                    "trader": {
                        "rl_serving_summary": {
                            "active_symbols": ["000001.SZ"],
                            "policy_raw_target_rows": [
                                {
                                    "symbol": "000001.SZ",
                                    "current_position": 0.02,
                                    "rl_target_position_seat_local": 0.20,
                                    "seat_to_account_position_scale": 0.25,
                                }
                            ],
                        }
                    }
                }
            },
            trader_type="trend",
        )


def test_build_policy_raw_signals_requires_after_budget_target_field() -> None:
    from zservices.trading import production_aligned_replay_service as svc

    with pytest.raises(ValueError, match="policy_raw_target_rows_incomplete"):
        svc._build_policy_raw_signals(
            plan_payload={
                "diagnostics": {
                    "trader": {
                        "rl_serving_summary": {
                            "active_symbols": ["000001.SZ"],
                            "policy_raw_target_rows": [
                                {
                                    "symbol": "000001.SZ",
                                    "rl_target_position_seat_local": 0.20,
                                    "rl_current_position_seat_local": 0.10,
                                    "seat_to_account_position_scale": 0.25,
                                }
                            ],
                        }
                    }
                }
            },
            trader_type="trend",
            evaluation_target_source="policy_raw_seat_local_after_budget",
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("rl_target_position_seat_local", float("nan")),
        ("rl_current_position_seat_local", float("inf")),
        ("seat_to_account_position_scale", float("-inf")),
    ],
)
def test_build_policy_raw_signals_rejects_non_finite_positions(field: str, value: float) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    row = {
        "symbol": "000001.SZ",
        "rl_target_position_seat_local": 0.20,
        "rl_current_position_seat_local": 0.10,
        "seat_to_account_position_scale": 0.25,
    }
    row[field] = value
    with pytest.raises(ValueError, match="policy_raw_target_rows_incomplete"):
        svc._build_policy_raw_signals(
            plan_payload={
                "diagnostics": {
                    "trader": {
                        "rl_serving_summary": {
                            "active_symbols": ["000001.SZ"],
                            "policy_raw_target_rows": [row],
                        }
                    }
                }
            },
            trader_type="trend",
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("rl_target_position_seat_local", True),
        ("rl_target_position_seat_local", False),
        ("rl_current_position_seat_local", True),
        ("rl_current_position_seat_local", False),
        ("seat_to_account_position_scale", True),
        ("seat_to_account_position_scale", False),
    ],
)
def test_build_policy_raw_signals_rejects_boolean_positions(field: str, value: bool) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    row = {
        "symbol": "000001.SZ",
        "rl_target_position_seat_local": 0.20,
        "rl_current_position_seat_local": 0.10,
        "seat_to_account_position_scale": 0.25,
    }
    row[field] = value
    with pytest.raises(ValueError, match="policy_raw_target_rows_incomplete"):
        svc._build_policy_raw_signals(
            plan_payload={
                "diagnostics": {
                    "trader": {
                        "rl_serving_summary": {
                            "active_symbols": ["000001.SZ"],
                            "policy_raw_target_rows": [row],
                        }
                    }
                }
            },
            trader_type="trend",
        )


def test_policy_raw_resume_requires_complete_plan_target_rows(tmp_path: Path) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    plan_root = tmp_path / "plans"
    plan_path = svc.plan_path_for(
        plan_root=plan_root,
        as_of=date(2026, 1, 5),
        trader_type="trend",
    )
    plan_path.parent.mkdir(parents=True)
    incomplete_payload = {
        "diagnostics": {
            "trader": {
                "rl_serving_summary": {
                    "active_symbols": ["000001.SZ"],
                    "policy_raw_target_rows": [],
                }
            }
        }
    }
    plan_path.write_text(json.dumps(incomplete_payload), encoding="utf-8")

    assert svc._plan_exists_for_all_traders(
        plan_root=plan_root,
        as_of="2026-01-05",
        trader_types=["trend"],
        evaluation_target_source="policy_raw_seat_local",
    ) is False
    assert svc._plan_exists_for_all_traders(
        plan_root=plan_root,
        as_of="2026-01-05",
        trader_types=["trend"],
        evaluation_target_source="formal_current",
    ) is True

    complete_payload = {
        "plan_metadata": {"evaluation_target_source": "policy_raw_seat_local"},
        "diagnostics": {
            "trader": {
                "rl_serving_summary": {
                    "active_symbols": ["000001.SZ"],
                    "policy_raw_target_rows": [
                        {
                            "symbol": "000001.SZ",
                            "rl_target_position_seat_local": 0.2,
                            "rl_target_position_seat_local_after_budget": 0.1,
                            "rl_current_position_seat_local": 0.1,
                            "seat_to_account_position_scale": 0.25,
                        }
                    ],
                }
            }
        }
    }
    plan_path.write_text(json.dumps(complete_payload), encoding="utf-8")
    assert svc._plan_exists_for_all_traders(
        plan_root=plan_root,
        as_of="2026-01-05",
        trader_types=["trend"],
        evaluation_target_source="policy_raw_seat_local",
    ) is True

    complete_payload["plan_metadata"] = {
        "evaluation_target_source": "policy_raw_seat_local_after_budget"
    }
    plan_path.write_text(json.dumps(complete_payload), encoding="utf-8")
    assert svc._plan_exists_for_all_traders(
        plan_root=plan_root,
        as_of="2026-01-05",
        trader_types=["trend"],
        evaluation_target_source="policy_raw_seat_local",
    ) is False
    assert svc._plan_exists_for_all_traders(
        plan_root=plan_root,
        as_of="2026-01-05",
        trader_types=["trend"],
        evaluation_target_source="policy_raw_seat_local_after_budget",
    ) is True


def test_policy_raw_resume_skips_incomplete_effective_evidence(tmp_path: Path) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    history_dir = tmp_path / "history"
    history_dir.mkdir()
    (history_dir / "replay.json").write_text(
        json.dumps(
            {
                "request_fingerprint": "same-fingerprint",
                "results": {
                    "offline_eval_replay": {
                        "items": [
                            {
                                "window_end": "2026-01-05",
                                "status": "partial_error",
                                "effective_25d_evidence": {
                                    "status": "insufficient",
                                    "by_trader": {"trend": {"status": "insufficient"}},
                                },
                            },
                            {
                                "window_end": "2026-01-06",
                                "status": "ok",
                                "effective_25d_evidence": {
                                    "status": "ok",
                                    "by_trader": {"trend": {"status": "ok"}},
                                },
                            },
                        ]
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    resumed = svc._load_resume_items(
        request_fingerprint="same-fingerprint",
        history_dir=history_dir,
        require_complete_effective_25d_evidence=True,
        trader_types=["trend"],
    )

    assert sorted(resumed) == ["2026-01-06"]


def test_frozen_cost_resume_reuses_only_matching_scorecard(tmp_path: Path) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    expected = {"commission": 0.0006, "slippage": 0.002, "model_id": "frozen_cost"}
    history_dir = tmp_path / "replay_history"
    history_dir.mkdir()
    items = []
    for index, config in enumerate((
        {},
        {"commission": 0.0006, "slippage": 0.0, "cost_model_id": "frozen_cost"},
        {"commission": 0.0006, "slippage": 0.002, "cost_model_id": "frozen_cost"},
    ), start=5):
        path = tmp_path / f"scorecard-{index}.json"
        path.write_text(json.dumps({
            "inputs": {"artifact_identity": "research_policy_raw_protected"},
            "config": config,
        }), encoding="utf-8")
        items.append({"window_end": f"2026-01-{index:02}", "status": "ok",
                      "artifacts": {"research_snapshot": str(path)}})
    (history_dir / "previous.json").write_text(json.dumps({
        "request_fingerprint": "frozen-request",
        "results": {"offline_eval_replay": {"items": items}},
    }), encoding="utf-8")

    assert sorted(svc._load_resume_items(
        request_fingerprint="frozen-request", history_dir=history_dir,
        expected_cost_snapshot=expected,
    )) == ["2026-01-07"]


def test_policy_raw_resume_accepts_non_25d_report_when_25d_evidence_is_not_required(
    tmp_path: Path,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    history_dir = tmp_path / "history"
    history_dir.mkdir()
    (history_dir / "replay.json").write_text(
        json.dumps(
            {
                "request_fingerprint": "same-fingerprint",
                "results": {
                    "offline_eval_replay": {
                        "items": [
                            {
                                "window_end": "2026-01-06",
                                "status": "ok",
                                "effective_25d_evidence": {
                                    "status": "not_applicable",
                                    "reason": "non_25d_horizon",
                                    "by_trader": {},
                                },
                            }
                        ]
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    resumed = svc._load_resume_items(
        request_fingerprint="same-fingerprint",
        history_dir=history_dir,
        require_complete_effective_25d_evidence=False,
        trader_types=["trend"],
    )

    assert sorted(resumed) == ["2026-01-06"]


def test_build_policy_raw_signals_rebuilds_clear_position_delta() -> None:
    from zservices.trading import production_aligned_replay_service as svc

    signals, shares = svc._build_policy_raw_signals(
        plan_payload={
            "diagnostics": {
                "trader": {
                    "rl_serving_summary": {
                        "active_symbols": ["000001.SZ"],
                        "policy_raw_target_rows": [
                            {
                                "symbol": "000001.SZ",
                                "target_position": 0.01,
                                "current_position": 0.01,
                                "delta_target_position": 0.0,
                                "rl_target_position_seat_local": 0.0,
                                "rl_current_position_seat_local": 0.20,
                                "seat_to_account_position_scale": 0.25,
                                "current_symbol_position": {"shares_total": 300},
                            }
                        ],
                    }
                }
            }
        },
        trader_type="trend",
    )

    assert signals["000001.SZ"]["target_position"] == 0.0
    assert signals["000001.SZ"]["current_position"] == pytest.approx(0.05)
    assert signals["000001.SZ"]["delta_target_position"] == pytest.approx(-0.05)
    assert shares == {"000001.SZ": 300.0}
    assert signals["000001.SZ"]["local_intended_target_position_before_position_sizing"] == pytest.approx(0.0)


def test_policy_raw_owned_position_mismatch_fails_closed() -> None:
    from zservices.trading import production_aligned_replay_service as svc

    with pytest.raises(
        ValueError,
        match="policy_raw_serving_ledger_current_position_mismatch",
    ):
        svc._attach_policy_raw_owned_positions(
            signals={
                "000001.SZ": {
                    "current_symbol_position": {"shares_total": 100},
                }
            },
            shares_by_symbol={"000001.SZ": 100.0},
            account_config={
                "seats": {
                    "trend": {
                        "positions": {"000001.SZ": {"shares_total": 200}}
                    }
                }
            },
            trader_type="trend",
        )


@pytest.mark.parametrize("raw_intent", [None, "invalid", float("nan"), float("inf")])
def test_policy_raw_after_budget_cannot_invent_missing_learning_intent(raw_intent: object) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    with pytest.raises(ValueError, match="policy_raw_target_rows_incomplete:trend"):
        svc._build_policy_raw_signals(
            plan_payload={
                "diagnostics": {
                    "trader": {
                        "rl_serving_summary": {
                            "active_symbols": ["000001.SZ"],
                            "policy_raw_target_rows": [{
                                "symbol": "000001.SZ",
                                "rl_target_position_seat_local": raw_intent,
                                "rl_target_position_seat_local_after_budget": 0.1,
                                "rl_current_position_seat_local": 0.0,
                                "seat_to_account_position_scale": 0.25,
                            }],
                        }
                    }
                }
            },
            trader_type="trend",
            evaluation_target_source="policy_raw_seat_local_after_budget",
        )


def test_policy_raw_owned_position_restores_contract_identity_fields() -> None:
    from zservices.trading import production_aligned_replay_service as svc

    signals: dict[str, dict[str, object]] = {
        "000001.SZ": {"current_symbol_position": {"shares_total": 100}}
    }
    shares: dict[str, float] = {"000001.SZ": 100.0}
    svc._attach_policy_raw_owned_positions(
        signals=signals,
        shares_by_symbol=shares,
        account_config={
            "seats": {
                "trend": {
                    "positions": {
                        "000001.SZ": {
                            "shares_total": 100,
                            "sellable_shares": 0,
                            "locked_shares_today": 100,
                            "avg_cost": 10.0,
                        }
                    }
                }
            }
        },
        trader_type="trend",
    )
    position = _require_json_dict(signals["000001.SZ"]["current_symbol_position"])
    assert position["symbol"] == "000001.SZ"
    assert position["owner_trader"] == "trend"
    assert position["seat_id"] == "trend"
    assert position["has_position"] is True


@pytest.mark.parametrize(
    ("evaluation_target_source", "expected_target", "position_sizing_excluded"),
    [
        ("policy_raw_seat_local", 0.05, True),
        ("policy_raw_seat_local_after_budget", 0.025, False),
    ],
)
@pytest.mark.parametrize("empty_orders", [False, True])
def test_replace_generated_plan_orders_with_policy_raw_excludes_downstream_layers(
    tmp_path: Path,
    monkeypatch,
    evaluation_target_source: str,
    expected_target: float,
    position_sizing_excluded: bool,
    empty_orders: bool,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    plan_path = tmp_path / "trading_plan_trend.json"
    plan_path.write_text(
        json.dumps(
            {
                "plan_metadata": {},
                "trading_plan": {"orders": [{"symbol": "old"}], "total_value": 99999.0},
                "signals": [],
                "trader_evidence": {
                    "as_of_date": "2026-07-31",
                    "trader_type": "trend",
                    "stock_selection_snapshot_path": "frozen_selector.json",
                    "signals": {"count": 99},
                    "plan_summary": {"status": "old_formal_status", "order_count": 99},
                    "governance": {"sources": {"policy": "frozen_policy"}},
                },
                "plan_inputs": {
                    "default": {
                        "portfolio_context": {
                            "seat_state_snapshot": {
                                "seats": {
                            "trend": {
                                        "status": "frozen",
                                        "constraints_applied": ["global_risk_blocked", "no_owned_signals_today"],
                                        "positions_summary": {"symbol_count": 1},
                                        "deployable_cash": 45000.0,
                                        "approved_buying_power": 0.0,
                                    }
                                }
                            }
                        }
                    }
                },
                "diagnostics": {
                    "trader": {
                        "rl_serving_summary": {
                            "active_symbols": ["000001.SZ"],
                            "policy_raw_target_rows": [
                                {
                                    "symbol": "000001.SZ",
                                    "rl_target_position_seat_local": 0.20,
                                    "rl_target_position_seat_local_after_budget": 0.10,
                                    "rl_current_position_seat_local": 0.0,
                                    "seat_to_account_position_scale": 0.25,
                                }
                            ],
                        }
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    captured: dict[str, object] = {}

    def _fake_build_orders(**kwargs):
        captured.update(kwargs)
        orders = [] if empty_orders else [
            {"symbol": "000001.SZ", "action": "buy", "quantity": 100, "value": 1000.0},
            {"symbol": "000002.SZ", "action": "sell", "quantity": 100, "value": 500.0},
        ]
        return (
            orders,
            {"status": "success", "order_count": len(orders)},
        )

    monkeypatch.setattr(svc, "build_executable_orders_from_signals", _fake_build_orders)
    result = svc._replace_generated_plan_orders_with_policy_raw(
        plan_path=plan_path,
        trader_type="trend",
        as_of_date="2026-07-31",
        account_config={
            "total_value": 200000.0,
            "cash": 50000.0,
            "seats": {"trend": {"cash": 50000.0, "positions": {"000001.SZ": {"shares_total": 100}}}},
        },
        generation_config=svc.TradingPlanGenerationConfig(),
        evaluation_target_source=evaluation_target_source,
    )

    assert result["status"] == "ok"
    assert captured["risk_hard_limits"] is None
    assert captured["enable_rebalance"] is False
    raw_seat_snapshot = _require_json_dict(captured["seat_state_snapshot"])
    raw_seats = _require_json_dict(raw_seat_snapshot["seats"])
    raw_trend_seat = _require_json_dict(raw_seats["trend"])
    assert raw_trend_seat["status"] == "active"
    assert raw_trend_seat["constraints_applied"] == []
    assert raw_trend_seat["deployable_cash"] == 45000.0
    assert raw_trend_seat["approved_buying_power"] == 45000.0
    assert raw_trend_seat["override_reason"] == "policy_raw_equal_seat_research_budget"
    raw_cfg = captured["cfg"]
    assert isinstance(raw_cfg, svc.TradingPlanGenerationConfig)
    assert raw_cfg.max_position_size == 1.0
    assert raw_cfg.rebalance_scheduler_mode_requested_override == "off"
    raw_signals = _require_json_dict(captured["signals"])
    assert _require_json_dict(raw_signals["000001.SZ"])["target_position"] == pytest.approx(
        expected_target
    )
    assert _require_json_dict(raw_signals["000001.SZ"])[
        "local_intended_target_position_before_position_sizing"
    ] == pytest.approx(0.05)
    written = json.loads(plan_path.read_text(encoding="utf-8"))
    assert written["plan_metadata"]["evaluation_target_source"] == evaluation_target_source
    assert written["trading_plan"]["source"] == "policy_raw_signal_converter_v1"
    assert written["trading_plan"]["total_value"] == (0.0 if empty_orders else 1500.0)
    evidence = written["trader_evidence"]
    assert evidence["signals"]["count"] == len(written["signals"]) == 1
    assert evidence["plan_summary"] == {
        "status": "no_orders" if empty_orders else "success",
        "order_count": 0 if empty_orders else 2,
    }
    assert evidence["stock_selection_snapshot_path"] == "frozen_selector.json"
    assert evidence["governance"] == {"sources": {"policy": "frozen_policy"}}
    adapter = written["diagnostics"]["policy_raw_order_adapter"]
    assert written["diagnostics"]["executable_orders"]["order_count"] == adapter["order_builder"]["order_count"]
    assert ("position_sizing" in adapter["excluded_layers"]) is position_sizing_excluded
    assert adapter["source_field"] == (
        "rl_target_position_seat_local"
        if evaluation_target_source == "policy_raw_seat_local"
        else "rl_target_position_seat_local_after_budget"
    )
    assert "cash" in adapter["retained_execution_constraints"]
    assert adapter["position_coverage"]["status"] == "ok"

    svc._replace_generated_plan_orders_with_policy_raw(
        plan_path=plan_path,
        trader_type="trend",
        as_of_date="2026-07-31",
        account_config={
            "total_value": 200000.0,
            "cash": 50000.0,
            "seats": {"trend": {"cash": 50000.0, "positions": {"000001.SZ": {"shares_total": 100}}}},
        },
        generation_config=svc.TradingPlanGenerationConfig(),
        evaluation_target_source=evaluation_target_source,
    )
    assert json.loads(plan_path.read_text(encoding="utf-8")) == written


def test_public_policy_raw_adapter_delegates_to_existing_implementation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    captured: dict[str, object] = {}

    def _fake_adapter(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {"status": "ok", "facts_only": True}

    monkeypatch.setattr(svc, "_replace_generated_plan_orders_with_policy_raw", _fake_adapter)
    config = svc.TradingPlanGenerationConfig()
    plan_path = tmp_path / "plan.json"

    result = svc.adapt_generated_plan_orders_from_policy_raw(
        plan_path=plan_path,
        trader_type="trend",
        as_of_date="2026-08-26",
        account_config={"cash": 50000.0},
        generation_config=config,
    )

    assert result == {"status": "ok", "facts_only": True}
    assert captured == {
        "plan_path": plan_path,
        "trader_type": "trend",
        "as_of_date": "2026-08-26",
        "account_config": {"cash": 50000.0},
        "generation_config": config,
        "evaluation_target_source": "policy_raw_seat_local",
    }


@pytest.mark.parametrize(
    ("raw_target", "evidence_state"),
    [(0.50, "present"), (0.0, "present"), (0.50, "missing"),
     (0.50, "empty"), (0.50, "malformed")],
)
def test_policy_raw_positive_target_executes_with_equal_seat_cash_cap(
    tmp_path: Path,
    monkeypatch,
    raw_target: float,
    evidence_state: str,
) -> None:
    from zservices.trading import (
        production_aligned_replay_service as svc,
        trading_plan_generation_service as plan_svc,
    )

    plan_path = tmp_path / "trading_plan_trend.json"
    plan_path.write_text(
        json.dumps(
            {
                "plan_metadata": {},
                "trading_plan": {"orders": [], "total_value": 99999.0},
                "signals": [],
                "trader_evidence": {
                    "as_of_date": "2026-07-31",
                    "trader_type": "trend",
                    "signals": {"count": 99},
                    "plan_summary": {"status": "old_formal_status", "order_count": 99},
                },
                "plan_inputs": {
                    "default": {
                        "portfolio_context": {
                            "seat_state_snapshot": {
                                "seats": {
                                    "trend": {
                                        "owner_trader": "trend",
                                        "status": "limited",
                                        "constraints_applied": ["no_owned_signals_today"],
                                        "approved_buying_power": 45000.0,
                                        "deployable_cash": 45000.0,
                                        "cash": 45000.0,
                                        "seat_to_account_position_scale": 0.225,
                                        "feature_snapshot": {"total_capital_estimate": 45000.0},
                                        "positions_summary": {"symbol_count": 0},
                                    }
                                }
                            }
                        }
                    }
                },
                "diagnostics": {
                    "trader": {
                        "rl_serving_summary": {
                            "active_symbols": ["000001.SZ"],
                            "policy_raw_target_rows": [
                                {
                                    "symbol": "000001.SZ",
                                    "action_hint": "buy",
                                    "rl_target_position_seat_local": raw_target,
                                    "rl_current_position_seat_local": 0.0,
                                    "seat_to_account_position_scale": 0.225,
                                }
                            ],
                        }
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    original_payload = json.loads(plan_path.read_text(encoding="utf-8"))
    if evidence_state == "missing":
        original_payload.pop("trader_evidence")
    elif evidence_state == "empty":
        original_payload["trader_evidence"] = {}
    elif evidence_state == "malformed":
        original_payload["trader_evidence"] = ["invalid_evidence"]
    plan_path.write_text(json.dumps(original_payload), encoding="utf-8")
    monkeypatch.setattr(plan_svc, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(plan_svc, "try_get_last_close_price", lambda **kwargs: 10.0)

    result = svc._replace_generated_plan_orders_with_policy_raw(
        plan_path=plan_path,
        trader_type="trend",
        as_of_date="2026-07-31",
        account_config={
            "total_value": 200000.0,
            "cash": 200000.0,
            "seats": {"trend": {"cash": 45000.0, "positions": {}}},
        },
        generation_config=svc.TradingPlanGenerationConfig(),
    )

    assert result["order_count"] == (1 if raw_target > 0.0 else 0)
    written = json.loads(plan_path.read_text(encoding="utf-8"))
    adapter = written["diagnostics"]["policy_raw_order_adapter"]
    order_builder = adapter["order_builder"]
    orders = written["trading_plan"]["orders"]
    if raw_target > 0.0:
        trend_budget = order_builder["seat_budget_guard"]["seats"]["trend"]
        assert trend_budget["status"] == "active"
        assert trend_budget["initial_budget"] == 45000.0
        assert orders[0]["value"] <= 45000.0
    assert written["trading_plan"]["total_value"] == pytest.approx(
        sum(order["value"] for order in orders)
    )
    from zservices.trading.trading_plan_offline_evaluation_service import _extract_trader_evidence

    evidence = _extract_trader_evidence(written)
    assert evidence is not None
    if evidence_state == "present":
        assert evidence["signals"] == {"count": len(written["signals"])}
        assert evidence["plan_summary"] == {
            "status": "success" if orders else "no_orders",
            "order_count": len(orders),
        }
    else:
        assert written.get("trader_evidence") == original_payload.get("trader_evidence")
        assert ("trader_evidence" in written) == ("trader_evidence" in original_payload)
        assert evidence["version"] == "fallback_v0"
        assert "plan_summary" not in evidence


def test_replace_generated_plan_orders_with_policy_raw_rejects_missing_held_symbol(
    tmp_path: Path,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    plan_path = tmp_path / "trading_plan_trend.json"
    plan_path.write_text(
        json.dumps(
            {
                "signals": [],
                "plan_inputs": {
                    "default": {
                        "portfolio_context": {
                            "seat_state_snapshot": {
                                "seats": {
                                    "trend": {
                                        "positions_summary": {"symbol_count": 1}
                                    }
                                }
                            }
                        }
                    }
                },
                "diagnostics": {
                    "trader": {
                        "rl_serving_summary": {
                            "active_symbols": ["000001.SZ"],
                            "policy_raw_target_rows": [
                                {
                                    "symbol": "000001.SZ",
                                    "rl_target_position_seat_local": 0.2,
                                    "rl_current_position_seat_local": 0.0,
                                    "seat_to_account_position_scale": 0.25,
                                }
                            ],
                        }
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    original_plan_bytes = plan_path.read_bytes()
    with pytest.raises(ValueError, match="policy_raw_signal_position_coverage_mismatch"):
        svc._replace_generated_plan_orders_with_policy_raw(
            plan_path=plan_path,
            trader_type="trend",
            as_of_date="2026-07-31",
            account_config={
                "total_value": 200000.0,
                "cash": 50000.0,
                "seats": {"trend": {"cash": 50000.0, "positions": {"000002.SZ": {"shares_total": 100}}}},
            },
            generation_config=svc.TradingPlanGenerationConfig(),
        )
    assert plan_path.read_bytes() == original_plan_bytes


@pytest.mark.parametrize(
    "evaluation_target_source",
    ["policy_raw_seat_local", "policy_raw_seat_local_after_budget"],
)
def test_policy_raw_target_source_is_research_equal_seat_only(
    evaluation_target_source: str,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    report = svc.run_production_aligned_replay(
        svc.ProductionAlignedReplayRequest(
            start_date="2026-07-01",
            end_date="2026-07-31",
            runtime_channel="official",
            alignment_mode="formal-current",
            evaluation_seat_allocation_mode="production",
            evaluation_target_source=evaluation_target_source,
        )
    )

    assert report["status"] == "error"
    assert report["error"] == "official_runtime_channel_cannot_use_policy_raw_target_source"


def test_default_team_target_requires_production_allocation() -> None:
    from zservices.trading import production_aligned_replay_service as svc

    report = svc.run_production_aligned_replay(
        svc.ProductionAlignedReplayRequest(
            start_date="2026-07-01",
            end_date="2026-07-31",
            trader_types=["default"],
            runtime_channel="research_default_team_equal_seat_guard",
            alignment_mode="formal-current",
            evaluation_seat_allocation_mode="equal_seat",
            evaluation_target_source="formal_current",
            write_reports=False,
        )
    )

    assert report["status"] == "error"
    assert report["reason"] == "invalid_research_override_request"
    assert "default_team_target_requires_production_allocation" in str(report["error"])


def test_current_incumbents_alignment_rejects_missing_identity_contract(tmp_path: Path) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    alignment = svc._build_current_incumbents_plan_alignment(
        plan_root=tmp_path,
        trading_days=["2026-01-05"],
        trader_types=["trend"],
        current_incumbents_snapshot={"rl_incumbents": {"by_trader": {}}},
    )

    assert alignment["status"] == "mismatch"
    assert alignment["can_be_used_for_replace_decision"] is False
    assert alignment["reason"] == "identity_contract_missing"


def test_official_replay_rejects_research_experiment_flags() -> None:
    from zservices.trading import production_aligned_replay_service as svc

    report = svc.run_production_aligned_replay(
        svc.ProductionAlignedReplayRequest(
            start_date="2026-07-01",
            end_date="2026-07-31",
            runtime_channel="official",
            research_experiment_flags={"diagnostic": True},
            write_reports=False,
        )
    )

    assert report["status"] == "error"
    assert report["reason"] == "invalid_research_override_request"
    assert "official_runtime_channel_cannot_use_research_experiment_flags" in str(report["error"])


def test_research_replay_rejects_unregistered_experiment_flags() -> None:
    from zservices.trading import production_aligned_replay_service as svc

    report = svc.run_production_aligned_replay(
        svc.ProductionAlignedReplayRequest(
            start_date="2026-07-01",
            end_date="2026-07-31",
            runtime_channel="research_test",
            research_experiment_flags={"diagnostic": True},
            write_reports=False,
        )
    )

    assert report["status"] == "error"
    assert report["reason"] == "invalid_research_override_request"
    assert "research_experiment_flags_not_supported" in str(report["error"])


def test_research_replay_accepts_registered_selector_order_control_only_for_policy_raw() -> None:
    from zservices.trading import production_aligned_replay_service as svc

    report = svc.run_production_aligned_replay(
        svc.ProductionAlignedReplayRequest(
            start_date="2026-07-01",
            end_date="2026-07-31",
            trader_types=["opportunistic"],
            runtime_channel="research_selector_order",
            alignment_mode="formal-current",
            evaluation_seat_allocation_mode="equal_seat",
            evaluation_target_source="policy_raw_seat_local",
            research_experiment_flags={"preserve_selector_candidate_order_v1": True},
            write_reports=False,
        )
    )

    assert report["reason"] != "invalid_research_override_request"


def test_selector_order_control_rejects_formal_target_source() -> None:
    from zservices.trading import production_aligned_replay_service as svc

    report = svc.run_production_aligned_replay(
        svc.ProductionAlignedReplayRequest(
            start_date="2026-07-01",
            end_date="2026-07-31",
            runtime_channel="research_selector_order_formal_target",
            evaluation_target_source="formal_current",
            research_experiment_flags={"preserve_selector_candidate_order_v1": True},
            write_reports=False,
        )
    )

    assert report["status"] == "error"
    assert report["reason"] == "invalid_research_override_request"
    assert "selector_candidate_order_control_requires_policy_raw_target_source" in str(report["error"])


def test_frozen_account_digest_includes_account_snapshot_facts(tmp_path: Path) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    first_root = tmp_path / "run_a" / "account_snapshot_history"
    second_root = tmp_path / "run_b" / "account_snapshot_history"
    first_root.mkdir(parents=True)
    second_root.mkdir(parents=True)
    base = {
        "schema_version": 1,
        "as_of_date": "2026-07-22",
        "cash": 200000.0,
        "positions": {},
        "seat_cash_by_id": {"stable": 45000.0},
    }
    first = {**base, "seats": {"stable": {"cash": 200000.0, "positions": {}}}}
    second = {**base, "seats": {"stable": {"cash": 200000.0, "positions": {}}}}
    (first_root / "2026-07-22_account_snapshot.json").write_text(
        json.dumps(first), encoding="utf-8"
    )
    (second_root / "2026-07-22_account_snapshot.json").write_text(
        json.dumps(second), encoding="utf-8"
    )

    first_digest = svc._content_digest_for_file_set(
        root=first_root,
        pattern="*_account_snapshot.json",
        source_kind="account_snapshot_root",
        ignored_json_keys=frozenset(),
    )
    second_digest = svc._content_digest_for_file_set(
        root=second_root,
        pattern="*_account_snapshot.json",
        source_kind="account_snapshot_root",
        ignored_json_keys=frozenset(),
    )
    assert first_digest["content_digest"] == second_digest["content_digest"]

    second["cash"] = 199000.0
    (second_root / "2026-07-22_account_snapshot.json").write_text(
        json.dumps(second), encoding="utf-8"
    )
    changed_digest = svc._content_digest_for_file_set(
        root=second_root,
        pattern="*_account_snapshot.json",
        source_kind="account_snapshot_root",
        ignored_json_keys=frozenset(),
    )
    assert first_digest["content_digest"] != changed_digest["content_digest"]


def test_selector_digest_ignores_nested_run_metadata_but_binds_selection_content(
    tmp_path: Path,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    first_root = tmp_path / "selector_a"
    second_root = tmp_path / "selector_b"
    first_root.mkdir()
    second_root.mkdir()
    payload = {
        "generated_at": "2026-11-06T08:00:00Z",
        "trace_id": "trace-a",
        "stock_selection_by_trader": {
            "stable": {
                "trace_id": "trace-a:stable",
                "selected_symbols": ["000001.SZ"],
            }
        },
    }
    changed_metadata = {
        **payload,
        "generated_at": "2026-11-06T10:00:00Z",
        "trace_id": "trace-b",
        "stock_selection_by_trader": {
            "stable": {
                "trace_id": "trace-b:stable",
                "selected_symbols": ["000001.SZ"],
            }
        },
    }
    first_path = first_root / "2026-11-05_stock_selection_by_trader.json"
    second_path = second_root / first_path.name
    first_path.write_text(json.dumps(payload), encoding="utf-8")
    second_path.write_text(json.dumps(changed_metadata), encoding="utf-8")

    first = svc._content_digest_for_file_set(
        root=first_root,
        pattern="*_stock_selection_by_trader.json",
        source_kind="selector_snapshot_root",
        ignored_json_keys=frozenset({"generated_at", "trace_id"}),
    )
    second = svc._content_digest_for_file_set(
        root=second_root,
        pattern="*_stock_selection_by_trader.json",
        source_kind="selector_snapshot_root",
        ignored_json_keys=frozenset({"generated_at", "trace_id"}),
    )
    assert first["content_digest"] == second["content_digest"]

    changed_metadata["stock_selection_by_trader"]["stable"]["selected_symbols"] = ["000002.SZ"]
    second_path.write_text(json.dumps(changed_metadata), encoding="utf-8")
    changed = svc._content_digest_for_file_set(
        root=second_root,
        pattern="*_stock_selection_by_trader.json",
        source_kind="selector_snapshot_root",
        ignored_json_keys=frozenset({"generated_at", "trace_id"}),
    )
    assert first["content_digest"] != changed["content_digest"]


def test_policy_raw_equal_seat_account_seed_requires_four_full_50k_sleeves(
    tmp_path: Path,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    account_root = tmp_path / "research_account"
    history_root = account_root / "account_snapshot_history"
    history_root.mkdir(parents=True)

    def _write_seed(*, per_seat_cash: float) -> None:
        (history_root / "2026-07-01_account_snapshot.json").write_text(
            json.dumps(
                {
                    "as_of_date": "2026-07-01",
                    "cash": 200000.0,
                    "positions": {},
                    "seat_cash_by_id": {
                        "stable": per_seat_cash,
                        "trend": per_seat_cash,
                        "opportunistic": per_seat_cash,
                        "explorer": per_seat_cash,
                    },
                    "seats": {
                        seat_id: {"cash": per_seat_cash, "positions": {}}
                        for seat_id in ("stable", "trend", "opportunistic", "explorer")
                    },
                }
            ),
            encoding="utf-8",
        )

    _write_seed(per_seat_cash=45000.0)
    invalid = svc._validate_policy_raw_equal_seat_account_seed(
        account_snapshot_root=account_root
    )
    assert invalid["status"] == "error"
    assert str(invalid["reason"]).startswith("seat_initial_capital_mismatch")

    _write_seed(per_seat_cash=50000.0)
    valid = svc._validate_policy_raw_equal_seat_account_seed(
        account_snapshot_root=account_root
    )
    assert valid["status"] == "ok"
    assert valid["contract_version"] == svc.POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
    assert valid["total_initial_capital"] == pytest.approx(200000.0)
    assert valid["per_seat_initial_capital"] == pytest.approx(50000.0)


@pytest.mark.parametrize(
    ("overrides", "expected_issue"),
    [
        ({}, None),
        ({"seat_deployable_cash_by_id": {"trend": 0.0}}, "seat_initial_deployable_cash_mismatch"),
        ({"seat_reserved_cash_by_id": {"trend": 1000.0}}, "seat_initial_deployable_cash_mismatch"),
        ({"cash": "NaN"}, "team_initial_capital_mismatch"),
    ],
)
def test_policy_raw_equal_seat_seed_checks_effective_cash(
    tmp_path: Path, overrides: dict[str, object], expected_issue: str | None,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    history = tmp_path / "account_snapshot_history"
    history.mkdir()
    seed = {
        "as_of_date": "2026-07-01",
        "cash": 200000.0,
        "positions": {},
        "seats": {
            seat_id: {"cash": 50000.0, "positions": {}}
            for seat_id in ("stable", "trend", "opportunistic", "explorer")
        },
        **overrides,
    }
    (history / "2026-07-01_account_snapshot.json").write_text(json.dumps(seed), encoding="utf-8")

    receipt = svc._validate_policy_raw_equal_seat_account_seed(account_snapshot_root=tmp_path)
    if expected_issue is None:
        assert receipt["status"] == "ok"
    else:
        assert receipt["status"] == "error"
        assert str(receipt["reason"]).startswith(f"{expected_issue}:")


def test_replay_summary_does_not_infer_valid_decisions_from_non_hold_activity() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    report = {
        "results": {
            "explorer__25": {
                "effective_25d_evidence": {
                    "status": "ok",
                    "reason": "ok",
                    "days_total": 25,
                    "days_with_any_signal": 25,
                    "effective_signal_ratio": 1.0,
                }
            }
        }
    }

    summary = svc._summarize_effective_25d_evidence(
        offline_eval_report=report,
        trader_types=["explorer"],
    )
    explorer = _require_json_path(summary, "by_trader", "explorer")
    assert summary["status"] == "insufficient"
    assert explorer["status"] == "insufficient"
    assert explorer["reason"] == "valid_decision_evidence_missing_rebuild_required"
    assert explorer["days_with_valid_decision"] is None
    assert explorer["valid_decision_ratio"] is None


def test_replay_summary_marks_non_25d_report_not_applicable() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    summary = svc._summarize_effective_25d_evidence(
        offline_eval_report={
            "results": {
                "explorer__10": {
                    "effective_25d_evidence": {
                        "status": "not_applicable",
                        "reason": "non_25d_horizon",
                    }
                }
            }
        },
        trader_types=["explorer"],
    )

    assert summary == {
        "status": "not_applicable",
        "reason": "non_25d_horizon",
        "by_trader": {},
        "insufficient_traders": [],
        "facts_only": True,
    }


def test_production_aligned_replay_latest_only_uses_latest_complete_day(tmp_path: Path, monkeypatch) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    plan_root = tmp_path / "plans"
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_aligned_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")
    for day in ["2026-01-05", "2026-01-06", "2026-01-07"]:
        write_plan_file(plan_root, day, "default")
        write_plan_file(plan_root, day, "stable")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=["2026-01-05", "2026-01-06", "2026-01-07"], error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())

    calls: list[dict] = []

    def _fake_generate(**kwargs):
        calls.append(dict(kwargs))
        return {"status": "ok", "summary": "demo", "artifacts": {"history": "runtime_data/demo.json"}}

    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", _fake_generate)

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-07",
        trader_types=["default", "stable"],
        plan_root=str(plan_root),
        write_reports=False,
    )

    assert report["status"] == "ok"
    assert report["alignment_mode"] == "historical-baseline"
    results = _require_json_dict(report["results"])
    assert results["selected_window_ends"] == ["2026-01-07"]
    assert len(calls) == 1
    assert calls[0]["window_end"] == "2026-01-07"
    assert calls[0]["write"] is False
    assert _require_json_dict(results["plan_coverage_after"])["missing_days_union_count"] == 0


def test_current_incumbents_plan_alignment_requires_frozen_selector_and_rl_identities(tmp_path: Path) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    plan_root = tmp_path / "plans"
    day = "2026-01-05"
    plan_path = plan_root / day / "trading_plan_stable.json"
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    plan_path.write_text(
        json.dumps(
            {
                "plan_metadata": {
                    "stock_selection": {
                        "stock_selector_version_id": "selector-current",
                    },
                    "rl_runtime": {
                        "incumbents_by_trader": {
                            "stable": {
                                "artifact_id": "stable-artifact",
                                "run_id": "stable-run",
                                "manifest_path": "/app/runtime_data/training_runs/stable-run/manifest.json",
                                "signature_digest": "stable-signature",
                            }
                        }
                    }
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    snapshot = {
        "stock_selector": {"version_id": "selector-current"},
        "rl_incumbents": {
            "identity_contract_version": "rl_incumbent_identity_v1",
            "by_trader": {
                "stable": {
                    "artifact_id": "stable-artifact",
                    "run_id": "stable-run",
                    "manifest_path": "/app/runtime_data/training_runs/stable-run/manifest.json",
                    "signature_digest": "stable-signature",
                }
            },
        }
    }

    alignment = svc._build_current_incumbents_plan_alignment(
        plan_root=plan_root,
        trading_days=[day],
        trader_types=["stable"],
        current_incumbents_snapshot=snapshot,
    )

    assert alignment["status"] == "ok"
    assert alignment["can_be_used_for_replace_decision"] is True

    selector_mismatch_snapshot = {
        **snapshot,
        "stock_selector": {"version_id": "selector-other"},
    }
    selector_mismatch = svc._build_current_incumbents_plan_alignment(
        plan_root=plan_root,
        trading_days=[day],
        trader_types=["stable"],
        current_incumbents_snapshot=selector_mismatch_snapshot,
    )
    assert selector_mismatch["status"] == "mismatch"
    assert _require_json_path(selector_mismatch, "by_trader", "stable")["mismatch_fields"] == [
        "stock_selector_version_id"
    ]

    selector_snapshot_path = tmp_path / "selector_snapshot.json"
    selector_snapshot_path.write_text(
        json.dumps(
            {
                "stock_selection_by_trader": {
                    "stable": {"diagnostics": {"model_path": "/app/models/stable.pkl"}}
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    plan_payload = json.loads(plan_path.read_text(encoding="utf-8"))
    plan_payload["plan_metadata"]["stock_selection"]["snapshot_path"] = str(
        selector_snapshot_path.as_posix()
    )
    plan_path.write_text(json.dumps(plan_payload, ensure_ascii=False), encoding="utf-8")
    per_trader_selector_snapshot = {
        **snapshot,
        "stock_selector": {
            "version_id": "different-aggregate-version",
            "model_path_by_trader": {"stable": "/app/models/stable.pkl"},
        },
    }
    per_trader_alignment = svc._build_current_incumbents_plan_alignment(
        plan_root=plan_root,
        trading_days=[day],
        trader_types=["stable"],
        current_incumbents_snapshot=per_trader_selector_snapshot,
    )
    assert per_trader_alignment["status"] == "ok"
    assert _require_json_path(per_trader_alignment, "by_trader", "stable")["expected_stock_selector_model_path"] == (
        "/app/models/stable.pkl"
    )

    per_trader_selector_snapshot["stock_selector"] = {
        **_require_json_path(per_trader_selector_snapshot, "stock_selector"),
        "model_path_by_trader": {"stable": "/app/models/other.pkl"},
    }
    per_trader_mismatch = svc._build_current_incumbents_plan_alignment(
        plan_root=plan_root,
        trading_days=[day],
        trader_types=["stable"],
        current_incumbents_snapshot=per_trader_selector_snapshot,
    )
    assert _require_json_path(per_trader_mismatch, "by_trader", "stable")["mismatch_fields"] == [
        "stock_selector_model_path"
    ]

    mismatched_snapshot = dict(snapshot)
    mismatched_snapshot["rl_incumbents"] = {
        **_require_json_dict(snapshot["rl_incumbents"]),
        "by_trader": {
            "stable": {
                **_require_json_path(snapshot, "rl_incumbents", "by_trader", "stable"),
                "artifact_id": "other-artifact",
            }
        },
    }
    mismatch = svc._build_current_incumbents_plan_alignment(
        plan_root=plan_root,
        trading_days=[day],
        trader_types=["stable"],
        current_incumbents_snapshot=mismatched_snapshot,
    )
    qualified = svc._apply_incumbent_identity_qualification(
        qualification={
            "status": "ok",
            "can_be_used_for_replace_decision": True,
            "required_for_replace_decision": True,
            "reason": "full_coverage_current_fair25d",
        },
        identity_alignment=mismatch,
    )

    assert mismatch["status"] == "mismatch"
    assert _require_json_path(mismatch, "by_trader", "stable")["mismatch_fields"] == ["artifact_id"]
    assert qualified["status"] == "incumbent_identity_mismatch"
    assert qualified["can_be_used_for_replace_decision"] is False


@pytest.mark.parametrize("state", ["missing_registry", "valid", "legacy", "missing_model"])
def test_stock_selector_snapshot_reads_registry_without_bootstrap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str,
) -> None:
    from zservices.trading import (
        production_aligned_replay_service as svc,
        stock_selector_config_registry as registry_module,
    )

    registry_root = tmp_path / "runtime"
    registry = registry_module.StockSelectorConfigRegistry(base_dir=str(registry_root))
    model_path = tmp_path / "trend.pkl"
    manifest_path = tmp_path / "selector_manifest.json"
    manifest_path.write_text("{}", encoding="utf-8")
    if state != "missing_model":
        model_path.write_bytes(b"frozen-selector-model")
    registry_path = registry_root / "stock_selector_registry__global.json"
    if state != "missing_registry":
        current = {
            "version_id": "selector-current",
            "config": {"lgbm_ranker_model_paths": {"trend": model_path.as_posix()}},
        }
        if state != "legacy":
            current["metadata"] = {"manifest_path": manifest_path.as_posix()}
        registry_path.write_text(json.dumps({"current": current}), encoding="utf-8")
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    def reject_bootstrap(*, env_tag: str) -> None:
        pytest.fail(f"snapshot tried to bootstrap registry: {env_tag}")

    monkeypatch.setattr(registry, "ensure_bootstrap_defaults", reject_bootstrap)
    monkeypatch.setattr(registry_module, "_get_default_stock_selector_config_registry", lambda: registry)
    first = svc._build_stock_selector_snapshot()
    assert svc._build_stock_selector_snapshot() == first
    assert first["status"] == ("ok" if state == "valid" else "error")
    assert first["version_id"] == ("" if state == "missing_registry" else "selector-current")
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before


def test_stock_selector_snapshot_wires_per_trader_model_paths_into_plan_alignment(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    model_path = tmp_path / "trend.pkl"
    model_path.write_bytes(b"model")
    manifest_path = tmp_path / "selector_manifest.json"
    manifest_path.write_text("{}", encoding="utf-8")

    class _Registry:
        def get_current(self, env_tag: str) -> dict[str, object]:
            assert env_tag == "global"
            return {
                "version_id": "aggregate-current",
                "config": {"lgbm_ranker_model_paths": {"trend": model_path.as_posix()}},
                "metadata": {"manifest_path": manifest_path.as_posix()},
            }

        def resolve_current_activation(self, *, env_tag: str) -> dict[str, object]:
            assert env_tag == "global"
            return {
                "status": "ok",
                "version_id": "aggregate-current",
                "registry_updated_at": "2026-01-04T17:00:00",
                "plan_dates_must_be_strictly_after": "2026-01-04",
                "model_path_by_trader": {"trend": model_path.as_posix()},
            }

    monkeypatch.setattr(
        svc,
        "get_stock_selector_config_registry",
        lambda *, bootstrap: _Registry(),
    )
    selector_snapshot = svc._build_stock_selector_snapshot()
    assert selector_snapshot["model_paths"] == {"trend": model_path.as_posix()}
    assert selector_snapshot["model_path_by_trader"] == {"trend": model_path.as_posix()}

    day = "2026-01-05"
    frozen_selector_path = tmp_path / "frozen_selector.json"
    frozen_selector_path.write_text(
        json.dumps(
            {
                "stock_selection_by_trader": {
                    "trend": {"diagnostics": {"model_path": model_path.as_posix()}}
                }
            }
        ),
        encoding="utf-8",
    )
    plan_root = tmp_path / "plans"
    plan_path = plan_root / day / "trading_plan_trend.json"
    plan_path.parent.mkdir(parents=True)
    plan_path.write_text(
        json.dumps(
            {
                "plan_metadata": {
                    "stock_selection": {
                        "stock_selector_version_id": "older-aggregate-version",
                        "snapshot_path": frozen_selector_path.as_posix(),
                    },
                    "rl_runtime": {
                        "incumbents_by_trader": {
                            "trend": {
                                "artifact_id": "trend-artifact",
                                "run_id": "trend-run",
                                "manifest_path": "/app/trend/manifest.json",
                                "signature_digest": "trend-signature",
                            }
                        }
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    alignment = svc._build_current_incumbents_plan_alignment(
        plan_root=plan_root,
        trading_days=[day],
        trader_types=["trend"],
        current_incumbents_snapshot={
            "stock_selector": selector_snapshot,
            "rl_incumbents": {
                "identity_contract_version": "rl_incumbent_identity_v1",
                "by_trader": {
                    "trend": {
                        "artifact_id": "trend-artifact",
                        "run_id": "trend-run",
                        "manifest_path": "/app/trend/manifest.json",
                        "signature_digest": "trend-signature",
                    }
                },
            },
        },
    )
    assert alignment["status"] == "ok"
    assert _require_json_path(alignment, "by_trader", "trend")["expected_stock_selector_model_path"] == (
        model_path.as_posix()
    )


def test_formal_current_selector_snapshot_root_validation_rejects_historical_models(
    tmp_path: Path,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    day = "2026-01-05"
    snapshot_root = tmp_path / "selector_snapshots"
    snapshot_root.mkdir()
    (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text(
        json.dumps(
            {
                "as_of_date": day,
                "stock_selector_version_id": "selector-old",
                "stock_selection_by_trader": {
                    "stable": {
                        "diagnostics": {"model_path": "/app/models/stable-old.pkl"}
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    result = svc._validate_current_selector_snapshot_root(
        snapshot_root=snapshot_root,
        trading_days=[day],
        trader_types=["stable"],
        current_incumbents_snapshot={
            "stock_selector": {
                "version_id": "selector-current",
                "model_path_by_trader": {
                    "stable": "/app/models/stable-current.pkl"
                },
            }
        },
    )

    assert result["status"] == "mismatch"
    assert result["issue_count"] == 1
    assert _require_json_dict(_require_json_list(result["issue_samples"])[0])["issue"] == (
        "stock_selector_model_path_mismatch"
    )


def test_formal_current_selector_snapshot_root_validation_accepts_current_models(
    tmp_path: Path,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    day = "2026-01-05"
    model_path = "/app/models/stable-current.pkl"
    snapshot_root = tmp_path / "selector_snapshots"
    snapshot_root.mkdir()
    (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text(
        json.dumps(
            {
                "as_of_date": day,
                "stock_selector_version_id": "selector-current",
                "stock_selection_by_trader": {
                    "stable": {"diagnostics": {"model_path": model_path}}
                },
            }
        ),
        encoding="utf-8",
    )

    result = svc._validate_current_selector_snapshot_root(
        snapshot_root=snapshot_root,
        trading_days=[day],
        trader_types=["stable"],
        current_incumbents_snapshot={
            "stock_selector": {
                "version_id": "selector-current",
                "model_path_by_trader": {"stable": model_path},
            }
        },
    )

    assert result["status"] == "ok"
    assert result["checked_snapshot_count"] == 1
    assert result["issue_count"] == 0


def test_formal_current_selector_snapshot_root_validation_rejects_pre_activation_days(
    tmp_path: Path,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    day = "2026-08-09"
    snapshot_root = tmp_path / "selector_snapshots"
    snapshot_root.mkdir()

    result = svc._validate_current_selector_snapshot_root(
        snapshot_root=snapshot_root,
        trading_days=[day],
        trader_types=["stable"],
        current_incumbents_snapshot={
            "stock_selector": {
                "version_id": "selector-current",
                "model_path_by_trader": {"stable": "/app/models/stable.pkl"},
                "registry_activation": {
                    "status": "ok",
                    "registry_updated_at": "2026-08-09T17:00:31",
                    "plan_dates_must_be_strictly_after": "2026-08-09",
                },
            }
        },
    )

    assert result["status"] == "mismatch"
    assert result["reason"] == "current_selector_snapshot_predates_explicit_activation"
    assert _require_json_dict(_require_json_list(result["issue_samples"])[0])["issue"] == (
        "selector_snapshot_predates_explicit_activation"
    )


def test_formal_current_selector_snapshot_root_accepts_pre_activation_days_for_explicit_override(
    tmp_path: Path,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    day = "2026-08-09"
    model_path = "/app/models/stable.pkl"
    snapshot_root = tmp_path / "selector_snapshots"
    snapshot_root.mkdir()
    (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text(
        json.dumps(
            {
                "as_of_date": day,
                "stock_selector_version_id": "selector-current",
                "stock_selection_by_trader": {
                    "stable": {"diagnostics": {"model_path": model_path}}
                },
            }
        ),
        encoding="utf-8",
    )

    result = svc._validate_current_selector_snapshot_root(
        snapshot_root=snapshot_root,
        trading_days=[day],
        trader_types=["stable"],
        current_incumbents_snapshot={
            "stock_selector": {
                "version_id": "selector-current",
                "model_path_by_trader": {"stable": model_path},
                "registry_activation": {
                    "status": "ok",
                    "registry_updated_at": "2026-08-09T17:00:31",
                    "plan_dates_must_be_strictly_after": "2026-08-09",
                },
            }
        },
        snapshot_is_explicit_override=True,
    )

    assert result["status"] == "ok"
    assert result["snapshot_is_explicit_override"] is True
    assert result["activation_boundary_enforced"] is False
    assert result["pre_activation_day_count"] == 1
    assert result["historical_override_only"] is True
    assert result["checked_snapshot_count"] == 1


def test_selector_temporal_qualification_blocks_pre_activation_override() -> None:
    from zservices.trading import production_aligned_replay_service as svc

    result = svc._apply_selector_temporal_qualification(
        qualification={
            "status": "ok",
            "required_for_replace_decision": True,
            "can_be_used_for_replace_decision": True,
        },
        selector_identity={
            "status": "ok",
            "historical_override_only": True,
            "pre_activation_days": ["2026-08-09"],
        },
    )

    assert result["status"] == "historical_selector_override"
    assert result["can_be_used_for_replace_decision"] is False
    assert result["reason"] == "current_fair25d_requires_post_explicit_activation_selector_window"


def test_effective_25d_evidence_blocks_fair25d_replace_when_any_trader_is_insufficient() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    evidence = svc._summarize_effective_25d_evidence(
        offline_eval_report={
                "results": {
                    "stable__25": {
                        "effective_25d_evidence": {
                            "status": "ok",
                            "days_with_valid_decision": 25,
                            "valid_decision_ratio": 1.0,
                        }
                    },
                    "explorer__25": {
                        "effective_25d_evidence": {
                            "status": "insufficient",
                            "reason": "insufficient_effective_25d_evidence",
                            "days_total": 25,
                            "days_with_any_signal": 18,
                            "days_with_valid_decision": 18,
                            "effective_signal_ratio": 0.72,
                            "valid_decision_ratio": 0.72,
                        }
                    },
            }
        },
        trader_types=["stable", "explorer"],
    )

    qualification = svc._apply_effective_25d_evidence_qualification(
        qualification={
            "status": "ok",
            "can_be_used_for_replace_decision": True,
            "required_for_replace_decision": True,
        },
        evidence=evidence,
    )

    assert evidence["insufficient_traders"] == ["explorer"]
    assert qualification["status"] == "insufficient_effective_25d_evidence"
    assert qualification["can_be_used_for_replace_decision"] is False
    assert qualification["reason"] == "current_fair25d_requires_effective_25d_evidence"


def test_production_aligned_replay_rejects_trajectory_capture_on_official_channel() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        trajectory_output_dir="runtime_data/training_runs/demo/formal_reference_eval/trajectories/challenger",
    )

    assert report["status"] == "error"
    assert report["reason"] == "invalid_research_override_request"
    assert "official_runtime_channel_cannot_write_research_trajectory" in str(report["error"])


def test_production_aligned_replay_blocks_formal_current_with_historical_only(tmp_path: Path, monkeypatch) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_aligned_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-07",
        trader_types=["default"],
        replay_mode="historical_artifacts_only",
        alignment_mode="formal-current",
        write_reports=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "formal_current_requires_current_aligned_replay_mode"
    assert _require_json_path(report["results"], "alignment_guard")["alignment_mode"] == "formal-current"


def test_production_aligned_replay_weekly_mode_backfills_missing_days(tmp_path: Path, monkeypatch) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    plan_root = tmp_path / "plans"
    snapshot_root = tmp_path / "snapshots"
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_aligned_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")
    snapshot_root.mkdir(parents=True, exist_ok=True)

    trading_days = [
        "2026-01-05",
        "2026-01-06",
        "2026-01-07",
        "2026-01-08",
        "2026-01-09",
        "2026-01-12",
        "2026-01-13",
        "2026-01-14",
        "2026-01-15",
        "2026-01-16",
    ]
    # 先只给每周最后一天，剩余缺口交给 backfill。
    for day in ["2026-01-09", "2026-01-16"]:
        write_plan_file(plan_root, day, "default")
        write_plan_file(plan_root, day, "stable")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())

    backfill_calls: list[dict] = []

    def _fake_backfill(**kwargs):
        backfill_calls.append(dict(kwargs))
        for day in trading_days:
            write_plan_file(plan_root, day, "default")
            write_plan_file(plan_root, day, "stable")
        return SimpleNamespace(
            considered_days=len(trading_days),
            days_with_missing_snapshot=0,
            missing_files_total=16,
            missing_files_by_trader={"default": 8, "stable": 8},
            files_written=16,
            errors=0,
        )

    monkeypatch.setattr(svc, "backfill_missing_trader_plans", _fake_backfill)

    eval_calls: list[dict] = []

    def _fake_generate(**kwargs):
        eval_calls.append(dict(kwargs))
        return {"status": "ok", "summary": f"offline_eval:{kwargs['window_end']}", "artifacts": {}}

    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", _fake_generate)

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-16",
        trader_types=["default", "stable"],
        replay_mode="rebuild_missing_artifacts",
        window_sampling="weekly",
        plan_root=str(plan_root),
        snapshot_root=str(snapshot_root),
        write_reports=False,
    )

    assert report["status"] == "ok"
    assert len(backfill_calls) == 1
    assert backfill_calls[0]["horizon_trading_days"] == len(trading_days)
    replay_config = backfill_calls[0]["plan_generation_config"]
    assert isinstance(replay_config, svc.TradingPlanGenerationConfig)
    assert replay_config.market_env_evidence_override is not None
    assert replay_config.market_env_evidence_override["source"] == "replay_pit_evidence_required"
    assert _require_json_dict(report["results"])["selected_window_ends"] == ["2026-01-09", "2026-01-16"]
    assert [call["window_end"] for call in eval_calls] == ["2026-01-09", "2026-01-16"]


def test_production_aligned_replay_historical_only_fails_when_plan_days_missing(tmp_path: Path, monkeypatch) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    plan_root = tmp_path / "plans"
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_aligned_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")
    write_plan_file(plan_root, "2026-01-05", "default")
    write_plan_file(plan_root, "2026-01-05", "stable")
    # 2026-01-06 缺 stable
    write_plan_file(plan_root, "2026-01-06", "default")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=["2026-01-05", "2026-01-06"], error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())

    called = {"eval": 0}

    def _fake_generate(**kwargs):
        called["eval"] += 1
        return {"status": "ok", "summary": "should_not_run"}

    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", _fake_generate)

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-06",
        trader_types=["default", "stable"],
        replay_mode="historical_artifacts_only",
        plan_root=str(plan_root),
        write_reports=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "historical_artifacts_missing_plan_days"
    assert called["eval"] == 0


@pytest.mark.parametrize(
    "target",
    ["formal_current", "policy_raw_seat_local", "policy_raw_seat_local_after_budget"],
)
def test_production_aligned_replay_rebuild_all_with_current_incumbents_uses_isolated_plan_root(
    tmp_path: Path,
    monkeypatch,
    target: str,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    runtime_dir = tmp_path / "runtime_data"
    offline_eval_override_path = tmp_path / "offline_eval_override.json"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    trading_days = ["2026-01-05", "2026-01-06", "2026-01-07"]
    for day in trading_days:
        payload = (
            {"candidate_universe_tradable": ["000001.SZ"]}
            if target in {"policy_raw_seat_local", "policy_raw_seat_local_after_budget"}
            else {}
        )
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text(json.dumps(payload), encoding="utf-8")
    if target in {"policy_raw_seat_local", "policy_raw_seat_local_after_budget"}:
        def frozen_market(**kwargs: object) -> dict[str, object]:
            market = _execution_alignment_fixture(svc)[1]
            market.update({"plan_date": kwargs["plan_date"], "execution_date": kwargs["execution_date"],
                "calendar": {"trading_days": [kwargs["plan_date"], kwargs["execution_date"]]}})
            return market

        monkeypatch.setattr(svc, "build_named_seat_execution_market_snapshot", frozen_market)
        monkeypatch.setattr(svc, "_replace_generated_plan_orders_with_policy_raw", lambda **_kwargs: {})
    write_valid_account_snapshots(runtime_dir, trading_days)
    if target in {"policy_raw_seat_local", "policy_raw_seat_local_after_budget"}:
        for path in (runtime_dir / "accounting" / "account_snapshot_history").glob("*.json"):
            payload = json.loads(path.read_text(encoding="utf-8"))
            for field in ("cash", "current_portfolio_value", "peak_portfolio_value", "day_start_portfolio_value", "intraday_peak_portfolio_value"):
                payload[field] = 200000.0
            payload["seats"] = _empty_formal_seats(cash=50000.0)
            payload["seat_cash_by_id"] = {seat: 50000.0 for seat in payload["seats"]}
            path.write_text(json.dumps(payload), encoding="utf-8")
    offline_eval_override_path.write_text(
        json.dumps(
            {
                "run_id": "fair25d_seed",
                "window_end": "2026-01-07",
                "status": "ok",
                "facts_only": True,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    registry_path = tmp_path / "incumbent_registry.json"
    manifest_path = tmp_path / "serving_manifest.json"
    manifest_path.write_text(json.dumps({"metadata": {
        "enable_sector_features": True, "enable_sector_raw_facts": False,
        "enable_sector_weak_moneyflow_features": False,
        "sector_features": {"calibration": {"ready": True, "model_version_id": "legacy_label"}},
    }}), encoding="utf-8")
    registry_path.write_text(json.dumps({"incumbents": {"stable": {
        "manifest_path": str(manifest_path),
    }}}), encoding="utf-8")
    monkeypatch.setattr(svc, "RL_INCIDENCE_REGISTRY_PATH", registry_path)
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: {
            "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
            "rl_incumbents": {"status": "ok", "by_trader": {}},
        },
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])
    monkeypatch.setattr(
        svc,
        "try_build_trading_plan_generation_config_from_ssot",
        lambda: svc.TradingPlanGenerationConfig(),
    )
    from zservices.training import rl_serving_runtime_observation as serving_inputs

    frozen_policy_config = {"schema_version": 1, "policy_version": "test_policy_v1"}
    frozen_policy_snapshot = {
        "schema_version": 1,
        "status": "ready",
        "config": frozen_policy_config,
        "config_sha256": svc._canonical_payload_digest(frozen_policy_config),
        "source": "config/system/trading_policy_config.json",
        "load_status": "success",
        "load_reason": "",
        "policy_version": "test_policy_v1",
        "policy_schema_version": 1,
    }
    monkeypatch.setattr(
        serving_inputs,
        "capture_initial_policy_config_snapshot",
        lambda: (dict(frozen_policy_config), dict(frozen_policy_snapshot)),
    )
    generate_calls: list[dict[str, Any]] = []

    def _fake_generate_plan(**kwargs):
        generate_calls.append(dict(kwargs))
        out_dir = Path(str(kwargs["output_dir"]))
        for trader_type in list(kwargs["trader_types"]):
            write_plan_file(out_dir.parent, out_dir.name, str(trader_type))
            if target in {"policy_raw_seat_local", "policy_raw_seat_local_after_budget"}:
                path = out_dir / f"trading_plan_{trader_type}.json"
                payload = json.loads(path.read_text(encoding="utf-8"))
                payload["plan_metadata"] = {"evaluation_target_source": target}
                payload["diagnostics"] = {"trader": {"rl_serving_summary": {"active_symbols": ["000001.SZ"],
                    "policy_raw_target_rows": [{"symbol": "000001.SZ", "rl_target_position_seat_local": 0.0,
                        "rl_target_position_seat_local_after_budget": 0.0,
                        "rl_current_position_seat_local": 0.0, "seat_to_account_position_scale": 0.25}]}}}
                path.write_text(json.dumps(payload), encoding="utf-8")

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)
    eval_calls: list[dict] = []
    scorecards: list[dict[str, object]] = []

    def _fake_eval(**kwargs):
        eval_calls.append(dict(kwargs))
        report = {"status": "ok", "summary": "ok", "artifacts": {}}
        scorecards.append(report)
        return report

    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", _fake_eval)
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-07",
        trader_types=["stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        account_snapshot_root=str(runtime_dir / "accounting"),
        generated_plan_root_base=str(generated_root),
        offline_eval_report_override_path=str(offline_eval_override_path),
        offline_eval_horizon_override=25,
        runtime_channel="research",
        alignment_mode="formal-current",
        evaluation_seat_allocation_mode="equal_seat",
        evaluation_target_source=target,
        evaluation_cost_model_snapshot=(
            {"commission": 0.0006, "slippage": 0.002, "model_id": "frozen_replay_fixture"}
            if target == "policy_raw_seat_local" else None
        ),
        write_reports=False,
    )

    assert report["status"] == "ok", report
    results = _require_json_dict(report["results"])
    frozen_inputs = _require_json_dict(results["frozen_replay_input_digests"])
    assert _require_json_dict(frozen_inputs["selector_snapshot"])["status"] == "ok"
    assert _require_json_dict(frozen_inputs["account_seed"])["status"] == "ok"
    request_payload = _require_json_dict(report["request"])
    assert request_payload["selector_snapshot_content_digest"]
    assert request_payload["account_seed_content_digest"]
    assert report["request_fingerprint"]
    shared_identity = _require_json_dict(results["shared_execution_condition_identity"])
    if target == "formal_current":
        assert shared_identity["evaluation_policy_config_snapshot"] == frozen_policy_snapshot
        assert generate_calls[0]["policy_config_override"] == frozen_policy_config
        assert generate_calls[0]["policy_config_override_source"] == "config/system/trading_policy_config.json"
    else:
        assert shared_identity["evaluation_policy_config_snapshot"]["config_sha256"] == frozen_policy_snapshot[
            "config_sha256"
        ]
    backfill = _require_json_dict(results["backfill"])
    effective_plan_root = str(results["effective_plan_root"])
    assert effective_plan_root.startswith(str(generated_root).replace("\\", "/"))
    assert backfill["replay_mode"] == "rebuild_all_with_current_incumbents"
    assert backfill["generated_days"] == len(trading_days)
    assert generate_calls
    cfg = generate_calls[0]["config"]
    assert cfg is not None
    if target == "policy_raw_seat_local":
        assert (cfg.commission, cfg.slippage, cfg.cost_model_id) == (0.0006, 0.002, "frozen_replay_fixture")
        assert (shared_identity["commission"], shared_identity["slippage"], shared_identity["cost_model_id"]) == (
            0.0006, 0.002, "frozen_replay_fixture",
        )
    assert int(cfg.offline_eval_horizon) == 25
    assert str(cfg.offline_eval_report_path).endswith("research_inputs/fair25d_evidence_seed.json")
    assert str(cfg.offline_eval_report_path).startswith(effective_plan_root)
    assert not hasattr(cfg, "arbitration_weights_last_path_override")
    assert not hasattr(cfg, "arbitration_weights_history_dir_override")
    assert len(eval_calls) == 1
    if target == "policy_raw_seat_local":
        assert eval_calls[0]["frozen_execution_cost_model"] == svc.ResolvedCostModel(
            0.0006, 0.002, "frozen_replay_fixture", "frozen_replay_request",
        )
    replay_items = _require_json_list(
        _require_json_dict(results["offline_eval_replay"])["items"]
    )
    scorecard_artifacts = _require_json_dict(replay_items[0])["artifacts"]
    from zservices.trading.offline_eval_history_source_policy import (
        stamp_offline_eval_artifact_identity,
    )
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_arbitration_weights as weights,
    )
    stamped_scorecard = stamp_offline_eval_artifact_identity(
        scorecards[0],
        evaluation_target_source=target,
        runtime_channel="research",
        alignment_mode="formal-current",
    )
    assert weights._validate_parent_scorecard_content_identity(
        parent_artifacts=scorecard_artifacts,
        scorecard_payload=stamped_scorecard,
    ) == {
        "status": "ok",
        "identity_scope": "offline_eval_scorecard_content_sha256_v1",
        "report_revision": "offline_eval_scorecard_v1",
        "content_digest": _require_json_dict(
            _require_json_dict(stamped_scorecard["artifacts"])["report_content_identity"]
        )["content_digest"],
        "facts_only": True,
    }
    assert eval_calls[0]["plan_root"] == effective_plan_root
    frozen_for_score = eval_calls[0]["frozen_execution_market_snapshots"]
    if target in {"formal_current", "policy_raw_seat_local", "policy_raw_seat_local_after_budget"}:
        assert frozen_for_score is not None
    if target in {"policy_raw_seat_local", "policy_raw_seat_local_after_budget"}:
        assert sorted(frozen_for_score) == trading_days[1:]
        assert frozen_for_score["2026-01-06"]["plan_date"] == "2026-01-05"
        assert frozen_for_score["2026-01-07"]["execution_date"] == "2026-01-07"
    assert backfill["offline_eval_horizon_override"] == 25
    assert backfill["evaluation_seat_allocation_mode"] == "equal_seat"
    assert report["evaluation_seat_allocation_mode"] == "equal_seat"
    assert _require_json_dict(report["request"])["evaluation_seat_allocation_mode"] == "equal_seat"
    assert str(cfg.evaluation_seat_allocation_mode) == "equal_seat"
    assert _require_json_dict(results["offline_eval_report_override"])["status"] == "loaded"
    offline_eval_seed = _require_json_dict(backfill["offline_eval_seed"])
    assert offline_eval_seed["status"] == "seeded"
    assert str(offline_eval_seed["path"]).startswith(effective_plan_root)
    assert str(offline_eval_seed["path"]).endswith("research_inputs/fair25d_evidence_seed.json")


@pytest.mark.parametrize("target", ["policy_raw_seat_local", "policy_raw_seat_local_after_budget"])
def test_research_rebuild_freezes_actual_sector_parameters_and_binds_resume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str,
) -> None:
    from tests.unit.zservices.sector.test_sector_feature_provider import _write_sector_calibration
    from zservices.sector.sector_feature_provider import load_sector_env_calibration_snapshot
    from zservices.trading import production_aligned_replay_service as svc
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_arbitration_weights as consumer,
    )
    from zservices.training.rl_training_runtime_training_setup_helpers import build_replay_sector_calibration_identity

    monkeypatch.chdir(tmp_path)
    latest = tmp_path / "runtime_data" / "sector_env_model_last.json"
    _write_sector_calibration(latest, high=0.2)
    seen: list[object] = []
    reports: list[dict[str, object]] = []
    original_entry = svc.generate_production_aligned_replay_report

    def capture_entry(**kwargs: Any) -> object:
        report = original_entry(**kwargs)
        reports.append(_require_json_dict(report))
        return report

    monkeypatch.setattr(svc, "generate_production_aligned_replay_report", capture_entry)

    class _SectorPatch:
        def __getattr__(self, name: str) -> Any:
            return getattr(monkeypatch, name)

        def setattr(self, *args: Any, **kwargs: Any) -> None:
            if len(args) == 3 and args[0] is svc and args[1] == "generate_trading_plan_for_date":
                consumer = args[2]

                def generate(**inputs: Any) -> object:
                    seen.append(load_sector_env_calibration_snapshot()["calibration"])
                    result = consumer(**inputs)
                    if len(seen) == 1:
                        _write_sector_calibration(latest, high=0.8)
                    return result

                monkeypatch.setattr(svc, "generate_trading_plan_for_date", generate)
                return
            monkeypatch.setattr(*args, **kwargs)

    test_production_aligned_replay_rebuild_all_with_current_incumbents_uses_isolated_plan_root(
        tmp_path, _SectorPatch(), target,
    )
    assert len(seen) == 3
    assert all(_require_json_dict(values)["heat_strength_high"] == 0.2 for values in seen)
    assert _require_json_dict(load_sector_env_calibration_snapshot()["calibration"])["heat_strength_high"] == 0.8
    report = reports[-1]
    request = _require_json_dict(report["request"])
    selection = _require_json_dict(request["selection_identity"])
    expected = {"stable": {
        "binding_version": "legacy_runtime_snapshot", "heat_strength_high": 0.2, "heat_strength_low": -0.2,
    }}
    assert selection["sector_calibration"] == expected
    incumbents = _require_json_dict(_require_json_dict(report["results"])["current_incumbents_snapshot"])
    assert svc.build_request_fingerprint(request_payload=request, current_incumbents_snapshot=incumbents) == report["request_fingerprint"]
    assert svc.build_request_fingerprint(request_payload=dict(request), current_incumbents_snapshot=incumbents) == report["request_fingerprint"]
    assert consumer._research_fair25d_request_fingerprint(
        request=request, current_incumbents_snapshot=incumbents,
    ) == report["request_fingerprint"]
    with monkeypatch.context() as previous_semantics:
        previous_semantics.setattr(svc, "REPLAY_SECTOR_INPUT_FREEZE_SEMANTICS", "retired_mutable_sector_input")
        old_fingerprint = svc.build_request_fingerprint(
            request_payload=request, current_incumbents_snapshot=incumbents,
        )
    assert old_fingerprint != report["request_fingerprint"]
    replay_path = tmp_path / "consumer_replay_report.json"
    replay_path.write_text(json.dumps(report), encoding="utf-8")
    classification = consumer._classify_research_fair25d_fingerprint_mismatch(
        runtime_payload={
            "run_id": report["run_id"],
            "request_fingerprint": report["request_fingerprint"],
            "runtime_channel": report["runtime_channel"],
            "trace_id": report["trace_id"],
            "request": request,
            "report_last_path": str(replay_path),
        },
        request=request,
        recorded_fingerprint=old_fingerprint, expected_fingerprint=str(report["request_fingerprint"]),
    )
    assert classification["status"] == "rejected"
    assert classification["reason"] == "research_fair25d_request_fingerprint_contract_mismatch"
    assert classification["current_incumbents_match_frozen"] is True
    current_identity = build_replay_sector_calibration_identity(
        registry_path=str(tmp_path / "incumbent_registry.json"), trader_types=["stable"],
    )
    assert current_identity["stable"] != expected["stable"]
    changed_request = {**request, "selection_identity": {**selection, "sector_calibration": current_identity}}
    assert svc.build_request_fingerprint(request_payload=changed_request, current_incumbents_snapshot=incumbents) != report["request_fingerprint"]


@pytest.mark.parametrize("failure", ["conflict", "producer_unavailable", "generation_exception"])
def test_research_sector_freeze_rejects_conflict_and_releases_after_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str,
) -> None:
    from tests.unit.zservices.sector.test_sector_feature_provider import _write_sector_calibration
    from zservices.sector.sector_feature_provider import load_sector_env_calibration_snapshot
    from zservices.trading import production_aligned_replay_service as svc
    from zservices.training import rl_training_runtime_training_setup_helpers as setup

    monkeypatch.chdir(tmp_path)
    latest = tmp_path / "runtime_data" / "sector_env_model_last.json"
    _write_sector_calibration(latest, high=0.2)
    reports: list[dict[str, object]] = []
    generate_calls: list[str] = []
    original_entry = svc.generate_production_aligned_replay_report
    expected_reason = {
        "conflict": "policy_raw_sector_calibration_identity_mismatch",
        "producer_unavailable": "policy_raw_sector_calibration_identity_unavailable",
        "generation_exception": "rebuild_all_plan_generation_errors",
    }[failure]

    def capture_entry(**kwargs: Any) -> object:
        if failure == "conflict":
            kwargs["selection_identity"] = {"sector_calibration": {"stable": {"heat_strength_high": 99.0}}}
        report = original_entry(**kwargs)
        reports.append(_require_json_dict(report))
        return report

    monkeypatch.setattr(svc, "generate_production_aligned_replay_report", capture_entry)
    if failure == "producer_unavailable":
        def unavailable(**_kwargs: object) -> object:
            _write_sector_calibration(latest, high=0.8)
            raise ValueError("synthetic_sector_source_unavailable")

        monkeypatch.setattr(setup, "build_replay_sector_calibration_identity", unavailable)

    class _FailingPatch:
        def __getattr__(self, name: str) -> Any:
            return getattr(monkeypatch, name)

        def setattr(self, *args: Any, **kwargs: Any) -> None:
            if len(args) == 3 and args[0] is svc and args[1] == "generate_trading_plan_for_date":
                consumer = args[2]

                def generate(**inputs: Any) -> object:
                    generate_calls.append(str(inputs["as_of_date"]))
                    _write_sector_calibration(latest, high=0.8)
                    assert _require_json_dict(load_sector_env_calibration_snapshot()["calibration"])["heat_strength_high"] == 0.2
                    if failure == "generation_exception":
                        raise ValueError("synthetic_plan_generation_failure")
                    return consumer(**inputs)

                monkeypatch.setattr(svc, "generate_trading_plan_for_date", generate)
                return
            monkeypatch.setattr(*args, **kwargs)

    with pytest.raises(AssertionError):
        test_production_aligned_replay_rebuild_all_with_current_incumbents_uses_isolated_plan_root(
            tmp_path, _FailingPatch(), "policy_raw_seat_local",
        )
    assert reports[-1]["status"] == "error"
    assert reports[-1]["reason"] == expected_reason
    assert bool(generate_calls) is (failure == "generation_exception")
    _write_sector_calibration(latest, high=0.8)
    assert _require_json_dict(load_sector_env_calibration_snapshot()["calibration"])["heat_strength_high"] == 0.8


def test_formal_rebuild_bypasses_research_sector_identity_and_freeze(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.sector import sector_feature_provider as sector
    from zservices.training import rl_training_runtime_training_setup_helpers as setup

    def unexpected(**_kwargs: object) -> object:
        raise AssertionError("formal_rebuild_must_not_capture_research_sector_inputs")

    monkeypatch.setattr(setup, "build_replay_sector_calibration_identity", unexpected)
    monkeypatch.setattr(sector, "load_sector_env_calibration_snapshot", unexpected)
    test_production_aligned_replay_rebuild_all_with_current_incumbents_uses_isolated_plan_root(
        tmp_path, monkeypatch, "formal_current",
    )


@pytest.mark.parametrize(
    ("target", "allocation", "alignment", "mode", "changes"),
    [
        ("policy_raw_seat_local", "equal_seat", "formal-current", "rebuild_all_with_current_incumbents", True),
        ("policy_raw_seat_local_after_budget", "equal_seat", "formal-current", "rebuild_all_with_current_incumbents", True),
        ("formal_current", "equal_seat", "formal-current", "rebuild_all_with_current_incumbents", False),
        ("policy_raw_seat_local", "production", "formal-current", "rebuild_all_with_current_incumbents", False),
        ("policy_raw_seat_local", "equal_seat", "research-compare", "rebuild_all_with_current_incumbents", False),
        ("policy_raw_seat_local", "equal_seat", "formal-current", "historical_artifacts_only", False),
    ],
)
def test_sector_input_freeze_semantics_separates_only_research_raw_resume(
    monkeypatch: pytest.MonkeyPatch, target: str, allocation: str, alignment: str, mode: str, changes: bool,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    payload = {"evaluation_target_source": target, "evaluation_seat_allocation_mode": allocation,
               "alignment_mode": alignment, "replay_mode": mode}
    current = svc.build_request_fingerprint(request_payload=payload, current_incumbents_snapshot=None)
    monkeypatch.setattr(svc, "REPLAY_SECTOR_INPUT_FREEZE_SEMANTICS", "retired_mutable_sector_input")
    previous = svc.build_request_fingerprint(request_payload=payload, current_incumbents_snapshot=None)
    assert (current != previous) is changes


def _write_replay_bound_market_env_fixture(tmp_path: Path, *, value: float) -> Path:
    import pandas as pd

    from share.contracts.market_env_contracts import D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES
    from zservices.market_env.daily_facts_runtime import _resolve_trading_calendar_path

    path = tmp_path / "market_env_facts" / "market_env_daily_facts__000001.SH__synthetic_replay.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    calendar = pd.read_csv(_resolve_trading_calendar_path(), dtype={"cal_date": str, "is_open": str})
    dates = pd.to_datetime(
        calendar.loc[
            (calendar["is_open"] == "1")
            & (calendar["cal_date"] >= "20250101")
            & (calendar["cal_date"] <= "20260107"),
            "cal_date",
        ],
        format="%Y%m%d",
    )
    dates = pd.DatetimeIndex(dates, name="trade_date")
    frame = pd.DataFrame({
        "market_env_model_version_id": "synthetic_replay",
        **{name: value for name in D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES},
        "volume_ratio": value + 0.1,
    }, index=dates)
    frame.to_csv(path)
    return path


def _run_replay_bound_market_env_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, target: str, failure: str = "",
) -> tuple[dict[str, object], list[tuple[float, float]], dict[str, object]]:
    import pandas as pd

    from strategies.ai_traders.trader_stable_observation import build_trading_env_market_env_state
    from trad_data.sources.local.local_loader import LocalLoader
    from zinfra.persistence import unified_data_manager
    from zservices.market_env import daily_facts_runtime as facts
    from zservices.trading import production_aligned_replay_service as svc
    from zservices.training import rl_serving_runtime as serving
    from zservices.training.rl_training_runtime_training_setup_helpers import build_replay_bound_market_env_identity

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(facts, "MARKET_ENV_DAILY_FACTS_DIR", tmp_path / "market_env_facts")
    open_days = install_market_env_test_calendar(tmp_path, monkeypatch, "2025-01-01", "2026-01-07")
    _write_replay_bound_market_env_fixture(tmp_path, value=0.2)
    raw_root = tmp_path / "raw"
    index_path = raw_root / "index/daily/000001.SH_daily.csv"
    index_path.parent.mkdir(parents=True)
    quotes = pd.DataFrame({
        "date": open_days.strftime("%Y-%m-%d"), "close": range(100, 100 + len(open_days)),
        "open": 100, "high": 500, "low": 90, "volume": 1000,
    })
    quotes.to_csv(index_path, index=False)

    class _ReadOnlyIndexManager:
        def load_index_data(self, symbol: str, *, start_date: str, end_date: str,
                            with_indicators: bool) -> pd.DataFrame | None:
            assert not with_indicators
            return LocalLoader(data_root=raw_root).load_index_data(symbol, start_date, end_date)

    monkeypatch.setattr(unified_data_manager, "get_local_unified_data_manager", _ReadOnlyIndexManager)
    reports: list[dict[str, object]] = []
    seen: list[tuple[float, float]] = []
    expected: dict[str, object] = {}
    original_entry = svc.generate_production_aligned_replay_report
    switches = {"enable_market_env_features": True, "enable_market_env_raw_facts": True,
                "enable_market_env_raw_breadth": False, "enable_market_env_probe_features": True}

    def capture_entry(**kwargs: object) -> object:
        manifest_path = tmp_path / "serving_manifest.json"
        manifest = _require_json_dict(json.loads(manifest_path.read_text(encoding="utf-8")))
        meta = _require_json_dict(manifest["metadata"])
        meta.update({**switches, "market_env_model_version_id": "synthetic_replay",
                     "market_env_features": {"enabled_effective": True, "index_symbol": "000001.SH", "lookback_days": 45},
                     "market_env_probe_features": {"feature_names": ["volume_ratio"]},
                     "observation_contract": switches})
        manifest["metadata"] = meta
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        expected.update(build_replay_bound_market_env_identity(
            registry_path=str(tmp_path / "incumbent_registry.json"), trader_types=["stable"],
            plan_dates=["2026-01-05", "2026-01-06", "2026-01-07"],
        ))
        if failure == "conflict":
            kwargs["selection_identity"] = {"bound_market_env": {"stable": {"model_version_id": "wrong"}}}
        elif failure == "missing_csv":
            monkeypatch.setattr(facts, "MARKET_ENV_DAILY_FACTS_DIR", tmp_path / "missing_facts")
        elif failure == "missing_raw_index":
            quotes.loc[quotes["date"] != "2025-12-12"].to_csv(index_path, index=False)
        elif failure in {"empty_csv", "wrong_version"}:
            csv_path = tmp_path / "market_env_facts" / "market_env_daily_facts__000001.SH__synthetic_replay.csv"
            text = "trade_date,market_env_model_version_id\n" if failure == "empty_csv" else csv_path.read_text(encoding="utf-8").replace("synthetic_replay", "different_version")
            csv_path.write_text(text, encoding="utf-8")
        report = original_entry(**kwargs)
        reports.append(_require_json_dict(report))
        return report

    monkeypatch.setattr(svc, "generate_production_aligned_replay_report", capture_entry)

    class _DataManager:
        def load_index_data(self, _symbol: str, **_kwargs: object) -> pd.DataFrame:
            raise AssertionError("serving re-read the frozen index")

    class _BoundFactsPatch:
        def setattr(self, *args: object, **kwargs: object) -> None:
            if len(args) == 3 and args[0] is svc and args[1] == "generate_trading_plan_for_date":
                consumer = args[2]
                assert callable(consumer)

                def generate(**inputs: object) -> object:
                    manifest = _require_json_dict(json.loads((tmp_path / "serving_manifest.json").read_text(encoding="utf-8")))
                    frame = pd.DataFrame({"close": [10.0]}, index=pd.to_datetime([str(inputs["as_of_date"])]))
                    attached, diag = serving._attach_manifest_bound_market_env_features_for_serving(
                        bundle={"meta": _require_json_dict(manifest["metadata"])}, data_manager=_DataManager(),
                        symbol_to_df={"000001.SZ": frame}, observation_switches=switches,
                        as_of_date=str(inputs["as_of_date"]),
                    )
                    assert diag["status"] == "ready"
                    assert attached["000001.SZ"]["market_index_volume_ratio_20d"].iloc[-1] == pytest.approx(1.0)
                    observation = build_trading_env_market_env_state(
                        data=attached["000001.SZ"], current_step=0, window_size=1, enable_market_env_raw_facts=True,
                    )
                    seen.append((float(observation[0]), float(attached["000001.SZ"]["volume_ratio"].iloc[-1])))
                    if len(seen) == 1:
                        _write_replay_bound_market_env_fixture(tmp_path, value=0.8)
                        quotes.assign(volume=1000 + quotes.index * 100).to_csv(index_path, index=False)
                    if failure == "generation_exception":
                        raise ValueError("synthetic_bound_facts_generation_failure")
                    return consumer(**inputs)

                monkeypatch.setattr(svc, "generate_trading_plan_for_date", generate)
                return
            monkeypatch.setattr(*args, **kwargs)

    if failure:
        with pytest.raises(AssertionError):
            test_production_aligned_replay_rebuild_all_with_current_incumbents_uses_isolated_plan_root(
                tmp_path, _BoundFactsPatch(), target,
            )
    else:
        test_production_aligned_replay_rebuild_all_with_current_incumbents_uses_isolated_plan_root(
            tmp_path, _BoundFactsPatch(), target,
        )
    return reports[-1], seen, expected


@pytest.mark.parametrize("target", ["policy_raw_seat_local", "policy_raw_seat_local_after_budget"])
def test_research_rebuild_freezes_bound_market_env_csv_and_binds_actual_consumer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str,
) -> None:
    from zservices.market_env.daily_facts_runtime import load_bound_market_env_daily_facts_frame
    from zservices.trading import production_aligned_replay_service as svc
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_arbitration_weights as consumer
    from zservices.training.rl_training_runtime_training_setup_helpers import build_replay_bound_market_env_identity

    report, seen, expected = _run_replay_bound_market_env_fixture(tmp_path, monkeypatch, target=target)
    assert len(seen) == 3
    assert all(probability == pytest.approx(0.2) and probe == pytest.approx(0.3) for probability, probe in seen)
    frame, _ = load_bound_market_env_daily_facts_frame(index_symbol="000001.SH", model_version_id="synthetic_replay")
    assert float(frame["market_env_prob_high_volatility"].iloc[-1]) == pytest.approx(0.8)
    request = _require_json_dict(report["request"])
    selection = _require_json_dict(request["selection_identity"])
    assert selection["bound_market_env"] == expected
    incumbents = _require_json_dict(_require_json_dict(report["results"])["current_incumbents_snapshot"])
    assert svc.build_request_fingerprint(request_payload=request, current_incumbents_snapshot=incumbents) == report["request_fingerprint"]
    assert svc.build_request_fingerprint(request_payload=dict(request), current_incumbents_snapshot=incumbents) == report["request_fingerprint"]
    assert consumer._research_fair25d_request_fingerprint(request=request, current_incumbents_snapshot=incumbents) == report["request_fingerprint"]
    with monkeypatch.context() as old_semantics:
        old_semantics.setattr(svc, "REPLAY_BOUND_MARKET_ENV_INPUT_FREEZE_SEMANTICS", "retired_mutable_bound_csv")
        old_fingerprint = svc.build_request_fingerprint(request_payload=request, current_incumbents_snapshot=incumbents)
    assert old_fingerprint != report["request_fingerprint"]
    replay_path = tmp_path / "bound_market_env_consumer_report.json"
    replay_path.write_text(json.dumps(report), encoding="utf-8")
    classification = consumer._classify_research_fair25d_fingerprint_mismatch(
        runtime_payload={
            "run_id": report["run_id"],
            "request_fingerprint": report["request_fingerprint"],
            "runtime_channel": report["runtime_channel"],
            "trace_id": report["trace_id"],
            "request": request,
            "report_last_path": str(replay_path),
        },
        request=request,
        recorded_fingerprint=old_fingerprint, expected_fingerprint=str(report["request_fingerprint"]),
    )
    assert classification["status"] == "rejected"
    assert classification["reason"] == "research_fair25d_request_fingerprint_contract_mismatch"
    changed_identity = build_replay_bound_market_env_identity(
        registry_path=str(tmp_path / "incumbent_registry.json"), trader_types=["stable"],
        plan_dates=["2026-01-05", "2026-01-06", "2026-01-07"],
    )
    assert changed_identity != expected
    assert svc.build_request_fingerprint(
        request_payload={**request, "selection_identity": {**selection, "bound_market_env": changed_identity}},
        current_incumbents_snapshot=incumbents,
    ) != report["request_fingerprint"]


@pytest.mark.parametrize(
    "failure", ["conflict", "missing_csv", "empty_csv", "wrong_version", "missing_raw_index", "generation_exception"],
)
def test_research_bound_market_env_csv_failure_has_no_plan_or_leaked_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: str,
) -> None:
    from zservices.market_env import daily_facts_runtime as facts

    report, seen, _ = _run_replay_bound_market_env_fixture(
        tmp_path, monkeypatch, target="policy_raw_seat_local", failure=failure,
    )
    assert report["status"] == "error"
    assert report["reason"] == {
        "conflict": "policy_raw_bound_market_env_identity_mismatch",
        "missing_csv": "policy_raw_bound_market_env_identity_unavailable",
        "empty_csv": "policy_raw_bound_market_env_identity_unavailable",
        "wrong_version": "policy_raw_bound_market_env_identity_unavailable",
        "missing_raw_index": "policy_raw_bound_market_env_identity_unavailable",
        "generation_exception": "rebuild_all_plan_generation_errors",
    }[failure]
    if failure == "missing_raw_index":
        assert "replay_raw_market_index_unavailable:000001.SH:trade_date_coverage_invalid" in str(report["error"])
        assert "2025-12-12" in str(report["error"])
    assert bool(seen) is (failure == "generation_exception")
    if failure != "generation_exception":
        assert not list((tmp_path / "generated").rglob("trading_plan_stable.json"))
    monkeypatch.setattr(facts, "MARKET_ENV_DAILY_FACTS_DIR", tmp_path / "market_env_facts")
    _write_replay_bound_market_env_fixture(tmp_path, value=0.8)
    frame, _ = facts.load_bound_market_env_daily_facts_frame(index_symbol="000001.SH", model_version_id="synthetic_replay")
    assert float(frame["market_env_prob_high_volatility"].iloc[-1]) == pytest.approx(0.8)


def test_formal_rebuild_bypasses_research_bound_market_env_csv_freeze(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training import rl_training_runtime_training_setup_helpers as setup

    def unexpected(**_kwargs: object) -> object:
        raise AssertionError("formal_rebuild_must_not_freeze_research_bound_csv")

    monkeypatch.setattr(setup, "freeze_replay_bound_market_env_inputs", unexpected)
    test_production_aligned_replay_rebuild_all_with_current_incumbents_uses_isolated_plan_root(
        tmp_path, monkeypatch, "formal_current",
    )


def test_research_bound_market_env_disabled_does_not_read_csv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.market_env import daily_facts_runtime as facts
    from zservices.trading import production_aligned_replay_service as svc
    from zservices.training import rl_training_runtime_market_env as market_env

    reports: list[dict[str, object]] = []
    original_entry = svc.generate_production_aligned_replay_report

    def unexpected(**_kwargs: object) -> object:
        raise AssertionError("disabled_market_env_must_not_read_csv")

    def capture_entry(**kwargs: object) -> object:
        report = original_entry(**kwargs)
        reports.append(_require_json_dict(report))
        return report

    # The nested replay helper mutates the same modules while exercising its
    # failure paths.  Keep this test's disabled-reader patch in a dedicated
    # context so randomized pytest collection cannot leak it into later cases.
    with monkeypatch.context() as isolated:
        isolated.setattr(facts, "load_bound_market_env_daily_facts_frame", unexpected)
        # The serving helper imports this function into its own module
        # namespace.  Patch that already-loaded alias too; otherwise a
        # randomized test that imports the module for the first time inside
        # this context can retain the temporary function after teardown.
        isolated.setattr(market_env, "load_bound_market_env_daily_facts_frame", unexpected)
        isolated.setattr(svc, "generate_production_aligned_replay_report", capture_entry)
        test_production_aligned_replay_rebuild_all_with_current_incumbents_uses_isolated_plan_root(
            tmp_path, isolated, "policy_raw_seat_local",
        )
    request = _require_json_dict(reports[-1]["request"])
    selection = _require_json_dict(request["selection_identity"])
    assert selection["bound_market_env"] == {"stable": {"status": "disabled"}}


@pytest.mark.parametrize("target", ["policy_raw_seat_local", "policy_raw_seat_local_after_budget"])
def test_research_rebuild_consumes_frozen_selector_after_source_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    reads: list[tuple[Path, object]] = []
    reports: list[dict[str, object]] = []
    original_entry = svc.generate_production_aligned_replay_report

    def capture_entry(**kwargs: Any) -> object:
        report = original_entry(**kwargs)
        reports.append(_require_json_dict(report))
        return report

    monkeypatch.setattr(svc, "generate_production_aligned_replay_report", capture_entry)

    class _ConsumerPatch:
        def __getattr__(self, name: str) -> Any:
            return getattr(monkeypatch, name)

        def setattr(self, *args: Any, **kwargs: Any) -> None:
            if len(args) == 3 and args[0] is svc and args[1] == "generate_trading_plan_for_date":
                consumer = args[2]

                def observe_consumer(**inputs: Any) -> object:
                    plan_inputs = _require_json_dict(inputs["plan_inputs"])
                    stable_inputs = _require_json_dict(plan_inputs["stable"])
                    pool = _require_json_dict(stable_inputs["candidate_pool"])
                    paths = _require_json_dict(pool["stock_selection_snapshot_paths"])
                    path = Path(str(paths["runtime_history"]))
                    payload = _require_json_dict(json.loads(path.read_text(encoding="utf-8")))
                    reads.append((path, payload["candidate_universe_tradable"]))
                    result = consumer(**inputs)
                    if len(reads) == 1:
                        source = tmp_path / "snapshots" / "2026-01-06_stock_selection_by_trader.json"
                        changed = _require_json_dict(json.loads(source.read_text(encoding="utf-8")))
                        changed["candidate_universe_tradable"] = ["000002.SZ"]
                        source.write_text(json.dumps(changed), encoding="utf-8")
                    return result

                monkeypatch.setattr(svc, "generate_trading_plan_for_date", observe_consumer)
                return
            monkeypatch.setattr(*args, **kwargs)

    test_production_aligned_replay_rebuild_all_with_current_incumbents_uses_isolated_plan_root(
        tmp_path, _ConsumerPatch(), target,
    )

    assert len(reads) == 3
    assert [universe for _, universe in reads] == [["000001.SZ"]] * 3
    assert reports[-1]["status"] == "ok"
    request = _require_json_dict(reports[-1]["request"])
    assert request["snapshot_root"] == str(tmp_path / "snapshots").replace("\\", "/")
    results = _require_json_dict(reports[-1]["results"])
    effective_root = Path(str(results["effective_plan_root"]))
    assert all(path.parent == effective_root / "research_inputs" / "selector_snapshots" for path, _ in reads)
    changed_source = tmp_path / "snapshots" / "2026-01-06_stock_selection_by_trader.json"
    assert json.loads(changed_source.read_text(encoding="utf-8"))["candidate_universe_tradable"] == ["000002.SZ"]


@pytest.mark.parametrize("existing_copy", ["unchanged", "changed"])
def test_frozen_replay_selector_reuses_exact_copy_without_overwriting(
    tmp_path: Path, existing_copy: str,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    source_root = tmp_path / "source"
    source_root.mkdir()
    days = ["2026-01-05", "2026-01-06"]
    for day in days:
        (source_root / f"{day}_stock_selection_by_trader.json").write_text(
            '{"candidate_universe_tradable":["000001.SZ"]}', encoding="utf-8",
        )
    original_sources = {path.name: path.read_bytes() for path in source_root.iterdir()}
    identity = svc._content_digest_for_file_set(
        root=source_root, pattern="*_stock_selection_by_trader.json", source_kind="selector_snapshot_root",
        relative_paths=[f"{day}_stock_selection_by_trader.json" for day in days],
    )
    arguments = {
        "snapshot_root": source_root, "generated_plan_root": tmp_path / "generated",
        "trading_days": days, "expected_content_digest": str(identity["content_digest"]),
    }
    frozen_root = svc._freeze_replay_selector_snapshots(**arguments)
    saved = {path.name: path.read_bytes() for path in frozen_root.iterdir()}
    if existing_copy == "changed":
        changed_path = frozen_root / f"{days[1]}_stock_selection_by_trader.json"
        changed_path.write_text('{"candidate_universe_tradable":["000002.SZ"]}', encoding="utf-8")
        saved[changed_path.name] = changed_path.read_bytes()
        with pytest.raises(ValueError, match="selector|snapshot|digest"):
            svc._freeze_replay_selector_snapshots(**arguments)
    else:
        assert svc._freeze_replay_selector_snapshots(**arguments) == frozen_root
    assert {path.name: path.read_bytes() for path in frozen_root.iterdir()} == saved
    assert {path.name: path.read_bytes() for path in source_root.iterdir()} == original_sources


@pytest.mark.parametrize("invalid_source", ["missing", "changed"])
def test_frozen_replay_selector_rejects_source_not_matching_start_identity(
    tmp_path: Path, invalid_source: str,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    source_root = tmp_path / "source"
    source_root.mkdir()
    name = "2026-01-05_stock_selection_by_trader.json"
    path = source_root / name
    path.write_text('{"candidate_universe_tradable":["000001.SZ"]}', encoding="utf-8")
    identity = svc._content_digest_for_file_set(
        root=source_root, pattern="*_stock_selection_by_trader.json", source_kind="selector_snapshot_root",
        relative_paths=[name],
    )
    if invalid_source == "missing":
        path.unlink()
    else:
        path.write_text('{"candidate_universe_tradable":["000002.SZ"]}', encoding="utf-8")
    with pytest.raises((OSError, ValueError), match="selector|snapshot|digest|No such file"):
        svc._freeze_replay_selector_snapshots(
            snapshot_root=source_root, generated_plan_root=tmp_path / "generated",
            trading_days=["2026-01-05"], expected_content_digest=str(identity["content_digest"]),
        )


@pytest.mark.parametrize(
    ("target", "allocation", "alignment", "mode", "changes"),
    [
        ("policy_raw_seat_local", "equal_seat", "formal-current", "rebuild_all_with_current_incumbents", True),
        ("policy_raw_seat_local_after_budget", "equal_seat", "formal-current", "rebuild_all_with_current_incumbents", True),
        ("formal_current", "equal_seat", "formal-current", "rebuild_all_with_current_incumbents", False),
        ("policy_raw_seat_local", "production", "formal-current", "rebuild_all_with_current_incumbents", False),
        ("policy_raw_seat_local", "equal_seat", "research-compare", "rebuild_all_with_current_incumbents", False),
        ("policy_raw_seat_local", "equal_seat", "formal-current", "historical_artifacts_only", False),
    ],
)
def test_frozen_selector_semantics_separates_only_research_raw_resume(
    monkeypatch: pytest.MonkeyPatch, target: str, allocation: str, alignment: str, mode: str, changes: bool,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    payload = {
        "evaluation_target_source": target, "evaluation_seat_allocation_mode": allocation,
        "alignment_mode": alignment, "replay_mode": mode,
    }
    current = svc.build_request_fingerprint(request_payload=payload, current_incumbents_snapshot=None)
    monkeypatch.setattr(svc, "REPLAY_SELECTOR_INPUT_FREEZE_SEMANTICS", "retired_mutable_source")
    previous = svc.build_request_fingerprint(request_payload=payload, current_incumbents_snapshot=None)
    assert (current != previous) is changes


def test_production_aligned_replay_rebuild_all_without_resume_rejects_existing_fingerprinted_root(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    runtime_dir = tmp_path / "runtime_data"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    trading_days = ["2026-01-05"]
    (snapshot_root / "2026-01-05_stock_selection_by_trader.json").write_text(
        "{}",
        encoding="utf-8",
    )
    write_valid_account_snapshots(runtime_dir, trading_days)

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    incumbents = {
        "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
        "rl_incumbents": {"status": "ok", "by_trader": {}},
    }
    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: incumbents,
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])
    shared_execution_identity = {
        "status": "ok",
        "identity_version": "test_shared_execution_v1",
        "content_digest": "shared-execution-digest",
        "facts_only": True,
    }
    monkeypatch.setattr(
        svc,
        "_freeze_shared_execution_conditions",
        lambda **kwargs: (dict(shared_execution_identity), {}),
    )
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    request_payload = {
        **svc.asdict(
            svc.ProductionAlignedReplayRequest(
                start_date="2026-01-05",
                end_date="2026-01-05",
                trader_types=["stable"],
                replay_mode="rebuild_all_with_current_incumbents",
                snapshot_root=str(snapshot_root),
                account_snapshot_root=str(runtime_dir / "accounting"),
                generated_plan_root_base=str(generated_root),
                runtime_channel="research",
                alignment_mode="formal-current",
                use_resume=False,
                write_reports=False,
            )
        ),
        "trader_types": ["stable"],
        "horizons": [25],
        "trading_policy_override_digest": "",
        "current_incumbents_snapshot_override_digest": "",
        "trader_rl_serving_registry_override_digest": "",
        "selector_snapshot_content_digest": _require_json_path(svc._build_frozen_replay_input_digests(
            snapshot_root=snapshot_root,
            account_snapshot_root=runtime_dir / "accounting",
        ), "selector_snapshot")["content_digest"],
        "account_seed_content_digest": _require_json_path(svc._build_frozen_replay_input_digests(
            snapshot_root=snapshot_root,
            account_snapshot_root=runtime_dir / "accounting",
        ), "account_seed")["content_digest"],
        "shared_execution_condition_identity": dict(shared_execution_identity),
    }
    fingerprint = svc.build_request_fingerprint(
        request_payload=request_payload,
        current_incumbents_snapshot=incumbents,
    )
    existing_root = generated_root / fingerprint
    existing_root.mkdir(parents=True)
    sentinel = existing_root / "frozen_plan.json"
    sentinel.write_text('{"frozen": true}', encoding="utf-8")

    generate_calls = 0

    def _unexpected_generate(**kwargs):
        nonlocal generate_calls
        generate_calls += 1

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _unexpected_generate)

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        trader_types=["stable"],
        horizons=[25],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        account_snapshot_root=str(runtime_dir / "accounting"),
        generated_plan_root_base=str(generated_root),
        runtime_channel="research",
        alignment_mode="formal-current",
        use_resume=False,
        write_reports=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "existing_fingerprinted_plan_root_requires_resume_or_new_base"
    guard = _require_json_path(report["results"], "effective_plan_root_guard")
    assert guard["status"] == "blocked"
    assert guard["effective_plan_root"] == str(existing_root).replace("\\", "/")
    assert guard["request_fingerprint"] == fingerprint
    assert generate_calls == 0
    assert sentinel.read_text(encoding="utf-8") == '{"frozen": true}'


def _shared_execution_identity(
    svc: Any,
    *,
    calendar_digest: str = "calendar-a",
) -> dict[str, object]:
    body: dict[str, object] = {
        "identity_version": svc.SHARED_EXECUTION_CONDITION_IDENTITY_VERSION,
        "execution_semantics": svc.NAMED_SEAT_EXECUTION_SEMANTICS, "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
        "commission": 0.001,
        "slippage": 0.0002,
        "cost_model_id": "test-cost-v1",
        "calendar_digest": calendar_digest,
        "expected_transition_count": 1,
        "transition_market_identities": [{"execution_date": "2026-01-06"}],
    }
    return {
        **body,
        "status": "ok",
        "reasons": [],
        "content_digest": svc._canonical_payload_digest(body),
        "facts_only": True,
    }


def _lane_evidence(
    svc: Any,
    *,
    lane_id: str,
    shared_identity: dict[str, object],
    plan_set_digest: str,
) -> dict[str, object]:
    plan_body: dict[str, object] = {
        "identity_version": svc.LANE_PLAN_SET_IDENTITY_VERSION,
        "lane_id": lane_id,
        "expected_execution_day_count": 1,
        "plan_sets_by_execution_day": [
            {
                "plan_date": "2026-01-05",
                "execution_date": "2026-01-06",
                "plan_set_digest": plan_set_digest,
            }
        ],
    }
    return {
        "lane_id": lane_id,
        "shared_execution_condition_identity": dict(shared_identity),
        "actual_execution_alignment": {"status": "ok", "reasons": []},
        "lane_plan_set_identity": {
            **plan_body,
            "status": "ok",
            "content_digest": svc._canonical_payload_digest(plan_body),
        },
        # Account state may legitimately diverge and is not a shared-condition input.
        "account_state": {"lane_specific_value": lane_id},
    }


@pytest.mark.parametrize(
    ("target_source", "replay_mode", "identity_changes"),
    [
        ("formal_current", "rebuild_all_with_current_incumbents", True),
        ("formal_current", "rebuild_missing_artifacts", False),
        ("formal_current", "historical_artifacts_only", False),
        ("policy_raw_seat_local", "rebuild_all_with_current_incumbents", False),
        ("policy_raw_seat_local_after_budget", "rebuild_all_with_current_incumbents", False),
    ],
)
def test_market_env_replay_semantics_version_changes_only_rebuilt_formal_identity(
    monkeypatch: pytest.MonkeyPatch, target_source: str, replay_mode: str,
    identity_changes: bool,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    payload = {
        "evaluation_target_source": target_source,
        "replay_mode": replay_mode,
        "start_date": "2026-01-05",
        "end_date": "2026-01-06",
    }
    fingerprint = svc.build_request_fingerprint(
        request_payload=payload, current_incumbents_snapshot=None,
    )
    monkeypatch.setattr(svc, "REPLAY_MARKET_ENV_EVIDENCE_SEMANTICS", "old_active_pointer_semantics")
    old_fingerprint = svc.build_request_fingerprint(
        request_payload=payload, current_incumbents_snapshot=None,
    )

    assert (fingerprint != old_fingerprint) is identity_changes


@pytest.mark.parametrize("mode", ["historical_artifacts_only", "rebuild_missing_artifacts", "rebuild_all_with_current_incumbents"])
@pytest.mark.parametrize("target", ["formal_current", "policy_raw_seat_local", "policy_raw_seat_local_after_budget"])
def test_serving_date_fix_separates_rebuilt_plan_resume_identity(tmp_path, monkeypatch, mode, target):
    from zservices.trading import production_aligned_replay_service as svc

    payload = {"replay_mode": mode, "evaluation_target_source": target}
    current = svc.build_request_fingerprint(request_payload=payload, current_incumbents_snapshot=None)
    # Caller payload cannot request the retired serving implementation.
    assert current == svc.build_request_fingerprint(
        request_payload={**payload, "rl_serving_date_semantics": "first_window_v0"}, current_incumbents_snapshot=None,
    )
    monkeypatch.setattr(svc, "REPLAY_RL_SERVING_DATE_SEMANTICS", "first_window_v0")
    legacy = svc.build_request_fingerprint(request_payload=payload, current_incumbents_snapshot=None)
    old_plan = tmp_path / legacy / "old_plan.json"
    old_plan.parent.mkdir()
    old_plan.write_text('{"as_of_date":"2026-10-15"}', encoding="utf-8")
    if mode == "historical_artifacts_only":
        assert current == legacy
    else:
        assert current != legacy
        assert not (tmp_path / current / old_plan.name).exists()


@pytest.mark.parametrize("mode", ["historical_artifacts_only", "rebuild_missing_artifacts", "rebuild_all_with_current_incumbents"])
@pytest.mark.parametrize("target", ["formal_current", "policy_raw_seat_local", "policy_raw_seat_local_after_budget"])
def test_frozen_valuation_behavior_separates_raw_resume_identity(monkeypatch, mode, target):
    from zservices.trading import production_aligned_replay_service as svc

    payload = {"replay_mode": mode, "evaluation_target_source": target}
    current = svc.build_request_fingerprint(request_payload=payload, current_incumbents_snapshot=None)
    assert current == svc.build_request_fingerprint(
        request_payload={**payload, "frozen_account_valuation_input_semantics": "retired"}, current_incumbents_snapshot=None,
    )
    monkeypatch.setattr(svc, "FROZEN_REPLAY_ACCOUNT_VALUATION_INPUT_SEMANTICS", "retired")
    legacy = svc.build_request_fingerprint(request_payload=payload, current_incumbents_snapshot=None)
    assert (current != legacy) is (
        target in {"policy_raw_seat_local", "policy_raw_seat_local_after_budget"}
        and mode != "historical_artifacts_only"
    )


@pytest.mark.parametrize("traders", [None, [], ["default"], ["default", "stable"], ["stable"]])
@pytest.mark.parametrize("mode", ["historical_artifacts_only", "rebuild_missing_artifacts", "rebuild_all_with_current_incumbents"])
def test_snapshot_team_seed_behavior_separates_resume_identity(monkeypatch, traders, mode):
    from zservices.trading import production_aligned_replay_service as svc

    payload = {"replay_mode": mode, "trader_types": traders, "evaluation_target_source": "formal_current"}
    current = svc.build_request_fingerprint(request_payload=payload, current_incumbents_snapshot=None)
    assert current == svc.build_request_fingerprint(
        request_payload={**payload, "account_valuation_semantics": "retired"}, current_incumbents_snapshot=None,
    )
    monkeypatch.setattr(svc, "ORDER_REPLAY_INITIAL_ACCOUNT_SEMANTICS", "retired_snapshot_seed")
    previous = svc.build_request_fingerprint(request_payload=payload, current_incumbents_snapshot=None)
    assert current != previous


@pytest.mark.parametrize("allocation", ["production", "equal_seat"])
@pytest.mark.parametrize("target", ["formal_current", "policy_raw_seat_local", "policy_raw_seat_local_after_budget"])
def test_research_nav_semantics_isolates_resume_without_changing_formal(
    tmp_path, monkeypatch, allocation, target,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    payload = {
        "replay_mode": "rebuild_all_with_current_incumbents",
        "evaluation_seat_allocation_mode": allocation,
        "evaluation_target_source": target,
    }
    current = svc.build_request_fingerprint(request_payload=payload, current_incumbents_snapshot=None)
    assert current == svc.build_request_fingerprint(
        request_payload={**payload, "account_valuation_semantics": "retired_cost_capital"},
        current_incumbents_snapshot=None,
    )
    monkeypatch.setattr(
        svc, "POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION", "policy_raw_equal_seat_200k_four_50k_nav_v2"
    )
    old = svc.build_request_fingerprint(request_payload=payload, current_incumbents_snapshot=None)
    cash_validation_changed = allocation == "equal_seat" and target.startswith("policy_raw_")
    assert (current != old) is cash_validation_changed
    old_plan = tmp_path / old / "old_plan.json"
    old_plan.parent.mkdir()
    old_plan.write_text('{"capital":"cost"}', encoding="utf-8")
    assert (tmp_path / current / old_plan.name).exists() is (not cash_validation_changed)
    assert old_plan.read_text(encoding="utf-8") == '{"capital":"cost"}'


def test_shared_execution_condition_identity_changes_request_fingerprint() -> None:
    from zservices.trading import production_aligned_replay_service as svc

    payload = {
        "start_date": "2026-01-05",
        "end_date": "2026-01-06",
        "trader_types": ["stable"],
        "horizons": [25],
        "replay_mode": "rebuild_all_with_current_incumbents",
        "alignment_mode": "formal-current",
        "shared_execution_condition_identity": _shared_execution_identity(svc),
    }
    fingerprint_a = svc.build_request_fingerprint(
        request_payload=payload,
        current_incumbents_snapshot=None,
    )
    payload["shared_execution_condition_identity"] = _shared_execution_identity(
        svc,
        calendar_digest="calendar-b",
    )
    fingerprint_b = svc.build_request_fingerprint(
        request_payload=payload,
        current_incumbents_snapshot=None,
    )

    assert fingerprint_a != fingerprint_b

    legacy_shared = _shared_execution_identity(svc)
    legacy_shared.pop("buy_quantity_contract_version")
    legacy_shared["content_digest"] = svc._canonical_payload_digest({
        key: value for key, value in legacy_shared.items()
        if key not in {"status", "reasons", "content_digest", "facts_only"}
    })
    payload["shared_execution_condition_identity"] = legacy_shared
    assert fingerprint_a != svc.build_request_fingerprint(
        request_payload=payload, current_incumbents_snapshot=None,
    )


@pytest.mark.parametrize("required_lanes", [("F", "R", "A"), ("F", "R")])
def test_fra_comparability_allows_lane_plan_and_account_divergence(
    required_lanes: tuple[str, ...],
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    shared_identity = _shared_execution_identity(svc)
    evidence = {
        lane_id: _lane_evidence(
            svc,
            lane_id=lane_id,
            shared_identity=shared_identity,
            plan_set_digest=f"plan-{lane_id}",
        )
        for lane_id in required_lanes
    }

    assert svc.build_fra_comparability_qualification(
        evidence, required_lanes=required_lanes
    ) == {
        "status": "comparable",
        "reasons": [],
    }
    if "A" not in required_lanes:
        assert svc.build_fra_comparability_qualification(evidence) == {
            "status": "not_comparable",
            "reasons": ["lane_evidence_missing:A"],
        }


@pytest.mark.parametrize("required_lanes", [("F", "R", "A"), ("F", "R")])
def test_fra_comparability_rejects_shared_execution_condition_drift(
    required_lanes: tuple[str, ...],
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    shared_identity = _shared_execution_identity(svc)
    evidence = {
        lane_id: _lane_evidence(
            svc,
            lane_id=lane_id,
            shared_identity=(
                _shared_execution_identity(svc, calendar_digest="calendar-b")
                if lane_id == required_lanes[-1]
                else shared_identity
            ),
            plan_set_digest=f"plan-{lane_id}",
        )
        for lane_id in required_lanes
    }

    qualification = svc.build_fra_comparability_qualification(
        evidence, required_lanes=required_lanes
    )

    assert qualification["status"] == "not_comparable"
    assert "shared_execution_condition_digest_mismatch" in _require_json_list(qualification["reasons"])


def test_fra_comparability_ignores_raw_lane_only_evaluation_snapshots() -> None:
    from zservices.trading import production_aligned_replay_service as svc

    shared_identity = _shared_execution_identity(svc)
    raw_identity = {
        **shared_identity,
        "evaluation_policy_config_snapshot": {"config_sha256": "policy"},
        "evaluation_risk_config_snapshot": {"config_sha256": "risk"},
    }
    raw_body = {
        key: value
        for key, value in raw_identity.items()
        if key not in {"status", "reasons", "content_digest", "facts_only"}
    }
    raw_identity["content_digest"] = svc._canonical_payload_digest(raw_body)
    evidence = {
        "F": _lane_evidence(
            svc, lane_id="F", shared_identity=shared_identity, plan_set_digest="plan-F"
        ),
        "R": _lane_evidence(
            svc, lane_id="R", shared_identity=raw_identity, plan_set_digest="plan-R"
        ),
    }

    assert svc.build_fra_comparability_qualification(
        evidence, required_lanes=("F", "R")
    ) == {"status": "comparable", "reasons": []}


@pytest.mark.parametrize("required_lanes", [(), ("F", "F"), ("F", "unknown")])
def test_fra_comparability_rejects_invalid_required_lanes(
    required_lanes: tuple[str, ...],
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    shared_identity = _shared_execution_identity(svc)
    evidence = {
        lane_id: _lane_evidence(
            svc,
            lane_id=lane_id,
            shared_identity=shared_identity,
            plan_set_digest=f"plan-{lane_id}",
        )
        for lane_id in svc.FRA_COMPARISON_LANES
    }

    assert svc.build_fra_comparability_qualification(
        evidence, required_lanes=required_lanes
    ) == {"status": "not_comparable", "reasons": ["required_lanes_invalid"]}


@pytest.mark.parametrize("missing_kind", ["lane", "shared", "alignment", "plan_set"])
def test_fra_comparability_fails_closed_when_identity_is_incomplete(
    missing_kind: str,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    shared_identity = _shared_execution_identity(svc)
    evidence = {
        lane_id: _lane_evidence(
            svc,
            lane_id=lane_id,
            shared_identity=shared_identity,
            plan_set_digest=f"plan-{lane_id}",
        )
        for lane_id in svc.FRA_COMPARISON_LANES
    }
    if missing_kind == "lane":
        evidence.pop("A")
    elif missing_kind == "shared":
        shared = evidence["A"]["shared_execution_condition_identity"]
        assert isinstance(shared, dict)
        shared["status"] = "incomplete"
    elif missing_kind == "alignment":
        alignment = evidence["A"]["actual_execution_alignment"]
        assert isinstance(alignment, dict)
        alignment["status"] = "incomplete"
    else:
        plan_set = evidence["A"]["lane_plan_set_identity"]
        assert isinstance(plan_set, dict)
        plan_set["status"] = "incomplete"

    assert svc.build_fra_comparability_qualification(evidence)["status"] == (
        "not_comparable"
    )


def _write_lane_plan(plan_root: Path) -> None:
    plan_path = plan_root / "2026-01-05" / "trading_plan_stable.json"
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    plan_path.write_text(
        json.dumps(
            {
                "trading_plan": {
                    "orders": [{"symbol": "000001.SZ", "side": "buy"}]
                }
            }
        ),
        encoding="utf-8",
    )


def _execution_alignment_fixture(
    svc: Any,
    *,
    drift_field: str | None = None,
    drift_value: object = None,
    hash_full_snapshot: bool = False,
    identity_scope: str | None = None,
) -> tuple[dict[str, object], dict[str, object], dict[str, object]]:
    from zservices.trading.named_seat_order_execution import (
        _build_execution_input_identity,
        _normalise_execution_market_snapshot,
    )

    market_snapshot: dict[str, object] = {
        "schema_version": "named_seat_execution_market_snapshot_v1",
        "plan_date": "2026-01-05",
        "execution_date": "2026-01-06",
        "daily_by_symbol": {
            "000001.SZ": {
                "open": 10.0, "high": 10.5, "low": 9.9, "close": 10.2,
                "volume": 1000.0, "previous_close": 10.0,
            },
            "000002.SZ": {
                "open": 20.0, "high": 20.5, "low": 19.5, "close": 19.8,
                "volume": 2000.0, "previous_close": 20.0,
            },
        },
        "limits": {"000001.SZ": {"up_limit": 11.0, "down_limit": 9.0}},
        "suspended_symbols": [],
        "calendar": {"trading_days": ["2026-01-05", "2026-01-06"]},
    }
    frozen_market_snapshot = _normalise_execution_market_snapshot(
        market_snapshot,
        required_symbols=["000001.SZ"],
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )
    execution_market_snapshot = _normalise_execution_market_snapshot(
        {
            **market_snapshot,
            "daily_by_symbol": {
                "000001.SZ": _require_json_dict(market_snapshot["daily_by_symbol"])["000001.SZ"],
            },
        },
        required_symbols=["000001.SZ"],
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )
    shared_identity = _shared_execution_identity(svc)
    identity_market_snapshot = (
        frozen_market_snapshot
        if hash_full_snapshot or identity_scope != "named_seat_execution_input_sha256_v1"
        else execution_market_snapshot
    )
    identity_body = _build_execution_input_identity(
        market_snapshot=identity_market_snapshot,
        parsed_orders=[{
            "source_index": 0, "symbol": "000001.SZ", "side": "buy",
            "seat_id": "stable", "owner_trader": "stable",
            "quantity": 100.0, "price": 10.0,
        }],
        plan_date="2026-01-05",
        execution_date="2026-01-06",
        commission=_require_json_number(shared_identity["commission"]),
        slippage=_require_json_number(shared_identity["slippage"]),
        **({"identity_scope": identity_scope} if identity_scope is not None else {}),
    )
    identity_body.pop("digest")
    if drift_field is not None:
        identity_body[drift_field] = drift_value
    execution_identity = {
        **identity_body,
        "digest": svc._canonical_payload_digest(identity_body),
    }
    backfill: dict[str, object] = {
        "rolling_research_account": {
            "execution_days": [
                {
                    "execution_date": "2026-01-06",
                    "execution_input_identity": execution_identity,
                }
            ]
        }
    }
    return shared_identity, frozen_market_snapshot, backfill


def test_lane_comparability_evidence_binds_actual_plan_set(tmp_path: Path) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    _write_lane_plan(tmp_path)
    shared_identity, market_snapshot, backfill = _execution_alignment_fixture(svc)

    evidence = svc._build_lane_comparability_evidence(
        lane_id="R",
        shared_execution_condition_identity=shared_identity,
        frozen_market_snapshots_by_execution_date={"2026-01-06": market_snapshot},
        backfill_summary=backfill,
        plan_root=tmp_path,
        trading_days=["2026-01-05", "2026-01-06"],
        trader_types=["stable"],
    )

    assert _require_json_path(evidence, "actual_execution_alignment")["status"] == "ok"
    plan_identity = _require_json_path(evidence, "lane_plan_set_identity")
    assert plan_identity["status"] == "ok"
    rows = plan_identity["plan_sets_by_execution_day"]
    assert isinstance(rows, list)
    actual = _require_json_path(backfill, "rolling_research_account")["execution_days"]
    assert isinstance(actual, list)
    actual_identity = _require_json_path(actual[0], "execution_input_identity")
    assert rows[0]["plan_set_digest"] == actual_identity["plan_set_digest"]
    # The frozen selector universe includes a symbol with no order in this lane.
    assert set(_require_json_dict(market_snapshot["daily_by_symbol"])) == {
        "000001.SZ", "000002.SZ",
    }


def test_formal_lane_comparability_rejects_unordered_frozen_symbol_changes(
    tmp_path: Path,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    _write_lane_plan(tmp_path)
    shared_identity, market_snapshot, backfill = _execution_alignment_fixture(svc)
    daily = _require_json_dict(market_snapshot["daily_by_symbol"])
    extra_symbol = _require_json_dict(daily["000002.SZ"])
    extra_symbol["close"] = 19.0
    daily["000002.SZ"] = extra_symbol
    market_snapshot["daily_by_symbol"] = daily

    evidence = svc._build_lane_comparability_evidence(
        lane_id="F",
        shared_execution_condition_identity=shared_identity,
        frozen_market_snapshots_by_execution_date={"2026-01-06": market_snapshot},
        backfill_summary=backfill,
        plan_root=tmp_path,
        trading_days=["2026-01-05", "2026-01-06"],
        trader_types=["stable"],
    )

    alignment = _require_json_path(evidence, "actual_execution_alignment")
    assert alignment["status"] == "incomplete"
    assert "shared_execution_condition_changed:2026-01-06:daily_digest" in _require_json_list(
        alignment["reasons"]
    )


def test_policy_raw_lane_comparability_rejects_unordered_frozen_symbol_changes(
    tmp_path: Path,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    _write_lane_plan(tmp_path)
    shared_identity, market_snapshot, backfill = _execution_alignment_fixture(svc)
    daily = _require_json_dict(market_snapshot["daily_by_symbol"])
    extra_symbol = _require_json_dict(daily["000002.SZ"])
    extra_symbol["close"] = 19.0
    daily["000002.SZ"] = extra_symbol
    market_snapshot["daily_by_symbol"] = daily

    evidence = svc._build_lane_comparability_evidence(
        lane_id="R",
        shared_execution_condition_identity=shared_identity,
        frozen_market_snapshots_by_execution_date={"2026-01-06": market_snapshot},
        backfill_summary=backfill,
        plan_root=tmp_path,
        trading_days=["2026-01-05", "2026-01-06"],
        trader_types=["stable"],
    )

    alignment = _require_json_path(evidence, "actual_execution_alignment")
    assert alignment["status"] == "incomplete"
    assert "shared_execution_condition_changed:2026-01-06:daily_digest" in _require_json_list(
        alignment["reasons"]
    )


@pytest.mark.parametrize("hash_full_snapshot", [False, True])
def test_lane_comparability_accepts_v1_order_or_full_snapshot_digest(
    tmp_path: Path,
    hash_full_snapshot: bool,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    _write_lane_plan(tmp_path)
    shared_identity, market_snapshot, backfill = _execution_alignment_fixture(
        svc,
        hash_full_snapshot=hash_full_snapshot,
        identity_scope="named_seat_execution_input_sha256_v1",
    )

    evidence = svc._build_lane_comparability_evidence(
        lane_id="R",
        shared_execution_condition_identity=shared_identity,
        frozen_market_snapshots_by_execution_date={"2026-01-06": market_snapshot},
        backfill_summary=backfill,
        plan_root=tmp_path,
        trading_days=["2026-01-05", "2026-01-06"],
        trader_types=["stable"],
    )

    alignment = _require_json_path(evidence, "actual_execution_alignment")
    assert alignment["status"] == "ok"
    assert _require_json_list(alignment["reasons"]) == []


def test_lane_comparability_rejects_unrelated_v1_daily_digest(
    tmp_path: Path,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    _write_lane_plan(tmp_path)
    shared_identity, market_snapshot, backfill = _execution_alignment_fixture(
        svc, identity_scope="named_seat_execution_input_sha256_v1",
    )
    rolling = _require_json_path(backfill, "rolling_research_account")
    rows = _require_json_list(rolling["execution_days"])
    execution_row = _require_json_dict(rows[0])
    identity = _require_json_dict(execution_row["execution_input_identity"])
    identity["daily_digest"] = svc._canonical_payload_digest({"000099.SZ": {"close": 99.0}})
    identity_body = dict(identity)
    identity_body.pop("digest", None)
    identity["digest"] = svc._canonical_payload_digest(identity_body)
    execution_row["execution_input_identity"] = identity
    rows[0] = execution_row
    rolling["execution_days"] = rows
    backfill["rolling_research_account"] = rolling

    evidence = svc._build_lane_comparability_evidence(
        lane_id="R",
        shared_execution_condition_identity=shared_identity,
        frozen_market_snapshots_by_execution_date={"2026-01-06": market_snapshot},
        backfill_summary=backfill,
        plan_root=tmp_path,
        trading_days=["2026-01-05", "2026-01-06"],
        trader_types=["stable"],
    )

    alignment = _require_json_path(evidence, "actual_execution_alignment")
    assert alignment["status"] == "incomplete"
    assert "shared_execution_condition_changed:2026-01-06:daily_digest" in _require_json_list(
        alignment["reasons"]
    )


@pytest.mark.parametrize("remove_order_symbol", [False, True])
def test_lane_comparability_rejects_frozen_symbol_drift(
    tmp_path: Path, remove_order_symbol: bool,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    _write_lane_plan(tmp_path)
    shared_identity, market_snapshot, backfill = _execution_alignment_fixture(svc)
    daily = _require_json_dict(market_snapshot["daily_by_symbol"])
    if remove_order_symbol:
        daily.pop("000001.SZ")
        reason = "frozen_execution_symbol_coverage_missing:2026-01-06:000001.SZ"
    else:
        context = _require_json_dict(daily["000001.SZ"])
        context["close"] = 19.0
        daily["000001.SZ"] = context
        reason = "shared_execution_condition_changed:2026-01-06:order_daily_digest"
    market_snapshot["daily_by_symbol"] = daily

    evidence = svc._build_lane_comparability_evidence(
        lane_id="R",
        shared_execution_condition_identity=shared_identity,
        frozen_market_snapshots_by_execution_date={"2026-01-06": market_snapshot},
        backfill_summary=backfill,
        plan_root=tmp_path,
        trading_days=["2026-01-05", "2026-01-06"],
        trader_types=["stable"],
    )
    alignment = _require_json_path(evidence, "actual_execution_alignment")
    assert alignment["status"] == "incomplete"
    assert reason in _require_json_list(alignment["reasons"])


def test_lane_comparability_rejects_v2_full_daily_digest_drift(
    tmp_path: Path,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    _write_lane_plan(tmp_path)
    shared_identity, market_snapshot, backfill = _execution_alignment_fixture(svc)
    rolling = _require_json_path(backfill, "rolling_research_account")
    rows = _require_json_list(rolling["execution_days"])
    execution_row = _require_json_dict(rows[0])
    identity = _require_json_dict(execution_row["execution_input_identity"])
    assert identity["identity_scope"] == "named_seat_execution_input_sha256_v2"
    identity["daily_digest"] = "0" * 64
    identity_body = dict(identity)
    identity_body.pop("digest", None)
    identity["digest"] = svc._canonical_payload_digest(identity_body)
    execution_row["execution_input_identity"] = identity
    rows[0] = execution_row
    rolling["execution_days"] = rows
    backfill["rolling_research_account"] = rolling

    evidence = svc._build_lane_comparability_evidence(
        lane_id="R",
        shared_execution_condition_identity=shared_identity,
        frozen_market_snapshots_by_execution_date={"2026-01-06": market_snapshot},
        backfill_summary=backfill,
        plan_root=tmp_path,
        trading_days=["2026-01-05", "2026-01-06"],
        trader_types=["stable"],
    )

    alignment = _require_json_path(evidence, "actual_execution_alignment")
    assert alignment["status"] == "incomplete"
    assert "shared_execution_condition_changed:2026-01-06:daily_digest" in _require_json_list(
        alignment["reasons"]
    )


def test_freeze_shared_execution_conditions_carries_forward_prior_selector_symbols(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A later sell may reference a symbol that left that day's selector pool."""
    from zservices.trading import production_aligned_replay_service as svc

    snapshots = {
        "2026-01-05": ["000001.SZ", "000002.SZ"],
        "2026-01-06": ["000002.SZ", "000003.SZ"],
    }
    for day, symbols in snapshots.items():
        (tmp_path / f"{day}.json").write_text(
            json.dumps({"candidate_universe_tradable": symbols}),
            encoding="utf-8",
        )
    monkeypatch.setattr(
        svc,
        "snapshot_path_for",
        lambda *, snapshot_root, as_of: tmp_path / f"{as_of.isoformat()}.json",
    )
    captured: list[list[str]] = []
    missing_limit_day = ""
    suspended_on_missing_day: list[str] = []

    def _build_snapshot(*, symbols, plan_date, execution_date, require_valid_suspension=False):
        normalised = list(symbols)
        captured.append(normalised)
        limits = {
            symbol: {"up_limit": 11.0, "down_limit": 9.0}
            for symbol in normalised
        }
        suspended = []
        if execution_date == missing_limit_day:
            limits.pop("000001.SZ")
            suspended = suspended_on_missing_day
        return {
            "daily_by_symbol": {
                symbol: {"open": 10.0, "previous_close": 10.0}
                for symbol in normalised
            },
            "limits": limits,
            "suspended_symbols": suspended,
            "calendar": {"trading_days": [plan_date, execution_date]},
        }

    monkeypatch.setattr(svc, "build_named_seat_execution_market_snapshot", _build_snapshot)
    identity, frozen = svc._freeze_shared_execution_conditions(
        snapshot_root=tmp_path,
        trading_days=["2026-01-05", "2026-01-06", "2026-01-07"],
        base_config=svc.TradingPlanGenerationConfig(),
    )

    assert identity["status"] == "ok"
    assert identity["cost_model_id"] == "cn_a_stock_v0"
    assert captured == [
        ["000001.SZ", "000002.SZ"],
        ["000001.SZ", "000002.SZ", "000003.SZ"],
    ]
    assert set(frozen) == {"2026-01-06", "2026-01-07"}
    from zservices.training.rl_serving_runtime_observation import (
        capture_initial_policy_config_snapshot,
        capture_initial_risk_config_snapshot,
        use_bound_serving_policy_snapshot,
        use_bound_serving_risk_snapshot,
    )

    risk_path = tmp_path / "risk.json"
    from strategies.risk.risk_manager import RiskManager

    monkeypatch.setattr(RiskManager, "PAPER_ACTIVE_RISK_OVERRIDES_PATH", risk_path)
    _, snapshot = capture_initial_risk_config_snapshot()
    _, policy_snapshot = capture_initial_policy_config_snapshot()
    with use_bound_serving_risk_snapshot(snapshot), use_bound_serving_policy_snapshot(policy_snapshot):
        risk_identity, _ = svc._freeze_shared_execution_conditions(
            snapshot_root=tmp_path, trading_days=["2026-01-05", "2026-01-06", "2026-01-07"],
            base_config=svc.TradingPlanGenerationConfig(), bind_serving_risk=True,
        )
        first = svc.build_request_fingerprint(request_payload={"shared_execution_condition_identity": risk_identity}, current_incumbents_snapshot={})
        config = risk_identity["evaluation_risk_config_snapshot"]["config"]
        assert config == snapshot["config"]
        assert risk_identity["evaluation_policy_config_snapshot"]["config"] == policy_snapshot["config"]
        risk_path.write_text(json.dumps({"scope": "paper_only", "params": {"max_position_size": 0.2}}))
        repeated, _ = svc._freeze_shared_execution_conditions(
            snapshot_root=tmp_path, trading_days=["2026-01-05", "2026-01-06", "2026-01-07"],
            base_config=svc.TradingPlanGenerationConfig(), bind_serving_risk=True,
        )
        assert repeated == risk_identity
    _, changed = capture_initial_risk_config_snapshot()
    with use_bound_serving_risk_snapshot(changed), use_bound_serving_policy_snapshot(policy_snapshot):
        next_identity, _ = svc._freeze_shared_execution_conditions(
            snapshot_root=tmp_path, trading_days=["2026-01-05", "2026-01-06", "2026-01-07"],
            base_config=svc.TradingPlanGenerationConfig(), bind_serving_risk=True,
        )
    assert first != svc.build_request_fingerprint(request_payload={"shared_execution_condition_identity": next_identity}, current_incumbents_snapshot={})
    with pytest.raises(ValueError, match="risk_snapshot_not_bound"):
        svc._freeze_shared_execution_conditions(
            snapshot_root=tmp_path, trading_days=["2026-01-05", "2026-01-06", "2026-01-07"],
            base_config=svc.TradingPlanGenerationConfig(), bind_serving_risk=True,
        )

    missing_limit_day = "2026-01-07"
    incomplete, partial = svc._freeze_shared_execution_conditions(
        snapshot_root=tmp_path,
        trading_days=["2026-01-05", "2026-01-06", "2026-01-07"],
        base_config=svc.TradingPlanGenerationConfig(),
    )
    assert incomplete["status"] == "incomplete"
    assert "shared_execution_limit_coverage_missing:2026-01-07:1:000001.SZ" in incomplete["reasons"]
    assert set(partial) == {"2026-01-06"}

    suspended_on_missing_day = ["000001.SZ"]
    suspended, complete = svc._freeze_shared_execution_conditions(
        snapshot_root=tmp_path,
        trading_days=["2026-01-05", "2026-01-06", "2026-01-07"],
        base_config=svc.TradingPlanGenerationConfig(),
    )
    assert suspended["status"] == "ok"
    assert set(complete) == {"2026-01-06", "2026-01-07"}


def test_dry_run_skips_market_snapshot_freeze(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Coverage-only dry-runs must not load provider-backed market bars."""
    from zservices.trading import production_aligned_replay_service as svc

    snapshot_root = tmp_path / "snapshots"
    snapshot_root.mkdir()
    for day in ("2026-01-05", "2026-01-06"):
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text(
            json.dumps({"candidate_universe_tradable": ["000001.SZ"]}),
            encoding="utf-8",
        )
    account_root = tmp_path / "accounting"
    _write_valid_account_snapshots(tmp_path, ["2026-01-05", "2026-01-06"])
    registry_path = tmp_path / "serving_registry.json"
    registry_path.write_text(
        json.dumps({"incumbents": {"stable": {"artifact_id": "dry_run_fixture"}}}),
        encoding="utf-8",
    )

    monkeypatch.setattr(svc, "get_calendar_service", lambda: SimpleNamespace(
        get_trading_days=lambda **kwargs: SimpleNamespace(
            trading_days=["2026-01-05", "2026-01-06"], error_message=None,
        ),
    ))
    monkeypatch.setattr(svc, "_build_current_incumbents_snapshot", lambda **kwargs: {
        "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
        "rl_incumbents": {"status": "ok", "by_trader": {}},
    })
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])
    monkeypatch.setattr(svc, "_load_replay_generation_base_config", lambda: svc.TradingPlanGenerationConfig())
    monkeypatch.setattr(
        svc,
        "_freeze_shared_execution_conditions",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("dry-run must not freeze market data")),
    )
    monkeypatch.setattr(svc, "RUNTIME_DIR", tmp_path / "runtime")
    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05", end_date="2026-01-06", trader_types=["stable"], horizons=[25],
        replay_mode="rebuild_all_with_current_incumbents", alignment_mode="formal-current",
        snapshot_root=str(snapshot_root), account_snapshot_root=str(account_root),
        generated_plan_root_base=str(tmp_path / "generated"), runtime_channel="research_dry_run",
        trader_rl_serving_registry_override_path=str(registry_path),
        evaluation_seat_allocation_mode="production", evaluation_target_source="formal_current",
        dry_run=True, write_reports=False,
    )
    assert report["status"] == "dry_run"
    shared = report["request"]["shared_execution_condition_identity"]
    assert shared["status"] == "incomplete"
    assert shared["reasons"] == ["dry_run_market_freeze_skipped"]


@pytest.mark.parametrize(
    ("drift_field", "drift_value"),
    [
        ("limit_digest", "changed"),
        ("suspend_digest", "changed"),
        ("calendar_digest", "changed"),
        ("commission", 0.002),
        ("slippage", 0.0008),
        ("execution_semantics", "changed"),
        ("buy_quantity_contract_version", "legacy"),
        ("buy_quantity_contract_version", None),
    ],
)
def test_lane_comparability_evidence_rejects_shared_condition_drift(
    tmp_path: Path,
    drift_field: str,
    drift_value: object,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    _write_lane_plan(tmp_path)
    shared_identity, market_snapshot, backfill = _execution_alignment_fixture(
        svc,
        drift_field=drift_field,
        drift_value=drift_value,
    )

    evidence = svc._build_lane_comparability_evidence(
        lane_id="F",
        shared_execution_condition_identity=shared_identity,
        frozen_market_snapshots_by_execution_date={"2026-01-06": market_snapshot},
        backfill_summary=backfill,
        plan_root=tmp_path,
        trading_days=["2026-01-05", "2026-01-06"],
        trader_types=["stable"],
    )

    alignment = _require_json_path(evidence, "actual_execution_alignment")
    assert alignment["status"] == "incomplete"
    assert any(
        f"shared_execution_condition_changed:2026-01-06:{drift_field}" == reason
        for reason in _require_json_list(alignment["reasons"])
    )


def test_production_aligned_replay_blocks_offline_eval_override_on_official_channel(tmp_path: Path) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    override_path = tmp_path / "offline_eval.json"
    override_path.write_text(json.dumps({"run_id": "seed", "window_end": "2026-01-07"}), encoding="utf-8")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-07",
        trader_types=["default"],
        replay_mode="rebuild_all_with_current_incumbents",
        runtime_channel="official",
        offline_eval_report_override_path=str(override_path),
        generated_plan_root_base=str(tmp_path / "generated"),
        write_reports=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "invalid_research_override_request"
    assert "official_runtime_channel_cannot_use_offline_eval_report_override_path" in str(report["error"])


def test_production_aligned_replay_blocks_equal_seat_on_official_channel() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-07",
        trader_types=["stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        runtime_channel="official",
        alignment_mode="formal-current",
        evaluation_seat_allocation_mode="equal_seat",
        write_reports=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "invalid_research_override_request"
    assert "official_runtime_channel_cannot_use_research_equal_seat_allocation" in str(report["error"])


def test_production_aligned_replay_blocks_offline_eval_horizon_override_on_official_channel(
    tmp_path: Path,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-07",
        trader_types=["default"],
        replay_mode="rebuild_all_with_current_incumbents",
        runtime_channel="official",
        offline_eval_horizon_override=25,
        generated_plan_root_base=str(tmp_path / "generated"),
        write_reports=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "invalid_research_override_request"
    assert "official_runtime_channel_cannot_use_offline_eval_horizon_override" in str(report["error"])


def test_production_aligned_replay_rebuild_all_with_current_incumbents_passes_research_trading_policy_override(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    runtime_dir = tmp_path / "runtime_data"
    override_path = tmp_path / "policy_override.json"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    trading_days = ["2026-01-05"]
    for day in trading_days:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    write_valid_account_snapshots(runtime_dir, trading_days)
    override_payload = {
        "schema_version": 1,
        "policy_version": "research_idle_cash_compare_v1",
        "max_orders_per_trader_override": 2,
        "idle_cash_deployment": {
            "enabled": True,
            "min_cash_ratio_above_target": 0.1,
            "deployment_fraction": 0.7,
            "max_daily_turnover_buy_cap": 0.6,
        },
        "generation_limits_override": {
            "freeze_max_orders_at_base": True,
        },
    }
    override_path.write_text(json.dumps(override_payload, ensure_ascii=False), encoding="utf-8")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: {
            "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
            "rl_incumbents": {"status": "ok", "by_trader": {}},
        },
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])
    monkeypatch.setattr(
        svc,
        "try_build_trading_plan_generation_config_from_ssot",
        lambda: svc.TradingPlanGenerationConfig(),
    )
    generate_calls: list[dict[str, Any]] = []

    def _fake_generate_plan(**kwargs):
        generate_calls.append(dict(kwargs))
        out_dir = Path(str(kwargs["output_dir"]))
        for trader_type in list(kwargs["trader_types"]):
            write_plan_file(out_dir.parent, out_dir.name, str(trader_type))

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {"status": "ok", "summary": "ok", "artifacts": {}},
    )
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        account_snapshot_root=str(runtime_dir / "accounting"),
        generated_plan_root_base=str(generated_root),
        runtime_channel="research_idle_cash_compare",
        trading_policy_override_path=str(override_path),
        write_reports=False,
    )

    assert report["status"] == "ok"
    trading_policy_override = _require_json_path(report["results"], "trading_policy_override")
    assert trading_policy_override["status"] == "loaded"
    assert trading_policy_override["policy_version"] == "research_idle_cash_compare_v1"
    assert generate_calls
    assert int(generate_calls[0]["config"].max_orders_per_trader) == 2
    assert generate_calls[0]["policy_config_override"] == override_payload
    assert str(generate_calls[0]["policy_config_override_source"]).endswith("policy_override.json")


def test_production_aligned_replay_rebuild_all_with_frozen_incumbent_overrides(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    runtime_dir = tmp_path / "runtime_data"
    override_snapshot_path = tmp_path / "override" / "current_incumbents_snapshot.json"
    override_registry_path = tmp_path / "override" / "trader_rl_incumbent_registry.json"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    trading_days = ["2026-01-05"]
    for day in trading_days:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    write_valid_account_snapshots(runtime_dir, trading_days)

    override_snapshot = {
        "generated_at": "2026-01-04T12:00:00+00:00",
        "stock_selector": {
            "status": "ok",
            "version_id": "selector_demo",
            "manifest_path": str((tmp_path / "selector_manifest.json").as_posix()),
            "manifest_exists": True,
            "model_paths": {"stable": str((tmp_path / "selector_model.bin").as_posix())},
        },
        "rl_incumbents": {
            "status": "ok",
            "updated_at_utc": "2026-01-04T12:00:00+00:00",
            "by_trader": {
                "stable": {
                    "status": "ok",
                    "artifact_id": "stable_rl_demo",
                    "manifest_path": str((tmp_path / "stable_rl_manifest.json").as_posix()),
                    "manifest_exists": True,
                    "updated_at_utc": "2026-01-04T12:00:00+00:00",
                    "as_of_date": "2026-01-04",
                }
            },
        },
        "facts_only": True,
    }
    override_registry = {
        "updated_at_utc": "2026-01-04T12:00:00+00:00",
        "incumbents": {
            "stable": {
                "artifact_id": "stable_rl_demo",
                "manifest_path": str((tmp_path / "stable_rl_manifest.json").as_posix()),
                "updated_at_utc": "2026-01-04T12:00:00+00:00",
                "as_of_date": "2026-01-04",
            }
        },
    }
    (tmp_path / "selector_manifest.json").write_text("{}", encoding="utf-8")
    (tmp_path / "selector_model.bin").write_text("demo", encoding="utf-8")
    (tmp_path / "stable_rl_manifest.json").write_text("{}", encoding="utf-8")
    override_snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    override_snapshot_path.write_text(json.dumps(override_snapshot, ensure_ascii=False), encoding="utf-8")
    override_registry_path.write_text(json.dumps(override_registry, ensure_ascii=False), encoding="utf-8")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: (_ for _ in ()).throw(AssertionError("should_use_override_snapshot")),
    )
    monkeypatch.setattr(svc, "try_build_trading_plan_generation_config_from_ssot", lambda: svc.TradingPlanGenerationConfig())
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])
    generate_calls: list[dict[str, Any]] = []

    def _fake_generate_plan(**kwargs):
        generate_calls.append(dict(kwargs))
        out_dir = Path(str(kwargs["output_dir"]))
        for trader_type in list(kwargs["trader_types"]):
            write_plan_file(out_dir.parent, out_dir.name, str(trader_type))

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {"status": "ok", "summary": "ok", "artifacts": {}},
    )
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        generated_plan_root_base=str(generated_root),
        runtime_channel="research_compare",
        current_incumbents_snapshot_override_path=str(override_snapshot_path),
        trader_rl_serving_registry_override_path=str(override_registry_path),
        write_reports=False,
    )

    assert report["status"] == "ok"
    results = _require_json_dict(report["results"])
    current_incumbents_snapshot_override = _require_json_dict(results["current_incumbents_snapshot_override"])
    assert current_incumbents_snapshot_override["status"] == "loaded"
    assert _require_json_dict(results["trader_rl_serving_registry_override"])["status"] == "loaded"
    assert str(current_incumbents_snapshot_override["path"]).endswith(
        "override/current_incumbents_snapshot.json"
    )
    assert generate_calls
    cfg = generate_calls[0]["config"]
    assert cfg is not None
    assert str(cfg.trader_rl_serving_registry_path) == str(override_registry_path.as_posix())


def test_load_current_incumbents_snapshot_override_accepts_completed_replay_artifact(tmp_path: Path) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot = {
        "stock_selector": {"status": "ok", "version_id": "selector_old"},
        "rl_incumbents": {"status": "ok", "by_trader": {}},
    }
    replay_path = tmp_path / "completed_replay.json"
    replay_path.write_text(
        json.dumps({"status": "ok", "results": {"current_incumbents_snapshot": snapshot}}, ensure_ascii=False),
        encoding="utf-8",
    )

    loaded, diagnostic = svc._load_current_incumbents_snapshot_override(
        override_path=str(replay_path),
        runtime_channel="research_selector_ab",
    )

    assert loaded == snapshot
    assert diagnostic["status"] == "loaded"
    assert diagnostic["snapshot_source"] == "replay_results"


def test_load_current_incumbents_snapshot_override_rejects_selector_model_path_alias_conflict(
    tmp_path: Path,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    replay_path = tmp_path / "conflicting_replay.json"
    replay_path.write_text(
        json.dumps(
            {
                "results": {
                    "current_incumbents_snapshot": {
                        "stock_selector": {
                            "model_paths": {"trend": "/app/models/trend-a.pkl"},
                            "model_path_by_trader": {
                                "trend": "/app/models/trend-b.pkl"
                            },
                        },
                        "rl_incumbents": {"status": "ok", "by_trader": {}},
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(
        ValueError,
        match="current_incumbents_snapshot_override_selector_model_path_alias_conflict",
    ):
        svc._load_current_incumbents_snapshot_override(
            override_path=str(replay_path),
            runtime_channel="research_selector_ab",
        )


def test_production_aligned_replay_blocks_trading_policy_override_on_official_channel(tmp_path: Path) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    override_path = tmp_path / "policy_override.json"
    override_path.write_text(json.dumps({"schema_version": 1, "policy_version": "demo"}, ensure_ascii=False), encoding="utf-8")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        trader_types=["default"],
        replay_mode="rebuild_missing_artifacts",
        runtime_channel="official",
        trading_policy_override_path=str(override_path),
        write_reports=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "invalid_research_override_request"
    assert "official_runtime_channel_cannot_use_trading_policy_override_path" in str(report.get("error") or "")


def test_production_aligned_replay_blocks_incumbent_overrides_on_official_channel(tmp_path: Path) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    override_path = tmp_path / "current_incumbents_snapshot.json"
    registry_path = tmp_path / "trader_rl_incumbent_registry.json"
    override_path.write_text(
        json.dumps({"stock_selector": {"status": "ok"}, "rl_incumbents": {"status": "ok"}}, ensure_ascii=False),
        encoding="utf-8",
    )
    registry_path.write_text(json.dumps({"incumbents": {"stable": {"artifact_id": "demo"}}}, ensure_ascii=False), encoding="utf-8")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        trader_types=["default"],
        replay_mode="rebuild_all_with_current_incumbents",
        runtime_channel="official",
        current_incumbents_snapshot_override_path=str(override_path),
        trader_rl_serving_registry_override_path=str(registry_path),
        write_reports=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "invalid_research_override_request"
    assert "official_runtime_channel_cannot_use_current_incumbents_snapshot_override_path" in str(report.get("error") or "")


def test_production_aligned_replay_rebuild_all_freezes_arbitration_weight_smoothing_for_off_lane(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    runtime_dir = tmp_path / "runtime_data"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    trading_days = ["2026-01-05"]
    for day in trading_days:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    write_valid_account_snapshots(runtime_dir, trading_days)

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: {
            "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
            "rl_incumbents": {"status": "ok", "by_trader": {}},
        },
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])
    monkeypatch.setattr(
        svc,
        "try_build_trading_plan_generation_config_from_ssot",
        lambda: svc.TradingPlanGenerationConfig(),
    )
    generate_calls: list[dict[str, Any]] = []

    def _fake_generate_plan(**kwargs):
        generate_calls.append(dict(kwargs))
        out_dir = Path(str(kwargs["output_dir"]))
        for trader_type in list(kwargs["trader_types"]):
            write_plan_file(out_dir.parent, out_dir.name, str(trader_type))

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)
    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", lambda **kwargs: {"status": "ok", "summary": "ok", "artifacts": {}})
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        account_snapshot_root=str(runtime_dir / "accounting"),
        generated_plan_root_base=str(generated_root),
        write_reports=False,
    )

    assert report["status"] == "ok"
    cfg = generate_calls[0]["config"]
    assert cfg is not None
    assert not hasattr(cfg, "offline_eval_weight_ema_alpha")
    assert not hasattr(cfg, "offline_eval_weight_max_delta_per_update")


def test_production_aligned_replay_rebuild_all_rejects_formal_generated_plan_root() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-07",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        generated_plan_root_base="reports/trader_plans",
        write_reports=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "generated_plan_root_base_points_to_formal_trading_plan_root"
    generated_plan_root_guard = _require_json_path(report["results"], "generated_plan_root_guard")
    assert generated_plan_root_guard["status"] == "blocked"
    assert generated_plan_root_guard["formal_root_kind"] == "formal_trading_plan_root"


def test_production_aligned_replay_rebuild_all_rejects_formal_accounting_generated_plan_root() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-07",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        generated_plan_root_base="runtime_data/accounting/replay_generated_plans",
        write_reports=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "generated_plan_root_base_points_to_formal_accounting_root"
    guard = _require_json_path(report["results"], "generated_plan_root_guard")
    assert guard["status"] == "blocked"
    assert guard["formal_root_kind"] == "formal_accounting_root"


def test_policy_raw_research_seed_root_guard_rejects_formal_accounting_tree(
    tmp_path: Path,
) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    formal_root = tmp_path / "runtime_data" / "accounting"
    assert svc._match_formal_accounting_snapshot_root(
        formal_root / "account_snapshot_history"
    ) is None

    original_formal_root = svc.FORMAL_ACCOUNTING_ROOT
    try:
        svc.FORMAL_ACCOUNTING_ROOT = formal_root
        guard = svc._match_formal_accounting_snapshot_root(
            formal_root / "account_snapshot_history"
        )
    finally:
        svc.FORMAL_ACCOUNTING_ROOT = original_formal_root

    assert guard is not None
    assert guard["formal_root_kind"] == "formal_accounting_root"
    assert guard["account_snapshot_root"].endswith("account_snapshot_history")


def test_production_aligned_replay_prepare_only_stops_after_plan_artifacts(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    runtime_dir = tmp_path / "runtime_data"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    trading_days = ["2026-01-05", "2026-01-06"]
    for day in trading_days:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    write_valid_account_snapshots(runtime_dir, trading_days)

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: {
            "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
            "rl_incumbents": {"status": "ok", "by_trader": {}},
        },
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])

    def _fake_generate_plan(**kwargs):
        out_dir = Path(str(kwargs["output_dir"]))
        for trader_type in list(kwargs["trader_types"]):
            write_plan_file(out_dir.parent, out_dir.name, str(trader_type))

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)
    called = {"eval": 0}

    def _fake_eval(**kwargs):
        called["eval"] += 1
        return {"status": "ok", "summary": "should_not_run", "artifacts": {}}

    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", _fake_eval)
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-06",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        account_snapshot_root=str(runtime_dir / "accounting"),
        generated_plan_root_base=str(generated_root),
        prepare_only=True,
        write_reports=False,
    )

    assert report["status"] == "prepare_only"
    assert report["reason"] == "prepare_only_stop_after_plan_artifacts"
    results = _require_json_dict(report["results"])
    assert _require_json_dict(results["prepare_only"])["status"] == "ok"
    assert results["selected_window_ends"] == ["2026-01-06"]
    assert called["eval"] == 0


def test_production_aligned_replay_rebuild_all_with_current_incumbents_reuses_historical_account_context(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    runtime_dir = tmp_path / "runtime_data"
    custom_account_root = tmp_path / "research_accounts" / "accounting"
    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    (custom_account_root / "account_snapshot_history").mkdir(parents=True, exist_ok=True)

    trading_days = ["2026-01-05"]
    for day in trading_days:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
        (
            custom_account_root / "account_snapshot_history" / f"{day}_account_snapshot.json"
        ).write_text(
            json.dumps(
                {
                    "as_of_date": day,
                    "timezone": "Asia/Shanghai",
                    "status": "ok",
                    "cash": 88000.0,
                    "current_portfolio_value": 100000.0,
                    "peak_portfolio_value": 102000.0,
                    "day_start_portfolio_value": 99500.0,
                    "intraday_peak_portfolio_value": 101000.0,
                    "positions": {"000001.SZ": {"shares": 1000.0, "cost_price": 10.0}},
                    "seats": {
                        "stable": {"cash": 88000.0, "positions": {"000001.SZ": {"shares": 1000.0}}},
                        "trend": {"cash": 4000.0, "positions": {}},
                        "opportunistic": {"cash": 4000.0, "positions": {}},
                        "explorer": {"cash": 4000.0, "positions": {}},
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: {
            "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
            "rl_incumbents": {"status": "ok", "by_trader": {}},
        },
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])

    captured: list[dict[str, Any]] = []

    def _fake_generate_plan(**kwargs):
        captured.append(dict(kwargs))
        out_dir = Path(str(kwargs["output_dir"]))
        for trader_type in list(kwargs["trader_types"]):
            write_plan_file(out_dir.parent, out_dir.name, str(trader_type))

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {"status": "ok", "summary": "ok", "artifacts": {}},
    )
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        account_snapshot_root=str(custom_account_root),
        generated_plan_root_base=str(generated_root),
        write_reports=False,
    )

    assert report["status"] == "ok"
    assert captured
    account_config = captured[0]["account_config"]
    assert isinstance(account_config, dict)
    assert account_config["positions_schema_version"] == "account_positions_v1"
    assert float(account_config["available_cash"]) == 88000.0
    assert "research_accounts/accounting/account_snapshot_history" in str(account_config.get("source") or "")
    assert str(account_config.get("source") or "").startswith("ssot(")
    assert "stable" in _require_json_dict(account_config.get("seats"))
    assert _require_json_path(report["results"], "backfill")["days_with_missing_account_snapshot"] == 0


def test_production_aligned_replay_rebuild_all_with_current_incumbents_requires_explicit_account_snapshot_root(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    (snapshot_root / "2026-01-05_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")

    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        alignment_mode="formal-current",
        snapshot_root=str(snapshot_root),
        generated_plan_root_base=str(generated_root),
        write_reports=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "account_snapshot_root_required_for_rebuild_all_with_current_incumbents"
    guard = _require_json_path(report["results"], "account_snapshot_root_guard")
    assert guard["status"] == "blocked"
    assert guard["replay_mode"] == "rebuild_all_with_current_incumbents"
    assert guard["required_account_snapshot_root"] == "explicit_research_account_snapshot_root"


def test_production_aligned_replay_rebuild_all_rejects_empty_account_snapshot_root(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot_root = tmp_path / "snapshots"
    account_root = tmp_path / "research_account"
    generated_root = tmp_path / "generated"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    account_root.mkdir(parents=True, exist_ok=True)
    (snapshot_root / "2026-01-05_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")

    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        alignment_mode="formal-current",
        snapshot_root=str(snapshot_root),
        account_snapshot_root=str(account_root),
        generated_plan_root_base=str(generated_root),
        write_reports=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "account_snapshot_root_seed_missing"
    guard = _require_json_path(report["results"], "account_snapshot_root_guard")
    assert guard["status"] == "blocked"
    assert guard["inspected_snapshot_count"] == 0
    assert not generated_root.exists()


def test_production_aligned_replay_marks_static_research_seed_for_rolling_reconstruction(
    tmp_path: Path,
) -> None:
    from zservices.trading.production_aligned_replay_account_timeline import (
        inspect_static_research_seed_account_root,
    )

    account_root = tmp_path / "research_accounts" / "cash_200000_seed"
    history_dir = account_root / "account_snapshot_history"
    history_dir.mkdir(parents=True, exist_ok=True)
    (history_dir / "2026-01-05_account_snapshot.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-01-05",
                "status": "ok",
                "cash": 200000.0,
                "current_portfolio_value": 200000.0,
                    "positions": {},
                    "seats": _empty_formal_seats(cash=50000.0),
                "evidence": {
                    "source": "max_position_size_offline_compare.research_initial_cash",
                    "research_only": True,
                    "not_governed_safe": True,
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    guard = inspect_static_research_seed_account_root(account_root=account_root)

    assert guard["status"] == "requires_rolling_reconstruction"
    assert guard["static_research_seed_snapshot_count"] == 1


def test_production_aligned_replay_recognizes_ai_zero_cash_seed_source(
    tmp_path: Path,
) -> None:
    from zservices.trading.production_aligned_replay_account_timeline import (
        inspect_static_research_seed_account_root,
    )

    account_root = tmp_path / "replay_seeds" / "zero_cash"
    history_dir = account_root / "account_snapshot_history"
    history_dir.mkdir(parents=True, exist_ok=True)
    (history_dir / "2026-08-17_account_snapshot.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-08-17",
                "status": "ok",
                "cash": 200000.0,
                "current_portfolio_value": 200000.0,
                "positions": {},
                "evidence": {
                    "source": "replay_static_zero_cash_seed_v1",
                    "research_only": False,
                    "not_governed_safe": True,
                },
            }
        ),
        encoding="utf-8",
    )

    guard = inspect_static_research_seed_account_root(account_root=account_root)

    assert guard["status"] == "requires_rolling_reconstruction"
    assert guard["static_research_seed_snapshot_count"] == 1


def test_rolling_research_account_carries_canonical_fill_into_next_day_snapshot(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import pandas as pd

    from zservices.trading.production_aligned_replay_account_timeline import (
        append_prior_plan_fills_and_build_next_account_config,
        prepare_rolling_research_account,
    )

    class _DataManager:
        def get_stock_data(self, *args: object, **kwargs: object) -> pd.DataFrame:
            return pd.DataFrame(
                {
                    "open": [11.0],
                    "high": [11.2],
                    "low": [10.8],
                    "close": [11.0],
                    "volume": [100000.0],
                    "pre_close": [10.0],
                },
                index=pd.to_datetime(["2026-01-06"]),
            )

    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        lambda: _DataManager(),
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.get_local_unified_data_manager",
        lambda: _DataManager(),
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.load_stk_limit_snapshot",
        lambda _day: {"000001.SZ": {"up_limit": 12.0, "down_limit": 8.0}},
    )
    seed_root = tmp_path / "research_accounts" / "cash_200000_seed"
    seed_history = seed_root / "account_snapshot_history"
    seed_history.mkdir(parents=True, exist_ok=True)
    seed_history.joinpath("2026-01-05_account_snapshot.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-01-05",
                "timezone": "Asia/Shanghai",
                "status": "ok",
                "cash": 200000.0,
                "current_portfolio_value": 200000.0,
                "peak_portfolio_value": 200000.0,
                "day_start_portfolio_value": 200000.0,
                "intraday_peak_portfolio_value": 200000.0,
                "positions": {},
                "seat_cash_by_id": {
                    "stable": 45000.0,
                    "trend": 45000.0,
                    "opportunistic": 45000.0,
                    "explorer": 45000.0,
                },
                "seats": _empty_formal_seats(cash=45000.0),
                "seat_deployable_cash_by_id": {
                    "stable": 45000.0,
                    "trend": 45000.0,
                    "opportunistic": 45000.0,
                    "explorer": 45000.0,
                },
                "evidence": {
                    "source": "max_position_size_offline_compare.research_initial_cash",
                    "research_only": True,
                    "not_governed_safe": True,
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rolling_root = tmp_path / "plans" / "research_accounting"
    prepare_rolling_research_account(
        seed_account_root=seed_root,
        output_root=rolling_root,
        first_day="2026-01-05",
        lane_id="R",
    )
    resumed = prepare_rolling_research_account(
        seed_account_root=seed_root,
        output_root=rolling_root,
        first_day="2026-01-05",
        lane_id="R",
    )
    assert resumed["resumed"] is True
    seed_snapshot = json.loads(
        (rolling_root / "account_snapshot_history" / "2026-01-05_account_snapshot.json").read_text(
            encoding="utf-8"
        )
    )
    epoch = json.loads((rolling_root / "account_epoch.json").read_text(encoding="utf-8"))
    assert seed_snapshot["epoch_id"].startswith("research_r_20260105_")
    assert seed_snapshot["epoch_id"] == epoch["epoch_id"]
    assert seed_snapshot["evidence"]["lane_id"] == "R"
    assert seed_snapshot["evidence"]["seed_state_digest"] == epoch["seed_state_digest"]
    plan_day_root = tmp_path / "plans" / "2026-01-05"
    plan_day_root.mkdir(parents=True, exist_ok=True)
    plan_day_root.joinpath("trading_plan_stable.json").write_text(
        json.dumps(
            {
                "plan_metadata": {
                    "cost_model": {"commission": 0.00012, "slippage": 0.0002}
                },
                "trading_plan": {
                    "orders": [
                        {
                            "symbol": "000001.SZ",
                            "action": "buy",
                            "quantity": 1000,
                            "price": 10.0,
                            "seat_id": "stable",
                            "owner_trader": "stable",
                            "transaction_cost_estimate": 10.0,
                        }
                    ]
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    account_config, summary = append_prior_plan_fills_and_build_next_account_config(
        account_root=rolling_root,
        prior_plan_day_root=plan_day_root,
        prior_snapshot_date="2026-01-05",
        execution_date="2026-01-06",
        trader_types=["stable"],
        lane_id="R",
    )

    assert summary["appended_fill_count"] == 1
    assert summary["blocked_buy_count"] == 0
    assert _require_json_number(account_config["cash"]) == pytest.approx(188996.4797)
    assert account_config["account_recovery_evidence_history_dir"] == str(
        rolling_root / "account_snapshot_history"
    ).replace("\\", "/")
    assert account_config["source"] == f"ssot({rolling_root.as_posix()})"
    positions = _require_json_dict(account_config["positions"])
    assert _require_json_number(_require_json_dict(positions["000001.SZ"])["shares"]) == 1000.0
    stable_seat = _require_json_dict(_require_json_dict(account_config["seats"])["stable"])
    assert _require_json_number(stable_seat["deployable_cash"]) == pytest.approx(38996.4797)
    assert _require_json_number(stable_seat["reserved_cash"]) == 0.0
    persisted_next_snapshot = json.loads(
        (rolling_root / "account_snapshot_history" / "2026-01-06_account_snapshot.json").read_text(
            encoding="utf-8"
        )
    )
    persisted_stable_seat = _require_json_dict(persisted_next_snapshot["seats"]["stable"])
    assert _require_json_number(persisted_stable_seat["deployable_cash"]) == pytest.approx(38996.4797)
    assert _require_json_number(persisted_stable_seat["reserved_cash"]) == 0.0
    stable_position = _require_json_path(stable_seat, "positions", "000001.SZ")
    assert _require_json_number(stable_position["shares_total"]) == 1000.0
    assert _require_json_number(stable_position["sellable_shares"]) == 0.0
    assert _require_json_number(stable_position["locked_shares_today"]) == 1000.0
    events = [
        json.loads(line)
        for line in (rolling_root / "account_events.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    fill_payload = _require_json_dict(events[-1]["payload"])
    assert _require_json_number(fill_payload["planned_price"]) == 10.0
    assert _require_json_number(fill_payload["price"]) == pytest.approx(11.0022)
    assert _require_json_number(fill_payload["fees_total"]) == pytest.approx(1.3203)

    snapshot_path = rolling_root / "account_snapshot_history" / "2026-01-06_account_snapshot.json"
    snapshot_before_resume = snapshot_path.read_bytes()

    resumed_config, resumed_summary = append_prior_plan_fills_and_build_next_account_config(
        account_root=rolling_root,
        prior_plan_day_root=plan_day_root,
        prior_snapshot_date="2026-01-05",
        execution_date="2026-01-06",
        trader_types=["stable"],
        lane_id="R",
    )

    assert resumed_summary["appended_fill_count"] == 0
    assert _require_json_number(resumed_config["cash"]) == pytest.approx(188996.4797)
    resumed_positions = _require_json_dict(resumed_config["positions"])
    assert _require_json_number(_require_json_dict(resumed_positions["000001.SZ"])["shares"]) == 1000.0
    assert snapshot_path.read_bytes() == snapshot_before_resume


def test_rolling_research_account_cannot_sell_another_seat_position(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import pandas as pd

    from zservices.trading.production_aligned_replay_account_timeline import (
        append_prior_plan_fills_and_build_next_account_config,
        prepare_rolling_research_account,
    )

    class _DataManager:
        def get_stock_data(self, *args: object, **kwargs: object) -> pd.DataFrame:
            return pd.DataFrame(
                {
                    "open": [10.0, 10.0],
                    "high": [10.2, 10.2],
                    "low": [9.8, 9.8],
                    "close": [10.0, 10.0],
                    "volume": [100000.0, 100000.0],
                    "pre_close": [10.0, 10.0],
                },
                index=pd.to_datetime(["2026-01-06", "2026-01-07"]),
            )

    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        lambda: _DataManager(),
    )
    monkeypatch.setattr(
        "zservices.trading.named_seat_order_execution.get_local_unified_data_manager",
        lambda: _DataManager(),
    )
    seed_root = tmp_path / "research_accounts" / "cash_200000_seed"
    seed_history = seed_root / "account_snapshot_history"
    seed_history.mkdir(parents=True, exist_ok=True)
    seed_history.joinpath("2026-01-05_account_snapshot.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-01-05",
                "timezone": "Asia/Shanghai",
                "status": "ok",
                "cash": 200000.0,
                "current_portfolio_value": 200000.0,
                "peak_portfolio_value": 200000.0,
                "day_start_portfolio_value": 200000.0,
                "intraday_peak_portfolio_value": 200000.0,
                "positions": {},
                "seat_cash_by_id": {"stable": 45000.0, "trend": 45000.0},
                "seat_deployable_cash_by_id": {"stable": 45000.0, "trend": 45000.0},
                "seats": _empty_formal_seats(cash=50000.0),
                "evidence": {
                    "source": "max_position_size_offline_compare.research_initial_cash",
                    "research_only": True,
                    "not_governed_safe": True,
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    rolling_root = tmp_path / "plans" / "research_accounting"
    prepare_rolling_research_account(
        seed_account_root=seed_root,
        output_root=rolling_root,
        first_day="2026-01-05",
        lane_id="R",
    )
    buy_root = tmp_path / "plans" / "2026-01-05"
    buy_root.mkdir(parents=True, exist_ok=True)
    buy_root.joinpath("trading_plan_stable.json").write_text(
        json.dumps(
            {
                "plan_metadata": {"cost_model": {"commission": 0.00012, "slippage": 0.0002}},
                "trading_plan": {"orders": [{"symbol": "000001.SZ", "action": "buy", "quantity": 200, "price": 10.0, "seat_id": "stable"}]},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    buy_root.joinpath("trading_plan_trend.json").write_text(
        json.dumps(
            {
                "plan_metadata": {"cost_model": {"commission": 0.00012, "slippage": 0.0002}},
                "trading_plan": {"orders": [{"symbol": "000001.SZ", "action": "buy", "quantity": 800, "price": 10.0, "seat_id": "trend"}]},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    append_prior_plan_fills_and_build_next_account_config(
        account_root=rolling_root,
        prior_plan_day_root=buy_root,
        prior_snapshot_date="2026-01-05",
        execution_date="2026-01-06",
        trader_types=["stable", "trend"],
        lane_id="R",
    )
    sell_root = tmp_path / "plans" / "2026-01-06"
    sell_root.mkdir(parents=True, exist_ok=True)
    sell_root.joinpath("trading_plan_stable.json").write_text(
        json.dumps(
            {
                "plan_metadata": {"cost_model": {"commission": 0.00012, "slippage": 0.0002}},
                "trading_plan": {"orders": [{"symbol": "000001.SZ", "action": "sell", "quantity": 1000, "price": 10.0, "seat_id": "stable"}]},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    account_config, summary = append_prior_plan_fills_and_build_next_account_config(
        account_root=rolling_root,
        prior_plan_day_root=sell_root,
        prior_snapshot_date="2026-01-06",
        execution_date="2026-01-07",
        trader_types=["stable"],
        lane_id="R",
    )

    assert summary["appended_fill_count"] == 0
    assert summary["skipped_sell_count"] == 1
    positions = _require_json_dict(account_config["positions"])
    assert _require_json_number(_require_json_dict(positions["000001.SZ"])["shares"]) == 1000.0
    seats = _require_json_dict(account_config["seats"])
    assert _require_json_number(
        _require_json_path(seats, "stable", "positions", "000001.SZ")["shares_total"]
    ) == 200.0
    assert _require_json_number(
        _require_json_path(seats, "trend", "positions", "000001.SZ")["shares_total"]
    ) == 800.0


def test_rolling_research_account_rejects_incompatible_existing_root(tmp_path: Path) -> None:
    from zservices.trading.production_aligned_replay_account_timeline import (
        prepare_rolling_research_account,
    )

    seed_root = tmp_path / "research_accounts" / "cash_200000_seed"
    seed_history = seed_root / "account_snapshot_history"
    seed_history.mkdir(parents=True, exist_ok=True)
    seed_history.joinpath("2026-01-05_account_snapshot.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-01-05",
                "status": "ok",
                "cash": 200000.0,
                "current_portfolio_value": 200000.0,
                "positions": {},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    incompatible_root = tmp_path / "generated" / "other_request" / "research_accounting"
    incompatible_root.mkdir(parents=True, exist_ok=True)

    try:
        prepare_rolling_research_account(
            seed_account_root=seed_root,
            output_root=incompatible_root,
            first_day="2026-01-05",
            lane_id="R",
        )
        raise AssertionError("incompatible output root must not be reused")
    except ValueError as exc:
        assert str(exc) == "rolling_research_account_output_root_incompatible"


def test_ai_account_carry_forward_uses_unified_a_seat(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading import production_aligned_replay_account_timeline as timeline

    account_root = tmp_path / "research_accounts" / "A"
    history = account_root / "account_snapshot_history"
    history.mkdir(parents=True, exist_ok=True)
    (account_root / "account_epoch.json").write_text(
        json.dumps(
            {
                "source": "production_aligned_replay.rolling_research_initial_seed_v2",
                "research_only": True,
                "lane_id": "A",
                "epoch_id": "research_a_20260105_snapshot_v1",
                "seed_state_digest": "seed-digest",
                "seed_source_epoch_id": "formal-seed",
                "seed_as_of_date": "2026-01-05",
            }
        ),
        encoding="utf-8",
    )
    base_snapshot = {
        "as_of_date": "2026-01-05",
        "status": "ok",
        "cash": 100000.0,
        "current_portfolio_value": 100000.0,
        "positions": {},
        "evidence": {"research_only": True, "lane_id": "A"},
    }
    (history / "2026-01-05_account_snapshot.json").write_text(
        json.dumps(base_snapshot), encoding="utf-8"
    )
    (history / "2026-01-06_account_snapshot.json").write_text(
        json.dumps({**base_snapshot, "as_of_date": "2026-01-06"}), encoding="utf-8"
    )

    class _SnapshotService:
        def __init__(self) -> None:
            self.kwargs: dict[str, object] = {}

        def try_build_account_config(self, *, as_of_date: str):
            return {
                "as_of_date": as_of_date,
                "cash": 100000.0,
                "total_value": 100000.0,
                "positions": {},
                "seats": {"A": {"cash": 100000.0, "positions": {}}},
            }

    service = _SnapshotService()

    def _build(*, account_root: Path, **kwargs: object):
        service.kwargs = {"account_root": account_root, **kwargs}
        return service

    monkeypatch.setattr(timeline, "_build_account_snapshot_service", _build)

    _, summary = timeline.carry_forward_research_account_snapshot(
        account_root=account_root,
        prior_snapshot_date="2026-01-05",
        execution_date="2026-01-06",
        lane_id="A",
    )

    assert summary["appended_fill_count"] == 0
    assert service.kwargs["seat_ids"] == ("A",)
    assert service.kwargs["aggregate_to_seat_id"] == "A"


@pytest.mark.parametrize(
    ("source_lane", "target_lane", "source_segments"),
    [
        ("A", "R", ("research_accounts", "A")),
        ("R", "A", ("research_accounts", "R")),
        ("R", "A", ("runtime_data", "replay", "runs", "run-1", "accounts", "R")),
    ],
)
def test_rolling_research_account_rejects_research_lane_as_seed(
    tmp_path: Path,
    source_lane: str,
    target_lane: str,
    source_segments: tuple[str, ...],
) -> None:
    from zservices.trading.production_aligned_replay_account_timeline import (
        prepare_rolling_research_account,
    )

    seed_root = tmp_path.joinpath(*source_segments)
    (seed_root / "account_snapshot_history").mkdir(parents=True, exist_ok=True)
    (seed_root / "account_epoch.json").write_text(
        json.dumps(
            {
                "epoch_id": f"research_{source_lane.lower()}_seed",
                "source": "production_aligned_replay.rolling_research_initial_seed_v2",
                "lane_id": source_lane,
                "research_only": True,
            }
        ),
        encoding="utf-8",
    )
    (seed_root / "account_snapshot_history" / "2026-01-05_account_snapshot.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-01-05",
                "status": "ok",
                "cash": 200000.0,
                "current_portfolio_value": 200000.0,
            }
        ),
        encoding="utf-8",
    )

    try:
        prepare_rolling_research_account(
            seed_account_root=seed_root,
            output_root=tmp_path / "research_accounts" / target_lane,
            first_day="2026-01-05",
            lane_id=target_lane,
        )
        raise AssertionError("research lane must never seed another lane")
    except ValueError as exc:
        assert str(exc) == "rolling_research_account_research_seed_forbidden"


def test_rolling_research_account_rejects_same_seed_and_output_root(
    tmp_path: Path,
) -> None:
    from zservices.trading.production_aligned_replay_account_timeline import (
        prepare_rolling_research_account,
    )

    seed_root = tmp_path / "runtime_data" / "accounting"
    seed_history = seed_root / "account_snapshot_history"
    seed_history.mkdir(parents=True, exist_ok=True)
    (seed_root / "account_epoch.json").write_text(
        json.dumps(
            {
                "epoch_id": "formal_seed_2026",
                "reset_at": "2026-01-05",
                "initial_capital": 200000.0,
            }
        ),
        encoding="utf-8",
    )
    (seed_history / "2026-01-05_account_snapshot.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-01-05",
                "status": "ok",
                "cash": 200000.0,
                "current_portfolio_value": 200000.0,
                "positions": {},
                "evidence": {"source": "ssot(runtime_data/accounting/account_events.jsonl)"},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="rolling_research_account_seed_output_same_root"):
        prepare_rolling_research_account(
            seed_account_root=seed_root,
            output_root=seed_root,
            first_day="2026-01-05",
            lane_id="A",
        )


def test_production_aligned_replay_rebuild_all_treats_empty_account_snapshot_as_missing(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    runtime_dir = tmp_path / "runtime_data"
    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "accounting" / "account_snapshot_history").mkdir(parents=True, exist_ok=True)

    day = "2026-01-05"
    (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    (runtime_dir / "accounting" / "account_snapshot_history" / f"{day}_account_snapshot.json").write_text(
        json.dumps(
            {
                "as_of_date": day,
                "timezone": "Asia/Shanghai",
                "status": "ok",
                "cash": 0.0,
                "current_portfolio_value": 0.0,
                "positions": {},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=[day], error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: {
            "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
            "rl_incumbents": {"status": "ok", "by_trader": {}},
        },
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])

    called: list[dict[str, Any]] = []
    monkeypatch.setattr(svc, "generate_trading_plan_for_date", lambda **kwargs: called.append(dict(kwargs)))
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {"status": "ok", "summary": "ok", "artifacts": {}},
    )
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date=day,
        end_date=day,
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        generated_plan_root_base=str(generated_root),
        write_reports=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "no_complete_plan_days_in_range"
    assert called == []
    assert _require_json_path(report["results"], "backfill")["days_with_missing_account_snapshot"] == 1


def test_production_aligned_replay_reports_missing_selector_snapshots_before_identity_check(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    runtime_dir = tmp_path / "runtime_data"
    snapshot_root = tmp_path / "missing_snapshots"
    generated_root = tmp_path / "generated"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    day = "2026-01-05"
    write_valid_account_snapshots(runtime_dir, [day])

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=[day], error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: {
            "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
            "rl_incumbents": {"status": "ok", "by_trader": {}},
        },
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date=day,
        end_date=day,
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        account_snapshot_root=str(runtime_dir / "accounting"),
        generated_plan_root_base=str(generated_root),
        write_reports=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "rebuild_all_selector_snapshots_missing"
    guard = _require_json_path(report["results"], "rebuild_all_snapshot_guard")
    assert guard["missing_snapshot_day_count"] == 1


def test_production_aligned_replay_marks_incomplete_formal_current_fair25d_as_not_replaceable(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    runtime_dir = tmp_path / "runtime_data"
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_aligned_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    trading_days = ["2026-01-05", "2026-01-06", "2026-01-07"]
    snapshot_root.mkdir(parents=True, exist_ok=True)
    for day in trading_days:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    write_valid_account_snapshots(runtime_dir, trading_days)

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    registry_path = tmp_path / "incumbent_registry.json"
    registry_path.write_text('{"incumbents": {}}', encoding="utf-8")
    monkeypatch.setattr(svc, "RL_INCIDENCE_REGISTRY_PATH", registry_path)
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: {
            "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
            "rl_incumbents": {"status": "ok", "by_trader": {}},
        },
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])
    monkeypatch.setattr(
        svc,
        "try_build_trading_plan_generation_config_from_ssot",
        lambda: svc.TradingPlanGenerationConfig(),
    )

    eval_calls: list[dict[str, Any]] = []

    def _fake_generate(**kwargs):
        eval_calls.append(dict(kwargs))
        return {"status": "ok", "summary": "demo", "artifacts": {"history": "runtime_data/demo.json"}}

    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", _fake_generate)

    def _fake_generate_plan(**kwargs):
        out_dir = Path(str(kwargs["output_dir"]))
        if out_dir.name == "2026-01-05":
            return
        for trader_type in list(kwargs["trader_types"]):
            write_plan_file(out_dir.parent, out_dir.name, str(trader_type))

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-07",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        account_snapshot_root=str(runtime_dir / "accounting"),
        generated_plan_root_base=str(generated_root),
        alignment_mode="formal-current",
        horizons=[25],
        window_sampling="latest_only",
        write_reports=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "incomplete_replay_window"
    completion = _require_json_path(report, "results", "completion_guard")
    assert completion["status"] == "blocked"
    assert completion["expected_days"] == 3
    assert completion["complete_days"] == 2
    assert completion["missing_days"] == ["2026-01-05"]
    assert eval_calls == []


def test_production_aligned_replay_rebuild_all_records_error_samples(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    runtime_dir = tmp_path / "runtime_data"
    snapshot_root = tmp_path / "snapshots"
    generated_root = tmp_path / "generated"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    trading_days = ["2026-01-05", "2026-01-06"]
    for day in trading_days:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
    write_valid_account_snapshots(runtime_dir, trading_days)

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "RUNTIME_DIR", runtime_dir)
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: {
            "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
            "rl_incumbents": {"status": "ok", "by_trader": {}},
        },
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])

    def _fake_generate_plan(**kwargs):
        out_dir = Path(str(kwargs["output_dir"]))
        if out_dir.name == "2026-01-06":
            raise RuntimeError("demo_plan_generation_failed")
        for trader_type in list(kwargs["trader_types"]):
            write_plan_file(out_dir.parent, out_dir.name, str(trader_type))

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {"status": "ok", "summary": "ok", "artifacts": {}},
    )
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-06",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        account_snapshot_root=str(runtime_dir / "accounting"),
        generated_plan_root_base=str(generated_root),
        write_reports=False,
    )

    assert report["status"] == "error"
    assert report["reason"] == "rebuild_all_plan_generation_errors"
    guard = _require_json_path(report["results"], "rebuild_all_error_guard")
    assert guard["status"] == "blocked"
    assert guard["error_count"] == 1
    backfill = _require_json_path(report["results"], "backfill")
    assert backfill["errors"] == 1
    assert backfill["error_type_counts"] == {"RuntimeError": 1}
    assert backfill["error_samples"] == [
        {
            "day": "2026-01-06",
            "error_type": "RuntimeError",
            "error_message": "demo_plan_generation_failed",
        }
    ]


def test_production_aligned_replay_rebuild_all_with_current_incumbents_supports_custom_account_snapshot_root(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot_root = tmp_path / "snapshots"
    custom_account_root = tmp_path / "sandbox" / "accounting" / "account_snapshot_history"
    generated_root = tmp_path / "generated"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    custom_account_root.mkdir(parents=True, exist_ok=True)

    trading_days = ["2026-01-05"]
    for day in trading_days:
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")
        (custom_account_root / f"{day}_account_snapshot.json").write_text(
            json.dumps(
                {
                    "as_of_date": day,
                    "timezone": "Asia/Shanghai",
                    "status": "ok",
                    "cash": 76000.0,
                    "current_portfolio_value": 98000.0,
                    "peak_portfolio_value": 100000.0,
                    "day_start_portfolio_value": 97500.0,
                    "intraday_peak_portfolio_value": 98500.0,
                    "positions": {"000001.SZ": {"shares": 800.0, "cost_price": 10.0}},
                    "seats": {
                        "stable": {"cash": 76000.0, "positions": {"000001.SZ": {"shares": 800.0}}},
                        "trend": {"cash": 4000.0, "positions": {}},
                        "opportunistic": {"cash": 9000.0, "positions": {}},
                        "explorer": {"cash": 9000.0, "positions": {}},
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=list(trading_days), error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        svc,
        "_build_current_incumbents_snapshot",
        lambda trader_types: {
            "stock_selector": {"status": "ok", "model_paths": {"stable": "ok"}},
            "rl_incumbents": {"status": "ok", "by_trader": {}},
        },
    )
    monkeypatch.setattr(svc, "_validate_current_incumbents", lambda snapshot: [])

    captured: list[dict[str, Any]] = []

    def _fake_generate_plan(**kwargs):
        captured.append(dict(kwargs))
        out_dir = Path(str(kwargs["output_dir"]))
        for trader_type in list(kwargs["trader_types"]):
            write_plan_file(out_dir.parent, out_dir.name, str(trader_type))

    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_plan)
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {"status": "ok", "summary": "ok", "artifacts": {}},
    )
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        trader_types=["default", "stable"],
        replay_mode="rebuild_all_with_current_incumbents",
        snapshot_root=str(snapshot_root),
        account_snapshot_root=str(custom_account_root),
        generated_plan_root_base=str(generated_root),
        write_reports=False,
    )

    assert report["status"] == "ok"
    assert captured
    account_config = captured[0]["account_config"]
    assert isinstance(account_config, dict)
    assert account_config["positions_schema_version"] == "account_positions_v1"
    assert float(account_config["available_cash"]) == 76000.0
    assert account_config["positions"]["000001.SZ"]["shares"] == 800.0


def test_generate_report_holds_snapshot_lease_in_iofast(monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import production_aligned_replay_service as svc

    events: list[str] = []

    class _Lease:
        def __enter__(self) -> None:
            events.append("lease_enter")

        def __exit__(self, *_args: object) -> None:
            events.append("lease_exit")

    def _run(_request: svc.ProductionAlignedReplayRequest) -> dict[str, object]:
        events.append("run")
        return {"status": "ok"}

    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    monkeypatch.setattr(svc, "run_production_aligned_replay", _run)
    monkeypatch.setattr(svc, "hold_unified_snapshot_read_lease", lambda **_kwargs: _Lease())

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-06",
        runtime_channel="research_unit",
    )

    assert report["status"] == "ok"
    assert events == ["lease_enter", "run", "lease_exit"]


def test_fair25d_reader_validates_optional_replay_report_content_identity() -> None:
    from zservices.trading import production_aligned_replay_service as replay_svc
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_arbitration_weights as weights,
    )

    artifacts: dict[str, object] = {"last": "runtime_data/demo.json"}
    payload: dict[str, object] = {
        "run_id": "replay-test",
        "runtime_channel": "research_demo",
        "artifacts": artifacts,
    }
    identity_payload = dict(payload)
    identity_payload["artifacts"] = dict(artifacts)
    artifacts["report_content_identity"] = {
        "identity_scope": "production_aligned_replay_report_content_sha256_v1",
        "report_revision": replay_svc.PRODUCTION_ALIGNED_REPLAY_REPORT_REVISION,
        "content_digest": replay_svc._canonical_payload_digest(identity_payload),
        "facts_only": True,
    }

    assert weights._validate_optional_report_content_identity(payload)["status"] == "ok"
    tampered = dict(payload)
    tampered["run_id"] = "tampered"
    assert weights._validate_optional_report_content_identity(tampered)["reason"] == "report_content_identity_digest_mismatch"
    assert weights._validate_optional_report_content_identity({"artifacts": {}})["status"] == "legacy"


def test_replay_window_coverage_reader_accepts_current_and_legacy_history() -> None:
    from zservices.trading import production_aligned_replay_service as replay_svc

    current = replay_svc.resolve_replay_window_coverage_facts(
        {"replay_window_coverage_facts": {"status": "ok"}}
    )
    assert current["status"] == "ok"
    assert current["facts_source"] == "replay_window_coverage_facts"
    legacy = replay_svc.resolve_replay_window_coverage_facts(
        {
            "fairness_window_qualification": {
                "status": "ok",
                "can_be_used_for_replace_decision": True,
            }
        }
    )
    assert legacy["status"] == "unavailable"
    assert legacy["reason"] == "legacy_replay_window_coverage_read_only"
    assert legacy["can_be_used_for_replace_decision"] is False
    assert legacy["can_be_used_for_model_promotion"] is False
    assert legacy["legacy_read_only"] is True
    assert legacy["legacy_status"] == "ok"
    assert legacy["legacy_can_be_used_for_replace_decision"] is True
    assert replay_svc.resolve_replay_window_coverage_facts(
        {"fairness_window_qualification": {"status": "ok"}},
        allow_legacy=False,
    )["status"] == "unavailable"
