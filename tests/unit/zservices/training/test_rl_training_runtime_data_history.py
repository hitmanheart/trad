"""
文件路径：tests/unit/zservices/training/test_rl_training_runtime_data_history.py
文件名：test_rl_training_runtime_data_history.py
文件职责：验证 RL 训练历史追加的跨进程互斥和原子写入契约。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.training import rl_training_runtime_data as data


class _FakeLock:
    def __init__(self) -> None:
        self.released = False

    def release(self) -> None:
        self.released = True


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
