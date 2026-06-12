#!/usr/bin/env python3
"""
文件路径: tools/diagnostics/compat_surface_inventory.py
文件名: compat_surface_inventory.py
主要功能/职责: 只读扫描仓库中的"兼容面/旧入口/迁移期 shim 线索"，生成 facts-only SSOT 报告，
用于决定哪些可以立即删除、哪些必须先迁移后再删（避免误删影响生产语义）。
"""

from __future__ import annotations

import ast
import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "compat_surface_inventory_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "compat_surface_inventory_history"


# Heuristic keywords: only used to locate *candidates* (not to decide deletion).
KEYWORDS = [
    "migration shim",
    "shim",
    "legacy",
    "Deprecated",
    "DEPRECATED",
    "backward-compat",
    "backward compatibility",
    "compatibility",
    "compat",
]


INCLUDE_SCAN_ROOTS = [
    "zservices",
    "zcore",
    "zinfra",
    "strategies",
    "trad_data",
    "share",
    "zui",
    "app.py",
    "web_ui.py",
    "bootstrap_app_services.py",
    "tests",
]

# Only consider non-test code as *candidates* to avoid false positives such as
# pytest's implicit `tests/conftest.py` loading (no import refs needed).
INCLUDE_CANDIDATE_PREFIXES = (
    "zservices/",
    "zcore/",
    "zinfra/",
    "strategies/",
    "trad_data/",
    "share/",
    "zui/",
)

EXCLUDE_DIRS = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".import_linter_cache",
    "runtime_data",
    "backups",
    "docker_data",
    "data_cache",
    "reports",
    "results",
    "evaluation_results",
    "hpo_results",
    ".benchmarks",
    "temp",
    "cache",
}


EXCLUDE_PREFIXES = {
    # Huge raw data dirs (facts-only scan should stay fast and deterministic).
    "trad_data/unified/raw",
    "trad_data/unified/minute",
}


@dataclass(frozen=True)
class ImportFinding:
    path: str
    line: int
    kind: str
    detail: str


def _repo_root() -> Path:
    # tools/diagnostics -> tools -> repo root
    return Path(__file__).resolve().parents[2]


def _is_excluded(path: Path, *, repo_root: Path) -> bool:
    try:
        rel = path.resolve().relative_to(repo_root.resolve())
    except (OSError, ValueError):
        return True

    if any(p in EXCLUDE_DIRS for p in rel.parts):
        return True

    s = str(rel).replace("\\", "/")
    for ex in EXCLUDE_PREFIXES:
        if s == ex or s.startswith(ex + "/"):
            return True
    return False


def _iter_python_files(*, repo_root: Path) -> list[Path]:
    out: list[Path] = []
    for inc in INCLUDE_SCAN_ROOTS:
        p = (repo_root / inc).resolve()
        if not p.exists():
            continue
        if p.is_file() and p.suffix == ".py":
            out.append(p)
            continue
        if p.is_dir():
            for f in p.rglob("*.py"):
                if _is_excluded(f, repo_root=repo_root):
                    continue
                out.append(f)
    uniq = {str(p): p for p in out}
    return list(uniq.values())


def _path_to_module(*, rel_path: str) -> str | None:
    parts = [p for p in str(rel_path).replace("\\", "/").split("/") if p]
    if not parts:
        return None
    if parts[-1] == "__init__.py":
        parts = parts[:-1]
    elif parts[-1].endswith(".py"):
        parts[-1] = parts[-1][:-3]
    if not parts:
        return None
    return ".".join(parts)


def _scan_keywords_in_header(*, src: str) -> list[dict[str, Any]]:
    head = "\n".join(src.splitlines()[:120])
    hits: list[dict[str, Any]] = []
    for kw in KEYWORDS:
        if kw not in head:
            continue
        for i, line in enumerate(head.splitlines(), 1):
            if kw in line:
                hits.append({"line": i, "keyword": kw, "excerpt": line.strip()[:200]})
                break
    return hits


def _scan_imports_in_file(
    *,
    rel_path: str,
    src: str,
    candidate_modules: set[str],
    file_module: str | None,
) -> dict[str, list[ImportFinding]]:
    out: dict[str, list[ImportFinding]] = {m: [] for m in candidate_modules}
    try:
        tree = ast.parse(src, filename=rel_path)
    except SyntaxError:
        return out

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names or []:
                name = str(getattr(alias, "name", "") or "").strip()
                if name in candidate_modules:
                    out[name].append(
                        ImportFinding(
                            path=str(rel_path),
                            line=int(getattr(node, "lineno", 0) or 0),
                            kind="import",
                            detail=f"import {name}",
                        )
                    )
        elif isinstance(node, ast.ImportFrom):
            raw_mod = str(getattr(node, "module", "") or "").strip()
            level = int(getattr(node, "level", 0) or 0)
            names = [str(a.name) for a in (node.names or []) if getattr(a, "name", None)]

            # Resolve relative imports best-effort so we can attribute imports to the
            # correct fully-qualified module.
            resolved_mod = raw_mod
            if level > 0 and file_module:
                # For __init__.py, file_module is already a package. For normal modules,
                # the package is its parent.
                if rel_path.endswith("/__init__.py"):
                    pkg = file_module
                else:
                    pkg = file_module.rsplit(".", 1)[0] if "." in file_module else ""

                parts = [p for p in pkg.split(".") if p]
                # Python semantics: level=1 means current package; level=2 means parent, etc.
                up = max(level - 1, 0)
                if up <= len(parts):
                    parts = parts[: len(parts) - up]
                else:
                    parts = []
                if raw_mod:
                    parts.extend([p for p in raw_mod.split(".") if p])
                resolved_mod = ".".join(parts) if parts else raw_mod

            if resolved_mod in candidate_modules:
                out[resolved_mod].append(
                    ImportFinding(
                        path=str(rel_path),
                        line=int(getattr(node, "lineno", 0) or 0),
                        kind="import_from",
                        detail=f"from {resolved_mod} import {', '.join(names)}",
                    )
                )

            # Also treat `from pkg import submodule` as a reference to `pkg.submodule`
            # when such a module exists in the candidate set. This reduces false
            # "tests_only" classification for modules imported via package re-export.
            if resolved_mod and names:
                for n in names:
                    child = f"{resolved_mod}.{n}".strip(".")
                    if child in candidate_modules:
                        out[child].append(
                            ImportFinding(
                                path=str(rel_path),
                                line=int(getattr(node, "lineno", 0) or 0),
                                kind="import_from_submodule",
                                detail=f"from {resolved_mod} import {n}  # treated as module {child}",
                            )
                        )
    return out


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def generate_compat_surface_inventory_report(
    *,
    repo_root: Path | None = None,
    write: bool = True,
) -> dict[str, Any]:
    """Generate facts-only inventory for compat/legacy/shim surfaces."""
    root = (Path(repo_root) if repo_root is not None else _repo_root()).resolve()

    files = _iter_python_files(repo_root=root)

    # Pass 1: build candidate module set from keyword hits in file headers.
    candidates: dict[str, dict[str, Any]] = {}
    for f in files:
        rel = str(f.resolve().relative_to(root)).replace("\\", "/")
        if rel.startswith("tests/"):
            continue
        if not rel.startswith(INCLUDE_CANDIDATE_PREFIXES):
            # Be conservative: only inventory candidate surfaces in code roots.
            continue
        try:
            src = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        hits = _scan_keywords_in_header(src=src)
        if not hits:
            continue
        mod = _path_to_module(rel_path=rel)
        if not mod:
            continue
        candidates[mod] = {"module": mod, "path": rel, "header_evidence": hits}

    candidate_modules = set(candidates.keys())

    # Pass 2: count import refs + string refs across scanned files.
    import_refs: dict[str, list[ImportFinding]] = {m: [] for m in candidate_modules}
    string_refs_total: dict[str, int] = {m: 0 for m in candidate_modules}
    string_refs_prod: dict[str, int] = {m: 0 for m in candidate_modules}
    string_refs_tests: dict[str, int] = {m: 0 for m in candidate_modules}

    for f in files:
        rel = str(f.resolve().relative_to(root)).replace("\\", "/")
        try:
            src = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        in_tests = rel.startswith("tests/")

        for m in candidate_modules:
            c = src.count(m)
            if c:
                string_refs_total[m] += c
                if in_tests:
                    string_refs_tests[m] += c
                else:
                    string_refs_prod[m] += c

        file_module = _path_to_module(rel_path=rel)
        per_file = _scan_imports_in_file(
            rel_path=rel,
            src=src,
            candidate_modules=candidate_modules,
            file_module=file_module,
        )
        for m, finds in per_file.items():
            import_refs[m].extend(finds)

    rows: list[dict[str, Any]] = []
    for m in sorted(candidate_modules):
        finds = import_refs.get(m, [])
        prod_imports = [x for x in finds if not str(x.path).startswith("tests/")]
        test_imports = [x for x in finds if str(x.path).startswith("tests/")]

        suggested = "keep"
        if not finds and string_refs_total.get(m, 0) == 0:
            suggested = "delete_candidate"
        elif not prod_imports and test_imports:
            suggested = "tests_only"

        row = dict(candidates.get(m) or {})
        row.update(
            {
                "import_ref_count_total": int(len(finds)),
                "import_ref_count_prod": int(len(prod_imports)),
                "import_ref_count_tests": int(len(test_imports)),
                "import_ref_samples": [x.__dict__ for x in finds[:20]],
                "string_ref_count_total": int(string_refs_total.get(m, 0)),
                "string_ref_count_prod": int(string_refs_prod.get(m, 0)),
                "string_ref_count_tests": int(string_refs_tests.get(m, 0)),
                "suggested_action": suggested,
            }
        )
        rows.append(row)

    run_id = uuid.uuid4().hex[:12]
    out: dict[str, Any] = {
        "run_id": f"compat_surface_inventory_{run_id}",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "facts_only": True,
        "inputs": {
            "include_scan_roots": list(INCLUDE_SCAN_ROOTS),
            "include_candidate_prefixes": list(INCLUDE_CANDIDATE_PREFIXES),
            "exclude_dirs": sorted(EXCLUDE_DIRS),
            "exclude_prefixes": sorted(EXCLUDE_PREFIXES),
            "keywords": list(KEYWORDS),
            "scanned_py_files": int(len(files)),
            "repo_root": str(root).replace("\\", "/"),
        },
        "summary": {
            "candidates": int(len(rows)),
            "suggest_delete_candidate": int(
                sum(1 for r in rows if r.get("suggested_action") == "delete_candidate")
            ),
            "suggest_tests_only": int(sum(1 for r in rows if r.get("suggested_action") == "tests_only")),
        },
        "candidates": rows,
    }

    if write:
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        OUT_HIST_DIR.mkdir(parents=True, exist_ok=True)
        _safe_write_json(OUT_LAST, out)
        _safe_write_json(OUT_HIST_DIR / f"{out['run_id']}.json", out)
        out.setdefault("artifacts", {})
        if isinstance(out["artifacts"], dict):
            out["artifacts"]["last"] = str(OUT_LAST).replace("\\", "/")
            out["artifacts"]["history_dir"] = str(OUT_HIST_DIR).replace("\\", "/")

    return out


def main() -> int:
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    report = generate_compat_surface_inventory_report(write=True)
    summ = report.get("summary") if isinstance(report, dict) else {}
    print("compat_surface_inventory ok")
    if isinstance(summ, dict):
        print("candidates", summ.get("candidates"))
        print("delete_candidate", summ.get("suggest_delete_candidate"))
        print("tests_only", summ.get("suggest_tests_only"))
    art = report.get("artifacts") if isinstance(report, dict) else {}
    if isinstance(art, dict) and art.get("last"):
        print("wrote", art.get("last"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
