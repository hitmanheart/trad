"""刷新管理器接口定义
定义统一的刷新管理器接口，整合现有的SmartRefreshManager和UIRefreshManager功能。
"""

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

JsonDict = dict[str, object]


class RefreshTrigger(Enum):
    """刷新触发器类型"""

    MANUAL = "manual"  # 手动触发
    TIME_BASED = "time_based"  # 基于时间
    DATA_CHANGE = "data_change"  # 数据变化
    USER_ACTION = "user_action"  # 用户操作
    SYSTEM_EVENT = "system_event"  # 系统事件


@dataclass
class RefreshCondition:
    """刷新条件"""

    trigger: RefreshTrigger
    min_interval: float = 1.0  # 最小刷新间隔(秒)
    max_interval: float = 60.0  # 最大刷新间隔(秒)
    condition_func: Callable[[], bool] | None = None  # 条件函数
    priority: int = 1  # 优先级(1-10)


class IRefreshManager(ABC):
    """刷新管理器接口"""

    @abstractmethod
    def register_component(
        self,
        component_id: str,
        refresh_func: Callable[..., object],
        conditions: list[RefreshCondition],
    ) -> None:
        """注册需要刷新的组件

        Args:
            component_id: 组件ID
            refresh_func: 刷新函数
            conditions: 刷新条件列表

        """

    @abstractmethod
    def unregister_component(self, component_id: str) -> None:
        """注销组件"""

    @abstractmethod
    def should_refresh(self, component_id: str, trigger: RefreshTrigger) -> bool:
        """判断是否应该刷新

        Args:
            component_id: 组件ID
            trigger: 触发器类型

        Returns:
            是否应该刷新

        """

    @abstractmethod
    def refresh_component(self, component_id: str, force: bool = False) -> bool:
        """刷新指定组件

        Args:
            component_id: 组件ID
            force: 是否强制刷新

        Returns:
            是否成功刷新

        """

    @abstractmethod
    def refresh_all(self, trigger: RefreshTrigger = RefreshTrigger.MANUAL) -> dict[str, bool]:
        """刷新所有组件

        Args:
            trigger: 触发器类型

        Returns:
            各组件刷新结果

        """

    @abstractmethod
    def set_global_refresh_interval(self, min_interval: float, max_interval: float) -> None:
        """设置全局刷新间隔"""

    @abstractmethod
    def get_refresh_status(self, component_id: str | None = None) -> JsonDict:
        """获取刷新状态"""

    @abstractmethod
    def pause_refresh(self, component_id: str | None = None) -> None:
        """暂停刷新"""

    @abstractmethod
    def resume_refresh(self, component_id: str | None = None) -> None:
        """恢复刷新"""

    @abstractmethod
    def clear_refresh_history(self, component_id: str | None = None) -> None:
        """清除刷新历史"""
