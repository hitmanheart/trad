"""
文件路径：tests/unit/zservices/test_settings_and_session_type_boundaries.py
文件名：test_settings_and_session_type_boundaries.py
主要功能/职责：覆盖 zservices 配置与会话 JSON-like payload 类型边界。
"""

from __future__ import annotations

import zservices.settings as settings_module
from zcore.domain.session import TradingSession
from zservices.settings import (
    UnifiedSettings,
    build_unified_settings,
    clear_configured_settings_for_tests,
    configure_settings,
)


def test_unified_settings_as_dict_returns_json_like_payload() -> None:
    settings = UnifiedSettings(
        log_level="DEBUG",
        mongodb={"host": "localhost", "port": 27017},
        redis={"enabled": True},
    )

    payload = settings.as_dict()

    assert payload["log_level"] == "DEBUG"
    assert payload["mongodb"] == {"host": "localhost", "port": 27017}
    assert payload["redis"] == {"enabled": True}


def test_settings_proxy_uses_explicitly_configured_container_instance(monkeypatch) -> None:
    clear_configured_settings_for_tests()
    calls = {"count": 0}

    class _ConfigManager:
        def get_config(self) -> dict[str, object]:
            calls["count"] += 1
            return {"log_level": "DEBUG", "mongodb": {"host": "localhost"}}

    monkeypatch.setattr(settings_module, "unified_config_manager", _ConfigManager())

    try:
        assert calls["count"] == 0
        configured = build_unified_settings()
        configure_settings(configured)
        assert settings_module.settings.log_level == "DEBUG"
        assert settings_module.get_settings() is configured
        assert calls["count"] == 1
    finally:
        clear_configured_settings_for_tests()


def test_explicit_settings_reconfiguration_replaces_compatibility_facade(monkeypatch) -> None:
    clear_configured_settings_for_tests()
    payloads = [
        {"log_level": "INFO"},
        {"log_level": "WARNING"},
    ]

    class _ConfigManager:
        def get_config(self) -> dict[str, object]:
            return dict(payloads.pop(0))

    monkeypatch.setattr(settings_module, "unified_config_manager", _ConfigManager())

    try:
        configure_settings(build_unified_settings())
        assert settings_module.get_settings().log_level == "INFO"
        configure_settings(build_unified_settings())
        assert settings_module.get_settings().log_level == "WARNING"
    finally:
        clear_configured_settings_for_tests()


def test_trading_session_to_dict_preserves_parameters_results_and_logs() -> None:
    session = TradingSession(session_id="session-test", symbol="000001.SZ")
    session.results["status"] = "ok"
    session.add_log("created")
    session.complete(success=True)

    payload = session.to_dict()

    assert payload["session_id"] == "session-test"
    assert payload["status"] == "completed"
    assert payload["parameters"] == {"symbol": "000001.SZ"}
    assert payload["results"] == {"status": "ok"}
    assert isinstance(payload["logs"], list)
