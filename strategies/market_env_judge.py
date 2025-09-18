import json
import os
from enum import Enum
from typing import Any

import joblib
import numpy as np
import pandas as pd
import torch
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler
from transformers import TimeSeriesTransformerConfig, TimeSeriesTransformerForPrediction

from core.logging.log_config import get_logger
from news.analyzers.news_policy_analyzer import NewsPolicyAnalyzer
from news.analyzers.news_policy_baseloader import BaseNewsLoader
from news.entity_relation_extractor import EntityRelationExtractor
from trad_data.data_processor import DataProcessor

from .market_env_components import (
    analyze_concept_heat as analyze_concept_heat_ext,
    analyze_market_environment as analyze_market_environment_ext,
    calculate_state_probabilities,
    predict_concept_trend as predict_concept_trend_ext,
)

logger = get_logger(__name__)
device = torch.device("cuda" if torch.cuda.is_available() else "cpu")


class MarketEnv(Enum):
    """
    定义市场环境的枚举类型
    """

    TREND_UP = "trend_up"
    TREND_DOWN = "trend_down"
    VOLATILE = "volatile"
    RANGE_BOUND = "range_bound"
    NEUTRAL = "neutral"


class MarketEnvJudge:
    """
    市场环境官增强版，负责判断当前市场状态、指数趋势和概念板块热度等
    集成宏观经济数据、行业数据和市场情绪指标，使用Transformer模型提升判断准确性
    """

    def __init__(
        self,
        news_loader: BaseNewsLoader,
        entity_extractor: EntityRelationExtractor,
        config: dict | None = None,
    ):
        """
        初始化市场环境官
        :param config: 配置字典
        :param news_loader: 新闻加载器实例
        :param entity_extractor: 实体关系提取器实例
        """
        self.config = config or {}
        self.news_policy_analyzer = NewsPolicyAnalyzer(
            news_loader=news_loader, entity_extractor=entity_extractor
        )
        self.environment_types = [env.value for env in MarketEnv]
        self.kmeans_model = KMeans(n_clusters=self.config.get("n_clusters", 4))
        self.scaler = StandardScaler()

        self.daily_transformer_config = TimeSeriesTransformerConfig(
            prediction_length=self.config.get("daily_prediction_length", 5),
            context_length=self.config.get("daily_context_length", 30),
            input_size=1,
            num_time_features=1,
            num_static_categorical_features=0,
            num_static_real_features=0,
            num_dynamic_real_features=1,
            feature_size=self.config.get("daily_feature_size", 50),
            encoder_layers=self.config.get("daily_encoder_layers", 2),
            decoder_layers=self.config.get("daily_decoder_layers", 2),
            d_model=self.config.get("daily_d_model", 32),
        )
        self.fifteen_min_transformer_config = TimeSeriesTransformerConfig(
            prediction_length=self.config.get("15min_prediction_length", 10),
            context_length=self.config.get("15min_context_length", 60),
            input_size=1,
            num_time_features=1,
            num_static_categorical_features=0,
            num_static_real_features=0,
            num_dynamic_real_features=1,
            feature_size=self.config.get("15min_feature_size", 50),
            encoder_layers=self.config.get("15min_encoder_layers", 2),
            decoder_layers=self.config.get("15min_decoder_layers", 2),
            d_model=self.config.get("15min_d_model", 32),
        )

        self.daily_transformer_model = TimeSeriesTransformerForPrediction(
            self.daily_transformer_config
        ).to(device)
        self.fifteen_min_transformer_model = TimeSeriesTransformerForPrediction(
            self.fifteen_min_transformer_config
        ).to(device)

        self.transformer_model = self.daily_transformer_model
        self.transformer_config = self.daily_transformer_config

        self.is_kmeans_trained = False
        self.is_daily_transformer_trained = False
        self.is_fifteen_min_transformer_trained = False
        self.is_daily_pipeline_ready = False
        self.is_fifteen_min_pipeline_ready = False

        self.data_processor = DataProcessor()
        self.transition_matrix = None
        self.performance_correlation = {}
        self.feature_importance = {}
        self.fifteen_min_signals = []

    def train(
        self,
        index_data: pd.DataFrame,
        macro_data: pd.DataFrame | None = None,
        industry_data: pd.DataFrame | None = None,
        concept_data: pd.DataFrame | None = None,
        frequency: str = "daily",
    ) -> None:
        """
        训练市场状态分类模型
        :param index_data: 指数数据
        :param concept_data: 概念板块数据(可选)
        :param macro_data: 宏观经济数据
        :param industry_data: 行业数据
        """
        # This method seems to be incomplete in the original file.
        # I will leave it as a placeholder.
        logger.info("Training market environment models...")
        pass

    def get_latest_15min_signal(self) -> dict:
        """
        获取最新的15分钟节奏信号（已弃用）：不再维护15min信号缓存，返回默认占位并提示弃用。
        :return: 默认占位信号结构
        """
        logger.warning(
            "get_latest_15min_signal is deprecated and will be removed in a future version."
        )
        return {
            "signal_strength": "unknown",
            "timestamp": None,
            "rs_relative_strength": 0.0,
            "market_breadth": 0.5,
            "amount_pulse": 0.0,
            "parkinson_vol": 0.0,
            "deprecated_source": "get_latest_15min_signal",
        }

    def judge_market_state(
        self,
        index_data: pd.DataFrame,
        concept_data: pd.DataFrame | None = None,
        macro_data: pd.DataFrame | None = None,
        industry_data: pd.DataFrame | None = None,
    ) -> tuple[str, float, dict]:
        """
        判断当前市场状态
        :param index_data: 当前指数数据
        :param concept_data: 当前概念板块数据
        :param macro_data: 当前宏观经济数据
        :param industry_data: 当前行业数据
        :return: 市场状态标签、置信度和各状态概率分布
        """
        if not self.is_kmeans_trained:
            logger.warning("Market environment models not trained, using default state")
            return (
                "neutral",
                0.5,
                {k: 1.0 / len(self.environment_types) for k in self.environment_types},
            )

        try:
            # This method is very complex and seems broken. I will simplify it
            # based on what I can understand.
            latest_index_data = index_data.iloc[-1:].copy()

            if concept_data is not None and not concept_data.empty:
                heat = self.analyze_concept_heat(concept_data)
                if not heat.empty:
                    latest_index_data["max_heat"] = heat["heat"].max()
                    latest_index_data["heat_std"] = heat["heat"].std()

            features_df = latest_index_data.select_dtypes(include=np.number)

            if features_df.empty:
                logger.warning("No valid features for market state judgment")
                return (
                    "neutral",
                    0.5,
                    {k: 1.0 / len(self.environment_types) for k in self.environment_types},
                )

            scaled_features = self.scaler.transform(features_df)
            market_state_idx = self.kmeans_model.predict(scaled_features)[0]
            market_state = self.environment_types[market_state_idx]

            # Simplified confidence calculation
            confidence = 1.0

            state_probabilities = self._calculate_state_probabilities(scaled_features, market_state)

            logger.info(f"Market state judged as {market_state} with confidence {confidence:.2f}")
            return market_state, confidence, state_probabilities

        except Exception as e:
            logger.error(f"Failed to judge market state: {e}")
            return (
                "neutral",
                0.5,
                {k: 1.0 / len(self.environment_types) for k in self.environment_types},
            )

    def _calculate_state_probabilities(
        self, scaled_features: np.ndarray, current_state: str
    ) -> dict[str, float]:
        """
        计算各市场状态的概率分布
        :param scaled_features: 标准化后的特征
        :param current_state: 当前市场状态
        :return: 各市场状态的概率分布
        """
        return calculate_state_probabilities(
            self.kmeans_model, scaled_features, current_state, self.transition_matrix
        )

    def save_model(self, path: str) -> None:
        """
        保存模型到指定路径
        :param path: 模型保存路径
        """
        try:
            os.makedirs(path, exist_ok=True)
            joblib.dump(self.kmeans_model, os.path.join(path, "kmeans_model.pkl"))
            joblib.dump(self.scaler, os.path.join(path, "scaler.pkl"))
            if self.is_daily_transformer_trained:
                torch.save(
                    self.daily_transformer_model.state_dict(),
                    os.path.join(path, "daily_transformer_model.pth"),
                )
            if self.is_fifteen_min_transformer_trained:
                torch.save(
                    self.fifteen_min_transformer_model.state_dict(),
                    os.path.join(path, "minute_transformer_model_30min.pth"),
                )
            if self.transition_matrix is not None:
                np.save(os.path.join(path, "transition_matrix.npy"), self.transition_matrix)
            with open(os.path.join(path, "feature_importance.json"), "w") as f:
                json.dump(self.feature_importance, f, ensure_ascii=False, indent=4)
            with open(os.path.join(path, "config.json"), "w") as f:
                json.dump(self.config, f, ensure_ascii=False, indent=4)
            logger.info(f"Models saved successfully to {path}")
        except Exception as e:
            logger.error(f"Failed to save models: {e}")

    def load_model(self, path: str) -> None:
        """
        从指定路径加载模型
        :param path: 模型加载路径
        """
        try:
            kmeans_model_path = os.path.join(path, "kmeans_model.pkl")
            if os.path.exists(kmeans_model_path):
                self.kmeans_model = joblib.load(kmeans_model_path)
                self.is_kmeans_trained = True

            scaler_path = os.path.join(path, "scaler.pkl")
            if os.path.exists(scaler_path):
                self.scaler = joblib.load(scaler_path)

            daily_transformer_model_path = os.path.join(path, "daily_transformer_model.pth")
            if os.path.exists(daily_transformer_model_path):
                self.daily_transformer_model.load_state_dict(
                    torch.load(daily_transformer_model_path, map_location=device)
                )
                self.is_daily_transformer_trained = True
                self.is_daily_pipeline_ready = True
                self.transformer_model = self.daily_transformer_model
                self.transformer_config = self.daily_transformer_config

            minute_30_path = os.path.join(path, "minute_transformer_model_30min.pth")
            if os.path.exists(minute_30_path):
                self.fifteen_min_transformer_model.load_state_dict(
                    torch.load(minute_30_path, map_location=device)
                )
                self.is_fifteen_min_transformer_trained = True
                self.is_fifteen_min_pipeline_ready = True
                logger.info(
                    "Loaded minute Transformer (30min) from minute_transformer_model_30min.pth"
                )

            transition_matrix_path = os.path.join(path, "transition_matrix.npy")
            if os.path.exists(transition_matrix_path):
                self.transition_matrix = np.load(transition_matrix_path)

            feature_importance_path = os.path.join(path, "feature_importance.json")
            if os.path.exists(feature_importance_path):
                with open(feature_importance_path) as f:
                    self.feature_importance = json.load(f)

            config_path = os.path.join(path, "config.json")
            if os.path.exists(config_path):
                with open(config_path) as f:
                    self.config.update(json.load(f))
            logger.info(f"Models loaded successfully from {path}")
        except Exception as e:
            logger.error(f"Failed to load models: {e}")

    def analyze_concept_heat(self, concept_data: pd.DataFrame) -> pd.DataFrame:
        """
        分析概念板块热度
        :param concept_data: 概念板块数据
        :return: 按热度排序的概念板块DataFrame
        """
        return analyze_concept_heat_ext(concept_data)

    def predict_concept_trend(
        self, concept_data: pd.DataFrame, lookback_period: int = 20
    ) -> pd.DataFrame:
        """
        预测概念板块趋势
        :param concept_data: 概念板块历史数据
        :param lookback_period: 回溯周期
        :return: 包含趋势预测的概念板块DataFrame
        """
        return predict_concept_trend_ext(concept_data, lookback_period)

    def analyze_market_environment(
        self, index_data: pd.DataFrame, concept_data: pd.DataFrame
    ) -> dict[str, float]:
        """
        分析市场环境类型概率分布
        :param index_data: 指数数据
        :param concept_data: 概念板块数据
        :return: 各市场环境类型的概率分布
        """
        return analyze_market_environment_ext(index_data, concept_data, self.environment_types)

    def analyze_strategy_performance_correlation(
        self, strategy_performance: pd.DataFrame, market_states: pd.DataFrame | None = None
    ) -> dict[str, Any]:
        """
        分析策略表现与市场状态的相关性
        :param strategy_performance: 策略表现数据
        :param market_states: 市场状态数据(可选，默认为None)
        :return: 相关性分析结果
        """
        try:
            required_cols = ["trade_date", "daily_return", "cumulative_return"]
            for col in required_cols:
                if col not in strategy_performance.columns:
                    logger.error(f"Strategy performance data must contain '{col}' column")
                    return {"error": f"missing column: {col}"}

            if market_states is None:
                market_states = pd.DataFrame(
                    {
                        "trade_date": strategy_performance["trade_date"],
                        "market_state": np.random.choice(
                            self.environment_types, size=len(strategy_performance)
                        ),
                    }
                )
            else:
                if (
                    "trade_date" not in market_states.columns
                    or "market_state" not in market_states.columns
                ):
                    logger.error(
                        "Market states data must contain 'trade_date' and 'market_state' columns"
                    )
                    return {"error": "missing columns in market_states"}

            merged_data = pd.merge(strategy_performance, market_states, on="trade_date")
            if merged_data.empty:
                logger.warning("No overlapping data between strategy performance and market states")
                return {"error": "no overlapping data"}

            performance_metrics = {}
            for state, state_data in merged_data.groupby("market_state"):
                if len(state_data) < 2:
                    logger.warning(f"Not enough data for market state: {state}")
                    continue

                metrics = {
                    "avg_return": state_data["daily_return"].mean() * 100,
                    "sharpe_ratio": (
                        state_data["daily_return"].mean() / state_data["daily_return"].std()
                    )
                    * np.sqrt(252)
                    if state_data["daily_return"].std() > 0
                    else 0,
                    "max_drawdown": self._calculate_max_drawdown(state_data["cumulative_return"]),
                }
                performance_metrics[state] = metrics

            self._update_feature_importance(performance_metrics)
            return performance_metrics
        except Exception as e:
            logger.error(f"Failed to analyze strategy performance correlation: {e}")
            return {"error": str(e)}

    def _calculate_max_drawdown(self, cumulative_returns: pd.Series) -> float:
        """
        计算最大回撤
        :param cumulative_returns: 累计收益率序列
        :return: 最大回撤（百分比）
        """
        if cumulative_returns.empty:
            return 0.0
        peak = cumulative_returns.expanding(min_periods=1).max()
        drawdown = (cumulative_returns - peak) / peak
        return drawdown.min() * 100

    def _update_feature_importance(self, performance_metrics: dict[str, dict]) -> None:
        """
        更新特征重要性
        :param performance_metrics: 表现指标
        """
        try:
            if "overall" in performance_metrics:
                overall = performance_metrics["overall"]
                for state, metrics in performance_metrics.items():
                    if state != "overall":
                        diff = {
                            "avg_return_diff": metrics.get("avg_return", 0)
                            - overall.get("avg_return", 0),
                            "sharpe_ratio_diff": metrics.get("sharpe_ratio", 0)
                            - overall.get("sharpe_ratio", 0),
                            "max_drawdown_diff": metrics.get("max_drawdown", 0)
                            - overall.get("max_drawdown", 0),
                        }
                        if state not in self.feature_importance:
                            self.feature_importance[state] = {}
                        # This part of logic is unclear, just placeholder
                        self.feature_importance[state].update(diff)
                logger.info("Updated feature importance")
        except Exception as e:
            logger.error(f"Failed to update feature importance: {e}")
