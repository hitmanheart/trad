"""
文件路径: tests/unit/zservices/test_invisible_mainline_scan_service.py
文件名: test_invisible_mainline_scan_service.py
主要功能/职责: 为隐形主线扫描（facts-only）提供单元测试，确保能识别非允许路径的可疑调用点。
"""

from __future__ import annotations

from pathlib import Path

from zservices.preflight.invisible_mainline_scan_service import (
    TARGET_FUNC,
    TARGET_MODULE,
    generate_invisible_mainline_scan_report,
)


def test_invisible_mainline_scan_detects_suspicious_calls(tmp_path: Path) -> None:
    # Arrange: minimal fake repo
    (tmp_path / "zservices" / "jobs" / "data_update_scheduler").mkdir(parents=True)
    (tmp_path / "zservices" / "trading").mkdir(parents=True)
    (tmp_path / "foo").mkdir(parents=True)

    allowed = tmp_path / "zservices" / "jobs" / "data_update_scheduler" / "scheduler_trader_plan_export.py"
    allowed.write_text(
        f"from {TARGET_MODULE} import {TARGET_FUNC}\n"
        f"def x():\n"
        f"    {TARGET_FUNC}()\n",
        encoding="utf-8",
    )

    suspicious = tmp_path / "foo" / "sneaky.py"
    suspicious.write_text(
        f"from {TARGET_MODULE} import {TARGET_FUNC}\n"
        f"def y():\n"
        f"    {TARGET_FUNC}()\n",
        encoding="utf-8",
    )

    # Act
    report = generate_invisible_mainline_scan_report(
        repo_root=tmp_path,
        allowed_paths=["zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py"],
        write=False,
    )

    # Assert
    assert report["facts_only"] is True
    assert report["status"] == "suspicious"
    sample = report.get("suspicious_findings_sample") or []
    assert any("foo/sneaky.py" in str(item.get("path") or "") for item in sample)
