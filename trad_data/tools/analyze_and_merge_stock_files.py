#!/usr/bin/env python3
"""股票数据文件分析与批量合并工具

功能：
1. 分析当前股票数据文件情况，统计同一只股票存在多个文件的数量
2. 提供批量合并功能，将同一只股票的多个文件合并为一个
3. 生成分析报告

使用方法：
在容器内执行: python trad_data/tools/analyze_and_merge_stock_files.py
可选参数:
--merge: 执行实际合并操作
--type: 指定数据类型 (默认: daily)
"""

import argparse
import logging
import os
import sys
from collections import defaultdict
from datetime import datetime

# 兼容直接脚本运行：当作为独立脚本执行时，动态添加项目根目录到 Python 路径后再导入
try:
    from zinfra.persistence.unified_data_manager import (
        UnifiedDataManager,
    )
except (ImportError, ModuleNotFoundError):
    sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    from zinfra.persistence.unified_data_manager import (
        UnifiedDataManager,
    )

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)
STOCK_FILE_ANALYZER_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


class StockFileAnalyzer:
    """股票数据文件分析器"""

    def __init__(self, data_type: str = "daily"):
        """初始化分析器"""
        self.data_type = data_type
        self.data_manager = UnifiedDataManager()
        self.data_path = self.data_manager.get_data_path("raw", "stock", data_type)

    def analyze(self) -> dict:
        """分析当前股票数据文件情况"""
        logger.info("开始分析 %s 类型的股票数据文件，路径: %s", self.data_type, self.data_path)

        if not self.data_path.exists():
            logger.error("数据目录不存在: %s", self.data_path)
            return {}

        csv_files = list(self.data_path.glob("*.csv"))
        symbol_to_files = defaultdict(list)
        for file in csv_files:
            try:
                symbol = file.name.split("_")[0]
                symbol_to_files[symbol].append(file)
            except IndexError:
                logger.warning("无法从文件名 %s 中解析股票代码", file.name)

        total_files = len(csv_files)
        total_symbols = len(symbol_to_files)
        multi_file_symbols = {
            sym: files for sym, files in symbol_to_files.items() if len(files) > 1
        }
        single_file_symbols_count = total_symbols - len(multi_file_symbols)

        stats = {
            "total_files": total_files,
            "total_symbols": total_symbols,
            "single_file_symbols_count": single_file_symbols_count,
            "multi_file_symbols_count": len(multi_file_symbols),
            "multi_file_details": {sym: len(files) for sym, files in multi_file_symbols.items()},
            "symbol_to_files": symbol_to_files,
        }

        self._print_analysis_results(stats)
        return stats

    def _print_analysis_results(self, stats: dict):
        """打印分析结果"""
        logger.info("===== 股票数据文件分析结果 =====")
        logger.info("总文件数: %s", stats["total_files"])
        logger.info("股票总数: %s", stats["total_symbols"])
        logger.info("单文件股票数: %s", stats["single_file_symbols_count"])
        logger.info("多文件股票数: %s", stats["multi_file_symbols_count"])

        if stats["multi_file_details"]:
            avg_files = (
                sum(stats["multi_file_details"].values()) / stats["multi_file_symbols_count"]
            )
            max_files = max(stats["multi_file_details"].items(), key=lambda item: item[1])
            logger.info("多文件股票的平均文件数: %.2f", avg_files)
            logger.info("文件数最多的股票: %s (%s个文件)", max_files[0], max_files[1])

            file_count_dist: defaultdict[int, int] = defaultdict(int)
            for count in stats["multi_file_details"].values():
                file_count_dist[count] += 1

            logger.info("文件数分布:")
            for count, num_symbols in sorted(file_count_dist.items()):
                logger.info("  %s个文件: %s只股票", count, num_symbols)

    def batch_merge(self, stats: dict | None = None) -> int:
        """批量合并多文件股票"""
        if stats is None:
            stats = self.analyze()

        if not stats.get("multi_file_symbols_count", 0):
            logger.info("没有需要合并的股票文件")
            return 0

        logger.info("开始批量合并 %s 只股票的数据文件...", stats["multi_file_symbols_count"])
        start_time = datetime.now()
        success_count = 0
        failed_count = 0
        failed_symbols = []

        for symbol in stats["multi_file_details"]:
            try:
                logger.info("合并股票 %s 的数据文件...", symbol)
                self.data_manager.load_stock_data(symbol, self.data_type, force_merge=True)
                success_count += 1
                logger.info("成功合并股票 %s 的数据文件", symbol)
            except STOCK_FILE_ANALYZER_RECOVERABLE_EXCEPTIONS as e:
                logger.error("合并股票 %s 的数据文件失败: %s", symbol, e, exc_info=True)
                failed_count += 1
                failed_symbols.append(symbol)

        end_time = datetime.now()
        duration = (end_time - start_time).total_seconds()
        logger.info("批量合并完成，耗时: %.2f秒", duration)
        logger.info("===== 批量合并结果 =====")
        logger.info("成功合并: %s只股票", success_count)
        logger.info("合并失败: %s只股票", failed_count)
        if failed_symbols:
            logger.warning("失败的股票代码: %s", ", ".join(failed_symbols))

        return success_count

    def validate_merge_result(self, stats: dict | None = None) -> int:
        """验证合并结果，检查股票文件是否保持了单一文件策略"""
        logger.info("开始验证合并结果...")
        new_stats = self.analyze()
        new_multi_file_count = new_stats["multi_file_symbols_count"]
        logger.info("验证后多文件股票数: %s", new_multi_file_count)

        if stats:
            if new_multi_file_count < stats["multi_file_symbols_count"]:
                logger.info(
                    "合并成功，减少了 %s 只多文件股票",
                    stats["multi_file_symbols_count"] - new_multi_file_count,
                )
            elif new_multi_file_count == stats["multi_file_symbols_count"]:
                logger.info("没有新增多文件股票，合并结果保持稳定")
            else:
                logger.warning(
                    "发现了 %s 只新的多文件股票",
                    new_multi_file_count - stats["multi_file_symbols_count"],
                )

        if new_multi_file_count == 0:
            logger.info("所有股票均已合并为单一文件，验证通过！")
        else:
            logger.warning("仍有 %s 只股票存在多个文件，请检查合并过程。", new_multi_file_count)

        return new_multi_file_count

    def generate_report(self, stats: dict | None = None) -> str:
        """生成分析报告"""
        if stats is None:
            stats = self.analyze()

        report = [f"# 股票数据文件分析报告 ({datetime.now():%Y-%m-%d %H:%M:%S})"]
        report.append(f"**数据类型**: {self.data_type}")
        report.append(f"**数据目录**: `{self.data_path}`")
        report.append("")
        report.append("## 统计概览")
        report.append(f"- 总文件数: {stats['total_files']}")
        report.append(f"- 股票总数: {stats['total_symbols']}")
        report.append(f"- 单文件股票数: {stats['single_file_symbols_count']}")
        report.append(f"- 多文件股票数: {stats['multi_file_symbols_count']}")

        if stats["multi_file_details"]:
            avg_files = (
                sum(stats["multi_file_details"].values()) / stats["multi_file_symbols_count"]
            )
            max_files_item = max(stats["multi_file_details"].items(), key=lambda item: item[1])
            report.append(f"- 多文件股票的平均文件数: {avg_files:.2f}")
            report.append(f"- 文件数最多的股票: {max_files_item[0]} ({max_files_item[1]}个文件)")
            report.append("")
            report.append("## 多文件股票详情")
            report.append("| 股票代码 | 文件数量 |")
            report.append("|----------|----------|")
            for symbol, count in sorted(
                stats["multi_file_details"].items(),
                key=lambda item: item[1],
                reverse=True,
            ):
                report.append(f"| {symbol} | {count} |")

        report_file = (
            self.data_path.parent
            / f"stock_file_analysis_report_{self.data_type}_{datetime.now():%Y%m%d%H%M%S}.md"
        )
        with open(report_file, "w", encoding="utf-8") as f:
            f.write("\n".join(report))

        logger.info("分析报告已保存到: %s", report_file)
        return str(report_file)

    def suggest_index_file(self) -> None:
        """评估是否需要创建索引文件"""
        logger.info("===== 索引文件建议 =====")
        files = list(self.data_path.glob("*.csv"))
        total_files = len(files)

        if total_files == 0:
            logger.info("数据目录为空，无需索引。")
            return

        total_size = sum(file.stat().st_size for file in files)

        logger.info("当前文件总数: %s, 总大小: %.2f MB", total_files, total_size / 1024 / 1024)

        if total_files > 1000:
            logger.info("建议: 当前文件数量较多 (>1000)，创建索引文件可以显著提高数据加载速度。")
            logger.info("索引文件可以包含: 股票代码、数据范围、文件路径、文件大小等元数据。")
            logger.info("这样在加载数据时可以快速定位所需文件，避免遍历所有文件。")
        else:
            logger.info("当前文件数量较少，暂时不需要创建索引文件。")
            logger.info("建议在文件数量超过1000时考虑创建索引文件。")


def parse_args() -> argparse.Namespace:
    """解析命令行参数"""
    parser = argparse.ArgumentParser(description="股票数据文件分析与批量合并工具")
    parser.add_argument(
        "--type",
        type=str,
        default="daily",
        help="指定数据类型 (例如: daily, daily_hfq)",
    )
    parser.add_argument("--merge", action="store_true", help="执行实际合并操作")
    parser.add_argument("--report", action="store_true", help="生成分析报告")
    parser.add_argument("--index-check", action="store_true", help="评估是否需要创建索引文件")
    parser.add_argument("--validate", action="store_true", help="验证合并结果")
    return parser.parse_args()


def main() -> None:
    """主函数"""
    args = parse_args()
    analyzer = StockFileAnalyzer(data_type=args.type)

    # 始终先执行分析
    stats = analyzer.analyze()

    if args.report:
        analyzer.generate_report(stats)

    if args.merge:
        analyzer.batch_merge(stats)
        # 合并后自动验证
        analyzer.validate_merge_result()

    if args.index_check:
        analyzer.suggest_index_file()

    if args.validate and not args.merge:
        # 如果只指定了validate而没有指定merge，则单独执行验证
        analyzer.validate_merge_result(stats)

    # 如果没有指定任何操作，打印使用建议
    if not any([args.merge, args.report, args.index_check, args.validate]):
        logger.info("\n使用建议:")
        logger.info("1. 分析文件: python %s --type %s", sys.argv[0], args.type)
        logger.info("2. 生成报告: python %s --type %s --report", sys.argv[0], args.type)
        logger.info("3. 执行合并: python %s --type %s --merge", sys.argv[0], args.type)
        logger.info("4. 验证合并: python %s --type %s --validate", sys.argv[0], args.type)
        logger.info("5. 评估索引: python %s --type %s --index-check", sys.argv[0], args.type)


if __name__ == "__main__":
    main()
