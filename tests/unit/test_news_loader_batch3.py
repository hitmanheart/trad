"""
文件路径：tests/unit/test_news_loader_batch3.py
文件名：test_news_loader_batch3.py
文件职责：验证新华社新闻回退和 NDA 政策列表停用后的返回语义。
"""

from __future__ import annotations

import logging
from datetime import datetime

import pytest

from news.loaders.base_news_loader import NewsRows
from news.loaders.cls_xinhua_loader import CLSXinhuaNewsLoader
from news.loaders.nda_policy_loader import NDAPolicyLoader


class _ConcreteCLSXinhuaNewsLoader(CLSXinhuaNewsLoader):
    def fetch_latest_news(
        self,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs: object,
    ) -> NewsRows:
        return self.fetch_news_data(
            start_date=start_date,
            end_date=end_date,
            **kwargs,
        )


def test_cls_xinhua_fetch_news_data_logs_and_keeps_xinhua_results_when_cls_fails(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    loader = _ConcreteCLSXinhuaNewsLoader()

    def _raise_cls(*args: object, **kwargs: object) -> NewsRows:
        _ = args, kwargs
        raise RuntimeError("cls-down")

    monkeypatch.setattr(loader, "fetch_cls_news", _raise_cls)
    monkeypatch.setattr(
        loader,
        "fetch_xinhua_news",
        lambda *args, **kwargs: [  # noqa: ANN002, ANN003
            {
                "title": "xinhua",
                "content": "body",
                "url": "http://example.com",
                "date": datetime(2026, 1, 1, 1, 2, 3),
                "source": "新华社",
                "author": "",
                "tags": [],
            }
        ],
    )
    caplog.set_level(logging.ERROR)

    out = loader.fetch_news_data(limit=2)

    assert len(out) == 1
    assert out[0]["source"] == "新华社"
    assert "获取财联社新闻失败: cls-down" in caplog.text


def test_nda_policy_list_reports_unavailable_without_attributing_general_news(
    caplog: pytest.LogCaptureFixture,
) -> None:
    loader = NDAPolicyLoader()
    caplog.set_level(logging.WARNING)

    out = loader.fetch_policy_interpretations(
        start_date="2026-01-01", end_date="2026-01-02", limit=1,
    )

    assert out == []
    assert "NDA 政策列表入口已停用，无已核验政策数据" in caplog.text
