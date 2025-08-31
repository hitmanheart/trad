"""
新闻加载器模块

提供从不同数据源获取新闻数据的功能
"""

from .akshare_news_loader import AkShareNewsLoader
from .baidu_economic_loader import BaiduEconomicLoader
from .cls_xinhua_loader import CLSXinhuaNewsLoader
from .eastmoney_news_loader import EastMoneyNewsLoader
from .nbs_news_loader import NBSNewsLoader
from .reliable_news_loader import ReliableNewsLoader

__all__ = [
    "AkShareNewsLoader",
    "BaiduEconomicLoader",
    "CLSXinhuaNewsLoader",
    "EastMoneyNewsLoader",
    "NBSNewsLoader",
    "ReliableNewsLoader",
]
