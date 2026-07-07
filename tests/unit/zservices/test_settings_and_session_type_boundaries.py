"""
文件路径：tests/unit/zservices/test_settings_and_session_type_boundaries.py
文件名：test_settings_and_session_type_boundaries.py
主要功能/职责：覆盖 zservices 配置与会话 JSON-like payload 类型边界。
"""

from __future__ import annotations

from zservices.session import TradingSession
from zservices.settings import UnifiedSettings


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
