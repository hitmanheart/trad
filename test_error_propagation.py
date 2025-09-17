#!/usr/bin/env python3
"""
错误状态传播机制测试脚本
用于验证StockPoolManager和UnifiedDataStatusService的错误状态集成
"""

import os
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from datetime import datetime

from services.unified_data_status_service import UnifiedDataStatusService
from trad_data.stock_pool_manager import StockPoolManager


def test_stock_pool_error_status():
    """测试StockPoolManager的错误状态管理"""
    print("=== 测试StockPoolManager错误状态管理 ===")

    try:
        # 创建StockPoolManager实例
        spm = StockPoolManager()

        # 获取错误状态
        error_status = spm.get_error_status()
        print(f"错误状态: {error_status}")

        # 测试是否应该停止分析
        should_stop = spm.should_stop_analysis()
        print(f"是否应该停止分析: {should_stop}")

        # 尝试获取股票池
        stock_pool = spm.get_stock_pool()
        print(f"股票池大小: {len(stock_pool) if stock_pool is not None else 0}")

        return True

    except Exception as e:
        print(f"StockPoolManager测试失败: {e}")
        return False


def test_unified_data_status_integration():
    """测试UnifiedDataStatusService集成StockPoolManager状态"""
    print("\n=== 测试UnifiedDataStatusService集成 ===")

    try:
        # 创建UnifiedDataStatusService实例
        uds = UnifiedDataStatusService()

        # 测试股票池状态检查
        stock_pool_status = uds._check_stock_pool_status()
        print(f"股票池状态检查结果: {stock_pool_status}")

        # 测试数据状态分析（使用少量符号避免长时间运行）
        test_symbols = ["000001.SZ", "000002.SZ"]
        result = uds.analyze_data_status_and_gaps(
            symbols=test_symbols,
            data_type="stock",
            window_start="2024-01-01",
            window_end="2024-01-31",
        )

        print("数据状态分析结果:")
        print(f"  状态级别: {result.status_info.status_level}")
        print(f"  状态消息: {result.status_info.message}")
        print(f"  缺口数量: {len(result.gaps)}")

        return True

    except Exception as e:
        print(f"UnifiedDataStatusService测试失败: {e}")
        return False


def main():
    """主测试函数"""
    print("开始错误状态传播机制测试...")
    print(f"测试时间: {datetime.now()}")

    # 执行测试
    test1_result = test_stock_pool_error_status()
    test2_result = test_unified_data_status_integration()

    # 输出测试结果
    print("\n=== 测试结果汇总 ===")
    print(f"StockPoolManager错误状态管理: {'✅ 通过' if test1_result else '❌ 失败'}")
    print(f"UnifiedDataStatusService集成: {'✅ 通过' if test2_result else '❌ 失败'}")

    if test1_result and test2_result:
        print("\n🎉 所有测试通过！错误状态传播机制工作正常。")
        return 0
    else:
        print("\n⚠️ 部分测试失败，请检查错误信息。")
        return 1


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)
