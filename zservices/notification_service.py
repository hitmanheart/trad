"""NotificationService - 通知服务

职责：
- 接收系统各模块的通知请求
- 支持多种通知渠道（日志、邮件、钉钉、微信等）
- 特别处理OpponentAnalyzer的风险预警通知
"""

import logging
from datetime import datetime

logger = logging.getLogger(__name__)


class NotificationService:
    """通知服务

    提供统一的通知接口，支持多种通知渠道
    """

    def __init__(self, opponent_analyzer=None):
        """初始化通知服务

        Args:
            opponent_analyzer: OpponentAnalyzer实例（可选，支持依赖注入）
        """
        self.opponent_analyzer = opponent_analyzer

        # 通知历史记录
        self.notification_history: list[dict] = []

        # 配置（简化版）
        self.config = {
            "enable_log": True,  # 启用日志通知
            "enable_email": False,  # 启用邮件通知（未实现）
            "enable_dingtalk": False,  # 启用钉钉通知（未实现）
            "enable_wechat": False,  # 启用微信通知（未实现）
        }

        logger.info("NotificationService初始化完成")

    def set_opponent_analyzer(self, opponent_analyzer):
        """设置OpponentAnalyzer实例（依赖注入）

        Args:
            opponent_analyzer: OpponentAnalyzer实例
        """
        self.opponent_analyzer = opponent_analyzer
        logger.info("OpponentAnalyzer已注入到NotificationService")

    def send_opponent_risk_alert(self, symbol: str, risk_alert: dict | None = None) -> bool:
        """发送OpponentAnalyzer风险预警通知

        Args:
            symbol: 股票代码
            risk_alert: 风险预警字典（来自OpponentAnalyzer.business_suggestions.risk_alert）
                如果为None，则尝试从OpponentAnalyzer获取

        Returns:
            是否发送成功
        """
        # 如果未提供risk_alert，尝试从OpponentAnalyzer获取
        if risk_alert is None and self.opponent_analyzer:
            try:
                analysis = self.opponent_analyzer.analyze(symbol, check_position=True)
                if analysis["analysis_status"] == "success":
                    suggestions = analysis.get("business_suggestions")
                    if suggestions:
                        risk_alert = suggestions.get("risk_alert")
            except Exception as e:
                logger.error(f"[{symbol}] 获取OpponentAnalyzer分析失败: {e}")
                return False

        # 无风险预警，不发送通知
        if not risk_alert:
            logger.debug(f"[{symbol}] 无风险预警，不发送通知")
            return False

        level = risk_alert.get("level", "info")
        message = risk_alert.get("message", "")
        recommended_action = risk_alert.get("recommended_action", "")
        current_position = risk_alert.get("current_position", 0.0)

        # 构建通知内容
        notification = {
            "timestamp": datetime.now().isoformat(),
            "source": "OpponentAnalyzer",
            "symbol": symbol,
            "level": level,
            "title": f"【{level.upper()}】对手盘风险预警 - {symbol}",
            "message": message,
            "details": {
                "recommended_action": recommended_action,
                "current_position": current_position,
                "risk_alert": risk_alert,
            },
        }

        # 根据风险等级选择通知方式
        success = False

        if level == "critical":
            # 严重风险：所有通知渠道
            success = self._send_critical_notification(notification)
        elif level == "warning":
            # 警告风险：日志 + 邮件（如启用）
            success = self._send_warning_notification(notification)
        else:
            # 信息通知：仅日志
            success = self._send_info_notification(notification)

        # 记录通知历史
        if success:
            self.notification_history.append(notification)
            # 只保留最近100条通知
            if len(self.notification_history) > 100:
                self.notification_history = self.notification_history[-100:]

        return success

    def _send_critical_notification(self, notification: dict) -> bool:
        """发送严重风险通知（所有渠道）

        Args:
            notification: 通知内容

        Returns:
            是否发送成功
        """
        symbol = notification["symbol"]
        message = notification["message"]
        recommended_action = notification["details"]["recommended_action"]

        # 日志通知
        logger.critical(
            f"🔴 【严重风险预警】{symbol}\n   消息：{message}\n   建议：{recommended_action}"
        )

        # TODO: 邮件通知
        if self.config.get("enable_email"):
            self._send_email(notification)

        # TODO: 钉钉通知
        if self.config.get("enable_dingtalk"):
            self._send_dingtalk(notification)

        # TODO: 微信通知
        if self.config.get("enable_wechat"):
            self._send_wechat(notification)

        return True

    def _send_warning_notification(self, notification: dict) -> bool:
        """发送警告通知（日志 + 邮件）

        Args:
            notification: 通知内容

        Returns:
            是否发送成功
        """
        symbol = notification["symbol"]
        message = notification["message"]
        recommended_action = notification["details"]["recommended_action"]

        # 日志通知
        logger.warning(
            f"🟡 【风险预警】{symbol}\n   消息：{message}\n   建议：{recommended_action}"
        )

        # TODO: 邮件通知
        if self.config.get("enable_email"):
            self._send_email(notification)

        return True

    def _send_info_notification(self, notification: dict) -> bool:
        """发送信息通知（仅日志）

        Args:
            notification: 通知内容

        Returns:
            是否发送成功
        """
        symbol = notification["symbol"]
        message = notification["message"]

        # 日志通知
        logger.info(f"ℹ️ 【风险提示】{symbol}\n   消息：{message}")

        return True

    def _send_email(self, notification: dict) -> bool:
        """发送邮件通知（占位符）

        Args:
            notification: 通知内容

        Returns:
            是否发送成功
        """
        # TODO: 实现邮件发送逻辑
        logger.debug(f"邮件通知（未实现）: {notification['title']}")
        return False

    def _send_dingtalk(self, notification: dict) -> bool:
        """发送钉钉通知（占位符）

        Args:
            notification: 通知内容

        Returns:
            是否发送成功
        """
        # TODO: 实现钉钉机器人通知逻辑
        logger.debug(f"钉钉通知（未实现）: {notification['title']}")
        return False

    def _send_wechat(self, notification: dict) -> bool:
        """发送微信通知（占位符）

        Args:
            notification: 通知内容

        Returns:
            是否发送成功
        """
        # TODO: 实现微信公众号/企业微信通知逻辑
        logger.debug(f"微信通知（未实现）: {notification['title']}")
        return False

    def get_notification_history(self, limit: int = 20) -> list[dict]:
        """获取通知历史

        Args:
            limit: 返回的通知数量限制

        Returns:
            通知历史列表
        """
        return self.notification_history[-limit:]

    def clear_history(self):
        """清空通知历史"""
        self.notification_history.clear()
        logger.info("通知历史已清空")


# 全局实例（单例模式）
_notification_service_instance = None


def get_notification_service(opponent_analyzer=None) -> NotificationService:
    """获取全局NotificationService实例

    Args:
        opponent_analyzer: OpponentAnalyzer实例（可选）

    Returns:
        NotificationService实例
    """
    global _notification_service_instance
    if _notification_service_instance is None:
        _notification_service_instance = NotificationService(opponent_analyzer)
    elif opponent_analyzer and _notification_service_instance.opponent_analyzer is None:
        _notification_service_instance.set_opponent_analyzer(opponent_analyzer)
    return _notification_service_instance


def reset_notification_service():
    """重置全局实例（测试用）"""
    global _notification_service_instance
    _notification_service_instance = None
