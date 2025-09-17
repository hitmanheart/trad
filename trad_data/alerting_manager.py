"""
告警管理器模块
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)


class AlertingManager:
    """告警管理器"""

    def __init__(self):
        """初始化告警管理器"""
        self.alerts: dict[str, dict[str, Any]] = {}

    def add_alert(self, symbol: str, alert_type: str, threshold: float, message: str) -> None:
        """添加告警"""
        if symbol not in self.alerts:
            self.alerts[symbol] = {}

        self.alerts[symbol][alert_type] = {
            "threshold": threshold,
            "message": message,
            "triggered": False,
        }

    def check_alerts(self, symbol: str, current_value: float) -> list[str]:
        """检查告警"""
        triggered = []

        if symbol in self.alerts:
            for alert_type, alert_info in self.alerts[symbol].items():
                if current_value >= alert_info["threshold"] and not alert_info["triggered"]:
                    triggered.append(alert_info["message"])
                    self.alerts[symbol][alert_type]["triggered"] = True

        return triggered


# 创建全局告警管理器实例
alerting_manager = AlertingManager()
