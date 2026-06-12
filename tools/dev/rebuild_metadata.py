#!/usr/bin/env python3
"""
文件路径: tools/dev/rebuild_metadata.py
文件名: rebuild_metadata.py
文件职责:
- 提供"元数据重建"的稳定入口（供人/AI 使用，避免另起炉灶）；
- fix-metadata-1 B2 后：该入口只允许 unified metadata SSOT（不触发 legacy 扫盘器）。

背景说明（避免误解）:
- legacy 元数据体系：`trad_data/metadata/**`（MetaManagerFactory + DataMetaManager 扫 CSV 推断）
- 当前 SSOT：`zservices.data.core.metadata_manager.MetadataManager`
  + 元数据文件: `trad_data/unified/metadata/*.meta.json`
  + 生成方式: 从 `trad_data/unified/raw/**` facts-only 回填（可重复执行）

用法（容器内推荐）:
  python tools/dev/rebuild_metadata.py --recent-days 7
  python tools/dev/rebuild_metadata.py --data-types stock,index_daily --recent-days 0
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def _repo_root() -> Path:
    # 兼容: 容器内 /app；本地运行则以脚本路径定位 repo root
    return Path("/app") if Path("/app").exists() else Path(__file__).resolve().parents[2]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--data-types",
        default="",
        help="逗号分隔；为空表示回填所有支持的数据类型（推荐留空）。",
    )
    ap.add_argument(
        "--recent-days",
        type=int,
        default=7,
        help="回填后跑一次最近 N 天一致性校验；0 表示跳过校验。",
    )
    ap.add_argument(
        "--sample-n",
        type=int,
        default=20,
        help="回填校验抽样数量（facts-only；用于发现 meta.json 推断错误）。",
    )
    args = ap.parse_args()

    root = _repo_root()
    backfill = root / "tools" / "diagnostics" / "backfill_unified_metadata_ssot.py"
    recent = root / "tools" / "diagnostics" / "unified_metadata_recent_consistency_check.py"

    if not backfill.exists():
        raise FileNotFoundError(str(backfill))

    print("=" * 80)
    print("[brick] 元数据重建（unified metadata SSOT）")
    print("=" * 80)

    cmd = [
        sys.executable,
        str(backfill),
        "--data-types",
        str(args.data_types),
        "--sample-n",
        str(int(args.sample_n)),
    ]
    print(f"[rebuild_metadata] run: {' '.join(cmd)}")
    r = subprocess.run(cmd, cwd=str(root))
    if r.returncode != 0:
        print(f"[rebuild_metadata] ERROR: backfill failed: rc={r.returncode}")
        return int(r.returncode)

    if int(args.recent_days) > 0:
        if not recent.exists():
            raise FileNotFoundError(str(recent))
        cmd2 = [
            sys.executable,
            str(recent),
            "--recent-days",
            str(int(args.recent_days)),
        ]
        print(f"[rebuild_metadata] run: {' '.join(cmd2)}")
        r2 = subprocess.run(cmd2, cwd=str(root))
        if r2.returncode != 0:
            print(f"[rebuild_metadata] ERROR: recent consistency check failed: rc={r2.returncode}")
            return int(r2.returncode)

    print("=" * 80)
    print("[ok] [rebuild_metadata] done (SSOT-only)")
    print("=" * 80)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
