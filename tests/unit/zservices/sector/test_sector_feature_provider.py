"""
文件路径：tests/unit/zservices/sector/test_sector_feature_provider.py
文件职责：
- 单测：SectorFeatureProvider 能从 UDM 的 ths_member + ths_daily 推导出股票的板块聚合特征；
- 约束：只测"计算口径"，不依赖真实落盘文件。
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

import zservices.sector.sector_feature_provider as sector_feature_provider_module
from zservices.sector.sector_feature_provider import (
    SectorFeatureProvider,
    load_sector_env_calibration_snapshot,
)


def _float_cell(frame: pd.DataFrame, index: pd.Timestamp, column: str) -> float:
    value = frame.loc[index, column]
    assert isinstance(value, (int, float))
    return float(value)


class _FakeUdm:
    def load_sector_index(self) -> pd.DataFrame:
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

    def load_sector_index(self) -> pd.DataFrame:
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

    def _wrapped(*, daily_df, industry_moneyflow_df, concept_moneyflow_df):  # noqa: ANN001
        calls["count"] += 1
        return original(
            daily_df=daily_df,
            industry_moneyflow_df=industry_moneyflow_df,
            concept_moneyflow_df=concept_moneyflow_df,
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

    def _wrapped(*, daily_df, industry_moneyflow_df, concept_moneyflow_df):  # noqa: ANN001
        calls["count"] += 1
        return original(
            daily_df=daily_df,
            industry_moneyflow_df=industry_moneyflow_df,
            concept_moneyflow_df=concept_moneyflow_df,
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

    def load_sector_index(self) -> pd.DataFrame:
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


def test_sector_feature_provider_cache_root_prefers_env_override(tmp_path: Path, monkeypatch) -> None:
    override_root = tmp_path / "sector_feature_provider_cache_root_env"
    monkeypatch.setenv(sector_feature_provider_module.SECTOR_FEATURE_PROVIDER_CACHE_ROOT_ENV, str(override_root))
    out = sector_feature_provider_module._get_sector_feature_provider_cache_dir("default")
    assert out == override_root / "default"
    assert out.exists()


def test_sector_feature_provider_cache_root_fallback_stays_in_cache(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(sector_feature_provider_module.SECTOR_FEATURE_PROVIDER_CACHE_ROOT_ENV, raising=False)

    def _raise_path_manager_error() -> object:
        raise RuntimeError("path manager unavailable")

    monkeypatch.setattr(sector_feature_provider_module, "get_path_manager", _raise_path_manager_error)
    out = sector_feature_provider_module._resolve_sector_feature_provider_cache_root()

    assert out == Path("cache") / "sector_feature_provider"
    assert not (tmp_path / "runtime_data" / "cache").exists()
