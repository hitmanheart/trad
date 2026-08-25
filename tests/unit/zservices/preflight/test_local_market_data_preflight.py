"""
文件路径：tests/unit/zservices/preflight/test_local_market_data_preflight.py
文件名：test_local_market_data_preflight.py
主要功能/职责：验证本地行情 SSOT 的 preflight（快照 as_of_date 对齐 + 覆盖校验）为 deterministic + fail-fast。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


def _require_json_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    return {str(key): item for key, item in value.items()}


def _require_int(value: object) -> int:
    assert isinstance(value, int)
    return value


def _write_json(path: Path, obj: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_trading_calendar(data_dir: Path, dates: list[str]) -> None:
    (data_dir / "trading_calendar.csv").write_text(
        "cal_date,is_open\n" + "".join(f"{day},1\n" for day in dates),
        encoding="utf-8",
    )


def _write_stock_daily(raw: Path, symbol: str, dates: list[str]) -> None:
    sym_dir = raw / "stock" / "stock_daily" / "symbol"
    sym_dir.mkdir(parents=True, exist_ok=True)
    (sym_dir / f"{symbol}_stock_daily.csv").write_text(
        "trade_date,symbol,open,high,low,close,volume\n"
        + "".join(f"{day},{symbol},10,10,10,10,1\n" for day in dates),
        encoding="utf-8",
    )


def _write_index_daily(raw: Path, dates: list[str]) -> None:
    idx_dir = raw / "index" / "daily"
    idx_dir.mkdir(parents=True, exist_ok=True)
    (idx_dir / "000300.SH_daily.csv").write_text(
        "symbol,date,close,open,high,low,volume,amount\n"
        + "".join(f"000300.SH,{day} 00:00:00,1,1,1,1,1,1\n" for day in dates),
        encoding="utf-8",
    )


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


def test_ensure_local_stock_daily_covers_as_of_date_success(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.local_data_coverage_service import (
        ensure_local_stock_daily_covers_as_of_date,
    )

    pm = PathManager()
    raw = pm.get_data_dir("raw")
    _write_stock_daily(raw, "000001.SZ", ["2026-01-22", "2026-01-23"])

    diag = ensure_local_stock_daily_covers_as_of_date(
        symbols=["000001.SZ"],
        as_of_date="2026-01-23",
    )
    assert diag["status"] == "success"


def test_ensure_local_stock_daily_covers_as_of_date_behind(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.local_data_coverage_service import (
        LocalMarketDataCoverageError,
        ensure_local_stock_daily_covers_as_of_date,
    )

    pm = PathManager()
    raw = pm.get_data_dir("raw")
    _write_stock_daily(raw, "000001.SZ", ["2026-01-22"])

    with pytest.raises(LocalMarketDataCoverageError) as exc:
        ensure_local_stock_daily_covers_as_of_date(
            symbols=["000001.SZ"],
            as_of_date="2026-01-23",
        )

    assert "local_market_data_missing_or_behind" in str(exc.value)
    assert exc.value.diag["status"] == "error"


def test_ensure_local_stock_daily_covers_as_of_date_fails_on_empty_symbols(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))

    from zservices.preflight.local_data_coverage_service import (
        LocalMarketDataCoverageError,
        ensure_local_stock_daily_covers_as_of_date,
    )

    with pytest.raises(LocalMarketDataCoverageError) as exc:
        ensure_local_stock_daily_covers_as_of_date(
            symbols=[],
            as_of_date="2026-01-23",
        )

    assert "local_market_data_empty_symbols" in str(exc.value)
    assert exc.value.diag["status"] == "error"
    assert exc.value.diag["reason"] == "empty_symbols"


def test_ensure_local_stock_daily_covers_trading_day_window_success(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.local_data_coverage_service import (
        ensure_local_stock_daily_covers_trading_day_window,
    )

    pm = PathManager()
    data_dir = pm.get_data_dir()
    _write_trading_calendar(data_dir, ["2026-01-21", "2026-01-22", "2026-01-23"])

    raw = pm.get_data_dir("raw")
    _write_stock_daily(raw, "000001.SZ", ["2026-01-21", "2026-01-22", "2026-01-23"])

    diag = ensure_local_stock_daily_covers_trading_day_window(
        symbols=["000001.SZ"],
        window_end="2026-01-23",
        horizon_trading_days=3,
    )
    assert diag["status"] == "success"
    assert diag["need_start_yyyymmdd"] == "20260121"


def test_ensure_local_stock_daily_covers_trading_day_window_fails_on_empty_symbols(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.local_data_coverage_service import (
        LocalMarketDataCoverageError,
        ensure_local_stock_daily_covers_trading_day_window,
    )

    pm = PathManager()
    data_dir = pm.get_data_dir()
    _write_trading_calendar(data_dir, ["2026-01-21", "2026-01-22", "2026-01-23"])

    with pytest.raises(LocalMarketDataCoverageError) as exc:
        ensure_local_stock_daily_covers_trading_day_window(
            symbols=[],
            window_end="2026-01-23",
            horizon_trading_days=3,
        )

    assert "local_market_data_empty_symbols" in str(exc.value)
    assert exc.value.diag["status"] == "error"
    assert exc.value.diag["reason"] == "empty_symbols"


def test_ensure_local_stock_daily_covers_trading_day_window_insufficient_history(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.local_data_coverage_service import (
        LocalMarketDataCoverageError,
        ensure_local_stock_daily_covers_trading_day_window,
    )

    pm = PathManager()
    data_dir = pm.get_data_dir()
    _write_trading_calendar(data_dir, ["2026-01-21", "2026-01-22", "2026-01-23"])

    raw = pm.get_data_dir("raw")
    _write_stock_daily(raw, "000001.SZ", ["2026-01-22", "2026-01-23"])

    with pytest.raises(LocalMarketDataCoverageError) as exc:
        ensure_local_stock_daily_covers_trading_day_window(
            symbols=["000001.SZ"],
            window_end="2026-01-23",
            horizon_trading_days=3,
        )

    assert "local_market_data_insufficient_history_over_threshold" in str(exc.value)
    assert exc.value.diag["status"] == "error"
    error_diag = _require_json_dict(exc.value.diag)
    assert _require_int(error_diag["insufficient_history"]) == 1


def test_trading_day_window_fails_when_calendar_missing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """If trading_calendar.csv is missing, preflight must fail instead of deriving days from index_daily."""
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.local_data_coverage_service import (
        ensure_local_stock_daily_covers_trading_day_window,
    )

    pm = PathManager()
    raw = pm.get_data_dir("raw")

    # No trading_calendar.csv on purpose. index_daily must not replace the calendar SSOT.
    _write_index_daily(raw, ["2026-01-21", "2026-01-22", "2026-01-23"])
    _write_stock_daily(raw, "000001.SZ", ["2026-01-21", "2026-01-22", "2026-01-23"])

    with pytest.raises(RuntimeError, match="local_trading_calendar_unavailable"):
        ensure_local_stock_daily_covers_trading_day_window(
            symbols=["000001.SZ"],
            window_end="2026-01-23",
            horizon_trading_days=3,
        )


def test_trading_day_window_calendar_lookback_can_extend_start(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """calendar_lookback_days should require coverage from an earlier open day when available."""
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.local_data_coverage_service import (
        LocalMarketDataCoverageError,
        ensure_local_stock_daily_covers_trading_day_window,
    )

    pm = PathManager()
    data_dir = pm.get_data_dir()
    # Provide older open days so calendar lookback can extend the start.
    _write_trading_calendar(
        data_dir,
        ["2025-12-25", "2025-12-26", "2026-01-21", "2026-01-22", "2026-01-23"],
    )

    raw = pm.get_data_dir("raw")
    # Stock data only covers the last 3 open days.
    _write_stock_daily(raw, "000001.SZ", ["2026-01-21", "2026-01-22", "2026-01-23"])

    # horizon=3 would normally start at 2026-01-21, but calendar lookback extends start to 2025-12-25.
    with pytest.raises(LocalMarketDataCoverageError) as exc:
        ensure_local_stock_daily_covers_trading_day_window(
            symbols=["000001.SZ"],
            window_end="2026-01-23",
            horizon_trading_days=3,
            calendar_lookback_days=40,
        )

    diag = _require_json_dict(exc.value.diag)
    assert diag["status"] == "error"
    assert diag["need_start_yyyymmdd"] == "20251225"
    assert _require_int(diag["insufficient_history"]) == 1


def test_trading_day_window_allows_excluding_a_few_insufficient_history_symbols(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Up to N insufficient-history symbols should be excluded (degraded) instead of fail-fast."""
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.local_data_coverage_service import (
        ensure_local_stock_daily_covers_trading_day_window,
    )

    pm = PathManager()
    data_dir = pm.get_data_dir()
    _write_trading_calendar(data_dir, ["2026-01-21", "2026-01-22", "2026-01-23"])

    raw = pm.get_data_dir("raw")

    # 000001.SZ has full coverage; 000002.SZ is insufficient (missing 2026-01-21).
    _write_stock_daily(raw, "000001.SZ", ["2026-01-21", "2026-01-22", "2026-01-23"])
    _write_stock_daily(raw, "000002.SZ", ["2026-01-22", "2026-01-23"])

    diag = ensure_local_stock_daily_covers_trading_day_window(
        symbols=["000001.SZ", "000002.SZ"],
        window_end="2026-01-23",
        horizon_trading_days=3,
        max_insufficient_history_symbols=2,
        use_cache=False,
        write_report=False,
    )
    assert diag["status"] == "success"
    assert diag.get("degraded") is True
    assert int(diag.get("excluded_symbols_count") or 0) == 1
    assert "000002.SZ" in (diag.get("excluded_symbols") or [])


def test_trading_day_window_fails_fast_when_too_many_insufficient_history_symbols(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """When insufficient_history exceeds threshold, preflight must fail-fast with a precise reason."""
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.local_data_coverage_service import (
        LocalMarketDataCoverageError,
        ensure_local_stock_daily_covers_trading_day_window,
    )

    pm = PathManager()
    data_dir = pm.get_data_dir()
    _write_trading_calendar(data_dir, ["2026-01-21", "2026-01-22", "2026-01-23"])

    raw = pm.get_data_dir("raw")
    for sym in ["000001.SZ", "000002.SZ", "000003.SZ"]:
        _write_stock_daily(raw, sym, ["2026-01-22", "2026-01-23"])

    with pytest.raises(LocalMarketDataCoverageError) as exc:
        ensure_local_stock_daily_covers_trading_day_window(
            symbols=["000001.SZ", "000002.SZ", "000003.SZ"],
            window_end="2026-01-23",
            horizon_trading_days=3,
            max_insufficient_history_symbols=2,
            use_cache=False,
            write_report=False,
        )
    assert "local_market_data_insufficient_history_over_threshold" in str(exc.value)
    error_diag = _require_json_dict(exc.value.diag)
    assert _require_int(error_diag.get("insufficient_history") or 0) == 3


def test_trading_day_window_allows_excluding_a_few_behind_symbols(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Up to N behind symbols (max_date < need_end) should be excluded (degraded) instead of fail-fast."""
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.local_data_coverage_service import (
        ensure_local_stock_daily_covers_trading_day_window,
    )

    pm = PathManager()
    data_dir = pm.get_data_dir()
    _write_trading_calendar(data_dir, ["2026-01-21", "2026-01-22", "2026-01-23"])

    raw = pm.get_data_dir("raw")

    # 000001.SZ covers need_end; 000002.SZ is behind (missing 2026-01-23).
    _write_stock_daily(raw, "000001.SZ", ["2026-01-21", "2026-01-22", "2026-01-23"])
    _write_stock_daily(raw, "000002.SZ", ["2026-01-21", "2026-01-22"])

    diag = ensure_local_stock_daily_covers_trading_day_window(
        symbols=["000001.SZ", "000002.SZ"],
        window_end="2026-01-23",
        horizon_trading_days=3,
        max_insufficient_history_symbols=2,
        max_behind_symbols=2,
        use_cache=False,
        write_report=False,
    )
    assert diag["status"] == "success"
    assert diag.get("degraded") is True
    assert int(diag.get("excluded_symbols_behind_count") or 0) == 1
    assert "000002.SZ" in (diag.get("excluded_symbols_behind") or [])
    assert int(diag.get("excluded_symbols_insufficient_history_count") or 0) == 0


def test_trading_day_window_fails_fast_when_too_many_behind_symbols(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """When behind exceeds threshold, preflight must fail-fast with a precise reason."""
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight.local_data_coverage_service import (
        LocalMarketDataCoverageError,
        ensure_local_stock_daily_covers_trading_day_window,
    )

    pm = PathManager()
    data_dir = pm.get_data_dir()
    _write_trading_calendar(data_dir, ["2026-01-21", "2026-01-22", "2026-01-23"])

    raw = pm.get_data_dir("raw")
    for sym in ["000001.SZ", "000002.SZ", "000003.SZ"]:
        _write_stock_daily(raw, sym, ["2026-01-21", "2026-01-22"])

    with pytest.raises(LocalMarketDataCoverageError) as exc:
        ensure_local_stock_daily_covers_trading_day_window(
            symbols=["000001.SZ", "000002.SZ", "000003.SZ"],
            window_end="2026-01-23",
            horizon_trading_days=3,
            max_behind_symbols=2,
            use_cache=False,
            write_report=False,
        )
    assert "local_market_data_behind_over_threshold" in str(exc.value)
    assert int(exc.value.diag.get("behind_count") or 0) == 3


def test_trading_day_window_does_not_reuse_error_last_as_success(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight import local_data_coverage_service as svc

    report_last = tmp_path / "runtime_data" / "local_market_data_preflight_last.json"
    monkeypatch.setattr(svc, "OUT_MARKET_PREFLIGHT_LAST", report_last)
    monkeypatch.setattr(
        svc,
        "OUT_MARKET_PREFLIGHT_HIST_DIR",
        tmp_path / "runtime_data" / "local_market_data_preflight_history",
    )

    pm = PathManager()
    data_dir = pm.get_data_dir()
    dates = ["2026-01-21", "2026-01-22", "2026-01-23"]
    _write_trading_calendar(data_dir, dates)
    _write_stock_daily(pm.get_data_dir("raw"), "000001.SZ", dates)

    baseline = svc.ensure_local_stock_daily_covers_trading_day_window(
        symbols=["000001.SZ"],
        window_end="2026-01-23",
        horizon_trading_days=3,
        use_cache=False,
        write_report=False,
    )
    cached_error = dict(baseline)
    cached_error["status"] = "error"
    cached_error["error"] = "historical_failure"
    _write_json(report_last, cached_error)

    refreshed = svc.ensure_local_stock_daily_covers_trading_day_window(
        symbols=["000001.SZ"],
        window_end="2026-01-23",
        horizon_trading_days=3,
        use_cache=True,
        write_report=False,
    )

    assert refreshed["status"] == "success"
    assert refreshed.get("cache_hit") is not True


def test_trading_day_window_reuses_matching_success_last(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zservices.preflight import local_data_coverage_service as svc

    report_last = tmp_path / "runtime_data" / "local_market_data_preflight_last.json"
    monkeypatch.setattr(svc, "OUT_MARKET_PREFLIGHT_LAST", report_last)

    pm = PathManager()
    data_dir = pm.get_data_dir()
    dates = ["2026-01-21", "2026-01-22", "2026-01-23"]
    _write_trading_calendar(data_dir, dates)
    _write_stock_daily(pm.get_data_dir("raw"), "000001.SZ", dates)

    baseline = svc.ensure_local_stock_daily_covers_trading_day_window(
        symbols=["000001.SZ"],
        window_end="2026-01-23",
        horizon_trading_days=3,
        use_cache=False,
        write_report=False,
    )
    _write_json(report_last, dict(baseline))

    cached = svc.ensure_local_stock_daily_covers_trading_day_window(
        symbols=["000001.SZ"],
        window_end="2026-01-23",
        horizon_trading_days=3,
        use_cache=True,
        write_report=False,
    )

    assert cached["status"] == "success"
    assert cached["cache_hit"] is True
