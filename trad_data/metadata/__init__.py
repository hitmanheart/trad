"""元数据管理模块

提供统一的数据元信息管理功能，支持多种数据类型：
- 资金数据 (FundDataMetaManager)
- 股票数据 (StockDataMetaManager) - 待实现
- 新闻数据 (NewsDataMetaManager) - 待实现
- 政策数据 (PolicyDataMetaManager) - 待实现
"""

# 移除兼容性导入 - fund→fund_data迁移完成

from .data_meta_manager import DataMetaManager
from .fund_data_meta_manager import FundDataMetaManager
from .news_data_meta_manager import NewsDataMetaManager
from .policy_data_meta_manager import PolicyDataMetaManager
from .share_capital_data_meta_manager import ShareCapitalDataMetaManager
from .stock_data_meta_manager import StockDataMetaManager

__all__ = [
    "DataMetaManager",
    "FundDataMetaManager",
    "NewsDataMetaManager",
    "PolicyDataMetaManager",
    "ShareCapitalDataMetaManager",
    "StockDataMetaManager",
]

# 版本信息
__version__ = "1.0.0"

# 支持的数据类型 (移除fund旧键名支持)
SUPPORTED_DATA_TYPES = {
    "fund_data": FundDataMetaManager,  # 标准键名
    "stock": StockDataMetaManager,
    "news": NewsDataMetaManager,
    "policy": PolicyDataMetaManager,
}


def get_meta_manager(data_type: str, **kwargs) -> DataMetaManager:
    """获取指定数据类型的元数据管理器

    Args:
        data_type: 数据类型 ('fund_data', 'stock', 'news', 'policy')
        仅支持标准键名，不再兼容'fund'旧键名
        **kwargs: 传递给管理器的额外参数

    Returns:
        对应的元数据管理器实例

    Raises:
        ValueError: 不支持的数据类型

    """
    if data_type not in SUPPORTED_DATA_TYPES:
        raise ValueError(
            f"不支持的数据类型: {data_type}. "
            f"支持的类型: {list(SUPPORTED_DATA_TYPES.keys())}",
        )

    manager_class = SUPPORTED_DATA_TYPES[data_type]
    return manager_class(**kwargs)
