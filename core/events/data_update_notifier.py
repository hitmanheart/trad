"""数据更新通知器模块

基于现有事件驱动架构实现数据更新通知功能。
复用core.event_driven_architecture的EventBus和EventPublisher。
移至events包避免循环依赖和pandas依赖问题。
"""

import logging
from typing import Any

from core.event_driven_architecture import EventPublisher, EventType, event_bus


class DataUpdateNotifier:
    """数据更新通知器

    功能：
    1. 发布数据更新事件
    2. 支持按数据类型和标的分类通知
    3. 集成审计日志和追踪ID
    """

    def __init__(self, source: str = "unified_data_downloader"):
        self.logger = logging.getLogger(__name__)
        self._publisher = EventPublisher(event_bus, source)
        self._source = source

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
            symbols: 更新的标的列表
            trace_id: 追踪ID，用于审计链路
            metadata: 额外元数据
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
            f"trace_id={trace_id}"
        )

        self._publisher.publish_event(
            event_type=EventType.DATA_UPDATED, data=event_data, trace_id=trace_id
        )


# 全局实例工厂函数
def get_data_update_notifier(source: str = "unified_data_downloader") -> DataUpdateNotifier:
    """获取数据更新通知器实例

    Args:
        source: 事件源标识

    Returns:
        DataUpdateNotifier实例
    """
    return DataUpdateNotifier(source=source)
