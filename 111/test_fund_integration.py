#!/usr/bin/env python3
"""
测试资金数据集成功能
"""

from config.config_manager import ConfigManager
from services.unified_data_downloader import UnifiedDataDownloader


def test_fund_data_integration():
    """测试资金数据集成功能"""
    print("=== 测试资金数据集成功能 ===")
    
    # 初始化
    cm = ConfigManager()
    ud = UnifiedDataDownloader(cm)
    
    print("✅ UnifiedDataDownloader初始化成功")
    print(f"📊 支持的资金数据类型: {ud.fund_data_types}")
    print(f"📁 资金数据目录: {ud.fund_data_dir}")
    
    # 测试缺口分析
    print("\n=== 测试资金数据缺口分析 ===")
    test_symbols = ['000001.SZ', '000002.SZ']
    
    try:
        result = ud.analyze_data_gaps(data_type='fund', symbols=test_symbols)
        print("✅ 缺口分析成功")
        print(f"📊 总符号数: {result['total_symbols']}")
        print(f"📊 总缺口数: {result['total_gaps']}")
        print(f"📊 缺口列表长度: {len(result['gaps'])}")
        
        if result['gaps']:
            print(f"📊 第一个缺口示例: {result['gaps'][0]}")
    except Exception as e:
        print(f"❌ 缺口分析失败: {e}")
    
    # 测试资金数据概览
    print("\n=== 测试资金数据概览 ===")
    try:
        summary = ud.get_fund_data_summary()
        print("✅ 数据概览获取成功")
        print(f"📁 数据目录: {summary['data_directory']}")
        print(f"📊 文件总数: {summary['total_files']}")
        print(f"📊 符号数量: {summary['symbols_count']}")
    except Exception as e:
        print(f"❌ 数据概览获取失败: {e}")
    
    print("\n=== 测试完成 ===")

if __name__ == "__main__":
    test_fund_data_integration()
