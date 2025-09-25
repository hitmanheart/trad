"""增强数据加载器基类

提供缓存、重试、数据验证等增强功能的数据加载器基类
注意：此类已被BaseDataLoader替代，保留用于向后兼容
"""

from abc import ABC
from typing import Any, Dict, Optional

import pandas as pd

# 导入新的基础数据加载器
try:
    from core.base.base_data_loader import BaseDataLoader
except ImportError:
    # 向后兼容：如果新基类不存在，使用统一基础管理器
    from core.base.unified_base_manager import UnifiedBaseManager
    
    class BaseDataLoader(UnifiedBaseManager, ABC):
        pass


class EnhancedDataLoader(BaseDataLoader):
    """增强的数据加载器基类
    
    注意：此类已被BaseDataLoader替代，保留用于向后兼容。
    新代码应直接使用BaseDataLoader。
    
    提供统一的数据加载接口、缓存机制和错误处理。
    所有数据加载器都应该继承此类以减少重复代码。
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None, **kwargs):
        """初始化增强数据加载器
        
        Args:
            config: 配置字典
            **kwargs: 其他初始化参数
        """
        # 发出弃用警告
        import warnings
        warnings.warn(
            "EnhancedDataLoader已弃用，请使用BaseDataLoader",
            DeprecationWarning,
            stacklevel=2
        )
        
        super().__init__(config, **kwargs)

    # 向后兼容的别名方法，直接调用父类实现
    def load_data(
        self,
        symbol: str,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        **kwargs
    ) -> Optional[pd.DataFrame]:
        """统一的数据加载接口（向后兼容）
        
        Args:
            symbol: 数据标识符（如股票代码）
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数
            
        Returns:
            加载的数据DataFrame
        """
        return super().load_data(symbol, start_date, end_date, **kwargs)

    def get_data(self, *args, **kwargs) -> Optional[pd.DataFrame]:
        """get_data的别名方法，保持向后兼容性"""
        return self.load_data(*args, **kwargs)

    def fetch_data(self, *args, **kwargs) -> Optional[pd.DataFrame]:
        """fetch_data的别名方法，保持向后兼容性"""
        return self.load_data(*args, **kwargs)

    # _load_from_source 方法已在BaseDataLoader中定义，无需重复

    # 缓存相关方法已在BaseDataLoader中实现，无需重复

    # 缓存操作方法已在BaseDataLoader中实现，无需重复

    # 数据验证和缓存管理方法已在BaseDataLoader中实现，无需重复

    def __repr__(self) -> str:
        """返回数据加载器的字符串表示（向后兼容）"""
        return super().__repr__()
