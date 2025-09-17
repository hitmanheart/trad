#!/usr/bin/env python3
"""
测试UI按钮功能：模拟"获取近3年股票、资金和指数数据"按钮
"""

import sys

sys.path.append("/app")

from services.data_operation_service import DataOperationService
from services.universe_resolver import UniverseResolver
from trad_data.stock_pool_factory import StockPoolManagerFactory


def test_ui_button_function():
    """测试UI按钮功能"""
    print("=== 模拟UI按钮功能测试 ===")

    try:
        # 1. 获取股票池
        print("\n1. 获取股票池...")
        factory = StockPoolManagerFactory.get_instance()
        spm = factory.get_stock_pool_manager()
        all_stocks = spm.get_all_stocks_full()
        stock_symbols = all_stocks["symbol"].tolist()[:10] if not all_stocks.empty else []
        print(f"股票数量: {len(stock_symbols)}")
        print(f"股票样本: {stock_symbols[:5]}")

        # 2. 获取指数代码
        print("\n2. 获取指数代码...")
        resolver = UniverseResolver()
        indices = resolver.get_major_indices()
        index_symbols = [asset.symbol for asset in indices]
        print(f"指数数量: {len(index_symbols)}")
        print(f"指数代码: {index_symbols[:5]}")

        # 3. 执行数据编排分析
        print("\n3. 执行数据编排分析...")
        service = DataOperationService()
        result = service.orchestrate_unified_data_analysis_and_download(
            stock_symbols=stock_symbols[:5],  # 只测试前5只股票
            index_symbols=index_symbols[:3],  # 只测试前3只指数
            enable_integrity_check=True,
            use_cache=False,
        )

        # 4. 显示结果
        print("\n4. 分析结果:")
        print(f"成功: {result.get('success', False)}")
        print(f"错误: {result.get('error', 'None')}")

        if result.get("success", False):
            download_needs = result.get("download_needs", {})
            print("\n下载需求:")
            print(f"  股票需要下载: {download_needs.get('stock', False)}")
            print(f"  资金需要下载: {download_needs.get('fund', False)}")
            print(f"  指数需要下载: {download_needs.get('index', False)}")

            summary = result.get("summary", {})
            print("\n摘要:")
            print(f"  需要下载: {summary.get('needs_download', False)}")
            print(f"  股票数量: {summary.get('stock_symbols_count', 0)}")
            print(f"  指数数量: {summary.get('index_symbols_count', 0)}")

            analysis_results = result.get("analysis_results", {})
            print("\n分析结果详情:")
            for data_type, analysis in analysis_results.items():
                if isinstance(analysis, dict):
                    gaps = analysis.get("gaps", [])
                    print(f"  {data_type}: {len(gaps)} 个缺口")

        print("\n=== 测试完成 ===")
        return True

    except Exception as e:
        print(f"测试失败: {e}")
        import traceback

        traceback.print_exc()
        return False


if __name__ == "__main__":
    test_ui_button_function()
