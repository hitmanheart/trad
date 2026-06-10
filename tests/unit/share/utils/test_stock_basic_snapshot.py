"""
文件路径：tests/unit/share/utils/test_stock_basic_snapshot.py
文件名：test_stock_basic_snapshot.py
文件职责：验证 stock_basic 快照加载的历史快照优先语义与行业空值归一化逻辑。
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from share.utils.stock_basic_snapshot import load_latest_stock_basic_snapshot, normalize_industry_name


def _write_basic(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(path, index=False)


def test_load_latest_stock_basic_snapshot_rejects_future_snapshot_by_default(tmp_path: Path) -> None:
    basic_dir = tmp_path / "stock" / "basic"
    _write_basic(
        basic_dir / "stock_basic_20260321.csv",
        [{"ts_code": "000001.SZ", "industry": "银行"}],
    )

    df, diag = load_latest_stock_basic_snapshot(as_of_yyyymmdd="20260320", basic_dir=basic_dir)

    assert df.empty
    assert diag["status"] == "missing"
    assert diag["fallback_used"] is False
    assert diag["allow_future_fallback"] is False


def test_load_latest_stock_basic_snapshot_allows_explicit_research_future_fallback(tmp_path: Path) -> None:
    basic_dir = tmp_path / "stock" / "basic"
    _write_basic(
        basic_dir / "stock_basic_20260321.csv",
        [{"ts_code": "000001.SZ", "industry": "银行"}],
    )

    df, diag = load_latest_stock_basic_snapshot(
        as_of_yyyymmdd="20260320",
        basic_dir=basic_dir,
        allow_future_fallback=True,
    )

    assert not df.empty
    assert diag["status"] == "ok"
    assert diag["fallback_used"] is True
    assert diag["allow_future_fallback"] is True
    assert diag["snapshot_relation"] == "future_fallback"
    assert diag["snapshot_yyyymmdd"] == "20260321"
    assert df.iloc[0]["industry"] == "银行"


def test_normalize_industry_name_maps_empty_tokens_to_unknown() -> None:
    assert normalize_industry_name("") == "unknown"
    assert normalize_industry_name(None) == "unknown"
    assert normalize_industry_name(float("nan")) == "unknown"
    assert normalize_industry_name("nan") == "unknown"
    assert normalize_industry_name("None") == "unknown"
    assert normalize_industry_name("银行") == "银行"
