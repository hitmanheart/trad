#!/usr/bin/env python3
"""
数据加载启动脚本

用于从命令行手动触发数据加载流程。
"""

import sys

from pathlib import Path


def start_data_loading():
    """启动数据加载服务。"""
    # 确保项目根目录在 sys.path 中
    project_root = Path(__file__).resolve().parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

    from core.config.config_manager import ConfigManager
    from core.data.data_update_service import DataUpdateService
    from core.logging.log_config import get_logger
    from core.utils.redis_utils import get_redis_client

    logger = get_logger(__name__)
    """启动数据加载服务。"""
    try:
        print("=" * 50)
        print("🚀 正在启动数据加载服务...")
        logger.info("🚀 正在启动数据加载服务...")

        # 1. 初始化配置管理器
        config_manager = ConfigManager()
        app_config = config_manager.get_config()
        logger.info("配置加载成功。")

        # 2. 确保数据目录存在
        data_path = Path(app_config["data"]["data_path"])
        data_path.mkdir(parents=True, exist_ok=True)
        logger.info(f"数据目录已确保存在: {data_path}")

        # 3. 初始化 Redis 客户端
        redis_client = get_redis_client(config_manager)
        logger.info("Redis 客户端初始化成功。")

        # 4. 创建数据更新服务
        data_update_service = DataUpdateService(config_manager, redis_client)
        logger.info("数据更新服务创建成功。")

        # 5. 启动全量数据加载
        print("📊 正在启动全量数据加载（3年历史数据）...")
        print("⏱️  预计需要10-30分钟完成，请耐心等待。")
        logger.info("正在启动全量数据加载...")

        # 假设 start_full_update 会启动一个后台任务并立即返回
        success = data_update_service.start_full_update()

        if success:
            logger.info("数据加载任务已成功启动。")
            print("\n" + "=" * 50)
            print("✅ 数据加载服务已成功启动！")
            print("📈 数据加载任务已在后台开始执行。")
            print("💡 请返回数据管理页面查看实时进度。")
            print("🔄 页面将每30秒自动刷新显示最新状态。")
            return True
        else:
            logger.error("数据加载启动失败。服务未能成功启动。")
            print("\n" + "=" * 50)
            print("❌ 数据加载启动失败。")
            print("详情请查看日志文件。")
            return False

    except Exception as e:
        logger.error(f"启动数据加载时发生严重错误: {e}", exc_info=True)
        print(f"❌ 启动数据加载时发生严重错误: {e}")
        return False


if __name__ == "__main__":
    if start_data_loading():
        sys.exit(0)
    else:
        sys.exit(1)
