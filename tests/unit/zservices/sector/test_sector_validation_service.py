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
        persistence_3d = strength.rolling(3, min_periods=1).mean()
        persistence_5d = strength.rolling(5, min_periods=1).mean()
        persistence_7d = strength.rolling(7, min_periods=3).mean().fillna(0.0)
        persistence_10d = strength.rolling(10, min_periods=5).mean().fillna(0.0)
        persistence_20d = strength.rolling(20, min_periods=10).mean().fillna(0.0)
        signal_3d = persistence_3d.map(lambda x: 1.0 if x >= 0.2 else (-1.0 if x <= -0.2 else 0.0))
        signal_5d = persistence_5d.map(lambda x: 1.0 if x >= 0.2 else (-1.0 if x <= -0.2 else 0.0))
        signal_7d = persistence_7d.map(lambda x: 1.0 if x >= 0.2 else (-1.0 if x <= -0.2 else 0.0))
        signal_10d = persistence_10d.map(lambda x: 1.0 if x >= 0.2 else (-1.0 if x <= -0.2 else 0.0))
        signal_20d = persistence_20d.map(lambda x: 1.0 if x >= 0.2 else (-1.0 if x <= -0.2 else 0.0))
        resonance_score = 0.10 * signal_3d + 0.20 * signal_5d + 0.20 * signal_7d + 0.25 * signal_10d + 0.25 * signal_20d
        return pd.DataFrame(
            {
                "sector_heat_level_code": strength.map(lambda x: 1.0 if x > 0.15 else (-1.0 if x < -0.15 else 0.0)),
                "sector_heat_strength": strength,
                "sector_heat_persistence": persistence_5d,
                "sector_heat_persistence_3d": persistence_3d,
                "sector_heat_persistence_7d": persistence_7d,
                "sector_heat_persistence_10d": persistence_10d,
                "sector_heat_persistence_20d": persistence_20d,
                "sector_heat_3d_signal": signal_3d,
                "sector_heat_5d_signal": signal_5d,
                "sector_heat_7d_signal": signal_7d,
                "sector_heat_10d_signal": signal_10d,
                "sector_heat_20d_signal": signal_20d,
                "sector_heat_resonance_score": resonance_score,
                "sector_heat_resonance_level_code": resonance_score.map(lambda x: 1.0 if x >= 0.4 else (-1.0 if x <= -0.4 else 0.0)),
                "sector_heat_trend_phase_code": pd.Series([0.0] * len(index), index=index),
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


class _FakeUdmSnapshotOnly:
    @staticmethod
    def get_sector_member_snapshot_dates() -> list[str]:
        return ["20260301", "20260308", "20260405"]

    @staticmethod
    def load_sector_member(date: str | None = None) -> pd.DataFrame:  # noqa: ARG004
        return pd.DataFrame({"ts_code": ["881001.TI"], "con_code": ["000001.SZ"], "con_name": ["平安银行"]})

    @staticmethod
    def load_sector_member_earliest() -> pd.DataFrame:
        return _FakeUdmSnapshotOnly.load_sector_member(date="20260301")


class _FakeUdmEffectiveDates(_FakeUdmSnapshotOnly):
    @staticmethod
    def get_sector_member_snapshot_dates() -> list[str]:
        return ["20260101", "20260301", "20260405"]

    @staticmethod
    def load_sector_member(date: str | None = None) -> pd.DataFrame:  # noqa: ARG004
        return pd.DataFrame(
            {
                "ts_code": ["881001.TI"],
                "con_code": ["000001.SZ"],
                "con_name": ["平安银行"],
                "in_date": ["20200101"],
                "out_date": [""],
            }
        )


def test_sector_env_validation_marks_proxy_window_as_research_only(monkeypatch) -> None:
    import zservices.sector.sector_validation_service as svc

    monkeypatch.setattr(svc, "SectorFeatureProvider", _FakeProviderProxyWindow)
    monkeypatch.setattr(
        svc,
        "load_sector_env_calibration_snapshot",
        lambda: {"ready": True, "model_version_id": "sector_env_v1", "source": "runtime_data/sector_env_model_last.json"},
    )
    monkeypatch.setattr(svc, "get_local_unified_data_manager", _FakeUdmSnapshotOnly)

    out = generate_sector_env_validation_report(
        window_days=365,
        as_of_date="2026-04-06",
        write=False,
        config=SectorValidationConfig(min_rows_for_governed_reference=120, min_feature_non_null_rate=0.9),
    )
    summary = out.get("summary") or {}
    assert isinstance(summary, dict)
    assert out.get("status") == "research_only"
    assert summary.get("member_snapshot_proxy_window_used") is True
    assert summary.get("member_snapshot_date_count") == 3
    assert summary.get("historical_member_backfill_feasible") is False
    member_history_audit = summary.get("member_history_audit") or {}
    assert isinstance(member_history_audit, dict)
    assert member_history_audit.get("historical_member_backfill_feasible") is False
    assert member_history_audit.get("partial_snapshot_replay_feasible") is True
    assert member_history_audit.get("historical_member_backfill_reason") == "membership_effective_dates_missing_snapshot_archive_only"
    member_must_not_read_as = member_history_audit.get("must_not_read_as")
    assert isinstance(member_must_not_read_as, list)
    assert "rl_observation_input" in member_must_not_read_as
    assert summary.get("ready_for_governed_reference") is False
    assert summary.get("claim_boundary") == "research_only_member_snapshot_proxy"
    feature_checks = out.get("feature_checks")
    assert isinstance(feature_checks, dict)
    assert "sector_heat_strength" in feature_checks
    resonance = out.get("resonance_shadow_summary") or {}
    assert isinstance(resonance, dict)
    assert resonance.get("status") == "ready"
    assert resonance.get("no_behavior_change") is True
    resonance_must_not_read_as = resonance.get("must_not_read_as")
    assert isinstance(resonance_must_not_read_as, list)
    assert "rl_observation_input" in resonance_must_not_read_as
    assert "sector_heat_level_code_replacement" not in resonance_must_not_read_as
    resonance_switch_counts = resonance.get("switch_counts")
    assert isinstance(resonance_switch_counts, dict)
    assert "sector_heat_level_code" not in resonance_switch_counts
    resonance_latest = resonance.get("latest")
    assert isinstance(resonance_latest, dict)
    assert "sector_heat_level_code" not in resonance_latest


def test_sector_env_validation_can_mark_ready_when_boundary_is_clean(monkeypatch) -> None:
    import zservices.sector.sector_validation_service as svc

    monkeypatch.setattr(svc, "SectorFeatureProvider", _FakeProviderReady)
    monkeypatch.setattr(
        svc,
        "load_sector_env_calibration_snapshot",
        lambda: {"ready": True, "model_version_id": "sector_env_v1", "source": "runtime_data/sector_env_model_last.json"},
    )
    monkeypatch.setattr(svc, "get_local_unified_data_manager", _FakeUdmEffectiveDates)

    out = generate_sector_env_validation_report(
        window_days=120,
        as_of_date="2026-04-06",
        write=False,
        config=SectorValidationConfig(min_rows_for_governed_reference=100, min_feature_non_null_rate=0.8),
    )
    summary = out.get("summary") or {}
    assert isinstance(summary, dict)
    assert out.get("status") == "ok"
    assert summary.get("member_snapshot_proxy_window_used") is False
    governed_reference_candidate_rows = summary.get("governed_reference_candidate_rows")
    assert isinstance(governed_reference_candidate_rows, int)
    assert governed_reference_candidate_rows >= 100
    member_history_audit = summary.get("member_history_audit") or {}
    assert isinstance(member_history_audit, dict)
    assert member_history_audit.get("historical_member_backfill_feasible") is True
    assert member_history_audit.get("pre_snapshot_history_governed_safe") is True
    membership_effective_date_columns = member_history_audit.get("membership_effective_date_columns")
    assert isinstance(membership_effective_date_columns, list)
    assert "in_date" in membership_effective_date_columns
    assert summary.get("ready_for_governed_reference") is True
    assert summary.get("claim_boundary") == "governed_reference_ready"
    resonance = out.get("resonance_shadow_summary") or {}
    assert isinstance(resonance, dict)
    assert resonance.get("formal_consumers_changed") is False
    resonance_switch_counts = resonance.get("switch_counts")
    assert isinstance(resonance_switch_counts, dict)
    assert "sector_heat_resonance_level_code" in resonance_switch_counts
    assert "sector_heat_level_code" not in resonance_switch_counts
