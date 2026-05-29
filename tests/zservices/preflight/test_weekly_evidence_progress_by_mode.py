"""
文件路径：tests/zservices/preflight/test_weekly_evidence_progress_by_mode.py
文件名：test_weekly_evidence_progress_by_mode.py
文件职责：验证 weekly_evidence_progress 对 evidence_mode 的分组统计（missing=>real_weekly，backfill 保守优先）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _write(path: Path, obj: dict[str, Any]) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_weekly_evidence_progress_counts_by_mode(tmp_path: Path) -> None:
    from zservices.preflight.weekly_evidence_progress_service import generate_weekly_evidence_progress_report

    # 1) Missing evidence_mode => treated as real_weekly
    _write(
        tmp_path / "2026-03-01_a_trading_plan_offline_eval.json",
        {"window_end": "2026-03-01", "inputs": {}},
    )
    # 2) Explicit backfill
    _write(
        tmp_path / "2026-02-28_b_trading_plan_offline_eval.json",
        {"window_end": "2026-02-28", "inputs": {"evidence_mode": "backfill"}},
    )
    # 3) Same window_end appears in backfill => should be counted as backfill (conservative)
    _write(
        tmp_path / "2026-03-01_c_trading_plan_offline_eval.json",
        {"window_end": "2026-03-01", "inputs": {"evidence_mode": "backfill"}},
    )
    # 4) replay_weekly should be governed-safe (counted as replay_weekly, and included in governed-safe total)
    _write(
        tmp_path / "2026-03-08_d_trading_plan_offline_eval.json",
        {"window_end": "2026-03-08", "inputs": {"evidence_mode": "replay_weekly"}},
    )

    rep = generate_weekly_evidence_progress_report(offline_eval_history_dir=tmp_path, write=False)
    summary_raw = rep.get("summary")
    summ: dict[str, Any] = summary_raw if isinstance(summary_raw, dict) else {}

    assert int(summ.get("unique_window_ends") or 0) == 3
    # 2026-02-28 => backfill only; 2026-03-01 => mixed (has real_weekly via missing evidence_mode + backfill); 2026-03-08 => replay_weekly
    assert int(summ.get("unique_window_ends_backfill") or 0) == 1
    assert int(summ.get("unique_window_ends_real_weekly") or 0) == 2
    assert int(summ.get("unique_window_ends_mixed") or 0) == 1
