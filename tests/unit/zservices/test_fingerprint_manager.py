"""
文件路径：tests/unit/zservices/test_fingerprint_manager.py
文件名：test_fingerprint_manager.py
文件职责：验证 FingerprintManager 在缓存读写异常路径下使用正式日志，并保持主流程不抛错。
"""

from __future__ import annotations

import builtins
import logging
from pathlib import Path

import pytest

from zservices.events import fingerprint_manager as mod


def test_save_cache_logs_warning_when_persist_fails(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    manager = mod.FingerprintManager(cache_file=str(tmp_path / "cache" / "fp.json"))

    def _raise(*args, **kwargs):  # noqa: ANN002, ANN003
        raise OSError("disk full")

    monkeypatch.setattr(builtins, "open", _raise)
    caplog.set_level(logging.WARNING)

    manager.save_cache()

    assert "Failed to save fingerprint cache: disk full" in caplog.text


def test_load_cache_logs_warning_when_payload_is_invalid(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    cache_file = tmp_path / "fingerprint_cache.json"
    cache_file.write_text("{bad json", encoding="utf-8")
    caplog.set_level(logging.WARNING)

    mod.FingerprintManager(cache_file=str(cache_file))

    assert "Failed to load fingerprint cache:" in caplog.text
