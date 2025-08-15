"""
数据源综合测试脚本

功能：
1. 测试 Tushare、AkShare、Baostock 三个数据源的数据获取能力
2. 评估数据源的稳定性、获取速度和字段覆盖率
3. 明确区分不同频率的数据（日线、30分钟线）
4. 生成详细的测试报告和建议

用法：
python comprehensive_data_source_test.py
"""

import time
import traceback

from datetime import datetime, timedelta
from typing import Dict, Optional

# 确保正确导入
from data.data_loader import DataLoader
from utils.log_config import get_logger

logger = get_logger("comprehensive_data_source_test")


class DataSourceTester:
    """数据源综合测试器"""

    def __init__(self, config: Optional[Dict] = None):
        """
        初始化测试器
        :param config: 配置字典，包含API密钥等
        """
        self.config = config or {}
        self.data_loader = DataLoader(config)

        # 测试配置
        self.test_stocks = ["000001.SZ", "600000.SH", "000858.SZ"]  # 股票测试池
        self.test_indices = ["000001.SH", "399001.SZ"]  # 指数测试池
        self.test_date_range = {
            "start": (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d"),
            "end": (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        }

        # 标准字段定义
        self.standard_fields = {
            "stock_daily": {"date", "open", "high", "low", "close", "volume", "amount", "symbol", "pct_chg", "turnover_rate"},
            "index_daily": {"date", "open", "high", "low", "close", "volume", "amount", "symbol"},
            "minute_data": {"date", "open", "high", "low", "close", "volume", "amount", "symbol"}
        }

        # 数据源配置
        self.sources = ["tushare", "akshare", "baostock"]
        self.frequencies = {
            "daily": "日线数据",
            "30min": "30分钟线数据"
        }

    def test_data_source_stability(self, source: str, data_type: str, frequency: str = "daily") -> Dict:
        """
        测试数据源稳定性
        :param source: 数据源名称
        :param data_type: 数据类型 ('stock' 或 'index')
        :param frequency: 数据频率
        :return: 稳定性测试结果
        """
        logger.info(f"测试 {source} {data_type} {frequency} 数据稳定性...")

        test_symbols = self.test_stocks if data_type == "stock" else self.test_indices
        success_count = 0
        total_count = len(test_symbols)
        errors = []

        for symbol in test_symbols:
            try:
                if data_type == "stock":
                    df = self.data_loader.load_stock_data(
                        symbol=symbol,
                        start_date=self.test_date_range["start"],
                        end_date=self.test_date_range["end"],
                        source=source,
                        frequency=frequency
                    )
                else:  # index
                    if source == "baostock":
                        # Baostock 不支持指数数据
                        continue
                    df = self.data_loader.load_index_data(
                        index_code=symbol,
                        start_date=self.test_date_range["start"],
                        end_date=self.test_date_range["end"],
                        frequency=frequency,
                        source=source
                    )

                if not df.empty:
                    success_count += 1
                    logger.debug(f"{source} {symbol} {frequency} - 成功: {len(df)} 条记录")
                else:
                    errors.append(f"{symbol}: 返回空数据")

            except Exception as e:
                error_msg = f"{symbol}: {e!s}"
                errors.append(error_msg)
                logger.warning(f"{source} {symbol} {frequency} - 失败: {error_msg}")

        # 计算稳定性评分
        stability_rate = success_count / total_count if total_count > 0 else 0

        return {
            "source": source,
            "data_type": data_type,
            "frequency": frequency,
            "success_count": success_count,
            "total_count": total_count,
            "stability_rate": stability_rate,
            "errors": errors
        }

    def test_data_source_speed(self, source: str, data_type: str, frequency: str = "daily") -> Dict:
        """
        测试数据源获取速度
        :param source: 数据源名称
        :param data_type: 数据类型
        :param frequency: 数据频率
        :return: 速度测试结果
        """
        logger.info(f"测试 {source} {data_type} {frequency} 数据获取速度...")

        test_symbol = self.test_stocks[0] if data_type == "stock" else self.test_indices[0]
        response_times = []

        # 进行3次测试取平均值
        for i in range(3):
            try:
                start_time = time.time()

                if data_type == "stock":
                    df = self.data_loader.load_stock_data(
                        symbol=test_symbol,
                        start_date=self.test_date_range["start"],
                        end_date=self.test_date_range["end"],
                        source=source,
                        frequency=frequency
                    )
                else:  # index
                    if source == "baostock":
                        # Baostock 不支持指数数据，返回默认值
                        return {
                            "source": source,
                            "data_type": data_type,
                            "frequency": frequency,
                            "avg_response_time": float('inf'),
                            "response_times": [],
                            "records_per_second": 0,
                            "error": "不支持指数数据"
                        }
                    df = self.data_loader.load_index_data(
                        index_code=test_symbol,
                        start_date=self.test_date_range["start"],
                        end_date=self.test_date_range["end"],
                        frequency=frequency,
                        source=source
                    )

                end_time = time.time()
                response_time = end_time - start_time
                response_times.append(response_time)

                if not df.empty:
                    logger.debug(f"{source} {test_symbol} {frequency} - 第{i+1}次: {response_time:.2f}秒, {len(df)}条记录")
                else:
                    logger.warning(f"{source} {test_symbol} {frequency} - 第{i+1}次: {response_time:.2f}秒, 但数据为空")

                # 避免过于频繁的请求
                time.sleep(1)

            except Exception as e:
                logger.error(f"{source} {test_symbol} {frequency} 速度测试失败: {e}")
                return {
                    "source": source,
                    "data_type": data_type,
                    "frequency": frequency,
                    "avg_response_time": float('inf'),
                    "response_times": [],
                    "records_per_second": 0,
                    "error": str(e)
                }

        # 计算平均响应时间
        avg_response_time = sum(response_times) / len(response_times) if response_times else float('inf')

        # 估算记录获取速度（每秒记录数）
        try:
            if data_type == "stock":
                df = self.data_loader.load_stock_data(
                    symbol=test_symbol,
                    start_date=self.test_date_range["start"],
                    end_date=self.test_date_range["end"],
                    source=source,
                    frequency=frequency
                )
            else:
                df = self.data_loader.load_index_data(
                    index_code=test_symbol,
                    start_date=self.test_date_range["start"],
                    end_date=self.test_date_range["end"],
                    frequency=frequency,
                    source=source
                )

            records_per_second = len(df) / avg_response_time if avg_response_time > 0 and not df.empty else 0
        except:
            records_per_second = 0

        return {
            "source": source,
            "data_type": data_type,
            "frequency": frequency,
            "avg_response_time": avg_response_time,
            "response_times": response_times,
            "records_per_second": records_per_second
        }

    def test_field_coverage(self, source: str, data_type: str, frequency: str = "daily") -> Dict:
        """
        测试字段覆盖率
        :param source: 数据源名称
        :param data_type: 数据类型
        :param frequency: 数据频率
        :return: 字段覆盖率测试结果
        """
        logger.info(f"测试 {source} {data_type} {frequency} 字段覆盖率...")

        test_symbol = self.test_stocks[0] if data_type == "stock" else self.test_indices[0]

        try:
            if data_type == "stock":
                df = self.data_loader.load_stock_data(
                    symbol=test_symbol,
                    start_date=self.test_date_range["start"],
                    end_date=self.test_date_range["end"],
                    source=source,
                    frequency=frequency
                )
            else:  # index
                if source == "baostock":
                    return {
                        "source": source,
                        "data_type": data_type,
                        "frequency": frequency,
                        "coverage_rate": 0,
                        "covered_fields": set(),
                        "missing_fields": self.standard_fields[f"{data_type}_daily"],
                        "extra_fields": set(),
                        "total_records": 0,
                        "error": "不支持指数数据"
                    }
                df = self.data_loader.load_index_data(
                    index_code=test_symbol,
                    start_date=self.test_date_range["start"],
                    end_date=self.test_date_range["end"],
                    frequency=frequency,
                    source=source
                )

            if df.empty:
                return {
                    "source": source,
                    "data_type": data_type,
                    "frequency": frequency,
                    "coverage_rate": 0,
                    "covered_fields": set(),
                    "missing_fields": self.standard_fields[f"{data_type}_daily"],
                    "extra_fields": set(),
                    "total_records": 0,
                    "error": "数据为空"
                }

            # 获取实际字段（包括索引）
            actual_fields = set(df.columns)
            if df.index.name:
                actual_fields.add(df.index.name)

            # 选择标准字段集合
            if frequency == "daily":
                standard_fields = self.standard_fields[f"{data_type}_daily"]
            else:
                standard_fields = self.standard_fields["minute_data"]

            # 计算覆盖率
            covered_fields = actual_fields.intersection(standard_fields)
            missing_fields = standard_fields - actual_fields
            extra_fields = actual_fields - standard_fields
            coverage_rate = len(covered_fields) / len(standard_fields) if standard_fields else 0

            return {
                "source": source,
                "data_type": data_type,
                "frequency": frequency,
                "coverage_rate": coverage_rate,
                "covered_fields": covered_fields,
                "missing_fields": missing_fields,
                "extra_fields": extra_fields,
                "total_records": len(df)
            }

        except Exception as e:
            logger.error(f"{source} {data_type} {frequency} 字段覆盖率测试失败: {e}")
            return {
                "source": source,
                "data_type": data_type,
                "frequency": frequency,
                "coverage_rate": 0,
                "covered_fields": set(),
                "missing_fields": self.standard_fields[f"{data_type}_daily"],
                "extra_fields": set(),
                "total_records": 0,
                "error": str(e)
            }

    def run_comprehensive_test(self) -> Dict:
        """运行综合测试"""
        logger.info("开始数据源综合测试...")

        results = {
            "test_time": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            "test_config": {
                "sources": self.sources,
                "test_stocks": self.test_stocks,
                "test_indices": self.test_indices,
                "date_range": self.test_date_range,
                "frequencies": list(self.frequencies.keys())
            },
            "stability_tests": [],
            "speed_tests": [],
            "coverage_tests": []
        }

        # 测试组合：数据源 × 数据类型 × 频率
        test_combinations = [
            # 股票日线数据
            ("stock", "daily"),
            # 股票30分钟数据
            ("stock", "30min"),
            # 指数日线数据
            ("index", "daily"),
            # 指数30分钟数据
            ("index", "30min")
        ]

        for source in self.sources:
            logger.info(f"测试数据源: {source}")

            for data_type, frequency in test_combinations:
                try:
                    # 跳过 Baostock 的指数数据测试
                    if source == "baostock" and data_type == "index":
                        logger.info(f"跳过 {source} 指数数据测试（不支持）")
                        continue

                    logger.info(f"  测试 {data_type} {frequency}")

                    # 稳定性测试
                    stability_result = self.test_data_source_stability(source, data_type, frequency)
                    results["stability_tests"].append(stability_result)

                    # 速度测试
                    speed_result = self.test_data_source_speed(source, data_type, frequency)
                    results["speed_tests"].append(speed_result)

                    # 字段覆盖率测试
                    coverage_result = self.test_field_coverage(source, data_type, frequency)
                    results["coverage_tests"].append(coverage_result)

                    # 测试间隔，避免API限制
                    time.sleep(2)

                except Exception as e:
                    logger.error(f"测试 {source} {data_type} {frequency} 时出错: {e}")
                    traceback.print_exc()

        logger.info("数据源综合测试完成")
        return results

    def generate_report(self, results: Dict) -> str:
        """生成测试报告"""
        report_lines = []
        report_lines.append("=" * 100)
        report_lines.append("数据源综合测试报告")
        report_lines.append(f"测试时间: {results['test_time']}")
        report_lines.append("=" * 100)

        # 测试配置
        report_lines.append("\n【测试配置】")
        config = results["test_config"]
        report_lines.append(f"数据源: {', '.join(config['sources'])}")
        report_lines.append(f"测试股票: {', '.join(config['test_stocks'])}")
        report_lines.append(f"测试指数: {', '.join(config['test_indices'])}")
        report_lines.append(f"测试日期范围: {config['date_range']['start']} 至 {config['date_range']['end']}")
        report_lines.append(f"测试频率: {', '.join([f'{freq}({self.frequencies[freq]})' for freq in config['frequencies']])}")

        # 稳定性测试结果
        report_lines.append("\n【稳定性测试结果】")
        report_lines.append("说明：测试各数据源能否稳定获取数据")
        report_lines.append("-" * 80)

        for test in results["stability_tests"]:
            source = test["source"]
            data_type = test["data_type"]
            frequency = test["frequency"]
            rate = test["stability_rate"]

            status = "✅ 优秀" if rate >= 0.9 else "⚠️ 良好" if rate >= 0.7 else "❌ 较差"
            report_lines.append(f"{source:10} | {data_type:5} | {frequency:6} | {rate:6.1%} ({test['success_count']}/{test['total_count']}) | {status}")

            if test["errors"]:
                for error in test["errors"][:3]:  # 只显示前3个错误
                    report_lines.append(f"           错误: {error}")

        # 速度测试结果
        report_lines.append("\n【速度测试结果】")
        report_lines.append("说明：测试数据获取速度（平均响应时间和每秒记录数）")
        report_lines.append("-" * 80)

        for test in results["speed_tests"]:
            source = test["source"]
            data_type = test["data_type"]
            frequency = test["frequency"]

            if "error" in test:
                report_lines.append(f"{source:10} | {data_type:5} | {frequency:6} | 错误: {test['error']}")
            else:
                avg_time = test["avg_response_time"]
                rps = test["records_per_second"]

                speed_status = "🚀 快速" if avg_time <= 2 else "⏱️ 中等" if avg_time <= 5 else "🐌 较慢"
                report_lines.append(f"{source:10} | {data_type:5} | {frequency:6} | {avg_time:6.2f}秒 | {rps:8.0f}条/秒 | {speed_status}")

        # 字段覆盖率测试结果
        report_lines.append("\n【字段覆盖率测试结果】")
        report_lines.append("说明：测试数据字段的完整性")
        report_lines.append("-" * 80)

        for test in results["coverage_tests"]:
            source = test["source"]
            data_type = test["data_type"]
            frequency = test["frequency"]

            if "error" in test:
                report_lines.append(f"{source:10} | {data_type:5} | {frequency:6} | 错误: {test['error']}")
            else:
                rate = test["coverage_rate"]
                covered_count = len(test["covered_fields"])
                missing_count = len(test["missing_fields"])

                coverage_status = "🎯 完整" if rate >= 0.9 else "📊 良好" if rate >= 0.7 else "📉 不足"
                report_lines.append(f"{source:10} | {data_type:5} | {frequency:6} | {rate:6.1%} | 覆盖{covered_count}字段 | 缺失{missing_count}字段 | {coverage_status}")

                if test["missing_fields"]:
                    missing_list = sorted(list(test["missing_fields"]))[:5]  # 只显示前5个缺失字段
                    report_lines.append(f"           缺失字段: {', '.join(missing_list)}")

        # 综合建议
        report_lines.append("\n【综合建议】")

        # 按数据类型和频率给出建议
        data_combinations = [
            ("stock", "daily", "股票日线"),
            ("stock", "30min", "股票30分钟线"),
            ("index", "daily", "指数日线"),
            ("index", "30min", "指数30分钟线")
        ]

        for data_type, frequency, desc in data_combinations:
            # 找到该组合的最佳数据源
            relevant_tests = [
                t for t in results["stability_tests"]
                if t["data_type"] == data_type and t["frequency"] == frequency
            ]

            if relevant_tests:
                # 按稳定性排序
                relevant_tests.sort(key=lambda x: x["stability_rate"], reverse=True)
                best_source = relevant_tests[0]

                if best_source["stability_rate"] >= 0.7:
                    report_lines.append(f"• {desc}: 推荐使用 {best_source['source']} (稳定性: {best_source['stability_rate']:.1%})")
                else:
                    report_lines.append(f"• {desc}: 所有数据源稳定性较差，建议检查网络或API配置")
            else:
                report_lines.append(f"• {desc}: 无可用数据源")

        # 特别说明
        report_lines.append("\n【特别说明】")
        report_lines.append("• 30分钟线数据：指的是30分钟K线数据，非1分钟线")
        report_lines.append("• Baostock不支持指数数据，仅提供股票数据")
        report_lines.append("• 数据获取速度受网络环境和API限制影响")
        report_lines.append("• 建议在实际使用中根据具体需求选择合适的数据源")

        return "\n".join(report_lines)

    def save_report(self, report: str, filename: str = None) -> str:
        """保存报告到文件"""
        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"comprehensive_data_source_test_report_{timestamp}.txt"

        with open(filename, "w", encoding="utf-8") as f:
            f.write(report)

        logger.info(f"测试报告已保存至: {filename}")
        return filename


def main():
    """主函数"""
    try:
        # 创建测试器（这里可以传入配置，如API密钥）
        tester = DataSourceTester()

        # 运行综合测试
        results = tester.run_comprehensive_test()

        # 生成报告
        report = tester.generate_report(results)

        # 保存报告
        filename = tester.save_report(report)

        # 输出到控制台
        print(report)

        logger.info(f"数据源综合测试完成，详细报告已保存至: {filename}")

    except Exception as e:
        logger.error(f"测试过程中发生错误: {e}")
        traceback.print_exc()


if __name__ == "__main__":
    main()
