"""
文件路径：tests/unit/test_cache_governance_inventory_cli.py
文件名：test_cache_governance_inventory_cli.py
文件职责：验证缓存治理清单 CLI 的只读摘要输出。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any, cast

import pytest


def _load_module() -> ModuleType:
    path = Path("tools/diagnostics/cache_governance_inventory.py")
    spec = importlib.util.spec_from_file_location("cache_governance_inventory", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cache_governance_inventory_cli_prints_summary(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = cast(Any, _load_module())
    monkeypatch.setattr(
        module,
        "generate_cache_governance_inventory",
        lambda **_kwargs: cast(dict[str, Any], {
            "source": "static_source_scan",
            "entry_count": 1,
            "mechanism_counts": {"process_lru_cache": 1},
            "risk_counts": {"low": 1},
            "redis_fit_counts": {"usually_no": 1},
            "governance_bucket_counts": {"keep_local": 1, "connect_redis": 1},
            "governance_bucket_policy": {
                "keep_local": "保留本地缓存。",
                "connect_redis": "可作为 Redis 小试点候选。",
                "forbid_redis": "禁止直接接 Redis。",
                "watch": "待观察。",
            },
            "redis_candidate_entries": [
                {
                    "mechanism": "direct_redis",
                    "path": "zui/demo.py",
                    "line": 2,
                    "recommendation": "保留为跨进程短 TTL 缓存候选。",
                }
            ],
            "dependency_status": {
                "redis": {"available": True, "role": "项目声明依赖；可作为 Redis 官方客户端使用。"},
                "redis_cache": {"available": False, "role": "trad_data.data_cache 历史可选 Redis 缓存后端。"},
                "cacheout": {"available": False, "role": "trad_data.data_cache 历史可选内存缓存后端。"},
                "mongo_cache": {"available": False, "role": "trad_data.data_cache 历史可选 Mongo 缓存后端。"},
            },
            "legacy_optional_backend_missing": ["redis_cache", "cacheout", "mongo_cache"],
            "recommended_policy": {
                "redis_default": "只用于短 TTL、小对象、可重建、跨进程共享缓存。",
                "do_not_cache_as_redis": "大 DataFrame、训练样本主数据。",
            },
            "entries": [
                {
                    "risk_level": "low",
                    "redis_fit": "usually_no",
                    "governance_bucket": "keep_local",
                    "mechanism": "process_lru_cache",
                    "path": "share/demo.py",
                    "line": 1,
                    "recommendation": "保留局部缓存。",
                }
            ],
        }),
    )

    code = module.main(["--limit", "1"])
    captured = capsys.readouterr().out

    assert code == 0
    assert "cache_governance_inventory ok" in captured
    assert "dependency redis available=True" in captured
    assert "governance_bucket_counts {'keep_local': 1, 'connect_redis': 1}" in captured
    assert "connect_redis 可作为 Redis 小试点候选。" in captured
    assert "direct_redis zui/demo.py:2" in captured
    assert "legacy_optional_backend_missing redis_cache,cacheout,mongo_cache" in captured
    assert "usually_no keep_local process_lru_cache share/demo.py:1" in captured
