"""
文件路径：tests/unit/zservices/jobs/test_scheduler_candidate_generation_governance.py
文件名：test_scheduler_candidate_generation_governance.py
文件职责：验证 CandidateGeneration scheduler 治理任务的默认 dry-run 与失败回退契约。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from zservices.jobs.data_update_scheduler.scheduler_config import DataUpdateSchedulerConfig
from zservices.jobs.data_update_scheduler.scheduler_training_mixin import (
    DataUpdateSchedulerTrainingMixin,
)
from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType


def _require_json_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


class _Host(DataUpdateSchedulerTrainingMixin):

    def __init__(self) -> None:
        self.config = DataUpdateSchedulerConfig(history_dir="runtime_data/history")


@dataclass(frozen=True)
class _Decision:
    action: str = "DRY_RUN_HOLD"
    reason: str = "dry_run_no_write"
    current_version_id: str = "current_v1"
    challenger_version_id: str = "challenger_v1"

    def to_dict(self) -> dict[str, object]:
        return {
            "action": self.action,
            "reason": self.reason,
            "current_version_id": self.current_version_id,
            "challenger_version_id": self.challenger_version_id,
        }


class _Registry:
    def __init__(self) -> None:
        self.bootstrap_env_tags: list[str] = []

    def ensure_bootstrap_defaults(self, *, env_tag: str) -> None:
        self.bootstrap_env_tags.append(env_tag)


def _task() -> DataUpdateTask:
    return DataUpdateTask(
        task_id="candidate-governance",
        task_type=DataUpdateTaskType.CANDIDATE_GENERATION_GOVERNANCE,
    )


def test_candidate_governance_defaults_to_dry_run_and_keeps_snapshot_failure_nonblocking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.jobs.data_update_scheduler.scheduler_training_mixin_modules.scheduler_training_mixin_candidate_generation_governance as scheduler_module
    import zservices.trading.candidate_generation_config.index_service as registry_service
    import zservices.trading.candidate_generation_governance_service as governance_service

    registry = _Registry()
    captured: dict[str, object] = {}

    def _evaluate(**kwargs: object) -> _Decision:
        captured.update(kwargs)
        return _Decision()

    def _raise_snapshot_error(*_args: object, **_kwargs: object) -> None:
        raise OSError("snapshot-write-disabled-for-test")

    monkeypatch.setattr(
        registry_service,
        "get_candidate_generation_config_registry",
        lambda *, bootstrap: registry,
    )
    monkeypatch.setattr(
        governance_service,
        "evaluate_and_maybe_promote_candidate_generation",
        _evaluate,
    )
    monkeypatch.setattr(scheduler_module, "write_json", _raise_snapshot_error)

    task = _task()
    ok = _Host()._execute_candidate_generation_governance(task, "trace-default")

    assert ok is True
    assert registry.bootstrap_env_tags == ["global"]
    assert captured["dry_run"] is True
    assert captured["horizon_days"] == 5
    assert captured["lookback_calendar_days"] == 45
    assert captured["min_samples"] == 15
    assert captured["eval_top_k"] == 50
    metadata = _require_json_dict(task.metadata["candidate_generation_governance"])
    assert metadata["dry_run"] is True
    assert metadata["snapshot_written"] is False
    assert "snapshot-write-disabled-for-test" in str(metadata["snapshot_write_error"])


def test_candidate_governance_writes_only_canonical_runtime_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.candidate_generation_config.index_service as registry_service
    import zservices.trading.candidate_generation_governance_service as governance_service

    registry = _Registry()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        registry_service,
        "get_candidate_generation_config_registry",
        lambda *, bootstrap: registry,
    )
    monkeypatch.setattr(
        governance_service,
        "evaluate_and_maybe_promote_candidate_generation",
        lambda **_kwargs: _Decision(),
    )

    task = _task()
    task.metadata["as_of_date"] = "2026-08-18"
    ok = _Host()._execute_candidate_generation_governance(task, "trace-canonical-root")

    assert ok is True
    assert (tmp_path / "runtime_data" / "candidate_generation_governance_last.json").is_file()
    assert (
        tmp_path
        / "runtime_data"
        / "candidate_generation_governance_history"
        / "2026-08-18_candidate_generation_governance.json"
    ).is_file()
    assert not (tmp_path / "cache" / "runtime_data").exists()


def test_candidate_governance_registry_failure_returns_false(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.candidate_generation_config.index_service as registry_service

    def _raise_registry_error(*, bootstrap: bool) -> object:
        del bootstrap
        raise RuntimeError("registry-unavailable")

    monkeypatch.setattr(
        registry_service,
        "get_candidate_generation_config_registry",
        _raise_registry_error,
    )

    task = _task()
    ok = _Host()._execute_candidate_generation_governance(task, "trace-registry-error")

    assert ok is False
    assert task.error_message == "registry-unavailable"


def test_candidate_governance_evaluate_failure_returns_false(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.candidate_generation_config.index_service as registry_service
    import zservices.trading.candidate_generation_governance_service as governance_service

    registry = _Registry()

    def _raise_evaluate_error(**_kwargs: object) -> object:
        raise RuntimeError("evaluate-unavailable")

    monkeypatch.setattr(
        registry_service,
        "get_candidate_generation_config_registry",
        lambda *, bootstrap: registry,
    )
    monkeypatch.setattr(
        governance_service,
        "evaluate_and_maybe_promote_candidate_generation",
        _raise_evaluate_error,
    )

    task = _task()
    ok = _Host()._execute_candidate_generation_governance(task, "trace-evaluate-error")

    assert ok is False
    assert task.error_message == "evaluate-unavailable"
