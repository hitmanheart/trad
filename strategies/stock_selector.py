import pandas as pd
import torch

from config import get_config
from core.logging.log_config import get_logger
from news.entity_relation_extractor import EntityRelationExtractor
from news.loaders.reliable_news_loader import ReliableNewsLoader
from strategies.fundamental_analyzer import FundamentalAnalyzer
from strategies.gating_network import GatingNetwork
from strategies.market_env_judge import MarketEnvJudge
from trad_data.data_processor import DataProcessor
from trad_data.loader.data_loader import DataLoader
from trad_data.stock_pool_manager import StockPoolManager

logger = get_logger(__name__)


class StockSelector:
    """
    选股官模块：根据不同交易员风格选择适合的股票
    """

    def __init__(self, config: dict | None = None, config_manager=None):
        """
        初始化选股官
        :param config: 配置字典
        :param config_manager: 配置管理器实例
        """
        self.selector_config = config or {}
        self.use_moe = self.selector_config.get("use_moe", True)  # 默认启用MoE
        self.config = get_config()
        self.config_manager = config_manager

        # 初始化新闻和实体提取器（MarketEnvJudge需要）
        self.news_loader = ReliableNewsLoader()
        self.entity_extractor = EntityRelationExtractor()

        self.market_judge = MarketEnvJudge(
            news_loader=self.news_loader, entity_extractor=self.entity_extractor
        )
        self.data_loader = DataLoader.get_instance()
        self.data_processor = DataProcessor()
        self.stock_pool_manager = StockPoolManager(self.config_manager)
        self.fundamental_analyzer = FundamentalAnalyzer()
        self.stock_pool: pd.DataFrame | None = None
        self.feature_importance: dict[str, dict[str, float]] = {
            "stable": {},
            "trend": {},
            "opportunistic": {},
            "explorer": {},
        }
        self._initialize_feature_importance()

        # MoE (Mixture of Experts) components
        self.num_experts = 4  # stable, trend, opportunistic, explorer
        # 5 (market env probs) + 10 (stock features)
        self.input_dim = 15
        self.gating_network = GatingNetwork(input_dim=self.input_dim, num_experts=self.num_experts)
        self.expert_map = {0: "stable", 1: "trend", 2: "opportunistic", 3: "explorer"}

    def _initialize_feature_importance(self):
        """
        初始化不同交易员风格的特征重要性权重
        """
        # 保守型交易员关注的特征及权重
        self.feature_importance["stable"] = {
            "volatility": 0.2,
            "liquidity": 0.2,
            "value_metrics": 0.15,  # 传统估值指标
            "pe_ratio": 0.15,  # PE比率
            "pb_ratio": 0.1,  # PB比率
            "dividend_yield": 0.1,
            "debt_to_equity": 0.1,
        }

        # 趋势型交易员关注的特征及权重
        self.feature_importance["trend"] = {
            "price_momentum": 0.3,
            "volatility": 0.2,
            "volume": 0.2,
            "market_cap": 0.15,
            "sector_rotation": 0.15,
        }

        # 机会型交易员关注的特征及权重
        self.feature_importance["opportunistic"] = {
            "news_sentiment": 0.3,
            "event_driven": 0.25,
            "volatility_surge": 0.2,
            "market_microstructure": 0.15,
            "liquidity": 0.1,
        }

        # 探索型交易员关注的特征及权重（更广泛和多样化）
        self.feature_importance["explorer"] = {
            "novelty": 0.25,  # 新特征或不常用特征
            "diversity": 0.2,  # 特征多样性
            "volatility": 0.15,
            "liquidity": 0.15,
            "price_momentum": 0.15,
            "value_metrics": 0.1,
        }

    def update_stock_pool(self):
        """
        更新股票池
        """
        self.stock_pool = self.stock_pool_manager.get_stock_pool()
        logger.info("Stock pool updated.")

    def select_stocks_for_trader(self, trader_type: str, market_data: pd.DataFrame) -> list[str]:
        """
        为特定类型的交易员选择股票
        :param trader_type: 交易员类型 ('stable', 'trend', 'opportunistic', 'explorer')
        :param market_data: 市场数据
        :return: 股票代码列表
        """
        if self.stock_pool is None or self.stock_pool.empty:
            self.update_stock_pool()
            if self.stock_pool is None or self.stock_pool.empty:
                logger.error("Stock pool is empty, cannot select stocks.")
                return []

        if self.use_moe:
            logger.info("Using MoE architecture to select stocks.")
            selections = self._select_stocks_with_moe(market_data)
            return selections.get(trader_type, [])
        else:
            logger.info("Using traditional architecture to select stocks.")
            market_env = self.market_judge.analyze_market_regime(market_data)

            if trader_type == "stable":
                return self._select_stable_stocks(market_env)
            elif trader_type == "trend":
                return self._select_trend_stocks(market_env)
            elif trader_type == "opportunistic":
                return self._select_opportunistic_stocks(market_env)
            elif trader_type == "explorer":
                return self._select_explorer_stocks(market_env)
            else:
                logger.error(f"Unknown trader type: {trader_type}")
                return []

    def _select_stocks_with_moe(self, market_data: pd.DataFrame) -> dict[str, list[str]]:
        """
        使用MoE架构为所有交易员类型选择股票。
        为股票池中的每只股票分配最合适的交易员，然后返回分类结果。
        """
        if self.stock_pool is None:
            return {}

        market_env_probs = self.market_judge.get_market_regime_probs(market_data)
        all_stocks = self.stock_pool["symbol"].tolist()
        final_selection: dict[str, list[str]] = {name: [] for name in self.expert_map.values()}

        for stock_code in all_stocks:
            stock_features = self._get_unified_features_for_stock(stock_code, market_data)
            if stock_features is None:
                logger.warning(f"Could not get unified features for {stock_code}, skipping.")
                continue

            gating_input = self._prepare_gating_input(
                list(market_env_probs.values()), stock_features
            )

            with torch.no_grad():
                weights = self.gating_network(gating_input)
                expert_index = torch.argmax(weights).item()
                expert_name = self.expert_map[expert_index]
                final_selection[expert_name].append(stock_code)

        # TODO: Implement ranking and filtering for each expert's stock list in a future version.
        return final_selection

    def _get_unified_features_for_stock(
        self, stock_code: str, market_data: pd.DataFrame
    ) -> dict[str, float] | None:
        """
        为单个股票提取统一的特征字典。
        """
        features = {}
        try:
            # Fundamental features
            f_data = self.data_loader.get_fundamental_data(stock_code)
            if f_data is not None and not f_data.empty:
                features["pe_ttm"] = f_data.get("pe_ttm", 0.0)
                features["pb_mrq"] = f_data.get("pb", 0.0)
                features["dividend_yield"] = f_data.get("dv_ratio", 0.0)
                features["debt_to_equity"] = f_data.get("debt_to_assets", 0.0)
            else:
                return None  # Or fill with defaults

            # Technical features
            t_data = self.data_processor.get_technical_indicators(market_data)
            if t_data is not None and not t_data.empty:
                # Assuming t_data is a DataFrame with indicators as columns
                # We need to get the latest value for the stock
                latest_indicators = t_data.iloc[-1]
                features["rsi"] = latest_indicators.get("rsi", 50.0)
                features["macd"] = latest_indicators.get("macd", 0.0)
                features["cci"] = latest_indicators.get("cci", 0.0)
                features["atr"] = latest_indicators.get("atr", 0.0)
                features["momentum"] = latest_indicators.get("mom", 0.0)
            else:
                return None  # Or fill with defaults

            # Event features
            e_data = self.data_loader.get_news_sentiment_data(stock_code)
            if e_data is not None and not e_data.empty:
                features["news_sentiment_score"] = e_data["sentiment_score"].mean()
            else:
                features["news_sentiment_score"] = 0.0

            return features
        except Exception as e:
            logger.error(f"Error getting features for {stock_code}: {e}")
            return None

    def _prepare_gating_input(
        self, market_probs: list[float], stock_features: dict[str, float]
    ) -> torch.Tensor:
        """
        准备门控网络的输入张量。
        """
        feature_order = [
            "pe_ttm",
            "pb_mrq",
            "dividend_yield",
            "debt_to_equity",
            "rsi",
            "macd",
            "cci",
            "atr",
            "momentum",
            "news_sentiment_score",
        ]
        stock_feature_values = [stock_features.get(f, 0.0) for f in feature_order]
        combined_features = market_probs + stock_feature_values
        return torch.tensor(combined_features, dtype=torch.float32).unsqueeze(0)

    def _select_stable_stocks(self, market_env: dict) -> list[str]:
        """
        为保守型交易员选择股票
        集成基本面分析，重点关注估值指标
        """
        if self.stock_pool is None:
            return []

        stock_symbols = self.stock_pool["symbol"].tolist()
        fundamental_data = self.data_loader.get_all_fundamental_data(stock_symbols)

        if fundamental_data.empty:
            logger.warning("Cannot get fundamental data, using default selection.")
            limit = self.selector_config.get("stable_stocks_limit", 20)
            return self.stock_pool["symbol"].head(limit).tolist()

        # 使用FundamentalAnalyzer进行估值分析
        valuation_results = []
        for symbol in stock_symbols:
            try:
                # 获取单只股票的基本面数据
                stock_data = fundamental_data[
                    fundamental_data.get("symbol", fundamental_data.index) == symbol
                ]
                if not stock_data.empty:
                    valuation_result = self.fundamental_analyzer.analyze_valuation(stock_data)
                    if "error" not in valuation_result:
                        valuation_results.append(
                            {
                                "symbol": symbol,
                                "valuation_score": valuation_result.get("valuation_score", 0),
                                "is_undervalued": valuation_result.get("is_undervalued", False),
                                "pe_ratio": valuation_result.get("pe_ratio"),
                                "pb_ratio": valuation_result.get("pb_ratio"),
                                "ps_ratio": valuation_result.get("ps_ratio"),
                            }
                        )
            except Exception as e:
                logger.warning(f"估值分析失败 {symbol}: {e}")
                continue

        if not valuation_results:
            logger.warning("No valuation results available, using traditional scoring.")
            # 回退到传统评分方法
            fundamental_data["score"] = 0
            for feature, weight in self.feature_importance["stable"].items():
                if feature in fundamental_data.columns:
                    # Normalize feature
                    norm_col = (fundamental_data[feature] - fundamental_data[feature].min()) / (
                        fundamental_data[feature].max() - fundamental_data[feature].min() + 1e-8
                    )
                    fundamental_data["score"] += norm_col * weight

            limit = self.selector_config.get("stable_stocks_limit", 20)
            selected_stocks = (
                fundamental_data.sort_values(by="score", ascending=False)
                .head(limit)["symbol"]
                .tolist()
            )
            return selected_stocks

        # 基于估值分析结果进行选股
        valuation_df = pd.DataFrame(valuation_results)

        # 综合评分：估值分数 + 是否低估的加权
        valuation_df["final_score"] = (
            valuation_df["valuation_score"] * 0.7  # 估值分数权重70%
            + valuation_df["is_undervalued"].astype(int) * 0.3  # 低估标志权重30%
        )

        # 优先选择低估且估值分数高的股票
        limit = self.selector_config.get("stable_stocks_limit", 20)
        selected_stocks = (
            valuation_df.sort_values(by=["is_undervalued", "final_score"], ascending=[False, False])
            .head(limit)["symbol"]
            .tolist()
        )

        logger.info(
            f"保守型选股完成，共选出 {len(selected_stocks)} 只股票，"
            f"其中低估股票 {valuation_df['is_undervalued'].sum()} 只"
        )
        return selected_stocks

    def _select_trend_stocks(self, market_env: dict) -> list[str]:
        """
        为趋势型交易员选择股票
        """
        if self.stock_pool is None:
            return []
        # This requires processing market data for all stocks in the pool
        # which can be computationally expensive. Simplify for now.
        logger.warning(
            "Trend stock selection based on technical data for all stocks is complex. "
            "Using default selection."
        )
        limit = self.selector_config.get("trend_stocks_limit", 20)
        return self.stock_pool["symbol"].head(limit).tolist()

    def _select_opportunistic_stocks(self, market_env: dict) -> list[str]:
        """
        为机会型交易员选择股票
        """
        if self.stock_pool is None:
            return []
        # This requires getting event data for all stocks.
        logger.warning(
            "Opportunistic stock selection based on event data is not fully implemented. "
            "Using default selection."
        )
        limit = self.selector_config.get("opportunistic_stocks_limit", 10)
        return self.stock_pool["symbol"].sample(n=limit).tolist()

    def _select_explorer_stocks(self, market_env: dict) -> list[str]:
        """
        为探索型交易员选择股票
        """
        if self.stock_pool is None:
            return []
        logger.info("Explorer selection is based on random sampling to ensure diversity.")
        limit = self.selector_config.get("explorer_stocks_sample_size", 50)
        return self.stock_pool["symbol"].sample(n=limit).tolist()
