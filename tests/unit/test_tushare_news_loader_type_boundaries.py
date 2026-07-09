"""文件路径：tests/unit/test_tushare_news_loader_type_boundaries.py
文件名：test_tushare_news_loader_type_boundaries.py
文件职责：验证 TushareNewsLoader 的新闻 row 类型边界不依赖真实 Tushare token 或网络。
"""

from __future__ import annotations

import pandas as pd

from news.analyzers.news_policy_baseloader import NewsRows
from news.loaders.tushare_news_loader import TushareNewsLoader


class _FakeTusharePro:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def news(self, **kwargs: object) -> pd.DataFrame:
        self.calls.append(dict(kwargs))
        return pd.DataFrame(
            [
                {
                    "datetime": "2026-01-02 03:04:05",
                    "title": " 标题 ",
                    "content": " 内容 ",
                    "url": " http://example.com ",
                    "category": " 宏观 ",
                },
                {
                    "pub_time": "2026-01-03",
                    "title": "second",
                    "summary": "summary",
                },
            ]
        )


def _loader_with_fake_pro() -> tuple[TushareNewsLoader, _FakeTusharePro]:
    loader = TushareNewsLoader.__new__(TushareNewsLoader)
    loader.token = "fake-token"
    fake_pro = _FakeTusharePro()
    loader.pro = fake_pro
    return loader, fake_pro


def test_tushare_news_loader_uses_news_rows_without_real_api() -> None:
    loader, fake_pro = _loader_with_fake_pro()

    rows = loader.fetch_latest_news(
        start_date="2026-01-01 00:00:00",
        end_date="2026-01-04 00:00:00",
        src="sina",
        limit="1",
    )

    assert len(rows) == 1
    assert rows[0]["date"] == "2026-01-02 03:04:05"
    assert rows[0]["title"] == "标题"
    assert rows[0]["content"] == "内容"
    assert rows[0]["source"] == "Tushare-sina"
    assert fake_pro.calls == [
        {
            "src": "sina",
            "start_date": "2026-01-01 00:00:00",
            "end_date": "2026-01-04 00:00:00",
        }
    ]


def test_tushare_news_loader_annotations_are_not_open_any() -> None:
    assert TushareNewsLoader.fetch_latest_news.__annotations__["return"] == NewsRows
