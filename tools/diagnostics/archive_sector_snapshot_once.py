#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/archive_sector_snapshot_once.py
文件名：archive_sector_snapshot_once.py
文件职责：为已退役的板块快照归档命令提示正式调度入口。
"""

from __future__ import annotations

import sys


def main() -> int:
    sys.stderr.write(
        "旧板块快照归档命令已退役。手工刷新请在数据管理的初始下载中仅选择 "
        "ths_index 和 ths_member，由正式 scheduler 受理。\n"
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
