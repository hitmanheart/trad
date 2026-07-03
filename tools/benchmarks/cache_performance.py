"""
File: tools/benchmarks/cache_performance.py
Purpose: Manual cache hot-path micro-benchmarks (NOT part of pytest).

Why:
- Performance assertions in pytest are typically flaky in CI/containers.
- We keep a runnable benchmark tool for humans and ad-hoc profiling.

Usage (container recommended):
  docker compose exec -T app sh -lc 'cd /app && python tools/benchmarks/cache_performance.py'
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
import time
from pathlib import Path
from typing import Any, TypeAlias
from unittest.mock import Mock, patch

import pandas as pd

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    # Ensure in-repo packages (e.g., config/) win over any site-packages name conflicts.
    sys.path.insert(0, str(_REPO_ROOT))

# Guard against third-party packages polluting sys.modules["config"].
cfg_mod = sys.modules.get("config")
cfg_file = str(getattr(cfg_mod, "__file__", "") or "")
expected_cfg = str((_REPO_ROOT / "config" / "__init__.py").resolve())
if cfg_mod is not None and cfg_file and cfg_file != expected_cfg:
    sys.modules.pop("config", None)

# Eagerly import the in-repo config package to stabilize subsequent imports.

importlib.import_module("config")

from share.interfaces.i_cache_manager import ICacheManager  # noqa: E402

_UnifiedDataManagerClass: TypeAlias = type[Any]

try:
    from zinfra.persistence.unified_data_manager import UnifiedDataManager as _ImportedUnifiedDataManager  # noqa: E402
except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
    _UnifiedDataManager: _UnifiedDataManagerClass | None = None
else:
    _UnifiedDataManager = _ImportedUnifiedDataManager


def _bench_icache_manager_mock(*, operations: int) -> dict[str, Any]:
    """Micro-bench the ICacheManager hot path without any migration shim."""
    cache = Mock(spec=ICacheManager)
    cache.get.return_value = "cached_value"
    cache.set.return_value = True

    t0 = time.perf_counter()
    for i in range(operations):
        cache.get(f"key_{i}", "default")
    get_s = time.perf_counter() - t0

    t1 = time.perf_counter()
    for i in range(operations):
        cache.set(f"key_{i}", f"value_{i}", ttl=None)
    set_s = time.perf_counter() - t1

    return {
        "operations": operations,
        "get_seconds": get_s,
        "set_seconds": set_s,
        "get_ops_per_sec": (operations / get_s) if get_s > 0 else None,
        "set_ops_per_sec": (operations / set_s) if set_s > 0 else None,
    }


def _bench_unified_data_manager_cached(*, operations: int) -> dict[str, Any]:
    if _UnifiedDataManager is None:
        raise RuntimeError("zinfra.persistence.unified_data_manager unavailable")

    manager = _UnifiedDataManager(
        base_path="/tmp/udm_data_perf",
        cache_dir="/tmp/udm_cache_perf",
        data_loader=Mock(),
    )

    cached_df = pd.DataFrame({"price": [1.0, 2.0, 3.0]})
    with patch.object(manager, "load_stock_data", return_value=cached_df):
        t0 = time.perf_counter()
        for i in range(operations):
            manager.get_data(f"symbol_{i}", "1d")
        s = time.perf_counter() - t0

    return {
        "operations": operations,
        "seconds": s,
        "ops_per_sec": (operations / s) if s > 0 else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Manual cache micro-benchmarks.")
    parser.add_argument("--adapter-ops", type=int, default=10000)
    parser.add_argument("--udm-ops", type=int, default=500)
    parser.add_argument(
        "--enforce",
        action="store_true",
        help="Exit non-zero if results exceed conservative thresholds.",
    )
    args = parser.parse_args()

    report: dict[str, Any] = {
        "icache_manager_mock": _bench_icache_manager_mock(operations=int(args.adapter_ops)),
        "unified_data_manager_cached": _bench_unified_data_manager_cached(operations=int(args.udm_ops)),
    }

    print(json.dumps(report, ensure_ascii=False, indent=2))

    if not args.enforce:
        return 0

    # Conservative thresholds: only meant to catch extreme regressions.
    if (
        report["icache_manager_mock"]["get_seconds"] is not None
        and report["icache_manager_mock"]["get_seconds"] > 3.0
    ):
        return 1
    if (
        report["icache_manager_mock"]["set_seconds"] is not None
        and report["icache_manager_mock"]["set_seconds"] > 3.0
    ):
        return 1
    if report["unified_data_manager_cached"]["seconds"] is not None and report["unified_data_manager_cached"]["seconds"] > 5.0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
