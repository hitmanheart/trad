"""
测试 Baostock 日线数据加载修复

用于验证：
1. Baostock 连接状态
2. 日线数据获取功能
3. 分钟数据获取功能
4. 字段映射正确性
"""

from datetime import datetime, timedelta

from data.data_loader import DataLoader
from utils.log_config import get_logger

logger = get_logger("test_baostock_fix")


def test_baostock_daily_data():
    """测试 Baostock 日线数据"""
    logger.info("开始测试 Baostock 日线数据")

    data_loader = DataLoader()

    # 检查 Baostock 连接状态
    logger.info(f"Baostock 连接状态: {data_loader.bs_connected}")

    if not data_loader.bs_connected:
        logger.error("Baostock 未连接，无法进行测试")
        return False

    # 测试股票代码和日期范围
    test_symbol = "600519.SH"  # 贵州茅台
    end_date = datetime.now().strftime("%Y-%m-%d")
    start_date = (datetime.now() - timedelta(days=10)).strftime("%Y-%m-%d")

    logger.info(f"测试股票: {test_symbol}")
    logger.info(f"测试日期范围: {start_date} 到 {end_date}")

    try:
        # 测试日线数据
        df = data_loader.load_stock_data(
            symbol=test_symbol,
            start_date=start_date,
            end_date=end_date,
            source="baostock"
        )

        if df.empty:
            logger.error("Baostock 日线数据为空")
            return False

        logger.info("Baostock 日线数据获取成功")
        logger.info(f"数据形状: {df.shape}")
        logger.info(f"数据列: {list(df.columns)}")
        logger.info(f"索引名称: {df.index.name}")
        logger.info("数据预览:")
        logger.info(f"\n{df.head()}")

        # 检查必需字段
        required_fields = ["open", "high", "low", "close", "volume", "amount"]
        missing_fields = [field for field in required_fields if field not in df.columns]

        if missing_fields:
            logger.warning(f"缺失字段: {missing_fields}")
        else:
            logger.info("所有必需字段齐全")

        # 检查数据类型
        logger.info("数据类型:")
        for col in df.columns:
            logger.info(f"  {col}: {df[col].dtype}")

        return True

    except Exception as e:
        logger.error(f"Baostock 日线数据测试失败: {e}")
        return False


def test_baostock_minute_data():
    """测试 Baostock 分钟数据"""
    logger.info("开始测试 Baostock 分钟数据")

    data_loader = DataLoader()

    if not data_loader.bs_connected:
        logger.error("Baostock 未连接，无法进行测试")
        return False

    test_symbol = "600519.SH"
    end_date = datetime.now().strftime("%Y-%m-%d")
    start_date = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%d")

    logger.info(f"测试股票: {test_symbol}")
    logger.info(f"测试日期范围: {start_date} 到 {end_date}")

    try:
        # 测试30分钟数据
        df = data_loader.load_stock_data(
            symbol=test_symbol,
            start_date=start_date,
            end_date=end_date,
            source="baostock",
            frequency="30min"
        )

        if df.empty:
            logger.warning("Baostock 30分钟数据为空（可能是分钟数据未启用）")
            return False

        logger.info("Baostock 30分钟数据获取成功")
        logger.info(f"数据形状: {df.shape}")
        logger.info(f"数据列: {list(df.columns)}")
        logger.info(f"索引名称: {df.index.name}")
        logger.info("数据预览:")
        logger.info(f"\n{df.head()}")

        return True

    except Exception as e:
        logger.error(f"Baostock 分钟数据测试失败: {e}")
        return False


def main():
    """主测试函数"""
    logger.info("=" * 60)
    logger.info("Baostock 数据加载修复测试")
    logger.info("=" * 60)

    # 测试日线数据
    daily_success = test_baostock_daily_data()

    logger.info("-" * 40)

    # 测试分钟数据
    minute_success = test_baostock_minute_data()

    logger.info("-" * 40)

    # 总结
    logger.info("测试总结:")
    logger.info(f"  日线数据: {'✓ 成功' if daily_success else '✗ 失败'}")
    logger.info(f"  分钟数据: {'✓ 成功' if minute_success else '✗ 失败'}")

    if daily_success and minute_success:
        logger.info("🎉 Baostock 数据加载修复成功！")
    elif daily_success:
        logger.info("⚠️ Baostock 日线数据正常，分钟数据需要检查")
    else:
        logger.info("❌ Baostock 数据加载仍有问题，需要进一步排查")


if __name__ == "__main__":
    main()
