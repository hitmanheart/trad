#!/usr/bin/env python3
"""
检查当前数据状态和缺口分析
"""

from services.unified_data_status_service import UnifiedDataStatusService


def main():
    try:
        # 初始化服务
        service = UnifiedDataStatusService()

        # 获取股票池
        try:
            from trad_data.stock_pool_manager import StockPoolManager

            stock_pool_manager = StockPoolManager()
            all_stocks = stock_pool_manager.get_all_stocks_full()
            stock_symbols = [stock["symbol"] for stock in all_stocks] if all_stocks else []

            # 如果股票池为空，使用默认列表
            if not stock_symbols:
                print("股票池为空，使用默认股票列表")
                stock_symbols = [
                    "000001.SZ",
                    "000002.SZ",
                    "000858.SZ",
                    "002415.SZ",
                    "300059.SZ",
                    "600000.SH",
                    "600036.SH",
                    "600519.SH",
                    "600887.SH",
                    "601318.SH",
                ]
        except Exception as e:
            print(f"无法获取股票池，使用默认股票列表: {e}")
            # 使用一些常见的股票代码作为测试
            stock_symbols = [
                "000001.SZ",
                "000002.SZ",
                "000858.SZ",
                "002415.SZ",
                "300059.SZ",
                "600000.SH",
                "600036.SH",
                "600519.SH",
                "600887.SH",
                "601318.SH",
            ]

        print("=== 当前股票池信息 ===")
        print(f"股票池总数: {len(stock_symbols)}")
        print(f"前10只股票: {stock_symbols[:10]}")

        # 分析股票数据状态和缺口
        print("\n=== 股票数据状态分析 ===")
        stock_result = service.analyze_data_status_and_gaps(
            symbols=stock_symbols,
            data_type="stock_daily",
            window_start="2022-01-01",
            window_end="2025-01-15",
        )

        print(f"股票数据状态: {stock_result.status_info.status_level.value}")
        print(f"状态消息: {stock_result.status_info.message}")
        print(f"总股票数: {stock_result.status_info.total_symbols}")
        print(f"有缺口股票数: {stock_result.status_info.symbols_with_gaps}")
        print(f"总缺失天数: {stock_result.status_info.total_missing_days}")
        print(f"股票数据缺口数量: {len(stock_result.gaps)}")

        # 分析资金数据状态和缺口
        print("\n=== 资金数据状态分析 ===")
        fund_result = service.analyze_data_status_and_gaps(
            symbols=stock_symbols,
            data_type="fund",
            window_start="2022-01-01",
            window_end="2025-01-15",
        )

        print(f"资金数据状态: {fund_result.status_info.status_level.value}")
        print(f"状态消息: {fund_result.status_info.message}")
        print(f"总股票数: {fund_result.status_info.total_symbols}")
        print(f"有缺口股票数: {fund_result.status_info.symbols_with_gaps}")
        print(f"总缺失天数: {fund_result.status_info.total_missing_days}")
        print(f"资金数据缺口数量: {len(fund_result.gaps)}")

        # 分析指数数据状态和缺口
        print("\n=== 指数数据状态分析 ===")
        # 使用常见的指数代码
        index_symbols = [
            "000001.SH",
            "399001.SZ",
            "399006.SZ",
            "000300.SH",
            "000905.SH",
            "000852.SH",
            "399005.SZ",
            "399102.SZ",
            "000016.SH",
            "000688.SH",
        ]

        index_result = service.analyze_data_status_and_gaps(
            symbols=index_symbols,
            data_type="index",
            window_start="2022-01-01",
            window_end="2025-01-15",
        )

        print(f"指数数据状态: {index_result.status_info.status_level.value}")
        print(f"状态消息: {index_result.status_info.message}")
        print(f"总指数数: {index_result.status_info.total_symbols}")
        print(f"有缺口指数数: {index_result.status_info.symbols_with_gaps}")
        print(f"总缺失天数: {index_result.status_info.total_missing_days}")
        print(f"指数数据缺口数量: {len(index_result.gaps)}")

        # 显示前5个股票数据缺口详情
        if stock_result.gaps:
            print("\n=== 前5个股票数据缺口详情 ===")
            for i, gap in enumerate(stock_result.gaps[:5]):
                symbol = gap.get("symbol", "N/A")
                missing_days = gap.get("missing_days", 0)
                start_date = gap.get("start_date", "N/A")
                end_date = gap.get("end_date", "N/A")
                gap_info = f"缺失{missing_days}天 ({start_date} ~ {end_date})"
                print(f"  {i + 1}. {symbol} - 股票日线 - {gap_info}")

        # 显示前5个资金数据缺口详情
        if fund_result.gaps:
            print("\n=== 前5个资金数据缺口详情 ===")
            for i, gap in enumerate(fund_result.gaps[:5]):
                symbol = gap.get("symbol", "N/A")
                missing_days = gap.get("missing_days", 0)
                start_date = gap.get("start_date", "N/A")
                end_date = gap.get("end_date", "N/A")
                gap_info = f"缺失{missing_days}天 ({start_date} ~ {end_date})"
                print(f"  {i + 1}. {symbol} - 资金流向 - {gap_info}")

        # 显示前5个指数数据缺口详情
        if index_result.gaps:
            print("\n=== 前5个指数数据缺口详情 ===")
            for i, gap in enumerate(index_result.gaps[:5]):
                symbol = gap.get("symbol", "N/A")
                missing_days = gap.get("missing_days", 0)
                start_date = gap.get("start_date", "N/A")
                end_date = gap.get("end_date", "N/A")
                gap_info = (
                    f"  {i + 1}. {symbol} - 指数数据 - 缺失{missing_days}天 "
                    f"({start_date} ~ {end_date})"
                )
                print(gap_info)

        # 计算总体数据缺口统计
        print("\n=== 总体数据缺口统计 ===")
        total_stock_gaps = len(stock_result.gaps)
        total_fund_gaps = len(fund_result.gaps)
        total_index_gaps = len(index_result.gaps)
        total_gaps = total_stock_gaps + total_fund_gaps + total_index_gaps

        total_stock_missing_days = stock_result.status_info.total_missing_days
        total_fund_missing_days = fund_result.status_info.total_missing_days
        total_index_missing_days = index_result.status_info.total_missing_days
        total_missing_days = (
            total_stock_missing_days + total_fund_missing_days + total_index_missing_days
        )

        print(f"股票数据缺口: {total_stock_gaps}个，缺失{total_stock_missing_days}天")
        print(f"资金数据缺口: {total_fund_gaps}个，缺失{total_fund_missing_days}天")
        print(f"指数数据缺口: {total_index_gaps}个，缺失{total_index_missing_days}天")
        print(f"总计缺口: {total_gaps}个，缺失{total_missing_days}天")

        # 估算下载时间和数据量
        print("\n=== 下载预估 ===")
        # 假设每个缺口平均需要0.1秒下载，每天数据约0.01MB
        estimated_time = total_missing_days * 0.1
        estimated_volume = total_missing_days * 0.01

        print(f"预计下载时间: {estimated_time:.1f}秒 ({estimated_time / 60:.1f}分钟)")
        print(f"预计数据量: {estimated_volume:.1f}MB")

    except Exception as e:
        print(f"执行出错: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    main()
