"""
文件路径：tests/unit/test_tushare_secret_provider.py
文件名：test_tushare_secret_provider.py
文件职责：保护 Tushare 主链通过统一 Secret Provider 取 token 的口径，避免再回到配置文件与环境变量混读。
"""

from __future__ import annotations

import types
from typing import Any, cast

import pandas as pd
import pytest
import tushare as ts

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

    class _FakeTushareClient:
        def trade_cal(self, **_kwargs: object) -> pd.DataFrame:
            return pd.DataFrame(
                [
                    {"cal_date": "20250102", "is_open": 1},
                    {"cal_date": "20250103", "is_open": 0},
                ]
            )

    fake_tushare = types.SimpleNamespace(
        set_token=lambda token: captured.setdefault("token", token),
        pro_api=lambda: captured.setdefault("client", _FakeTushareClient()),
    )
    monkeypatch.setattr(ts, "set_token", fake_tushare.set_token)
    monkeypatch.setattr(ts, "pro_api", fake_tushare.pro_api)

    svc = cast(Any, TradingCalendarService)()
    days = svc.get_from_tushare("2025-01-02", "2025-01-03")

    assert captured["token"] == "token-from-env"
    assert days == ["2025-01-02"]
