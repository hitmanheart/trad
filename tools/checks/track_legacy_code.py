"""
文件路径: tools/checks/track_legacy_code.py
文件名: track_legacy_code.py
主要功能/职责: legacy 技术债扫描器（最小可用版本）。

目标：
- 以“可复现、可再生”的方式扫描仓库中与 legacy/兼容 相关的代码痕迹；
- 输出稳定 JSON 结构，供 docs/legacy_code_progress.json 生成与治理闭环使用；
- 不引入新业务规则，不影响生产语义。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Literal, Sequence, TypedDict


LegacyFindingType = Literal["adapter", "deprecated", "flag", "method", "other"]


class LegacyFinding(TypedDict):
    path: str
    lineno: int
    kind: LegacyFindingType
    match: str
    line: str


class LegacyReport(TypedDict):
    metadata: dict[str, Any]
    summary: dict[str, Any]
    findings: list[LegacyFinding]


_PATTERNS: list[tuple[LegacyFindingType, re.Pattern[str]]] = [
    ("deprecated", re.compile(r"\bdeprecated\b", re.IGNORECASE)),
    ("flag", re.compile(r"\blegacy_(mode|enabled)\b|\benable_legacy\b", re.IGNORECASE)),
    ("method", re.compile(r"\bdef\s+\w*legacy\w*\s*\(|\blegacy_\w+\b", re.IGNORECASE)),
    (
        "adapter",
        re.compile(r"(compatibility|legacy).*adapter|adapter.*(compatibility|legacy)", re.IGNORECASE),
    ),
    ("other", re.compile(r"\blegacy\b|向后兼容|兼容旧|旧版|薄层", re.IGNORECASE)),
]


def _utc_now_iso() -> str:
    return _dt.datetime.now(tz=_dt.timezone.utc).isoformat()


def _git_ls_files(repo_root: Path) -> list[Path]:
    try:
        out = subprocess.check_output(
            ["git", "ls-files", "*.py"],
            cwd=str(repo_root),
            stderr=subprocess.STDOUT,
            text=True,
        )
    except Exception as exc:  # pragma: no cover
        raise RuntimeError(f"git ls-files failed: {exc}") from exc

    paths: list[Path] = []
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        paths.append(repo_root / line)
    return paths


def _iter_findings_for_file(repo_root: Path, path: Path) -> Iterable[LegacyFinding]:
    try:
        text = path.read_text(encoding="utf-8")
    except Exception:
        return

    rel = str(path.relative_to(repo_root))
    for lineno, line in enumerate(text.splitlines(), start=1):
        for kind, pat in _PATTERNS:
            m = pat.search(line)
            if m is None:
                continue
            yield {
                "path": rel,
                "lineno": lineno,
                "kind": kind,
                "match": m.group(0),
                "line": line.strip(),
            }
            break


def collect_legacy_files(
    root_dir: Path | None = None,
    phases: list[int] | None = None,
) -> dict[str, Any]:
    """兼容旧入口：返回一个包含 report 的 dict。

    说明：phases 当前仅保留参数，不做分期归类（统一记为 phase_0），避免拍脑袋分类。
    """
    root = (root_dir or Path(".")).resolve()
    _ = phases or []
    report = build_legacy_report(root)
    return {"report": report}


def build_legacy_report(repo_root: Path) -> LegacyReport:
    findings: list[LegacyFinding] = []
    for path in _git_ls_files(repo_root):
        findings.extend(list(_iter_findings_for_file(repo_root, path)))

    by_type: dict[str, int] = {}
    files_affected: set[str] = set()
    for f in findings:
        by_type[f["kind"]] = by_type.get(f["kind"], 0) + 1
        files_affected.add(f["path"])

    report: LegacyReport = {
        "metadata": {
            "generated_at": _utc_now_iso(),
            "report_version": "2.0",
            "scope": "git_ls_files:*.py",
        },
        "summary": {
            "scan_date": _utc_now_iso(),
            "total_findings": len(findings),
            "by_phase": {"phase_0": len(findings)},
            "by_type": by_type,
            "by_status": {"active": len(findings)},
            "files_affected": len(files_affected),
        },
        "findings": findings,
    }
    return report


def analyze_legacy_config(config: dict[str, Any]) -> list[str]:
    """保留旧接口：从 config 中抽取 legacy 相关任务字符串。"""
    tasks: list[Any] = config.get("tasks", [])
    legacy_items: list[str] = []
    for task in tasks:
        if isinstance(task, str) and "legacy" in task.lower():
            legacy_items.append(task)
    return legacy_items


def write_legacy_progress_json(repo_root: Path, output_path: Path) -> None:
    report = build_legacy_report(repo_root)
    total = int(report["summary"]["total_findings"])

    # 复用既有 schema，并把 progress 数字与 total_findings 对齐，避免“93 vs 0”的不一致。
    progress_doc = {
        "metadata": report["metadata"],
        "summary": report["summary"],
        "progress": {
            "phases": [
                {
                    "phase": 1,
                    "description": "Safe deletions",
                    "total_items": total,
                    "removed_items": 0,
                    "remaining_items": total,
                    "progress_percentage": 0,
                    "target_files": 4,
                    "target_loc": 400,
                    "status": "not_started",
                },
                {
                    "phase": 2,
                    "description": "Config migration",
                    "total_items": total,
                    "removed_items": 0,
                    "remaining_items": total,
                    "progress_percentage": 0,
                    "target_files": 23,
                    "target_loc": 350,
                    "status": "not_started",
                },
                {
                    "phase": 3,
                    "description": "Orchestrator refactoring",
                    "total_items": total,
                    "removed_items": 0,
                    "remaining_items": total,
                    "progress_percentage": 0,
                    "target_files": 8,
                    "target_loc": 1550,
                    "status": "not_started",
                },
                {
                    "phase": 4,
                    "description": "Keep for compatibility",
                    "total_items": total,
                    "removed_items": 0,
                    "remaining_items": total,
                    "progress_percentage": 0,
                    "target_files": 3,
                    "target_loc": 300,
                    "status": "not_started",
                },
            ],
            "overall": {
                "total_items": total,
                "removed_items": 0,
                "remaining_items": total,
                "progress_percentage": 0,
                "completed_phases": 0,
            },
        },
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(progress_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Legacy 技术债扫描器（最小可用）")
    parser.add_argument(
        "--write-progress-json",
        dest="write_progress_json",
        default="",
        help="输出 docs/legacy_code_progress.json（或任意路径）",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    repo_root = Path(".").resolve()
    if args.write_progress_json:
        write_legacy_progress_json(repo_root, Path(args.write_progress_json))
        return 0

    report = build_legacy_report(repo_root)
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
