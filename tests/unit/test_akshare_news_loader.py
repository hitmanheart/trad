"""
文件路径：tests/unit/test_akshare_news_loader.py
文件名：test_akshare_news_loader.py
文件职责：验证 AkShareNewsLoader 在空数据与异常路径下保持既有返回语义，并使用正式日志口径。
"""

from __future__ import annotations

import logging

import pandas as pd
import pytest

from news.loaders.akshare_news_loader import AkShareNewsLoader


def test_fetch_latest_news_logs_warning_for_empty_symbol_news(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    loader = AkShareNewsLoader()
    monkeypatch.setattr("news.loaders.akshare_news_loader.ak.stock_news_em", lambda *, symbol: pd.DataFrame())
    caplog.set_level(logging.WARNING)

    out = loader.fetch_latest_news(symbol="000001")

    assert out == []
    assert "股票代码 000001 的东方财富新闻为空" in caplog.text


def test_fetch_financial_news_logs_error_and_returns_empty_on_failure(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    loader = AkShareNewsLoader()

    def _raise(*, symbol: str) -> pd.DataFrame:
        raise RuntimeError(f"boom:{symbol}")

    monkeypatch.setattr("news.loaders.akshare_news_loader.ak.stock_news_em", _raise)
    caplog.set_level(logging.ERROR)

    out = loader.fetch_financial_news("600000")

    assert out == []
    assert "为股票600000 获取财经新闻时出错: boom:600000" in caplog.text
