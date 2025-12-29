#!/usr/bin/env python3
"""MoE Expert Models - MoE专家模型

将现有的交易员重构为独立的专家模型，支持MoE架构
每个专家专注于特定的市场条件和交易策略
"""

import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from config.unified_config_v2 import get_moe_detailed_config

# 导入现有交易员 - 延迟导入避免循环依赖
# from strategies.moe.trader_stable import StableTrader
from strategies.moe.interfaces import (
    ActionType,
    ExpertPrediction,
    ExpertType,
    IExpertModel,
    ModelInfo,
)
from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


# 删除旧版本的ExpertPrediction定义，使用interfaces.py中的新版本


@dataclass
class ExpertPerformance:
    """专家性能指标"""

    expert_name: str
    total_predictions: int
    accuracy: float
    avg_return: float
    sharpe_ratio: float
    max_drawdown: float
    win_rate: float
    avg_confidence: float
    last_updated: datetime


class BaseExpert(ABC):
    """专家模型基类

    定义了所有专家模型的通用接口和行为
    """

    def __init__(
        self,
        expert_name: str,
        config: dict[str, Any],
        enable_audit: bool = True,
    ):
        """初始化专家模型

        Args:
            expert_name: 专家名称
            config: 专家配置
            enable_audit: 是否启用审计追踪

        """
        self.expert_name = expert_name
        self.config = config
        self.enable_audit = enable_audit

        # 性能跟踪
        self.prediction_history: list[ExpertPrediction] = []
        self.performance_metrics: ExpertPerformance | None = None

        # 模型版本
        self.model_version = config.get("version", "1.0.0")

        logger.info(f"专家模型 {expert_name} 初始化完成")

    def predict(
        self,
        market_data: pd.DataFrame,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str | None = None,
    ) -> ExpertPrediction:
        """预测流程模板方法 - 统一的预测流程

        这是一个模板方法，定义了预测的标准流程：
        1. 生成trace_id
        2. 检查市场适合度
        3. 执行专家特定的预测逻辑（子类实现）
        4. 记录审计日志
        5. 错误处理

        子类通过实现_execute_prediction来提供专家特定的预测逻辑。

        Args:
            market_data: 市场数据
            market_env: 市场环境
            stock_features: 股票特征
            trace_id: 审计追踪ID

        Returns:
            专家预测结果

        """
        if trace_id is None:
            trace_id = str(uuid.uuid4())

        try:
            # 1. 市场适合度检查
            market_suitability = self.is_suitable_for_market(market_env)

            # 2. 执行专家特定的预测逻辑（抽象方法，子类必须实现）
            prediction = self._execute_prediction(
                market_data,
                market_env,
                stock_features,
                trace_id,
                market_suitability,
            )

            # 3. 统一的审计逻辑
            if self.enable_audit:
                self.prediction_history.append(prediction)
                self._log_prediction(prediction, market_env, stock_features)

            return prediction

        except Exception as e:
            logger.error(f"{self.expert_name}专家预测失败: {e}", exc_info=True)
            return self._create_error_prediction(trace_id, str(e))

    @abstractmethod
    def _execute_prediction(
        self,
        market_data: pd.DataFrame,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str,
        market_suitability: float,
    ) -> ExpertPrediction:
        """执行预测的核心逻辑 - 子类必须实现

        这是抽象方法，每个专家子类必须实现自己特定的预测逻辑。

        Args:
            market_data: 市场数据
            market_env: 市场环境
            stock_features: 股票特征
            trace_id: 审计追踪ID
            market_suitability: 市场适合度评分

        Returns:
            专家预测结果

        """

    @abstractmethod
    def is_suitable_for_market(
        self,
        market_env: dict[str, Any],
    ) -> float:
        """判断专家是否适合当前市场环境

        Args:
            market_env: 市场环境

        Returns:
            适合度评分 (0.0-1.0)

        """

    def _log_prediction(
        self,
        prediction: ExpertPrediction,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
    ):
        """统一的日志记录 - 基类实现

        Args:
            prediction: 预测结果
            market_env: 市场环境
            stock_features: 股票特征

        """
        logger.info(
            f"{self.expert_name}专家预测 [expert_id={prediction.expert_id}]: "
            f"动作={prediction.action}, 置信度={prediction.confidence:.3f}, "
            f"预期收益={prediction.expected_return:.3f}, 风险={prediction.risk_score:.3f}",
        )

    def _create_error_prediction(self, trace_id: str, error_msg: str) -> ExpertPrediction:
        """统一的错误预测创建 - 基类实现

        Args:
            trace_id: 审计追踪ID
            error_msg: 错误消息

        Returns:
            错误预测结果

        """
        return ExpertPrediction(
            action=ActionType.HOLD,
            confidence=0.1,
            expected_return=0.0,
            risk_score=1.0,
            reasoning=f"预测错误: {error_msg}",
            expert_id=self.expert_name,
            expert_type=getattr(self, "expert_type", ExpertType.CUSTOM),
            prediction_timestamp=datetime.now(),
            model_version=self.model_version,
            trace_id=trace_id,
            selected_stocks=[],
            feature_importance={},
        )

    @abstractmethod
    def update_performance(self, actual_return: float, prediction: ExpertPrediction):
        """更新性能指标"""
        # 这里可以实现性能跟踪逻辑

    def get_performance_summary(self) -> dict[str, Any]:
        """获取性能摘要"""
        if not self.prediction_history:
            return {"expert_name": self.expert_name, "predictions": 0}

        confidences = [p.confidence for p in self.prediction_history]
        expected_returns = [p.expected_return for p in self.prediction_history]

        return {
            "expert_name": self.expert_name,
            "total_predictions": len(self.prediction_history),
            "avg_confidence": np.mean(confidences),
            "avg_expected_return": np.mean(expected_returns),
            "model_version": self.model_version,
        }


class StableExpert(BaseExpert):
    """稳健型专家

    基于StableTrader，专注于低风险、稳定收益的投资策略
    适合震荡市和熊市环境
    """

    def __init__(self, config: dict[str, Any]):
        super().__init__("stable", config)

        # 设置专家类型
        self.expert_type = ExpertType.STABLE

        # 初始化底层StableTrader
        self.trader_config = self._build_trader_config(config)
        self.stable_trader = None
        self._initialize_trader()

        # 稳健型专家的特定参数
        self.risk_aversion = config.get("risk_aversion", 1.5)
        self.min_confidence_threshold = config.get("min_confidence_threshold", 0.6)
        self.max_position_size = config.get("max_position_size", 0.3)

        logger.info(f"稳健型专家初始化完成，风险厌恶系数: {self.risk_aversion}")

    def _build_trader_config(self, config: dict[str, Any]) -> dict[str, Any]:
        """构建StableTrader配置"""
        return {
            "trader_id": f"stable_expert_{uuid.uuid4().hex[:8]}",
            "version": self.model_version,
            "model_type": config.get("model_type", "PPO"),
            "enable_fundamental": config.get("enable_fundamental", True),
            "fundamental_weight": config.get("fundamental_weight", 0.15),
            # 训练域边界：StableTrader 的新闻/政策特征需要通过注入提供；专家模型默认关闭该特征
            "enable_news_policy_features": False,
            "window_size": config.get("window_size", 30),
            "total_timesteps": config.get("total_timesteps", 100000),
        }

    def _initialize_trader(self):
        """初始化底层交易员"""
        try:
            # 延迟导入避免循环依赖
            from strategies.ai_traders.trader_stable import StableTrader

            self.stable_trader = StableTrader(self.trader_config)
            logger.info("StableTrader初始化成功")
        except Exception as e:
            logger.error(f"StableTrader初始化失败: {e}")
            self.stable_trader = None

    def _execute_prediction(
        self,
        market_data: pd.DataFrame,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str,
        market_suitability: float,
    ) -> ExpertPrediction:
        """稳健型专家预测的核心逻辑

        重点关注风险控制和稳定收益
        """
        # 如果市场不适合，返回保守决策
        if market_suitability < 0.3:
            return self._create_conservative_prediction(trace_id, market_suitability)

        # 使用底层交易员进行预测（如果可用）
        if self.stable_trader and hasattr(self.stable_trader, "predict_action"):
            # 准备观察数据
            obs = self._prepare_observation(market_data, stock_features)
            action = self.stable_trader.predict_action(obs)

            # 转换为专家预测格式
            prediction = self._convert_trader_action(
                action,
                market_env,
                stock_features,
                trace_id,
                market_suitability,
            )
        else:
            # 使用规则基础的预测逻辑
            prediction = self._rule_based_prediction(
                market_data,
                market_env,
                stock_features,
                trace_id,
                market_suitability,
            )

        return prediction

    def _prepare_observation(
        self,
        market_data: pd.DataFrame,
        stock_features: dict[str, Any],
    ) -> np.ndarray:
        """准备观察数据"""
        # 简化的观察数据准备
        features = []

        # 技术指标
        if not market_data.empty:
            latest = market_data.iloc[-1]
            features.extend(
                [
                    latest.get("close", 0),
                    latest.get("volume", 0),
                    latest.get("rsi14", 50),
                    latest.get("macd", 0),
                    latest.get("ma20", 0),
                ]
            )

        # 股票特征
        features.extend(
            [
                stock_features.get("pe_ratio", 15),
                stock_features.get("pb_ratio", 2),
                stock_features.get("volatility", 0.2),
            ]
        )

        # 填充到固定长度
        while len(features) < 20:
            features.append(0.0)

        return np.array(features[:20], dtype=np.float32)

    def _convert_trader_action(
        self,
        action: np.ndarray,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str,
        market_suitability: float,
    ) -> ExpertPrediction:
        """将交易员动作转换为专家预测"""
        action_int = int(action[0]) if isinstance(action, np.ndarray) else int(action)

        # 动作映射
        action_map = {0: ActionType.HOLD, 1: ActionType.BUY, 2: ActionType.SELL}
        mapped_action = action_map.get(action_int, ActionType.HOLD)

        # 计算置信度（基于市场适合度和风险评估）
        base_confidence = market_suitability * 0.7 + 0.3
        risk_adjustment = 1.0 - stock_features.get("volatility", 0.2)
        confidence = min(0.95, base_confidence * risk_adjustment)

        # 计算预期收益（保守估计）
        expected_return = self._calculate_expected_return(action_int, stock_features)

        # 风险评分
        risk_score = self._calculate_risk_score(stock_features, market_env)

        # 决策理由
        reasoning = self._generate_reasoning(action_int, market_env, stock_features)

        return ExpertPrediction(
            action=mapped_action,
            confidence=confidence,
            expected_return=expected_return,
            risk_score=risk_score,
            reasoning=reasoning,
            expert_id=self.expert_name,
            expert_type=ExpertType.STABLE,
            prediction_timestamp=datetime.now(),
            model_version=self.model_version,
            feature_importance=stock_features.copy(),
            trace_id=trace_id,
        )

    def _rule_based_prediction(
        self,
        market_data: pd.DataFrame,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str,
        market_suitability: float,
    ) -> ExpertPrediction:
        """基于规则的预测逻辑"""
        # 获取关键指标
        pe_ratio = stock_features.get("pe_ratio", 15)
        pb_ratio = stock_features.get("pb_ratio", 2)
        rsi = stock_features.get("rsi14", 50)
        volatility = stock_features.get("volatility", 0.2)

        # 稳健型决策逻辑
        action = ActionType.HOLD  # 默认持有
        confidence = 0.5
        reasoning = "基于规则的保守决策"

        # 买入条件：低估值 + 低风险
        if (
            pe_ratio < 20
            and pb_ratio < 3
            and rsi < 40
            and volatility < 0.25
            and market_suitability > 0.5
        ):
            action = ActionType.BUY
            confidence = min(0.8, market_suitability + 0.2)
            reasoning = "低估值低风险买入机会"

        # 卖出条件：高估值或高风险
        elif pe_ratio > 30 or pb_ratio > 5 or rsi > 70 or volatility > 0.4:
            action = ActionType.SELL
            confidence = min(0.7, 0.9 - volatility)
            reasoning = "高估值或高风险卖出信号"

        expected_return = self._calculate_expected_return(action, stock_features)
        risk_score = self._calculate_risk_score(stock_features, market_env)

        return ExpertPrediction(
            action=action,
            confidence=confidence,
            expected_return=expected_return,
            risk_score=risk_score,
            reasoning=reasoning,
            expert_id=self.expert_name,
            expert_type=ExpertType.STABLE,
            prediction_timestamp=datetime.now(),
            model_version=self.model_version,
            feature_importance=stock_features.copy(),
            trace_id=trace_id,
            selected_stocks=[],
        )

    def _calculate_expected_return(
        self,
        action: ActionType,
        stock_features: dict[str, Any],
    ) -> float:
        """计算预期收益（保守估计）"""
        if action == ActionType.HOLD:
            return 0.0
        if action == ActionType.BUY:
            # 基于估值和技术指标的保守收益预期
            pe_factor = max(0.5, 25 / max(stock_features.get("pe_ratio", 15), 1))
            rsi_factor = max(0.5, (50 - stock_features.get("rsi14", 50)) / 50 + 1)
            return min(0.08, pe_factor * rsi_factor * 0.05)  # 最大8%预期收益
        # Sell
        return 0.02  # 避险收益

    def _calculate_risk_score(
        self,
        stock_features: dict[str, Any],
        market_env: dict[str, Any],
    ) -> float:
        """计算风险评分"""
        volatility = stock_features.get("volatility", 0.2)
        market_volatility = market_env.get("volatility", 0.2)

        # 综合风险评分
        risk_score = (volatility * 0.6 + market_volatility * 0.4) * self.risk_aversion
        return min(1.0, risk_score)

    def _generate_reasoning(
        self,
        action: int,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
    ) -> str:
        """生成决策理由"""
        action_names = {0: "持有", 1: "买入", 2: "卖出"}
        action_name = action_names.get(action, "未知")

        pe_ratio = stock_features.get("pe_ratio", 15)
        volatility = stock_features.get("volatility", 0.2)
        market_regime = market_env.get("regime", "unknown")

        return (
            f"稳健型专家决策: {action_name} | "
            f"PE={pe_ratio:.1f}, 波动率={volatility:.2f}, "
            f"市场状态={market_regime}"
        )

    def is_suitable_for_market(self, market_env: dict[str, Any]) -> float:
        """判断稳健型专家是否适合当前市场

        稳健型专家适合：
        - 震荡市场
        - 低波动率环境
        - 熊市后期
        """
        volatility = market_env.get("volatility", 0.2)
        trend_strength = market_env.get("trend_strength", 0.0)
        market_sentiment = market_env.get("market_sentiment", 0.0)

        # 适合度计算
        volatility_score = max(0, 1 - volatility * 2)  # 低波动率更适合
        trend_score = max(0, 1 - abs(trend_strength))  # 弱趋势更适合
        sentiment_score = max(0, 0.5 - market_sentiment * 0.5)  # 中性偏悲观更适合

        suitability = volatility_score * 0.4 + trend_score * 0.3 + sentiment_score * 0.3
        return min(1.0, max(0.0, suitability))

    def _create_conservative_prediction(
        self,
        trace_id: str,
        market_suitability: float,
    ) -> ExpertPrediction:
        """创建保守预测"""
        return ExpertPrediction(
            action=ActionType.HOLD,
            confidence=0.3,
            expected_return=0.0,
            risk_score=0.8,
            reasoning=f"市场不适合稳健策略(适合度={market_suitability:.2f})，保持观望",
            expert_id=self.expert_name,
            expert_type=ExpertType.STABLE,
            prediction_timestamp=datetime.now(),
            model_version=self.model_version,
            trace_id=trace_id,
            selected_stocks=[],
        )


class TrendExpert(BaseExpert):
    """趋势型专家模型

    基于TrendTrader，专注于趋势识别和动量捕捉
    适用于牛市和明确趋势市场
    """

    def __init__(self, config: dict[str, Any]):
        super().__init__("trend", config)

        # 设置专家类型
        self.expert_type = ExpertType.TREND

        # 趋势型专家的特定参数
        self.trend_sensitivity = config.get("trend_sensitivity", 0.7)
        self.momentum_threshold = config.get("momentum_threshold", 0.05)
        self.trend_confirmation_period = config.get("trend_confirmation_period", 5)

        # 初始化底层TrendTrader
        self.trend_trader = None
        try:
            from strategies.ai_traders.trader_trend import TrendTrader

            # 构建TrendTrader配置
            trend_config = {
                "models": {
                    "default_model_type": config.get("model_type", "PPO"),
                    "PPO": {
                        "policy": "MlpPolicy",
                        "verbose": config.get("verbose", 0),
                    },
                },
                "env": {
                    "lookback_window": config.get("lookback_window", 20),
                    "initial_balance": config.get("initial_balance", 100000),
                    "transaction_cost": config.get("transaction_cost", 0.001),
                },
            }

            self.trend_trader = TrendTrader(config=trend_config)
            logger.info("TrendExpert初始化成功，集成TrendTrader")

        except ImportError as e:
            logger.warning(f"无法导入TrendTrader: {e}")
        except Exception as e:
            logger.error(f"初始化TrendTrader失败: {e}")

        logger.info(f"趋势型专家初始化完成，趋势敏感度: {self.trend_sensitivity}")

    def _execute_prediction(
        self,
        market_data: pd.DataFrame,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str,
        market_suitability: float,
    ) -> ExpertPrediction:
        """趋势型专家预测的核心逻辑

        重点关注趋势识别和动量捕捉
        """
        # 趋势分析
        trend_analysis = self._analyze_trend(market_data, stock_features)

        # 使用底层TrendTrader进行预测（如果可用）
        if self.trend_trader and hasattr(self.trend_trader, "predict"):
            try:
                # 准备观察数据
                obs = self._prepare_observation(market_data, stock_features)
                action, _ = self.trend_trader.predict(obs, deterministic=True)

                # 转换为专家预测格式
                prediction = self._convert_trader_action(
                    action,
                    trend_analysis,
                    market_env,
                    stock_features,
                    trace_id,
                    market_suitability,
                )
            except Exception as e:
                logger.warning(f"TrendTrader预测失败，使用规则预测: {e}")
                prediction = self._rule_based_trend_prediction(
                    trend_analysis,
                    market_env,
                    stock_features,
                    trace_id,
                    market_suitability,
                )
        else:
            # 使用规则基础的趋势预测
            prediction = self._rule_based_trend_prediction(
                trend_analysis,
                market_env,
                stock_features,
                trace_id,
                market_suitability,
            )

        return prediction

    def _prepare_observation(
        self,
        market_data: pd.DataFrame,
        stock_features: dict[str, Any],
    ) -> np.ndarray:
        """准备 TrendTrader 所需的 observation（简化版，保持与 StableExpert 一致的输入形状）。"""
        features: list[float] = []

        if not market_data.empty:
            latest = market_data.iloc[-1]
            features.extend(
                [
                    float(latest.get("close", 0) or 0),
                    float(latest.get("volume", 0) or 0),
                    float(latest.get("rsi14", 50) or 50),
                    float(latest.get("macd", 0) or 0),
                    float(latest.get("ma20", 0) or 0),
                ],
            )

        features.extend(
            [
                float(stock_features.get("pe_ratio", 15) or 15),
                float(stock_features.get("pb_ratio", 2) or 2),
                float(stock_features.get("volatility", 0.2) or 0.2),
            ],
        )

        while len(features) < 20:
            features.append(0.0)

        return np.asarray(features[:20], dtype=np.float32)

    def _convert_trader_action(
        self,
        action: np.ndarray,
        trend_analysis: dict[str, Any],
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str,
        market_suitability: float,
    ) -> ExpertPrediction:
        """将 TrendTrader 输出动作转换为 ExpertPrediction（对齐 TrendExpert 语义）。"""
        action_int = int(action[0]) if isinstance(action, np.ndarray) else int(action)
        action_map = {0: ActionType.HOLD, 1: ActionType.BUY, 2: ActionType.SELL}
        mapped_action = action_map.get(action_int, ActionType.HOLD)

        trend_strength = float(trend_analysis.get("trend_strength", 0.0) or 0.0)
        momentum = float(trend_analysis.get("momentum", 0.0) or 0.0)
        volatility = float(market_env.get("volatility", 0.5) or 0.5)

        base_confidence = market_suitability * 0.7 + 0.3
        confidence = min(0.95, base_confidence * (1.0 - volatility * 0.3))

        expected_return = self._calculate_trend_expected_return(
            mapped_action,
            trend_strength,
            momentum,
        )
        risk_score = self._calculate_trend_risk_score(
            stock_features,
            market_env,
            volatility,
        )

        return ExpertPrediction(
            action=mapped_action,
            confidence=confidence,
            expected_return=expected_return,
            risk_score=risk_score,
            reasoning=f"TrendTrader动作映射: {mapped_action.value}",
            expert_id=self.expert_name,
            expert_type=ExpertType.TREND,
            prediction_timestamp=datetime.now(),
            model_version=self.model_version,
            feature_importance={
                "trend_strength": trend_strength,
                "momentum": momentum,
                "volatility": volatility,
            },
            trace_id=trace_id,
            selected_stocks=[],
        )

    def _analyze_trend(
        self,
        market_data: pd.DataFrame,
        stock_features: dict[str, Any],
    ) -> dict[str, Any]:
        """分析市场趋势

        Args:
            market_data: 市场数据
            stock_features: 股票特征

        Returns:
            Dict[str, Any]: 趋势分析结果

        """
        try:
            if market_data.empty:
                return {"trend_direction": "neutral", "trend_strength": 0.0, "momentum": 0.0}

            # 计算价格动量
            close_prices = (
                market_data["close"] if "close" in market_data.columns else market_data.iloc[:, -1]
            )

            # 短期和长期移动平均
            ma_short = close_prices.rolling(window=5).mean()
            ma_long = close_prices.rolling(window=20).mean()

            # 趋势方向
            current_price = close_prices.iloc[-1]
            ma_short_current = ma_short.iloc[-1]
            ma_long_current = ma_long.iloc[-1]

            if ma_short_current > ma_long_current and current_price > ma_short_current:
                trend_direction = "up"
                trend_strength = min(
                    1.0,
                    (ma_short_current - ma_long_current) / ma_long_current * 10,
                )
            elif ma_short_current < ma_long_current and current_price < ma_short_current:
                trend_direction = "down"
                trend_strength = min(
                    1.0,
                    (ma_long_current - ma_short_current) / ma_long_current * 10,
                )
            else:
                trend_direction = "neutral"
                trend_strength = 0.0

            # 动量计算
            price_change = (
                (current_price - close_prices.iloc[-5]) / close_prices.iloc[-5]
                if len(close_prices) >= 5
                else 0.0
            )
            momentum = np.tanh(price_change * 10)  # 标准化到[-1, 1]

            return {
                "trend_direction": trend_direction,
                "trend_strength": abs(trend_strength),
                "momentum": momentum,
                "ma_short": ma_short_current,
                "ma_long": ma_long_current,
                "current_price": current_price,
            }

        except Exception as e:
            logger.error(f"趋势分析失败: {e}")
            return {"trend_direction": "neutral", "trend_strength": 0.0, "momentum": 0.0}

    def _rule_based_trend_prediction(
        self,
        trend_analysis: dict[str, Any],
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str,
        market_suitability: float,
    ) -> ExpertPrediction:
        """基于规则的趋势预测"""
        try:
            trend_direction = trend_analysis.get("trend_direction", "neutral")
            trend_strength = trend_analysis.get("trend_strength", 0.0)
            momentum = trend_analysis.get("momentum", 0.0)

            # 生成交易信号
            if trend_direction == "up" and trend_strength > self.momentum_threshold:
                action = ActionType.BUY
                position_size = min(0.8, trend_strength * market_suitability)
                confidence = min(0.9, trend_strength + market_suitability * 0.3)
                reasoning = f"上升趋势买入: 强度{trend_strength:.3f}, 动量{momentum:.3f}"
            elif trend_direction == "down" and trend_strength > self.momentum_threshold:
                action = ActionType.SELL
                position_size = -min(0.6, trend_strength * market_suitability)  # 做空仓位较保守
                confidence = min(0.8, trend_strength + market_suitability * 0.2)
                reasoning = f"下降趋势卖出: 强度{trend_strength:.3f}, 动量{momentum:.3f}"
            else:
                action = ActionType.HOLD
                position_size = 0.0
                confidence = 0.5
                reasoning = f"趋势不明确持有: 方向{trend_direction}, 强度{trend_strength:.3f}"

            # 风险调整
            volatility = market_env.get("volatility", 0.5)
            if volatility > 0.8:  # 高波动时降低仓位
                position_size *= 0.7
                confidence *= 0.9

            # 计算预期收益和风险评分
            expected_return = self._calculate_trend_expected_return(
                action,
                trend_strength,
                momentum,
            )
            risk_score = self._calculate_trend_risk_score(
                stock_features,
                market_env,
                volatility,
            )

            return ExpertPrediction(
                action=action,
                confidence=confidence,
                expected_return=expected_return,
                risk_score=risk_score,
                reasoning=reasoning,
                expert_id=self.expert_name,
                expert_type=ExpertType.TREND,
                prediction_timestamp=datetime.now(),
                model_version=self.model_version,
                feature_importance={
                    "trend_direction": trend_direction,
                    "trend_strength": trend_strength,
                    "momentum": momentum,
                    "volatility": volatility,
                },
                trace_id=trace_id,
                selected_stocks=[],
            )

        except Exception as e:
            logger.error(f"规则趋势预测失败: {e}")
            return self._create_error_prediction(trace_id, str(e))

    def _calculate_trend_expected_return(
        self,
        action: ActionType,
        trend_strength: float,
        momentum: float,
    ) -> float:
        """计算趋势型专家的预期收益"""
        if action == ActionType.HOLD:
            return 0.0
        if action == ActionType.BUY:
            # 基于趋势强度和动量的收益预期
            return min(0.15, trend_strength * 0.1 + abs(momentum) * 0.05)
        # SELL
        return min(0.08, trend_strength * 0.05 + abs(momentum) * 0.03)

    def _calculate_trend_risk_score(
        self,
        stock_features: dict[str, Any],
        market_env: dict[str, Any],
        volatility: float,
    ) -> float:
        """计算趋势型专家的风险评分"""
        base_risk = volatility * 0.6
        market_risk = market_env.get("market_volatility", 0.3) * 0.4
        return min(1.0, base_risk + market_risk)

    def _analyze_trend_numeric(
        self,
        market_data: pd.DataFrame,
        stock_features: dict[str, Any],
    ) -> dict[str, Any]:
        """分析趋势"""
        if market_data.empty:
            return {"trend_direction": 0, "trend_strength": 0, "momentum": 0}

        # 计算趋势指标
        if len(market_data) >= 20:
            recent_data = market_data.tail(20)
            price_change = (
                recent_data["close"].iloc[-1] - recent_data["close"].iloc[0]
            ) / recent_data["close"].iloc[0]

            # 趋势方向
            trend_direction = (
                1
                if price_change > self.momentum_threshold
                else (-1 if price_change < -self.momentum_threshold else 0)
            )

            # 趋势强度
            trend_strength = min(1.0, abs(price_change) * 10)

            # 动量
            momentum = stock_features.get("price_momentum", price_change)
        else:
            trend_direction = 0
            trend_strength = 0
            momentum = 0

        return {
            "trend_direction": trend_direction,
            "trend_strength": trend_strength,
            "momentum": momentum,
            "macd": stock_features.get("macd", 0),
            "rsi": stock_features.get("rsi14", 50),
        }

    def _generate_trend_prediction(
        self,
        trend_analysis: dict[str, Any],
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str,
        market_suitability: float,
    ) -> ExpertPrediction:
        """生成趋势预测"""
        trend_direction = trend_analysis["trend_direction"]
        trend_strength = trend_analysis["trend_strength"]
        momentum = trend_analysis["momentum"]

        # 决策逻辑
        action = 0  # 默认持有
        confidence = 0.5
        reasoning = "趋势不明确，保持观望"

        # 强上升趋势 -> 买入
        if (
            trend_direction > 0
            and trend_strength > 0.3
            and momentum > 0.02
            and market_suitability > 0.4
        ):
            action = 1
            confidence = min(0.9, trend_strength + market_suitability * 0.5)
            reasoning = f"强上升趋势，动量={momentum:.3f}"

        # 强下降趋势 -> 卖出
        elif trend_direction < 0 and trend_strength > 0.3 and momentum < -0.02:
            action = 2
            confidence = min(0.8, trend_strength + 0.2)
            reasoning = f"强下降趋势，动量={momentum:.3f}"

        # 计算预期收益
        expected_return = self._calculate_trend_return(action, trend_analysis, stock_features)

        # 风险评分
        risk_score = self._calculate_trend_risk(trend_analysis, market_env)

        # 动作映射
        action_map = {0: "hold", 1: "buy", 2: "sell"}

        return ExpertPrediction(
            action=ActionType(action_map[action]),
            confidence=confidence,
            expected_return=expected_return,
            risk_score=risk_score,
            reasoning=reasoning,
            expert_id=self.expert_name,
            expert_type=ExpertType.OPPORTUNISTIC,
            prediction_timestamp=datetime.now(),
            model_version=self.model_version,
            feature_importance=stock_features.copy(),
        )

    def _calculate_trend_return(
        self,
        action: int,
        trend_analysis: dict[str, Any],
        stock_features: dict[str, Any],
    ) -> float:
        """计算趋势预期收益"""
        if action == 0:  # Hold
            return 0.0
        if action == 1:  # Buy
            # 基于趋势强度的收益预期
            trend_strength = trend_analysis["trend_strength"]
            momentum = trend_analysis["momentum"]
            return min(0.15, trend_strength * momentum * 20)  # 最大15%预期收益
        # Sell
        return 0.01  # 避险收益

    def _calculate_trend_risk(
        self,
        trend_analysis: dict[str, Any],
        market_env: dict[str, Any],
    ) -> float:
        """计算趋势风险"""
        trend_strength = trend_analysis["trend_strength"]
        market_volatility = market_env.get("volatility", 0.2)

        # 趋势越强，风险相对越低
        trend_risk = max(0.2, 1 - trend_strength)
        volatility_risk = market_volatility

        return min(1.0, (trend_risk + volatility_risk) / 2)

    def is_suitable_for_market(self, market_env: dict[str, Any]) -> float:
        """判断趋势型专家是否适合当前市场

        趋势型专家适合：
        - 明确趋势的市场
        - 中等波动率环境
        - 牛市或熊市
        """
        trend_strength = abs(market_env.get("trend_strength", 0.0))
        volatility = market_env.get("volatility", 0.2)
        market_sentiment = market_env.get("market_sentiment", 0.0)

        # 适合度计算
        trend_score = trend_strength  # 趋势越强越适合
        volatility_score = max(0, 1 - abs(volatility - 0.3) * 2)  # 中等波动率最适合
        sentiment_score = min(1.0, abs(market_sentiment) + 0.3)  # 极端情绪更适合

        suitability = trend_score * 0.5 + volatility_score * 0.3 + sentiment_score * 0.2
        return min(1.0, max(0.0, suitability))


class OpportunisticExpert(BaseExpert):
    """机会型专家

    基于OpportunisticTrader，专注于高盈亏比的短期机会
    适合事件驱动和高波动率环境
    """

    def __init__(self, config: dict[str, Any]):
        super().__init__("opportunistic", config)

        # 设置专家类型
        self.expert_type = ExpertType.OPPORTUNISTIC

        # 初始化底层OpportunisticTrader
        self.trader_config = self._build_trader_config(config)
        self.opportunistic_trader = None
        self._initialize_trader()

        # 机会型专家的特定参数
        self.opportunity_threshold = config.get("opportunity_threshold", 0.8)
        self.risk_tolerance = config.get("risk_tolerance", 2.0)
        self.min_return_threshold = config.get("min_return_threshold", 0.05)

        logger.info(f"机会型专家初始化完成，机会阈值: {self.opportunity_threshold}")

    def _build_trader_config(self, config: dict[str, Any]) -> dict[str, Any]:
        """构建OpportunisticTrader配置"""
        return {
            "trader_id": f"opportunistic_expert_{uuid.uuid4().hex[:8]}",
            "version": self.model_version,
            "model_type": config.get("model_type", "SAC"),
            "enable_fundamental": config.get("enable_fundamental", False),
            "window_size": config.get("window_size", 20),
            "total_timesteps": config.get("total_timesteps", 50000),
        }

    def _initialize_trader(self):
        """初始化底层交易员"""
        try:
            from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

            self.opportunistic_trader = OpportunisticTrader(self.trader_config)
            logger.info("OpportunisticTrader初始化成功")
        except ImportError as e:
            logger.warning(f"无法导入OpportunisticTrader: {e}")
            self.opportunistic_trader = None
        except Exception as e:
            logger.error(f"OpportunisticTrader初始化失败: {e}")
            self.opportunistic_trader = None

    def _execute_prediction(
        self,
        market_data: pd.DataFrame,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str,
        market_suitability: float,
    ) -> ExpertPrediction:
        """机会型专家预测的核心逻辑

        重点关注高盈亏比机会和事件驱动
        """
        # 机会识别
        opportunity_analysis = self._identify_opportunities(
            market_data,
            market_env,
            stock_features,
        )

        # 生成预测
        prediction = self._generate_opportunity_prediction(
            opportunity_analysis,
            market_env,
            stock_features,
            trace_id,
            market_suitability,
        )

        return prediction

    def _identify_opportunities(
        self,
        market_data: pd.DataFrame,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
    ) -> dict[str, Any]:
        """识别交易机会"""
        # 波动率机会
        volatility = stock_features.get("volatility", 0.2)
        volatility_opportunity = 1.0 if volatility > 0.4 else (volatility / 0.4)

        # 情绪极端机会
        market_sentiment = market_env.get("market_sentiment", 0.0)
        sentiment_opportunity = min(1.0, abs(market_sentiment))

        # 技术指标机会
        rsi = stock_features.get("rsi14", 50)
        rsi_opportunity = 1.0 if (rsi < 30 or rsi > 70) else 0.0

        # 成交量异常机会
        volume_ratio = stock_features.get("volume_ratio", 1.0)
        volume_opportunity = min(1.0, max(0, volume_ratio - 1.5) / 2.0)

        # 综合机会评分
        total_opportunity = (
            volatility_opportunity * 0.3
            + sentiment_opportunity * 0.3
            + rsi_opportunity * 0.2
            + volume_opportunity * 0.2
        )

        return {
            "total_opportunity": total_opportunity,
            "volatility_opportunity": volatility_opportunity,
            "sentiment_opportunity": sentiment_opportunity,
            "rsi_opportunity": rsi_opportunity,
            "volume_opportunity": volume_opportunity,
            "risk_reward_ratio": self._calculate_risk_reward_ratio(stock_features, market_env),
        }

    def _calculate_risk_reward_ratio(
        self,
        stock_features: dict[str, Any],
        market_env: dict[str, Any],
    ) -> float:
        """计算风险收益比"""
        volatility = stock_features.get("volatility", 0.2)
        expected_move = volatility * 0.1  # 预期价格变动

        # 简化的风险收益比计算
        potential_reward = expected_move * 2  # 假设2倍波动率为潜在收益
        potential_risk = expected_move  # 1倍波动率为潜在风险

        return potential_reward / max(potential_risk, 0.01)

    def _generate_opportunity_prediction(
        self,
        opportunity_analysis: dict[str, Any],
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str,
        market_suitability: float,
    ) -> ExpertPrediction:
        """生成机会预测"""
        total_opportunity = opportunity_analysis["total_opportunity"]
        risk_reward_ratio = opportunity_analysis["risk_reward_ratio"]

        # 决策逻辑
        action = ActionType.HOLD  # 默认持有
        confidence = 0.5
        reasoning = "未发现明确机会"

        # 高机会 + 好的风险收益比 -> 买入
        if (
            total_opportunity > self.opportunity_threshold
            and risk_reward_ratio > 2.0
            and market_suitability > 0.3
        ):
            rsi = stock_features.get("rsi14", 50)
            if rsi < 40:  # 超卖机会
                action = ActionType.BUY
                confidence = min(0.9, total_opportunity + 0.1)
                reasoning = f"超卖反弹机会，机会评分={total_opportunity:.2f}"
            elif rsi > 60:  # 超买风险
                action = ActionType.SELL
                confidence = min(0.8, total_opportunity)
                reasoning = f"超买回调风险，机会评分={total_opportunity:.2f}"

        # 极端情况的反向操作
        elif total_opportunity > 0.9:
            market_sentiment = market_env.get("market_sentiment", 0.0)
            if market_sentiment < -0.8:  # 极度悲观时买入
                action = ActionType.BUY
                confidence = 0.7
                reasoning = "极度悲观情绪反转机会"
            elif market_sentiment > 0.8:  # 极度乐观时卖出
                action = ActionType.SELL
                confidence = 0.7
                reasoning = "极度乐观情绪回调风险"

        # 计算预期收益
        expected_return = self._calculate_opportunity_return(
            action,
            opportunity_analysis,
            stock_features,
        )

        # 风险评分
        risk_score = self._calculate_opportunity_risk(opportunity_analysis, market_env)

        return ExpertPrediction(
            action=action,
            confidence=confidence,
            expected_return=expected_return,
            risk_score=risk_score,
            reasoning=reasoning,
            expert_id=self.expert_name,
            expert_type=ExpertType.OPPORTUNISTIC,
            prediction_timestamp=datetime.now(),
            model_version=self.model_version,
            feature_importance=stock_features.copy(),
        )

    def _calculate_opportunity_return(
        self,
        action: ActionType,
        opportunity_analysis: dict[str, Any],
        stock_features: dict[str, Any],
    ) -> float:
        """计算机会预期收益"""
        if action == ActionType.HOLD:
            return 0.0
        if action == ActionType.BUY:
            # 基于机会评分和风险收益比的收益预期
            opportunity_score = opportunity_analysis["total_opportunity"]
            risk_reward_ratio = opportunity_analysis["risk_reward_ratio"]
            return min(0.20, opportunity_score * 0.15 + risk_reward_ratio * 0.02)
        # SELL
        return min(0.10, opportunity_analysis["total_opportunity"] * 0.08)

    def _calculate_opportunity_risk(
        self,
        opportunity_analysis: dict[str, Any],
        market_env: dict[str, Any],
    ) -> float:
        """计算机会风险"""
        volatility_opportunity = opportunity_analysis["volatility_opportunity"]
        market_volatility = market_env.get("volatility", 0.2)

        # 机会型策略风险较高
        base_risk = 0.6
        volatility_risk = volatility_opportunity * 0.3
        market_risk = market_volatility * 0.1

        return min(1.0, base_risk + volatility_risk + market_risk)

    def is_suitable_for_market(self, market_env: dict[str, Any]) -> float:
        """判断机会型专家是否适合当前市场

        机会型专家适合：
        - 高波动率环境
        - 极端情绪市场
        - 事件驱动时期
        """
        volatility = market_env.get("volatility", 0.2)
        market_sentiment = abs(market_env.get("market_sentiment", 0.0))
        volume_surge = market_env.get("volume_ratio", 1.0)

        # 适合度计算
        volatility_score = min(1.0, volatility * 2.5)  # 高波动率更适合
        sentiment_score = market_sentiment  # 极端情绪更适合
        volume_score = min(1.0, max(0, volume_surge - 1.0))  # 成交量放大更适合

        suitability = volatility_score * 0.4 + sentiment_score * 0.4 + volume_score * 0.2
        return min(1.0, max(0.0, suitability))


class CompatibilityExpert(IExpertModel):
    """轻量专家：用于测试/兼容路径，输出简单分数与置信度。"""

    def __init__(self, expert_type: ExpertType):
        self.expert_type = expert_type
        self.is_trained = False
        self._model_info = ModelInfo(
            model_id=f"{expert_type.value}_compat",
            model_name=f"{expert_type.value}_expert",
            model_type=expert_type,
            version="compat-1.0",
        )

    def predict(
        self,
        market_data: Any,
        stock_codes: list[str] | tuple[str, ...] | None = None,
        *args: Any,
        **kwargs: Any,
    ) -> dict[str, dict[str, float]]:
        """返回按股票的分数与置信度字典。"""
        codes: list[str] = []
        if stock_codes:
            codes = list(dict.fromkeys(stock_codes))
        elif isinstance(market_data, (list, tuple)):
            codes = list(dict.fromkeys(market_data))
        elif isinstance(market_data, pd.DataFrame) and "stock_code" in market_data.columns:
            codes = list(dict.fromkeys(market_data["stock_code"].tolist()))

        if not codes:
            codes = ["UNKNOWN"]

        base_confidence = 0.8
        scores = {
            code: {
                "score": float((idx + 1) / max(len(codes), 1)),
                "confidence": base_confidence,
            }
            for idx, code in enumerate(codes)
        }
        return scores

    def get_model_info(self) -> ModelInfo:
        return self._model_info

    def update_weights(self, performance_feedback: Any) -> bool:  # noqa: D401
        return True

    def get_confidence_threshold(self) -> float:  # noqa: D401
        return 0.5

    def is_ready(self) -> bool:  # noqa: D401
        return True


class ExpertModelFactory:
    """专家模型工厂"""

    @staticmethod
    def create_expert(expert_type: ExpertType | str, config: dict[str, Any]) -> IExpertModel:
        """创建专家模型实例

        Args:
            expert_type: 专家类型枚举
            config: 专家配置

        Returns:
            专家模型实例

        """
        # 兼容非 dict 配置（例如测试传入的 config_manager/Mock）：返回轻量专家
        if not isinstance(config, dict):
            return CompatibilityExpert(
                expert_type if isinstance(expert_type, ExpertType) else ExpertType(expert_type),
            )

        if isinstance(expert_type, str):
            try:
                expert_type = ExpertType(expert_type)
            except Exception as e:
                raise ValueError(f"不支持的专家类型: {expert_type}") from e

        # 对尚无专用实现的专家类型使用兼容专家
        if expert_type in {ExpertType.VALUE, ExpertType.MOMENTUM, ExpertType.VOLATILITY}:
            return CompatibilityExpert(expert_type)

        if expert_type == ExpertType.STABLE:
            from strategies.ai_traders.trader_stable import StableTrader

            cfg = dict(config)
            cfg.setdefault("enable_news_policy_features", False)
            return StableTrader(cfg)
        if expert_type == ExpertType.OPPORTUNISTIC:
            from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

            return OpportunisticTrader(config)
        if expert_type == ExpertType.TREND:
            from strategies.ai_traders.trader_trend import TrendTrader

            return TrendTrader(config)
        if expert_type == ExpertType.EXPLORER:
            # 暂时使用TrendTrader作为Explorer的实现
            from strategies.ai_traders.trader_trend import TrendTrader

            return TrendTrader(config)
        if expert_type == ExpertType.CUSTOM:
            # 自定义专家类型，使用StableTrader作为默认实现
            from strategies.ai_traders.trader_stable import StableTrader

            cfg = dict(config)
            cfg.setdefault("enable_news_policy_features", False)
            return StableTrader(cfg)
        raise ValueError(f"不支持的专家类型: {getattr(expert_type, 'value', expert_type)}")

    @staticmethod
    def create_all_experts(config: dict[str, Any] | None = None) -> dict[str, IExpertModel]:
        """创建所有专家模型

        Args:
            config: 可选的配置字典

        Returns:
            专家模型字典

        """
        if config is None:
            config = {}

        # 从MoE配置中获取专家配置
        try:
            detailed_config = get_moe_detailed_config()
            if detailed_config and "expert_models" in detailed_config:
                expert_configs = detailed_config["expert_models"]
            else:
                expert_configs = {}
        except Exception as e:
            logger.warning(f"加载专家配置失败，使用默认配置: {e}")
            expert_configs = {}

        experts = {}
        expert_types = [
            ExpertType.STABLE,
            ExpertType.TREND,
            ExpertType.OPPORTUNISTIC,
            ExpertType.EXPLORER,
            ExpertType.VALUE,
            ExpertType.MOMENTUM,
            ExpertType.VOLATILITY,
        ]

        for expert_type in expert_types:
            try:
                # 合并配置
                expert_config = {
                    **expert_configs.get(f"{expert_type.value}_expert", {}),
                    **config.get(expert_type.value, {}),
                }

                expert = ExpertModelFactory.create_expert(expert_type, expert_config)
                experts[expert_type.value] = expert

                logger.info(f"成功创建{expert_type.value}专家模型")

            except Exception as e:
                logger.error(f"创建{expert_type.value}专家模型失败: {e}")

        return experts


# 便捷函数
def create_expert_ensemble(config: dict[str, Any] | None = None) -> dict[str, IExpertModel]:
    """创建专家集合的便捷函数

    Args:
        config: 可选的配置字典

    Returns:
        专家模型字典

    """
    return ExpertModelFactory.create_all_experts(config)


def get_expert_predictions(
    experts: dict[str, BaseExpert],
    market_data: pd.DataFrame,
    market_env: dict[str, Any],
    stock_features: dict[str, Any],
    trace_id: str | None = None,
) -> dict[str, ExpertPrediction]:
    """获取所有专家的预测结果

    Args:
        experts: 专家模型字典
        market_data: 市场数据
        market_env: 市场环境
        stock_features: 股票特征
        trace_id: 审计追踪ID

    Returns:
        专家预测结果字典

    """
    predictions = {}

    for expert_name, expert in experts.items():
        try:
            prediction = expert.predict(market_data, market_env, stock_features, trace_id)
            predictions[expert_name] = prediction
        except Exception as e:
            logger.error(f"专家{expert_name}预测失败: {e}")

    return predictions


# 导出所有专家类和工厂类
__all__ = [
    "BaseExpert",
    "ExpertModelFactory",
    "ExpertPrediction",
    "OpportunisticExpert",
    "StableExpert",
    "TrendExpert",
]
