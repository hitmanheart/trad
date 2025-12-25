"""新闻加载器模块

提供从不同数据源获取新闻数据的功能
"""


# 延迟导入以避免循环依赖
def get_akshare_news_loader():
    """延迟导入AkShareNewsLoader以避免循环依赖"""
    from .akshare_news_loader import AkShareNewsLoader

    return AkShareNewsLoader


def get_baidu_economic_loader():
    """延迟导入BaiduEconomicLoader以避免循环依赖"""
    from .baidu_economic_loader import BaiduEconomicLoader

    return BaiduEconomicLoader


def get_cls_xinhua_loader():
    """延迟导入CLSXinhuaNewsLoader以避免循环依赖"""
    from .cls_xinhua_loader import CLSXinhuaNewsLoader

    return CLSXinhuaNewsLoader


def get_eastmoney_news_loader():
    """延迟导入EastMoneyNewsLoader以避免循环依赖"""
    from .eastmoney_news_loader import EastMoneyNewsLoader

    return EastMoneyNewsLoader


def get_nbs_news_loader():
    """延迟导入NBSNewsLoader以避免循环依赖"""
    from .nbs_news_loader import NBSNewsLoader

    return NBSNewsLoader


def get_reliable_news_loader():
    """延迟导入ReliableNewsLoader以避免循环依赖"""
    from .reliable_news_loader import ReliableNewsLoader

    return ReliableNewsLoader


__all__ = [
    "get_akshare_news_loader",
    "get_baidu_economic_loader",
    "get_cls_xinhua_loader",
    "get_eastmoney_news_loader",
    "get_nbs_news_loader",
    "get_reliable_news_loader",
]
