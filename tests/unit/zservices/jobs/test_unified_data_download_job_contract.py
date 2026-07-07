"""
文件路径：tests/unit/zservices/jobs/test_unified_data_download_job_contract.py
文件名：test_unified_data_download_job_contract.py
文件职责：验证 unified_data_download_job 的外层返回契约，不触发真实下载。
"""

from __future__ import annotations

from zservices.jobs import unified_data_download_job as job


def test_execute_daily_data_update_returns_no_gap_payload(monkeypatch) -> None:
    monkeypatch.setattr(job.audit_logger, "log", lambda **kwargs: None)
    monkeypatch.setattr(job, "_load_symbol_universe", lambda trace_id: (["000001.SZ"], ["000001.SH"]))
    monkeypatch.setattr(
        job,
        "_run_gap_analysis",
        lambda **kwargs: {
            "success": True,
            "summary": {
                "total_gaps": "0",
                "total_estimated_time_minutes": "0.0",
            },
            "analysis_results": {},
        },
    )

    result = job.execute_daily_data_update(trace_id="unit-test-trace")

    assert result["success"] is True
    assert result["analysis"]["summary"]["total_gaps"] == "0"
    assert result["download"] == {"message": "所有数据完整，无需下载"}
    assert isinstance(result["duration_minutes"], float)
    assert isinstance(result["timestamp"], str)
