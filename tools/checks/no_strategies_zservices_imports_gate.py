#!/usr/bin/env python3
"""
文件路径：tools/checks/no_strategies_zservices_imports_gate.py
文件名：no_strategies_zservices_imports_gate.py
文件职责：静态门禁：禁止 strategies 层反向 import zservices（避免形成双向依赖/隐形主线）。

说明：
- 本脚本只做只读扫描，不执行导入，不依赖第三方库。
- 该门禁也由 Import Linter 强制（更严格）；此脚本用于快速本地自检与 CI 轻量化。
"""

from __future__ import annotations

import re
from pathlib import Path

_NEEDLE = re.compile(r"^\s*(from|import)\s+zservices\b", flags=re.IGNORECASE)


def main() -> int:
    repo_root = Path(__file__).resolve().parents[2]
    strategies_root = repo_root / "strategies"
    if not strategies_root.exists():
        print("strategies/ not found; skipped")
        return 0

    hits: list[str] = []
    for p in strategies_root.rglob("*.py"):
        if "__pycache__" in p.parts:
            continue
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            # best-effort: unreadable file should not silently pass
            hits.append(f"{p}:0: unreadable")
            continue
        for i, line in enumerate(lines, start=1):
            if _NEEDLE.search(line):
                hits.append(f"{p}:{i}: {line.strip()}")

    if not hits:
        print("ok: no strategies -> zservices imports found")
        return 0

    print("blocked: strategies imports zservices (reverse dependency):")
    for h in hits[:200]:
        print(f"- {h}")
    if len(hits) > 200:
        print(f"... ({len(hits) - 200} more)")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
