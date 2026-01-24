"""
Path: tools/checks/random_usage_gate.py
Purpose: Fail-fast guard to prevent random/synthetic usage from leaking into
"money evidence" or production decision paths.

Design:
- Uses the same scanner/bucketing as random_usage_report.py to stay consistent.
- Enforces only randomness (random.* / np.random.*) by default.
- Training/experimental/tests/tools may use randomness (with seed/audit).
"""
from __future__ import annotations

import argparse
from pathlib import Path

from tools.checks.random_usage_report import scan_repo

_RANDOM_KINDS = {"py_random", "np_random", "numpy_random"}


def _parse_csv(value: str) -> list[str]:
    parts = []
    for x in value.split(","):
        x = x.strip()
        if x:
            parts.append(x)
    return parts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail if random usage appears in disallowed buckets."
    )
    parser.add_argument("--repo-root", default=".")
    parser.add_argument("--max-total-hits", type=int, default=20000)
    parser.add_argument("--max-hits-per-file", type=int, default=200)
    parser.add_argument(
        "--disallow-buckets",
        default="production,backtest,strategies,evidence,market_env,core,ui,news,other",
        help="Comma-separated bucket names where randomness is forbidden.",
    )
    parser.add_argument(
        "--allow-path",
        action="append",
        default=[],
        help="Repo-relative path allowed to contain randomness (repeatable).",
    )
    args = parser.parse_args(argv)

    repo_root = Path(args.repo_root).resolve()
    allow_paths = {p.replace("\\", "/") for p in args.allow_path}
    disallow_buckets = set(_parse_csv(str(args.disallow_buckets)))

    hits = scan_repo(
        repo_root=repo_root,
        max_total_hits=int(args.max_total_hits),
        max_hits_per_file=int(args.max_hits_per_file),
    )

    violations = []
    for h in hits:
        if h.kind not in _RANDOM_KINDS:
            continue
        if h.path in allow_paths:
            continue
        if h.bucket in disallow_buckets:
            violations.append(h)

    if not violations:
        print("ok: no random usage in disallowed buckets")
        return 0

    print("ERROR: random usage found in disallowed buckets")
    print(f"violations={len(violations)} disallow_buckets={sorted(disallow_buckets)}")
    for h in violations[:60]:
        print(f"- {h.bucket} {h.kind} {h.path}:{h.line} {h.snippet}")
    if len(violations) > 60:
        print(f"... truncated, remaining={len(violations) - 60}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
