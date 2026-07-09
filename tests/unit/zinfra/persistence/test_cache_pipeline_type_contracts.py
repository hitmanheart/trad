"""
文件路径：tests/unit/zinfra/persistence/test_cache_pipeline_type_contracts.py
文件名：test_cache_pipeline_type_contracts.py
文件职责：覆盖 zinfra persistence 缓存与数据处理管道的 JSON-like 类型边界，防止回退到开放类型。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import get_type_hints

import pandas as pd

from zinfra.persistence.data_processing_pipeline import DataProcessingPipeline, JsonDict
from zinfra.persistence.stock_pool_cache import StockPoolCache
from zinfra.persistence.validation_cache_manager import ValidationCacheManager


class _MemoryCache:
    def __init__(self) -> None:
        self.values: dict[str, object] = {}
        self.ttl: int | None = None

    def get(self, key: str) -> object | None:
        return self.values.get(key)

    def set(self, key: str, value: object, ttl: int) -> bool:
        self.values[key] = value
        self.ttl = ttl
        return True


def test_cache_and_pipeline_annotations_do_not_regress() -> None:
    assert get_type_hints(StockPoolCache.get_cache_stats)["return"] == JsonDict
    assert get_type_hints(DataProcessingPipeline.__init__)["config"] == Mapping[str, object] | None

    validation_hints = get_type_hints(ValidationCacheManager.get_cached_file_validation_result)
    cache_hints = get_type_hints(ValidationCacheManager.cache_file_validation_result)
    assert validation_hints["rules"] == Sequence[object]
    assert cache_hints["rules"] == Sequence[object]
    assert get_type_hints(ValidationCacheManager.get_cache_stats)["return"] == JsonDict


def test_stock_pool_cache_preserves_pool_and_dataframe_stats() -> None:
    cache = StockPoolCache()
    cache.set_stock_pool("demo", ["000001.SZ", "000002.SZ"])
    assert cache.get_stock_pool("demo") == ["000001.SZ", "000002.SZ"]

    df = pd.DataFrame({"symbol": ["000001.SZ", "000002.SZ"]})
    assert cache.save_stock_pool_to_cache(df)

    stats = cache.get_cache_stats()
    assert stats["has_df"] is True
    assert stats["df_rows"] == 2
    keys = stats["keys"]
    assert isinstance(keys, list)
    assert set(keys) == {"demo", "_stock_pool_df"}


def test_validation_cache_manager_accepts_sequence_rules(tmp_path) -> None:
    file_path = tmp_path / "sample.csv"
    file_path.write_text("symbol,close\n000001.SZ,1\n", encoding="utf-8")
    backend = _MemoryCache()
    manager = ValidationCacheManager(cache_manager=backend, default_ttl=7)
    rules = ("non_empty", "price")
    payload = {"status": "ok"}

    assert manager.cache_file_validation_result(str(file_path), "stock", rules, payload)
    assert manager.get_cached_file_validation_result(str(file_path), "stock", rules) is payload
    assert manager.get_cache_stats()["cache_saves"] == 1
    assert backend.ttl == 7


def test_data_processing_pipeline_filters_non_string_steps() -> None:
    pipeline = DataProcessingPipeline(
        {
            "preprocessing_steps": ["normalization", 123, "cleaning"],
            "postprocessing_steps": ["validation", object()],
        },
    )

    assert pipeline.preprocessing_steps == ("normalization", "cleaning")
    assert pipeline.postprocessing_steps == ("validation",)
