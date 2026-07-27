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


def test_load_latest_stock_basic_snapshot_never_uses_future_snapshot(tmp_path: Path) -> None:
    basic_dir = tmp_path / "stock" / "basic"
    _write_basic(
        basic_dir / "stock_basic_20260321.csv",
        [{"ts_code": "000001.SZ", "industry": "银行"}],
    )

    df, diag = load_latest_stock_basic_snapshot(
        as_of_yyyymmdd="20260320",
        basic_dir=basic_dir,
    )

    assert df.empty
    assert diag["status"] == "missing"
    assert diag["fallback_used"] is False
    assert diag["fallback_reason"] == ""


def test_load_latest_stock_basic_snapshot_preserves_point_in_time_universe_fields(tmp_path: Path) -> None:
    basic_dir = tmp_path / "stock" / "basic"
    _write_basic(
        basic_dir / "stock_basic_20260319.csv",
        [
            {
                "ts_code": "000001.SZ",
                "symbol": "000001.SZ",
                "name": "测试",
                "list_status": "L",
                "industry": "银行",
            }
        ],
    )

    df, _ = load_latest_stock_basic_snapshot(as_of_yyyymmdd="20260320", basic_dir=basic_dir)

    assert {"ts_code", "symbol", "name", "list_status", "industry"}.issubset(df.columns)


def test_normalize_industry_name_maps_empty_tokens_to_unknown() -> None:
    assert normalize_industry_name("") == "unknown"
    assert normalize_industry_name(None) == "unknown"
    assert normalize_industry_name(float("nan")) == "unknown"
    assert normalize_industry_name("nan") == "unknown"
    assert normalize_industry_name("None") == "unknown"
    assert normalize_industry_name("银行") == "银行"
