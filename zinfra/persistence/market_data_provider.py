import logging

import pandas as pd

from zinfra.persistence.unified_data_manager import get_unified_data_manager

# 延迟导入避免循环依赖


class MarketDataProvider:
    """市场数据提供者，包括K线和市场环境数据"""

    def __init__(self, data_manager=None):
        self.logger = logging.getLogger(__name__)

        # 如果没有提供data_manager，使用统一数据管理器
        if data_manager is None:
            self.data_manager = get_unified_data_manager()
        else:
            self.data_manager = data_manager

        # 初始化MarketEnvJudge实例，使用服务注册机制
        self.market_env_judge = self._create_market_env_judge()

    def _create_market_env_judge(self):
        """创建市场环境判断器实例。

        迁移说明：
        - 主 DI（SSOT）已收敛为 `zinfra.di.container.Container`；
        - share.di 逐步退役：zinfra.persistence 不再通过 share.di 全局注册表取服务。
        """
        try:
            from share.interfaces import IMarketEnvJudge
            from zinfra.di.container import Container

            return Container.get_instance().try_resolve(IMarketEnvJudge)
        except (ImportError, RuntimeError, TypeError, AttributeError, ValueError) as e:
            self.logger.warning("无法解析 IMarketEnvJudge: %s", e)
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
