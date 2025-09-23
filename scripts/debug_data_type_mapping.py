#!/usr/bin/env python3
"""
调试数据类型映射问题

用于调试unified_data_type_manager的异常情况
"""

import sys
from pathlib import Path

# 使用正确的导入路径
from core.config.unified_data_type_manager import UnifiedDataTypeManager
from core.services.gap_analysis_service import GapAnalysisService
from core.services.stock_basic_info_service import StockBasicInfoService

# 添加项目根目录到路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))


def debug_data_type_mapping():
    """调试数据类型映射"""
    print("🚀 开始调试数据类型映射...")

    try:
        # 初始化管理器
        manager = UnifiedDataTypeManager()
        print("✅ UnifiedDataTypeManager 初始化成功")

        # 测试数据类型注册
        from core.config.unified_data_type_manager import DataType

        test_types = [DataType.STOCK, DataType.FUND_DATA, DataType.INDEX_DAILY]
        for data_type in test_types:
            try:
                info = manager.get_core_type_info(data_type)
                print(
                    f"✅ 数据类型 {data_type.value} 信息获取成功: "
                    f"{info.display_name if info else 'None'}"
                )
            except Exception as e:
                print(f"❌ 数据类型 {data_type.value} 信息获取失败: {e}")

        # 测试服务实例化
        _ = StockBasicInfoService()
        _ = GapAnalysisService()

        print("✅ 服务实例化正常")

    except Exception as e:
        print(f"❌ 调试过程中发生错误: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    debug_data_type_mapping()
