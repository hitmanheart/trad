"""
文件路径：tests/unit/zservices/test_weekly_evidence_progress_service.py
文件名：test_weekly_evidence_progress_service.py
主要功能/职责：回归保护：周度证据进度报告应基于 offline_eval_history 的 window_end 去重统计，并可落盘 SSOT。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, get_type_hints

import pytest

from zservices.preflight import weekly_evidence_progress_service


def _write_json(path: Path, obj: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_weekly_evidence_progress_report_uses_typed_payload_boundary() -> None:
    hints = get_type_hints(weekly_evidence_progress_service.generate_weekly_evidence_progress_report)
    assert hints["return"] is weekly_evidence_progress_service.WeeklyEvidenceProgressPayload


def test_generate_weekly_evidence_progress_report_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.preflight.weekly_evidence_progress_service import (
        OFFLINE_EVAL_HIST_DIR,
        OUT_LAST,
        generate_weekly_evidence_progress_report,
    )

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    hist_dir = tmp_path / OFFLINE_EVAL_HIST_DIR
    # Duplicate window_end should be deduped.
    _write_json(hist_dir / "a.json", {"window_end": "2026-01-03"})
    _write_json(hist_dir / "b.json", {"window_end": "2026-01-03"})
    _write_json(hist_dir / "c.json", {"window_end": "2026-01-10"})

    out = generate_weekly_evidence_progress_report(
        min_weeks_target=4,
        offline_eval_history_dir=hist_dir,
        write=True,
    )
    assert out["facts_only"] is True
    assert out["summary"]["unique_window_ends"] == 2
    assert out["summary"]["weeks_remaining"] == 2
    assert "observability" in out
    assert isinstance(out["observability"], dict)
    assert (tmp_path / OUT_LAST).exists()
