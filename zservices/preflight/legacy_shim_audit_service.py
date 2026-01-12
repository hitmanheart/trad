"""
文件路径: zservices/preflight/legacy_shim_audit_service.py
文件名: legacy_shim_audit_service.py
主要功能/职责: 只读扫描“生产链路代码”中的 scripts 依赖与 migration shim 依赖，生成 facts-only SSOT 报告用于反脑裂与去债治理。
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
OUT_LAST = RUNTIME_DIR / "legacy_shim_audit_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "legacy_shim_audit_history"


# A minimal, explicit shim allowlist. The goal is not to "ban shims forever",
# but to keep them visible, measurable and removable when references are gone.
KNOWN_SHIM_MODULES: dict[str, str] = {
    # shim -> canonical target
    "zservices.ai.rl_training_scheduler": "zservices.training.rl_training_runtime",
    "zservices.training.training_schedule_status_service": "config/training_schedule.json",
}


@dataclass(frozen=True)
class ImportFinding:
    path: str
    line: int
    col: int
    kind: str
    imported: str
    detail: str


def _resolve_repo_root() -> Path:
    # zservices/preflight -> repo root
    return Path(__file__).resolve().parents[2]


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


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
    except Exception:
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


def generate_legacy_shim_audit_report(
    *,
    repo_root: Path | None = None,
    include_paths: list[str] | None = None,
    write: bool = True,
) -> dict[str, Any]:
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
    out: dict[str, Any] = {
        "run_id": f"legacy_shim_audit_{run_id}",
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
        "scripts_imports_sample": [f.__dict__ for f in scripts_imports[:200]],
        "shim_imports_sample": [f.__dict__ for f in shim_imports[:200]],
        "other_suspicious_imports_sample": [f.__dict__ for f in other_suspects[:200]],
    }

    if write:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        _safe_write_json(OUT_LAST, out)
        _safe_write_json(OUT_HIST_DIR / f"{out['run_id']}_legacy_shim_audit.json", out)
        out.setdefault("artifacts", {})
        if isinstance(out["artifacts"], dict):
            out["artifacts"]["last"] = str(OUT_LAST).replace("\\", "/")
            out["artifacts"]["history_dir"] = str(OUT_HIST_DIR).replace("\\", "/")

    return out


__all__ = ["OUT_LAST", "OUT_HIST_DIR", "generate_legacy_shim_audit_report"]
