"""
文件路径：tests/unit/test_tushare_secret_provider.py
文件名：test_tushare_secret_provider.py
文件职责：保护 Tushare 主链通过统一 Secret Provider 取 token 的口径，避免再回到配置文件与环境变量混读。
"""

from __future__ import annotations

import sys
import types
from typing import Any, cast

import pytest

from trad_data.sources.tushare.tushare_config import TushareConfig
from zservices.data.extensions.tushare_download_handler import TushareDownloadHandler
from zservices.trading.calendar_service import TradingCalendarService


def test_tushare_config_from_unified_config_reads_secret_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUSHARE_TOKEN", "token-from-env")

    cfg = TushareConfig.from_unified_config({"tushare": {}})

    assert cfg.token == "token-from-env"


def test_tushare_config_from_unified_config_ignores_legacy_inline_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUSHARE_TOKEN", "token-from-env")

    cfg = TushareConfig.from_unified_config({"tushare": {"token": "token-from-config"}})

    assert cfg.token == "token-from-env"


def test_tushare_config_from_unified_config_without_env_does_not_reuse_legacy_inline_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TUSHARE_TOKEN", raising=False)

    cfg = TushareConfig.from_unified_config({"tushare": {"token": "token-from-config"}})

    assert cfg.token == ""


def test_tushare_download_handler_initializes_from_secret_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUSHARE_TOKEN", "token-from-env")

    captured: dict[str, str] = {}

    class _FakeLoader:
        def __init__(self, cfg: Any) -> None:
            captured["token"] = str(cfg.token)

    monkeypatch.setattr(
        "zservices.data.extensions.tushare_download_handler.TushareLoader",
        _FakeLoader,
    )

    handler = cast(Any, TushareDownloadHandler)()

    assert handler.tushare_loader is not None
    assert captured["token"] == "token-from-env"


def test_trading_calendar_service_init_tushare_reads_secret_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TUSHARE_TOKEN", "token-from-env")

    captured: dict[str, object] = {}

    fake_tushare = types.SimpleNamespace(
        set_token=lambda token: captured.setdefault("token", token),
        pro_api=lambda: captured.setdefault("client", object()),
    )
    monkeypatch.setitem(sys.modules, "tushare", fake_tushare)

    svc = cast(Any, TradingCalendarService)()
    svc._init_tushare()

    assert captured["token"] == "token-from-env"
    assert svc._tushare_pro is captured["client"]
