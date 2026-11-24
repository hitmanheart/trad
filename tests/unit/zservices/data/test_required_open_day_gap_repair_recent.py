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


@pytest.mark.parametrize("previous_end_day", ["20260209", "2026-02-10", "20260211"])
@pytest.mark.parametrize(
    ("post_audit", "expected_status"),
    [("repaired", "success"), ("publish_error", "success"), ("still_missing", "partial"), ("error", "failed"), ("exception", "failed")],
)
def test_repair_required_open_day_snapshot_gaps_reports_verified_result(
    tmp_path, monkeypatch: pytest.MonkeyPatch, post_audit: str, expected_status: str, previous_end_day: str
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
                "generated_at": "2026-02-10T20:00:00Z",
                "summary": {"missing_required_total": 1},
                "datasets": [
                    {
                        "key": "stock_fundamental_snapshot",
                        "required_each_open_day": True,
                        "missing_tail_sample": ["20260210"],
                    }
                ],
            }
        if post_audit == "exception":
            raise OSError("coverage audit unavailable")
        if post_audit == "error":
            return {"status": "error", "error": "calendar SSOT unavailable"}
        remaining = ["20260210"] if post_audit == "still_missing" else []
        return {
            "status": "success",
            "generated_at": "2026-02-10T20:00:01Z",
            "summary": {"missing_required_total": len(remaining)},
            "datasets": [
                {
                    "key": "stock_fundamental_snapshot",
                    "required_each_open_day": True,
                    "missing_tail_sample": remaining,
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

    receipt_path = tmp_path / "runtime_data" / "required_open_day_snapshot_gap_repair_last.json"
    receipt_path.parent.mkdir()
    previous_receipt = json.dumps({"status": "success", "end_day": previous_end_day})
    receipt_path.write_text(previous_receipt, encoding="utf-8")
    if post_audit == "publish_error":
        def fail_replace(*args: object, **kwargs: object) -> None:
            raise OSError("receipt AtomicFileWriter failure")

        monkeypatch.setattr("zinfra.utils.atomic_file_writer.AtomicFileWriter.write_text", fail_replace)

    diag = svc.repair_recent_required_open_day_snapshot_gaps(
        end_date="2026-02-10",
        lookback_years=0.2,
        max_repair_days=5,
        force=False,
        write_alerts=False,
    )

    assert diag["status"] == expected_status
    assert diag["missing_required_total_before"] == 1
    assert ("stock_fundamental", "20260210", False) in core_calls
    if expected_status == "failed":
        assert diag["missing_required_total_after"] is None
        assert receipt_path.read_text(encoding="utf-8") == previous_receipt
    else:
        expected_missing = ["stock_fundamental_snapshot"] if expected_status == "partial" else []
        assert diag["missing_required_total_after"] == len(expected_missing)
        assert diag["missing_required_end_day_keys"] == expected_missing
        if previous_end_day == "20260211":
            from zservices.trading.promotion_evidence_service import _read_required_open_day_gap_repair_gate

            assert receipt_path.read_text(encoding="utf-8") == previous_receipt
            assert diag["ssot_write"]["status"] == "skipped_older_as_of"
            gate = _read_required_open_day_gap_repair_gate(path=receipt_path, offline_eval_window_end="2026-02-11")
            assert gate["window_end_matches"] and not gate["current_window_end_missing_required"]
        elif post_audit == "publish_error":
            assert receipt_path.read_text(encoding="utf-8") == previous_receipt
            assert diag["ssot_write"]["status"] == "failed" and not diag["ssot_write"]["ok"]
        else:
            persisted = json.loads(receipt_path.read_text(encoding="utf-8"))
            assert persisted == diag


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


def test_repair_required_open_day_snapshot_gaps_caps_days_without_dropping_datasets(
    tmp_path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("zservices.data.data_download_web_service.is_offline_mode", lambda: False)
    monkeypatch.setattr("zservices.data.data_download_web_service.write_alert_fact", lambda **_: None)

    expected_keys = {
        "adj_factor_snapshot",
        "cyq_perf_snapshot",
        "enhanced_moneyflow_snapshot",
        "fund_flow_snapshot",
        "index_daily_snapshot",
        "share_capital_snapshot",
        "stk_limit_snapshot",
        "stock_daily_snapshot",
        "stock_fundamental_snapshot",
        "suspend_snapshot",
        "ths_concept_moneyflow_snapshot",
        "ths_daily_snapshot",
        "ths_industry_moneyflow_snapshot",
    }
    older_gap = {
        "key": "suspend_snapshot",
        "required_each_open_day": True,
        "missing_tail_sample": ["20260311"],
    }
    calls = {"n": 0}

    def _audit_stub(*, end_day: str, lookback_years: float, write: bool, **kwargs: object):
        calls["n"] += 1
        datasets = [older_gap]
        if calls["n"] == 1:
            datasets = [
                {
                    "key": key,
                    "required_each_open_day": True,
                    "missing_tail_sample": ["20260311", "20260312"] if key == older_gap["key"] else ["20260312"],
                }
                for key in sorted(expected_keys)
            ]
        return {
            "status": "success",
            "summary": {"missing_required_total": len(expected_keys) + 1 if calls["n"] == 1 else 1},
            "datasets": datasets,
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
        max_repair_days=1,
        force=False,
        write_alerts=False,
    )

    assert diag["status"] == "success"
    assert diag["missing_required_total_after"] == 1
    assert diag["missing_required_end_day_keys"] == []
    assert len(diag["planned_repairs"]) == len(expected_keys)
    assert {row["dataset_key"] for row in diag["planned_repairs"]} == expected_keys
    assert len(core_calls) == len(expected_keys)
    assert {(day, force) for _, day, force in core_calls} == {("20260312", False)}
    assert core_calls[:2] == [
        ("stock_fundamental", "20260312", False),
        ("share_capital", "20260312", False),
    ]
