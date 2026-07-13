#!/usr/bin/env python3
"""
文件路径: tools/diagnostics/compat_shim_surface_report.py
文件名: compat_shim_surface_report.py
主要功能/职责:
  - 基于 compat_surface_inventory 的 facts-only 扫描结果，生成"shim/迁移期薄入口"子清单，
    用于把"需要迁移后再删"的兼容面收口成可执行的动作卡片。

约束:
  - 只读扫描 + facts-only 落盘；不得改变任何生产交易语义；
  - 不触网；不引入新依赖；
  - 产物写入 runtime_data/（不纳入 git 追踪）。
"""

from __future__ import annotations

import ast
import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from share.utils.utc_time import utc_now

RUNTIME_DIR = Path("runtime_data")
INVENTORY_LAST = RUNTIME_DIR / "compat_surface_inventory_last.json"

OUT_LAST = RUNTIME_DIR / "compat_shim_surface_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "compat_shim_surface_history"


@dataclass(frozen=True)
class ShimCandidate:
    module: str
    path: str
    prod_refs: int
    tests_refs: int
    import_ref_count_prod: int
    import_ref_count_tests: int
    string_ref_count_prod: int
    string_ref_count_tests: int
    header_evidence: list[dict[str, Any]]
    prod_import_samples: list[dict[str, Any]]
    thin_facade_hint: bool
    migration_shim_hint: bool
    suggested_action: str


def _utcnow_iso() -> str:
    return utc_now().replace(microsecond=0).isoformat()


def _ensure_dir(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)


def _is_prod_path(p: str) -> bool:
    s = str(p or "").replace("\\", "/")
    return not (s.startswith("tests/") or s.startswith("test/") or "/tests/" in s)


def _read_json(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"expected JSON object: {path}")
    return obj


def _scan_thin_facade_hint(src: str, *, rel_path: str) -> bool:
    """
    Heuristic-only:
    - True 代表该文件更像"import surface / re-export / thin shim"。
    - False 代表存在较多实现性语句（函数/类/逻辑），更像"生产模块"，不应被当作 shim 直接删。
    """
    try:
        tree = ast.parse(src, filename=rel_path)
    except SyntaxError:
        return False

    func_or_class = 0
    non_import_stmt = 0

    for node in getattr(tree, "body", []) or []:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            func_or_class += 1
            continue
        # Docstring-only module: the Expr(str) is still an implementation-less surface.
        if isinstance(node, ast.Expr) and isinstance(getattr(node, "value", None), ast.Constant):
            if isinstance(getattr(node.value, "value", None), str):
                continue
        # __all__ assignment is still typical for re-export modules.
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            try:
                targets = []
                if isinstance(node, ast.Assign):
                    targets = list(node.targets or [])
                elif isinstance(node, ast.AnnAssign) and node.target is not None:
                    targets = [node.target]
                if any(isinstance(t, ast.Name) and t.id == "__all__" for t in targets):
                    continue
            except AttributeError:
                pass
        non_import_stmt += 1

    # Very conservative: only treat as "thin" when there is no implementation logic.
    return func_or_class == 0 and non_import_stmt == 0


def _load_source_text(repo_root: Path, rel_path: str) -> str | None:
    p = (repo_root / rel_path).resolve()
    if not p.exists() or not p.is_file():
        return None
    try:
        return p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _extract_shim_candidates(*, repo_root: Path, inventory: dict[str, Any]) -> list[ShimCandidate]:
    items = inventory.get("candidates") or []
    if not isinstance(items, list):
        return []

    out: list[ShimCandidate] = []
    for c in items:
        if not isinstance(c, dict):
            continue

        he = c.get("header_evidence") or []
        if not isinstance(he, list):
            he = []

        # Only keep entries that were flagged as shim-related in header evidence.
        kw_hits = {
            str(e.get("keyword", ""))
            for e in he
            if isinstance(e, dict) and str(e.get("keyword", "")) in {"shim", "migration shim"}
        }
        if not kw_hits:
            continue

        mod = str(c.get("module") or "").strip()
        path = str(c.get("path") or "").strip()
        if not mod or not path:
            continue

        import_prod = int(c.get("import_ref_count_prod", 0) or 0)
        import_tests = int(c.get("import_ref_count_tests", 0) or 0)
        str_prod = int(c.get("string_ref_count_prod", 0) or 0)
        str_tests = int(c.get("string_ref_count_tests", 0) or 0)

        prod_refs = int(import_prod + str_prod)
        tests_refs = int(import_tests + str_tests)

        # Keep a small set of real code import samples (exclude tests paths).
        samples: list[dict[str, Any]] = []
        for s in (c.get("import_ref_samples") or []):
            if not isinstance(s, dict):
                continue
            if _is_prod_path(str(s.get("path") or "")):
                samples.append(s)
        samples = samples[:8]

        src = _load_source_text(repo_root, path) or ""
        thin_hint = _scan_thin_facade_hint(src, rel_path=path) if src else False
        migration_hint = "migration shim" in kw_hits

        # Suggested action is intentionally conservative:
        # - We only auto-suggest deletion when there are *zero* in-repo references.
        # - For any prod references, we keep the item and rely on manual review + migration proof.
        if prod_refs <= 0 and tests_refs <= 0:
            suggested = "delete_candidate"
        elif prod_refs <= 0 and tests_refs > 0:
            suggested = "tests_only"
        else:
            suggested = "keep"

        out.append(
            ShimCandidate(
                module=mod,
                path=path,
                prod_refs=prod_refs,
                tests_refs=tests_refs,
                import_ref_count_prod=import_prod,
                import_ref_count_tests=import_tests,
                string_ref_count_prod=str_prod,
                string_ref_count_tests=str_tests,
                header_evidence=list(he),
                prod_import_samples=list(samples),
                thin_facade_hint=bool(thin_hint),
                migration_shim_hint=bool(migration_hint),
                suggested_action=str(suggested),
            )
        )

    # Highest production reach first.
    out.sort(key=lambda x: (-int(x.prod_refs), x.module))
    return out


def main() -> int:
    repo_root = Path(__file__).resolve().parents[2]
    if not INVENTORY_LAST.exists():
        raise SystemExit(
            f"missing {INVENTORY_LAST}; run tools/diagnostics/compat_surface_inventory.py first"
        )

    inv = _read_json(INVENTORY_LAST)
    run_id = str(uuid.uuid4())
    candidates = _extract_shim_candidates(repo_root=repo_root, inventory=inv)

    payload: dict[str, Any] = {
        "facts_only": True,
        "generated_at": _utcnow_iso(),
        "run_id": run_id,
        "source": str(INVENTORY_LAST),
        "summary": {
            "shim_candidates": int(len(candidates)),
            "suggest_delete_candidate": int(len([c for c in candidates if c.suggested_action == "delete_candidate"])),
            "thin_facade_hint_count": int(len([c for c in candidates if c.thin_facade_hint])),
            "migration_shim_hint_count": int(len([c for c in candidates if c.migration_shim_hint])),
        },
        "items": [
            {
                "module": c.module,
                "path": c.path,
                "prod_refs": int(c.prod_refs),
                "tests_refs": int(c.tests_refs),
                "import_ref_count_prod": int(c.import_ref_count_prod),
                "import_ref_count_tests": int(c.import_ref_count_tests),
                "string_ref_count_prod": int(c.string_ref_count_prod),
                "string_ref_count_tests": int(c.string_ref_count_tests),
                "thin_facade_hint": bool(c.thin_facade_hint),
                "migration_shim_hint": bool(c.migration_shim_hint),
                "header_evidence": list(c.header_evidence),
                "prod_import_samples": list(c.prod_import_samples),
                "suggested_action": str(c.suggested_action),
            }
            for c in candidates
        ],
    }

    _ensure_dir(OUT_HIST_DIR)
    OUT_LAST.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUT_HIST_DIR / f"{payload['generated_at'].replace(':', '').replace('-', '')}_{run_id}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print("compat_shim_surface_report ok")
    print("shim_candidates", len(candidates))
    print("wrote", OUT_LAST)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
