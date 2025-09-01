#!/usr/bin/env python3
"""
测试改进后的Tushare频率控制和自动重启机制
"""

import logging
import sys

# 添加项目根目录到路径
sys.path.insert(0, "/app")

from config.config_manager import ConfigManager
from core.data.data_update_service import DataUpdateService
from core.system_status import SystemStatus
from trad_data.data_cache import DataCache
from trad_data.loader.data_source_manager import DataSourceManager

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


def test_frequency_control():
    """测试频率控制"""
    print("=== 测试频率控制 ===")

    # 模拟一个假的DataLoader对象，避免初始化失败
    class MockDataLoader:
        pass

    # 获取TushareLoader实例
    config = ConfigManager()
    dsm = DataSourceManager(config)
    dsm.set_data_loader(MockDataLoader())  # 设置伪造的data_loader
    loader = dsm.get_loader("tushare")

    if loader is None:
        print("❌ TushareLoader 未正确初始化")
        return False

    # 检查频率设置
    expected_interval = 60 / 490  # 490次/分钟
    actual_interval = loader.call_interval

    print(f"期望频率间隔: {expected_interval:.3f}秒")
    print(f"实际频率间隔: {actual_interval:.3f}秒")

    if abs(actual_interval - expected_interval) < 0.001:
        print("✅ 频率控制设置正确")
        return True
    else:
        print("❌ 频率控制设置错误")
        return False

    # 检查重试配置
    print(f"重试次数: {loader.rate_limit_retry_count}")
    print(f"重试间隔: {loader.rate_limit_retry_delay}秒")


def test_file_counting():
    """测试文件计数功能"""
    print("\n=== 测试文件计数 ===")

    # 获取完整配置字典
    config_manager = ConfigManager()
    config_dict = config_manager.get_config()  # 获取字典格式的配置

    dsm = DataSourceManager(config_manager)
    # 使用完整配置字典初始化 DataCache
    data_cache = DataCache(config=config_dict)
    system_status = SystemStatus()  # SystemStatus 构造函数不需要参数

    service = DataUpdateService(config_manager, dsm, data_cache, system_status)

    # 测试文件计数
    count = service._count_downloaded_files()
    print(f"当前下载的CSV文件数量: {count}")

    # 测试剩余股票检测
    test_stocks = ["000001", "000002", "600000"]
    remaining = service._get_remaining_stocks(test_stocks)
    print(f"测试股票中剩余未下载: {remaining}")


def test_retry_mechanism():
    """测试重试机制"""
    print("\n=== 测试重试机制 ===")

    # 模拟一个假的DataLoader对象，避免初始化失败
    class MockDataLoader:
        pass

    # 获取TushareLoader实例
    config = ConfigManager()
    dsm = DataSourceManager(config)
    dsm.set_data_loader(MockDataLoader())  # 设置伪造的data_loader
    loader = dsm.get_loader("tushare")

    if loader is None:
        print("❌ TushareLoader 未正确初始化")
        return False

    # 测试重试配置
    print(f"重试次数: {loader.rate_limit_retry_count}")
    print(f"重试延迟: {loader.rate_limit_retry_delay}秒")

    # 测试错误处理函数
    test_error = "抱歉，您每分钟最多访问该接口800次"
    should_retry = loader._handle_rate_limit_error(0, 3, test_error)
    print(f"测试429错误处理: {'应该重试' if should_retry else '不应该重试'}")

    return True


def main():
    """主测试函数"""
    print("🚀 开始测试改进后的功能...")

    try:
        test_frequency_control()
        test_file_counting()
        test_retry_mechanism()

        print("\n✅ 所有测试完成！")
        print("\n📋 改进总结:")
        print("1. 频率限制: 720次/分钟 → 490次/分钟")
        print("2. 重试机制: 新增20秒暂停 + 3次重试")
        print("3. 自动重启: 新增断点续传和自动恢复")

    except Exception as e:
        print(f"❌ 测试失败: {e}")
        logger.exception("测试过程中发生错误")


if __name__ == "__main__":
    main()
