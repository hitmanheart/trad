"""
文件路径：tests/unit/zservices/training/test_lgbm_training_runtime_logging.py
文件名：test_lgbm_training_runtime_logging.py
文件职责：验证 lgbm_training_runtime 的进度输出 helper 使用正式日志，而不是 print。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from zservices.training import lgbm_training_runtime as runtime_mod


def test_selection_snapshot_reader_ignores_legacy_cache_fallback(tmp_path: Path) -> None:
    from zservices.training.lgbm_training_runtime import _iter_selection_snapshot_paths

    runtime_dir = tmp_path / "runtime_data"
    runtime_history = runtime_dir / "stock_selection_history"
    cache_history = tmp_path / "cache" / "runtime_data" / "stock_selection_history"
    runtime_history.mkdir(parents=True)
    cache_history.mkdir(parents=True)
    canonical = runtime_history / "2026-08-12_stock_selection_by_trader.json"
    legacy_cache = cache_history / "2026-08-13_stock_selection_by_trader.json"
    canonical.write_text(json.dumps({"source": "runtime"}), encoding="utf-8")
    legacy_cache.write_text(json.dumps({"source": "cache"}), encoding="utf-8")

    assert _iter_selection_snapshot_paths(runtime_dir) == [canonical]


def test_emit_lgbm_ranker_progress_logs_json_payload(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    runtime_mod._emit_lgbm_ranker_progress(  # noqa: SLF001
        {"phase": "fit", "job_id": "job-1", "progress": 0.5}
    )

    assert '"job_id": "job-1"' in caplog.text
    assert "lgbm_ranker_progress" in caplog.text
