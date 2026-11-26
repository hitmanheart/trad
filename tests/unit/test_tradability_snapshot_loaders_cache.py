"""
文件路径：tests/unit/test_tradability_snapshot_loaders_cache.py
文件名：test_tradability_snapshot_loaders_cache.py
文件职责：
- 验收 Backlog-1（不并行提速）里的两类低风险优化：
  1) 交易日快照 loader 的进程内缓存（避免重复读 CSV）
  2) UnifiedTrainingEvaluator 内 backtest engine 复用（避免热路径反复 new）
"""

from __future__ import annotations

from pathlib import Path
from types import ModuleType
from typing import Protocol, cast

import pytest


class _PandasHandle(Protocol):
    def read_csv(self, *args: object, **kwargs: object) -> object: ...


def _loader_pandas(module: ModuleType) -> _PandasHandle:
    return cast(_PandasHandle, module.__dict__["pd"])


def _write_text(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def test_tradability_snapshot_loaders_cached(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # Isolate SSOT paths to tmp (avoid touching real trad_data).
    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("TESTING", "true")

    from share.utils import tradability_snapshot_loaders as l

    l.clear_tradability_snapshot_loader_caches()

    trade_date = "20260102"
    raw_root = tmp_path / "test_unified" / "raw"

    limit_fp = raw_root / "stock" / "stk_limit" / "daily" / f"{trade_date}_stk_limit.csv"
    _write_text(limit_fp, f"symbol,date,up_limit,down_limit\n000001.SZ,{trade_date},11.0,9.0\n")

    suspend_fp = raw_root / "stock" / "suspend" / "daily" / f"{trade_date}_suspend.csv"
    _write_text(suspend_fp, f"symbol,date\n000001.SZ,{trade_date}\n")

    # Count pd.read_csv calls to confirm caching works.
    calls: dict[str, int] = {"n": 0}
    loader_pd = _loader_pandas(l)
    orig_read_csv = loader_pd.read_csv

    def _counting_read_csv(*args: object, **kwargs: object) -> object:
        calls["n"] += 1
        return orig_read_csv(*args, **kwargs)

    monkeypatch.setattr(loader_pd, "read_csv", _counting_read_csv)

    out1 = l.load_stk_limit_snapshot(trade_date)
    out2 = l.load_stk_limit_snapshot(trade_date)
    assert out1 == out2
    assert out1.get("000001.SZ", {}).get("up_limit") == 11.0

    sus1 = l.load_suspend_snapshot(trade_date)
    sus2 = l.load_suspend_snapshot(trade_date)
    assert sus1 == sus2
    assert "000001.SZ" in sus1

    # First call reads two CSVs (limit + suspend). Second call hits cache.
    assert calls["n"] == 2


def test_tradability_snapshot_loaders_cache_key_includes_raw_root(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("TESTING", "true")

    from share.utils import tradability_snapshot_loaders as l

    l.clear_tradability_snapshot_loader_caches()

    trade_date = "20260102"

    calls: dict[str, int] = {"n": 0}
    loader_pd = _loader_pandas(l)
    orig_read_csv = loader_pd.read_csv

    def _counting_read_csv(*args: object, **kwargs: object) -> object:
        calls["n"] += 1
        return orig_read_csv(*args, **kwargs)

    monkeypatch.setattr(loader_pd, "read_csv", _counting_read_csv)

    # raw_root A
    root_a = tmp_path / "A"
    monkeypatch.setenv("TRAD_DATA_DIR", str(root_a))
    raw_a = root_a / "test_unified" / "raw"
    limit_fp_a = raw_a / "stock" / "stk_limit" / "daily" / f"{trade_date}_stk_limit.csv"
    _write_text(limit_fp_a, f"symbol,date,up_limit,down_limit\n000001.SZ,{trade_date},11.0,9.0\n")
    out_a = l.load_stk_limit_snapshot(trade_date)
    assert out_a.get("000001.SZ", {}).get("up_limit") == 11.0

    # raw_root B (same date, different data root) -> must NOT reuse cache from A.
    root_b = tmp_path / "B"
    monkeypatch.setenv("TRAD_DATA_DIR", str(root_b))
    raw_b = root_b / "test_unified" / "raw"
    limit_fp_b = raw_b / "stock" / "stk_limit" / "daily" / f"{trade_date}_stk_limit.csv"
    _write_text(limit_fp_b, f"symbol,date,up_limit,down_limit\n000001.SZ,{trade_date},12.0,8.0\n")
    out_b = l.load_stk_limit_snapshot(trade_date)
    assert out_b.get("000001.SZ", {}).get("up_limit") == 12.0

    # We read two different files across two roots => two read_csv calls.
    assert calls["n"] == 2


def test_required_suspend_snapshot_distinguishes_empty_from_unavailable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    from share.utils import tradability_snapshot_loaders as loader

    monkeypatch.setattr(loader, "_resolve_raw_root", lambda: str(tmp_path))
    day = "20261123"
    path = tmp_path / "stock" / "suspend" / "daily" / f"{day}_suspend.csv"
    with pytest.raises(ValueError, match=f"suspend_snapshot_unavailable:{day}"):
        loader.load_suspend_snapshot(day, require_valid=True)

    _write_text(path, "symbol,date\n")
    assert loader.load_suspend_snapshot(day, require_valid=True) == set()
    _write_text(path, "symbol,date\n600001.SH,20261120\n600002.SH,20261123\n")
    with pytest.raises(ValueError, match=f"suspend_snapshot_unavailable:{day}"):
        loader.load_suspend_snapshot(day, require_valid=True)
    assert loader.load_suspend_snapshot(day) == set()

    _write_text(path, "ts_code,trade_date\n600002.SH,2026-11-23\n")
    assert loader.load_suspend_snapshot(day, require_valid=True) == {"600002.SH"}


@pytest.mark.parametrize("family", ["stk_limit", "suspend"])
def test_tradability_cache_tracks_actual_file_and_does_not_leak_mutation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, family: str,
) -> None:
    import os

    from share.utils import tradability_snapshot_loaders as loader

    raw_root = tmp_path / "raw"
    monkeypatch.setattr(loader, "_resolve_raw_root", lambda: str(raw_root))
    loader.clear_tradability_snapshot_loader_caches()
    path = raw_root / "stock" / family / "daily" / f"20261009_{family}.csv"
    read = loader.load_stk_limit_snapshot if family == "stk_limit" else loader.load_suspend_snapshot
    header = "symbol,date,up_limit,down_limit\n" if family == "stk_limit" else "symbol,date\n"
    original_row = "000001.SZ,20261009,11.0,9.0\n" if family == "stk_limit" else "000001.SZ,20261009\n"
    revised_row = "000002.SZ,20261009,12.0,8.0\n" if family == "stk_limit" else "000002.SZ,20261009\n"
    assert not read("20261009")
    _write_text(path, header + original_row)
    first = read("20261009")
    assert "000001.SZ" in first
    if isinstance(first, dict):
        first["000001.SZ"]["up_limit"] = 999.0
        first.clear()
        assert loader.load_stk_limit_snapshot("20261009")["000001.SZ"]["up_limit"] == 11.0
    else:
        first.clear()
    assert "000001.SZ" in read("20261009")
    stat = path.stat()
    _write_text(path, header + revised_row)
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert "000002.SZ" in read("20261009")
    replacement = path.with_suffix(".tmp")
    _write_text(replacement, header + original_row)
    os.utime(replacement, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    replacement.replace(path)
    assert "000001.SZ" in read("20261009")
    path.unlink()
    assert not read("20261009")
    _write_text(path, "wrong_column\ninvalid\n")
    assert not read("20261009")
    _write_text(path, header + revised_row)
    assert "000002.SZ" in read("20261009")
    loader.clear_tradability_snapshot_loader_caches()


@pytest.mark.parametrize("family", ["stk_limit", "suspend"])
def test_source_change_between_read_and_parse_cannot_poison_cached_content(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, family: str,
) -> None:
    from share.utils import tradability_snapshot_loaders as loader

    monkeypatch.setattr(loader, "_resolve_raw_root", lambda: str(tmp_path))
    loader.clear_tradability_snapshot_loader_caches()
    path = tmp_path / "stock" / family / "daily" / f"20261009_{family}.csv"
    header = "symbol,date,up_limit,down_limit\n" if family == "stk_limit" else "symbol,date\n"
    a = header + ("000001.SZ,20261009,11.0,9.0\n" if family == "stk_limit" else "000001.SZ,20261009\n")
    b = header + ("000002.SZ,20261009,12.0,8.0\n" if family == "stk_limit" else "000002.SZ,20261009\n")
    _write_text(path, a)
    pandas = _loader_pandas(loader)
    original = pandas.read_csv

    def replace_before_parse(*args: object, **kwargs: object) -> object:
        _write_text(path, b)
        return original(*args, **kwargs)

    monkeypatch.setattr(pandas, "read_csv", replace_before_parse)
    read = loader.load_stk_limit_snapshot if family == "stk_limit" else loader.load_suspend_snapshot
    assert "000001.SZ" in read("20261009")
    assert "000002.SZ" in read("20261009")
    _write_text(path, a)
    assert "000001.SZ" in read("20261009")
    loader.clear_tradability_snapshot_loader_caches()


def test_unified_training_evaluator_reuses_backtest_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    # Patch the real engine to count instantiations without doing any real IO.
    import backtest.engine.real_daily_backtest as real_daily

    class _CountingRealDailyBacktestEngine:
        created = 0

        def __init__(self) -> None:
            type(self).created += 1

        def run_backtest(self, *args: object, **kwargs: object) -> dict[str, object]:
            return {"engine": "real_daily_backtest", "config_snapshot": {}}

    monkeypatch.setattr(real_daily, "RealDailyBacktestEngine", _CountingRealDailyBacktestEngine)

    from share.contracts.evaluation_contracts import EvaluationConfig, EvaluationRequest
    from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType
    from share.contracts.unified_evaluator_schema import PerformanceMetrics
    from strategies.ai_traders.unified_training_evaluator import UnifiedTrainingEvaluator

    ue = UnifiedTrainingEvaluator()

    # Avoid depending on real metrics computation; we only test engine reuse wiring.
    monkeypatch.setattr(ue, "_calculate_real_metrics", lambda raw: PerformanceMetrics())

    cfg = EvaluationConfig(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.BACKTEST,
        symbol="000001.SZ",
        start_date="2026-01-01",
        end_date="2026-02-01",
    )
    req = EvaluationRequest(config=cfg, strategy_instance=None)

    ue.evaluate(req)
    ue.evaluate(req)

    assert _CountingRealDailyBacktestEngine.created == 1
