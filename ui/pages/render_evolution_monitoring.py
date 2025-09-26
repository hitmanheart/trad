"""
进化监控页面渲染函数

提供与PageFactory兼容的渲染函数接口
"""

import logging

from ui.pages.evolution_monitoring_page import EvolutionMonitoringPage
from utils.error_handler import error_handler

logger = logging.getLogger(__name__)


@error_handler
def render_evolution_monitoring() -> None:
    """渲染进化监控页面
    
    与PageFactory兼容的渲染函数接口
    """
    try:
        # 创建页面实例并渲染
        page = EvolutionMonitoringPage()
        page.render()
        
    except Exception as e:
        logger.error(f"渲染进化监控页面失败: {e}")
        raise