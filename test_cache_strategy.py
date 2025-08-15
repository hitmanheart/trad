import logging
import time

import numpy as np
import pandas as pd

from data.data_cache import DataCache

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("CacheStrategyTest")


class CacheStrategyTester:
    def __init__(self):
        # 初始化缓存（统一配置）
        from config.config_manager import get_config
        unified_config = get_config()
        self.cache = DataCache(config=unified_config)
        # 模拟数据生成器
        self.data_generator = self._create_data_generator()
        # 测试结果
        self.results = {"memory_hits": 0, "file_hits": 0, "mongodb_hits": 0, "total_requests": 0, "total_time": 0}

    def _create_data_generator(self):
        # 创建模拟数据生成器
        def generate_stock_data(code, start_date, end_date):
            # 模拟生成股票数据
            # 生成日期范围
            dates = pd.date_range(start=start_date, end=end_date)
            # 生成随机数据
            data = {
                "date": dates,
                "open": np.random.uniform(10, 100, len(dates)),
                "high": np.random.uniform(10, 100, len(dates)),
                "low": np.random.uniform(10, 100, len(dates)),
                "close": np.random.uniform(10, 100, len(dates)),
                "volume": np.random.randint(1000000, 10000000, len(dates)),
            }
            df = pd.DataFrame(data)
            df.set_index("date", inplace=True)
            return df

        def generate_index_data(code, start_date, end_date):
            # 模拟生成指数数据
            dates = pd.date_range(start=start_date, end=end_date)
            data = {
                "date": dates,
                "open": np.random.uniform(1000, 5000, len(dates)),
                "high": np.random.uniform(1000, 5000, len(dates)),
                "low": np.random.uniform(1000, 5000, len(dates)),
                "close": np.random.uniform(1000, 5000, len(dates)),
                "volume": np.random.randint(10000000, 100000000, len(dates)),
            }
            df = pd.DataFrame(data)
            df.set_index("date", inplace=True)
            return df

        def generate_financial_data(code, start_date, end_date):
            # 模拟生成财务数据
            dates = pd.date_range(start=start_date, end=end_date, freq="Q")
            data = {
                "date": dates,
                "revenue": np.random.uniform(10000000, 100000000, len(dates)),
                "profit": np.random.uniform(1000000, 10000000, len(dates)),
                "eps": np.random.uniform(0.1, 5, len(dates)),
                "pe": np.random.uniform(10, 30, len(dates)),
            }
            df = pd.DataFrame(data)
            df.set_index("date", inplace=True)
            return df

        return {"stock": generate_stock_data, "index": generate_index_data, "financial": generate_financial_data}

    def test_single_data_type(self, data_type, code, start_date, end_date, params=None, iterations=10):
        # 测试单一数据类型的缓存效果
        logger.info(f"开始测试 {data_type} 类型数据缓存，代码: {code}")
        generator = self.data_generator.get(data_type)

        # 首次加载并缓存数据
        data = generator(code, start_date, end_date)
        # 从params中提取adjust参数，如果没有则使用None
        adjust = params.get("adjust") if params else None
        self.cache.save_data_to_cache(data_type, code, start_date, end_date, adjust, data)

        # 多次访问测试
        total_time = 0
        memory_hits = 0
        file_hits = 0
        mongodb_hits = 0

        for i in range(iterations):
            start_time = time.time()
            # 从params中提取adjust参数，如果没有则使用None
            adjust = params.get("adjust") if params else None
            cached_data = self.cache.get_cached_data(data_type, code, start_date, end_date, adjust)
            end_time = time.time()

            # 统计访问时间
            access_time = end_time - start_time
            total_time += access_time

            # 统计缓存命中
            if cached_data is not None:
                # 根据访问时间判断命中的缓存层级
                if access_time < 0.001:  # 内存缓存访问时间通常<1ms
                    memory_hits += 1
                elif access_time < 0.01:  # 文件缓存访问时间通常<10ms
                    file_hits += 1
                else:  # MongoDB缓存访问时间通常>10ms
                    mongodb_hits += 1

            # 随机休眠一小段时间，模拟真实使用场景
            time.sleep(np.random.uniform(0.01, 0.1))

        # 更新结果统计
        self.results["memory_hits"] += memory_hits
        self.results["file_hits"] += file_hits
        self.results["mongodb_hits"] += mongodb_hits
        self.results["total_requests"] += iterations
        self.results["total_time"] += total_time

        logger.info(
            f"{data_type} 类型数据缓存测试完成: \
            内存命中: {memory_hits}/{iterations}, \
            文件命中: {file_hits}/{iterations}, \
            MongoDB命中: {mongodb_hits}/{iterations}, \
            平均访问时间: {total_time / iterations * 1000:.2f}ms"
        )

    def test_multiple_data_types(self, iterations=5):
        # 测试多种数据类型的缓存效果
        logger.info("开始测试多种数据类型的缓存效果")

        # 测试股票数据
        self.test_single_data_type("stock", "600000.SH", "2023-01-01", "2023-12-31", {"adjust": "qfq"}, iterations)

        # 测试指数数据
        self.test_single_data_type("index", "000001.SH", "2023-01-01", "2023-12-31", None, iterations)

        # 测试财务数据
        self.test_single_data_type("financial", "600000.SH", "2020-01-01", "2023-12-31", None, iterations)

        # 测试缓存预热
        self.test_cache_warming()

    def test_cache_warming(self):
        # 测试缓存预热功能
        logger.info("开始测试缓存预热功能")

        # 准备预热数据
        data_type = "stock"
        codes = ["600001.SH", "600002.SH", "600003.SH", "600004.SH", "600005.SH"]
        start_date = "2023-01-01"
        end_date = "2023-12-31"
        date_ranges = [(start_date, end_date)] * len(codes)
        params_list = [{"adjust": "qfq"}] * len(codes)

        # 记录预热前内存缓存大小
        pre_warm_size = self.cache.memory_cache.size()

        # 执行预热
        start_time = time.time()
        # 注意：实际项目中应该调用cache.warm_cache方法
        # 这里我们模拟预热过程
        generator = self.data_generator.get(data_type)
        for i, code in enumerate(codes):
            data = generator(code, start_date, end_date)
            # 从params中提取adjust参数，如果没有则使用None
            adjust = params_list[i].get("adjust") if params_list[i] else None
            self.cache.save_data_to_cache(data_type, code, start_date, end_date, adjust, data)
        end_time = time.time()

        # 记录预热后内存缓存大小
        post_warm_size = self.cache.memory_cache.size()

        logger.info(
            f"缓存预热测试完成: \
            预热前内存缓存大小: {pre_warm_size}, \
            预热后内存缓存大小: {post_warm_size}, \
            预热耗时: {end_time - start_time:.2f}s"
        )

    def print_summary(self):
        # 打印测试总结
        logger.info("缓存策略测试总结:")
        total_hits = self.results["memory_hits"] + self.results["file_hits"] + self.results["mongodb_hits"]
        hit_ratio = total_hits / self.results["total_requests"] if self.results["total_requests"] > 0 else 0

        print("\n===== 缓存策略测试报告 =====")
        print(f"总请求数: {self.results['total_requests']}")
        print(f"总命中数: {total_hits}")
        print(f"总命中率: {hit_ratio:.2%}")
        print(
            f"内存缓存命中数: {self.results['memory_hits']} ({self.results['memory_hits'] / self.results['total_requests']:.2%})"
        )
        print(
            f"文件缓存命中数: {self.results['file_hits']} ({self.results['file_hits'] / self.results['total_requests']:.2%})"
        )
        print(
            f"MongoDB缓存命中数: {self.results['mongodb_hits']} ({self.results['mongodb_hits'] / self.results['total_requests']:.2%})"
        )
        print(f"平均访问时间: {self.results['total_time'] / self.results['total_requests'] * 1000:.2f}ms")
        print("==========================")


if __name__ == "__main__":
    # 创建测试器
    tester = CacheStrategyTester()
    # 执行测试
    tester.test_multiple_data_types(iterations=10)
    # 打印总结
    tester.print_summary()
