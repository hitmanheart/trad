"""数据更新通知�?""

import logging
from typing import Any

from zservices.orchestration.events.event_publisher import EventPublisher

from zservices.orchestration.events.event_types import EventType


class DataUpdateNotifier:
    """数据更新通知�?""

    def __init__(self, source: str = "unknown") -> None:
        """初始化数据更新通知�?
        Args:
            source: 事件来源标识
        """
        self._publisher = EventPublisher()
        self._source = source
        self.logger = logging.getLogger(__name__)

    def notify_data_updated(
        self,
        data_type: str,
        symbols: list[str] | None = None,
        trace_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """通知数据已更�?
        Args:
            data_type: 数据类型 (stock, index, etc.)
            symbols: 更新的股票列�?            trace_id: 跟踪ID,用于审计
            metadata:  外部数据
        """
        event_data = {
            "data_type": data_type,
            "symbols": symbols or [],
            "symbol_count": len(symbols) if symbols else 0,
            "source": self._source,
            "metadata": metadata or {},
        }
        self.logger.info(
            f"发布数据更新事件: data_type={data_type}, "
            f"symbols_count={len(symbols) if symbols else 0}, "
            f"trace_id={trace_id}",
        )
        self._publisher.publish_event(
            event_type=EventType.DATA_UPDATED,
            data=event_data,
            trace_id=trace_id,
        )


# 全局实例工厂函数
def get_data_update_notifier(source: str = "unified_data_downloader") -> DataUpdateNotifier:
    """获取数据更新通知器实�?
    Args:
        source: 事件来源标识

    Returns:
        DataUpdateNotifier实例
    """
    return DataUpdateNotifier(source=source)
