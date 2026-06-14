"""
文件路径：tests/unit/zservices/training/test_lgbm_training_runtime_logging.py
文件名：test_lgbm_training_runtime_logging.py
文件职责：验证 lgbm_training_runtime 的进度输出 helper 使用正式日志，而不是 print。
"""

from __future__ import annotations

import logging

import pytest

from zservices.training import lgbm_training_runtime as runtime_mod


def test_emit_lgbm_ranker_progress_logs_json_payload(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    runtime_mod._emit_lgbm_ranker_progress(  # noqa: SLF001
        {"phase": "fit", "job_id": "job-1", "progress": 0.5}
    )

    assert '"job_id": "job-1"' in caplog.text
    assert "lgbm_ranker_progress" in caplog.text
