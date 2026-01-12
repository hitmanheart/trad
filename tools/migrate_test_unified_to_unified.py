#!/usr/bin/env python3
"""
文件路径：tools/migrate_test_unified_to_unified.py
文件名：migrate_test_unified_to_unified.py
主要功能/职责：将一次“误写入 test_unified 的日期快照”迁移覆盖到 unified，并触发双存储后处理（date→symbol）。
"""

from __future__ import annotations

import argparse
import logging
import shutil
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from share.types import DataType
from zservices.data.core.unified_download_core import UnifiedDataDownloadCore

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _SnapshotMapping:
    data_type: DataType
    src_rel_template: str
    dst_rel_template: str

    def src_path(self, *, src_root: Path, trade_date: str) -> Path:
        return src_root / self.src_rel_template.format(trade_date=trade_date)

    def dst_path(self, *, dst_root: Path, trade_date: str) -> Path:
        return dst_root / self.dst_rel_template.format(trade_date=trade_date)


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Migrate date snapshots from trad_data/test_unified/raw to trad_data/unified/raw and run post-process.",
    )
    p.add_argument(
        "--start-date",
        type=str,
        default=None,
        help="YYYY-MM-DD or YYYYMMDD; default inferred from test_unified stock_daily snapshots",
    )
    p.add_argument(
        "--end-date",
        type=str,
        default=None,
        help="YYYY-MM-DD or YYYYMMDD; default inferred from test_unified stock_daily snapshots",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Only print intended actions; do not copy or generate",
    )
    p.add_argument(
        "--skip-index-date-snapshot",
        action="store_true",
        help="Do not (re)generate index_daily date snapshots (YYYYMMDD_index_daily.csv).",
    )
    p.add_argument(
        "--skip-share-capital-snapshot",
        action="store_true",
        help="Do not (re)generate share_capital date snapshots from stock_fundamental snapshots.",
    )
    p.add_argument(
        "--skip-post-process",
        action="store_true",
        help="Do not run dual-storage post-process (date snapshots -> symbol files).",
    )
    return p.parse_args()


def _normalize_yyyymmdd(s: str) -> str:
    s = s.strip()
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        return s.replace("-", "")
    if len(s) == 8 and s.isdigit():
        return s
    raise ValueError(f"invalid date: {s!r} (expected YYYY-MM-DD or YYYYMMDD)")


def _to_yyyy_mm_dd(yyyymmdd: str) -> str:
    return f"{yyyymmdd[:4]}-{yyyymmdd[4:6]}-{yyyymmdd[6:8]}"


def _infer_date_window_from_test_stock_daily(*, src_raw_root: Path) -> tuple[str, str]:
    daily_dir = src_raw_root / "stock" / "stock_daily" / "daily"
    if not daily_dir.exists():
        raise FileNotFoundError(f"missing test_unified daily dir: {daily_dir}")
    dates: list[str] = []
    for p in daily_dir.glob("*_stock_daily.csv"):
        name = p.name
        if len(name) >= 8 and name[:8].isdigit():
            dates.append(name[:8])
    if not dates:
        raise RuntimeError(f"no stock_daily snapshots found in: {daily_dir}")
    dates = sorted(set(dates))
    return dates[0], dates[-1]


def _iter_trade_dates_from_snapshots(*, src_raw_root: Path, start: str, end: str) -> list[str]:
    daily_dir = src_raw_root / "stock" / "stock_daily" / "daily"
    dates: list[str] = []
    for p in daily_dir.glob("*_stock_daily.csv"):
        name = p.name
        if len(name) >= 8 and name[:8].isdigit():
            td = name[:8]
            if start <= td <= end:
                dates.append(td)
    return sorted(set(dates))


def _copy_file(*, src: Path, dst: Path, dry_run: bool) -> None:
    if not src.exists():
        raise FileNotFoundError(str(src))
    if dry_run:
        logger.info("[DRY-RUN] copy %s -> %s", src, dst)
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    # copy2: keep timestamps, helps debugging and auditing.
    shutil.copy2(src, dst)


def _copy_snapshots(
    *,
    trade_dates: Iterable[str],
    src_raw_root: Path,
    dst_raw_root: Path,
    dry_run: bool,
) -> None:
    mappings: list[_SnapshotMapping] = [
        _SnapshotMapping(
            data_type=DataType.STOCK,
            src_rel_template="stock/stock_daily/daily/{trade_date}_stock_daily.csv",
            dst_rel_template="stock/stock_daily/daily/{trade_date}_stock_daily.csv",
        ),
        _SnapshotMapping(
            data_type=DataType.STOCK_FUNDAMENTAL,
            src_rel_template="stock/fundamental/daily/{trade_date}_fundamental.csv",
            dst_rel_template="stock/fundamental/daily/{trade_date}_fundamental.csv",
        ),
        _SnapshotMapping(
            data_type=DataType.FUND_DATA,
            src_rel_template="fund/flow/fund_flow_{trade_date}.csv",
            dst_rel_template="fund/flow/fund_flow_{trade_date}.csv",
        ),
        _SnapshotMapping(
            data_type=DataType.ENHANCED_MONEY_FLOW,
            src_rel_template="fund/moneyflow/{trade_date}_moneyflow.csv",
            dst_rel_template="fund/moneyflow/{trade_date}_moneyflow.csv",
        ),
        _SnapshotMapping(
            data_type=DataType.DRAGON_TIGER_LIST,
            src_rel_template="dragon_tiger/{trade_date}_dragon_tiger.csv",
            dst_rel_template="dragon_tiger/{trade_date}_dragon_tiger.csv",
        ),
        _SnapshotMapping(
            data_type=DataType.INSTITUTIONAL_FLOW,
            src_rel_template="fund/institutional_flow/daily/{trade_date}_institutional_flow.csv",
            dst_rel_template="fund/institutional_flow/daily/{trade_date}_institutional_flow.csv",
        ),
    ]

    for td in trade_dates:
        for m in mappings:
            src = m.src_path(src_root=src_raw_root, trade_date=td)
            dst = m.dst_path(dst_root=dst_raw_root, trade_date=td)
            _copy_file(src=src, dst=dst, dry_run=dry_run)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = _parse_args()

    src_raw_root = Path("/app/trad_data/test_unified/raw")
    dst_raw_root = Path("/app/trad_data/unified/raw")

    if args.start_date is None or args.end_date is None:
        inferred_start, inferred_end = _infer_date_window_from_test_stock_daily(
            src_raw_root=src_raw_root
        )
        start = _normalize_yyyymmdd(args.start_date) if args.start_date else inferred_start
        end = _normalize_yyyymmdd(args.end_date) if args.end_date else inferred_end
    else:
        start = _normalize_yyyymmdd(args.start_date)
        end = _normalize_yyyymmdd(args.end_date)

    if start > end:
        raise ValueError(f"start_date > end_date: {start} > {end}")

    trade_dates = _iter_trade_dates_from_snapshots(
        src_raw_root=src_raw_root,
        start=start,
        end=end,
    )
    if not trade_dates:
        raise RuntimeError("no trade_dates found in the specified window")

    logger.info("迁移窗口: %s ~ %s (trade_dates=%s)", start, end, len(trade_dates))
    logger.info("源目录: %s", src_raw_root)
    logger.info("目标目录: %s", dst_raw_root)

    logger.info("步骤1/3：覆盖式复制 date 快照（test_unified -> unified）")
    _copy_snapshots(
        trade_dates=trade_dates,
        src_raw_root=src_raw_root,
        dst_raw_root=dst_raw_root,
        dry_run=bool(args.dry_run),
    )

    core = UnifiedDataDownloadCore()
    if str(core.data_root) != str(dst_raw_root):
        logger.warning(
            "UnifiedDataDownloadCore.data_root=%s (expected %s)；如果你在测试环境运行了该脚本，请确保未设置 TESTING=true。",
            core.data_root,
            dst_raw_root,
        )

    logger.info("步骤2/3：补齐派生型 date 快照（share_capital/index_daily）")
    if not args.skip_share_capital_snapshot:
        for td in trade_dates:
            if args.dry_run:
                logger.info("[DRY-RUN] derive share_capital snapshot for %s", td)
                continue
            core.download_date_snapshot(
                data_type=DataType.SHARE_CAPITAL,
                trade_date=td,
                force=True,
            )

    if not args.skip_index_date_snapshot:
        for td in trade_dates:
            if args.dry_run:
                logger.info("[DRY-RUN] download index_daily date snapshot for %s", td)
                continue
            core.download_date_snapshot(
                data_type=DataType.INDEX_DAILY,
                trade_date=td,
                force=True,
            )

    logger.info("步骤3/3：双存储后处理（date -> symbol）")
    if not args.skip_post_process:
        start_s = _to_yyyy_mm_dd(start)
        end_s = _to_yyyy_mm_dd(end)
        dual_types = [
            DataType.STOCK,
            DataType.STOCK_FUNDAMENTAL,
            DataType.SHARE_CAPITAL,
            DataType.ENHANCED_MONEY_FLOW,
            DataType.INSTITUTIONAL_FLOW,
        ]
        for dt in dual_types:
            if args.dry_run:
                logger.info("[DRY-RUN] post-process %s %s~%s", dt.value, start_s, end_s)
                continue
            r = core.convert_date_snapshots_to_symbol_store(
                dt,
                start_date=start_s,
                end_date=end_s,
            )
            logger.info("post-process %s: %s", dt.value, r)

    logger.info("完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
