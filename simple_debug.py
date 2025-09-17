#!/usr/bin/env python3
"""
简化版基准数据计算调试脚本
"""

import sys

sys.path.append("/app")

from core.logging.log_config import get_logger
from services.data_baseline_service import DataBaselineService
from trad_data.data_type_definitions import DataType
from trad_data.loader.data_loader import DataLoader
from trad_data.stock_pool_manager import StockPoolManager

logger = get_logger(__name__)


def main():
    """主函数"""
    try:
        logger.info("开始简化版基准数据计算调试")

        # 创建服务实例
        stock_pool_manager = StockPoolManager()
        data_loader = DataLoader()
        baseline_service = DataBaselineService(
            stock_pool_manager=stock_pool_manager, data_loader=data_loader
        )

        logger.info("服务初始化完成")

        # 获取股票生命周期信息
        stocks_lifecycle = baseline_service._get_all_stocks_with_lifecycle()
        logger.info(f"获取到 {len(stocks_lifecycle)} 只股票的生命周期信息")

        # 显示前5只股票信息
        count = 0
        for symbol, lifecycle in stocks_lifecycle.items():
            if count >= 5:
                break
            logger.info(f"股票 {symbol}: {lifecycle.name}, 状态={lifecycle.status.value}")
            count += 1

        # 计算基准
        baseline = baseline_service.calculate_baseline(
            data_type=DataType.STOCK_DAILY,
            start_date="2024-01-10",
            end_date="2024-01-15",
            include_delisted=True,
            include_suspended=True,
        )

        logger.info("基准计算完成:")
        logger.info(f"  总股票数: {baseline.total_stocks}")
        logger.info(f"  活跃股票数: {baseline.active_stocks}")
        logger.info(f"  预期记录数: {baseline.expected_records}")
        logger.info(f"  交易日数: {baseline.total_trading_days}")

        logger.info("调试完成")

    except Exception as e:
        logger.error(f"调试过程中发生错误: {e}")
        import traceback

        logger.error(f"Traceback: {traceback.format_exc()}")
        return False

    return True


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
