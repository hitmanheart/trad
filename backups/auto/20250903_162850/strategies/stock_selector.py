from typing import Dict, List, Optional

import numpy as np
import pandas as pd
import torch

from config.config_manager import ConfigManager
from core.logging.log_config import get_logger
from strategies.gating_network import GatingNetwork
from strategies.market_env_judge import MarketEnvJudge
from trad_data.data_processor import DataProcessor
from trad_data.loader.data_loader import DataLoader
from trad_data.stock_pool_manager import StockPoolManager

# 配置日志
# 统一日志


class StockSelector:
"""
选股官模块：根据不同交易员风格选择适合的股票
"""

    def __init__(self, config: Optional[Dict] = None):
"""
初始化选股官
:param config: 配置字典
"""
        self.config = config or {}
        self.use_moe = self.config.get("use_moe", True)  # 默认启用MoE
        self.logger = get_logger("StockSelector")
        self.config_manager = ConfigManager()
        self.market_judge = MarketEnvJudge()
        self.data_loader = DataLoader.get_instance()
        self.data_processor = DataProcessor()
        self.stock_pool_manager = StockPoolManager(self.config_manager)
        self.stock_pool = None
        self.feature_importance = {"stable": {}, "trend": {}, "opportunistic": {}, "explorer": {}}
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
"volatility": 0.3,
"liquidity": 0.25,
"value_metrics": 0.2,
"dividend_yield": 0.15,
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

                def select_stocks_for_trader(self, trader_type: str, market_data: pd.DataFrame) -> List[str]:
"""
为特定类型的交易员选择股票
:param trader_type: 交易员类型 ('stable', 'trend', 'opportunistic', 'explorer')
:param market_data: 市场数据
:return: 股票代码列表
"""
                    if self.stock_pool is None or self.stock_pool.empty:
self.update_stock_pool()
                        if self.stock_pool.empty:
logger.error("股票池为空，无法选择股票")
return []

                            if self.use_moe:
logger.info("使用 MoE 架构选择股票")
                            else:
logger.info("使用传统架构选择股票")
                                # 分析当前市场环境

                                # 根据交易员类型选择股票
                                if trader_type == "stable":
return self._select_stable_stocks(market_env)
                                elif trader_type == "trend":
return self._select_trend_stocks(market_env)
                                elif trader_type == "opportunistic":
return self._select_opportunistic_stocks(market_env)
                                elif trader_type == "explorer":
return self._select_explorer_stocks(market_env)
                                else:
logger.error(f"未知的交易员类型: {trader_type}")
return []

                                    def _select_stocks_with_moe(self, market_data: pd.DataFrame) -> Dict[str, List[str]]:
"""
使用MoE架构为所有交易员类型选择股票。
为股票池中的每只股票分配最合适的交易员，然后返回分类结果。
"""
                                        # 1. 分析市场环境

                                        # 2. 获取所有股票的特征数据
                                        for stock_code in all_stocks:
                                            # 4. 构建输入向量


                                            if stock_features is None:
logger.warning(f"无法为 {stock_code} 获取统一特征，已跳过")
continue


                                                # 5. 通过门控网络获取权重
                                                with torch.no_grad():

                                                    # 6. 分配给权重最高的专家


                                                    # 7. 对每个专家的股票列表进行排序和筛选 (TODO: 后续版本实现)
                                                    # 当前版本直接返回分配结果

return final_selection

                                                        def _get_unified_features_for_stock(
) -> Optional[Dict[str, float]]:
"""
为单个股票提取统一的特征字典。
"""
                                                                    features["pe_ttm"] = f_data.get("pe_ttm", 0.0)
                                                                    features["pb_mrq"] = f_data.get("pb", 0.0)
                                                                    features["dividend_yield"] = f_data.get("dv_ratio", 0.0)
                                                                    features["debt_to_equity"] = f_data.get("debt_to_assets", 0.0)
                                                                else:
return None

                                                                    # Technical features
                                                                        features["rsi"] = t_data.get("rsi", 50.0)
                                                                        features["macd"] = t_data.get("macd", 0.0)
                                                                        features["cci"] = t_data.get("cci", 0.0)
                                                                        features["atr"] = t_data.get("atr", 0.0)
                                                                        features["momentum"] = t_data.get("mom", 0.0)
                                                                    else:
return None

                                                                        # Event features
                                                                            features["news_sentiment_score"] = e_data["sentiment_score"].mean()
                                                                        else:
                                                                            features["news_sentiment_score"] = 0.0

return features

                                                                            def _prepare_gating_input(self, market_probs: List[float], stock_features: Dict[str, float]) -> torch.Tensor:
"""
准备门控网络的输入张量。
"""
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

                                                                                    return torch.tensor(combined_features, dtype=torch.float32).unsqueeze(0)

                                                                                    def _select_stable_stocks(self, market_env: Dict) -> List[str]:
"""
为保守型交易员选择股票
"""
                                                                                        # 获取保守型交易员关注的股票特征
logger.warning("无法获取基本面数据，使用默认筛选")
return self.stock_pool["ts_code"].head(self.config["stable_stocks_limit"]).tolist()

                                                                                            # 计算综合得分
                                                                                            fundamental_data["score"] = 0
                                                                                            for feature, weight in self.feature_importance["stable"].items():
                                                                                                if feature in fundamental_data.columns:
                                                                                                    # 标准化特征
                                                                                                    fundamental_data[feature + "_norm"] = (fundamental_data[feature] - fundamental_data[feature].min()) / (
fundamental_data[feature].max() - fundamental_data[feature].min() + 1e-8
)
                                                                                                    fundamental_data["score"] += fundamental_data[feature + "_norm"] * weight

                                                                                                    # 按得分排序并选择前N只股票
return selected_stocks

                                                                                                    def _select_trend_stocks(self, market_env: Dict) -> List[str]:
"""
为趋势型交易员选择股票
"""
                                                                                                        # 获取趋势型交易员关注的股票特征
logger.warning("无法获取技术面数据，使用默认筛选")
return self.stock_pool["ts_code"].head(self.config["trend_stocks_limit"]).tolist()

                                                                                                            # 计算综合得分
                                                                                                            technical_data["score"] = 0
                                                                                                            for feature, weight in self.feature_importance["trend"].items():
                                                                                                                if feature in technical_data.columns:
                                                                                                                    # 标准化特征
                                                                                                                    technical_data[feature + "_norm"] = (technical_data[feature] - technical_data[feature].min()) / (
technical_data[feature].max() - technical_data[feature].min() + 1e-8
)
                                                                                                                    technical_data["score"] += technical_data[feature + "_norm"] * weight

                                                                                                                    # 按得分排序并选择前N只股票
return selected_stocks

                                                                                                                    def _select_opportunistic_stocks(self, market_env: Dict) -> List[str]:
"""
为机会型交易员选择股票
"""
                                                                                                                        # 机会型交易员关注的事件驱动和新闻情感数据
                                                                                                                        if event_data.empty:
logger.warning("无法获取事件数据，使用技术面数据代替")
                                                                                                                            if technical_data.empty:
return self.stock_pool["ts_code"].head(self.config["opportunistic_stocks_limit"]).tolist()
].tolist()
return selected_stocks

                                                                                                                                # 计算综合得分
                                                                                                                                event_data["score"] = 0
                                                                                                                                for feature, weight in self.feature_importance["opportunistic"].items():
                                                                                                                                    if feature in event_data.columns:
                                                                                                                                        # 标准化特征
                                                                                                                                        event_data[feature + "_norm"] = (event_data[feature] - event_data[feature].min()) / (
event_data[feature].max() - event_data[feature].min() + 1e-8
)
                                                                                                                                        event_data["score"] += event_data[feature + "_norm"] * weight

                                                                                                                                        # 按得分排序并选择前N只股票
return selected_stocks

                                                                                                                                        def _select_explorer_stocks(self, market_env: Dict) -> List[str]:
"""
为探索型交易员选择股票
策略：
1. 确保股票池足够多样化
2. 包含不同行业、不同市值的股票
3. 优先选择有新特征或异常模式的股票
4. 控制样本量以平衡探索效率和资源消耗
"""
                                                                                                                                            # 获取股票的基础信息
logger.warning("无法获取股票信息，随机选择股票")
                                                                                                                                                # 随机选择指定数量的股票

                                                                                                                                                # 确保行业多样性

                                                                                                                                                # 对选出的股票进行特征重要性评分
                                                                                                                                                for feature, weight in self.feature_importance["explorer"].items():
                                                                                                                                                    if feature in diversified_stocks.columns:
                                                                                                                                                        # 标准化特征
                                                                                                                                                        diversified_stocks[feature + "_norm"] = (
diversified_stocks[feature] - diversified_stocks[feature].min()
) / (diversified_stocks[feature].max() - diversified_stocks[feature].min() + 1e-8)
                                                                                                                                                        diversified_stocks["score"] += diversified_stocks[feature + "_norm"] * weight

                                                                                                                                                        # 选择评分最高的股票
].tolist()
logger.info(f"为探索型交易员选择了 {len(selected_stocks)} 只股票")
return selected_stocks

                                                                                                                                                        def _ensure_diversity(self, df: pd.DataFrame, category_col: str, target_size: int) -> pd.DataFrame:
"""
确保选择的股票在指定类别上具有多样性
:param df: 股票数据
:param category_col: 类别列名
:param target_size: 目标样本量
:return: 多样化的股票数据
"""
                                                                                                                                                            # 按类别分组
                                                                                                                                                            # 计算每个类别应选的数量
return df

                                                                                                                                                                # 每个类别至少选1只，剩余的按比例分配

                                                                                                                                                                    # 按比例分配剩余数量
                                                                                                                                                                    for _, group in groups:

                                                                                                                                                                        # 合并选择的股票
return selected_df

                                                                                                                                                                            def _get_fundamental_data(self, stock_codes: List[str]) -> pd.DataFrame:
"""
获取并处理基本面数据
:param stock_codes: 股票代码列表
:return: 处理后的基本面数据
"""
                                                                                                                                                                                try:
                                                                                                                                                                                    # 1. 从 DataLoader 获取原始数据

                                                                                                                                                                                    # 2. 使用 DataProcessor 处理数据

                                                                                                                                                                                    if fundamental_data.empty:
logger.warning("处理后的基本面数据为空")
return pd.DataFrame()

logger.info(f"成功获取并处理了 {len(stock_codes)} 只股票的基本面数据")
return fundamental_data

                                                                                                                                                                                        except Exception as e:
                                                                                                                                                                                            logger.error(f"获取基本面数据失败: {e}", exc_info=True)
return pd.DataFrame()

                                                                                                                                                                                            def _get_technical_data(self, stock_codes: List[str]) -> pd.DataFrame:
"""
获取并处理技术面数据
:param stock_codes: 股票代码列表
:return: 处理后的技术面数据
"""
                                                                                                                                                                                                try:
                                                                                                                                                                                                    # 1. 从 DataLoader 获取日线数据
logger.warning("加载的日线数据为空或格式不正确")
return pd.DataFrame()

                                                                                                                                                                                                        for code, df in daily_data.items():
                                                                                                                                                                                                            if df.empty:
continue
                                                                                                                                                                                                                # 2. 使用 DataProcessor 计算技术指标

                                                                                                                                                                                                                if not all_technical_data:
logger.warning("未能为任何股票计算技术指标")
return pd.DataFrame()

                                                                                                                                                                                                                    # 合并所有股票的最新技术数据
logger.info(f"成功获取并处理了 {len(stock_codes)} 只股票的技术面数据")
return technical_data_df

                                                                                                                                                                                                                    except Exception as e:
                                                                                                                                                                                                                        logger.error(f"获取技术面数据失败: {e}", exc_info=True)
return pd.DataFrame()

                                                                                                                                                                                                                        def _get_event_data(self, stock_codes: List[str]) -> pd.DataFrame:
"""
获取股票事件驱动数据
"""
                                                                                                                                                                                                                            try:
                                                                                                                                                                                                                                # 从DataLoader获取新闻数据
                                                                                                                                                                                                                                # 注意：当前load_news是一个占位符实现
logger.info("未获取到事件驱动数据.")
return event_df
                                                                                                                                                                                                                                    except Exception as e:
                                                                                                                                                                                                                                        logger.error(f"获取事件数据失败: {e}", exc_info=True)
return pd.DataFrame()

                                                                                                                                                                                                                                        def _get_stock_info(self, stock_codes: List[str]) -> pd.DataFrame:
"""
获取股票基础信息
"""
                                                                                                                                                                                                                                            # 实际应用中，这里应该调用数据接口获取股票信息
                                                                                                                                                                                                                                            # 为简化实现，这里构造一些模拟数据
                                                                                                                                                                                                                                            if not stock_codes:
return pd.DataFrame()

                                                                                                                                                                                                                                                # 从股票池中获取信息
return self.stock_pool[self.stock_pool["ts_code"].isin(stock_codes)]


                                                                                                                                                                                                                                                # 测试代码
                                                                                                                                                                                                                                                if __name__ == "__main__":
                                                                                                                                                                                                                                                    # 创建测试配置
"stable_stocks_limit": 10,
"trend_stocks_limit": 10,
"opportunistic_stocks_limit": 10,
"explorer_stocks_sample_size": 50,
}

                                                                                                                                                                                                                                                    # 初始化选股官

                                                                                                                                                                                                                                                    # 创建测试市场数据
{
                                                                                                                                                                                                                                                            "high": np.random.uniform(3000, 3500, size=len(dates)),
                                                                                                                                                                                                                                                            "low": np.random.uniform(3000, 3500, size=len(dates)),
                                                                                                                                                                                                                                                            "close": np.random.uniform(3000, 3500, size=len(dates)),
                                                                                                                                                                                                                                                            "volume": np.random.uniform(1000000000, 5000000000, size=len(dates)),
},
)

                                                                                                                                                                                                                                                    # 为不同类型的交易员选择股票
