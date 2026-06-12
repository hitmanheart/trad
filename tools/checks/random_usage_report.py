"""
文件路径：tools/checks/random_usage_report.py
文件名：random_usage_report.py
主要功能/职责：扫描仓库内随机/假数相关命中点，生成可回放的"污染面清单"SSOT。
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_EXCLUDE_DIR_NAMES = {
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "__pycache__",
    "backups",
}


@dataclass(frozen=True)
class Hit:
    path: str
    line: int
    kind: str
    bucket: str
    snippet: str


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _iter_python_files(repo_root: Path) -> Iterable[Path]:
    for p in repo_root.rglob("*.py"):
        if any(part in _EXCLUDE_DIR_NAMES for part in p.parts):
            continue
        yield p


def _bucket_for_path(rel_path: str) -> str:
    # 仅用于"治理分区"，不作为强业务语义。
    # Training-specific core helpers (seed control, reproducibility utilities).
    if rel_path == "zcore/utils/random_utils.py":
        return "training"
    if rel_path.startswith("zservices/trading/"):
        return "production"
    if rel_path.startswith("zservices/jobs/data_update_scheduler/"):
        return "production"
    if rel_path.startswith("zservices/market_env/"):
        return "market_env"
    if rel_path.startswith("zservices/training/"):
        return "training"
    if rel_path.startswith("strategies/ai_traders/role_training/"):
        return "training"
    if rel_path.startswith("zservices/autogen/"):
        return "experimental"
    if rel_path.startswith("news/ml/"):
        return "experimental"
    if rel_path.startswith("news/"):
        return "news"
    if rel_path.startswith("backtest/"):
        return "backtest"
    if rel_path.startswith("evaluation_results/"):
        return "backtest"
    # Training-related strategy modules (randomness allowed with seed/audit).
    if rel_path == "strategies/evolutionary_optimizer.py":
        return "training"
    if rel_path == "strategies/risk/optimizer.py":
        return "training"
    if rel_path.startswith("strategies/ai_traders/") and any(
        key in rel_path
        for key in (
            "training",
            "reinforcement",
            "genetic",
            "evolution",
        )
    ):
        return "training"
    if rel_path.startswith("strategies/"):
        return "strategies"
    if rel_path.startswith("traders/"):
        return "strategies"
    # RL / training components live under zcore/evaluation but are not part of
    # the trading evidence chain.
    if rel_path.startswith("zcore/evaluation/rl_") or rel_path.startswith(
        "zcore/evaluation/rl"
    ):
        return "training"
    if rel_path.startswith("zcore/evaluation/"):
        return "evidence"
    if rel_path.startswith("zcore/"):
        return "core"
    if rel_path.startswith("zinfra/"):
        return "core"
    if rel_path.startswith("zui/"):
        return "ui"
    if rel_path.startswith("trad_data/"):
        return "production"
    if rel_path.startswith("zservices/"):
        return "production"
    if rel_path.startswith("tests/"):
        return "tests"
    if rel_path.startswith("tools/"):
        return "tools"
    return "other"


_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("np_random", re.compile(r"\bnp\.random\.")),
    ("numpy_random", re.compile(r"\bnumpy\.random\.")),
    ("py_random", re.compile(r"\brandom\.")),
    ("synthetic", re.compile(r"\bsynthetic\b", re.IGNORECASE)),
    ("dummy", re.compile(r"\bdummy\b", re.IGNORECASE)),
    ("fake", re.compile(r"\bfake_", re.IGNORECASE)),
    ("placeholder", re.compile(r"\bplaceholder\b", re.IGNORECASE)),
    ("not_implemented", re.compile(r"\bnot_implemented\b", re.IGNORECASE)),
]


def scan_repo(
    *,
    repo_root: Path,
    max_total_hits: int = 20000,
    max_hits_per_file: int = 200,
) -> list[Hit]:
    hits: list[Hit] = []

    for p in _iter_python_files(repo_root):
        rel = p.relative_to(repo_root).as_posix()
        bucket = _bucket_for_path(rel)
        try:
            text = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except (OSError, UnicodeDecodeError):
            continue

        per_file = 0
        for i, line in enumerate(text, start=1):
            for kind, pat in _PATTERNS:
                if pat.search(line):
                    snippet = line.strip()
                    hits.append(
                        Hit(
                            path=rel,
                            line=i,
                            kind=kind,
                            bucket=bucket,
                            snippet=snippet[:300],
                        )
                    )
                    per_file += 1
                    if per_file >= max_hits_per_file:
                        break

            if per_file >= max_hits_per_file:
                break
            if len(hits) >= max_total_hits:
                return hits

    return hits


def build_report(*, repo_root: Path, hits: list[Hit]) -> dict[str, Any]:
    by_bucket: dict[str, int] = {}
    by_kind: dict[str, int] = {}

    for h in hits:
        by_bucket[h.bucket] = by_bucket.get(h.bucket, 0) + 1
        by_kind[h.kind] = by_kind.get(h.kind, 0) + 1

    by_bucket_sorted = dict(
        sorted(by_bucket.items(), key=lambda kv: (-kv[1], kv[0]))
    )
    by_kind_sorted = dict(
        sorted(by_kind.items(), key=lambda kv: (-kv[1], kv[0]))
    )

    return {
        "generated_at_utc": _utc_now_iso(),
        "repo_root": str(repo_root.resolve()).replace("\\", "/"),
        "summary": {
            "total_hits": len(hits),
            "by_bucket": by_bucket_sorted,
            "by_kind": by_kind_sorted,
        },
        "hits": [h.__dict__ for h in hits],
    }


def write_report(*, report: dict[str, Any], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Scan repo for random/synthetic/dummy usage."
    )
    parser.add_argument("--repo-root", default=".")
    parser.add_argument(
        "--out",
        default="runtime_data/audit_random_usage_last.json",
    )
    parser.add_argument("--max-total-hits", type=int, default=20000)
    parser.add_argument("--max-hits-per-file", type=int, default=200)
    args = parser.parse_args(argv)

    repo_root = Path(args.repo_root).resolve()
    hits = scan_repo(
        repo_root=repo_root,
        max_total_hits=int(args.max_total_hits),
        max_hits_per_file=int(args.max_hits_per_file),
    )
    report = build_report(repo_root=repo_root, hits=hits)
    write_report(report=report, out_path=Path(args.out))

    total = report["summary"]["total_hits"]
    print("ok:", "hits=", total, "out=", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
