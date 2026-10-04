"""
文件路径：tests/unit/zservices/data/test_required_open_day_gap_repair_recent.py
文件名：test_required_open_day_gap_repair_recent.py
文件职责：验证"required_each_open_day 数据集尾端缺口"基于 raw_snapshot_coverage_audit 的自动补齐逻辑。

约束：
- 缺口判定复用 raw_snapshot_coverage_audit_service（不再造扫描器）；
- 补齐复用 UnifiedDataDownloadCore.download_date_snapshot（不改落盘口径）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import pytest


@dataclass
class _DummyStatus:
    value: str


@dataclass
class _DummyResult:
    status: _DummyStatus
    error_message: str | None = None
    metadata: dict | None = None


@pytest.fixture(autouse=True)
def _stub_gap_analysis_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "zservices.data.gap_analysis_service.get_gap_analysis_service",
        lambda: object(),
    )


def test_repair_required_open_day_snapshot_gaps_repairs_tail_missing_day(
    tmp_path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zservices.data.data_download_web_service.is_offline_mode", lambda: False)
    monkeypatch.setattr("zservices.data.data_download_web_service.write_alert_fact", lambda **_: None)

    # Stub the audit generator: first call reports missing, second call reports fixed.
    calls = {"n": 0}

    def _audit_stub(*, end_day: str, lookback_years: float, write: bool, **kwargs: object):  # noqa: ARG001
        calls["n"] += 1
        if calls["n"] == 1:
            return {
                "status": "success",
                "generated_at": "2026-02-16T00:00:00Z",
                "summary": {"missing_required_total": 1},
                "datasets": [
                    {
                        "key": "stock_fundamental_snapshot",
                        "required_each_open_day": True,
                        "missing_tail_sample": ["20260210"],
                    }
                ],
            }
        return {
            "status": "success",
            "generated_at": "2026-02-16T00:00:01Z",
            "summary": {"missing_required_total": 0},
            "datasets": [
                {
                    "key": "stock_fundamental_snapshot",
                    "required_each_open_day": True,
                    "missing_tail_sample": [],
                }
            ],
        }

    monkeypatch.setattr(
        "zservices.preflight.raw_snapshot_coverage_audit_service.generate_raw_snapshot_coverage_audit_report",
        _audit_stub,
        raising=True,
    )

    core_calls: list[tuple[str, str, bool]] = []

    class _DummyCore:  # noqa: D401 - tiny stub
        def __init__(self, **kwargs: object):  # noqa: ARG002 - injected dependency contract
            pass

        def download_date_snapshot(self, data_type, *, trade_date: str, force: bool, expected_symbols=None):  # noqa: ARG002 - stub
            core_calls.append((str(getattr(data_type, "value", data_type)), str(trade_date), bool(force)))
            return _DummyResult(status=_DummyStatus("success"), metadata={"relative_path": "x"})

        def convert_date_snapshot_to_symbol_store(self, data_type, *, trade_date: str):  # noqa: ARG002 - stub
            # We only assert that the method is invoked; conversion semantics are tested elsewhere.
            core_calls.append((f"convert:{str(getattr(data_type, 'value', data_type))}", str(trade_date), False))
            return {"status": "skipped", "reason": "not_dual_storage"}

    monkeypatch.setattr(
        "zservices.data.core.unified_download_core.UnifiedDataDownloadCore",
        _DummyCore,
        raising=True,
    )

    from zservices.data.data_download_web_service import DataDownloadWebService

    svc = DataDownloadWebService.__new__(DataDownloadWebService)

    diag = svc.repair_recent_required_open_day_snapshot_gaps(
        end_date="2026-02-15",
        lookback_years=0.2,
        max_repair_days=5,
        force=False,
        write_alerts=False,
    )

    assert diag["status"] == "success"
    missing_before = diag.get("missing_required_total_before") or 0
    missing_after = diag.get("missing_required_total_after") or 0
    assert isinstance(missing_before, (str, int, float))
    assert isinstance(missing_after, (str, int, float))
    assert int(missing_before) == 1
    assert int(missing_after) == 0
    assert diag.get("missing_required_end_day_keys") == []
    assert ("stock_fundamental", "20260210", False) in core_calls
    assert diag["ssot_write"]["ok"] is True
    persisted = json.loads((tmp_path / "runtime_data" / "required_open_day_snapshot_gap_repair_last.json").read_text())
    assert persisted["ssot_write"]["ok"] is True


def test_repair_required_open_day_snapshot_gaps_offline_mode_skips(
    tmp_path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zservices.data.data_download_web_service.is_offline_mode", lambda: True)
    monkeypatch.setattr("zservices.data.data_download_web_service.write_alert_fact", lambda **_: None)

    def _audit_stub(*, end_day: str, lookback_years: float, write: bool, **kwargs: object):  # noqa: ARG001
        return {
            "status": "success",
            "generated_at": "2026-02-16T00:00:00Z",
            "summary": {"missing_required_total": 1},
            "datasets": [
                {
                    "key": "stock_fundamental_snapshot",
                    "required_each_open_day": True,
                    "missing_tail_sample": ["20260210"],
                }
            ],
        }

    monkeypatch.setattr(
        "zservices.preflight.raw_snapshot_coverage_audit_service.generate_raw_snapshot_coverage_audit_report",
        _audit_stub,
        raising=True,
    )

    from zservices.data.data_download_web_service import DataDownloadWebService

    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    diag = svc.repair_recent_required_open_day_snapshot_gaps(
        end_date="2026-02-15",
        lookback_years=0.2,
        max_repair_days=5,
        force=False,
        write_alerts=False,
    )

    assert diag["status"] == "skipped"
    assert diag["offline_mode"] is True


def test_repair_required_open_day_snapshot_gaps_supports_ths_and_tradability_snapshots(
    tmp_path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zservices.data.data_download_web_service.is_offline_mode", lambda: False)
    monkeypatch.setattr("zservices.data.data_download_web_service.write_alert_fact", lambda **_: None)

    calls = {"n": 0}

    def _audit_stub(*, end_day: str, lookback_years: float, write: bool, **kwargs: object):  # noqa: ARG001
        calls["n"] += 1
        if calls["n"] == 1:
            return {
                "status": "success",
                "generated_at": "2026-03-13T00:00:00Z",
                "summary": {"missing_required_total": 6},
                "datasets": [
                    {"key": "ths_daily_snapshot", "required_each_open_day": True, "missing_tail_sample": ["20260312"]},
                    {"key": "ths_industry_moneyflow_snapshot", "required_each_open_day": True, "missing_tail_sample": ["20260312"]},
                    {"key": "ths_concept_moneyflow_snapshot", "required_each_open_day": True, "missing_tail_sample": ["20260312"]},
                    {"key": "stk_limit_snapshot", "required_each_open_day": True, "missing_tail_sample": ["20260312"]},
                    {"key": "suspend_snapshot", "required_each_open_day": True, "missing_tail_sample": ["20260312"]},
                    {"key": "adj_factor_snapshot", "required_each_open_day": True, "missing_tail_sample": ["20260312"]},
                    {"key": "cyq_perf_snapshot", "required_each_open_day": True, "missing_tail_sample": ["20260312"]},
                ],
            }
        return {
            "status": "success",
            "generated_at": "2026-03-13T00:00:05Z",
            "summary": {"missing_required_total": 0},
            "datasets": [],
        }

    monkeypatch.setattr(
        "zservices.preflight.raw_snapshot_coverage_audit_service.generate_raw_snapshot_coverage_audit_report",
        _audit_stub,
        raising=True,
    )

    core_calls: list[tuple[str, str, bool]] = []

    class _DummyCore:
        def __init__(self, **kwargs: object):  # noqa: ARG002 - injected dependency contract
            pass

        def download_date_snapshot(self, data_type, *, trade_date: str, force: bool, expected_symbols=None):
            core_calls.append((str(getattr(data_type, "value", data_type)), str(trade_date), bool(force)))
            return _DummyResult(status=_DummyStatus("success"), metadata={"relative_path": "x"})

        def convert_date_snapshot_to_symbol_store(self, data_type, *, trade_date: str):
            core_calls.append((f"convert:{str(getattr(data_type, 'value', data_type))}", str(trade_date), False))
            return {"status": "skipped", "reason": "not_dual_storage"}

    monkeypatch.setattr(
        "zservices.data.core.unified_download_core.UnifiedDataDownloadCore",
        _DummyCore,
        raising=True,
    )

    from zservices.data.data_download_web_service import DataDownloadWebService

    svc = DataDownloadWebService.__new__(DataDownloadWebService)
    diag = svc.repair_recent_required_open_day_snapshot_gaps(
        end_date="2026-03-12",
        lookback_years=0.2,
        max_repair_days=5,
        force=False,
        write_alerts=False,
    )

    assert diag["status"] == "success"
    assert ("ths_daily", "20260312", False) in core_calls
    assert ("moneyflow_ind_ths", "20260312", False) in core_calls
    assert ("moneyflow_cnt_ths", "20260312", False) in core_calls
    assert ("stk_limit", "20260312", False) in core_calls
    assert ("suspend", "20260312", False) in core_calls
    assert ("adj_factor", "20260312", False) in core_calls
    assert ("cyq_perf", "20260312", False) in core_calls
