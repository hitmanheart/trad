"""
文件路径：tests/unit/zservices/jobs/test_scheduler_settings_service.py
文件名：test_scheduler_settings_service.py
文件职责：验证 scheduler settings 读写契约，避免调度开关配置退回宽泛 Any 或写入正式 runtime_data。
"""

from __future__ import annotations

import json

import pytest

from zservices.jobs.data_update_scheduler import scheduler_settings_service as svc


def test_load_scheduler_settings_defaults_when_file_missing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(svc, "SETTINGS_PATH", tmp_path / "settings.json")

    assert svc.load_scheduler_settings() == {"enable_daily_scheduler": True}
    assert svc.is_daily_scheduler_enabled() is True


def test_update_scheduler_settings_writes_typed_payload(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    settings_path = tmp_path / "settings.json"
    monkeypatch.setattr(svc, "SETTINGS_PATH", settings_path)

    updated = svc.update_scheduler_settings(False)

    assert updated == {"enable_daily_scheduler": False}
    assert json.loads(settings_path.read_text(encoding="utf-8")) == {
        "enable_daily_scheduler": False
    }
    assert svc.is_daily_scheduler_enabled() is False
