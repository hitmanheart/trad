#!/usr/bin/env python3
"""
临时脚本：检查路径配置一致性
"""

import sys

sys.path.insert(0, "/app")

from config.path_manager import get_path_manager
from services.gap_analysis_service import get_gap_analysis_service


def main():
    print("=== 路径配置一致性检查 ===")

    # 检查PathManager配置
    pm = get_path_manager()
    print(f"PathManager数据根路径: {pm.get_data_dir('raw')}")
    print(f"PathManager环境信息: {pm.get_environment_info()}")

    # 检查GapAnalysisService配置
    try:
        service = get_gap_analysis_service()
        print(f"GapAnalysisService数据根路径: {service.data_root}")

        # 比较路径是否一致
        pm_path = str(pm.get_data_dir("raw"))
        gap_path = str(service.data_root)

        print("\n=== 路径一致性对比 ===")
        print(f"PathManager路径: {pm_path}")
        print(f"GapAnalysisService路径: {gap_path}")
        print(f"路径是否一致: {pm_path == gap_path}")

        if pm_path != gap_path:
            print("⚠️  发现路径不一致问题！")
        else:
            print("✅ 路径配置一致")

    except Exception as e:
        print(f"❌ GapAnalysisService初始化失败: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    main()
