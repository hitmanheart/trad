"""
Path: tools/checks/fake_metrics_gate.py
Purpose: Fail-fast guard to prevent hardcoded/simulated evaluation metrics from
entering production/evidence paths (e.g. "accuracy": 0.85).

Why:
- Hardcoded metrics create "fake capability" signals and can silently poison
  ranking/selection/governance decisions.

Scope:
- Detect dict literals with metric-like keys mapping to numeric constants.
- Bucket semantics reuse tools/checks/random_usage_report.py for consistency.
"""

from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass
from pathlib import Path

from tools.checks.random_usage_report import _bucket_for_path

_METRIC_KEYS = {
    "accuracy",
    "precision",
    "recall",
    "f1",
    "auc",
    "loss",
    # trading-ish
    "total_return",
    "sharpe_ratio",
    "max_drawdown",
    "win_rate",
    "profit_factor",
    "volatility",
}


@dataclass(frozen=True)
class Violation:
    path: str
    line: int
    bucket: str
    keys: tuple[str, ...]


def _iter_python_files(repo_root: Path) -> list[Path]:
    files: list[Path] = []
    for p in repo_root.rglob("*.py"):
        rel = p.relative_to(repo_root).as_posix()
        # Skip caches/backups and tests/tools by bucket.
        bucket = _bucket_for_path(rel)
        if bucket in {"tests"}:
            continue
        files.append(p)
    return files


def _is_number_const(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return True
    return False


def _extract_string_key(node: ast.AST) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def scan_file(repo_root: Path, path: Path) -> list[Violation]:
    rel = path.relative_to(repo_root).as_posix()
    bucket = _bucket_for_path(rel)

    # Training/experimental can contain synthetic metrics; they must not leak
    # into the evidence chain, but they are allowed here.
    if bucket in {"training", "experimental", "tools"}:
        return []

    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        tree = ast.parse(text, filename=rel)
    except SyntaxError:
        return []

    violations: list[Violation] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue

        keys: list[str] = []
        suspicious_value = False
        for k, v in zip(node.keys, node.values, strict=False):
            if k is None:
                continue
            sk = _extract_string_key(k)
            if sk is None:
                continue
            if sk not in _METRIC_KEYS:
                continue
            if _is_number_const(v):
                # Ignore pure "empty/default metrics" dicts that are all zeros/ones.
                # We only fail on non-trivial hardcoded numeric metrics (e.g. 0.85).
                const_value = v.value if isinstance(v, ast.Constant) else None
                val = float(const_value) if isinstance(const_value, (int, float)) else 0.0
                if val not in (0.0, 1.0):
                    suspicious_value = True
                keys.append(sk)

        # Heuristic: at least 2 metric keys hardcoded in the same dict.
        if suspicious_value and len(set(keys)) >= 2:
            violations.append(
                Violation(
                    path=rel,
                    line=getattr(node, "lineno", 1),
                    bucket=bucket,
                    keys=tuple(sorted(set(keys))),
                )
            )

    return violations


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail if hardcoded evaluation metrics appear in disallowed buckets."
    )
    parser.add_argument("--repo-root", default=".")
    parser.add_argument(
        "--disallow-buckets",
        default="production,backtest,strategies,evidence,market_env,core,ui,news,other",
    )
    args = parser.parse_args(argv)

    repo_root = Path(args.repo_root).resolve()
    disallow = {x.strip() for x in str(args.disallow_buckets).split(",") if x.strip()}

    all_violations: list[Violation] = []
    for p in _iter_python_files(repo_root):
        rel = p.relative_to(repo_root).as_posix()
        bucket = _bucket_for_path(rel)
        if bucket not in disallow:
            continue
        all_violations.extend(scan_file(repo_root, p))

    if not all_violations:
        print("ok: no hardcoded metrics in disallowed buckets")
        return 0

    print("ERROR: hardcoded metrics detected (fake capability risk)")
    print(f"violations={len(all_violations)} disallow_buckets={sorted(disallow)}")
    for v in all_violations[:80]:
        print(f"- {v.bucket} {v.path}:{v.line} keys={list(v.keys)}")
    if len(all_violations) > 80:
        print(f"... truncated, remaining={len(all_violations) - 80}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
