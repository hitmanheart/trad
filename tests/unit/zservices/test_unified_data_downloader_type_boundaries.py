"""
文件路径：tests/unit/zservices/test_unified_data_downloader_type_boundaries.py
文件名：test_unified_data_downloader_type_boundaries.py
主要功能/职责：覆盖 legacy UnifiedDataDownloader 的 JSON-like 类型边界，避免测试触发外部 HTTP。
"""

from __future__ import annotations

from collections.abc import Mapping

import pytest

from zservices.services.unified_data_downloader import (
    DataSource,
    JsonRows,
    NewsDataSource,
    UnifiedDataDownloader,
)


class _MemoryDataSource(DataSource):
    async def download_data(self, params: Mapping[str, object]) -> JsonRows:
        return [{"symbol": str(params.get("symbol", "")), "price": 10.5}]

    def process_data(self, raw_data: JsonRows) -> JsonRows:
        return [{**row, "source_type": "memory"} for row in raw_data]


def test_news_data_source_processes_nested_source_as_json_payload() -> None:
    source = NewsDataSource()

    rows = source.process_data(
        [
            {
                "title": "t",
                "content": "c",
                "url": "u",
                "publishedAt": "2026-07-07T00:00:00",
                "source": {"name": "news-source"},
            }
        ]
    )

    assert rows[0]["source_type"] == "news"
    assert rows[0]["source_name"] == "news-source"
    assert isinstance(rows[0]["processed_at"], str)


@pytest.mark.asyncio
async def test_unified_data_downloader_download_multiple_uses_typed_source() -> None:
    downloader = UnifiedDataDownloader()
    downloader.add_data_source("memory", _MemoryDataSource())

    result: dict[str, JsonRows] = await downloader.download_multiple(
        [("memory", {"symbol": "000001.SZ"})]
    )

    assert result == {
        "memory": [{"symbol": "000001.SZ", "price": 10.5, "source_type": "memory"}]
    }
