"""
文件路径：tests/unit/test_unified_download_core_period_snapshot_fina_indicator.py
文件名：test_unified_download_core_period_snapshot_fina_indicator.py
文件职责：验证 UnifiedDataDownloadCore 对 period_based 数据（fina_indicator）的落盘路径与归一化逻辑。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import pandas as pd


class _StubMeta:
    def update_metadata(self, *args: Any, **kwargs: Any) -> None:
        return None

    def save(self, *args: Any, **kwargs: Any) -> None:
        return None


class _StubPeriodHandler:
    def __init__(self, df: pd.DataFrame) -> None:
        self._df = df
        self.calls = 0

    def download_period_snapshot(
        self,
        *,
        data_type: object,
        period: str,
        symbols: list[str] | None = None,
    ) -> pd.DataFrame:
        _ = data_type
        _ = period
        _ = symbols
        self.calls += 1
        return self._df


def test_download_period_snapshot_writes_quarterly_file_and_normalizes_schema(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = cast(Any, UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore))
    core.data_root = tmp_path
    core.metadata_manager = _StubMeta()
    core.tushare_handler = _StubPeriodHandler(
        pd.DataFrame(
            [
                {
                    "ts_code": "000001.SZ",
                    "ann_date": "20240401",
                    "end_date": "20231231",
                    "roe": 1.0,
                    "gross_margin": 2.0,
                }
            ]
        )
    )

    r = core.download_period_snapshot(
        DataType.FINA_INDICATOR,
        period="20231231",
        symbols=["000001.SZ"],
        force=True,
    )

    assert str(getattr(r.status, "value", r.status)) == "completed"
    rel = core._get_period_rel_path(data_type=DataType.FINA_INDICATOR, period="20231231")
    p = tmp_path / rel
    assert p.exists()
    df = pd.read_csv(p)
    assert "symbol" in df.columns
    assert "ann_date" in df.columns
    assert "end_date" in df.columns
    assert df.loc[0, "symbol"] == "000001.SZ"


def test_download_period_snapshot_skip_refreshes_metadata_from_existing_file(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = cast(Any, UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore))
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.tushare_handler = _StubPeriodHandler(pd.DataFrame())
    core._should_refresh_existing_period_snapshot = lambda **kwargs: False

    rel = core._get_period_rel_path(data_type=DataType.FINA_INDICATOR, period="20231231")
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "symbol": "000001.SZ",
                "ann_date": "20240401",
                "end_date": "20231231",
                "roe": 1.0,
            }
        ]
    ).to_csv(p, index=False)

    r = core.download_period_snapshot(
        DataType.FINA_INDICATOR,
        period="20231231",
        symbols=["000001.SZ"],
        force=False,
    )

    assert str(getattr(r.status, "value", r.status)) == "completed"
    meta = core.metadata_manager.get_metadata(DataType.FINA_INDICATOR, "20231231")
    assert meta is not None
    assert meta["start_date"] == "20231231"
    assert meta["end_date"] == "20231231"
    assert meta["record_count"] == 1
    assert core.tushare_handler.calls == 0


def test_download_period_snapshot_merges_existing_file_during_disclosure_window(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = cast(Any, UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore))
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.tushare_handler = _StubPeriodHandler(
        pd.DataFrame(
            [
                {
                    "ts_code": "000001.SZ",
                    "ann_date": "20240415",
                    "end_date": "20240331",
                    "roe": 1.5,
                    "gross_margin": 3.0,
                },
                {
                    "ts_code": "000002.SZ",
                    "ann_date": "20240416",
                    "end_date": "20240331",
                    "roe": 2.0,
                    "gross_margin": 4.0,
                },
            ]
        )
    )
    core._should_refresh_existing_period_snapshot = lambda **kwargs: True

    rel = core._get_period_rel_path(data_type=DataType.FINA_INDICATOR, period="20240331")
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "symbol": "000001.SZ",
                "ann_date": "20240401",
                "end_date": "20240331",
                "roe": 1.0,
                "gross_margin": 2.0,
            }
        ]
    ).to_csv(p, index=False)

    r = core.download_period_snapshot(
        DataType.FINA_INDICATOR,
        period="20240331",
        symbols=["000001.SZ", "000002.SZ"],
        force=False,
    )

    assert str(getattr(r.status, "value", r.status)) == "completed"
    df = pd.read_csv(p)
    assert set(df["symbol"].tolist()) == {"000001.SZ", "000002.SZ"}
    row1 = df[df["symbol"] == "000001.SZ"].iloc[0]
    assert str(row1["ann_date"]) == "20240415"
    assert float(row1["roe"]) == 1.5
    meta = core.metadata_manager.get_metadata(DataType.FINA_INDICATOR, "20240331")
    assert meta is not None
    assert meta["record_count"] == 2
    assert core.tushare_handler.calls == 1


def test_download_period_snapshot_preserves_existing_file_when_refresh_returns_empty(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = cast(Any, UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore))
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.tushare_handler = _StubPeriodHandler(pd.DataFrame())
    core._should_refresh_existing_period_snapshot = lambda **kwargs: True

    rel = core._get_period_rel_path(data_type=DataType.FINA_INDICATOR, period="20240331")
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        [
            {
                "symbol": "000001.SZ",
                "ann_date": "20240401",
                "end_date": "20240331",
                "roe": 1.0,
            }
        ]
    ).to_csv(p, index=False)

    r = core.download_period_snapshot(
        DataType.FINA_INDICATOR,
        period="20240331",
        symbols=["000001.SZ"],
        force=False,
    )

    assert str(getattr(r.status, "value", r.status)) == "completed"
    assert bool((r.metadata or {}).get("refreshed_existing_preserved")) is True
    df = pd.read_csv(p)
    assert len(df) == 1
    assert df.loc[0, "symbol"] == "000001.SZ"
    assert core.tushare_handler.calls == 1


def test_repair_period_snapshot_preserves_existing_when_coverage_is_too_low(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = cast(Any, UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore))
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.tushare_handler = _StubPeriodHandler(
        pd.DataFrame([{"ts_code": "000001.SZ", "end_date": "20260331", "ann_date": "20260401"}])
    )
    rel = core._get_period_rel_path(data_type=DataType.FINA_INDICATOR, period="20260331")
    p = tmp_path / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([{"symbol": "000001.SZ", "end_date": "20260331"}]).to_csv(p, index=False)

    result = core.repair_period_snapshot(
        DataType.FINA_INDICATOR,
        period="20260331",
        symbols=["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ", "000005.SZ", "000006.SZ"],
    )

    assert (result.metadata or {}).get("repair") == "preserved_existing"
    assert len(pd.read_csv(p)) == 1


def test_repair_period_snapshot_atomically_replaces_with_adequate_coverage(tmp_path: Path) -> None:
    from share.types import DataType
    from zservices.data.core.metadata_manager import MetadataManager
    from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

    core = cast(Any, UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore))
    core.data_root = tmp_path
    core.metadata_manager = MetadataManager(metadata_root=str(tmp_path / "metadata"))
    core.tushare_handler = _StubPeriodHandler(
        pd.DataFrame(
            [
                {"ts_code": "000001.SZ", "end_date": "20260331", "ann_date": "20260401", "roe": 1.0},
                {"ts_code": "000002.SZ", "end_date": "20260331", "ann_date": "20260401", "roe": 2.0},
            ]
        )
    )

    result = core.repair_period_snapshot(
        DataType.FINA_INDICATOR,
        period="20260331",
        symbols=["000001.SZ", "000002.SZ"],
    )

    assert (result.metadata or {}).get("repair") == "replaced"
    rel = core._get_period_rel_path(data_type=DataType.FINA_INDICATOR, period="20260331")
    written = pd.read_csv(tmp_path / rel)
    assert set(written["symbol"]) == {"000001.SZ", "000002.SZ"}
    assert not list((tmp_path / rel).parent.glob("*.csv.tmp"))
