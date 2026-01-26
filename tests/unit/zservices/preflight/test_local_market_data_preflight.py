"""
文件路径：tests/unit/zservices/preflight/test_local_market_data_preflight.py
文件名：test_local_market_data_preflight.py
主要功能/职责：验证本地行情 SSOT 的 preflight（快照 as_of_date 对齐 + 覆盖校验）为 deterministic + fail-fast。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


def _write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_resolve_effective_as_of_date_from_snapshot_paths_success(tmp_path: Path) -> None:
    from zservices.preflight.local_data_coverage_service import (
        resolve_effective_as_of_date_from_snapshot_paths,
    )

    p1 = tmp_path / "stable.json"
    p2 = tmp_path / "trend.json"
    _write_json(p1, {"as_of_date": "2026-01-23", "stock_selection_by_trader": {"stable": {"selected_symbols": ["000001.SZ"]}}})
    _write_json(p2, {"as_of_date": "2026-01-23", "stock_selection_by_trader": {"trend": {"selected_symbols": ["000002.SZ"]}}})

    eff, diag = resolve_effective_as_of_date_from_snapshot_paths(
        snapshot_paths={"stable": str(p1), "trend": str(p2)}
    )
    assert eff == "2026-01-23"
    assert diag["status"] == "success"


def test_resolve_effective_as_of_date_from_snapshot_paths_mismatch(tmp_path: Path) -> None:
    from zservices.preflight.local_data_coverage_service import (
        resolve_effective_as_of_date_from_snapshot_paths,
    )

    p1 = tmp_path / "a.json"
    p2 = tmp_path / "b.json"
    _write_json(p1, {"as_of_date": "2026-01-22", "stock_selection_by_trader": {"a": {"selected_symbols": ["000001.SZ"]}}})
    _write_json(p2, {"as_of_date": "2026-01-23", "stock_selection_by_trader": {"b": {"selected_symbols": ["000002.SZ"]}}})

    eff, diag = resolve_effective_as_of_date_from_snapshot_paths(
        snapshot_paths={"a": str(p1), "b": str(p2)}
    )
    assert eff is None
    assert diag["status"] == "error"
    assert diag["reason"] == "snapshot_as_of_date_mismatch"


def test_ensure_local_stock_daily_covers_as_of_date_success(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.local_data_coverage_service import (
        ensure_local_stock_daily_covers_as_of_date,
    )

    pm = PathManager()
    raw = pm.get_data_dir("raw")
    sym_dir = raw / "stock" / "stock_daily" / "symbol"
    sym_dir.mkdir(parents=True, exist_ok=True)
    (sym_dir / "000001.SZ_stock_daily.csv").write_text(
        "trade_date,symbol,open,high,low,close,volume\n"
        "2026-01-22,000001.SZ,10,10,10,10,1\n"
        "2026-01-23,000001.SZ,10,10,10,10,1\n",
        encoding="utf-8",
    )

    diag = ensure_local_stock_daily_covers_as_of_date(
        symbols=["000001.SZ"],
        as_of_date="2026-01-23",
    )
    assert diag["status"] == "success"


def test_ensure_local_stock_daily_covers_as_of_date_behind(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.local_data_coverage_service import (
        LocalMarketDataCoverageError,
        ensure_local_stock_daily_covers_as_of_date,
    )

    pm = PathManager()
    raw = pm.get_data_dir("raw")
    sym_dir = raw / "stock" / "stock_daily" / "symbol"
    sym_dir.mkdir(parents=True, exist_ok=True)
    (sym_dir / "000001.SZ_stock_daily.csv").write_text(
        "trade_date,symbol,open,high,low,close,volume\n"
        "2026-01-22,000001.SZ,10,10,10,10,1\n",
        encoding="utf-8",
    )

    with pytest.raises(LocalMarketDataCoverageError) as exc:
        ensure_local_stock_daily_covers_as_of_date(
            symbols=["000001.SZ"],
            as_of_date="2026-01-23",
        )

    assert "local_market_data_missing_or_behind" in str(exc.value)
    assert exc.value.diag["status"] == "error"
