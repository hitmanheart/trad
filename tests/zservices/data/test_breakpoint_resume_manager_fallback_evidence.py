"""
文件路径: tests/zservices/data/test_breakpoint_resume_manager_fallback_evidence.py
文件名: test_breakpoint_resume_manager_fallback_evidence.py
主要功能/职责: 验证 BreakpointResumeManager 在 Mongo 不可用时的降级返回值不变，并 best-effort 写入 legacy fallback 证据。
"""

from __future__ import annotations

import json

import zservices.data.breakpoint_resume_manager as brm


def test_get_running_tasks_no_collection_records_evidence(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    brm._FALLBACK_COUNTERS.clear()

    mgr = brm.BreakpointResumeManager(mongo_uri="mongodb://invalid")
    monkeypatch.setattr(mgr, "_get_collection", lambda: None)

    got = mgr.get_running_tasks()
    assert got == []

    evidence_path = tmp_path / "runtime_data" / "legacy_fallback_counters.json"
    raw = json.loads(evidence_path.read_text(encoding="utf-8"))

    module_key = "zservices.data.breakpoint_resume_manager"
    assert raw["schema_version"] == 1
    assert module_key in raw["modules"]
    assert raw["modules"][module_key]["get_running_tasks_no_collection"] == 1
