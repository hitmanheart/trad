"""数据更新通知器
用于发布数据更新事件的组件.
"""

from typing import Any

from zinfra.logging import get_logger
from zservices.events.event_publisher import EventPublisher
from zservices.events.event_types import EventType


class DataUpdateNotifier:
    """数据更新通知器
    负责发布数据更新事件的组件.
    """

    def __init__(self, source: str = "unknown") -> None:
        """初始化数据更新通知器
        Args:
            source: 事件来源标识
        """
        self._publisher = EventPublisher()
        self._source = source
        self.logger = get_logger(__name__)

    def notify_data_updated(
        self,
        data_type: str,
        symbols: list[str] | None = None,
        trace_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """通知数据已更新
        Args:
            data_type: 数据类型 (stock, index, etc.)
            symbols: 更新的股票列表
            trace_id: 跟踪ID，用于审计追踪
            metadata: 额外数据
        """
        event_data = {
            "data_type": data_type,
            "symbols": symbols or [],
            "symbol_count": len(symbols) if symbols else 0,
            "source": self._source,
            "metadata": metadata or {},
        }

        self.logger.info(
            "发布数据更新事件: data_type=%s, symbols_count=%s, trace_id=%s",
            data_type,
            len(symbols) if symbols else 0,
            trace_id,
        )

        self._publisher.publish_event(
            event_type=EventType.DATA_UPDATED,
            data=event_data,
            trace_id=trace_id,
        )


# 全局实例工厂函数
def get_data_update_notifier(source: str = "unified_data_downloader") -> DataUpdateNotifier:
    """获取数据更新通知器实例
    Args:
        source: 事件来源标识

    Returns:
        DataUpdateNotifier实例

    """
    return DataUpdateNotifier(source=source)
