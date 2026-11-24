"""
文件路径：tools/trad_data_unified_snapshot_check.py
文件名：trad_data_unified_snapshot_check.py
文件职责：只读检查研究快照的行情覆盖和已发布代次是否达到本次截止日。

设计约束：
- 只读检查：不写入 SSOT，不改变任何业务语义。
- fail-fast：检查不通过就退出非 0，避免"用旧数据静默跑长任务"。
"""

from __future__ import annotations

import argparse
from datetime import date as _date
from pathlib import Path

from zservices.data.trad_data_snapshot_runtime import (
    HOST_UNIFIED_ROOT,
    build_snapshot_status,
    published_snapshot_covers,
)


def _dict_or_empty(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--end-date",
        type=str,
        default="",
        help="本次要跑的回测截止日（YYYY-MM-DD；默认=今天）。",
    )
    p.add_argument(
        "--receipts-dir",
        type=str,
        default="runtime_data/tmp/run_receipts",
        help="run_receipts 目录（默认：runtime_data/tmp/run_receipts）。",
    )
    return p.parse_args()


def main() -> int:
    args = _parse_args()
    end_iso = str(args.end_date or "").strip() or _date.today().isoformat()
    _ = Path(str(args.receipts_dir))  # backward-compatible arg; currently unused
    # iofast mounts the frozen volume at this path. The source tree is absent here.
    snapshot_root = HOST_UNIFIED_ROOT
    status = build_snapshot_status(
        host_root=snapshot_root,
        snapshot_root=snapshot_root,
        required_end_date=end_iso,
        refresh_reason="manual_snapshot_check",
    )
    end_ymd = str(status.get("required_end_ymd") or "")
    snapshot = _dict_or_empty(status.get("snapshot"))
    latest_stock = str(_dict_or_empty(snapshot.get("stock_daily")).get("latest_trade_date") or "")
    latest_index = str(_dict_or_empty(snapshot.get("index_daily")).get("latest_trade_date") or "")
    if not latest_stock or not latest_index:
        print("snapshot_invalid: latest_trade_date missing in snapshot contents; inspect /app/trad_data/unified")
        return 2
    if not published_snapshot_covers(snapshot_root=snapshot_root, status=status):
        print(
            "snapshot_stale: published generation or snapshot coverage does not meet required end_date; "
            f"required_end_date={end_iso} required_end_ymd={end_ymd} "
            f"snapshot_latest_stock={latest_stock} snapshot_latest_index={latest_index}"
        )
        return 2

    print(
        "snapshot_ok: "
        f"required_end_date={end_iso} snapshot_latest_stock_daily_ymd={latest_stock} "
        f"snapshot_latest_index_daily_ymd={latest_index}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
