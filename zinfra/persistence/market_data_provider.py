import pandas as pd

from zinfra.persistence.unified_data_manager import get_unified_data_manager

# 延迟导入避免循环依赖
# from zservices.market_env.market_env_factory import MarketEnvJudge


class MarketDataProvider:
    """市场数据提供者，包括K线和市场环境数据
    """

    def __init__(self, data_manager=None):
        # 如果没有提供data_manager，使用统一数据管理器
        if data_manager is None:
            self.data_manager = get_unified_data_manager()
        else:
            self.data_manager = data_manager

        # 初始化MarketEnvJudge实例，使用服务注册机制
        self.market_env_judge = self._create_market_env_judge()

    def _create_market_env_judge(self):
        """创建市场环境判断器实例，使用服务注册机制避免循环依赖"""
        try:
            from share.di import get_global_registry
            registry = get_global_registry()
            market_judge_service = registry.get_service("market_env_judge_service")
            if market_judge_service:
                return market_judge_service
        except Exception as e:
            self.logger.warning(f"无法获取MarketEnvJudge服务: {e}")

        return None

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
