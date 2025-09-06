import logging
import os

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Dict, Optional

import pandas as pd

from config.config_manager import ConfigManager
from trad_data.loader.data_loader import DataLoader

if TYPE_CHECKING:
    # Imports are now outside, but we keep the block for type checkers
    pass


# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


class StockPoolManager:
    """
    股票池管理器，负责筛选非垃圾股并维护股票池
    """

    def __init__(self, config_manager: "ConfigManager", data_cache: Optional[Any] = None):
        """
        初始化股票池管理器
        :param config_manager: 配置管理器实例
        :param data_cache: 数据缓存实例
        """
        is_test_env = os.getenv("TEST_ENV") == "1"
        if not isinstance(config_manager, ConfigManager):
            if is_test_env and hasattr(config_manager, "get_config"):
                logger.warning(
                    "config_manager is not a ConfigManager instance, but proceeding due to "
                    "test environment and duck typing."
                )
            else:
                raise TypeError(
                    "config_manager must be an instance of ConfigManager or a valid mock in test environment."
                )

        self.cm = config_manager
        self.data_cache = data_cache
        self.data_loader: Optional[DataLoader] = None

        # 从stock_pool配置节加载配置，如果不存在则使用默认值
        config = self.cm.get_config()
        self.config = config.get("stock_pool") or {
            # 垃圾股筛选参数
            "st_threshold": True,  # 排除ST/*ST股票
            "loss_threshold": 2,  # 排除连续亏损年数
            "float_cap_threshold": 12,  # 流通市值阈值(亿)
            "avg_volume_threshold": 5000,  # 日均成交额阈值(万元)
            "price_threshold": 1,  # 股价阈值(元)
            "delisting_risk": True,  # 排除有退市风险的股票
            # 股票池更新频率(天)
            "update_frequency": 30,
        }

        # 初始化数据缓存（统一配置）
        if self.data_cache:
            self.cache = self.data_cache
        else:
            from trad_data.data_cache import DataCache

            self.cache = DataCache.get_instance(config=self.cm.get_config())

        self.stock_pool = pd.DataFrame()
        self.last_update_date = None

    def set_data_loader(self, data_loader: "DataLoader"):
        """
        注入 DataLoader 实例
        :param data_loader: DataLoader实例
        """
        self.data_loader = data_loader

    def get_all_stocks(self) -> pd.DataFrame:
        """
        获取所有A股股票基本信息
        :return: 股票基本信息DataFrame
        """
        if not self.data_loader:
            logger.error("DataLoader未初始化，无法获取股票基本信息")
            return pd.DataFrame()

        try:
            logger.info("获取所有A股股票基本信息")
            stock_basic = self.data_loader.get_stock_basic()
            return stock_basic
        except Exception as e:
            logger.error(f"获取股票基本信息失败: {e}")
            return pd.DataFrame()

    def filter_junk_stocks(self, stocks: pd.DataFrame) -> pd.DataFrame:
        """
        筛选出非垃圾股
        :param stocks: 股票基本信息DataFrame
        :return: 筛选后的股票池DataFrame
        """
        if stocks.empty:
            logger.warning("没有股票数据可供筛选")
            return pd.DataFrame()

        logger.info(f"开始筛选垃圾股，初始股票数量: {len(stocks)}")
        filtered_stocks = stocks.copy()

        # 1. 排除ST/*ST股票
        if self.config.get("st_threshold"):
            if "is_st" in filtered_stocks.columns:
                filtered_stocks = filtered_stocks[filtered_stocks["is_st"] == 0]
            elif "name" in filtered_stocks.columns:
                st_count = filtered_stocks[filtered_stocks["name"].str.contains(r"ST|\*ST")].shape[0]
                filtered_stocks = filtered_stocks[~filtered_stocks["name"].str.contains(r"ST|\*ST")]
                logger.info(f"'is_st'字段缺失，已基于名称推断并过滤了 {st_count} 只ST/*ST股票")
            else:
                logger.warning("'is_st'和'name'字段均缺失，无法执行ST股过滤，将跳过此步骤")
            logger.info(f"排除ST/*ST股票后: {len(filtered_stocks)}")

        # 2. 排除连续亏损的股票
        loss_threshold = self.config.get("loss_threshold", 0)
        if loss_threshold > 0 and self.data_loader:
            logger.info(f"排除连续{loss_threshold}年亏损的股票")
            losing_stocks = []
            for symbol in filtered_stocks["symbol"]:
                try:
                    # 获取最近几年的财务数据
                    financial_data = self.data_loader.get_financial_reports(symbol, years=loss_threshold)
                    if len(financial_data) >= loss_threshold:
                        consecutive_losses = 0
                        for report in financial_data:
                            if report.get("net_profit", 0) < 0:
                                consecutive_losses += 1
                            else:
                                break
                        if consecutive_losses >= loss_threshold:
                            losing_stocks.append(symbol)
                except Exception as e:
                    logger.error(f"检查股票{symbol}连续亏损情况失败: {e}")
            filtered_stocks = filtered_stocks[~filtered_stocks["symbol"].isin(losing_stocks)]
            logger.info(f"排除连续亏损股票后: {len(filtered_stocks)}")

        # 3. 排除市值过小的股票
        float_cap_threshold = self.config.get("float_cap_threshold", 0)
        if float_cap_threshold > 0 and self.data_loader:
            logger.info(f"排除流通市值低于{float_cap_threshold}亿的股票")
            try:
                market_cap_data = self.data_loader.get_market_cap(list(filtered_stocks["symbol"]))
                if not market_cap_data.empty:
                    market_cap_data["circ_mv"] = market_cap_data["circ_mv"] / 10000  # 转换市值为亿元
                    valid_stocks = market_cap_data[market_cap_data["circ_mv"] >= float_cap_threshold]["symbol"].tolist()
                    filtered_stocks = filtered_stocks[filtered_stocks["symbol"].isin(valid_stocks)]
                    logger.info(f"排除小市值股票后: {len(filtered_stocks)}")
            except Exception as e:
                logger.error(f"获取市值数据失败: {e}")

        # 4. 排除日均成交额过低的股票
        avg_volume_threshold = self.config.get("avg_volume_threshold", 0)
        if avg_volume_threshold > 0 and self.data_loader:
            logger.info(f"排除日均成交额低于{avg_volume_threshold}万元的股票")
            low_volume_stocks = []
            end_date = datetime.now().strftime("%Y%m%d")
            start_date = (datetime.now() - timedelta(days=60)).strftime("%Y%m%d")
            for symbol in filtered_stocks["symbol"]:
                try:
                    daily_data = self.data_loader.get_daily_data(symbol, start_date, end_date)
                    if not daily_data.empty and daily_data["amount"].mean() < avg_volume_threshold:
                        low_volume_stocks.append(symbol)
                except Exception as e:
                    logger.error(f"计算股票{symbol}日均成交额失败: {e}")
            filtered_stocks = filtered_stocks[~filtered_stocks["symbol"].isin(low_volume_stocks)]
            logger.info(f"排除低成交额股票后: {len(filtered_stocks)}")

        # 5. 排除股价过低的股票
        price_threshold = self.config.get("price_threshold", 0)
        if price_threshold > 0 and self.data_loader:
            logger.info(f"排除股价低于{price_threshold}元的股票")
            low_price_stocks = []
            try:
                latest_prices = self.data_loader.get_latest_prices(list(filtered_stocks["symbol"]))
                if not latest_prices.empty:
                    low_price_stocks = latest_prices[latest_prices["close"] < price_threshold]["symbol"].tolist()
                    filtered_stocks = filtered_stocks[~filtered_stocks["symbol"].isin(low_price_stocks)]
                    logger.info(f"排除低价股后: {len(filtered_stocks)}")
            except Exception as e:
                logger.error(f"获取最新股价失败: {e}")

        # 6. 排除有退市风险的股票
        if self.config.get("delisting_risk"):
            # 简化处理，假设delist_date不为空的股票有退市风险
            if "delist_date" in filtered_stocks.columns:
                filtered_stocks = filtered_stocks[filtered_stocks["delist_date"].isnull()]
                logger.info(f"排除退市风险股票后: {len(filtered_stocks)}")

        logger.info(f"筛选完成，最终股票池数量: {len(filtered_stocks)}")
        return filtered_stocks

    def get_all_stocks_full(self) -> pd.DataFrame:
        """
        获取全量A股股票数据（不进行垃圾股过滤）
        用于新的下载逻辑，支持全量数据下载
        :return: 全量股票DataFrame
        """
        logger.info("获取全量A股股票数据")
        all_stocks = self.get_all_stocks()
        if all_stocks.empty:
            logger.error("无法获取股票基本信息")
            return pd.DataFrame()

        logger.info(f"获取到{len(all_stocks)}只A股股票")
        return all_stocks

    def apply_junk_filter(self, stocks: pd.DataFrame) -> pd.DataFrame:
        """
        对股票列表应用垃圾股过滤
        这是一个独立的过滤方法，可以在任何阶段调用
        :param stocks: 待过滤的股票DataFrame
        :return: 过滤后的股票DataFrame
        """
        if stocks.empty:
            return stocks

        logger.info(f"开始对{len(stocks)}只股票应用垃圾股过滤")
        filtered_stocks = self.filter_junk_stocks(stocks)
        logger.info(f"垃圾股过滤完成，剩余{len(filtered_stocks)}只股票")
        return filtered_stocks

    def build_stock_pool(self) -> pd.DataFrame:
        """
        构建股票池（保持向后兼容）
        :return: 股票池DataFrame
        """
        logger.info("开始构建股票池")
        all_stocks = self.get_all_stocks()
        if all_stocks.empty:
            logger.error("无法获取股票基本信息，股票池构建失败")
            return pd.DataFrame()

        self.stock_pool = self.filter_junk_stocks(all_stocks)
        self.last_update_date = datetime.now().strftime("%Y-%m-%d")

        # 缓存股票池
        if self.cache:
            self.cache.save_data("stock_pool", self.stock_pool)
        logger.info(f"股票池构建完成，包含{len(self.stock_pool)}只股票")
        return self.stock_pool

    def update_stock_pool(self) -> pd.DataFrame:
        """
        更新股票池
        :return: 更新后的股票池DataFrame
        """
        if self.last_update_date:
            last_update = datetime.strptime(self.last_update_date, "%Y-%m-%d")
            days_since_update = (datetime.now() - last_update).days
            if days_since_update < self.config.get("update_frequency", 30):
                logger.info(f"股票池无需更新，距离上次更新仅{days_since_update}天")
                return self.stock_pool

        logger.info("开始更新股票池")
        return self.build_stock_pool()

    def get_stock_pool(self) -> pd.DataFrame:
        """
        获取股票池
        :return: 股票池DataFrame
        """
        if self.stock_pool.empty:
            # 尝试从缓存加载
            if self.cache:
                try:
                    cached_pool = self.cache.load_data("stock_pool")
                    if cached_pool is not None and not cached_pool.empty:
                        self.stock_pool = cached_pool
                        logger.info(f"从缓存加载股票池，包含{len(self.stock_pool)}只股票")
                        # 简单的过期检查
                        # 注意：更复杂的逻辑可能需要检查缓存的元数据中的时间戳
                        return self.update_stock_pool()
                except Exception as e:
                    logger.error(f"从缓存加载股票池失败: {e}")

            # 如果缓存没有或加载失败，则构建
            return self.build_stock_pool()
        else:
            # 检查是否需要更新
            return self.update_stock_pool()

    def load_all_stocks_data(
        self, start_date: str, end_date: str, apply_filter: bool = False
    ) -> Dict[str, pd.DataFrame]:
        """
        加载全量或过滤后的股票数据
        :param start_date: 开始日期
        :param end_date: 结束日期
        :param apply_filter: 是否应用垃圾股过滤
        :return: 股票数据字典 {股票代码: 数据DataFrame}
        """
        # 获取股票列表
        if apply_filter:
            stocks = self.get_stock_pool()  # 使用过滤后的股票池
            logger.info(f"加载过滤后的股票池数据，共{len(stocks)}只股票")
        else:
            stocks = self.get_all_stocks_full()  # 使用全量股票
            logger.info(f"加载全量股票数据，共{len(stocks)}只股票")

        if stocks.empty:
            logger.warning("股票列表为空，无法加载数据")
            return {}

        if not self.data_loader:
            logger.error("DataLoader未初始化，无法加载股票数据")
            return {}

        stock_data = {}
        for _, row in stocks.iterrows():
            symbol = row["symbol"]
            try:
                logger.info(f"加载股票数据: {symbol} ({row.get('name', '')})")
                df = self.data_loader.get_daily_data(symbol, start_date, end_date)
                if not df.empty:
                    stock_data[symbol] = df
            except Exception as e:
                logger.error(f"加载股票{symbol}数据失败: {e}")

        logger.info(f"成功加载{len(stock_data)}/{len(stocks)}只股票的数据")
        return stock_data

    def load_stock_pool_data(self, start_date: str, end_date: str) -> Dict[str, pd.DataFrame]:
        """
        加载股票池中的所有股票数据（保持向后兼容）
        :param start_date: 开始日期
        :param end_date: 结束日期
        :return: 股票数据字典 {股票代码: 数据DataFrame}
        """
        return self.load_all_stocks_data(start_date, end_date, apply_filter=True)
