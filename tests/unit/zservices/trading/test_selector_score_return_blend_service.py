"""
文件路径：tests/unit/zservices/trading/test_selector_score_return_blend_service.py
文件名：test_selector_score_return_blend_service.py
文件职责：验证 selector score-return 校准的 point-in-time 标签成熟边界。
"""

from __future__ import annotations

import csv
import json
from pathlib import Path


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


def _write_daily(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["trade_date", "close"])
        writer.writeheader()
        for day_index, day in enumerate(
            [
                "20260804",
                "20260805",
                "20260806",
                "20260807",
                "20260810",
                "20260811",
                "20260812",
                "20260813",
                "20260814",
                "20260817",
            ]
        ):
            writer.writerow({"trade_date": day, "close": str(100.0 + day_index)})


def _snapshot(day: str) -> dict[str, object]:
    return {
        "as_of_date": day,
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [0.9]},
            "trend": {"selected_symbols": [], "scores": []},
            "opportunistic": {"selected_symbols": [], "scores": []},
            "explorer": {"selected_symbols": [], "scores": []},
        },
    }


def test_build_calibration_rows_excludes_labels_maturing_after_as_of_date(tmp_path: Path) -> None:
    from zservices.trading.selector_score_return_blend_service import build_calibration_rows

    snapshot_root = tmp_path / "snapshots"
    _write_json(snapshot_root / "2026-08-03_stock_selection_by_trader.json", _snapshot("2026-08-03"))
    _write_json(snapshot_root / "2026-08-07_stock_selection_by_trader.json", _snapshot("2026-08-07"))
    daily_root = tmp_path / "daily"
    _write_daily(daily_root / "000001.SZ_stock_daily.csv")

    rows = build_calibration_rows(
        snapshot_root=snapshot_root,
        stock_daily_symbol_root=daily_root,
        as_of_date="2026-08-14",
        horizon_days=5,
    )

    assert len(rows["stable"]) == 1
