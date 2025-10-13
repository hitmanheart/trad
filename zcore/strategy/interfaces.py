#!/usr/bin/env python3
"""策略接口定义

定义策略相关的抽象接口，包括策略、策略管理器和策略注册表接口
"""

from abc import ABC, abstractmethod
from typing import Any

from .models import StrategyConfig, StrategyMetadata, StrategyResult, StrategyStatus


class IStrategy(ABC):
    """策略接口"""

    @abstractmethod
    def execute(self, data: Any, **kwargs) -> StrategyResult:
        """执行策略

        Args:
            data: 输入数据
            **kwargs: 额外参数
        Returns:
            StrategyResult: 策略执行结果

        """

    @property
    @abstractmethod
    def name(self) -> str:
        """策略名称"""

    @property
    @abstractmethod
    def version(self) -> str:
        """策略版本"""


class IStrategyManager(ABC):
    """策略管理器接口"""

    @abstractmethod
    def register_strategy(
        self,
        strategy_id: str,
        strategy: IStrategy,
        config: StrategyConfig | None = None,
    ) -> bool:
        """注册策略"""

    @abstractmethod
    def unregister_strategy(self, strategy_id: str) -> bool:
        """注销策略"""

    @abstractmethod
    def get_strategy(self, strategy_id: str) -> IStrategy | None:
        """获取策略实例"""

    @abstractmethod
    def list_strategies(self) -> list[str]:
        """列出所有策略ID"""

    @abstractmethod
    def execute_strategy(self, strategy_id: str, data: Any, **kwargs) -> StrategyResult:
        """执行策略"""

    @abstractmethod
    def get_strategy_status(self, strategy_id: str) -> StrategyStatus | None:
        """获取策略状态"""

    @abstractmethod
    def get_strategy_metadata(self, strategy_id: str) -> StrategyMetadata | None:
        """获取策略元数据"""


class IStrategyRegistry(ABC):
    """策略注册表接口"""

    @abstractmethod
    def register_strategy(
        self,
        strategy_id: str,
        strategy: IStrategy,
        metadata: StrategyMetadata | None = None,
        config: StrategyConfig | None = None,
    ) -> bool:
        """注册策略"""

    @abstractmethod
    def unregister_strategy(self, strategy_id: str) -> bool:
        """注销策略"""

    @abstractmethod
    def get_strategy(self, strategy_id: str) -> IStrategy | None:
        """获取策略实例"""

    @abstractmethod
    def list_strategies(self, status: StrategyStatus | None = None,
                       category: str | None = None,
                       tag: str | None = None) -> list[str]:
        """列出策略ID"""

    @abstractmethod
    def get_strategy_metadata(self, strategy_id: str) -> StrategyMetadata | None:
        """获取策略元数据"""
