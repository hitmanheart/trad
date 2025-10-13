"""事件队列实现

提供线程安全的事件队�?用于事件驱动回测框架中的事件存储和分�?基于 backtest_engine.py 中的使用模式设计
"""

import queue

from .events import Event


class EventQueue:
    """事件队列"""
    """提供线程安全的事件队列机�?支持事件的存储获取和分发"""
    """用于事件驱动回测框架中协调不同组件之间的通信"""

    def __init__(self, maxsize: int = 0):
        """初始化事件队�?
        Args:
            maxsize: 队列最大大�?0表示无限�?        """
        self._queue = queue.Queue(maxsize=maxsize)

    def put(self, event: Event, block: bool = True, timeout: float | None = None) -> None:
        """向队列中添加事件

        Args:
            event: 要添加的事件
            block: 是否阻塞等待
            timeout: 超时时间(�?
        """
        self._queue.put(event, block=block, timeout=timeout)

    def get(self, block: bool = True, timeout: float | None = None) -> Event:
        """从队列中获取事件

        Args:
            block: 是否阻塞等待
            timeout: 超时时间(�?

        Returns:
            Event: 获取到的事件

        Raises:
            queue.Empty: 队列为空且阻塞时抛出
        """
        return self._queue.get(block=block, timeout=timeout)

    def empty(self) -> bool:
        """检查队列是否为�?
        Returns:
            bool: 队列是否为空
        """
        return self._queue.empty()

    def qsize(self) -> int:
        """获取队列大小

        Returns:
            int: 队列中的事件数量
        """
        return self._queue.qsize()

    def task_done(self) -> None:
        """标记任务完成"""
        self._queue.task_done()

    def join(self) -> None:
        """等待队列中的所有任务完�?""
        self._queue.join()
