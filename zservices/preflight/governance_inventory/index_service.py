"""
文件路径：zservices/preflight/governance_inventory/index_service.py
文件名：index_service.py
文件职责：
- 作为 preflight/governance_inventory 子域的 canonical 入口；
- 统一收口 cache governance、formal fallback、raw snapshot coverage、import surface audit 四类只读治理脚本的 import surface；
- 不改变任何服务的扫描口径、输出 schema 或写入语义。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from zservices.preflight.cache_governance_inventory_service import (
    DEFAULT_SCAN_ROOTS as CACHE_DEFAULT_SCAN_ROOTS,
    generate_cache_governance_inventory,
)
from zservices.preflight.formal_fallback_inventory_service import (
    DEFAULT_SCAN_ROOTS as FALLBACK_DEFAULT_SCAN_ROOTS,
    generate_formal_fallback_inventory,
)
from zservices.preflight.import_surface_audit_service import (
    OUT_HIST_DIR as IMPORT_SURFACE_AUDIT_OUT_HIST_DIR,
    OUT_LAST as IMPORT_SURFACE_AUDIT_OUT_LAST,
    generate_import_surface_audit_report,
)
from zservices.preflight.raw_snapshot_coverage_audit_service import (
    OUT_LAST_DEFAULT as RAW_SNAPSHOT_OUT_LAST_DEFAULT,
    RawSnapshotCoveragePayload,
    generate_raw_snapshot_coverage_audit_report,
)

JsonObject = Mapping[str, object]


def generate_governance_inventory(
    *,
    inventory_kind: str,
    project_root: str | Path = ".",
    scan_roots: tuple[str, ...] | None = None,
    limit: int = 500,
    write: bool = False,
    end_day: str | None = None,
    lookback_years: float = 3.0,
    include_paths: list[str] | None = None,
) -> JsonObject:
    kind = str(inventory_kind or "").strip().lower()
    if kind == "cache_governance":
        roots = scan_roots or CACHE_DEFAULT_SCAN_ROOTS
        return generate_cache_governance_inventory(
            project_root=Path(project_root),
            scan_roots=roots,
            limit=int(limit),
        )
    if kind == "formal_fallback":
        roots = scan_roots or FALLBACK_DEFAULT_SCAN_ROOTS
        return generate_formal_fallback_inventory(
            repo_root=Path(project_root),
            scan_roots=roots,
            write=write,
        )
    if kind == "raw_snapshot_coverage":
        return generate_raw_snapshot_coverage_audit_report(
            end_day=end_day,
            lookback_years=float(lookback_years),
            write=write,
        )
    if kind == "import_surface_audit":
        return generate_import_surface_audit_report(
            repo_root=Path(project_root),
            include_paths=include_paths,
            write=write,
        )
    raise ValueError(f"unsupported_inventory_kind:{inventory_kind}")


__all__ = [
    "CACHE_DEFAULT_SCAN_ROOTS",
    "FALLBACK_DEFAULT_SCAN_ROOTS",
    "IMPORT_SURFACE_AUDIT_OUT_HIST_DIR",
    "IMPORT_SURFACE_AUDIT_OUT_LAST",
    "RAW_SNAPSHOT_OUT_LAST_DEFAULT",
    "RawSnapshotCoveragePayload",
    "generate_governance_inventory",
    "generate_cache_governance_inventory",
    "generate_formal_fallback_inventory",
    "generate_import_surface_audit_report",
    "generate_raw_snapshot_coverage_audit_report",
]
