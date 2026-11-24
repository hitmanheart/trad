"""
文件路径：tools/trad_data_unified_snapshot_refresh.py
文件名：trad_data_unified_snapshot_refresh.py
文件职责：稳妥版“快照 runner”能力：把宿主机挂载进容器的 /app/trad_data/unified 显式复制到 Docker volume
        挂载点 /snapshot_unified，并写入开跑/结束回执（runtime_data/tmp/run_receipts，facts-only）。

设计约束（必须遵守）：
- 不改变业务语义：只做工程层 I/O 提效准备，不改回测/评估口径，不改任何交易逻辑。
- facts-only：回执属于运行期证据，不作为 SSOT，不参与任何训练/交易决策。
- 日更可自动同步快照。本命令用于按需恢复快照，刷新须遵守研究任务的读租约。
"""

from __future__ import annotations

import argparse
from pathlib import Path

from zservices.data.trad_data_snapshot_runtime import ensure_snapshot_ready


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--source",
        type=str,
        default="/app/trad_data/unified",
        help="宿主机数据（bind mount）在容器内的路径（默认：/app/trad_data/unified）。",
    )
    p.add_argument(
        "--dest",
        type=str,
        default="/snapshot_unified",
        help="快照卷挂载点（默认：/snapshot_unified；由 docker-compose snapshotter 提供）。",
    )
    p.add_argument(
        "--end-date",
        default=None,
        help="本次研究所需的截止日（YYYY-MM-DD；默认取宿主股票与指数共同覆盖的最新日）。",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="允许清空 dest 后重建快照（只影响快照卷，不影响宿主机 SSOT）。",
    )
    return p.parse_args()


def main() -> int:
    args = _parse_args()
    src = Path(str(args.source))
    dst = Path(str(args.dest))
    if not bool(args.force) and dst.exists() and any(dst.iterdir()):
        raise SystemExit("dest_not_empty: snapshot volume already has data; re-run with --force to rebuild snapshot")
    out = ensure_snapshot_ready(
        host_root=src,
        snapshot_root=dst,
        required_end_date=args.end_date,
        refresh_reason="manual_cli_refresh",
        force_refresh=True,
    )
    status = str(out.get("status") or "")
    if status != "ready_after_refresh":
        print(f"blocked: unified snapshot refresh status={status or 'unknown'}")
        return 2
    snapshot = out.get("snapshot")
    snapshot_dict = snapshot if isinstance(snapshot, dict) else {}
    stock_daily = snapshot_dict.get("stock_daily")
    stock_daily_dict = stock_daily if isinstance(stock_daily, dict) else {}
    latest_ymd = str(stock_daily_dict.get("latest_trade_date") or "")
    elapsed_value = out.get("elapsed_sec")
    elapsed_sec = (
        float(elapsed_value)
        if isinstance(elapsed_value, (int, float)) and not isinstance(elapsed_value, bool)
        else 0.0
    )
    print(f"ok: refreshed unified snapshot (latest_stock_daily_ymd={latest_ymd}) elapsed={elapsed_sec:.1f}s receipt_id={str(out.get('receipt_id') or '')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
