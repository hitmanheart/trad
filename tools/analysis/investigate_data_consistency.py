#!/usr/bin/env python3
"""
文件路径: tools/analysis/investigate_data_consistency.py
文件名: investigate_data_consistency.py
文件职责:
- 提供“数据一致性调研”的单入口，供人/AI 快速核对：
  1) unified metadata SSOT 与 raw 落盘是否一致（recent window）
  2) gap analysis / date range 的冒烟结论

设计约束:
- 只读 + facts-only；不触发 legacy 扫盘器，不执行真实下载。
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def _repo_root() -> Path:
    return Path("/app") if Path("/app").exists() else Path(__file__).resolve().parents[2]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--recent-days", type=int, default=7, help="recent consistency 检查窗口天数")
    args = ap.parse_args()

    root = _repo_root()

    cmds: list[list[str]] = [
        [
            sys.executable,
            str(root / "tools" / "diagnostics" / "unified_metadata_recent_consistency_check.py"),
            "--recent-days",
            str(int(args.recent_days)),
        ],
        [sys.executable, str(root / "tools" / "diagnostics" / "gap_analysis_smoke.py")],
        [sys.executable, str(root / "tools" / "diagnostics" / "date_range_smoke.py")],
    ]

    print("=" * 80)
    print("🔎 数据一致性调研（SSOT-only）")
    print("=" * 80)

    for c in cmds:
        print(f"[investigate] run: {' '.join(c)}")
        r = subprocess.run(c, cwd=str(root))
        if r.returncode != 0:
            print(f"[investigate] ERROR: rc={r.returncode}")
            return int(r.returncode)

    print("=" * 80)
    print("✅ [investigate] done (facts-only)")
    print("=" * 80)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
