#!/usr/bin/env python3
"""
文件路径：tools/checks/no_scripts_imports_gate.py
文件名：no_scripts_imports_gate.py
主要功能/职责：对"生产链路代码"做只读扫描，强制禁止 import scripts.*（以及 import scripts 本体），用于防脑裂与发布级质量闸门。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

_IMPORT_SURFACE_AUDIT_IMPORT_ERROR: BaseException | None = None
_generate_import_surface_audit_report: Callable[..., object] | None
try:
    from zservices.preflight.governance_inventory.index_service import (
        generate_import_surface_audit_report as _generate_import_surface_audit_report,
    )
except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError) as exc:
    _IMPORT_SURFACE_AUDIT_IMPORT_ERROR = exc
    _generate_import_surface_audit_report = None


def _as_int(v: Any) -> int:
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return 0


def main() -> int:
    if _IMPORT_SURFACE_AUDIT_IMPORT_ERROR is not None or _generate_import_surface_audit_report is None:
        print(f"[no_scripts_imports_gate] IMPORT_ERROR: {_IMPORT_SURFACE_AUDIT_IMPORT_ERROR}")
        return 2

    report = _generate_import_surface_audit_report(write=False)
    if not isinstance(report, dict):
        print("[no_scripts_imports_gate] INVALID_REPORT: not a dict")
        return 2

    summary = report.get("summary")
    if not isinstance(summary, dict):
        print("[no_scripts_imports_gate] INVALID_REPORT: missing summary")
        return 2

    scripts_findings = _as_int(summary.get("scripts_import_findings"))
    other_suspects = _as_int(summary.get("other_suspicious_import_findings"))

    if scripts_findings or other_suspects:
        print(
            "[no_scripts_imports_gate] FAIL: production code must not import scripts.*"
        )
        print(f"[no_scripts_imports_gate] scripts_import_findings={scripts_findings}")
        print(
            f"[no_scripts_imports_gate] other_suspicious_import_findings={other_suspects}"
        )

        for key in ("scripts_imports_sample", "other_suspicious_imports_sample"):
            sample = report.get(key)
            if not isinstance(sample, list) or not sample:
                continue
            print(f"[no_scripts_imports_gate] {key} (top {min(len(sample), 20)}):")
            for item in sample[:20]:
                if not isinstance(item, dict):
                    continue
                path = item.get("path")
                line = item.get("line")
                detail = item.get("detail")
                print(f"  - {path}:{line} {detail}")

        return 1

    print("[no_scripts_imports_gate] OK: no scripts imports in production chain")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
