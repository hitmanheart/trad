#!/usr/bin/env python3
"""
数据加载启动脚本
用于解决数据管理页面显示"等待数据加载"的问题
"""

import os
import sys

from pathlib import Path

# 添加项目根目录到路径
project_root = os.path.abspath(os.path.dirname(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

# ruff: noqa: E402
from config.config_manager import ConfigManager
from core.data.data_update_service import DataUpdateService
from core.logging.log_config import get_logger
from core.system_status import SystemStatus
from trad_data.data_cache import DataCache
from trad_data.loader.data_source_manager import DataSourceManager

logger = get_logger("DataLoadingStarter")


def start_data_loading():
    """启动数据加载服务"""
    try:
        logger.info("正在初始化数据加载服务...")

        # 初始化配置管理器
        cm = ConfigManager()
        config = cm.get_config()

        # 确保数据目录存在
        data_path = Path("/app/trad_data/unified/raw/stock/daily")
        data_path.mkdir(parents=True, exist_ok=True)
        logger.info(f"数据目录已确保存在: {data_path}")

        # 初始化必要组件
        data_source_manager = DataSourceManager(config_manager=cm)
        data_cache = DataCache(config=config)
        system_status = SystemStatus()

        # 创建数据更新服务
        data_service = DataUpdateService(
            config_manager=cm,
            data_source_manager=data_source_manager,
            data_cache=data_cache,
            system_status=system_status,
        )

        logger.info("正在启动全量数据加载（3年历史数据）...")

        # 启动全量数据加载
        result = data_service.load_all_stock_data(days_back=1095)

        if result.get("status") == "success":
            logger.info(f"数据加载启动成功: {result}")
            print("✅ 数据加载服务已成功启动")
            print("📊 正在下载所有A股股票近3年的历史数据")
            print("⏱️  预计需要10-30分钟完成，请耐心等待")
        else:
            logger.error(f"数据加载启动失败: {result}")
            print("❌ 数据加载启动失败")
            print(f"错误信息: {result}")

    except Exception as e:
        logger.error(f"启动数据加载时发生错误: {e}", exc_info=True)
        print(f"❌ 启动数据加载时发生错误: {e}")
        return False

    return True


if __name__ == "__main__":
    print("🚀 正在启动数据加载服务...")
    print("=" * 50)

    success = start_data_loading()

    if success:
        print("\n" + "=" * 50)
        print("📈 数据加载已启动！")
        print("💡 请返回数据管理页面查看实时进度")
        print("🔄 页面将每30秒自动刷新显示最新状态")
    else:
        print("\n" + "=" * 50)
        print("❌ 启动失败，请检查日志获取详细信息")
