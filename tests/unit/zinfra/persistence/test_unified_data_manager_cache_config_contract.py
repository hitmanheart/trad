"""
文件路径：tests/unit/zinfra/persistence/test_unified_data_manager_cache_config_contract.py
文件名：test_unified_data_manager_cache_config_contract.py
文件职责：验证 UnifiedDataManager 缓存与配置 mixin 的 object 契约收窄不改变行为。
"""

from __future__ import annotations

import inspect
from unittest.mock import Mock

import pandas as pd

from zinfra.persistence.unified_data_manager_cache_mixin import UnifiedDataManagerCacheMixin
from zinfra.persistence.unified_data_manager_config_mixin import UnifiedDataManagerConfigMixin


class _CacheBackend:
    """测试用最小缓存后端。"""

    def __init__(self) -> None:
        self.values: dict[str, object] = {}

    def exists(self, key: str) -> bool:
        return key in self.values

    def get(self, key: str) -> object | None:
        return self.values.get(key)

    def set(self, key: str, value: object) -> None:
        self.values[key] = value

    def delete(self, key: str) -> None:
        self.values.pop(key, None)


class _CacheHarness(UnifiedDataManagerCacheMixin):
    """缓存 mixin 测试桩。"""

    def __init__(self) -> None:
        self.cache = _CacheBackend()
        self.cache_metadata: dict[str, dict[str, object]] = {}
        self.cache_dir = ""
        self.logger = Mock()
        self.config = {
            "enable_cache": True,
            "cache_ttl": 3600,
            "max_cache_size": 100,
        }

    def get_config_value(self, key: str, default: object = None) -> object:
        return self.config.get(key, default)

    def _save_cache_metadata(self) -> None:
        return None


class _ConfigHarness(UnifiedDataManagerConfigMixin):
    """绕过完整初始化的配置 mixin 测试桩。"""

    def __init__(self) -> None:
        self._config = {"answer": 42}
        self._technical_indicators = None
        self.logger = Mock()


def test_cache_config_methods_expose_object_contract() -> None:
    assert inspect.signature(UnifiedDataManagerCacheMixin._get_cache).return_annotation == object | None
    assert inspect.signature(UnifiedDataManagerCacheMixin._set_cache).parameters["data"].annotation is object
    assert inspect.signature(UnifiedDataManagerCacheMixin._estimate_size).parameters["data"].annotation is object
    assert inspect.signature(UnifiedDataManagerConfigMixin.get_config_value).parameters[
        "default"
    ].annotation is object
    assert inspect.signature(UnifiedDataManagerConfigMixin.get_config_value).return_annotation is object
    assert inspect.signature(
        UnifiedDataManagerConfigMixin.technical_indicators.fget
    ).return_annotation is object
    init_sig = inspect.signature(UnifiedDataManagerConfigMixin)
    initialize_sig = inspect.signature(UnifiedDataManagerConfigMixin._initialize)
    assert init_sig.parameters["data_loader"].annotation == object | None
    assert init_sig.parameters["config_manager"].annotation == object | None
    assert init_sig.parameters["logger"].annotation == object | None
    assert initialize_sig.parameters["data_loader"].annotation == object | None


def test_cache_mixin_keeps_object_payload_round_trip() -> None:
    harness = _CacheHarness()
    payload = {"rows": [1, 2, 3]}

    harness._set_cache("sample", payload)

    assert harness._get_cache("sample") == payload
    assert "timestamp" in harness.cache_metadata["sample"]
    assert isinstance(harness.cache_metadata["sample"]["size"], int)


def test_cache_mixin_estimates_dataframe_size() -> None:
    harness = _CacheHarness()

    out = harness._estimate_size(pd.DataFrame({"value": [1.0, 2.0]}))

    assert isinstance(out, int)
    assert out > 0


def test_config_mixin_returns_value_or_default_object() -> None:
    harness = _ConfigHarness()
    default = {"fallback": True}

    assert harness.get_config_value("answer") == 42
    assert harness.get_config_value("missing", default) is default


def test_config_mixin_technical_indicator_adapter_keeps_no_service_fallback() -> None:
    harness = _ConfigHarness()
    data = pd.DataFrame({"close": [1.0, 2.0]})

    adapter = harness.technical_indicators

    assert adapter.calculate_indicators(data, {"ma": {"periods": [2]}}) is data
    assert adapter.add_basic_indicators(data) is data
    assert adapter.calculate_batch_indicators() == {}
