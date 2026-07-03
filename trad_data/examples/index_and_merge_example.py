#!/usr/bin/env python
"""索引管理和文件合并功能使用示例"""

import logging

import pandas as pd

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)
INDEX_MERGE_EXAMPLE_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)

try:
    from trad_data.index_manager import global_index_manager
    from trad_data.scripts.analyze_and_merge_stock_files import StockFileAnalyzer
    from zinfra.persistence.unified_data_manager import UnifiedDataManager as DataManager
except ImportError as e:
    logger.error("导入模块失败: %s", e)
    exit(1)


def demonstrate_index_features() -> None:
    """演示索引管理器的主要功能"""
    logger.info("===== 演示索引管理器功能 =====")

    try:
        # 批量更新索引
        logger.info("1. 批量更新索引文件")
        global_index_manager.batch_update_index(data_type="daily")
        logger.info("索引文件已批量更新")

        # 获取单个股票的文件信息
        logger.info("2. 获取单个股票的文件信息")
        symbol_to_check = "000001"
        coverage_map = global_index_manager.get_symbol_coverage_map("daily")
        file_info = coverage_map.get(symbol_to_check)
        if file_info:
            logger.info("股票 %s 的文件信息: %s", symbol_to_check, file_info)
        else:
            logger.warning("未找到股票 %s 的文件信息", symbol_to_check)

        # 获取所有股票代码
        logger.info("3. 获取所有股票代码")
        all_symbols = sorted(coverage_map)
        if all_symbols:
            logger.info("共有 %s 只股票的索引信息", len(all_symbols))
            logger.info("前10只股票代码: %s", all_symbols[:10])
        else:
            logger.warning("未找到任何股票的索引信息")

        # 验证索引一致性
        logger.info("4. 验证索引一致性")
        missing_full_paths = [
            symbol
            for symbol, info in coverage_map.items()
            if isinstance(info, dict) and not info.get("full_path")
        ]
        if not missing_full_paths:
            logger.info("索引文件与实际文件一致")
        else:
            logger.warning("索引文件存在缺少 full_path 的条目: %s", missing_full_paths[:10])

    except INDEX_MERGE_EXAMPLE_RECOVERABLE_EXCEPTIONS as e:
        logger.error("演示索引管理器功能时出错: %s", e, exc_info=True)


def demonstrate_file_analysis_and_merge() -> None:
    """演示文件分析和合并功能"""
    logger.info("\n===== 演示文件分析和合并功能 =====")

    try:
        # 创建文件分析器实例
        analyzer = StockFileAnalyzer(data_type="stock", freq="daily")

        # 分析股票数据文件
        logger.info("1. 分析股票数据文件")
        analysis_results = analyzer.analyze_files()

        # 统计分析结果
        multiple_files_count = sum(1 for r in analysis_results if r["file_count"] > 1)
        logger.info("分析完成，发现 %s 只股票有多个数据文件需要合并。", multiple_files_count)

        # 如果有需要合并的文件，则进行合并
        if multiple_files_count > 0:
            # 获取需要合并的股票代码
            symbols_to_merge = [r["symbol"] for r in analysis_results if r["file_count"] > 1]
            logger.info("需要合并的股票 (前5个): %s", symbols_to_merge[:5])

            # 批量合并文件
            analyzer.batch_merge_files(symbols_to_merge)

            # 更新索引
            logger.info("更新索引文件...")
            global_index_manager.batch_update_index("daily")
            logger.info("索引文件已更新")

        else:
            logger.info("所有股票都只有一个数据文件，无需合并")

    except INDEX_MERGE_EXAMPLE_RECOVERABLE_EXCEPTIONS as e:
        logger.error("演示文件分析和合并功能时出错: %s", e, exc_info=True)


def demonstrate_data_manager_integration() -> None:
    """演示数据管理器与索引功能的集成"""
    logger.info("\n===== 演示数据管理器与索引功能的集成 =====")

    try:
        # 获取数据管理器实例
        dm = DataManager()

        # 加载股票数据（应该会利用索引提高效率）
        logger.info("1. 使用数据管理器加载股票数据（带索引加速）")
        symbol_to_load = "000001"
        stock_data = dm.load_stock_data(symbol_to_load, frequency="daily")
        if stock_data is not None and not stock_data.empty:
            logger.info("成功加载股票 %s 的数据，共%s条记录", symbol_to_load, len(stock_data))
            logger.info("数据日期范围: %s 至 %s", stock_data.index.min(), stock_data.index.max())
        else:
            logger.warning("未找到或无法加载股票 %s 的数据", symbol_to_load)

        # 保存数据（应该会自动更新索引）
        logger.info("2. 保存数据并自动更新索引")
        if stock_data is not None and not stock_data.empty:
            # 创建一个小的测试数据子集
            test_subset = stock_data.tail(5).copy()
            test_subset.index = pd.to_datetime(test_subset.index) + pd.Timedelta(days=1)

            # 保存
            symbol_to_save = "_TEST_SAVE_001"
            dm.save_data(test_subset, symbol_to_save, data_type="stock", frequency="daily")
            logger.info("已为股票 %s 保存演示数据", symbol_to_save)

            # 验证索引是否已更新
            new_info = global_index_manager.get_symbol_coverage_map("daily").get(symbol_to_save)
            if new_info:
                logger.info("测试股票 %s 的索引已自动更新: %s", symbol_to_save, new_info)
            else:
                logger.warning("测试股票 %s 的索引未自动更新", symbol_to_save)
        else:
            logger.warning("没有可用于保存演示的数据")

    except INDEX_MERGE_EXAMPLE_RECOVERABLE_EXCEPTIONS as e:
        logger.error("演示数据管理器与索引功能集成时出错: %s", e, exc_info=True)


def main() -> None:
    """主函数"""
    logger.info("开始演示索引管理和文件合并功能")

    # 演示索引管理器功能
    demonstrate_index_features()

    # 演示文件分析和合并功能
    demonstrate_file_analysis_and_merge()

    # 演示数据管理器与索引功能的集成
    demonstrate_data_manager_integration()

    logger.info("所有功能演示完成")


if __name__ == "__main__":
    main()
