"""
文件路径：tests/unit/share/test_structure_intent_runtime_resolver.py
文件名：test_structure_intent_runtime_resolver.py
文件职责：验证 structure_intent live latest resolver 只读 fullscope，并阻断 legacy/latest 与 preview fallback。
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from share.utils.structure_intent_runtime_resolver import (
    load_structure_intent_live_latest,
    resolve_structure_intent_input_root_from_report_path,
    select_latest_structure_intent_report_per_snapshot_date,
)


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_text(value: object) -> str:
    assert isinstance(value, str)
    return value


def test_select_latest_structure_intent_report_per_snapshot_date_keeps_cross_date_history(
    tmp_path: Path,
) -> None:
    old_retry = tmp_path / "2026-07-24_structure_intent_old.json"
    latest_retry = tmp_path / "2026-07-24_structure_intent_latest.json"
    prior_day = tmp_path / "2026-07-23_structure_intent.json"
    undated = tmp_path / "manual_fixture.json"
    for path in (old_retry, latest_retry, prior_day, undated):
        path.write_text("{}", encoding="utf-8")
    old_retry_mtime = latest_retry.stat().st_mtime - 10.0
    os.utime(old_retry, (old_retry_mtime, old_retry_mtime))

    selected = select_latest_structure_intent_report_per_snapshot_date(
        [old_retry, latest_retry, prior_day, undated]
    )

    assert old_retry not in selected
    assert set(selected) == {latest_retry, prior_day, undated}


def test_load_structure_intent_live_latest_reads_fullscope_symbol_map(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    _write_json(
        input_root / "tmp" / "structure_intent_fullscope" / "structure_intent_report_last.json",
        {
            "status": "ready",
            "research_only": True,
            "formal_use_allowed": False,
            "results": {
                "score_acceptance_read": {
                    "score_rows": {
                        "pullback_quality": {"path_stat_confidence": 0.88},
                    }
                },
                "windows": [
                    {
                        "trade_date": "2026-06-16",
                        "symbol_readout_map": {
                            "000001.SZ": {
                                "trade_date": "2026-06-16",
                                "structure_scores": {"pullback_quality": 0.71},
                            }
                        },
                    }
                ],
            },
        },
    )

    out = load_structure_intent_live_latest(input_root=input_root)

    assert out["status"] == "ready"
    assert out["source_mode"] == "structure_intent_fullscope"
    assert _require_text(out["source_path"]).endswith(
        "runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json"
    )
    assert out["trade_date"] == "2026-06-16"
    symbol_readout_map = _require_object(out["symbol_readout_map"])
    symbol_readout = _require_object(symbol_readout_map["000001.SZ"])
    structure_scores = _require_object(symbol_readout["structure_scores"])
    score_rows = _require_object(out["score_rows"])
    pullback_quality = _require_object(score_rows["pullback_quality"])
    assert structure_scores["pullback_quality"] == 0.71
    assert pullback_quality["path_stat_confidence"] == 0.88


def test_load_structure_intent_live_latest_blocks_legacy_latest_fallback(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    _write_json(
        input_root / "tmp" / "structure_intent_report_last.json",
        {
            "status": "ready",
            "results": {
                "windows": [
                    {
                        "trade_date": "2026-06-16",
                        "symbol_readout_map": {
                            "000001.SZ": {"trade_date": "2026-06-16"}
                        },
                    }
                ]
            },
        },
    )

    out = load_structure_intent_live_latest(input_root=input_root)

    assert out["status"] == "missing_fullscope_live_latest"
    assert out["reason"] == "structure_intent_fullscope_missing"


def test_resolve_structure_intent_input_root_from_report_path_finds_runtime_root(tmp_path: Path) -> None:
    report_path = (
        tmp_path
        / "runtime_data"
        / "tmp"
        / "structure_intent_fullscope"
        / "structure_intent_report_last.json"
    )

    out = resolve_structure_intent_input_root_from_report_path(report_path)

    assert out == tmp_path / "runtime_data"
