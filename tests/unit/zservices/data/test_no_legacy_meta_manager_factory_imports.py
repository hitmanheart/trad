"""
文件路径：tests/unit/zservices/data/test_no_legacy_meta_manager_factory_imports.py
文件名：test_no_legacy_meta_manager_factory_imports.py
文件职责：
- B2 退役门禁：runtime 代码中不应出现任何对 legacy `trad_data.metadata.*` 的导入（硬/软）。
  目标是彻底统一到 unified metadata SSOT（`MetadataManager + *.meta.json`）。
"""

from __future__ import annotations

import re
from pathlib import Path


_PATTERNS = [
    # Hard imports
    re.compile(r"^\s*from\s+trad_data\.metadata\b", re.M),
    re.compile(r"^\s*import\s+trad_data\.metadata\b", re.M),
    # Soft/dynamic imports
    re.compile(r"import_module\(\s*['\"]trad_data\.metadata\b", re.M),
]


def _scan_paths() -> list[Path]:
    roots = [
        Path("zservices"),
        Path("zui"),
        Path("backtest"),
    ]
    files: list[Path] = []
    for r in roots:
        if not r.exists():
            continue
        files.extend(list(r.rglob("*.py")))
    return files


def test_no_legacy_trad_data_metadata_imports_in_runtime() -> None:
    offenders: list[str] = []
    for p in _scan_paths():
        try:
            txt = p.read_text(encoding="utf-8")
        except Exception:
            continue
        if any(pat.search(txt) for pat in _PATTERNS):
            offenders.append(str(p))

    assert offenders == [], f"found legacy trad_data.metadata imports in runtime: {offenders}"
