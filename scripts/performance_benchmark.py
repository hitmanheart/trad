#!/usr/bin/env python3
"""
性能基准测试脚本
用于评估重构后系统的性能指标
"""

import statistics
import time
from datetime import datetime
from typing import Any

from core.app_config import get_service
from core.bootstrap import shutdown_application, start_application
from core.interfaces.i_cache_manager import ICacheManager
from core.interfaces.i_data_manager import IDataManager
from core.interfaces.i_indicator_calculator import IIndicatorCalculator

# IndicatorConfig is just a dict, no need to import


class PerformanceBenchmark:
    """性能基准测试类"""

    def __init__(self):
        self.results = {}

    def run_all_benchmarks(self) -> dict[str, Any]:
        """运行所有性能基准测试"""
        print("开始性能基准测试...")

        # 启动应用程序
        start_application()

        try:
            # 测试应用启动性能
            self.results["startup"] = self._benchmark_startup()

            # 测试服务解析性能
            self.results["service_resolution"] = self._benchmark_service_resolution()

            # 测试数据管理器性能
            data_manager = get_service(IDataManager)
            self.results["data_manager"] = self._benchmark_data_manager(data_manager)

            # 测试缓存管理器性能
            cache_manager = get_service(ICacheManager)
            self.results["cache_manager"] = self._benchmark_cache_manager(cache_manager)

            # 测试指标计算器性能
            calculator = get_service(IIndicatorCalculator)
            self.results["indicator_calculator"] = self._benchmark_indicator_calculator(calculator)

        finally:
            # 关闭应用程序
            shutdown_application()

        return self.results

    def _benchmark_startup(self) -> dict[str, float]:
        """测试应用启动性能"""
        print("测试应用启动性能...")

        startup_times = []

        for i in range(3):  # 测试3次启动
            shutdown_application()

            start_time = time.time()
            start_application()
            end_time = time.time()

            startup_time = end_time - start_time
            startup_times.append(startup_time)
            print(f"  启动测试 {i + 1}: {startup_time:.3f}秒")

        return {
            "avg_startup_time": statistics.mean(startup_times),
            "min_startup_time": min(startup_times),
            "max_startup_time": max(startup_times),
        }

    def _benchmark_service_resolution(self) -> dict[str, float]:
        """测试服务解析性能"""
        print("测试服务解析性能...")

        resolution_times = []

        # 测试100次服务解析
        for _ in range(100):
            start_time = time.time()
            _ = get_service(IDataManager)
            _ = get_service(ICacheManager)
            _ = get_service(IIndicatorCalculator)
            end_time = time.time()

            resolution_times.append(end_time - start_time)

        avg_time = statistics.mean(resolution_times)
        print(f"  平均服务解析时间: {avg_time * 1000:.3f}毫秒")

        return {
            "avg_resolution_time": avg_time,
            "resolution_per_second": 1.0 / avg_time if avg_time > 0 else 0,
        }

    def _benchmark_data_manager(self, data_manager: IDataManager) -> dict[str, Any]:
        """测试数据管理器性能"""
        print("测试数据管理器性能...")

        try:
            # 测试健康检查性能
            health_times = []
            for _ in range(10):
                start_time = time.time()
                _ = data_manager.health_check()
                end_time = time.time()
                health_times.append(end_time - start_time)

            return {
                "avg_health_check_time": statistics.mean(health_times),
                "health_check_available": True,
            }
        except Exception as e:
            print(f"  数据管理器测试失败: {e}")
            return {"avg_health_check_time": 0, "health_check_available": False, "error": str(e)}

    def _benchmark_cache_manager(self, cache_manager: ICacheManager) -> dict[str, Any]:
        """测试缓存管理器性能"""
        print("测试缓存管理器性能...")

        try:
            # 测试缓存设置性能
            set_times = []
            for i in range(100):
                key = f"benchmark_key_{i}"
                value = f"benchmark_value_{i}"

                start_time = time.time()
                cache_manager.set(key, value)
                end_time = time.time()

                set_times.append(end_time - start_time)

            # 测试缓存获取性能
            get_times = []
            for i in range(100):
                key = f"benchmark_key_{i}"

                start_time = time.time()
                value = cache_manager.get(key)
                end_time = time.time()

                get_times.append(end_time - start_time)

            return {
                "avg_set_time": statistics.mean(set_times),
                "avg_get_time": statistics.mean(get_times),
                "cache_available": True,
            }
        except Exception as e:
            print(f"  缓存管理器测试失败: {e}")
            return {"avg_set_time": 0, "avg_get_time": 0, "cache_available": False, "error": str(e)}

    def _benchmark_indicator_calculator(self, calculator: IIndicatorCalculator) -> dict[str, Any]:
        """测试指标计算器性能"""
        print("测试指标计算器性能...")

        try:
            # 测试健康检查性能
            health_times = []
            for _ in range(10):
                start_time = time.time()
                _ = calculator.health_check()
                end_time = time.time()
                health_times.append(end_time - start_time)

            return {
                "avg_health_check_time": statistics.mean(health_times),
                "calculator_available": True,
            }
        except Exception as e:
            print(f"  指标计算器测试失败: {e}")
            return {"avg_health_check_time": 0, "calculator_available": False, "error": str(e)}

    def print_results(self):
        """打印性能测试结果"""
        print("\n=== 性能基准测试结果 ===")

        # 启动性能
        if "startup" in self.results:
            startup = self.results["startup"]
            print("\n应用启动性能:")
            print(f"  平均启动时间: {startup['avg_startup_time']:.3f}秒")
            print(f"  最快启动时间: {startup['min_startup_time']:.3f}秒")
            print(f"  最慢启动时间: {startup['max_startup_time']:.3f}秒")

        # 服务解析性能
        if "service_resolution" in self.results:
            resolution = self.results["service_resolution"]
            print("\n服务解析性能:")
            print(f"  平均解析时间: {resolution['avg_resolution_time'] * 1000:.3f}毫秒")
            print(f"  每秒解析次数: {resolution['resolution_per_second']:.0f}")

        # 数据管理器性能
        if "data_manager" in self.results:
            data_mgr = self.results["data_manager"]
            print("\n数据管理器性能:")
            if data_mgr["health_check_available"]:
                print(f"  平均健康检查时间: {data_mgr['avg_health_check_time'] * 1000:.3f}毫秒")
            else:
                print(f"  健康检查不可用: {data_mgr.get('error', '未知错误')}")

        # 缓存管理器性能
        if "cache_manager" in self.results:
            cache_mgr = self.results["cache_manager"]
            print("\n缓存管理器性能:")
            if cache_mgr["cache_available"]:
                print(f"  平均设置时间: {cache_mgr['avg_set_time'] * 1000:.3f}毫秒")
                print(f"  平均获取时间: {cache_mgr['avg_get_time'] * 1000:.3f}毫秒")
            else:
                print(f"  缓存不可用: {cache_mgr.get('error', '未知错误')}")

        # 指标计算器性能
        if "indicator_calculator" in self.results:
            calc = self.results["indicator_calculator"]
            print("\n指标计算器性能:")
            if calc["calculator_available"]:
                print(f"  平均健康检查时间: {calc['avg_health_check_time'] * 1000:.3f}毫秒")
            else:
                print(f"  计算器不可用: {calc.get('error', '未知错误')}")


def main():
    """主函数"""
    benchmark = PerformanceBenchmark()

    try:
        results = benchmark.run_all_benchmarks()
        benchmark.print_results()

        # 保存结果到文件
        import json

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        results_file = f"performance_results_{timestamp}.json"

        with open(results_file, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2, ensure_ascii=False, default=str)

        print(f"\n性能测试结果已保存到: {results_file}")

    except Exception as e:
        print(f"性能测试失败: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    main()
