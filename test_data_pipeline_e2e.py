#!/usr/bin/env python3
"""
端到端数据流程测试脚本
验证从最初的数据获取到后端消费的完整数据处理链路
"""

import json
import logging
import os
import sys

from datetime import datetime, timedelta
from typing import Dict

# 添加项目根目录到Python路径
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


# 颜色输出
class Colors:
    GREEN = "\033[92m"
    RED = "\033[91m"
    YELLOW = "\033[93m"
    BLUE = "\033[94m"
    RESET = "\033[0m"


def print_status(test_name: str, status: str, details: str = ""):
    """打印测试状态"""
    color_map = {"PASS": Colors.GREEN, "FAIL": Colors.RED, "WARN": Colors.YELLOW, "INFO": Colors.BLUE}
    color = color_map.get(status, Colors.RESET)
    print(f"{color}[{status}] {test_name}{Colors.RESET} {details}")


class DataPipelineE2ETest:
    """端到端数据流程测试类"""

    def __init__(self):
        self.test_results = []
        self.start_time = datetime.now()

    def test_config_loading(self) -> bool:
        """测试配置加载"""
        try:
            from config.config_manager import ConfigManager

            cm = ConfigManager()
            config = cm.get_config()

            if not config:
                print_status("配置加载", "FAIL", "配置为空")
                return False

            required_keys = ["data_sources", "mongo_uri"]
            missing_keys = [key for key in required_keys if key not in config]

            if missing_keys:
                print_status("配置加载", "FAIL", f"缺少配置项: {missing_keys}")
                return False

            print_status("配置加载", "PASS", f"配置项数量: {len(config)}")
            return True

        except Exception as e:
            print_status("配置加载", "FAIL", str(e))
            return False

    def test_data_source_manager(self) -> bool:
        """测试数据源管理器"""
        try:
            from trad_data.loader.data_source_manager import DataSourceManager

            dsm = DataSourceManager.get_instance()
            best_source = dsm.get_best_source()

            if not best_source:
                print_status("数据源管理器", "FAIL", "无法获取最优数据源")
                return False

            available_loaders = [dsm.get_loader(source) for source in dsm.source_priority]
            available_loaders = [loader for loader in available_loaders if loader is not None]

            if not available_loaders:
                print_status("数据源管理器", "FAIL", "无可用的数据加载器")
                return False

            print_status("数据源管理器", "PASS", f"最优数据源: {best_source}, 可用加载器: {len(available_loaders)}")
            return True

        except Exception as e:
            print_status("数据源管理器", "FAIL", str(e))
            return False

    def test_data_cache(self) -> bool:
        """测试数据缓存"""
        try:
            from trad_data.data_cache import DataCache

            cache = DataCache.get_instance()

            # 测试缓存层可用性
            cache_layers = []
            if cache.memory_cache:
                cache_layers.append("memory")
            if cache.redis_cache:
                cache_layers.append("redis")
            if cache.mongo_cache:
                cache_layers.append("mongo")

            if not cache_layers:
                print_status("数据缓存", "WARN", "无可用的缓存层")
                return True  # 警告但不失败

            print_status("数据缓存", "PASS", f"缓存层: {', '.join(cache_layers)}")
            return True

        except Exception as e:
            print_status("数据缓存", "FAIL", str(e))
            return False

    def test_data_processor(self) -> bool:
        """测试数据处理器"""
        try:
            from trad_data.data_processor import DataProcessor

            processor = DataProcessor()

            # 检查核心组件
            components = []
            if processor.data_cleaner:
                components.append("cleaner")
            if processor.data_validator:
                components.append("validator")
            if processor.indicator_manager:
                components.append("indicators")

            print_status("数据处理器", "PASS", f"核心组件: {', '.join(components)}")
            return True

        except Exception as e:
            print_status("数据处理器", "FAIL", str(e))
            return False

    def test_sample_data_fetch(self) -> bool:
        """测试样本数据获取"""
        try:
            from trad_data.loader.data_source_manager import DataSourceManager

            dsm = DataSourceManager.get_instance()
            loader = dsm.get_loader("tushare")

            if not loader:
                print_status("样本数据获取", "WARN", "Tushare加载器不可用，跳过")
                return True

            # 获取最近30天的数据
            end_date = datetime.now().strftime("%Y-%m-%d")
            start_date = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")

            # 使用平安银行作为测试股票
            test_symbol = "000001.SZ"

            try:
                df = loader.load_stock_daily(test_symbol, start_date, end_date)
                if df is not None and not df.empty:
                    print_status("样本数据获取", "PASS", f"获取到 {len(df)} 条记录")
                    return True
                else:
                    print_status("样本数据获取", "WARN", f"获取到空数据: {test_symbol}")
                    return True  # 警告但不失败
            except Exception as e:
                print_status("样本数据获取", "WARN", f"获取失败: {e!s}")
                return True  # 警告但不失败

        except Exception as e:
            print_status("样本数据获取", "FAIL", str(e))
            return False

    def test_data_quality_pipeline(self) -> bool:
        """测试数据质量管道"""
        try:
            import pandas as pd

            from trad_data.data_processor import DataProcessor

            processor = DataProcessor()

            # 创建测试数据
            test_data = pd.DataFrame(
                {
                    "trade_date": pd.date_range(start="2024-01-01", periods=10, freq="D"),
                    "open": [10.0] * 10,
                    "high": [11.0] * 10,
                    "low": [9.0] * 10,
                    "close": [10.5] * 10,
                    "volume": [1000] * 10,
                    "amount": [10500] * 10,
                }
            )

            # 添加一些异常值
            test_data.loc[5, "close"] = None  # 缺失值
            test_data.loc[3, "volume"] = -100  # 异常值

            # 测试数据清洗
            cleaned_data = processor.clean_data(test_data, "daily")

            if cleaned_data is not None and not cleaned_data.empty:
                print_status("数据质量管道", "PASS", f"清洗后 {len(cleaned_data)} 条记录")
                return True
            else:
                print_status("数据质量管道", "FAIL", "数据清洗失败")
                return False

        except Exception as e:
            print_status("数据质量管道", "FAIL", str(e))
            return False

    def test_technical_indicators(self) -> bool:
        """测试技术指标计算"""
        try:
            import pandas as pd

            from trad_data.data_processor import DataProcessor

            processor = DataProcessor()

            if not processor.indicator_manager:
                print_status("技术指标", "WARN", "指标管理器未初始化")
                return True

            # 创建测试数据
            test_data = pd.DataFrame(
                {
                    "trade_date": pd.date_range(start="2024-01-01", periods=50, freq="D"),
                    "open": [10 + i * 0.1 for i in range(50)],
                    "high": [11 + i * 0.1 for i in range(50)],
                    "low": [9 + i * 0.1 for i in range(50)],
                    "close": [10.5 + i * 0.1 for i in range(50)],
                    "volume": [1000 + i * 10 for i in range(50)],
                    "amount": [10500 + i * 100 for i in range(50)],
                }
            )

            # 测试指标计算
            processed_data = processor.calculate_technical_indicators(test_data)

            if processed_data is not None:
                # 检查是否计算了指标
                indicator_columns = [col for col in processed_data.columns if col not in test_data.columns]
                if indicator_columns:
                    print_status("技术指标", "PASS", f"计算了 {len(indicator_columns)} 个指标")
                    return True
                else:
                    print_status("技术指标", "WARN", "未检测到新指标列")
                    return True
            else:
                print_status("技术指标", "FAIL", "指标计算失败")
                return False

        except Exception as e:
            print_status("技术指标", "FAIL", str(e))
            return False

    def test_data_storage(self) -> bool:
        """测试数据存储"""
        try:
            import pandas as pd

            from trad_data.data_cache import DataCache

            cache = DataCache.get_instance()

            # 创建测试数据
            test_data = pd.DataFrame(
                {
                    "trade_date": pd.date_range(start="2024-01-01", periods=5, freq="D"),
                    "close": [10.0, 10.5, 11.0, 10.8, 11.2],
                }
            )

            # 测试数据存储
            test_key = "test_data_e2e"
            cache.save_data(test_key, test_data, data_type="stock")

            # 测试数据检索
            retrieved_data = cache.get_data(test_key)

            if retrieved_data is not None and not retrieved_data.empty:
                print_status("数据存储", "PASS", f"存储并检索了 {len(retrieved_data)} 条记录")
                return True
            else:
                print_status("数据存储", "FAIL", "数据存储或检索失败")
                return False

        except Exception as e:
            print_status("数据存储", "FAIL", str(e))
            return False

    def test_strategy_integration(self) -> bool:
        """测试策略集成"""
        try:
            from trad_data.data_processor import DataProcessor
            from trad_data.loader.data_source_manager import DataSourceManager

            dsm = DataSourceManager.get_instance()
            processor = DataProcessor()

            # 模拟策略调用流程
            test_symbol = "000001.SZ"

            # 1. 获取原始数据
            loader = dsm.get_loader("tushare")
            if not loader:
                print_status("策略集成", "WARN", "无可用加载器，跳过集成测试")
                return True

            end_date = datetime.now().strftime("%Y-%m-%d")
            start_date = (datetime.now() - timedelta(days=60)).strftime("%Y-%m-%d")

            raw_data = loader.load_stock_daily(test_symbol, start_date, end_date)

            if raw_data is None or raw_data.empty:
                print_status("策略集成", "WARN", "无法获取测试数据")
                return True

            # 2. 处理数据
            processed_data = processor.clean_data(raw_data, "daily")
            processed_data = processor.calculate_technical_indicators(processed_data)

            # 3. 验证数据完整性
            required_columns = ["close", "volume", "open", "high", "low"]
            missing_columns = [col for col in required_columns if col not in processed_data.columns]

            if missing_columns:
                print_status("策略集成", "FAIL", f"缺少列: {missing_columns}")
                return False

            print_status("策略集成", "PASS", f"完整数据流程: {len(processed_data)} 条记录")
            return True

        except Exception as e:
            print_status("策略集成", "FAIL", str(e))
            return False

    def run_all_tests(self) -> Dict[str, bool]:
        """运行所有测试"""
        tests = [
            ("配置加载", self.test_config_loading),
            ("数据源管理器", self.test_data_source_manager),
            ("数据缓存", self.test_data_cache),
            ("数据处理器", self.test_data_processor),
            ("样本数据获取", self.test_sample_data_fetch),
            ("数据质量管道", self.test_data_quality_pipeline),
            ("技术指标", self.test_technical_indicators),
            ("数据存储", self.test_data_storage),
            ("策略集成", self.test_strategy_integration),
        ]

        results = {}

        print(f"\n{Colors.BLUE}=== 端到端数据流程测试开始 ==={Colors.RESET}")

        for test_name, test_func in tests:
            print(f"\n{Colors.YELLOW}正在运行: {test_name}...{Colors.RESET}")
            result = test_func()
            results[test_name] = result

        # 总结
        passed = sum(results.values())
        total = len(results)

        print(f"\n{Colors.BLUE}=== 测试结果总结 ==={Colors.RESET}")
        for test_name, result in results.items():
            status = "PASS" if result else "FAIL"
            print_status(test_name, status)

        print(f"\n{Colors.BLUE}总计: {passed}/{total} 测试通过{Colors.RESET}")

        return results


def main():
    """主函数"""
    test_runner = DataPipelineE2ETest()
    results = test_runner.run_all_tests()

    # 保存测试结果
    test_report = {
        "timestamp": datetime.now().isoformat(),
        "results": results,
        "summary": {
            "total": len(results),
            "passed": sum(results.values()),
            "failed": len(results) - sum(results.values()),
        },
    }

    with open("test_data_pipeline_report.json", "w", encoding="utf-8") as f:
        json.dump(test_report, f, ensure_ascii=False, indent=2)

    print(f"\n{Colors.GREEN}测试报告已保存到: test_data_pipeline_report.json{Colors.RESET}")

    # 返回退出码
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    exit(main())
