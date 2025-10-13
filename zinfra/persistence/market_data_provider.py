import pandas as pd

from news.entity_relation_extractor import EntityRelationExtractor
from news.loaders.eastmoney_news_loader import EastMoneyNewsLoader
from zinfra.persistence.unified_data_manager import get_unified_data_manager
from zservices.market_env.market_env_factory import MarketEnvJudge


class MarketDataProvider:
    """市场数据提供者，包括K线和市场环境数据
    """

    def __init__(self, data_manager=None):
        # 如果没有提供data_manager，使用统一数据管理器
        if data_manager is None:
            self.data_manager = get_unified_data_manager()
        else:
            self.data_manager = data_manager

        # 初始化MarketEnvJudge实例
        news_loader = EastMoneyNewsLoader()
        entity_extractor = EntityRelationExtractor()
        self.market_env_judge = MarketEnvJudge(news_loader, entity_extractor)

    def get_all_data(self, symbols, start_date, end_date):
        """获取指定代码和时间范围内的K线数据
        这是一个代理方法，调用内部DataManager
        """
        return self.data_manager.get_stock_pool_data(symbols, start_date, end_date)

    def get_market_env_history(self, start_date: str, end_date: str) -> pd.DataFrame:
        """获取指定时间范围内的市场环境历史数据
        
        Args:
            start_date: 开始日期
            end_date: 结束日期
            
        Returns:
            一个包含市场环境数据的DataFrame

        """
        # 目前返回一个空DataFrame作为占位
        return pd.DataFrame()
