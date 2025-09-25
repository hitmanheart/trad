from typing import Dict, List

import pandas as pd

from core.unified_data_manager import get_enhanced_data_manager
from news.entity_relation_extractor import EntityRelationExtractor
from news.loaders.eastmoney_news_loader import EastMoneyNewsLoader
from strategies.market_env_judge import MarketEnvJudge


class MarketDataProvider:
    """
    提供市场数据，包括K线和市场环境。
    """

    def __init__(self, data_manager=None):
        # 如果没有提供data_manager，使用统一数据管理器
        if data_manager is None:
            self.data_manager = get_enhanced_data_manager()
        else:
            self.data_manager = data_manager
        
        # 创建MarketEnvJudge所需的依赖
        news_loader = EastMoneyNewsLoader()
        entity_extractor = EntityRelationExtractor()
        self.market_env_judge = MarketEnvJudge(news_loader, entity_extractor)

    def get_all_data(
        self, symbols: List[str], start_date: str = "2020-01-01", end_date: str = "2023-01-01"
    ) -> Dict[str, pd.DataFrame]:
        """
        获取指定代码和时间范围的所有K线数据。
        这是一个代理方法，调用内部的DataManager。
        """
        return self.data_manager.get_stock_pool_data(symbols, start_date, end_date)

    def get_market_env_history(self, start_date: str, end_date: str) -> pd.DataFrame:
        """
        获取指定时间范围内的市场环境历史数据。
        Args:
            start_date: 开始日期
            end_date: 结束日期
        Returns:
            一个包含市场环境数据的DataFrame。
        """
        # 目前返回一个空的DataFrame作为占位符
        return pd.DataFrame()
