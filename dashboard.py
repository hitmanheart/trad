"""
新的Dashboard入口文件
使用统一的路由系统和页面模板
"""

import os
import sys

from datetime import datetime
from pathlib import Path

# 在导入任何项目模块之前，先修复Python路径
project_root = Path(__file__).resolve().parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# 确保当前工作目录也在路径中
current_working_dir = os.getcwd()
if current_working_dir not in sys.path:
    sys.path.insert(0, current_working_dir)

# ruff: noqa: E402
import streamlit as st

from core.exceptions import handle_exception
from core.logging.log_config import get_logger
from quant_cli import QuantSystem
from services.service_health import wait_for_services
from ui.page_factory import initialize_ui_system, render_main_ui

# 初始化日志
logger = get_logger("dashboard")
logger.info("Dashboard启动")


# 全局异常处理
def handle_global_exception(e):
    handle_exception(e, logger, additional_context={"action": "Dashboard运行", "timestamp": datetime.now().isoformat()})
    st.error(f"应用运行过程中发生未处理异常: {e!s}")
    st.stop()


# 注册全局异常处理
st.exception = handle_global_exception


def initialize_system():
    """初始化系统"""
    try:
        # 初始化量化系统
        quant_system = QuantSystem()
        logger.info("量化系统初始化完成")

        # 启动任务管理器
        if not hasattr(quant_system.task_manager, "_started") or not quant_system.task_manager._started:
            quant_system.task_manager.start()
            quant_system.task_manager._started = True
            logger.info("任务管理器已启动")

        # 等待服务启动
        logger.info("等待必要服务启动...")
        from config.config_manager import get_database_config

        db_config = get_database_config()

        mongodb_uri = db_config.get("mongodb_uri", "mongodb://mongo:27017/")
        redis_host = db_config.get("redis_host", "redis")
        redis_port = db_config.get("redis_port", 6379)

        # 检查服务健康状态
        redis_status, mongo_status = wait_for_services(mongodb_uri, redis_host, redis_port, strict_mode=True)

        # 初始化UI系统
        initialize_ui_system(
            quant_system.system_status, quant_system.task_manager, quant_system.config_manager.get_config()
        )

        # 添加交易信号更新功能
        def update_trading_signals():
            try:
                signals = quant_system.arbitrator.generate_trading_signals()
                if signals:
                    logger.info(f"获取到 {len(signals)} 个交易信号")
                    return signals
                else:
                    logger.info("未获取到交易信号")
                    return None
            except Exception as e:
                logger.error(f"获取交易信号时发生错误: {e!s}")
                return None

        # 存储交易信号更新函数到session state
        from ui.base_page import PageStateManager

        PageStateManager.set_state("update_trading_signals", update_trading_signals)

        logger.info("系统初始化完成")
        return True

    except Exception as e:
        logger.error(f"系统初始化失败: {e!s}")
        st.error(f"系统初始化失败: {e!s}")
        return False


def main():
    """主函数"""
    try:
        # 初始化系统
        if not initialize_system():
            st.stop()
            return

        # 渲染主UI
        logger.info("开始渲染主UI...")
        render_main_ui()

        logger.info("Dashboard启动完成")

    except Exception as e:
        handle_global_exception(e)


# Streamlit应用入口
if __name__ == "__main__":
    main()
