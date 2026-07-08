#!/usr/bin/env python3
"""
文件路径：tools/checks/changed_files_hygiene_gate.py
文件名：changed_files_hygiene_gate.py
文件职责：对 git 已修改的 Python 文件做最小代码卫生闸门，阻止新增生产代码继续引入高噪音问题。

设计约束：
- 只检查已修改文件，避免把全仓历史债务一次性升级成当前阻断。
- 生产代码默认阻断：`print`、`assert`、`logging f-string`。
- 类型类问题（ANN001 / ANN201 / ANN401）与 `SLF001` 先做提醒，不阻断。
- 非生产文件（测试 / checks / diagnostics / 临时探针 / 显式 research-only 脚本）仅提醒不阻断。
"""

from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

BLOCKING_RULES = ("T201", "S101", "G004")
REMINDER_RULES = ("ANN001", "ANN201", "ANN401", "SLF001")
ALL_RULES = BLOCKING_RULES + REMINDER_RULES
LONG_FUNCTION_LINE_LIMIT = 100
LONG_FUNCTION_REMINDER_RULE = "LONG_FUNCTION_REMINDER"
_RULE_RE = re.compile(r":\s*([A-Z]+[0-9]+)\b")
_LONG_FUNCTION_SENSITIVE_TERMS = (
    "account",
    "capital",
    "history",
    "latest",
    "manifest",
    "order",
    "position",
    "schedule",
    "scheduler",
    "trade",
    "trader",
    "trading",
    "train",
    "training",
)
NON_PRODUCTION_TOOL_PREFIXES = (
    "tools/architecture/",
    "tools/benchmarks/",
    "tools/checks/",
    "tools/dev/",
    "tools/diagnostics/",
    "tools/git/",
    "tools/pytest/",
)
NON_PRODUCTION_ROOT_TOOL_NAME_PREFIXES = (
    "audit_",
    "export_",
    "render_",
    "replay_",
    "report_",
    "show_",
    "submit_",
)
NON_PRODUCTION_ROOT_TOOL_NAMES = {
    "run_light_formal_vs_raw_compare_standard.py",
    "run_raw_intent_vs_formal_long_window_compare.py",
}


def _write_stdout_line(text: str) -> None:
    sys.stdout.write(str(text) + "\n")


def _run_git_diff_name_only(*, repo_root: Path, staged_only: bool) -> list[str]:
    cmd = ["git", "diff", "--name-only", "--diff-filter=ACMR"]
    if staged_only:
        cmd.insert(2, "--cached")
    out = subprocess.check_output(
        cmd,
        cwd=str(repo_root),
        stderr=subprocess.STDOUT,
        text=True,
    )
    return [line.strip() for line in out.splitlines() if line.strip()]


def _run_git_untracked_name_only(*, repo_root: Path) -> list[str]:
    out = subprocess.check_output(
        ["git", "ls-files", "--others", "--exclude-standard"],
        cwd=str(repo_root),
        stderr=subprocess.STDOUT,
        text=True,
    )
    return [line.strip() for line in out.splitlines() if line.strip()]


def _resolve_changed_python_files(*, repo_root: Path, staged_only: bool) -> list[str]:
    paths = _run_git_diff_name_only(repo_root=repo_root, staged_only=staged_only)
    if not staged_only:
        paths += _run_git_untracked_name_only(repo_root=repo_root)
    out: list[str] = []
    for rel in paths:
        norm = rel.replace("\\", "/")
        if not norm.endswith(".py"):
            continue
        full = repo_root / norm
        if full.exists():
            out.append(norm)
    return sorted(set(out))


def _run_ruff_for_files(*, repo_root: Path, files: list[str]) -> list[str]:
    if not files:
        return []
    cmd = [
        "ruff",
        "check",
        "--select",
        ",".join(ALL_RULES),
        "--output-format",
        "concise",
        *files,
    ]
    proc = subprocess.run(
        cmd,
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    text = (proc.stdout or "") + (proc.stderr or "")
    return [line.strip() for line in text.splitlines() if line.strip()]


def _long_function_review_policy(path: str) -> str:
    norm = path.replace("\\", "/").lower()
    if any(term in norm for term in _LONG_FUNCTION_SENSITIVE_TERMS):
        return "single-assess-first"
    return "extract-pure-helper-on-touch"


def _collect_long_function_reminders(*, repo_root: Path, files: list[str]) -> list[str]:
    reminders: list[str] = []
    for rel in files:
        norm = rel.replace("\\", "/")
        full = repo_root / norm
        try:
            tree = ast.parse(full.read_text(encoding="utf-8"), filename=norm)
        except (OSError, SyntaxError) as exc:
            reminders.append(f"{norm}:1:1: {LONG_FUNCTION_REMINDER_RULE} scan_failed={type(exc).__name__}")
            continue

        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            start = int(getattr(node, "lineno", 0) or 0)
            end = int(getattr(node, "end_lineno", start) or start)
            line_count = end - start + 1
            if line_count <= LONG_FUNCTION_LINE_LIMIT:
                continue
            policy = _long_function_review_policy(norm)
            reminders.append(
                f"{norm}:{start}:1: {LONG_FUNCTION_REMINDER_RULE} "
                f"{node.name} lines={line_count} limit={LONG_FUNCTION_LINE_LIMIT} "
                f"policy={policy}; touch-and-improve: no-write callers/consumers first, "
                "then extract pure helpers and keep the entrypoint as orchestration"
            )
    return reminders


def _is_test_path(path: str) -> bool:
    norm = path.replace("\\", "/")
    return norm.startswith("tests/") or "/tests/" in norm


def _is_non_production_path(path: str) -> bool:
    norm = path.replace("\\", "/")
    if _is_test_path(norm):
        return True
    if any(norm.startswith(prefix) for prefix in NON_PRODUCTION_TOOL_PREFIXES):
        return True
    name = Path(norm).name.lower()
    if norm.startswith("tools/") and "/" not in norm[len("tools/") :]:
        if name.startswith(NON_PRODUCTION_ROOT_TOOL_NAME_PREFIXES):
            return True
        if name in NON_PRODUCTION_ROOT_TOOL_NAMES:
            return True
    if norm.startswith("tools/") and (name.startswith("tmp_") or "research" in name):
        return True
    return False


def _parse_rule(line: str) -> str:
    match = _RULE_RE.search(line)
    return str(match.group(1) or "").strip() if match is not None else ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail-fast hygiene gate for changed Python files only."
    )
    parser.add_argument("--repo-root", default=".")
    parser.add_argument(
        "--staged-only",
        action="store_true",
        help="Only scan staged changes instead of working tree modified files.",
    )
    args = parser.parse_args(argv)

    repo_root = Path(args.repo_root).resolve()
    changed_py = _resolve_changed_python_files(
        repo_root=repo_root,
        staged_only=bool(args.staged_only),
    )
    if not changed_py:
        _write_stdout_line("[changed_files_hygiene_gate] OK: no changed Python files")
        return 0

    findings = _run_ruff_for_files(repo_root=repo_root, files=changed_py)
    long_function_reminders = _collect_long_function_reminders(
        repo_root=repo_root,
        files=changed_py,
    )
    if not findings and not long_function_reminders:
        _write_stdout_line("[changed_files_hygiene_gate] OK: no hygiene findings in changed Python files")
        return 0

    blocking: list[str] = []
    reminders: list[str] = []
    blocking_counts: Counter[str] = Counter()
    reminder_counts: Counter[str] = Counter()
    file_to_rules: dict[str, set[str]] = defaultdict(set)

    for line in findings:
        path = line.split(":", 1)[0].replace("\\", "/").strip()
        rule = _parse_rule(line)
        if not path or not rule:
            continue
        file_to_rules[path].add(rule)

        if rule in REMINDER_RULES:
            reminders.append(line)
            reminder_counts[rule] += 1
            continue

        if _is_non_production_path(path):
            reminders.append(line)
            reminder_counts[rule] += 1
            continue

        if rule in BLOCKING_RULES:
            blocking.append(line)
            blocking_counts[rule] += 1

    if long_function_reminders:
        reminders.extend(long_function_reminders)
        reminder_counts[LONG_FUNCTION_REMINDER_RULE] += len(long_function_reminders)

    _write_stdout_line(f"[changed_files_hygiene_gate] changed_python_files={len(changed_py)}")
    _write_stdout_line(f"[changed_files_hygiene_gate] scanned_files={changed_py}")

    if reminders:
        _write_stdout_line("[changed_files_hygiene_gate] reminder_findings:")
        for rule, count in sorted(reminder_counts.items()):
            _write_stdout_line(f"  - {rule}={count}")
        for line in reminders[:40]:
            _write_stdout_line(f"    {line}")
        if len(reminders) > 40:
            _write_stdout_line(f"    ... truncated, remaining={len(reminders) - 40}")

    if blocking:
        _write_stdout_line("[changed_files_hygiene_gate] FAIL: blocking hygiene findings in changed production files")
        for rule, count in sorted(blocking_counts.items()):
            _write_stdout_line(f"  - {rule}={count}")
        for line in blocking[:60]:
            _write_stdout_line(f"    {line}")
        if len(blocking) > 60:
            _write_stdout_line(f"    ... truncated, remaining={len(blocking) - 60}")
        return 1

    _write_stdout_line("[changed_files_hygiene_gate] OK: no blocking hygiene findings in changed production files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
