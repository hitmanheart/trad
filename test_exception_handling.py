import logging

from core.exceptions import (
    ConfigException,
    DataException,
    StrategyException,
    TradingSystemException,
    convert_exception,
    handle_exception,
)
from utils.log_config import get_logger, log_exception as utils_log_exception

# 配置日志
logging.basicConfig(level=logging.DEBUG, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = get_logger("exception_test")


def test_custom_exceptions():
    """测试自定义异常类"""
    print("===== 测试自定义异常类 =====")

    try:
        # 测试基础异常
        raise TradingSystemException("基础交易系统异常", error_code=500, details={"test": "details"})
    except TradingSystemException as e:
        print(f"捕获到基础异常: {e}")
        print(f"异常详情: {e.to_dict()}")

    try:
        # 测试配置异常
        raise ConfigException("配置无效", error_code=400, details={"config_key": "invalid_key"})
    except ConfigException as e:
        print(f"捕获到配置异常: {e}")
        print(f"异常详情: {e.to_dict()}")

    try:
        # 测试数据异常
        raise DataException("数据未找到", error_code=404, details={"symbol": "AAPL"})
    except DataException as e:
        print(f"捕获到数据异常: {e}")
        print(f"异常详情: {e.to_dict()}")

    # 测试其他类型异常...


def test_exception_handling():
    """测试异常处理函数"""
    print("===== 测试异常处理函数 =====")

    # 测试自定义异常处理
    try:
        raise ConfigException("无效的配置值", details={"config_value": "invalid"})
    except Exception as e:
        handle_exception(e, logger, additional_context={"test_case": "config_test"})

    # 测试普通异常转换为自定义异常
    try:
        1 / 0
    except Exception as e:
        handle_exception(e, logger, additional_context={"test_case": "division_by_zero"})

    # 测试utils中的log_exception函数
    try:
        raise DataException("测试数据加载失败", details={"symbol": "TEST"})
    except Exception as e:
        utils_log_exception(e, logger, additional_context={"test_case": "utils_log_test"})


def test_exception_conversion():
    """测试异常转换函数"""
    print("===== 测试异常转换函数 =====")

    # 测试普通异常转换
    try:
        # 产生一个普通异常
        result = 10 / 0
    except Exception as e:
        # 转换为自定义异常
        converted_e = convert_exception(e, error_code=500, additional_details={"operation": "division"})
        print(f"转换后的异常: {converted_e}")
        print(f"异常详情: {converted_e.to_dict()}")

    # 测试自定义异常不变
    try:
        raise StrategyException("策略执行失败")
    except Exception as e:
        converted_e = convert_exception(e)
        print(f"已自定义异常转换后: {converted_e}")
        print(f"异常详情: {converted_e.to_dict()}")


def run_all_tests():
    """运行所有测试"""
    test_custom_exceptions()
    test_exception_handling()
    test_exception_conversion()
    print("===== 所有异常处理测试完成 =====")


if __name__ == "__main__":
    run_all_tests()
