"""
文件路径：tests/unit/zservices/training/test_rl_training_runtime_data_history.py
文件名：test_rl_training_runtime_data_history.py
文件职责：验证 RL 训练历史追加的跨进程互斥和原子写入契约。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from zservices.training import rl_training_runtime_data as data


class _FakeLock:
    def __init__(self) -> None:
        self.released = False

    def release(self) -> None:
        self.released = True


def test_build_selector_replay_identity_binds_current_selector_and_candidate_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model_paths = {}
    for trader in ("stable", "trend", "opportunistic", "explorer"):
        path = tmp_path / f"{trader}.pkl"
        path.write_bytes(f"model:{trader}".encode())
        model_paths[trader] = str(path)
    manifest_path = tmp_path / "selector_manifest.json"
    manifest_path.write_text("{}\n", encoding="utf-8")
    selector_config = {"lgbm_ranker_enabled": True, "lgbm_ranker_model_paths": model_paths}
    current = {
        "version_id": "selector-v1",
        "config": selector_config,
        "metadata": {"manifest_path": str(manifest_path)},
    }

    class _Registry:
        def get_current(self, env_tag: str) -> dict[str, object]:
            assert env_tag == "global"
            return current

    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda bootstrap=False: _Registry(),
    )
    monkeypatch.setattr(
        "zservices.trading.candidate_generation_config.index_service.load_effective_candidate_generation_config",
        lambda _config, env_tag="global", **_kwargs: ({"config_version_id": "cg-v1", "limit": 10}, "cg-v1"),
    )
    snapshot_path = tmp_path / "candidate.json"
    snapshot_path.write_text(
        json.dumps(
            {
                "stock_selector_version_id": "selector-v1",
                "candidate_generation_version_id": "cg-v1",
                "stock_selection_by_trader": {
                    trader: {"diagnostics": {"model_path": path}}
                    for trader, path in model_paths.items()
                },
            }
        ),
        encoding="utf-8",
    )

    identity = data._build_selector_replay_identity(
        runtime_dir=tmp_path / "runtime_data",
        candidate_snapshot_facts={
            "candidate_snapshot_path": str(snapshot_path),
            "candidate_stock_selector_version_id": "selector-v1",
            "candidate_generation_version_id": "cg-v1",
        },
        required_traders=list(model_paths),
    )
    assert identity["status"] == "ready"
    assert identity["selector_version_id"] == "selector-v1"
    assert identity["candidate_generation_version_id"] == "cg-v1"
    assert identity["model_content_identities_by_trader"]["stable"]["sha256"]


def test_build_selector_replay_identity_blocks_selector_version_drift(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Registry:
        def get_current(self, env_tag: str) -> dict[str, object]:
            return {"version_id": "selector-current", "config": {}}

    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda bootstrap=False: _Registry(),
    )
    identity = data._build_selector_replay_identity(
        runtime_dir=tmp_path / "runtime_data",
        candidate_snapshot_facts={
            "candidate_stock_selector_version_id": "selector-old",
            "candidate_generation_version_id": "cg-v1",
        },
        required_traders=["stable"],
    )
    assert identity["status"] == "blocked"
    assert identity["reason"] == "selector_registry_version_does_not_match_candidate_snapshot"


def test_build_selector_replay_identity_blocks_missing_candidate_generation_version(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Registry:
        def get_current(self, env_tag: str) -> dict[str, object]:
            assert env_tag == "global"
            return {"version_id": "selector-v1", "config": {"enabled": True}}

    monkeypatch.setattr(
        "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
        lambda bootstrap=False: _Registry(),
    )

    def reject_current_candidate_config(*args: object, **kwargs: object) -> None:
        raise AssertionError("missing snapshot version must block before current config lookup")

    monkeypatch.setattr(
        "zservices.trading.candidate_generation_config.index_service.load_effective_candidate_generation_config",
        reject_current_candidate_config,
    )
    identity = data._build_selector_replay_identity(
        runtime_dir=tmp_path / "runtime_data",
        candidate_snapshot_facts={
            "candidate_stock_selector_version_id": "selector-v1",
        },
        required_traders=["stable"],
    )
    assert identity["status"] == "blocked"
    assert identity["reason"] == "candidate_generation_version_missing"


def test_append_history_serializes_read_modify_write_and_preserves_entries(
    tmp_path: Path,
    monkeypatch,
) -> None:
    history_path = tmp_path / "runtime_data" / "training_history.json"
    history_path.parent.mkdir(parents=True)
    history_path.write_text(
        json.dumps(
            [
                {"trainer": "trader_rl_runtime", "run_id": "run-a"},
            ]
        ),
        encoding="utf-8",
    )
    locks: list[_FakeLock] = []

    def _acquire(*, path: str, timeout_seconds: float) -> _FakeLock:
        assert path.endswith("runtime_data/tmp/locks/training_history.json.lock")
        assert timeout_seconds == 30.0
        lock = _FakeLock()
        locks.append(lock)
        return lock

    monkeypatch.setattr(data, "acquire_process_lock", _acquire)

    data._append_history(
        history_path=history_path,
        entry={"trainer": "trader_rl_runtime", "run_id": "run-b"},
    )
    data._append_history(
        history_path=history_path,
        entry={"trainer": "trader_rl_runtime", "run_id": "run-c"},
    )

    payload = json.loads(history_path.read_text(encoding="utf-8"))
    assert [row["run_id"] for row in payload] == ["run-a", "run-b", "run-c"]
    assert len(locks) == 2
    assert all(lock.released for lock in locks)
