"""基础数据加载器抽象类

提供缓存、重试、数据验证等功能的数据加载器基类
所有数据加载器都应该继承此类以减少重复代码
"""

from abc import ABC, abstractmethod
from typing import Any

try:
    import pandas as pd
    PANDAS_AVAILABLE = True
except ImportError:
    PANDAS_AVAILABLE = False
    pd = None

from zinfra.base.unified_base_manager import UnifiedBaseManager


class BaseDataLoader(UnifiedBaseManager, ABC):
    """基础数据加载器抽象类

    提供统一的数据加载接口、缓存机制和错误处理
    所有数据加载器都应该继承此类以减少重复代码
    """

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        manager_name: str = "base_data_loader",
        **kwargs,
    ):
        """初始化基础数据加载器
        Args:
            config: 配置字典
            manager_name: 管理器名称
            **kwargs: 其他初始化参数
        """
        super().__init__(manager_name, config, **kwargs)

    @abstractmethod
    def _load_from_source(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> Any:  # 使用Any而不是pd.DataFrame，因为pandas可能不可用
        """从数据源加载数据的抽象方法
        子类必须实现此方法来定义具体的数据加载逻辑

        Args:
            symbol: 数据标识符（如股票代码）
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            加载的数据DataFrame

        Raises:
            NotImplementedError: 子类未实现此方法

        """
        raise NotImplementedError("子类必须实现_load_from_source方法")

    def load_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> Any:  # 使用Any而不是pd.DataFrame，因为pandas可能不可用
        """统一的数据加载接口
        提供缓存、重试、验证等增强功能

        Args:
            symbol: 数据标识符（如股票代码）
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            加载的数据DataFrame，失败时返回None

        """
        try:
            # 调用子类实现的具体加载逻辑
            data = self._load_from_source(symbol, start_date, end_date, **kwargs)

            # 数据验证
            if data is not None:
                # 如果pandas可用且data是DataFrame，检查是否为空
                if PANDAS_AVAILABLE and pd is not None and hasattr(data, "empty"):
                    if not data.empty:
                        return data
                    self.logger.warning(f"加载的数据为空: symbol={symbol}")
                    return None
                # 对于非DataFrame数据，简单检查是否为None
                return data
            self.logger.warning(f"加载的数据为空: symbol={symbol}")
            return None

        except Exception as e:
            self.logger.error(f"数据加载失败: symbol={symbol}, error={e}")
            return None

    def get_data(self, *args, **kwargs) -> Any:  # 使用Any而不是pd.DataFrame，因为pandas可能不可用
        """get_data的别名方法，保持向后兼容性"""
        return self.load_data(*args, **kwargs)

    def fetch_data(self, *args, **kwargs) -> Any:  # 使用Any而不是pd.DataFrame，因为pandas可能不可用
        """fetch_data的别名方法，保持向后兼容性"""
        return self.load_data(*args, **kwargs)

    def __repr__(self) -> str:
        """返回数据加载器的字符串表示"""
        return f"{self.__class__.__name__}(manager_name={self.manager_name})"

    def _get_default_config(self) -> dict:
        """获取默认配置"""
        return {
            "cache_enabled": True,
            "retry_attempts": 3,
            "timeout": 30,
            "validate_data": True,
        }
