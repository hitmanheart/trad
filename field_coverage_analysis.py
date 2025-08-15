"""
数据源字段覆盖率分析脚本

功能：
1. 分析 Tushare、AkShare、Baostock 三个数据源的字段覆盖率
2. 对比标准字段集合，计算每个数据源的覆盖度
3. 生成详细的字段覆盖报告

用法：
python field_coverage_analysis.py
"""

from datetime import datetime, timedelta
from typing import Dict, List

from data.data_interface import StandardDataFormat
from data.data_loader import DataLoader
from data.data_mapper import DataSourceMapper
from utils.log_config import get_logger

logger = get_logger("field_coverage_analysis")


class FieldCoverageAnalyzer:
    """字段覆盖率分析器"""

    def __init__(self):
        self.data_loader = DataLoader()
        self.data_mapper = DataSourceMapper()

        # 标准字段集合
        self.standard_fields = {
            "stock_daily": set(StandardDataFormat.get_stock_fields_mapping()),
            "index_daily": set(StandardDataFormat.get_index_fields_mapping()),
            "financial": set(StandardDataFormat.get_financial_fields_mapping())
        }

        # 测试配置
        self.test_symbols = ["600519.SH", "000001.SZ", "000858.SZ"]  # 股票测试池
        self.test_index = "000001.SH"  # 指数测试
        self.test_date_range = {
            "start": (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d"),
            "end": datetime.now().strftime("%Y-%m-%d")
        }

    def analyze_data_source_coverage(self, source: str) -> Dict:
        """分析指定数据源的字段覆盖率"""
        logger.info(f"开始分析 {source} 数据源字段覆盖率")

        result = {
            "source": source,
            "stock_daily": {"available": False, "fields": set(), "coverage": {}},
            "index_daily": {"available": False, "fields": set(), "coverage": {}},
            "minute_data": {"available": False, "fields": set(), "coverage": {}},
            "errors": []
        }

        # 测试股票日线数据
        try:
            logger.info(f"测试 {source} 股票日线数据字段...")
            test_symbol = self.test_symbols[0]
            df = self.data_loader.load_stock_data(
                symbol=test_symbol,
                start_date=self.test_date_range["start"],
                end_date=self.test_date_range["end"],
                source=source
            )

            if not df.empty:
                result["stock_daily"]["available"] = True
                # 获取实际字段（包括索引）
                actual_fields = set(df.columns)
                if df.index.name:
                    actual_fields.add(df.index.name)
                result["stock_daily"]["fields"] = actual_fields

                # 计算覆盖率
                standard_fields = self.standard_fields["stock_daily"]
                covered_fields = actual_fields.intersection(standard_fields)
                missing_fields = standard_fields - actual_fields
                extra_fields = actual_fields - standard_fields

                result["stock_daily"]["coverage"] = {
                    "covered_fields": covered_fields,
                    "missing_fields": missing_fields,
                    "extra_fields": extra_fields,
                    "coverage_rate": len(covered_fields) / len(standard_fields) if standard_fields else 0,
                    "total_standard": len(standard_fields),
                    "total_actual": len(actual_fields)
                }
                logger.info(f"{source} 股票日线覆盖率: {result['stock_daily']['coverage']['coverage_rate']:.1%}")
            else:
                logger.warning(f"{source} 股票日线数据为空")

        except Exception as e:
            error_msg = f"{source} 股票日线数据获取失败: {e}"
            logger.error(error_msg)
            result["errors"].append(error_msg)

        # 测试指数日线数据
        try:
            logger.info(f"测试 {source} 指数日线数据字段...")
            df = self.data_loader.load_index_data(
                index_code=self.test_index,
                start_date=self.test_date_range["start"],
                end_date=self.test_date_range["end"]
            )

            if not df.empty:
                result["index_daily"]["available"] = True
                actual_fields = set(df.columns)
                if df.index.name:
                    actual_fields.add(df.index.name)
                result["index_daily"]["fields"] = actual_fields

                # 计算覆盖率
                standard_fields = self.standard_fields["index_daily"]
                covered_fields = actual_fields.intersection(standard_fields)
                missing_fields = standard_fields - actual_fields
                extra_fields = actual_fields - standard_fields

                result["index_daily"]["coverage"] = {
                    "covered_fields": covered_fields,
                    "missing_fields": missing_fields,
                    "extra_fields": extra_fields,
                    "coverage_rate": len(covered_fields) / len(standard_fields) if standard_fields else 0,
                    "total_standard": len(standard_fields),
                    "total_actual": len(actual_fields)
                }
                logger.info(f"{source} 指数日线覆盖率: {result['index_daily']['coverage']['coverage_rate']:.1%}")
            else:
                logger.warning(f"{source} 指数日线数据为空")

        except Exception as e:
            error_msg = f"{source} 指数日线数据获取失败: {e}"
            logger.error(error_msg)
            result["errors"].append(error_msg)

        # 测试分钟数据（如果支持）
        try:
            logger.info(f"测试 {source} 分钟数据字段...")
            test_symbol = self.test_symbols[0]
            df = self.data_loader.load_stock_data(
                symbol=test_symbol,
                start_date=self.test_date_range["start"],
                end_date=self.test_date_range["end"],
                source=source,
                frequency="30min"
            )

            if not df.empty:
                result["minute_data"]["available"] = True
                actual_fields = set(df.columns)
                if df.index.name:
                    actual_fields.add(df.index.name)
                result["minute_data"]["fields"] = actual_fields

                # 分钟数据使用股票数据标准
                standard_fields = self.standard_fields["stock_daily"]
                covered_fields = actual_fields.intersection(standard_fields)
                missing_fields = standard_fields - actual_fields
                extra_fields = actual_fields - standard_fields

                result["minute_data"]["coverage"] = {
                    "covered_fields": covered_fields,
                    "missing_fields": missing_fields,
                    "extra_fields": extra_fields,
                    "coverage_rate": len(covered_fields) / len(standard_fields) if standard_fields else 0,
                    "total_standard": len(standard_fields),
                    "total_actual": len(actual_fields)
                }
                logger.info(f"{source} 分钟数据覆盖率: {result['minute_data']['coverage']['coverage_rate']:.1%}")
            else:
                logger.info(f"{source} 不支持或无分钟数据")

        except Exception as e:
            error_msg = f"{source} 分钟数据获取失败: {e}"
            logger.info(error_msg)  # 分钟数据失败不算错误

        return result

    def generate_coverage_report(self, analysis_results: List[Dict]) -> str:
        """生成字段覆盖率报告"""
        report_lines = []
        report_lines.append("=" * 80)
        report_lines.append("数据源字段覆盖率分析报告")
        report_lines.append(f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        report_lines.append("=" * 80)

        # 标准字段集合说明
        report_lines.append("\n【标准字段集合】")
        for data_type, fields in self.standard_fields.items():
            report_lines.append(f"{data_type}: {sorted(list(fields))}")

        # 各数据源分析结果
        for result in analysis_results:
            source = result["source"]
            report_lines.append(f"\n【{source.upper()} 数据源分析】")

            # 股票日线
            stock_info = result["stock_daily"]
            if stock_info["available"]:
                coverage = stock_info["coverage"]
                report_lines.append("股票日线数据:")
                report_lines.append(f"  覆盖率: {coverage['coverage_rate']:.1%} ({len(coverage['covered_fields'])}/{coverage['total_standard']})")
                report_lines.append(f"  已覆盖字段: {sorted(list(coverage['covered_fields']))}")
                report_lines.append(f"  缺失字段: {sorted(list(coverage['missing_fields']))}")
                report_lines.append(f"  额外字段: {sorted(list(coverage['extra_fields']))}")
            else:
                report_lines.append("股票日线数据: 不可用")

            # 指数日线
            index_info = result["index_daily"]
            if index_info["available"]:
                coverage = index_info["coverage"]
                report_lines.append("指数日线数据:")
                report_lines.append(f"  覆盖率: {coverage['coverage_rate']:.1%} ({len(coverage['covered_fields'])}/{coverage['total_standard']})")
                report_lines.append(f"  已覆盖字段: {sorted(list(coverage['covered_fields']))}")
                report_lines.append(f"  缺失字段: {sorted(list(coverage['missing_fields']))}")
                report_lines.append(f"  额外字段: {sorted(list(coverage['extra_fields']))}")
            else:
                report_lines.append("指数日线数据: 不可用")

            # 分钟数据
            minute_info = result["minute_data"]
            if minute_info["available"]:
                coverage = minute_info["coverage"]
                report_lines.append("分钟数据:")
                report_lines.append(f"  覆盖率: {coverage['coverage_rate']:.1%} ({len(coverage['covered_fields'])}/{coverage['total_standard']})")
                report_lines.append(f"  已覆盖字段: {sorted(list(coverage['covered_fields']))}")
                report_lines.append(f"  缺失字段: {sorted(list(coverage['missing_fields']))}")
                report_lines.append(f"  额外字段: {sorted(list(coverage['extra_fields']))}")
            else:
                report_lines.append("分钟数据: 不可用")

            # 错误信息
            if result["errors"]:
                report_lines.append("错误信息:")
                for error in result["errors"]:
                    report_lines.append(f"  - {error}")

        # 综合对比
        report_lines.append("\n【综合对比】")

        # 按数据类型对比
        data_types = ["stock_daily", "index_daily", "minute_data"]
        for data_type in data_types:
            report_lines.append(f"\n{data_type.replace('_', ' ').title()}:")

            available_sources = []
            for result in analysis_results:
                if result[data_type]["available"]:
                    coverage_rate = result[data_type]["coverage"]["coverage_rate"]
                    available_sources.append((result["source"], coverage_rate))

            if available_sources:
                # 按覆盖率排序
                available_sources.sort(key=lambda x: x[1], reverse=True)
                for i, (source, rate) in enumerate(available_sources):
                    rank = "🥇" if i == 0 else "🥈" if i == 1 else "🥉" if i == 2 else "  "
                    report_lines.append(f"  {rank} {source}: {rate:.1%}")
            else:
                report_lines.append("  无可用数据源")

        # 建议
        report_lines.append("\n【建议】")

        # 找出每种数据类型的最佳数据源
        recommendations = {}
        for data_type in data_types:
            best_source = None
            best_rate = 0

            for result in analysis_results:
                if result[data_type]["available"]:
                    rate = result[data_type]["coverage"]["coverage_rate"]
                    if rate > best_rate:
                        best_rate = rate
                        best_source = result["source"]

            if best_source:
                recommendations[data_type] = (best_source, best_rate)

        for data_type, (source, rate) in recommendations.items():
            report_lines.append(f"• {data_type.replace('_', ' ').title()}: 推荐使用 {source} (覆盖率 {rate:.1%})")

        # 数据质量建议
        report_lines.append("\n【数据质量建议】")
        for result in analysis_results:
            source = result["source"]

            # 检查各数据类型的质量问题
            issues = []
            for data_type in data_types:
                if result[data_type]["available"]:
                    coverage = result[data_type]["coverage"]
                    if coverage["coverage_rate"] < 0.8:
                        issues.append(f"{data_type} 覆盖率低于80%")
                    if len(coverage["missing_fields"]) > 2:
                        issues.append(f"{data_type} 缺失关键字段过多")

            if issues:
                report_lines.append(f"• {source}: {', '.join(issues)}")
            else:
                report_lines.append(f"• {source}: 数据质量良好")

        return "\n".join(report_lines)

    def run_analysis(self):
        """运行完整的字段覆盖率分析"""
        logger.info("开始字段覆盖率分析")

        sources = ["tushare", "akshare", "baostock"]
        results = []

        for source in sources:
            try:
                result = self.analyze_data_source_coverage(source)
                results.append(result)
            except Exception as e:
                logger.error(f"分析 {source} 失败: {e}")
                results.append({
                    "source": source,
                    "stock_daily": {"available": False, "fields": set(), "coverage": {}},
                    "index_daily": {"available": False, "fields": set(), "coverage": {}},
                    "minute_data": {"available": False, "fields": set(), "coverage": {}},
                    "errors": [f"分析失败: {e}"]
                })

        # 生成报告
        report = self.generate_coverage_report(results)

        # 保存报告
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_file = f"field_coverage_report_{timestamp}.txt"

        with open(report_file, "w", encoding="utf-8") as f:
            f.write(report)

        logger.info(f"字段覆盖率分析完成，报告已保存至: {report_file}")

        # 输出到控制台
        print(report)

        return results, report


if __name__ == "__main__":
    analyzer = FieldCoverageAnalyzer()
    analyzer.run_analysis()
