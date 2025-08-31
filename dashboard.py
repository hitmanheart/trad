import os
import sys


# 在导入任何项目模块之前，先修复Python路径
# 使用统一的路径修复机制
from pathlib import Path

# 计算项目根目录
project_root = Path(__file__).resolve().parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

# 确保当前工作目录也在路径中
current_working_dir = os.getcwd()
if current_working_dir not in sys.path:
    sys.path.insert(0, current_working_dir)

# 验证data.loader模块可用
try:
    from trad_data.loader.data_loader import DataLoader
except ImportError as e:
    # 如果导入失败，尝试更激进的路径修复
    print(f"DataLoader导入失败，尝试路径修复: {e}")

    # 尝试添加更多可能的路径
    possible_paths = [
        project_root,
        project_root.parent,
        Path.cwd(),
        Path.cwd().parent,
    ]

    for path in possible_paths:
        path_str = str(path)
        if path_str not in sys.path:
            sys.path.insert(0, path_str)

    # 重新尝试导入

from datetime import datetime

import streamlit as st

from core.exceptions import handle_exception
from core.logging.log_config import get_logger
from quant_cli import QuantSystem
from services.service_health import wait_for_services
from ui.main_ui import MainUI

# HACK: Add project root to sys.path
project_root = os.path.abspath(os.path.dirname(__file__))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

# 确保当前工作目录也在路径中
current_dir = os.getcwd()
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

# 初始化日志系统
quant_system = QuantSystem()
logger = get_logger("Dashboard")
logger.info("Dashboard启动")

# 获取系统组件
system_status = quant_system.system_status
task_manager = quant_system.task_manager
risk_manager = quant_system.risk_manager
strategy_evaluator = quant_system.strategy_evaluator
market_judge = quant_system.market_judge
data_loader = quant_system.data_manager
backtest_engine = quant_system.backtest_engine
evolutionary_framework = quant_system.evolutionary_framework
strategy_selector = quant_system.strategy_selector
arbitrator = quant_system.arbitrator

# 启动任务管理器
if not hasattr(task_manager, "_started") or not task_manager._started:
    task_manager.start()
    task_manager._started = True
    logger.info("任务管理器已启动")

# 使用ConfigManager获取完整的UI配置，而不是QuantSystem的回测配置
from config.config_manager import ConfigManager

config_manager = ConfigManager.get_instance()
config = config_manager.get_config()

logger.info("成功加载系统组件")


# 添加定期获取交易信号的功能
def update_trading_signals():
    try:
        # 获取最新交易信号
        signals = arbitrator.generate_trading_signals()
        if signals:
            logger.info(f"获取到 {len(signals)} 个交易信号")
            return signals
        else:
            logger.info("未获取到交易信号")
            return None
    except Exception as e:
        logger.error(f"获取交易信号时发生错误: {e!s}")
        return None


# 导入UI模块

# 初始化UI
main_ui = MainUI(system_status, task_manager, config)
logger.info("UI初始化完成")

# 将交易信号更新函数传递给UI
main_ui.update_trading_signals = update_trading_signals

# 等待服务启动
logger.info("等待必要服务启动...")
from config.config_manager import get_database_config

db_config = get_database_config()
mongodb_uri = db_config.get("mongodb_uri", "mongodb://mongo:27017/")
redis_host = db_config.get("redis_host", "redis")
redis_port = db_config.get("redis_port", 6379)

# 检查服务健康状态

# 严格模式：Dashboard 必须依赖 MongoDB/Redis，服务未就绪则抛错并阻止继续渲染
redis_status, mongo_status = wait_for_services(mongodb_uri, redis_host, redis_port, strict_mode=True)

# 检查并初始化 session_state 属性，解决 pyright(reportAttributeAccessIssue)
if "selected_tab" not in st.session_state:
    st.session_state.selected_tab = "任务中心"

# 确保系统服务已注册到PageStateManager
if not st.session_state.get("services_initialized", False):
    st.session_state.system_status = system_status
    st.session_state.task_manager = task_manager
    st.session_state.config = config
    st.session_state.services_initialized = True
    logger.info("系统服务已注册到PageStateManager")

# 渲染UI（不包括set_page_config）
logger.info("开始渲染UI...")
main_ui.render_without_page_config(redis_status, mongo_status)

# 系统运行信息
logger.info("Dashboard启动完成")


# 添加全局异常处理
def handle_global_exception(e):
    handle_exception(e, logger, additional_context={"action": "Dashboard运行", "timestamp": datetime.now().isoformat()})
    st.error(f"应用运行过程中发生未处理异常: {e!s}")
    st.stop()


# 注册全局异常处理
st.exception = handle_global_exception

# 保持应用运行
if __name__ == "__main__":
    # 这个文件是Streamlit应用的入口点，Streamlit会自动运行它
    pass
