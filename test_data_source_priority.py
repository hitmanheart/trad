import logging
import time

from data.data_loader import DataLoader

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

# 加载环境配置
from config.env_loader import config

# 打印Tushare token信息以验证配置加载
print(f"Tushare token loaded: {'Yes' if config['tushare_token'] else 'No'}")
print(f"Token length: {len(config['tushare_token']) if config['tushare_token'] else 0}")


class TestDataSourcePriority:
    def __init__(self):
        # 初始化数据加载器，传入配置
        self.loader = DataLoader(config)
        logger.info("数据加载器初始化完成")

    def test_source_priority(self):
        """测试数据源优先级"""
        logger.info("开始测试数据源优先级")

        # 测试加载股票数据
        symbol = "000001.SZ"
        start_date = "2023-01-01"
        end_date = "2023-12-31"

        # 1. 测试默认优先级 (应该优先使用Tushare)
        logger.info("测试1: 使用默认优先级加载数据")
        df_default = self.loader.load_stock_data(symbol, start_date, end_date)
        logger.info(f"测试1结果: 数据形状 {df_default.shape}")

        # 2. 测试强制使用非Tushare数据源，但Tushare可用时应该切换回Tushare
        logger.info("测试2: 尝试强制使用akshare，但Tushare可用时应切换回Tushare")
        df_akshare = self.loader.load_stock_data(symbol, start_date, end_date, source="akshare")
        logger.info(f"测试2结果: 数据形状 {df_akshare.shape}")

        # 3. 测试fallback机制
        logger.info("测试3: 测试fallback机制")
        # 这里我们使用一个无效的数据源来触发fallback
        try:
            df_fallback = self.loader.load_stock_data(symbol, start_date, end_date, source="invalid_source")
            logger.info(f"测试3结果: 数据形状 {df_fallback.shape}")
        except Exception as e:
            logger.error(f"测试3失败: {e}")

    def test_retry_mechanism(self):
        """测试Tushare API调用的重试机制"""
        logger.info("开始测试重试机制")

        # 注意：这个测试可能需要手动中断Tushare API调用或修改代码来模拟失败
        # 这里我们通过设置一个非常短的调用间隔来触发频率限制
        original_interval = self.loader.tushare_call_interval
        self.loader.tushare_call_interval = 1  # 设置为1秒间隔

        try:
            symbol = "000001.SZ"
            start_date = "2023-01-01"
            end_date = "2023-12-31"

            # 连续调用多次以触发频率限制
            for i in range(5):
                logger.info(f"重试测试调用 {i + 1}/5")
                df = self.loader.load_stock_data(symbol, start_date, end_date, source="tushare")
                logger.info(f"调用 {i + 1} 结果: 数据形状 {df.shape}")
                time.sleep(1)
        finally:
            # 恢复原始间隔
            self.loader.tushare_call_interval = original_interval
            logger.info("重试测试完成，恢复原始调用间隔")

    def test_data_validation(self):
        """测试数据验证和冲突解决机制"""
        logger.info("开始测试数据验证和冲突解决机制")

        # 模拟多个数据源的数据
        symbol = "000001.SZ"
        start_date = "2023-01-01"
        end_date = "2023-01-10"

        # 从不同数据源加载数据
        df_tushare = self.loader.load_stock_data(symbol, start_date, end_date, source="tushare")
        df_akshare = self.loader.load_stock_data(symbol, start_date, end_date, source="akshare")

        # 模拟数据冲突
        if not df_tushare.empty and not df_akshare.empty:
            # 创建数据源字典
            data_sources = {"tushare": df_tushare, "akshare": df_akshare}

            # 设置权重 (Tushare权重更高)
            source_weights = {"tushare": 0.7, "akshare": 0.3}

            # 调用冲突解决方法
            resolved_df = self.loader.validate_and_resolve_conflicts(data_sources, source_weights)
            logger.info(f"冲突解决结果: 数据形状 {resolved_df.shape}")
            print("冲突解决后的前5行数据:")
            print(resolved_df.head())
        else:
            logger.warning("无法进行冲突解决测试，因为至少一个数据源返回空数据")


if __name__ == "__main__":
    # 创建测试实例
    test = TestDataSourcePriority()

    # 运行测试
    test.test_source_priority()
    test.test_retry_mechanism()
    test.test_data_validation()

    logger.info("所有测试完成")
