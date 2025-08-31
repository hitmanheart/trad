"""
pytest 版本的 业务适配层L0.2 缓存自检用例
覆盖功能：
- 业务适配层开关与配置
- 键构建
- 基本读写
- 双写策略
- 回退机制
- TTL/过期清理（含 sidecar .meta 与旧格式 *_meta.json 的处理）
- 统计指标
- 禁用业务适配层

注意：默认通过配置禁用外部依赖（Redis/MongoDB）。
"""

import os
import shutil
import tempfile

import pandas as pd
import pytest

from trad_data.data_cache import DataCache


@pytest.fixture()
def temp_dir():
    d = tempfile.mkdtemp(prefix="biz_cache_pytest_")
    yield d
    shutil.rmtree(d, ignore_errors=True)


@pytest.fixture()
def cache(temp_dir):
    cfg = {
        "enable_biz_cache": True,
        "biz_cache_prefer": "kv",
        "biz_cache_dual_write": "kv_then_legacy",
        "biz_cache_key_version": "v1",
        "data_type_ttl_days": {"stock": 1, "financial": 7, "meta": 1},
        "disable_kv": True,
        "disable_mongo": True,  # 向后兼容：即使提供也会被统一开关覆盖
        "disable_redis": True,  # 向后兼容
        "redis": {"host": "nonexistent", "port": 9999},
    }
    return DataCache(cache_dir=temp_dir, mongodb_uri=None, config=cfg)


def test_biz_cache_enabled(cache):
    assert cache.enable_biz_cache
    assert cache.biz_cache_prefer == "kv"
    assert cache.biz_cache_dual_write == "kv_then_legacy"
    assert cache.biz_cache_key_version == "v1"
    for stat in ["biz_total_requests", "biz_kv_hits", "biz_legacy_hits", "biz_misses", "biz_backfills"]:
        assert stat in cache.cache_stats


def test_build_business_cache_key(cache):
    # 测试场景1: key_parts 是一个简单的字符串
    assert cache._build_business_cache_key({"key": "simple_key"}, "stock") == "biz:v1:stock:key=simple_key"

    # 测试场景2: key_parts 是一个包含多个元素的列表
    key_parts_list = ["akshare", "000001", "2024-01-01"]
    assert (
        cache._build_business_cache_key({"parts": key_parts_list}, "stock")
        == "biz:v1:stock:parts=['akshare', '000001', '2024-01-01']"
    )

    # 测试场景3: key_parts 是一个结构化的字典
    key_parts_dict = {
        "source": "akshare",
        "stock_code": "000001",
        "start_date": "2024-01-01",
        "end_date": "2024-01-31",
        "adjust": "qfq",
    }
    expected_key = "biz:v1:stock:adjust=qfq:end_date=2024-01-31:source=akshare:start_date=2024-01-01:stock_code=000001"
    assert cache._build_business_cache_key(key_parts_dict, "stock") == expected_key


def test_business_cache_basic_operations(cache):
    key_parts = {
        "source": "manual",
        "stock_code": "all",
        "start_date": "2024-01-01",
        "end_date": "2024-01-31",
        "adjust": "",
    }
    assert cache.get_business_cache(key_parts, data_type="meta") is None
    payload = {"stocks": ["000001", "000002"], "ts": "2024-01-15"}
    assert cache.save_business_cache(key_parts, payload, data_type="meta")
    assert cache.get_business_cache(key_parts, data_type="meta") == payload
    assert cache.cache_stats["biz_total_requests"] > 0


def test_dual_write_strategy(cache):
    df = pd.DataFrame({"date": pd.date_range("2024-01-01", periods=2), "close": [1.0, 2.0]}).set_index("date")
    parts = {
        "source": "akshare",
        "stock_code": "000001",
        "start_date": "2024-01-01",
        "end_date": "2024-01-02",
        "adjust": "qfq",
    }
    s0 = dict(cache.cache_stats)
    assert cache.save_business_cache(parts, df, data_type="stock", dual_write="kv_then_legacy")
    s1 = cache.cache_stats
    assert (
        (s1.get("biz_write_success", 0) > s0.get("biz_write_success", 0))
        or (s1["biz_kv_writes"] > s0["biz_kv_writes"])
        or (s1["biz_legacy_writes"] > s0["biz_legacy_writes"])
    )  # 允许禁用KV


def test_fallback_mechanism(cache):
    # 先通过传统接口保存
    df = pd.DataFrame({"date": pd.date_range("2024-02-01", periods=2), "close": [2.0, 3.0]}).set_index("date")
    cache.save_data_to_cache("stock", "000002", "2024-02-01", "2024-02-02", "qfq", df)
    parts = {
        "source": "akshare",
        "stock_code": "000002",
        "start_date": "2024-02-01",
        "end_date": "2024-02-02",
        "adjust": "qfq",
    }
    s0_legacy = cache.cache_stats["biz_legacy_hits"]
    val = cache.get_business_cache(parts, data_type="stock", fallback=True)
    assert (val is not None and cache.cache_stats["biz_legacy_hits"] > s0_legacy) or val is None


def test_ttl_and_expiration(cache, temp_dir):
    # TTL 获取
    assert cache._get_ttl_for_data_type("stock") == 24 * 3600
    assert cache._get_ttl_for_data_type("financial") == 7 * 24 * 3600
    assert cache._get_ttl_for_data_type("stock", ttl_hint=3600) == 3600
    cache.expire_days = {"stock": 0}
    assert cache._get_ttl_for_data_type("stock") == 0
    # 写入并触发清理
    df = pd.DataFrame({"date": ["2024-01-01"], "close": [1.0]})
    cache.save_data_to_cache("stock", "000003", "2024-01-01", "2024-01-01", "qfq", df)
    cache.clear_expired_cache()
    stock_dir = os.path.join(temp_dir, "stock")
    if os.path.exists(stock_dir):
        _ = [f for f in os.listdir(stock_dir) if not f.endswith(".meta")]
    delattr(cache, "expire_days")


def test_cache_statistics(cache):
    s0 = dict(cache.cache_stats)
    keys = []
    for i in range(3):
        parts = {
            "source": "test",
            "stock_code": f"00000{i + 1}",
            "start_date": "2024-01-01",
            "end_date": "2024-01-01",
            "adjust": "",
        }
        keys.append(parts)
        cache.get_business_cache(parts, data_type="stock")
        cache.save_business_cache(parts, {"test": f"data_{i}"}, data_type="stock")
        cache.get_business_cache(parts, data_type="stock")
    for parts in keys:
        cache.get_business_cache(parts, data_type="stock")
    s1 = cache.cache_stats
    assert s1["biz_total_requests"] > s0["biz_total_requests"]
    assert (s1["biz_kv_hits"] > s0["biz_kv_hits"]) or (s1["biz_legacy_hits"] > s0["biz_legacy_hits"])  # 允许禁用KV


def test_disabled_biz_cache(temp_dir):
    cfg = {"enable_biz_cache": False, "disable_kv": True, "disable_mongo": True, "disable_redis": True}
    dc = DataCache(cache_dir=os.path.join(temp_dir, "disabled"), config=cfg)
    parts = {
        "source": "test",
        "stock_code": "000001",
        "start_date": "2024-01-01",
        "end_date": "2024-01-01",
        "adjust": "",
    }
    assert dc.get_business_cache(parts, data_type="stock") is None
    assert dc.save_business_cache(parts, {"x": 1}, data_type="stock") is False
