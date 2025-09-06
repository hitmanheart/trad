#!/usr/bin/env python3
"""测试下载功能"""

import asyncio

from config.config_manager import ConfigManager
from services.stock_data_downloader import StockDataDownloader


async def test_download():
    """测试下载功能"""
    print("开始测试下载功能...")

    config_manager = ConfigManager()
    downloader = StockDataDownloader(config_manager)

    # 获取初始状态
    initial_status = downloader.system_status.get_data_loading_status()
    print(f"初始状态: {initial_status['status']}")

    # 触发下载
    print("触发下载...")
    result = downloader.trigger_unified_download()
    print(f"下载结果: {result}")

    # 获取最终状态
    final_status = downloader.system_status.get_data_loading_status()
    print(f"最终状态: {final_status['status']}")
    print(f"进度: {final_status['progress']}%")
    print(f"消息: {final_status['message']}")


if __name__ == "__main__":
    asyncio.run(test_download())
