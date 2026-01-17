"""
File: tools/checks/scan_suspect_tests.py
Purpose: Scan tests/ for likely "fake tests" or "diagnostic scripts" that were
         accidentally committed under pytest discovery paths.

Notes:
- This script is evidence-only (no auto-fixes).
- It prints a ranked candidate list and can write a stable JSON report.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from typing import Any, TypedDict


class SuspectTestFinding(TypedDict):
    path: str
    line_count: int
    score: int
    reasons: list[str]


class SuspectTestReport(TypedDict):
    metadata: dict[str, Any]
    summary: dict[str, Any]
    findings: list[SuspectTestFinding]


_RE_PYTEST_MAIN = re.compile(r"pytest\.main\(", re.IGNORECASE)
_RE_UNITTEST_MAIN = re.compile(r"unittest\.main\(", re.IGNORECASE)
_RE_ASSERT_TRUE = re.compile(r"^\s*assert\s+True\b", re.M)
_RE_PRINT = re.compile(r"^\s*print\(", re.M)
_RE_MAIN_BLOCK = re.compile(r"if\s+__name__\s*==\s*['\"]__main__['\"]")
_RE_TEST_DEF = re.compile(r"^\s*def\s+test_", re.M)
_RE_TEST_CLASS = re.compile(r"^\s*class\s+Test", re.M)
_RE_TRY_EXCEPT = re.compile(r"^\s*try:\s*$", re.M)


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return path.read_text(encoding="utf-8", errors="replace")


def _score_and_reasons(text: str) -> tuple[int, list[str]]:
    reasons: list[str] = []
    score = 0

    has_pytest_main = bool(_RE_PYTEST_MAIN.search(text))
    has_unittest_main = bool(_RE_UNITTEST_MAIN.search(text))
    has_assert_true = bool(_RE_ASSERT_TRUE.search(text))
    has_print = bool(_RE_PRINT.search(text))
    has_main_block = bool(_RE_MAIN_BLOCK.search(text))
    has_test_def = bool(_RE_TEST_DEF.search(text))
    has_test_class = bool(_RE_TEST_CLASS.search(text))
    has_try_except = bool(_RE_TRY_EXCEPT.search(text))

    if has_pytest_main:
        reasons.append("pytest.main()")
        score += 3
    if has_unittest_main:
        reasons.append("unittest.main()")
        score += 3
    if has_main_block:
        reasons.append("__main__ block")
        score += 1
    if has_print:
        reasons.append("print()")
        score += 2
    if has_assert_true:
        reasons.append("assert True")
        score += 2
    if has_try_except:
        reasons.append("try/except pattern")
        score += 1

    # Strong signal for diagnostics mistakenly placed under tests/.
    if not has_test_def and not has_test_class:
        reasons.append("no test_* / class Test*")
        score += 4

    return score, reasons


def build_report(repo_root: Path) -> SuspectTestReport:
    tests_root = repo_root / "tests"
    findings: list[SuspectTestFinding] = []

    if not tests_root.exists():
        return {
            "metadata": {"repo_root": str(repo_root), "tests_root": str(tests_root)},
            "summary": {"files_scanned": 0, "candidates": 0},
            "findings": [],
        }

    scanned = 0
    for p in sorted(tests_root.rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        scanned += 1
        text = _read_text(p)
        score, reasons = _score_and_reasons(text)

        # Threshold to keep the list actionable and reduce false positives.
        if score >= 6:
            findings.append(
                {
                    "path": str(p.relative_to(repo_root)).replace(os.sep, "/"),
                    "line_count": text.count("\n") + 1,
                    "score": int(score),
                    "reasons": reasons,
                }
            )

    findings.sort(key=lambda x: (x["score"], x["line_count"], x["path"]), reverse=True)
    return {
        "metadata": {"repo_root": str(repo_root), "tests_root": str(tests_root)},
        "summary": {"files_scanned": scanned, "candidates": len(findings)},
        "findings": findings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan tests/ for suspect/fake test files.")
    parser.add_argument(
        "--write-json",
        dest="write_json",
        default="",
        help="Write report JSON to the given path (e.g., runtime_data/suspect_tests_last.json).",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=40,
        help="Print top N candidates to stdout (default: 40).",
    )
    args = parser.parse_args()

    repo_root = Path(".").resolve()
    report = build_report(repo_root)

    if args.write_json:
        out = Path(args.write_json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    top_n = max(0, int(args.top))
    for f in report["findings"][:top_n]:
        reasons = ",".join(f["reasons"])
        print(f'{f["score"]:2d}  {f["line_count"]:4d}  {f["path"]}  [{reasons}]')

    print("files_scanned:", report["summary"]["files_scanned"])
    print("candidates:", report["summary"]["candidates"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
