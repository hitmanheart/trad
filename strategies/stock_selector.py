#!/usr/bin/env python3
"""
股票选择器模块

基于多种因子和策略选择合适的股票进行投资
"""

from typing import Any

import pandas as pd

from core.logging.log_config import get_logger
from strategies.fundamental_analyzer import FundamentalAnalyzer
from strategies.market_env_judge import MarketEnvJudge
from strategies.technical_indicator_calculator import TechnicalIndicatorCalculator

logger = get_logger(__name__)


class StockSelector:
    """股票选择器类"""

    def __init__(self, config: dict[str, Any] | None = None):
        """
        初始化股票选择器

        Args:
            config: 配置参数字典
        """
        self.config = config or {}
        self.min_market_cap = self.config.get("min_market_cap", 1000000000)  # 10亿
        self.max_pe_ratio = self.config.get("max_pe_ratio", 30)
        self.min_roe = self.config.get("min_roe", 0.1)  # 10%
        self.min_dividend_yield = self.config.get("min_dividend_yield", 0.02)  # 2%

        # 初始化分析器
        self.fundamental_analyzer = FundamentalAnalyzer()
        self.technical_calculator = TechnicalIndicatorCalculator()
        self.market_judge = MarketEnvJudge()

        # 是否使用MoE架构
        self.use_moe = self.config.get("use_moe", False)

        # 股票池
        self.stock_pool = None

        logger.info("股票选择器初始化完成")

    def set_stock_pool(self, stock_pool: list[str]):
        """
        设置股票池

        Args:
            stock_pool: 股票代码列表
        """
        self.stock_pool = stock_pool
        logger.info(f"股票池已设置，包含 {len(stock_pool)} 只股票")

    def select_stocks(self, market_data: pd.DataFrame, trader_type: str = "stable") -> list[str]:
        """
        根据指定的交易员类型选择股票

        Args:
            market_data: 市场数据
            trader_type: 交易员类型 ('stable', 'trend', 'opportunistic')

        Returns:
            List[str]: 选中的股票代码列表
        """
        try:
            if self.stock_pool is None:
                logger.warning("股票池未设置")
                return []

            if self.use_moe:
                logger.info("使用MoE架构选择股票")
                selections = self._select_stocks_with_moe(market_data)
                return selections.get(trader_type, [])
            else:
                logger.info("使用传统架构选择股票")
                market_env = self.market_judge.analyze_market_regime(market_data)

                if trader_type == "stable":
                    return self._select_stable_stocks(market_env)
                elif trader_type == "trend":
                    return self._select_trend_stocks(market_env)
                elif trader_type == "opportunistic":
                    return self._select_opportunistic_stocks(market_env)
                else:
                    logger.error(f"未知的交易员类型: {trader_type}")
                    return []

        except Exception as e:
            logger.error(f"选择股票时发生错误: {e}")
            return []

    def _select_stocks_with_moe(self, market_data: pd.DataFrame) -> dict[str, list[str]]:
        """
        使用MoE架构为不同交易员类型选择股票

        Args:
            market_data: 市场数据

        Returns:
            Dict[str, List[str]]: 不同交易员类型的股票选择结果
        """
        try:
            if self.stock_pool is None:
                return {}

            # 分析市场环境
            market_env = self.market_judge.analyze_market_regime(market_data)

            # 为每种交易员类型选择股票
            results = {
                "stable": self._select_stable_stocks(market_env),
                "trend": self._select_trend_stocks(market_env),
                "opportunistic": self._select_opportunistic_stocks(market_env),
            }

            return results

        except Exception as e:
            logger.error(f"使用MoE架构选择股票时发生错误: {e}")
            return {"stable": [], "trend": [], "opportunistic": []}

    def _select_stable_stocks(self, market_env: dict[str, Any]) -> list[str]:
        """
        选择稳健型股票

        Args:
            market_env: 市场环境分析结果

        Returns:
            List[str]: 选中的股票代码列表
        """
        try:
            selected_stocks = []

            for symbol in self.stock_pool:
                try:
                    # 获取基本面数据
                    fundamental_data = self.fundamental_analyzer.get_fundamental_data(symbol)
                    if fundamental_data is None or fundamental_data.empty:
                        continue

                    # 获取最新数据
                    latest_data = fundamental_data.iloc[-1]

                    # 基本面筛选条件
                    market_cap = latest_data.get("total_market_value", 0)
                    pe_ratio = latest_data.get("pe_ratio", 100)
                    roe = latest_data.get("avg_roe", 0)
                    dividend_yield = latest_data.get("dividend_yield", 0)

                    # 筛选条件
                    if (
                        market_cap >= self.min_market_cap
                        and pe_ratio <= self.max_pe_ratio
                        and roe >= self.min_roe
                        and dividend_yield >= self.min_dividend_yield
                    ):
                        selected_stocks.append(symbol)

                except Exception as e:
                    logger.debug(f"处理股票 {symbol} 时发生错误: {e}")
                    continue

            logger.info(f"稳健型股票选择完成，共选出 {len(selected_stocks)} 只股票")
            return selected_stocks[:20]  # 限制最多20只

        except Exception as e:
            logger.error(f"选择稳健型股票时发生错误: {e}")
            return []

    def _select_trend_stocks(self, market_env: dict[str, Any]) -> list[str]:
        """
        选择趋势型股票

        Args:
            market_env: 市场环境分析结果

        Returns:
            List[str]: 选中的股票代码列表
        """
        try:
            selected_stocks = []
            market_regime = market_env.get("regime", "neutral")

            for symbol in self.stock_pool:
                try:
                    # 获取技术指标
                    tech_data = self.technical_calculator.calculate_all_indicators(symbol)
                    if tech_data is None or tech_data.empty:
                        continue

                    # 获取最新数据
                    latest_data = tech_data.iloc[-1]

                    # 趋势筛选条件
                    price_ma_ratio = latest_data.get("price_ma_ratio", 1.0)
                    volume_ma_ratio = latest_data.get("volume_ma_ratio", 1.0)
                    rsi = latest_data.get("rsi", 50)

                    # 根据市场环境调整筛选条件
                    if market_regime == "bull":
                        # 牛市：选择强势股
                        if (
                            price_ma_ratio > 1.02  # 价格高于均线2%
                            and volume_ma_ratio > 1.2  # 成交量放大20%
                            and 50 < rsi < 70
                        ):  # RSI在合理区间
                            selected_stocks.append(symbol)
                    elif market_regime == "bear":
                        # 熊市：选择抗跌股
                        if (
                            price_ma_ratio > 0.95  # 价格跌幅小于5%
                            and volume_ma_ratio > 0.5  # 成交量不萎缩过度
                            and rsi > 30
                        ):  # RSI不过低
                            selected_stocks.append(symbol)
                    else:
                        # 震荡市：选择突破股
                        if (
                            (price_ma_ratio > 1.03 or price_ma_ratio < 0.97)  # 价格突破3%
                            and volume_ma_ratio > 1.5
                        ):  # 成交量明显放大
                            selected_stocks.append(symbol)

                except Exception as e:
                    logger.debug(f"处理股票 {symbol} 时发生错误: {e}")
                    continue

            logger.info(f"趋势型股票选择完成，共选出 {len(selected_stocks)} 只股票")
            return selected_stocks[:20]  # 限制最多20只

        except Exception as e:
            logger.error(f"选择趋势型股票时发生错误: {e}")
            return []

    def _select_opportunistic_stocks(self, market_env: dict[str, Any]) -> list[str]:
        """
        选择机会型股票

        Args:
            market_env: 市场环境分析结果

        Returns:
            List[str]: 选中的股票代码列表
        """
        try:
            selected_stocks = []

            for symbol in self.stock_pool:
                try:
                    # 获取估值数据
                    valuation_df = self.fundamental_analyzer.analyze_valuation(symbol)
                    if valuation_df is None or valuation_df.empty:
                        continue

                    # 获取最新数据
                    latest_valuation = valuation_df.iloc[-1]

                    # 机会型筛选条件
                    is_undervalued = latest_valuation.get("is_undervalued", False)
                    pe_ratio = latest_valuation.get("pe_ratio", 100)
                    pb_ratio = latest_valuation.get("pb_ratio", 10)

                    # 选择被低估且估值合理的股票
                    if is_undervalued and pe_ratio < 25 and pb_ratio < 3:
                        selected_stocks.append(symbol)

                except Exception as e:
                    logger.debug(f"处理股票 {symbol} 时发生错误: {e}")
                    continue

            undervalued_count = sum(1 for symbol in selected_stocks if self._is_undervalued(symbol))
            logger.info(
                f"机会型股票选择完成，共选出 {len(selected_stocks)} 只股票，"
                f"其中包含 {undervalued_count} 只被低估股票"
            )
            return selected_stocks[:20]  # 限制最多20只

        except Exception as e:
            logger.error(f"选择机会型股票时发生错误: {e}")
            return []

    def _is_undervalued(self, symbol: str) -> bool:
        """
        判断股票是否被低估

        Args:
            symbol: 股票代码

        Returns:
            bool: 是否被低估
        """
        try:
            valuation_df = self.fundamental_analyzer.analyze_valuation(symbol)
            if valuation_df is not None and not valuation_df.empty:
                return valuation_df.iloc[-1].get("is_undervalued", False)
            return False
        except Exception:
            return False

    def update_config(self, new_config: dict[str, Any]):
        """
        更新配置参数

        Args:
            new_config: 新的配置参数字典
        """
        self.config.update(new_config)
        self.min_market_cap = self.config.get("min_market_cap", self.min_market_cap)
        self.max_pe_ratio = self.config.get("max_pe_ratio", self.max_pe_ratio)
        self.min_roe = self.config.get("min_roe", self.min_roe)
        self.min_dividend_yield = self.config.get("min_dividend_yield", self.min_dividend_yield)
        self.use_moe = self.config.get("use_moe", self.use_moe)

        logger.info(f"配置已更新: {new_config}")

    def get_status(self) -> dict[str, Any]:
        """
        获取选择器状态

        Returns:
            Dict[str, Any]: 选择器状态信息
        """
        return {
            "selector_name": "StockSelector",
            "config": self.config,
            "stock_pool_size": len(self.stock_pool) if self.stock_pool else 0,
            "use_moe": self.use_moe,
        }


def create_stock_selector(config: dict[str, Any] | None = None) -> StockSelector:
    """
    创建股票选择器实例的工厂函数

    Args:
        config: 配置参数

    Returns:
        StockSelector: 股票选择器实例
    """
    return StockSelector(config)
