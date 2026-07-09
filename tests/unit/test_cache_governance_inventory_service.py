"""
文件路径：tests/unit/test_cache_governance_inventory_service.py
文件名：test_cache_governance_inventory_service.py
文件职责：验证缓存治理清单服务能只读识别缓存入口、依赖状态与 Redis 适用性分层。
"""

from __future__ import annotations

from pathlib import Path
from typing import get_type_hints

from zservices.preflight.cache_governance_inventory_service import (
    DEFAULT_SCAN_ROOTS,
    _classify_entry,
    _dependency_status,
    generate_cache_governance_inventory,
)


def test_cache_governance_inventory_contracts_are_typed() -> None:
    report_hints = get_type_hints(generate_cache_governance_inventory)
    dependency_hints = get_type_hints(_dependency_status)
    classify_hints = get_type_hints(_classify_entry)

    assert report_hints["return"].__name__ == "CacheGovernanceInventoryReport"
    assert dependency_hints["return"].__args__[1].__name__ == "DependencyStatusRow"
    assert classify_hints["return"].__name__ == "CacheClassification"


def test_cache_governance_inventory_detects_cache_mechanisms(tmp_path: Path) -> None:
    root = tmp_path
    pkg = root / "zservices" / "demo"
    pkg.mkdir(parents=True)
    (pkg / "cache_demo.py").write_text(
        "\n".join(
            [
                "from functools import lru_cache",
                "from zinfra.persistence.cache_strategy_manager import resolve_cache_strategy_manager",
                "from redis_cache import RedisCache",
                "@lru_cache(maxsize=8)",
                "def f():",
                "    return resolve_cache_strategy_manager()",
            ]
        ),
        encoding="utf-8",
    )

    report = generate_cache_governance_inventory(project_root=root, scan_roots=("zservices",), limit=20)

    mechanisms = {row["mechanism"] for row in report["entries"]}
    assert report["status"] == "ok"
    assert "process_lru_cache" in mechanisms
    assert "central_cache_strategy" in mechanisms
    assert "legacy_optional_backend" in mechanisms
    assert "redis" in report["dependency_status"]
    assert "redis_cache" in report["dependency_status"]
    assert report["recommended_policy"]["redis_default"].startswith("只用于短 TTL")
    assert report["governance_bucket_counts"]["connect_redis"] >= 1
    assert report["governance_bucket_counts"]["forbid_redis"] >= 1
    assert report["governance_bucket_policy"]["connect_redis"].startswith("可作为 Redis 小试点候选")
    assert report["redis_candidate_entries"]


def test_cache_governance_inventory_default_roots_include_zui_before_heavy_backends() -> None:
    assert "zui" in DEFAULT_SCAN_ROOTS
    assert DEFAULT_SCAN_ROOTS.index("zui") < DEFAULT_SCAN_ROOTS.index("zinfra")
    assert DEFAULT_SCAN_ROOTS.index("zui") < DEFAULT_SCAN_ROOTS.index("zservices")
