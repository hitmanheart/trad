"""NotificationService - 通知服务

职责：
- 接收系统各模块的通知请求
- 支持多种通知渠道（日志、邮件、钉钉、微信等）
"""


from collections.abc import Callable
from threading import RLock

from zinfra.logging import get_logger

logger = get_logger(__name__)

_NOTIFICATION_SERVICE_LOCK = RLock()
_configured_notification_service_provider: "Callable[[], NotificationService] | None" = None


class NotificationService:
    """通知服务

    提供统一的通知接口，支持多种通知渠道
    """

    def __init__(self) -> None:
        """初始化通知服务"""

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
            "🔴 【严重风险预警】%s\n   消息：%s\n   建议：%s",
            symbol,
            message,
            recommended_action,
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
            "🟡 【风险预警】%s\n   消息：%s\n   建议：%s",
            symbol,
            message,
            recommended_action,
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
        logger.info("ℹ️ 【风险提示】%s\n   消息：%s", symbol, message)

        return True

    def _send_email(self, notification: dict) -> bool:
        """发送邮件通知（占位符）

        Args:
            notification: 通知内容

        Returns:
            是否发送成功
        """
        # TODO: 实现邮件发送逻辑
        logger.debug("邮件通知（未实现）: %s", notification["title"])
        return False

    def _send_dingtalk(self, notification: dict) -> bool:
        """发送钉钉通知（占位符）

        Args:
            notification: 通知内容

        Returns:
            是否发送成功
        """
        # TODO: 实现钉钉机器人通知逻辑
        logger.debug("钉钉通知（未实现）: %s", notification["title"])
        return False

    def _send_wechat(self, notification: dict) -> bool:
        """发送微信通知（占位符）

        Args:
            notification: 通知内容

        Returns:
            是否发送成功
        """
        # TODO: 实现微信公众号/企业微信通知逻辑
        logger.debug("微信通知（未实现）: %s", notification["title"])
        return False

    def get_notification_history(self, limit: int = 20) -> list[dict]:
        """获取通知历史

        Args:
            limit: 返回的通知数量限制

        Returns:
            通知历史列表
        """
        return self.notification_history[-limit:]

    def clear_history(self) -> None:
        """清空通知历史"""
        self.notification_history.clear()
        logger.info("通知历史已清空")


def configure_notification_service(provider: Callable[[], NotificationService]) -> None:
    """由组合根配置 Container 所有的 NotificationService provider。"""
    global _configured_notification_service_provider

    with _NOTIFICATION_SERVICE_LOCK:
        _configured_notification_service_provider = provider


def clear_configured_notification_service_for_tests() -> None:
    """仅供测试隔离 compatibility facade。"""
    global _configured_notification_service_provider

    with _NOTIFICATION_SERVICE_LOCK:
        _configured_notification_service_provider = None


def get_notification_service() -> NotificationService:
    """返回由组合根配置的通知服务，不再模块内构造。

    Returns:
        NotificationService实例
    """
    with _NOTIFICATION_SERVICE_LOCK:
        provider = _configured_notification_service_provider
    if provider is not None:
        return provider()
    raise RuntimeError(
        "NotificationService 尚未由组合根配置；请先调用 "
        "bootstrap_app_services.register_di_lifecycle_services()"
    )


def reset_notification_service() -> None:
    """重置 compatibility facade，仅供测试隔离。"""
    clear_configured_notification_service_for_tests()
