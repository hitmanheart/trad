"""
文件路径：strategies/moe/expert_models_stable.py
文件名：expert_models_stable.py
主要职责：稳健型专家实现（从 expert_models.py 拆分，保持语义不变）。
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

class StableExpert(BaseExpert):
    """稳健型专家

    基于 StableTrader 的历史兼容推理壳，专注于低风险、稳定收益的投资策略。

    边界说明：
    - 这里只是历史 MoE 稳健专家的兼容复用面，不是正式 4 trader runtime 主链；
    - 当前允许它继续存在的唯一原因，是复用 `StableTrader.predict_action(...)` 历史推理壳；
    - 若未来继续退役 legacy 兼容链，应优先从这里收口，而不是把正式 trader/runtime 再接回旧 MoE 路径。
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
        """初始化底层交易员并尝试加载最新 RL 模型。

        临时方案：fix-xuangu-1 阶段 2B 会将 Expert 重构为因子截面排序，届时本方法会被替换。
        当前这里只允许作为历史 MoE 兼容面复用 `StableTrader.predict_action(...)`。
        """
        try:
            # 延迟导入避免循环依赖
            from strategies.ai_traders.trader_stable import StableTrader

            self.stable_trader = StableTrader(self.trader_config)
            logger.info("StableTrader初始化成功")

            # 注入 artifact store 并加载最新 RL 模型
            try:
                from zinfra.persistence.model_artifact_store import ModelArtifactStore
                from zinfra.persistence.model_artifact_utils import find_latest_rl_model

                store = ModelArtifactStore()
                if hasattr(self.stable_trader, "set_model_artifact_store"):
                    self.stable_trader.set_model_artifact_store(store)
                else:
                    logger.warning("StableTrader 不支持注入 IModelArtifactStore，跳过模型加载")
                    return
                latest_id = find_latest_rl_model(store, "stable")
                if latest_id:
                    loaded = self.stable_trader.load_model(model_id=latest_id)
                    if not loaded:
                        logger.warning("StableTrader RL 模型加载失败，将使用默认 HOLD 策略")
                else:
                    logger.warning("未找到 StableTrader RL 模型，将使用默认 HOLD 策略")
            except Exception as e:
                logger.warning(f"StableTrader RL 模型加载跳过: {e}")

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
        expected_return = self._calculate_expected_return(mapped_action, stock_features)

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
        action: ActionType | str,
        stock_features: dict[str, Any],
    ) -> float:
        """计算预期收益（保守估计）"""
        action_enum = ActionType(action) if isinstance(action, str) else action
        if action_enum == ActionType.HOLD:
            return 0.0
        if action_enum == ActionType.BUY:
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
