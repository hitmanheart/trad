"""
文件路径：tests/unit/zservices/preflight/test_distribution_risk_shared_loader.py
文件名：test_distribution_risk_shared_loader.py
文件职责：
- 验证出货风险 shared loader 的 latest/history 回放口径稳定；
- 锁住上一交易日解析只取严格早于 as_of_date 的开市日。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.preflight.distribution_risk_shared_loader import (
    resolve_previous_open_day,
    resolve_runtime_latest_or_history_payload,
)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_resolve_runtime_latest_or_history_payload_prefers_same_day_history(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_json(runtime_root / "distribution_risk_fact_last.json", {"status": "latest"})
    _write_json(
        runtime_root / "distribution_risk_fact_history" / "2026-05-29__demo.json",
        {"status": "history"},
    )

    payload, path = resolve_runtime_latest_or_history_payload(
        input_root=runtime_root,
        stem="distribution_risk_fact",
        as_of_date="2026-05-29",
    )

    assert payload == {"status": "history"}
    assert str(path or "").endswith("distribution_risk_fact_history/2026-05-29__demo.json")


def test_resolve_runtime_latest_or_history_payload_falls_back_to_latest(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    _write_json(runtime_root / "distribution_risk_fact_last.json", {"status": "latest"})

    payload, path = resolve_runtime_latest_or_history_payload(
        input_root=runtime_root,
        stem="distribution_risk_fact",
        as_of_date="2026-05-29",
    )

    assert payload == {"status": "latest"}
    assert str(path or "").endswith("distribution_risk_fact_last.json")


def test_resolve_previous_open_day_uses_strictly_previous_open_day(tmp_path: Path) -> None:
    calendar_path = tmp_path / "trading_calendar.csv"
    calendar_path.write_text(
        "cal_date,is_open\n"
        "20260526,1\n"
        "20260527,0\n"
        "20260528,1\n"
        "20260529,0\n"
        "20260530,1\n",
        encoding="utf-8",
    )

    assert resolve_previous_open_day(calendar_path=calendar_path, as_of_date="2026-05-30") == "2026-05-28"
