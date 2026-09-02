"""
文件路径：tools/check_repo_governance.py
文件名：check_repo_governance.py
文件职责：只读校验 canonical 入口、阅读顺序和正式/研究目录边界。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def check_index(root: Path) -> dict[str, object]:
    index_path = root / "tools" / "repo_governance_index.json"
    payload = json.loads(index_path.read_text(encoding="utf-8"))
    missing: list[str] = []
    for group in ("canonical_entrypoints",):
        for value in dict(payload.get(group) or {}).values():
            path = root / str(value)
            if not path.exists():
                missing.append(str(value))
    for value in list(payload.get("canonical_reading_order") or []):
        if not (root / str(value)).exists():
            missing.append(str(value))
    formal = {str(v).replace("\\", "/").rstrip("/") for v in payload.get("formal_roots") or []}
    research = {str(v).replace("\\", "/").rstrip("/") for v in payload.get("research_roots") or []}
    overlap = sorted(formal & research)
    return {
        "ok": not missing and not overlap,
        "missing": sorted(missing),
        "overlap": overlap,
        "canonical_entrypoint_count": len(dict(payload.get("canonical_entrypoints") or {})),
        "historical_policy": str(payload.get("historical_policy") or ""),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Check repository governance index")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    result = check_index(args.root.resolve())
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
