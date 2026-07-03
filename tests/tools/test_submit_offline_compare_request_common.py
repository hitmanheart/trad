"""
文件路径：tests/tools/test_submit_offline_compare_request_common.py
文件名：test_submit_offline_compare_request_common.py
文件职责：保护 offline_compare request 提交公共入口只做 request 转发，不改变 payload 语义。
"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, cast

from tools.submit_offline_compare_request_common import submit_offline_compare_request


class _CapturedPaths(Protocol):
    base_dir: Path


def test_submit_offline_compare_request_forwards_payload_and_base_dir(monkeypatch) -> None:
    captured: dict[str, object] = {}

    def _fake_submit_task_request(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {"ok": True}

    monkeypatch.setattr("tools.submit_offline_compare_request_common.submit_task_request", _fake_submit_task_request)

    out = submit_offline_compare_request(
        request_type="phase0_offline_compare",
        payload={"window_end": "2026-06-18"},
        source="cli:test",
        base_dir="runtime_data/task_requests",
    )

    assert out == {"ok": True}
    assert captured["request_type"] == "phase0_offline_compare"
    assert captured["payload"] == {"window_end": "2026-06-18"}
    assert captured["source"] == "cli:test"
    paths = cast(_CapturedPaths, captured["paths"])
    assert paths.base_dir == Path("runtime_data/task_requests")
