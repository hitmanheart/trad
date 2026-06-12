#!/usr/bin/env python3
"""
文件路径：tools/diagnostics/metadata_and_storage_check.py
文件名：metadata_and_storage_check.py
文件职责：
- 冒烟验证 unified metadata SSOT（`trad_data/unified/metadata/*.meta.json`）可读取、可查询、字段形态合理
- 输出 facts-only 的"覆盖/最新日期/文件数/存储模式"等摘要

设计约束：
- 只读诊断；不触发下载、不访问外网、不扫描 legacy `trad_data/metadata/**`
- 不改变任何回测/训练/下载业务语义
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, "/app" if Path("/app").exists() else str(Path(__file__).parent.parent))

from config.path_manager import get_path_manager
from share.types import DataType
from zservices.data.core.metadata_manager import MetadataManager


def _resolve_meta_path(data_type: DataType) -> Path:
    pm = get_path_manager()
    candidates = [
        pm.get_data_dir("metadata") / f"{data_type.value.lower()}.meta.json",
        pm.get_trad_data_root() / "unified" / "metadata" / f"{data_type.value.lower()}.meta.json",
        Path("trad_data/unified/metadata") / f"{data_type.value.lower()}.meta.json",
    ]
    for p in candidates:
        if p.exists():
            return p
    return candidates[0]


def _load_json(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    return obj if isinstance(obj, dict) else {}


def _print_one(mm: MetadataManager, data_type: DataType, *, sample_key: str | None = None) -> None:
    path = _resolve_meta_path(data_type)
    print(f"\n- data_type={data_type.value}")
    print(f"  - meta_path={path}")
    print(f"  - exists={path.exists()}")
    if not path.exists():
        return

    md = _load_json(path)
    print(f"  - storage_mode={md.get('storage_mode')}")
    print(f"  - version={md.get('version')}")
    stats = md.get("statistics") or {}
    if isinstance(stats, dict) and stats:
        keys = sorted([str(k) for k in stats.keys()])
        print(f"  - statistics_keys={keys[:10]}")

    # O(1) queries (SSOT)
    file_count = None
    latest = None
    try:
        file_count = mm.get_file_count(data_type)
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        pass
    try:
        latest = mm.get_latest_data_date(data_type)
    except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
        pass

    print(f"  - file_count={file_count}")
    print(f"  - latest_data_date={latest.date().isoformat() if latest else None}")

    # sample entry: prefer caller-provided key; otherwise pick first key from index.
    storage_mode = str(md.get("storage_mode") or "")
    index_key = None
    if storage_mode in {"symbol_based", "event_based"}:
        index_key = "symbol_index"
    elif storage_mode in {"date_based", "period_based"}:
        index_key = "date_index"
    elif storage_mode == "global_versioned":
        index_key = "version_index"

    if not sample_key and index_key:
        idx = md.get(index_key) or {}
        if isinstance(idx, dict) and idx:
            sample_key = next(iter(idx.keys()))

    if sample_key:
        entry = None
        try:
            entry = mm.get_metadata(data_type, str(sample_key))
        except (KeyError, TypeError, ValueError):
            entry = None
        print(f"  - sample_key={sample_key}")
        if isinstance(entry, dict):
            print(
                "  - sample_entry={"
                f"start_date:{entry.get('start_date')}, "
                f"end_date:{entry.get('end_date')}, "
                f"record_count:{entry.get('record_count')}, "
                f"downloaded:{entry.get('downloaded')}"
                "}"
            )
        else:
            print("  - sample_entry=None")


def main() -> int:
    print("=" * 80)
    print("[test] unified metadata SSOT 冒烟检查（只读）")
    print("=" * 80)

    pm = get_path_manager()
    mm = MetadataManager(metadata_root=str(pm.get_data_dir("metadata")))

    # 常用且覆盖面广的数据类型。这里只验证 SSOT 文件与 O(1) 查询能力，不做逐日缺口推断。
    checks: list[tuple[DataType, str | None]] = [
        (DataType.STOCK, "000001.SZ"),
        (DataType.INDEX_DAILY, "000001.SH"),
        (DataType.STOCK_TECHNICAL, "000001.SZ"),
        (DataType.MARGIN, None),  # 用 meta.json 的第一个 key 做 sample
        (DataType.FINA_INDICATOR, "20251230"),  # period_based/date_index: key=trade_date
    ]

    for dt, key in checks:
        _print_one(mm, dt, sample_key=key)

    print("\n" + "=" * 80)
    print("[ok] 检查完成（facts-only；不写入/不下载/不扫描 legacy）")
    print("=" * 80)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
