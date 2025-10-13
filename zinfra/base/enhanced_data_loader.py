"""增强数据加载器基类
提供缓存, 重试, 数据验证等增强功能的数据加载器基础类。
注意: 此类已被BaseDataLoader取代, 保留用于向后兼容
"""

from typing import Any

try:
    import pandas as pd
    PANDAS_AVAILABLE = True
except ImportError:
    PANDAS_AVAILABLE = False
    pd = None

# 导入新的基础数据加载器
from .base_data_loader import BaseDataLoader


class EnhancedDataLoader(BaseDataLoader):
    """增强的数据加载器基础类

    注意: 此类已被BaseDataLoader取代, 保留用于向后兼容.
    新代码应直接使用BaseDataLoader.

    提供统一的数据加载接口, 缓存机制和错误处理.
    所有数据加载器都应该继承此类以减少重复代码.
    """

    def __init__(self, config: dict[str, Any] | None = None, **kwargs):
        """初始化增强数据加载器

        Args:
            config: 配置字典
            **kwargs: 其他初始化参数

        """
        # 发出弃用警告
        import warnings
        warnings.warn(
            "EnhancedDataLoader已弃用, 请使用BaseDataLoader",
            DeprecationWarning,
            stacklevel=2,
        )
        super().__init__(config, **kwargs)

    # 向后兼容的别名方法, 直接调用父类实现
    def load_data(
        self,
        symbol: str,
        start_date: str | None = None,
        end_date: str | None = None,
        **kwargs,
    ) -> Any:  # 使用Any而不是pd.DataFrame，因为pandas可能不可用
        """统一的数据加载接口（向后兼容性）

        Args:
            symbol: 数据标识符（如股票代码）
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            加载的数据DataFrame

        """
        return super().load_data(symbol, start_date, end_date, **kwargs)
