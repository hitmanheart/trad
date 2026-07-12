"""
文件路径：tools/trad_data_unified_snapshot_check.py
文件名：trad_data_unified_snapshot_check.py
文件职责：稳妥版快照 runner 的 freshness check（人话：快照是否足够新）。
        读取最近一次 trad_data_unified_snapshot_refresh 的 finish 回执（runtime_data/tmp/run_receipts，facts-only），
        并校验快照的 latest_stock_daily_ymd 覆盖到本次 end_date。

设计约束：
- 只读检查：不写入 SSOT，不改变任何业务语义。
- fail-fast：检查不通过就退出非 0，避免"用旧数据静默跑长任务"。
"""

from __future__ import annotations

import argparse
from datetime import date as _date
from pathlib import Path

from zservices.data.trad_data_snapshot_runtime import build_snapshot_status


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


def _ymd_from_iso(iso: str) -> str:
    return _date.fromisoformat(str(iso)).isoformat().replace("-", "")


def main() -> int:
    args = _parse_args()
    end_iso = str(args.end_date or "").strip() or _date.today().isoformat()
    end_ymd = _ymd_from_iso(end_iso)
    _ = Path(str(args.receipts_dir))  # backward-compatible arg; currently unused
    status = build_snapshot_status(
        host_root=Path("/app/trad_data/unified"),
        snapshot_root=Path("/app/trad_data/unified"),
        required_end_date=end_iso,
        refresh_reason="manual_snapshot_check",
    )
    snapshot = _dict_or_empty(status.get("snapshot"))
    latest_stock = str(_dict_or_empty(snapshot.get("stock_daily")).get("latest_trade_date") or "")
    latest_index = str(_dict_or_empty(snapshot.get("index_daily")).get("latest_trade_date") or "")
    if not latest_stock or not latest_index:
        print("snapshot_invalid: latest_trade_date missing in snapshot contents; inspect /app/trad_data/unified")
        return 2
    if latest_stock < end_ymd or latest_index < end_ymd:
        print(
            "snapshot_stale: snapshot latest trade date is older than required end_date; "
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
