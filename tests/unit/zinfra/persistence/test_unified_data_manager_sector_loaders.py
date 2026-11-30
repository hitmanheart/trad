"""
文件路径：tests/unit/zinfra/persistence/test_unified_data_manager_sector_loaders.py
文件职责：
- 回归测试：UnifiedDataManager 的 THS 板块数据读取接口（load_sector_* / get_stock_sectors）。
"""

from __future__ import annotations

import inspect
from collections.abc import Mapping
from pathlib import Path

import pandas as pd
import pytest

from share.types import DataType
from zinfra.persistence.unified_data_manager_load_fund_index_mixin import (
    UnifiedDataManagerLoadFundIndexMixin,
)


def _write_csv(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, encoding="utf-8")


def test_local_unified_data_manager_uses_explicit_writable_cache_root(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import zinfra.persistence.unified_data_manager as module

    captured: dict[str, object] = {}
    expected_manager = object()

    def _fake_get_unified_data_manager(**kwargs: object) -> object:
        captured.update(kwargs)
        return expected_manager

    monkeypatch.setenv("TEST_DATA_DIR", str(tmp_path / "data_root"))
    monkeypatch.setenv("LOCAL_UNIFIED_DATA_MANAGER_CACHE_ROOT", str(tmp_path / "writable_cache"))
    monkeypatch.setattr(module, "get_unified_data_manager", _fake_get_unified_data_manager)

    manager = module.get_local_unified_data_manager(force_new=True)

    assert manager is expected_manager
    assert captured["cache_dir"] == str(tmp_path / "writable_cache")
    assert str(tmp_path / "writable_cache").replace("\\", "_").replace("/", "_") in str(
        captured["instance_key"]
    )


def test_sector_date_based_snapshots_use_data_type_contract() -> None:
    signature = inspect.signature(
        UnifiedDataManagerLoadFundIndexMixin._load_sector_date_based_snapshots
    )

    assert signature.parameters["data_type"].annotation is DataType


def test_fund_index_mixin_public_payload_annotations_are_narrowed() -> None:
    assert (
        inspect.signature(UnifiedDataManagerLoadFundIndexMixin.get_fund_data).return_annotation
        == dict[str, object] | None
    )
    assert (
        inspect.signature(UnifiedDataManagerLoadFundIndexMixin.get_fund_data_batch).return_annotation
        == dict[str, dict[str, object] | None]
    )
    assert (
        inspect.signature(UnifiedDataManagerLoadFundIndexMixin.load_index_data)
        .parameters["indicator_configs"]
        .annotation
        == list[Mapping[str, object]] | None
    )


def test_unified_data_manager_loads_ths_sector_snapshots(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # Isolate SSOT root for this test (avoid reading real /app/trad_data).
    monkeypatch.delenv("TRAD_DATA_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.setenv("TEST_DATA_DIR", str(tmp_path / "trad_data_root"))

    from config.path_manager import PathManager
    from zinfra.persistence.unified_data_manager import get_local_unified_data_manager

    pm = PathManager()
    raw_root = pm.get_data_dir("raw")

    # global_versioned snapshots
    _write_csv(
        raw_root / "sector/ths_index/ths_index_20260228.csv",
        pd.DataFrame(
            [
                {"ts_code": "885001.TI", "name": "概念A", "type": "N"},
                {"ts_code": "885002.TI", "name": "行业B", "type": "I"},
            ]
        ),
    )
    _write_csv(
        raw_root / "sector/ths_member/ths_member_20260201.csv",
        pd.DataFrame(
            [
                {"ts_code": "885001.TI", "con_code": "000001.SZ", "is_new": "Y"},
            ]
        ),
    )
    _write_csv(
        raw_root / "sector/ths_member/ths_member_20260228.csv",
        pd.DataFrame(
            [
                {"ts_code": "885001.TI", "con_code": "000001.SZ", "is_new": "Y"},
                {"ts_code": "885002.TI", "con_code": "000001.SZ", "is_new": "Y"},
            ]
        ),
    )

    # date_based snapshots
    _write_csv(
        raw_root / "sector/ths_daily/daily/20260227_ths_daily.csv",
        pd.DataFrame(
            [
                {"ts_code": "885001.TI", "trade_date": "20260227", "close": 100.0, "pct_change": 1.0, "vol": 10.0},
                {"ts_code": "885002.TI", "trade_date": "20260227", "close": 90.0, "pct_change": -1.0, "vol": 12.0},
            ]
        ),
    )
    _write_csv(
        raw_root / "sector/ths_daily/daily/20260228_ths_daily.csv",
        pd.DataFrame(
            [
                {"ts_code": "885001.TI", "trade_date": "20260228", "close": 101.0, "pct_change": 0.5, "vol": 11.0},
            ]
        ),
    )
    _write_csv(
        raw_root / "sector/moneyflow_ind_ths/daily/20260227_moneyflow_ind_ths.csv",
        pd.DataFrame(
            [
                {"ts_code": "885002.TI", "trade_date": "20260227", "net_amount": 200.0, "net_amount_rate": 0.2},
            ]
        ),
    )
    _write_csv(
        raw_root / "sector/moneyflow_cnt_ths/daily/20260227_moneyflow_cnt_ths.csv",
        pd.DataFrame(
            [
                {"ts_code": "885001.TI", "trade_date": "20260227", "net_amount": 100.0, "net_amount_rate": 0.1},
            ]
        ),
    )

    udm = get_local_unified_data_manager(force_new=True)

    idx = udm.load_sector_index()
    assert not idx.empty
    assert set(["ts_code", "name"]).issubset(set(idx.columns))

    assert udm.load_sector_index(date="2026-02-27").empty
    assert udm.load_sector_index(date="2026-02-30").empty
    assert udm.load_sector_index(date="2026-02-28").equals(idx)

    # member: pick latest <= 20260215 -> 20260201
    mem_old = udm.load_sector_member(date="20260215")
    assert not mem_old.empty
    assert mem_old["con_code"].iloc[0] == "000001.SZ"
    assert mem_old["ts_code"].iloc[0] == "885001.TI"

    mem_latest = udm.load_sector_member()
    assert not mem_latest.empty
    assert (mem_latest["ts_code"] == "885002.TI").any()

    daily = udm.load_sector_daily(start_date="2026-02-27", end_date="20260228")
    assert not daily.empty
    assert set(["ts_code", "trade_date", "pct_change", "vol"]).issubset(set(daily.columns))

    daily_one = udm.load_sector_daily(ts_code="885001.TI", start_date="20260227", end_date="20260228")
    assert (daily_one["ts_code"] == "885001.TI").all()

    ind_flow = udm.load_sector_moneyflow_ind(start_date="20260227", end_date="20260227")
    assert not ind_flow.empty
    assert float(ind_flow["net_amount"].iloc[0]) == 200.0

    cnt_flow = udm.load_sector_moneyflow_cnt(start_date="20260227", end_date="20260227")
    assert not cnt_flow.empty
    assert float(cnt_flow["net_amount_rate"].iloc[0]) == 0.1

    sectors = udm.get_stock_sectors("000001.SZ")
    assert sectors == ["885001.TI", "885002.TI"]
