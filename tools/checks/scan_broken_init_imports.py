"""
File: tools/checks/scan_broken_init_imports.py
Purpose: Find likely "broken fake import surfaces" where a package __init__.py
         does relative imports to modules that do not exist in-repo.

This is evidence-only tooling for legacy/shim cleanup. It does not import the
package (static scan only), and it does not modify files.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any, TypedDict


class BrokenInitImport(TypedDict):
    init_path: str
    lineno: int
    module: str
    missing: str
    line: str


class BrokenInitImportReport(TypedDict):
    metadata: dict[str, Any]
    summary: dict[str, Any]
    findings: list[BrokenInitImport]


_RE_FROM_REL = re.compile(r"^\s*from\s+\.(?P<mod>[a-zA-Z_][\w\.]*)\s+import\s+")
_RE_FROM_DOT_IMPORT = re.compile(r"^\s*from\s+\.\s+import\s+(?P<mod>[a-zA-Z_][\w]*)")


def _read_lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()


def _module_exists(pkg_dir: Path, module: str) -> bool:
    # module can be "a", "a.b", etc relative to pkg_dir.
    parts = module.split(".")
    cur = pkg_dir
    for i, part in enumerate(parts):
        # Prefer package directory
        pkg_path = cur / part
        if pkg_path.is_dir():
            init_py = pkg_path / "__init__.py"
            if init_py.exists():
                cur = pkg_path
                continue
            # namespace packages are allowed in Python, but in this repo we treat
            # missing __init__.py as likely accidental.
            return False

        # Or a .py module at the final segment
        mod_py = cur / f"{part}.py"
        if mod_py.exists():
            return i == len(parts) - 1

        return False
    return True


def build_report(repo_root: Path) -> BrokenInitImportReport:
    findings: list[BrokenInitImport] = []
    scanned = 0

    for init_py in sorted(repo_root.rglob("__init__.py")):
        rel = str(init_py.relative_to(repo_root)).replace(os.sep, "/")
        if rel.startswith(".git/"):
            continue
        if "/__pycache__/" in rel:
            continue
        scanned += 1

        pkg_dir = init_py.parent
        for idx, line in enumerate(_read_lines(init_py), start=1):
            m = _RE_FROM_REL.match(line)
            if m:
                mod = m.group("mod")
                if not _module_exists(pkg_dir, mod):
                    missing = str((pkg_dir / mod.split(".")[0]).relative_to(repo_root)).replace(
                        os.sep, "/"
                    )
                    findings.append(
                        {
                            "init_path": rel,
                            "lineno": idx,
                            "module": mod,
                            "missing": missing,
                            "line": line.strip(),
                        }
                    )
                continue

            m2 = _RE_FROM_DOT_IMPORT.match(line)
            if m2:
                mod = m2.group("mod")
                if not _module_exists(pkg_dir, mod):
                    missing = str((pkg_dir / mod).relative_to(repo_root)).replace(os.sep, "/")
                    findings.append(
                        {
                            "init_path": rel,
                            "lineno": idx,
                            "module": mod,
                            "missing": missing,
                            "line": line.strip(),
                        }
                    )

    findings.sort(key=lambda x: (x["init_path"], x["lineno"], x["module"]))
    return {
        "metadata": {"repo_root": str(repo_root)},
        "summary": {"init_files_scanned": scanned, "findings": len(findings)},
        "findings": findings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan __init__.py for broken relative imports.")
    parser.add_argument(
        "--write-json",
        dest="write_json",
        default="",
        help="Write report JSON to the given path (e.g., runtime_data/broken_init_imports_last.json).",
    )
    parser.add_argument(
        "--max",
        type=int,
        default=80,
        help="Print at most N findings to stdout (default: 80).",
    )
    args = parser.parse_args()

    repo_root = Path(".").resolve()
    report = build_report(repo_root)

    if args.write_json:
        out = Path(args.write_json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    limit = max(0, int(args.max))
    for f in report["findings"][:limit]:
        print(f'{f["init_path"]}:{f["lineno"]}  missing={f["module"]}  line={f["line"]}')
    print("init_files_scanned:", report["summary"]["init_files_scanned"])
    print("findings:", report["summary"]["findings"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
