"""ValidationCacheManager object contract tests."""

# 文件路径：tests/unit/zinfra/persistence/test_validation_cache_manager_object_contract.py
# 文件名：test_validation_cache_manager_object_contract.py
# 文件职责：验证验证缓存管理器缓存结果类型收窄为 object 后仍保持结果透传。

import inspect

from zinfra.persistence.validation_cache_manager import ValidationCacheManager


class MemoryCache:
    def __init__(self) -> None:
        self.values: dict[str, object] = {}

    def get(self, key: str) -> object | None:
        return self.values.get(key)

    def set(self, key: str, value: object, ttl: int) -> bool:
        self.values[key] = value
        self.ttl = ttl
        return True


def test_validation_cache_manager_uses_object_result_contract() -> None:
    init_signature = inspect.signature(ValidationCacheManager)
    assert init_signature.parameters["cache_manager"].annotation == object | None
    assert init_signature.parameters["performance_monitor"].annotation == object | None
    assert init_signature.parameters["default_ttl"].annotation is int
    assert (
        inspect.signature(ValidationCacheManager.get_cached_validation_result).return_annotation
        == object | None
    )
    assert (
        inspect.signature(ValidationCacheManager.get_cached_file_validation_result).return_annotation
        == object | None
    )
    assert (
        inspect.signature(ValidationCacheManager.cache_file_validation_result)
        .parameters["result"]
        .annotation
        is object
    )


def test_validation_cache_manager_preserves_cached_result(tmp_path) -> None:
    file_path = tmp_path / "sample.csv"
    file_path.write_text("symbol,close\nSPY,1\n", encoding="utf-8")
    cache = MemoryCache()
    manager = ValidationCacheManager(cache_manager=cache, default_ttl=123)
    result = {"status": "ok", "rows": 1}

    assert manager.cache_file_validation_result(str(file_path), "stock", ["non_empty"], result)
    cached = manager.get_cached_file_validation_result(str(file_path), "stock", ["non_empty"])

    assert cached is result
    assert cache.ttl == 123
