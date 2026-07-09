"""
文件路径：zservices/preflight/cache_governance_inventory_service.py
文件名：cache_governance_inventory_service.py
文件职责：
- 只读扫描项目缓存使用点，生成缓存治理清单；
- 标记 Redis 适用性、SSOT 风险与统一治理建议；
- 不连接 Redis/Mongo，不改变任何缓存行为。
"""

from __future__ import annotations

import importlib.util
import re
from collections import Counter
from pathlib import Path
from typing import TypedDict

DEFAULT_SCAN_ROOTS: tuple[str, ...] = (
    "config",
    "share",
    "strategies",
    "tools",
    "trad_data",
    "zui",
    "zinfra",
    "zservices",
)

_SKIP_DIR_NAMES = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "backups",
    "cache",
    "data_cache",
    "evaluation_results",
    "hpo_results",
    "logs",
    "models",
    "node_modules",
    "reports",
    "results",
    "runtime_data",
    "temp",
    "trad_data/unified",
}

_PATTERNS: tuple[tuple[str, str, str], ...] = (
    ("legacy_optional_backend", r"\b(redis_cache|cacheout|mongo_cache)\b", "历史可选三层缓存后端；当前已从 DataCache 退役。"),
    ("direct_redis", r"\b(redis\.Redis|from redis import|import redis)\b", "直接 Redis 客户端使用点。"),
    (
        "central_cache_strategy",
        r"\b(resolve_cache_strategy_manager|get_cache_strategy_manager)\(|CacheStrategyManager\(",
        "zinfra.persistence 缓存策略入口。",
    ),
    ("web_unified_cache_engine", r"\bget_unified_cache_engine\(|UnifiedCacheEngine\(", "web_performance 缓存引擎入口。"),
    ("legacy_data_cache", r"\bDataCache\.get_instance\(|DataCache\(", "trad_data 历史缓存门面。"),
    ("process_lru_cache", r"\b@lru_cache\b|\blru_cache\(", "进程内函数级缓存。"),
    ("local_cache_dict", r"\b_cache\b|cache_ttl|cache_enabled|cache_manager", "模块本地缓存、TTL 或缓存管理器字段。"),
)


class DependencyStatusRow(TypedDict):
    available: bool
    role: str


class CacheClassification(TypedDict):
    cache_scope: str
    redis_fit: str
    risk_level: str
    recommendation: str


class CacheInventoryEntry(CacheClassification):
    path: str
    line: int
    mechanism: str
    note: str
    snippet: str
    governance_bucket: str


class CacheGovernanceInventoryReport(TypedDict):
    status: str
    source: str
    project_root: str
    scanned_roots: list[str]
    entry_count: int
    mechanism_counts: dict[str, int]
    risk_counts: dict[str, int]
    redis_fit_counts: dict[str, int]
    governance_bucket_counts: dict[str, int]
    governance_bucket_policy: dict[str, str]
    redis_candidate_entries: list[CacheInventoryEntry]
    dependency_status: dict[str, DependencyStatusRow]
    legacy_optional_backend_missing: list[str]
    recommended_policy: dict[str, str]
    entries: list[CacheInventoryEntry]


def _is_skipped(path: Path) -> bool:
    parts = {part.replace("\\", "/") for part in path.parts}
    joined = path.as_posix()
    if any(part in _SKIP_DIR_NAMES for part in parts):
        return True
    return any(f"/{skip}/" in f"/{joined}/" for skip in _SKIP_DIR_NAMES if "/" in skip)


def _dependency_status() -> dict[str, DependencyStatusRow]:
    out: dict[str, DependencyStatusRow] = {}
    for name in ("redis", "redis_cache", "cacheout", "mongo_cache"):
        spec = importlib.util.find_spec(name)
        out[name] = {
            "available": spec is not None,
            "role": {
                "redis": "项目声明依赖；可作为 Redis 官方客户端使用。",
                "redis_cache": "已退役的 trad_data.data_cache 历史可选 Redis 缓存后端。",
                "cacheout": "已退役的 trad_data.data_cache 历史可选内存缓存后端。",
                "mongo_cache": "已退役的 trad_data.data_cache 历史可选 Mongo 缓存后端。",
            }[name],
        }
    return out


def _classify_entry(*, mechanism: str, path: Path) -> CacheClassification:
    path_text = path.as_posix()
    if mechanism == "legacy_optional_backend":
        return {
            "cache_scope": "legacy_optional",
            "redis_fit": "no_until_replaced",
            "risk_level": "medium",
            "recommendation": "不要补装这些非正式依赖来激活旧三层缓存；若要用 Redis，应基于 redis 官方客户端做小对象可重建缓存。",
        }
    if mechanism == "direct_redis":
        return {
            "cache_scope": "distributed",
            "redis_fit": "candidate",
            "risk_level": "medium",
            "recommendation": "保留为跨进程短 TTL 缓存候选；必须有 key version、TTL、失败回退。",
        }
    if mechanism in {"central_cache_strategy", "web_unified_cache_engine"}:
        return {
            "cache_scope": "managed",
            "redis_fit": "adapter_candidate",
            "risk_level": "low",
            "recommendation": "优先作为统一治理入口；Redis 作为后端适配层，而不是业务模块直接散接。",
        }
    if mechanism == "process_lru_cache":
        return {
            "cache_scope": "process_local",
            "redis_fit": "usually_no",
            "risk_level": "low",
            "recommendation": "适合纯函数/只读小对象；除非跨进程重复计算明显，否则不必迁 Redis。",
        }
    if mechanism == "legacy_data_cache":
        return {
            "cache_scope": "legacy_facade",
            "redis_fit": "not_recommended_as_is",
            "risk_level": "medium",
            "recommendation": "先收口职责；不建议直接恢复旧三层缓存作为项目总缓存。",
        }
    if "training" in path_text or "backtest" in path_text or "selector" in path_text:
        return {
            "cache_scope": "local_hot_path",
            "redis_fit": "needs_manifest_fingerprint",
            "risk_level": "medium",
            "recommendation": "训练/回测/选股缓存必须带 as_of_date、schema_version、manifest/mtime 指纹，不能先上 Redis。",
        }
    return {
        "cache_scope": "local",
        "redis_fit": "case_by_case",
        "risk_level": "low",
        "recommendation": "保留局部缓存；如需统一，先登记 key/TTL/失效规则。",
    }


def _governance_bucket(*, redis_fit: str, mechanism: str, path: str) -> str:
    if redis_fit in {"candidate", "adapter_candidate"}:
        return "connect_redis"
    if redis_fit in {"no_until_replaced", "not_recommended_as_is", "needs_manifest_fingerprint"}:
        return "forbid_redis"
    if redis_fit == "usually_no":
        return "keep_local"
    if path.startswith("zui/") and mechanism == "local_cache_dict":
        return "watch"
    return "keep_local"


def _bucket_policy() -> dict[str, str]:
    return {
        "keep_local": "保留本地缓存；适合纯函数、单进程热路径或无需跨进程共享的缓存。",
        "connect_redis": "可作为 Redis 小试点候选；必须短 TTL、key version、失败回退、可从 SSOT 重建。",
        "forbid_redis": "禁止直接接 Redis；训练/回测/正式事实源或历史后端残留需先收口职责与指纹。",
        "watch": "待观察；先登记 key/TTL/失效规则，证明跨进程重复读取收益后再接 Redis。",
    }


def _iter_python_files(*, project_root: Path, scan_roots: tuple[str, ...]) -> list[Path]:
    files: list[Path] = []
    for root_name in scan_roots:
        root = project_root / root_name
        if not root.exists():
            continue
        for path in root.rglob("*.py"):
            rel = path.relative_to(project_root)
            if _is_skipped(rel):
                continue
            files.append(path)
    return sorted(files, key=lambda p: p.as_posix())


def generate_cache_governance_inventory(
    *,
    project_root: str | Path = ".",
    scan_roots: tuple[str, ...] = DEFAULT_SCAN_ROOTS,
    limit: int = 500,
) -> CacheGovernanceInventoryReport:
    root = Path(project_root)
    entries: list[CacheInventoryEntry] = []
    regexes = [(name, re.compile(pattern), note) for name, pattern, note in _PATTERNS]
    for path in _iter_python_files(project_root=root, scan_roots=scan_roots):
        try:
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            continue
        rel = path.relative_to(root).as_posix()
        for lineno, line in enumerate(lines, start=1):
            for mechanism, regex, note in regexes:
                if not regex.search(line):
                    continue
                classified = _classify_entry(mechanism=mechanism, path=Path(rel))
                governance_bucket = _governance_bucket(
                    redis_fit=str(classified.get("redis_fit") or ""),
                    mechanism=mechanism,
                    path=rel,
                )
                entry: CacheInventoryEntry = {
                    "path": rel,
                    "line": int(lineno),
                    "mechanism": mechanism,
                    "note": note,
                    "snippet": line.strip()[:180],
                    "governance_bucket": governance_bucket,
                    **classified,
                }
                entries.append(entry)
                break
            if len(entries) >= int(limit):
                break
        if len(entries) >= int(limit):
            break

    mechanism_counts = Counter(str(row["mechanism"]) for row in entries)
    risk_counts = Counter(str(row["risk_level"]) for row in entries)
    redis_fit_counts = Counter(str(row["redis_fit"]) for row in entries)
    governance_bucket_counts = Counter(str(row["governance_bucket"]) for row in entries)
    redis_candidate_entries = [
        row
        for row in entries
        if str(row.get("governance_bucket") or "") == "connect_redis"
    ][:20]
    dependency_status = _dependency_status()
    missing_optional = [
        name
        for name in ("redis_cache", "cacheout", "mongo_cache")
        if not dependency_status[name]["available"]
    ]
    return {
        "status": "ok",
        "source": "static_source_scan",
        "project_root": root.as_posix(),
        "scanned_roots": list(scan_roots),
        "entry_count": int(len(entries)),
        "mechanism_counts": dict(mechanism_counts),
        "risk_counts": dict(risk_counts),
        "redis_fit_counts": dict(redis_fit_counts),
        "governance_bucket_counts": dict(governance_bucket_counts),
        "governance_bucket_policy": _bucket_policy(),
        "redis_candidate_entries": redis_candidate_entries,
        "dependency_status": dependency_status,
        "legacy_optional_backend_missing": missing_optional,
        "recommended_policy": {
            "redis_default": "只用于短 TTL、小对象、可重建、跨进程共享缓存。",
            "do_not_cache_as_redis": "大 DataFrame、训练样本主数据、模型产物、latest/history/manifest、正式裁决输入。",
            "preferred_entry": "先统一登记 key/TTL/失效规则；Redis 后续作为统一缓存入口的后端适配。",
        },
        "entries": entries,
    }


__all__ = [
    "DEFAULT_SCAN_ROOTS",
    "generate_cache_governance_inventory",
]
