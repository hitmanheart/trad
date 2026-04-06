"""
文件路径：tests/unit/zservices/sector/test_sector_validation_service.py
文件名：test_sector_validation_service.py
文件职责：验证 SectorEnv 验证服务的基础契约稳定，特别是 member 快照边界与分层摘要输出。
"""

from __future__ import annotations

import pandas as pd

from zservices.sector.sector_validation_service import (
    SectorValidationConfig,
    generate_sector_env_validation_report,
)


class _FakeProviderProxyWindow:
    def __init__(self, _udm) -> None:  # noqa: ANN001
        self._diag = {
            "member_snapshot_requested_date": "20260406",
            "member_snapshot_effective_date": "20260405",
            "member_snapshot_fallback_used": False,
            "member_snapshot_earliest_anchor_used": False,
        }

    def build_global_sector_summary_feature_frame(self, *, start_date: str, end_date: str, member_date: str | None = None) -> pd.DataFrame:  # noqa: ARG002
        index = pd.date_range("2026-01-01", periods=140, freq="D")
        strength = pd.Series([((i % 11) - 5) / 10 for i in range(len(index))], index=index)
        breadth = pd.Series([0.3 + (i % 7) * 0.06 for i in range(len(index))], index=index)
        concentration = pd.Series([0.15 + (i % 5) * 0.04 for i in range(len(index))], index=index)
        money_ind = pd.Series([(-0.3 + (i % 9) * 0.08) for i in range(len(index))], index=index)
        money_cnt = pd.Series([(-0.25 + (i % 10) * 0.07) for i in range(len(index))], index=index)
        return pd.DataFrame(
            {
                "sector_heat_level_code": strength.map(lambda x: 1.0 if x > 0.15 else (-1.0 if x < -0.15 else 0.0)),
                "sector_heat_strength": strength,
                "sector_heat_persistence": strength.rolling(5, min_periods=1).mean(),
                "sector_breadth_ratio": breadth.clip(0.0, 1.0),
                "sector_concentration_hhi": concentration.clip(0.0, 1.0),
                "industry_moneyflow_strength": money_ind.clip(-1.0, 1.0),
                "concept_moneyflow_strength": money_cnt.clip(-1.0, 1.0),
            }
        )

    def diagnostics(self) -> dict[str, object]:
        return dict(self._diag)


class _FakeProviderReady(_FakeProviderProxyWindow):
    def __init__(self, _udm) -> None:  # noqa: ANN001
        super().__init__(_udm)
        self._diag = {
            "member_snapshot_requested_date": "20260406",
            "member_snapshot_effective_date": "20260101",
            "member_snapshot_fallback_used": False,
            "member_snapshot_earliest_anchor_used": False,
        }


def test_sector_env_validation_marks_proxy_window_as_research_only(monkeypatch) -> None:
    import zservices.sector.sector_validation_service as svc

    monkeypatch.setattr(svc, "SectorFeatureProvider", _FakeProviderProxyWindow)
    monkeypatch.setattr(
        svc,
        "load_sector_env_calibration_snapshot",
        lambda: {"ready": True, "model_version_id": "sector_env_v1", "source": "runtime_data/sector_env_model_last.json"},
    )
    monkeypatch.setattr(
        svc,
        "get_local_unified_data_manager",
        lambda: type("Udm", (), {"get_sector_member_snapshot_dates": staticmethod(lambda: ["20260301", "20260308", "20260405"])})(),
    )

    out = generate_sector_env_validation_report(
        window_days=365,
        as_of_date="2026-04-06",
        write=False,
        config=SectorValidationConfig(min_rows_for_governed_reference=120, min_feature_non_null_rate=0.9),
    )
    summary = out.get("summary") or {}
    assert out.get("status") == "research_only"
    assert summary.get("member_snapshot_proxy_window_used") is True
    assert summary.get("member_snapshot_date_count") == 3
    assert summary.get("historical_member_backfill_feasible") is False
    assert summary.get("ready_for_governed_reference") is False
    assert summary.get("claim_boundary") == "research_only_member_snapshot_proxy"
    assert isinstance(out.get("feature_checks"), dict)
    assert "sector_heat_strength" in out["feature_checks"]


def test_sector_env_validation_can_mark_ready_when_boundary_is_clean(monkeypatch) -> None:
    import zservices.sector.sector_validation_service as svc

    monkeypatch.setattr(svc, "SectorFeatureProvider", _FakeProviderReady)
    monkeypatch.setattr(
        svc,
        "load_sector_env_calibration_snapshot",
        lambda: {"ready": True, "model_version_id": "sector_env_v1", "source": "runtime_data/sector_env_model_last.json"},
    )
    monkeypatch.setattr(
        svc,
        "get_local_unified_data_manager",
        lambda: type("Udm", (), {"get_sector_member_snapshot_dates": staticmethod(lambda: ["20260101", "20260301", "20260405"])})(),
    )

    out = generate_sector_env_validation_report(
        window_days=120,
        as_of_date="2026-04-06",
        write=False,
        config=SectorValidationConfig(min_rows_for_governed_reference=100, min_feature_non_null_rate=0.8),
    )
    summary = out.get("summary") or {}
    assert out.get("status") == "ok"
    assert summary.get("member_snapshot_proxy_window_used") is False
    assert summary.get("governed_reference_candidate_rows") >= 100
    assert summary.get("ready_for_governed_reference") is True
    assert summary.get("claim_boundary") == "governed_reference_ready"
