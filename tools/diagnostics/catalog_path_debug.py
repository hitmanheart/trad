"""
File: tools/diagnostics/catalog_path_debug.py
Purpose: Help diagnose CatalogService / path configuration issues (manual tool).

Design:
- Default is offline + read-only. It does not download data.
- It can optionally try to resolve the DI container and run a directory scan,
  but that is behind an explicit flag.
"""

from __future__ import annotations

import argparse
import importlib
import json
import sys
from pathlib import Path
from typing import Any, cast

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


def _safe_exists(p: Path) -> bool:
    try:
        return p.exists()
    except OSError:
        return False


def build_report(*, data_type: str, scan_catalog: bool) -> dict[str, Any]:
    from config.path_manager import get_path_manager
    from share.types import DataType
    from zservices.data.core.unified_storage_layout import get_raw_subdir

    pm = get_path_manager()

    report: dict[str, Any] = {
        "data_type": data_type,
        "configured": {},
        "path_manager": {},
        "all_data_types": {},
        "catalog_scan": {"enabled": bool(scan_catalog), "ok": None, "error": None, "count": None},
    }

    try:
        dt = DataType(str(data_type))
        raw_root = pm.get_data_dir("raw")
        rel = get_raw_subdir(dt)
        configured = raw_root / rel
        report["configured"] = {"raw_rel_dir": rel, "raw_dir": str(configured), "exists": _safe_exists(configured)}
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
        report["configured"] = {"error": f"{type(e).__name__}: {e}"}

    # A couple of common canonical roots.
    report["path_manager"] = {
        "trad_data_root": str(pm.get_trad_data_root()),
        "raw_root": str(pm.get_data_dir("raw")),
        "metadata_root": str(pm.get_data_dir("metadata")),
    }

    # Summarize all SSOT data types (unified/raw layout).
    raw_root = pm.get_data_dir("raw")
    for dt in DataType:
        rel = get_raw_subdir(dt)
        p = raw_root / rel
        report["all_data_types"][dt.value] = {"raw_rel_dir": rel, "raw_dir": str(p), "exists": _safe_exists(p)}

    if scan_catalog:
        try:
            from zinfra.di.bootstrap import get_initialized_container
            from zinfra.interfaces.data_catalog_service import IDataCatalogService

            container = cast(Any, get_initialized_container())
            catalog = container.get(IDataCatalogService)
            entries = catalog.scan_data_directory(data_type)
            report["catalog_scan"].update({"ok": True, "count": int(len(entries))})
        except (ImportError, OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
            report["catalog_scan"].update({"ok": False, "error": f"{type(e).__name__}: {e}"})

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Catalog/path diagnostics (manual).")
    parser.add_argument("--data-type", default="stock", help="Data type to inspect (default: stock).")
    parser.add_argument(
        "--scan-catalog",
        action="store_true",
        help="Also resolve DI container and call CatalogService.scan_data_directory (may be slower).",
    )
    args = parser.parse_args()

    report = build_report(data_type=str(args.data_type), scan_catalog=bool(args.scan_catalog))
    print(json.dumps(report, ensure_ascii=False, indent=2))

    # Fail-fast: if catalog scan was requested and failed, return non-zero.
    if report["catalog_scan"]["enabled"] and not report["catalog_scan"]["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
