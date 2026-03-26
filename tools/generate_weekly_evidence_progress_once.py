#!/usr/bin/env python3
"""
文件路径：tools/generate_weekly_evidence_progress_once.py
文件名：generate_weekly_evidence_progress_once.py
文件职责：手动生成 weekly_evidence_progress 报告（facts-only）。

人话用途（贴近赚钱）：
- 周度证据积累不足时，很多能力（例如 ExitPolicy 的自动减仓/卖出证据）会被门禁挡住，只能 shadow；
- 这份报告能直观看到：目前有多少周度样本、其中多少是 real_weekly（真实周度）/ backfill（回填），距离门禁目标还差多少。
"""

from __future__ import annotations

import argparse
import json


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-weeks-target", type=int, default=4)
    ap.add_argument("--no-write", action="store_true", help="Do not write SSOT; print only")
    return ap.parse_args()


def main() -> int:
    args = _parse_args()
    from zservices.preflight.weekly_evidence_progress_service import generate_weekly_evidence_progress_report

    rep = generate_weekly_evidence_progress_report(min_weeks_target=int(args.min_weeks_target), write=(not bool(args.no_write)))
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
