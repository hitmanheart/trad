# tools/dev/fix_unused_ignores.py
# fix_unused_ignores.py
# 主要功能：根据 mypy 输出日志中的 [unused-ignore] 报错，批量移除对应行的无效 `# type: ignore` 注释（不改业务语义）。

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Hit:
    rel_path: Path
    line_no: int  # 1-based


_UNUSED_IGNORE_RE = re.compile(r"^(?P<path>[^:]+):(?P<line>\d+):\s+error:.*\[\s*unused-ignore\s*\]\s*$")
_TYPE_IGNORE_TRAILING_RE = re.compile(r"(\s*)#\s*type:\s*ignore(\[[^\]]*\])?\s*$")


def _strip_trailing_type_ignore(line: str) -> str:
    match = _TYPE_IGNORE_TRAILING_RE.search(line)
    if not match:
        return line

    # 保留行尾换行符
    newline = "\n" if line.endswith("\n") else ""
    return line[: match.start()].rstrip() + newline


def _load_hits_from_log(log_path: Path) -> list[Hit]:
    hits: list[Hit] = []
    for raw in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        match = _UNUSED_IGNORE_RE.match(raw)
        if not match:
            continue
        hits.append(Hit(Path(match.group("path")), int(match.group("line"))))
    return hits


def _apply_hits(repo_root: Path, hits: list[Hit]) -> tuple[int, int, int]:
    """
    Returns:
        (changed_files, changed_lines, skipped_hits)
    """
    by_file: dict[Path, set[int]] = {}
    for hit in hits:
        by_file.setdefault(hit.rel_path, set()).add(hit.line_no)

    changed_files = 0
    changed_lines = 0
    skipped_hits = 0

    for rel_path, line_nos in sorted(by_file.items()):
        file_path = repo_root / rel_path
        if not file_path.exists():
            skipped_hits += len(line_nos)
            continue

        original_lines = file_path.read_text(encoding="utf-8", errors="replace").splitlines(True)
        lines = list(original_lines)

        file_changed = False
        for ln in sorted(line_nos):
            idx = ln - 1
            if idx < 0 or idx >= len(lines):
                skipped_hits += 1
                continue

            before = lines[idx]
            after = _strip_trailing_type_ignore(before)
            if after == before:
                skipped_hits += 1
                continue

            # 如果整行只剩空白（例如纯 `# type: ignore`），则直接删除该行。
            if after.strip() == "":
                lines[idx] = ""
            else:
                lines[idx] = after
            file_changed = True
            changed_lines += 1

        if not file_changed:
            continue

        new_text = "".join([line for line in lines if line != ""])
        if not new_text.endswith("\n"):
            new_text += "\n"
        file_path.write_text(new_text, encoding="utf-8", newline="\n")
        changed_files += 1

    return changed_files, changed_lines, skipped_hits


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", default=".", help="仓库根目录（容器内路径）")
    parser.add_argument("--log", required=True, help="mypy 全量输出日志路径（包含 [unused-ignore]）")
    args = parser.parse_args()

    repo_root = Path(args.repo_root)
    log_path = Path(args.log)

    hits = _load_hits_from_log(log_path)
    changed_files, changed_lines, skipped_hits = _apply_hits(repo_root, hits)

    print(
        f"hits={len(hits)} changed_files={changed_files} changed_lines={changed_lines} skipped_hits={skipped_hits}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
