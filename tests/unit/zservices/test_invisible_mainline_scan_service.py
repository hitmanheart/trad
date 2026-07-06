"""
文件路径: tests/unit/zservices/test_invisible_mainline_scan_service.py
文件名: test_invisible_mainline_scan_service.py
主要功能/职责: 为隐形主线扫描（facts-only）提供单元测试，确保能识别非允许路径的可疑调用点。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import get_type_hints

from zservices.preflight import invisible_mainline_scan_service
from zservices.preflight.invisible_mainline_scan_service import (
    TARGET_FUNC,
    TARGET_MODULE,
    generate_invisible_mainline_scan_report,
)


def test_invisible_mainline_scan_report_uses_typed_payload_boundary() -> None:
    hints = get_type_hints(generate_invisible_mainline_scan_report)
    assert hints["return"] is invisible_mainline_scan_service.InvisibleMainlineScanPayload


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
    findings = report.get("suspicious_findings") or []
    assert any("foo/sneaky.py" in str(item.get("path") or "") for item in findings)
    assert any(str(item.get("classification") or "") == "needs_owner_review" for item in findings)
    sample = report.get("suspicious_findings_sample") or []
    assert any("foo/sneaky.py" in str(item.get("path") or "") for item in sample)


def test_invisible_mainline_scan_classifies_known_governance_lanes(tmp_path: Path) -> None:
    # Arrange: representative current-repo lanes that legitimately need different review paths.
    paths = [
        tmp_path / "tools" / "checks" / "check_position_sizing_auto_once.py",
        tmp_path / "zservices" / "trading" / "production_aligned_replay_service.py",
        tmp_path / "zservices" / "trading" / "team_gate_long_window_compare_service.py",
        tmp_path / "zservices" / "trading" / "trading_plan_backfill_service.py",
        tmp_path / "zservices" / "trading" / "trading_plan_generation_service_modules" / "some_internal.py",
        tmp_path / "tools" / "run_rl_training_from_schedule.py",
        tmp_path / "zui" / "pages" / "trading_plan_page.py",
    ]
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"from {TARGET_MODULE} import {TARGET_FUNC}\n"
            f"def y():\n"
            f"    {TARGET_FUNC}()\n",
            encoding="utf-8",
        )

    # Act
    report = generate_invisible_mainline_scan_report(repo_root=tmp_path, write=False)

    # Assert
    summary = report.get("summary") or {}
    assert isinstance(summary, Mapping)
    by_class = summary.get("suspicious_by_classification") or {}
    assert isinstance(by_class, Mapping)
    assert by_class["diagnostic_check_tool"] == 2
    assert by_class["production_aligned_replay"] == 2
    assert by_class["long_window_compare_sandbox"] == 2
    assert by_class["formal_gap_fill_missing_only"] == 2
    assert by_class["canonical_internal_runtime_bind"] == 2
    assert by_class["formal_latest_plan_input_consistency_refresh_contract_governed"] == 2
    assert by_class["ui_availability_probe_review_required"] == 2
