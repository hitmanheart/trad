#!/usr/bin/env python3
"""
文件路径: tools/dev/rebuild_metadata.py
文件名: rebuild_metadata.py
文件职责:
- deprecated/retained。旧路径只提示定向维护命令。
- 旧命令的 --data-types 只限制回填，随后的一致性检查仍使用默认类型清单。

背景说明（避免误解）:
- legacy 元数据体系：`trad_data/metadata/**`（MetaManagerFactory + DataMetaManager 扫 CSV 推断）
- 当前 SSOT：`zservices.data.core.metadata_manager.MetadataManager`
  + 元数据文件: `trad_data/unified/metadata/*.meta.json`
  + 生成方式: 从 `trad_data/unified/raw/**` facts-only 回填（可重复执行）

定向维护入口（Docker 内执行）:
  python tools/diagnostics/backfill_unified_metadata_ssot.py --data-types stock,index_daily
  python tools/diagnostics/unified_metadata_recent_consistency_check.py --data-types stock,index_daily

回填会重写所选类型的元数据索引。验收读取报告中的逐类型状态、错误和抽样结果。
"""

import sys


def main() -> int:
    sys.stderr.write(
        "元数据重建旧入口已停用。请在 Docker 中指定需要处理的类型：\n"
        "  python tools/diagnostics/backfill_unified_metadata_ssot.py --data-types <类型>\n"
        "  python tools/diagnostics/unified_metadata_recent_consistency_check.py --data-types <相同类型>\n"
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
