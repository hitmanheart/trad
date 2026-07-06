"""
文件路径: zservices/preflight/import_surface_audit_service.py
文件名: import_surface_audit_service.py
主要功能/职责: 只读扫描"生产链路代码"中的 scripts 依赖与迁移期导入面（migrate shims）依赖，生成 facts-only SSOT 报告用于反脑裂与去债治理。
"""

from __future__ import annotations

import ast
import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import NotRequired, TypedDict

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "import_surface_audit_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "import_surface_audit_history"


# A minimal, explicit shim allowlist. Keep this list small and removable.
KNOWN_SHIM_MODULES: dict[str, str] = {}


@dataclass(frozen=True)
class ImportFinding:
    path: str
    line: int
    col: int
    kind: str
    imported: str
    detail: str


class ImportFindingRow(TypedDict):
    path: str
    line: int
    col: int
    kind: str
    imported: str
    detail: str


class ImportSurfaceAuditInputs(TypedDict):
    repo_root: str
    include_paths: list[str]
    exclude_dirs: list[str]
    known_shim_modules: dict[str, str]
    scanned_py_files: int


class ImportSurfaceAuditSummary(TypedDict):
    scripts_import_findings: int
    shim_import_findings: int
    other_suspicious_import_findings: int


class ImportSurfaceAuditArtifacts(TypedDict):
    last: str
    history_dir: str


class ImportSurfaceAuditPayload(TypedDict):
    run_id: str
    generated_at: str
    facts_only: bool
    inputs: ImportSurfaceAuditInputs
    summary: ImportSurfaceAuditSummary
    status: str
    scripts_imports_sample: list[ImportFindingRow]
    shim_imports_sample: list[ImportFindingRow]
    other_suspicious_imports_sample: list[ImportFindingRow]
    artifacts: NotRequired[ImportSurfaceAuditArtifacts]


def _resolve_repo_root() -> Path:
    # zservices/preflight -> repo root
    return Path(__file__).resolve().parents[2]


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _finding_to_row(finding: ImportFinding) -> ImportFindingRow:
    return {
        "path": finding.path,
        "line": finding.line,
        "col": finding.col,
        "kind": finding.kind,
        "imported": finding.imported,
        "detail": finding.detail,
    }


def _iter_python_files(*, repo_root: Path, include_roots: list[Path], exclude_dirs: set[str]) -> list[Path]:
    out: list[Path] = []
    for root in include_roots:
        root = root.resolve()
        if not root.exists():
            continue
        if root.is_file() and root.suffix == ".py":
            parts = set(root.parts)
            if any(d in parts for d in exclude_dirs):
                continue
            out.append(root)
            continue
        for p in root.rglob("*.py"):
            parts = set(p.parts)
            if any(d in parts for d in exclude_dirs):
                continue
            out.append(p)
    # de-dup
    uniq: dict[str, Path] = {}
    for p in out:
        uniq[str(p)] = p
    return list(uniq.values())


def _scan_imports_in_file(*, path: Path) -> list[ImportFinding]:
    try:
        src = path.read_text(encoding="utf-8")
    except OSError:
        return []

    try:
        tree = ast.parse(src, filename=str(path))
    except SyntaxError:
        # facts-only：语法错误交给语法闸门
        return []

    findings: list[ImportFinding] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names or []:
                mod = str(alias.name or "").strip()
                if mod:
                    findings.append(
                        ImportFinding(
                            path=str(path).replace("\\", "/"),
                            line=int(getattr(node, "lineno", 0) or 0),
                            col=int(getattr(node, "col_offset", 0) or 0),
                            kind="import",
                            imported=mod,
                            detail=f"import {mod}",
                        )
                    )
        if isinstance(node, ast.ImportFrom):
            mod = str(node.module or "").strip()
            if not mod:
                continue
            names = [str(a.name or "").strip() for a in (node.names or []) if str(a.name or "").strip()]
            suffix = f" import {', '.join(names)}" if names else ""
            findings.append(
                ImportFinding(
                    path=str(path).replace("\\", "/"),
                    line=int(getattr(node, "lineno", 0) or 0),
                    col=int(getattr(node, "col_offset", 0) or 0),
                    kind="import_from",
                    imported=mod,
                    detail=f"from {mod}{suffix}",
                )
            )

    return findings


def generate_import_surface_audit_report(
    *,
    repo_root: Path | None = None,
    include_paths: list[str] | None = None,
    write: bool = True,
) -> ImportSurfaceAuditPayload:
    """Generate facts-only SSOT about scripts-imports and migration shim usage.

    This does NOT change any trading behavior; it only scans source code.
    """

    root = Path(repo_root) if repo_root is not None else _resolve_repo_root()
    root = root.resolve()

    include_default = [
        "zservices",
        "zui",
        "zcore",
        "zinfra",
        "bootstrap_app_services.py",
        "web_ui.py",
        "app.py",
    ]
    include = [str(x) for x in (include_paths or include_default)]
    include_roots = [root / p for p in include]

    exclude_dirs = {
        ".git",
        ".venv",
        "__pycache__",
        "runtime_data",
        "reports",
        ".mypy_cache",
    }

    files = _iter_python_files(repo_root=root, include_roots=include_roots, exclude_dirs=exclude_dirs)
    raw_findings: list[ImportFinding] = []
    for p in files:
        raw_findings.extend(_scan_imports_in_file(path=p))

    scripts_imports: list[ImportFinding] = []
    shim_imports: list[ImportFinding] = []
    other_suspects: list[ImportFinding] = []

    for f in raw_findings:
        imp = str(f.imported or "").strip()
        if imp.startswith("scripts."):
            scripts_imports.append(f)
            continue
        if imp in KNOWN_SHIM_MODULES:
            shim_imports.append(f)
            continue
        # defensive: importing the scripts package itself is also suspicious
        if imp == "scripts":
            other_suspects.append(f)

    run_id = uuid.uuid4().hex[:12]
    out: ImportSurfaceAuditPayload = {
        "run_id": f"import_surface_audit_{run_id}",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "facts_only": True,
        "inputs": {
            "repo_root": str(root).replace("\\", "/"),
            "include_paths": list(include),
            "exclude_dirs": sorted(exclude_dirs),
            "known_shim_modules": dict(KNOWN_SHIM_MODULES),
            "scanned_py_files": int(len(files)),
        },
        "summary": {
            "scripts_import_findings": int(len(scripts_imports)),
            "shim_import_findings": int(len(shim_imports)),
            "other_suspicious_import_findings": int(len(other_suspects)),
        },
        "status": "ok" if (not scripts_imports and not other_suspects) else "suspicious",
        "scripts_imports_sample": [_finding_to_row(f) for f in scripts_imports[:200]],
        "shim_imports_sample": [_finding_to_row(f) for f in shim_imports[:200]],
        "other_suspicious_imports_sample": [_finding_to_row(f) for f in other_suspects[:200]],
    }

    if write:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        _safe_write_json(OUT_LAST, out)
        _safe_write_json(OUT_HIST_DIR / f"{out['run_id']}_import_surface_audit.json", out)
        out["artifacts"] = {
            "last": str(OUT_LAST).replace("\\", "/"),
            "history_dir": str(OUT_HIST_DIR).replace("\\", "/"),
        }

    return out


__all__ = ["OUT_LAST", "OUT_HIST_DIR", "generate_import_surface_audit_report"]
