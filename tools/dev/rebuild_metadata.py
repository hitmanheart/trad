#!/usr/bin/env python3
"""手动重建元数据

快速重建所有元数据文件，确保日期格式统一为 YYYY-MM-DD。
"""

import logging
import sys
from pathlib import Path

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def rebuild_metadata():
    """重建所有元数据"""
    # 添加项目根目录到路径（脚本工具：避免要求用户手动设置 PYTHONPATH）
    # tools/dev/rebuild_metadata.py -> tools -> repo root
    project_root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(project_root))

    # 需要先添加路径再导入项目模块
    from trad_data.metadata.manager_factory import MetaManagerFactory

    data_types = ["stock", "index_daily", "fund_data", "stock_technical"]

    print("=" * 80)
    print("元数据重建任务")
    print("=" * 80)
    print()

    for data_type in data_types:
        print(f"[rebuild_metadata] rebuilding metadata for {data_type} ...")

        try:
            manager = MetaManagerFactory.get_manager(data_type)
            if manager is None:
                print(f"[rebuild_metadata] ERROR: no manager found for {data_type}")
                continue

            # 强制刷新缓存（重新扫描CSV文件）
            print("   扫描CSV文件...")
            manager.refresh_cache()

            # 导出到metadata.json
            print("   导出元数据...")
            manager.export_metadata()

            # 获取统计信息
            metadata = manager.get_metadata()
            symbol_count = len(metadata.get("symbol_index", {}))
            total_size_mb = metadata.get("statistics", {}).get("total_size_mb", 0)

            print(f"[rebuild_metadata] OK: {data_type} metadata rebuilt")
            print(f"   - 标的数量: {symbol_count}")
            print(f"   - 数据大小: {total_size_mb:.2f} MB")
            print()

        except Exception as e:
            print(f"[rebuild_metadata] ERROR: {data_type} rebuild failed: {e}")
            logger.exception(f"重建 {data_type} 失败")
            print()

    print("=" * 80)
    print("[rebuild_metadata] done")
    print("=" * 80)


if __name__ == "__main__":
    rebuild_metadata()
