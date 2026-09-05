"""
文件路径：tools/check_repo_governance.py
文件名：check_repo_governance.py
文件职责：只读校验 canonical 入口、阅读顺序和正式/研究目录边界。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePosixPath, PureWindowsPath


def _normalized_relative_path(value: object) -> str:
    return str(value or "").replace("\\", "/").strip()


def _resolve_repo_path(root: Path, value: object) -> Path | None:
    """Resolve an index path only when it stays inside the repository."""
    raw = _normalized_relative_path(value)
    if not raw or "\x00" in raw:
        return None
    # PureWindowsPath catches drive-letter and UNC paths even when this code
    # is executed in the Linux app container.
    if PurePosixPath(raw).is_absolute() or PureWindowsPath(raw).is_absolute():
        return None
    windows_path = PureWindowsPath(raw)
    if windows_path.drive or ".." in windows_path.parts:
        return None
    try:
        root_resolved = root.resolve(strict=False)
        candidate = (root_resolved / Path(*raw.split("/"))).resolve(strict=False)
    except (OSError, RuntimeError):
        return None
    try:
        candidate.relative_to(root_resolved)
    except ValueError:
        return None
    return candidate


def _root_overlap_rows(formal: set[str], research: set[str]) -> list[str]:
    overlaps: list[str] = []
    for formal_root in sorted(formal):
        formal_parts = tuple(part.casefold() for part in Path(formal_root).parts)
        for research_root in sorted(research):
            research_parts = tuple(part.casefold() for part in Path(research_root).parts)
            formal_is_parent = research_parts[: len(formal_parts)] == formal_parts
            research_is_parent = formal_parts[: len(research_parts)] == research_parts
            if formal_is_parent or research_is_parent:
                overlaps.append(f"formal:{formal_root}<->research:{research_root}")
    return overlaps


def check_index(root: Path) -> dict[str, object]:
    index_path = root / "tools" / "repo_governance_index.json"
    payload = json.loads(index_path.read_text(encoding="utf-8"))
    missing: list[str] = []
    invalid_paths: list[str] = []
    for group in ("canonical_entrypoints",):
        for value in dict(payload.get(group) or {}).values():
            path = _resolve_repo_path(root, value)
            if path is None:
                invalid_paths.append(_normalized_relative_path(value))
            elif not path.is_file():
                missing.append(str(value))
    for value in list(payload.get("canonical_reading_order") or []):
        path = _resolve_repo_path(root, value)
        if path is None:
            invalid_paths.append(_normalized_relative_path(value))
        elif not path.is_file():
            missing.append(str(value))
    formal_values = list(payload.get("formal_roots") or [])
    research_values = list(payload.get("research_roots") or [])
    for value in formal_values + research_values:
        if _resolve_repo_path(root, value) is None:
            invalid_paths.append(_normalized_relative_path(value))
    formal = {_normalized_relative_path(v).strip("/") for v in formal_values}
    research = {_normalized_relative_path(v).strip("/") for v in research_values}
    formal.discard("")
    research.discard("")
    overlap = _root_overlap_rows(formal, research)
    return {
        "ok": not missing and not overlap and not invalid_paths,
        "missing": sorted(missing),
        "invalid_paths": sorted(set(invalid_paths)),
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
