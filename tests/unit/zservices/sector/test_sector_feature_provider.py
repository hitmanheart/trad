"""
文件路径：tests/unit/zservices/sector/test_sector_feature_provider.py
文件职责：
- 单测：SectorFeatureProvider 能从 UDM 的 ths_member + ths_daily 推导出股票的板块聚合特征；
- 约束：只测"计算口径"，不依赖真实落盘文件。
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd
import pytest

import zservices.sector.sector_feature_provider as sector_feature_provider_module
from zservices.sector.sector_feature_provider import (
    SectorFeatureProvider,
    encode_sector_heat_level,
    freeze_sector_env_calibration_snapshot,
    load_sector_env_calibration_snapshot,
    resolve_rl_sector_calibration_binding,
)


def _float_cell(frame: pd.DataFrame, index: pd.Timestamp, column: str) -> float:
    value = frame.loc[index, column]
    assert isinstance(value, (int, float))
    return float(value)


class _FakeUdm:
    def load_sector_index(self, date: str | None = None) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {"ts_code": "885001.TI", "type": "I"},
                {"ts_code": "885002.TI", "type": "N"},
            ]
        )

    def load_sector_member(self, date: str | None = None) -> pd.DataFrame:  # noqa: ANN001
        _ = date
        return pd.DataFrame(
            [
                {"ts_code": "885001.TI", "con_code": "000001.SZ"},
                {"ts_code": "885002.TI", "con_code": "000001.SZ"},
            ]
        )

    def load_sector_daily(  # noqa: ANN001
        self,
        *,
        ts_code: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        _ = ts_code, start_date, end_date
        return pd.DataFrame(
            [
                {"ts_code": "885001.TI", "trade_date": "20260227", "pct_change": 2.0, "turnover_rate": 0.2, "vol": 10.0},
                {"ts_code": "885002.TI", "trade_date": "20260227", "pct_change": 0.0, "turnover_rate": 0.6, "vol": 20.0},
                {"ts_code": "885001.TI", "trade_date": "20260228", "pct_change": 1.0, "turnover_rate": 0.2, "vol": 10.0},
                {"ts_code": "885002.TI", "trade_date": "20260228", "pct_change": -1.0, "turnover_rate": 0.6, "vol": 20.0},
            ]
        )

    def load_sector_moneyflow_ind(  # noqa: ANN001
        self,
        *,
        ts_code: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        _ = ts_code, start_date, end_date
        return pd.DataFrame(
            [
                {
                    "ts_code": "885001.TI",
                    "trade_date": "20260227",
                    "net_amount": 100.0,
                    "net_amount_rate": 0.10,
                    "net_buy_amount": 160.0,
                    "net_sell_amount": 60.0,
                    "company_num": 2,
                },
                {
                    "ts_code": "885001.TI",
                    "trade_date": "20260228",
                    "net_amount": 200.0,
                    "net_amount_rate": 0.20,
                    "net_buy_amount": 300.0,
                    "net_sell_amount": 200.0,
                    "company_num": 4,
                },
            ]
        )

    def load_sector_moneyflow_cnt(  # noqa: ANN001
        self,
        *,
        ts_code: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        _ = ts_code, start_date, end_date
        return pd.DataFrame(
            [
                {
                    "ts_code": "885002.TI",
                    "trade_date": "20260227",
                    "net_amount": 50.0,
                    "net_amount_rate": 0.05,
                    "net_buy_amount": 100.0,
                    "net_sell_amount": 25.0,
                    "company_num": 5,
                },
                {
                    "ts_code": "885002.TI",
                    "trade_date": "20260228",
                    "net_amount": 80.0,
                    "net_amount_rate": 0.08,
                    "net_buy_amount": 120.0,
                    "net_sell_amount": 40.0,
                    "company_num": 8,
                },
            ]
        )


class _FakeUdmMemberFallback:
    """模拟真实环境：只有"最新 member 快照"可用，按 date_upper 取不到 <= 日期的版本。"""

    def load_sector_index(self, date: str | None = None) -> pd.DataFrame:
        return pd.DataFrame()

    def load_sector_member(self, date: str | None = None) -> pd.DataFrame:  # noqa: ANN001
        # date != None 时模拟"找不到 <=date 的快照"
        if date is not None:
            return pd.DataFrame()
        return pd.DataFrame(
            [
                {"ts_code": "885001.TI", "con_code": "000001.SZ"},
                {"ts_code": "885002.TI", "con_code": "000001.SZ"},
            ]
        )

    def load_sector_daily(  # noqa: ANN001
        self,
        *,
        ts_code: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        _ = ts_code, start_date, end_date
        return pd.DataFrame(
            [
                {"ts_code": "885001.TI", "trade_date": "20260227", "pct_change": 2.0, "turnover_rate": 0.2, "vol": 10.0},
                {"ts_code": "885002.TI", "trade_date": "20260227", "pct_change": 0.0, "turnover_rate": 0.6, "vol": 20.0},
            ]
        )


def test_sector_feature_provider_aggregates_stock_sector_features() -> None:
    udm = _FakeUdm()
    p = SectorFeatureProvider(udm)
    p.warmup_day("2026-02-28")
    out = p.get_stock_sector_features(con_code="000001.SZ", trade_date="20260228")
    assert out.sector_count == 2
    assert out.sector_pct_change == 0.0
    assert out.sector_turnover_rate == 0.4
    assert out.industry_net_amount == 200.0
    assert out.industry_net_amount_rate is None
    assert out.industry_flow_balance_ratio == 0.4
    assert out.industry_net_amount_per_company == 50.0
    assert out.concept_net_amount == 80.0
    assert out.concept_net_amount_rate is None
    assert out.concept_flow_balance_ratio == 0.5
    assert out.concept_net_amount_per_company == 10.0


def test_sector_feature_provider_can_attach_range_features_to_stock_df(tmp_path: Path) -> None:
    udm = _FakeUdm()
    p = SectorFeatureProvider(udm, cache_root=tmp_path / "sector_feature_provider_cache_attach")
    stock_df = pd.DataFrame(
        [{"open": 1, "high": 1, "low": 1, "close": 1, "volume": 10}, {"open": 1, "high": 1, "low": 1, "close": 1, "volume": 10}],
        index=pd.to_datetime(["2026-02-27", "2026-02-28"]),
    )
    out = p.attach_sector_features_to_stock_df(stock_df=stock_df, con_code="000001.SZ", member_date="20260228")
    assert "sector_pct_change" in out.columns
    assert "sector_turnover_rate" in out.columns
    assert "sector_count" in out.columns
    assert "industry_net_amount" in out.columns
    assert "industry_flow_balance_ratio" in out.columns
    assert "industry_net_amount_per_company" in out.columns
    assert "concept_net_amount" in out.columns
    assert "concept_flow_balance_ratio" in out.columns
    assert "concept_net_amount_per_company" in out.columns
    # 2026-02-27 mean pct_change = (2 + 0)/2 = 1
    assert _float_cell(out, pd.Timestamp("2026-02-27"), "sector_pct_change") == 1.0
    # 2026-02-28 mean pct_change = (1 + -1)/2 = 0
    assert _float_cell(out, pd.Timestamp("2026-02-28"), "sector_pct_change") == 0.0
    assert _float_cell(out, pd.Timestamp("2026-02-28"), "sector_count") == 2.0
    assert _float_cell(out, pd.Timestamp("2026-02-27"), "industry_net_amount") == 100.0
    assert _float_cell(out, pd.Timestamp("2026-02-28"), "industry_flow_balance_ratio") == 0.4
    assert _float_cell(out, pd.Timestamp("2026-02-28"), "industry_net_amount_per_company") == 50.0
    assert _float_cell(out, pd.Timestamp("2026-02-27"), "concept_net_amount") == 50.0
    assert _float_cell(out, pd.Timestamp("2026-02-28"), "concept_flow_balance_ratio") == 0.5
    assert _float_cell(out, pd.Timestamp("2026-02-28"), "concept_net_amount_per_company") == 10.0


def test_sector_summary_adds_resonance_shadow_fields_without_mutating_legacy_heat_level() -> None:
    rows = []
    for i, day in enumerate(pd.date_range("2026-02-01", periods=10, freq="D"), start=1):
        pct_change = -1.0 if i == 10 else 1.0
        rows.append({"ts_code": "885001.TI", "trade_date": day.strftime("%Y%m%d"), "pct_change": pct_change})
        rows.append({"ts_code": "885002.TI", "trade_date": day.strftime("%Y%m%d"), "pct_change": pct_change})

    out = sector_feature_provider_module._build_sector_summary_frame(
        daily_df=pd.DataFrame(rows),
        industry_moneyflow_df=None,
        concept_moneyflow_df=None,
    )

    last_day = pd.Timestamp("2026-02-10")
    assert "sector_heat_resonance_score" in out.columns
    assert "sector_heat_resonance_level_code" in out.columns
    assert "sector_heat_trend_phase_code" in out.columns
    assert _float_cell(out, last_day, "sector_heat_level_code") == -1.0
    assert _float_cell(out, last_day, "sector_heat_resonance_level_code") == 1.0
    assert _float_cell(out, last_day, "sector_heat_20d_signal") == 1.0
    expected_score = (
        0.10 * _float_cell(out, last_day, "sector_heat_3d_signal")
        + 0.20 * _float_cell(out, last_day, "sector_heat_5d_signal")
        + 0.20 * _float_cell(out, last_day, "sector_heat_7d_signal")
        + 0.25 * _float_cell(out, last_day, "sector_heat_10d_signal")
        + 0.25 * _float_cell(out, last_day, "sector_heat_20d_signal")
    )
    assert _float_cell(out, last_day, "sector_heat_resonance_score") == expected_score


def test_sector_feature_provider_reuses_cached_summary_and_stock_frames(tmp_path: Path, monkeypatch) -> None:
    udm = _FakeUdm()
    cache_root = tmp_path / "sector_feature_provider_cache"
    p = SectorFeatureProvider(udm, cache_root=cache_root)
    stock_df = pd.DataFrame(
        [{"open": 1, "high": 1, "low": 1, "close": 1, "volume": 10}, {"open": 1, "high": 1, "low": 1, "close": 1, "volume": 10}],
        index=pd.to_datetime(["2026-02-27", "2026-02-28"]),
    )

    original = sector_feature_provider_module._build_sector_summary_frame
    calls = {"count": 0}

    def _wrapped(*, daily_df, industry_moneyflow_df, concept_moneyflow_df, calibration=None, effective_thresholds=None):  # noqa: ANN001
        calls["count"] += 1
        return original(
            daily_df=daily_df,
            industry_moneyflow_df=industry_moneyflow_df,
            concept_moneyflow_df=concept_moneyflow_df,
            calibration=calibration,
            effective_thresholds=effective_thresholds,
        )

    monkeypatch.setattr(sector_feature_provider_module, "_build_sector_summary_frame", _wrapped)

    out1 = p.attach_sector_features_to_stock_df(stock_df=stock_df, con_code="000001.SZ", member_date="20260228")
    out2 = p.attach_sector_features_to_stock_df(stock_df=stock_df, con_code="000001.SZ", member_date="20260228")
    assert calls["count"] == 1
    pd.testing.assert_frame_equal(out1, out2)

    p2 = SectorFeatureProvider(udm, cache_root=cache_root)
    out3 = p2.attach_sector_features_to_stock_df(stock_df=stock_df, con_code="000001.SZ", member_date="20260228")
    assert calls["count"] == 1
    pd.testing.assert_frame_equal(out1, out3)


def test_sector_feature_provider_global_summary_reuses_cache(tmp_path: Path, monkeypatch) -> None:
    udm = _FakeUdm()
    cache_root = tmp_path / "sector_feature_provider_cache"
    p = SectorFeatureProvider(udm, cache_root=cache_root)

    original = sector_feature_provider_module._build_sector_summary_frame
    calls = {"count": 0}

    def _wrapped(*, daily_df, industry_moneyflow_df, concept_moneyflow_df, calibration=None, effective_thresholds=None):  # noqa: ANN001
        calls["count"] += 1
        return original(
            daily_df=daily_df,
            industry_moneyflow_df=industry_moneyflow_df,
            concept_moneyflow_df=concept_moneyflow_df,
            calibration=calibration,
            effective_thresholds=effective_thresholds,
        )

    monkeypatch.setattr(sector_feature_provider_module, "_build_sector_summary_frame", _wrapped)

    out1 = p.build_global_sector_summary_feature_frame(start_date="20260227", end_date="20260228", member_date="20260228")
    out2 = p.build_global_sector_summary_feature_frame(start_date="20260227", end_date="20260228", member_date="20260228")
    assert calls["count"] == 1
    pd.testing.assert_frame_equal(out1, out2)

    p2 = SectorFeatureProvider(udm, cache_root=cache_root)
    out3 = p2.build_global_sector_summary_feature_frame(start_date="20260227", end_date="20260228", member_date="20260228")
    assert calls["count"] == 1
    pd.testing.assert_frame_equal(out1, out3)


class _MutableSectorUdm(_FakeUdm):
    """Keep one UDM identity while its local source contents change between runs."""

    def __init__(self) -> None:
        self.frames = {
            "member": super().load_sector_member(),
            "daily": super().load_sector_daily(),
            "index": super().load_sector_index(),
            "industry": super().load_sector_moneyflow_ind(),
            "concept": super().load_sector_moneyflow_cnt(),
        }
        # Both sources cover both codes, so a classification change has visible effects.
        extra_industry = self.frames["industry"].copy()
        extra_industry["ts_code"] = "885002.TI"
        extra_industry["net_amount"] = 900.0
        self.frames["industry"] = pd.concat([self.frames["industry"], extra_industry], ignore_index=True)
        extra_concept = self.frames["concept"].copy()
        extra_concept["ts_code"] = "885001.TI"
        extra_concept["net_amount"] = 400.0
        self.frames["concept"] = pd.concat([self.frames["concept"], extra_concept], ignore_index=True)
        self.failed_sources: set[str] = set()
        self.loads: dict[str, int] = {}

    def _load(self, source: str) -> pd.DataFrame:
        self.loads[source] = self.loads.get(source, 0) + 1
        if source in self.failed_sources:
            raise OSError("source unavailable")
        return self.frames[source].copy(deep=True)

    def load_sector_index(self, date: str | None = None) -> pd.DataFrame:
        return self._load("index")

    def load_sector_member(self, date: str | None = None) -> pd.DataFrame:
        _ = date
        return self._load("member")

    def load_sector_daily(
        self, *, ts_code: str | None = None, start_date: str | None = None, end_date: str | None = None
    ) -> pd.DataFrame:
        _ = ts_code, start_date, end_date
        return self._load("daily")

    def load_sector_moneyflow_ind(
        self, *, ts_code: str | None = None, start_date: str | None = None, end_date: str | None = None
    ) -> pd.DataFrame:
        _ = ts_code, start_date, end_date
        return self._load("industry")

    def load_sector_moneyflow_cnt(
        self, *, ts_code: str | None = None, start_date: str | None = None, end_date: str | None = None
    ) -> pd.DataFrame:
        _ = ts_code, start_date, end_date
        return self._load("concept")


@pytest.fixture
def mutable_sector_udm(monkeypatch: pytest.MonkeyPatch) -> _MutableSectorUdm:
    monkeypatch.setattr(sector_feature_provider_module, "load_sector_env_calibration_snapshot", lambda: {"calibration": {}})
    return _MutableSectorUdm()


def _build_cached_stock(provider: SectorFeatureProvider, *, start_date: str = "20260227") -> pd.DataFrame:
    return provider.build_stock_sector_feature_frame(
        con_code="000001.SZ", start_date=start_date, end_date="20260228", member_date="20260228"
    )


@pytest.mark.parametrize(
    ("source", "column", "replacement", "output_column", "expected"),
    [
        ("daily", "pct_change", 8.0, "sector_pct_change", 4.0),
        ("member", "con_code", "999999.SZ", "sector_count", 1.0),
        ("index", "type", "N", "concept_net_amount", 225.0),
        ("industry", "net_amount", 999.0, "industry_net_amount", 999.0),
        ("concept", "net_amount", 999.0, "concept_net_amount", 999.0),
    ],
)
def test_sector_cache_tracks_each_loaded_source_content(
    tmp_path: Path,
    mutable_sector_udm: _MutableSectorUdm,
    source: str,
    column: str,
    replacement: str | float,
    output_column: str,
    expected: float,
) -> None:
    udm = mutable_sector_udm
    cache_root = tmp_path / "shared"
    before = _build_cached_stock(SectorFeatureProvider(udm, cache_root=cache_root))
    udm.frames[source].loc[0, column] = replacement
    after = _build_cached_stock(SectorFeatureProvider(udm, cache_root=cache_root))
    day = pd.Timestamp("2026-02-27")
    assert _float_cell(after, day, output_column) == expected
    assert _float_cell(after, day, output_column) != _float_cell(before, day, output_column)
    fresh = _build_cached_stock(SectorFeatureProvider(udm, cache_root=tmp_path / "fresh"))
    pd.testing.assert_frame_equal(after, fresh)


@pytest.mark.parametrize("source", ["daily", "member", "index", "industry", "concept"])
@pytest.mark.parametrize("missing_kind", ["unavailable", "empty", "missing_column"])
def test_sector_cache_does_not_reuse_prior_inputs_when_current_source_is_missing(
    tmp_path: Path, mutable_sector_udm: _MutableSectorUdm, source: str, missing_kind: str
) -> None:
    udm = mutable_sector_udm
    cache_root = tmp_path / "shared"
    before = _build_cached_stock(SectorFeatureProvider(udm, cache_root=cache_root))
    original_source = udm.frames[source].copy(deep=True)
    if missing_kind == "unavailable":
        udm.failed_sources.add(source)
    elif missing_kind == "empty":
        udm.frames[source] = pd.DataFrame()
    else:
        required_column = {"daily": "ts_code", "member": "con_code", "index": "type", "industry": "ts_code", "concept": "ts_code"}
        udm.frames[source] = udm.frames[source].drop(columns=[required_column[source]])
    after = _build_cached_stock(SectorFeatureProvider(udm, cache_root=cache_root))
    fresh = _build_cached_stock(SectorFeatureProvider(udm, cache_root=tmp_path / "fresh"))
    pd.testing.assert_frame_equal(after, fresh)
    assert not after.equals(before)
    udm.failed_sources.clear()
    udm.frames[source] = original_source
    recovered = _build_cached_stock(SectorFeatureProvider(udm, cache_root=cache_root))
    pd.testing.assert_frame_equal(recovered, before)


def test_sector_calibration_change_invalidates_summary_and_stock_cache(
    tmp_path: Path, mutable_sector_udm: _MutableSectorUdm, monkeypatch: pytest.MonkeyPatch
) -> None:
    calibration = {"heat_strength_high": 0.2, "heat_strength_low": -0.2}
    loads = {"count": 0}

    def _snapshot() -> dict[str, object]:
        loads["count"] += 1
        return {"calibration": dict(calibration)}

    monkeypatch.setattr(sector_feature_provider_module, "load_sector_env_calibration_snapshot", _snapshot)
    cache_root = tmp_path / "shared"
    first = SectorFeatureProvider(mutable_sector_udm, cache_root=cache_root)
    before_stock = _build_cached_stock(first)
    before_summary = first.build_global_sector_summary_feature_frame(
        start_date="20260227", end_date="20260228", member_date="20260228"
    )
    assert loads["count"] == 1
    calibration["heat_strength_high"] = 0.8
    # One provider keeps the already prepared snapshot, including its calibration.
    pd.testing.assert_frame_equal(_build_cached_stock(first), before_stock)
    assert loads["count"] == 1
    second = SectorFeatureProvider(mutable_sector_udm, cache_root=cache_root)
    after_stock = _build_cached_stock(second)
    after_summary = second.build_global_sector_summary_feature_frame(
        start_date="20260227", end_date="20260228", member_date="20260228"
    )
    assert loads["count"] == 2
    day = pd.Timestamp("2026-02-27")
    for before, after in [(before_stock, after_stock), (before_summary, after_summary)]:
        assert _float_cell(before, day, "sector_heat_level_code") == 1.0
        assert _float_cell(after, day, "sector_heat_level_code") == 0.0


def test_sector_provider_freezes_same_range_but_refreshes_after_range_switch(
    tmp_path: Path, mutable_sector_udm: _MutableSectorUdm
) -> None:
    udm = mutable_sector_udm
    provider = SectorFeatureProvider(udm, cache_root=tmp_path / "cache")
    before = _build_cached_stock(provider)
    initial_loads = dict(udm.loads)
    udm.frames["daily"].loc[0, "pct_change"] = 8.0
    pd.testing.assert_frame_equal(_build_cached_stock(provider), before)
    assert udm.loads == initial_loads
    _build_cached_stock(provider, start_date="20260228")
    after = _build_cached_stock(provider)
    assert _float_cell(after, pd.Timestamp("2026-02-27"), "sector_pct_change") == 4.0
    assert udm.loads["daily"] == initial_loads["daily"] + 2


def test_sector_cached_frames_are_returned_as_independent_copies(
    tmp_path: Path, mutable_sector_udm: _MutableSectorUdm
) -> None:
    cache_root = tmp_path / "cache"
    provider = SectorFeatureProvider(mutable_sector_udm, cache_root=cache_root)
    first = _build_cached_stock(provider)
    expected = first.copy(deep=True)
    first.iloc[0, 0] = -999.0
    cached = _build_cached_stock(provider)
    pd.testing.assert_frame_equal(cached, expected)
    cached.iloc[0, 0] = -888.0
    pd.testing.assert_frame_equal(_build_cached_stock(provider), expected)
    second_provider = SectorFeatureProvider(mutable_sector_udm, cache_root=cache_root)
    from_disk = _build_cached_stock(second_provider)
    pd.testing.assert_frame_equal(from_disk, expected)
    from_disk.iloc[0, 0] = -777.0
    pd.testing.assert_frame_equal(_build_cached_stock(second_provider), expected)
    summary = provider.build_global_sector_summary_feature_frame(
        start_date="20260227", end_date="20260228", member_date="20260228"
    )
    expected_summary = summary.copy(deep=True)
    summary.iloc[0, 0] = -999.0
    pd.testing.assert_frame_equal(
        provider.build_global_sector_summary_feature_frame(
            start_date="20260227", end_date="20260228", member_date="20260228"
        ),
        expected_summary,
    )


def test_sector_feature_provider_member_snapshot_missing_does_not_use_latest() -> None:
    """契约语义（人话）：
    - 当按 member_date 取不到成员快照时，provider 应显式缺失；
    - 不得用最新 member 快照伪造历史/研究窗口的板块特征。
    """

    udm = _FakeUdmMemberFallback()
    p = SectorFeatureProvider(udm)

    stock_df = pd.DataFrame(
        [{"open": 1, "high": 1, "low": 1, "close": 1, "volume": 10}],
        index=pd.to_datetime(["2026-02-27"]),
    )
    out = p.attach_sector_features_to_stock_df(stock_df=stock_df, con_code="000001.SZ", member_date="20260227")
    diag = p.diagnostics()
    assert _float_cell(out, pd.Timestamp("2026-02-27"), "sector_count") == 0.0
    assert pd.isna(out.loc[pd.Timestamp("2026-02-27"), "sector_pct_change"])
    assert bool(diag.get("member_snapshot_fallback_used")) is False
    assert str(diag.get("member_snapshot_missing_reason") or "") == "sector_member_snapshot_missing_for_requested_date"


class _FakeUdmMemberEarliestAnchor:
    """模拟真实环境：请求日早于本地最早快照，只能锚定到最早版本。"""

    def load_sector_index(self, date: str | None = None) -> pd.DataFrame:
        return pd.DataFrame()

    def get_sector_member_snapshot_dates(self) -> list[str]:
        return ["20260301", "20260308"]

    def load_sector_member(self, date: str | None = None) -> pd.DataFrame:  # noqa: ANN001
        if date in ("20260301", None):
            return pd.DataFrame(
                [
                    {"ts_code": "885001.TI", "con_code": "000001.SZ"},
                    {"ts_code": "885002.TI", "con_code": "000001.SZ"},
                ]
            )
        return pd.DataFrame()

    def load_sector_member_earliest(self) -> pd.DataFrame:
        return self.load_sector_member("20260301")

    def load_sector_daily(  # noqa: ANN001
        self,
        *,
        ts_code: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> pd.DataFrame:
        _ = ts_code, start_date, end_date
        return pd.DataFrame(
            [
                {"ts_code": "885001.TI", "trade_date": "20260227", "pct_change": 2.0, "turnover_rate": 0.2, "vol": 10.0},
                {"ts_code": "885002.TI", "trade_date": "20260227", "pct_change": 0.0, "turnover_rate": 0.6, "vol": 20.0},
            ]
        )


def test_sector_feature_provider_does_not_anchor_to_future_earliest_snapshot_for_early_windows() -> None:
    udm = _FakeUdmMemberEarliestAnchor()
    p = SectorFeatureProvider(udm)

    stock_df = pd.DataFrame(
        [{"open": 1, "high": 1, "low": 1, "close": 1, "volume": 10}],
        index=pd.to_datetime(["2026-02-27"]),
    )
    out = p.attach_sector_features_to_stock_df(stock_df=stock_df, con_code="000001.SZ", member_date="20260227")
    diag = p.diagnostics()
    assert _float_cell(out, pd.Timestamp("2026-02-27"), "sector_count") == 0.0
    assert bool(diag.get("member_snapshot_earliest_anchor_used")) is False
    assert bool(diag.get("member_snapshot_fallback_used")) is False
    assert str(diag.get("member_snapshot_missing_reason") or "") == "sector_member_snapshot_not_covered_for_requested_date"
    assert str(diag.get("member_snapshot_effective_date") or "") == ""
    assert str(diag.get("member_snapshot_requested_date") or "") == "20260227"


def test_load_sector_env_calibration_snapshot_defaults_when_missing(tmp_path: Path) -> None:
    snapshot = load_sector_env_calibration_snapshot(last_path=tmp_path / "missing.json")
    assert bool(snapshot.get("ready")) is False
    assert str(snapshot.get("status") or "") == "default"
    assert str(snapshot.get("reason") or "") == "sector_env_model_last_missing"


def test_load_sector_env_calibration_snapshot_reads_latest_payload(tmp_path: Path) -> None:
    payload_path = tmp_path / "sector_env_model_last.json"
    payload_path.write_text(
        json.dumps(
            {
                "model_version_id": "sector_env_v1",
                "artifact_path": "runtime_data/sector_env_training_runs/sector_env_v1/manifest.json",
                "calibration": {"heat_strength_high": 0.3},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    snapshot = load_sector_env_calibration_snapshot(last_path=payload_path)
    assert bool(snapshot.get("ready")) is True
    assert str(snapshot.get("status") or "") == "ready"
    assert str(snapshot.get("model_version_id") or "") == "sector_env_v1"
    assert isinstance(snapshot.get("calibration"), dict)


def _write_sector_calibration(path: Path, *, high: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "model_version_id": f"sector_env_{high}",
                "calibration": {
                    "heat_strength_high": high,
                    "heat_strength_low": -0.2,
                    "nested": {"levels": [1, 2]},
                },
            }
        ),
        encoding="utf-8",
    )


def test_frozen_sector_calibration_owns_nested_values_and_only_matches_its_path(tmp_path: Path) -> None:
    path = tmp_path / "sector_env_model_last.json"
    other_path = tmp_path / "other.json"
    _write_sector_calibration(path, high=0.2)
    _write_sector_calibration(other_path, high=0.5)
    expected = load_sector_env_calibration_snapshot(last_path=path)
    with freeze_sector_env_calibration_snapshot(last_path=path):
        returned = load_sector_env_calibration_snapshot(last_path=path)
        calibration = returned["calibration"]
        assert isinstance(calibration, dict)
        nested = calibration["nested"]
        assert isinstance(nested, dict)
        levels = nested["levels"]
        assert isinstance(levels, list)
        levels.append(999)
        calibration["heat_strength_high"] = 999.0
        returned["status"] = "changed_by_caller"
        _write_sector_calibration(path, high=0.8)
        assert load_sector_env_calibration_snapshot(last_path=path) == expected
        assert load_sector_env_calibration_snapshot(last_path=path.parent / "." / path.name) == expected
        assert load_sector_env_calibration_snapshot(last_path=other_path)["model_version_id"] == "sector_env_0.5"
        _write_sector_calibration(other_path, high=0.7)
        assert load_sector_env_calibration_snapshot(last_path=other_path)["model_version_id"] == "sector_env_0.7"
    assert load_sector_env_calibration_snapshot(last_path=path)["model_version_id"] == "sector_env_0.8"


def test_nested_sector_calibration_scope_reuses_parent_snapshot_and_restores_it(tmp_path: Path) -> None:
    path = tmp_path / "sector_env_model_last.json"
    other_path = tmp_path / "other.json"
    _write_sector_calibration(path, high=0.2)
    _write_sector_calibration(other_path, high=0.5)
    expected = load_sector_env_calibration_snapshot(last_path=path)
    with freeze_sector_env_calibration_snapshot(last_path=path):
        _write_sector_calibration(path, high=0.8)
        with freeze_sector_env_calibration_snapshot(last_path=path):
            assert load_sector_env_calibration_snapshot(last_path=path) == expected
            with freeze_sector_env_calibration_snapshot(last_path=other_path):
                _write_sector_calibration(other_path, high=0.7)
                assert load_sector_env_calibration_snapshot(last_path=path) == expected
                assert load_sector_env_calibration_snapshot(last_path=other_path)["model_version_id"] == "sector_env_0.5"
            assert load_sector_env_calibration_snapshot(last_path=other_path)["model_version_id"] == "sector_env_0.7"
        assert load_sector_env_calibration_snapshot(last_path=path) == expected
    assert load_sector_env_calibration_snapshot(last_path=path)["model_version_id"] == "sector_env_0.8"


@pytest.mark.parametrize("failure", [RuntimeError, KeyboardInterrupt])
def test_sector_calibration_scope_releases_snapshot_on_failure(tmp_path: Path, failure: type[BaseException]) -> None:
    path = tmp_path / "sector_env_model_last.json"
    _write_sector_calibration(path, high=0.2)
    with pytest.raises(failure), freeze_sector_env_calibration_snapshot(last_path=path):
        _write_sector_calibration(path, high=0.8)
        assert load_sector_env_calibration_snapshot(last_path=path)["model_version_id"] == "sector_env_0.2"
        raise failure("interrupted")
    assert load_sector_env_calibration_snapshot(last_path=path)["model_version_id"] == "sector_env_0.8"
    with freeze_sector_env_calibration_snapshot(last_path=path):
        assert load_sector_env_calibration_snapshot(last_path=path)["model_version_id"] == "sector_env_0.8"


@pytest.mark.parametrize(
    ("contents", "expected_status", "reason_prefix"),
    [
        (None, "default", "sector_env_model_last_missing"),
        ("{broken", "error", "sector_env_model_last_read_failed:"),
        ("[]", "error", "sector_env_model_last_invalid_payload"),
        ('{"calibration": {}}', "default", "sector_env_calibration_missing"),
    ],
)
def test_sector_calibration_scope_preserves_missing_or_invalid_snapshot_semantics(
    tmp_path: Path, contents: str | None, expected_status: str, reason_prefix: str
) -> None:
    path = tmp_path / "sector_env_model_last.json"
    if contents is not None:
        path.write_text(contents, encoding="utf-8")
    expected = load_sector_env_calibration_snapshot(last_path=path)
    assert expected["status"] == expected_status
    assert str(expected["reason"]).startswith(reason_prefix)
    assert expected["ready"] is False
    with freeze_sector_env_calibration_snapshot(last_path=path):
        _write_sector_calibration(path, high=0.8)
        assert load_sector_env_calibration_snapshot(last_path=path) == expected
    recovered = load_sector_env_calibration_snapshot(last_path=path)
    assert recovered["status"] == "ready"
    assert recovered["ready"] is True
    assert recovered["model_version_id"] == "sector_env_0.8"


def test_sector_calibration_scope_is_shared_by_new_providers_and_range_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "runtime_data" / "sector_env_model_last.json"
    cache_root = tmp_path / "cache"
    _write_sector_calibration(path, high=0.2)
    udm = _FakeUdm()
    provider = SectorFeatureProvider(udm, cache_root=cache_root)
    day = pd.Timestamp("2026-02-27")
    with freeze_sector_env_calibration_snapshot():
        first = _build_cached_stock(provider)
        assert _float_cell(first, day, "sector_heat_level_code") == 1.0
        _write_sector_calibration(path, high=0.8)
        changed_range = _build_cached_stock(provider, start_date="20260226")
        assert _float_cell(changed_range, day, "sector_heat_level_code") == 1.0
        another = _build_cached_stock(SectorFeatureProvider(udm, cache_root=cache_root))
        pd.testing.assert_frame_equal(another, first)
        assert load_sector_env_calibration_snapshot(last_path=path)["model_version_id"] == "sector_env_0.2"
    after = _build_cached_stock(SectorFeatureProvider(udm, cache_root=cache_root))
    assert _float_cell(after, day, "sector_heat_level_code") == 0.0


@pytest.mark.parametrize(
    ("strength", "high", "low", "expected"),
    [
        (0.3, 0.3, -0.2, 1.0),
        (-0.2, 0.3, -0.2, -1.0),
        (0.1, 0.3, -0.2, 0.0),
        (0.5, 0.3, -0.2, 1.0),
        (-0.5, 0.3, -0.2, -1.0),
        (0.0, -0.1, 0.1, 1.0),
        (0.0, 0.0, 0.0, 1.0),
    ],
)
def test_sector_heat_encoder_preserves_threshold_boundaries_and_high_priority(
    strength: float, high: float, low: float, expected: float,
) -> None:
    assert encode_sector_heat_level(strength=strength, high_thr=high, low_thr=low) == expected


@pytest.mark.parametrize("strength", [float("nan"), float("inf"), float("-inf")])
def test_sector_heat_encoder_keeps_nonfinite_facts_missing(strength: float) -> None:
    assert math.isnan(encode_sector_heat_level(strength=strength, high_thr=0.3, low_thr=-0.2))


def test_frozen_rl_sector_calibration_binding_uses_manifest_without_reading_latest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    metadata = {
        "sector_features": {
            "calibration": {
                "binding_version": "frozen_heat_thresholds_v1",
                "calibration": {"heat_strength_high": 0.3, "heat_strength_low": -0.2},
            },
        },
    }

    def unexpected_latest_read(**_kwargs: object) -> dict[str, object]:
        raise AssertionError("frozen_rl_binding_must_not_read_latest")

    monkeypatch.setattr(sector_feature_provider_module, "load_sector_env_calibration_snapshot", unexpected_latest_read)
    expected = {
        "binding_version": "frozen_heat_thresholds_v1",
        "heat_strength_high": 0.3,
        "heat_strength_low": -0.2,
    }
    assert resolve_rl_sector_calibration_binding(metadata) == expected
    resolved = resolve_rl_sector_calibration_binding(metadata)
    resolved["heat_strength_high"] = 0.9
    assert resolve_rl_sector_calibration_binding(metadata) == expected


def test_frozen_rl_sector_binding_preserves_actual_zero_thresholds() -> None:
    assert resolve_rl_sector_calibration_binding({"sector_features": {"calibration": {
        "binding_version": "frozen_heat_thresholds_v1",
        "calibration": {"heat_strength_high": 0.0, "heat_strength_low": 0.0},
    }}}) == {"binding_version": "frozen_heat_thresholds_v1", "heat_strength_high": 0.0, "heat_strength_low": 0.0}


def test_bound_provider_preserves_zero_threshold_and_owns_override_for_cached_ranges(
    tmp_path: Path, mutable_sector_udm: _MutableSectorUdm, monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected_latest_read(**_kwargs: object) -> dict[str, object]:
        raise AssertionError("bound_provider_must_not_read_latest")

    monkeypatch.setattr(sector_feature_provider_module, "load_sector_env_calibration_snapshot", unexpected_latest_read)
    calibration = {"heat_strength_high": 0.0, "heat_strength_low": -0.2}
    cache_root = tmp_path / "shared_bound_cache"
    provider = SectorFeatureProvider(mutable_sector_udm, cache_root=cache_root, calibration=calibration)
    first = _build_cached_stock(provider)
    assert _float_cell(first, pd.Timestamp("2026-02-28"), "sector_heat_level_code") == 1.0
    calibration["heat_strength_high"] = 0.8
    switched_range = _build_cached_stock(provider, start_date="20260226")
    assert _float_cell(switched_range, pd.Timestamp("2026-02-28"), "sector_heat_level_code") == 1.0
    other = _build_cached_stock(SectorFeatureProvider(
        mutable_sector_udm, cache_root=cache_root, calibration=calibration,
    ))
    assert _float_cell(other, pd.Timestamp("2026-02-28"), "sector_heat_level_code") == 0.0
    assert _float_cell(other, pd.Timestamp("2026-02-27"), "sector_heat_level_code") == 0.0


@pytest.mark.parametrize(
    "binding",
    [
        {"binding_version": value, "calibration": {"heat_strength_high": 0.3, "heat_strength_low": -0.2}}
        for value in (0, False, None, "", [], {})
    ] + [
        {"binding_version": "unknown_v1", "calibration": {"heat_strength_high": 0.3, "heat_strength_low": -0.2}},
        {"binding_version": "frozen_heat_thresholds_v1"},
        {"binding_version": "frozen_heat_thresholds_v1", "calibration": None},
        {"binding_version": "frozen_heat_thresholds_v1", "calibration": []},
        {"binding_version": "frozen_heat_thresholds_v1", "calibration": {}},
        {"binding_version": "frozen_heat_thresholds_v1", "calibration": {"heat_strength_high": 0.3}},
        {"binding_version": "frozen_heat_thresholds_v1", "calibration": {"heat_strength_low": -0.2}},
        {"binding_version": "frozen_heat_thresholds_v1", "calibration": {"heat_strength_high": None, "heat_strength_low": -0.2}},
        {"binding_version": "frozen_heat_thresholds_v1", "calibration": {"heat_strength_high": True, "heat_strength_low": -0.2}},
        {"binding_version": "frozen_heat_thresholds_v1", "calibration": {"heat_strength_high": "invalid", "heat_strength_low": -0.2}},
        {"binding_version": "frozen_heat_thresholds_v1", "calibration": {"heat_strength_high": float("nan"), "heat_strength_low": -0.2}},
        {"binding_version": "frozen_heat_thresholds_v1", "calibration": {"heat_strength_high": 0.3, "heat_strength_low": float("inf")}},
    ],
)
def test_invalid_frozen_rl_sector_calibration_binding_fails_without_latest_fallback(
    binding: dict[str, object], monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected_latest_read(**_kwargs: object) -> dict[str, object]:
        raise AssertionError("invalid_frozen_rl_binding_must_not_read_latest")

    monkeypatch.setattr(sector_feature_provider_module, "load_sector_env_calibration_snapshot", unexpected_latest_read)
    with pytest.raises((TypeError, ValueError)):
        resolve_rl_sector_calibration_binding({"sector_features": {"calibration": binding}})


@pytest.mark.parametrize("metadata", [{}, {"sector_features": {"calibration": {"artifact_path": "retired_reference.json"}}}])
def test_legacy_rl_sector_calibration_binding_keeps_runtime_loader_and_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, metadata: dict[str, object],
) -> None:
    monkeypatch.chdir(tmp_path)
    path = tmp_path / "runtime_data" / "sector_env_model_last.json"
    path.parent.mkdir()
    expected = {"binding_version": "legacy_runtime_snapshot", "heat_strength_high": 0.2, "heat_strength_low": -0.2}
    assert resolve_rl_sector_calibration_binding(metadata) == expected
    _write_sector_calibration(path, high=0.3)
    expected["heat_strength_high"] = 0.3
    with freeze_sector_env_calibration_snapshot():
        assert resolve_rl_sector_calibration_binding(metadata) == expected
        _write_sector_calibration(path, high=0.8)
        assert resolve_rl_sector_calibration_binding(metadata) == expected
    expected["heat_strength_high"] = 0.8
    assert resolve_rl_sector_calibration_binding(metadata) == expected


def test_sector_feature_provider_cache_root_prefers_env_override(tmp_path: Path, monkeypatch) -> None:
    override_root = tmp_path / "sector_feature_provider_cache_root_env"
    monkeypatch.setenv(sector_feature_provider_module.SECTOR_FEATURE_PROVIDER_CACHE_ROOT_ENV, str(override_root))
    out = sector_feature_provider_module._get_sector_feature_provider_cache_dir("default")
    assert out == override_root / "default"
    assert not out.exists()


def test_sector_features_are_computed_when_cache_directory_cannot_be_created(tmp_path: Path) -> None:
    cache_file = tmp_path / "blocked"
    cache_file.write_text("cache path occupied", encoding="utf-8")
    expected = _build_cached_stock(SectorFeatureProvider(_FakeUdm(), cache_root=tmp_path / "cache"))

    provider = SectorFeatureProvider(_FakeUdm(), cache_root=cache_file)
    actual = _build_cached_stock(provider)

    assert not expected.empty
    pd.testing.assert_frame_equal(actual, expected)
    pd.testing.assert_frame_equal(_build_cached_stock(provider), expected)
    assert cache_file.read_text(encoding="utf-8") == "cache path occupied"


def test_sector_feature_provider_cache_root_fallback_stays_in_cache(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(sector_feature_provider_module.SECTOR_FEATURE_PROVIDER_CACHE_ROOT_ENV, raising=False)

    def _raise_path_manager_error() -> object:
        raise RuntimeError("path manager unavailable")

    monkeypatch.setattr(sector_feature_provider_module, "get_path_manager", _raise_path_manager_error)
    out = sector_feature_provider_module._resolve_sector_feature_provider_cache_root()

    assert out == Path("cache") / "sector_feature_provider"
    assert not (tmp_path / "runtime_data" / "cache").exists()
