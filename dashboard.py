import os
import sys

from datetime import datetime

import streamlit as st

from core.exceptions import handle_exception
from core.logging.log_config import get_logger
from quant_cli import QuantSystem
from services.service_health import wait_for_services
from ui.main_ui import MainUI

# HACK: Add project root to sys.path
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__)))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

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
config = quant_system.config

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
mongodb_host = config.get("mongodb", {}).get("host", "localhost")
mongodb_port = config.get("mongodb", {}).get("port", 27017)
mongodb_database = config.get("mongodb", {}).get("database", "trading_system")
mongodb_uri = f"mongodb://{mongodb_host}:{mongodb_port}/{mongodb_database}"
redis_host = config.get("redis", {}).get("host", "localhost")
redis_port = config.get("redis", {}).get("port", 6379)

# 检查服务健康状态

# 严格模式：Dashboard 必须依赖 MongoDB/Redis，服务未就绪则抛错并阻止继续渲染
redis_status, mongo_status = wait_for_services(mongodb_uri, redis_host, redis_port, strict_mode=True)

# 检查并初始化 session_state 属性，解决 pyright(reportAttributeAccessIssue)
if "selected_tab" not in st.session_state:
    st.session_state.selected_tab = "任务中心"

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
