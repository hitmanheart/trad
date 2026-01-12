"""
文件路径: zservices/preflight/invisible_mainline_scan_service.py
文件名: invisible_mainline_scan_service.py
主要功能/职责: 只读扫描代码库中可能绕开 scheduler→trading_plan_generation_service 的“隐形主线”入口，生成 facts-only SSOT 报告用于反脑裂与治理。
"""

from __future__ import annotations

import ast
import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "invisible_mainline_scan_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "invisible_mainline_scan_history"


TARGET_MODULE = "zservices.trading.trading_plan_generation_service"
TARGET_FUNC = "generate_trading_plan_for_date"


@dataclass(frozen=True)
class ScanFinding:
    path: str
    line: int
    col: int
    kind: str
    detail: str


def _resolve_repo_root() -> Path:
    # zservices/preflight -> repo root
    return Path(__file__).resolve().parents[2]


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _iter_python_files(*, repo_root: Path, exclude_dirs: set[str]) -> list[Path]:
    out: list[Path] = []
    for p in repo_root.rglob("*.py"):
        parts = set(p.parts)
        if any(d in parts for d in exclude_dirs):
            continue
        out.append(p)
    return out


def _scan_file_for_target_calls(*, path: Path) -> list[ScanFinding]:
    """Scan a single python file for direct calls/imports of TARGET_FUNC."""
    try:
        src = path.read_text(encoding="utf-8")
    except Exception:
        return []

    try:
        tree = ast.parse(src, filename=str(path))
    except SyntaxError:
        # facts-only：语法错误本身不在本扫描职责内，交给语法闸门处理
        return []

    imported_names: set[str] = set()
    imported_modules: set[str] = set()
    findings: list[ScanFinding] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and str(node.module or "") == TARGET_MODULE:
            for alias in node.names or []:
                if alias.name == TARGET_FUNC:
                    imported_names.add(str(alias.asname or alias.name))
                    findings.append(
                        ScanFinding(
                            path=str(path).replace("\\", "/"),
                            line=int(getattr(node, "lineno", 0) or 0),
                            col=int(getattr(node, "col_offset", 0) or 0),
                            kind="import_from",
                            detail=f"from {TARGET_MODULE} import {TARGET_FUNC}",
                        )
                    )

        if isinstance(node, ast.Import):
            for alias in node.names or []:
                if alias.name == TARGET_MODULE:
                    imported_modules.add(str(alias.asname or alias.name))
                    findings.append(
                        ScanFinding(
                            path=str(path).replace("\\", "/"),
                            line=int(getattr(node, "lineno", 0) or 0),
                            col=int(getattr(node, "col_offset", 0) or 0),
                            kind="import_module",
                            detail=f"import {TARGET_MODULE}",
                        )
                    )

        if isinstance(node, ast.Call):
            fn = node.func
            # direct call: generate_trading_plan_for_date(...)
            if isinstance(fn, ast.Name) and str(fn.id) in imported_names:
                findings.append(
                    ScanFinding(
                        path=str(path).replace("\\", "/"),
                        line=int(getattr(node, "lineno", 0) or 0),
                        col=int(getattr(node, "col_offset", 0) or 0),
                        kind="call",
                        detail=f"{TARGET_FUNC}(...)",  # facts-only summary
                    )
                )
            # module call: tpg.generate_trading_plan_for_date(...)
            if isinstance(fn, ast.Attribute) and str(fn.attr) == TARGET_FUNC:
                base = fn.value
                if isinstance(base, ast.Name) and str(base.id) in imported_modules:
                    findings.append(
                        ScanFinding(
                            path=str(path).replace("\\", "/"),
                            line=int(getattr(node, "lineno", 0) or 0),
                            col=int(getattr(node, "col_offset", 0) or 0),
                            kind="call",
                            detail=f"{base.id}.{TARGET_FUNC}(...)",
                        )
                    )

    return findings


def generate_invisible_mainline_scan_report(
    *,
    repo_root: Path | None = None,
    allowed_paths: list[str] | None = None,
    write: bool = True,
) -> dict[str, Any]:
    """Generate facts-only SSOT report about potential invisible mainlines.

    This does NOT change any trading behavior; it only scans source code.
    """
    root = Path(repo_root) if repo_root is not None else _resolve_repo_root()
    root = root.resolve()

    allowed_default = [
        "zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py",
        "zservices/trading/trading_plan_generation_service.py",
    ]
    allowed = [str(p).replace("\\", "/") for p in (allowed_paths or allowed_default)]
    allowed_set = set(allowed)

    exclude_dirs = {
        ".git",
        ".venv",
        "__pycache__",
        "runtime_data",
        "reports",
    }

    files = _iter_python_files(repo_root=root, exclude_dirs=exclude_dirs)
    findings: list[ScanFinding] = []
    for p in files:
        findings.extend(_scan_file_for_target_calls(path=p))

    suspicious: list[ScanFinding] = []
    allowed_hits: list[ScanFinding] = []
    for f in findings:
        rel = str(Path(f.path).resolve().relative_to(root)).replace("\\", "/")
        if rel in allowed_set or rel.startswith("tests/"):
            allowed_hits.append(f)
        else:
            suspicious.append(f)

    run_id = uuid.uuid4().hex[:12]
    out: dict[str, Any] = {
        "run_id": f"invisible_mainline_scan_{run_id}",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "facts_only": True,
        "inputs": {
            "repo_root": str(root).replace("\\", "/"),
            "target": f"{TARGET_MODULE}.{TARGET_FUNC}",
            "allowed_paths": list(allowed),
            "exclude_dirs": sorted(exclude_dirs),
            "scanned_py_files": int(len(files)),
        },
        "summary": {
            "total_findings": int(len(findings)),
            "allowed_findings": int(len(allowed_hits)),
            "suspicious_findings": int(len(suspicious)),
        },
        "status": "ok" if not suspicious else "suspicious",
        "suspicious_findings_sample": [f.__dict__ for f in suspicious[:20]],
    }

    if write:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        _safe_write_json(OUT_LAST, out)
        _safe_write_json(
            OUT_HIST_DIR / f"{out['run_id']}_invisible_mainline_scan.json",
            out,
        )
        out.setdefault("artifacts", {})
        if isinstance(out["artifacts"], dict):
            out["artifacts"]["last"] = str(OUT_LAST).replace("\\", "/")
            out["artifacts"]["history_dir"] = str(OUT_HIST_DIR).replace("\\", "/")

    return out


__all__ = ["OUT_LAST", "OUT_HIST_DIR", "generate_invisible_mainline_scan_report"]
