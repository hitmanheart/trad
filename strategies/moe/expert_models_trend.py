"""
文件路径：strategies/moe/expert_models_trend.py
文件名：expert_models_trend.py
主要职责：趋势型专家实现（从 expert_models.py 拆分，保持语义不变）。
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import numpy as np
import pandas as pd

from .interfaces import ActionType, ExpertPrediction, ExpertType
from zinfra.logging.log_config import get_logger

from .expert_models_base import BaseExpert

logger = get_logger(__name__)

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

            # 注入 artifact store 并加载最新 RL 模型
            # 临时方案：fix-xuangu-1 阶段 2B 会将 Expert 重构为因子截面排序
            try:
                if (
                    hasattr(self.trend_trader, "set_model_artifact_store")
                    and hasattr(self.trend_trader, "load_model")
                ):
                    from zinfra.persistence.model_artifact_store import ModelArtifactStore
                    from zinfra.persistence.model_artifact_utils import find_latest_rl_model

                    store = ModelArtifactStore()
                    self.trend_trader.set_model_artifact_store(store)
                    latest_id = find_latest_rl_model(store, "trend")
                    if latest_id:
                        loaded = self.trend_trader.load_model(model_id=latest_id)
                        if not loaded:
                            logger.warning("TrendTrader RL 模型加载失败，将使用默认 HOLD 策略")
                    else:
                        logger.warning("未找到 TrendTrader RL 模型，将使用默认 HOLD 策略")
                else:
                    logger.info(
                        "TrendTrader 不支持模型持久化接口（非 BaseEnvTrader），跳过 RL 模型加载",
                    )
            except Exception as e:
                logger.warning(f"TrendTrader RL 模型加载跳过: {e}")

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
        action: ActionType | str,
        trend_strength: float,
        momentum: float,
    ) -> float:
        """计算趋势型专家的预期收益"""
        action_enum = ActionType(action) if isinstance(action, str) else action
        if action_enum == ActionType.HOLD:
            return 0.0
        if action_enum == ActionType.BUY:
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
