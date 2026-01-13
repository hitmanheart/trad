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
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, Literal, TypedDict

LegacyFindingType = Literal["adapter", "deprecated", "flag", "method", "other"]

KeywordScanBucket = Literal[
    "compat_shim",
    "silent_fallback",
    "dual_entry",
    "arch_adapter",
    "docs_only",
    "unknown",
]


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


class KeywordScanFinding(TypedDict):
    path: str
    lineno: int
    bucket_hint: KeywordScanBucket
    keyword: str
    line: str


class KeywordScanReport(TypedDict):
    metadata: dict[str, Any]
    summary: dict[str, Any]
    findings: list[KeywordScanFinding]


_PATTERNS: list[tuple[LegacyFindingType, re.Pattern[str]]] = [
    ("deprecated", re.compile(r"\bdeprecated\b", re.IGNORECASE)),
    ("flag", re.compile(r"\blegacy_(mode|enabled)\b|\benable_legacy\b", re.IGNORECASE)),
    ("method", re.compile(r"\bdef\s+\w*legacy\w*\s*\(|\blegacy_\w+\b", re.IGNORECASE)),
    (
        "adapter",
        re.compile(r"(compatibility|legacy).*adapter|adapter.*(compatibility|legacy)", re.IGNORECASE),
    ),
    (
        "other",
        re.compile(
            r"\blegacy\b|向后兼容|兼容旧|旧版|薄层|shim|wrapper|alias|re-export",
            re.IGNORECASE,
        ),
    ),
]


_DEFAULT_KEYWORD_SCAN_KEYWORDS: tuple[str, ...] = (
    # English
    "legacy",
    "compatibility",
    "deprecated",
    "deprecate",
    "Backward-compatible",
    "shim",
    "thin",
    "wrapper",
    "alias",
    "re-export",
    "fallback",
    "skip",
    "patch",
    "canonical",
    "ssot",
    # Chinese
    "向后兼容",
    "迁移期",
    # NOTE: "旧" is extremely noisy; prefer more specific phrases.
    "旧版",
    "旧入口",
    "旧接口",
    "薄层",
    "静默",
    "吞错",
    "双入口",
)

_DEFAULT_KEYWORD_SCAN_EXTS: tuple[str, ...] = (
    ".py",
    ".md",
    ".sh",
    ".bat",
    ".yml",
    ".yaml",
    ".toml",
    ".ini",
)

_RE_COMPAT_SHIM = re.compile(
    r"\bDeprecationWarning\b|warnings\.warn\(|\bdeprecated\b|\bdeprecat(e|ed|ion)\b|Backward-compatible|shim|wrapper|alias|re-export|向后兼容|迁移期|薄层",
    re.IGNORECASE,
)
_RE_SILENT_FALLBACK = re.compile(
    r"\bfallback\b|\bskip\b|静默|吞错|return\s+(None|\[\]|\{\})\s*$|except\s*:\s*$",
    re.IGNORECASE,
)
_RE_DUAL_ENTRY = re.compile(
    r"\bSSOT\b|canonical|single\s+source|dual\s+entry|双入口|patch\s+point",
    re.IGNORECASE,
)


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


def _git_ls_files_all(repo_root: Path) -> list[Path]:
    try:
        out = subprocess.check_output(
            ["git", "ls-files"],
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


def _keyword_scan_bucket_hint(*, keyword: str, line: str, path: str) -> KeywordScanBucket:
    k = (keyword or "").strip().lower()
    if _RE_DUAL_ENTRY.search(line) is not None:
        return "dual_entry"
    if _RE_SILENT_FALLBACK.search(line) is not None:
        return "silent_fallback"
    if _RE_COMPAT_SHIM.search(line) is not None:
        return "compat_shim"

    # Docs-only hint: markdown hits are often governance notes.
    if Path(path).suffix.lower() == ".md":
        return "docs_only"

    # If we only hit "adapter", treat it as architectural naming, not debt by default.
    if k == "adapter" or "adapter" in k:
        return "arch_adapter"

    return "unknown"


def _iter_keyword_scan_findings_for_file(
    repo_root: Path,
    path: Path,
    *,
    keywords: Sequence[str],
    max_file_bytes: int,
) -> Iterable[KeywordScanFinding]:
    rel = str(path.relative_to(repo_root))
    try:
        try:
            if path.stat().st_size > max_file_bytes:
                return
        except Exception:
            return
        text = path.read_text(encoding="utf-8")
    except Exception:
        return

    escaped = [re.escape(str(k)) for k in keywords if str(k).strip()]
    if not escaped:
        return
    pat = re.compile("|".join(escaped), re.IGNORECASE)

    for lineno, line in enumerate(text.splitlines(), start=1):
        m = pat.search(line)
        if m is None:
            continue
        keyword = m.group(0)
        yield {
            "path": rel,
            "lineno": lineno,
            "bucket_hint": _keyword_scan_bucket_hint(keyword=keyword, line=line, path=rel),
            "keyword": keyword,
            "line": line.strip(),
        }


def build_keyword_scan_report(
    repo_root: Path,
    *,
    keywords: Sequence[str] | None = None,
    exts: Sequence[str] | None = None,
    max_findings: int = 5000,
    max_file_bytes: int = 2_000_000,
    include_unknown: bool = False,
) -> KeywordScanReport:
    """Facts-only keyword scan report for governance and tech-debt triage."""

    kw = list(keywords) if keywords is not None else list(_DEFAULT_KEYWORD_SCAN_KEYWORDS)
    allow_exts = {str(x).lower() for x in (exts or _DEFAULT_KEYWORD_SCAN_EXTS)}

    findings: list[KeywordScanFinding] = []
    truncated = False
    unknown_dropped = 0

    for p in _git_ls_files_all(repo_root):
        if allow_exts and p.suffix.lower() not in allow_exts:
            continue
        for f in _iter_keyword_scan_findings_for_file(
            repo_root,
            p,
            keywords=kw,
            max_file_bytes=max_file_bytes,
        ):
            if (not include_unknown) and f["bucket_hint"] == "unknown":
                unknown_dropped += 1
                continue
            findings.append(f)
            if len(findings) >= max_findings:
                truncated = True
                break
        if truncated:
            break

    by_bucket: dict[str, int] = {}
    files_affected: set[str] = set()
    for f in findings:
        by_bucket[f["bucket_hint"]] = by_bucket.get(f["bucket_hint"], 0) + 1
        files_affected.add(f["path"])

    report: KeywordScanReport = {
        "metadata": {
            "generated_at": _utc_now_iso(),
            "report_version": "1.0",
            "scope": "git_ls_files:extensions",
            "keywords": list(kw),
            "extensions": sorted(allow_exts),
            "max_findings": int(max_findings),
            "max_file_bytes": int(max_file_bytes),
            "include_unknown": bool(include_unknown),
        },
        "summary": {
            "scan_date": _utc_now_iso(),
            "total_findings": len(findings),
            "files_affected": len(files_affected),
            "by_bucket_hint": by_bucket,
            "truncated": bool(truncated),
            "unknown_dropped": int(unknown_dropped),
        },
        "findings": findings,
    }
    return report


def write_keyword_scan_json(repo_root: Path, output_path: Path, *, include_unknown: bool) -> None:
    report = build_keyword_scan_report(repo_root, include_unknown=include_unknown)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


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
    parser.add_argument(
        "--write-keyword-scan-json",
        dest="write_keyword_scan_json",
        default="",
        help="输出 runtime_data/legacy_keyword_scan_last.json（或任意路径）",
    )
    parser.add_argument(
        "--keyword-scan-include-unknown",
        dest="keyword_scan_include_unknown",
        action="store_true",
        help="keyword scan 默认会丢弃 bucket_hint=unknown 的低信号命中；若需全量候选集可打开此开关",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    repo_root = Path(".").resolve()
    if args.write_progress_json:
        write_legacy_progress_json(repo_root, Path(args.write_progress_json))
        return 0
    if args.write_keyword_scan_json:
        write_keyword_scan_json(
            repo_root,
            Path(args.write_keyword_scan_json),
            include_unknown=bool(args.keyword_scan_include_unknown),
        )
        return 0

    report = build_legacy_report(repo_root)
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
