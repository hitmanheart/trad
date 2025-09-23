"""
Base Adapter for Persistence Layer
定义持久化层的统一接口规范
"""

import logging
from abc import ABC, abstractmethod
from typing import Any

logger = logging.getLogger(__name__)


class BaseAdapter(ABC):
    """
    持久化适配器基类，定义统一的持久化接口
    """

    @abstractmethod
    def save_monitoring_data(self, generation: int, metrics: dict[str, dict[str, Any]]) -> None:
        """
        保存监控数据

        Args:
            generation: 代数
            metrics: 监控指标数据
        """
        pass

    @abstractmethod
    def save_generation_results(self, generation_data: dict[str, Any]) -> str:
        """
        保存单代进化结果

        Args:
            generation_data: 包含代数、最佳策略和种群数据的字典

        Returns:
            str: 保存记录的唯一标识符
        """
        pass

    @abstractmethod
    def get_monitoring_history(
        self,
        trader_type: str | None = None,
        start_generation: int | None = None,
        end_generation: int | None = None,
    ) -> list[dict[str, Any]]:
        """
        获取监控历史数据

        Args:
            trader_type: 交易者类型过滤
            start_generation: 起始代数
            end_generation: 结束代数

        Returns:
            List[Dict[str, Any]]: 监控历史数据列表
        """
        pass

    @abstractmethod
    def get_generation_results(
        self, generation: int | None = None, limit: int | None = None
    ) -> list[dict[str, Any]]:
        """
        获取进化结果数据

        Args:
            generation: 指定代数，None表示获取所有
            limit: 限制返回数量

        Returns:
            List[Dict[str, Any]]: 进化结果数据列表
        """
        pass

    @abstractmethod
    def close(self) -> None:
        """
        关闭连接，释放资源
        """
        pass

    def __enter__(self):
        """上下文管理器入口"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """上下文管理器出口"""
        self.close()
