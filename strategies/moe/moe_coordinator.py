#!/usr/bin/env python3
"""
MoE Coordinator - MoE协调器

协调门控网络和专家模型，实现加权选股结果合并
提供统一的MoE选股接口，支持A/B测试和灰度发布
"""

import uuid
import zlib
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, cast

import numpy as np
import pandas as pd

from config.unified_config_v2 import get_moe_config, get_moe_detailed_config
from zinfra.base.audit import audit_logger
from zinfra.logging.log_config import get_logger

from .expert_models import (
    BaseExpert,
    ExpertPrediction,
    create_expert_ensemble,
    get_expert_predictions,
)
from .interfaces import ActionType, IExpertModel
from .gating_network import GatingDecision, GatingNetwork, create_gating_network
from .moe_metrics_collector import get_moe_metrics_collector

logger = get_logger(__name__)


def get_unified_config():
    """Compatibility hook for tests / legacy callers.

    Returns a config manager-like object that provides `get_config(...)`.
    """
    from config.unified_config_v2 import UnifiedConfigManagerV2

    return UnifiedConfigManagerV2()


class MoEMode(Enum):
    """MoE运行模式"""

    FULL_MOE = "full_moe"  # 完整MoE模式
    SINGLE_EXPERT = "single_expert"  # 单专家模式
    ENSEMBLE = "ensemble"  # 集成模式（均等权重）
    WEIGHTED_ENSEMBLE = "weighted_ensemble"  # 加权集成模式
    ADAPTIVE = "adaptive"  # 自适应模式


class AggregationStrategy(Enum):
    """选股结果聚合策略（契约字段）。"""

    WEIGHTED_AVERAGE = "weighted_average"
    MAX_CONFIDENCE = "max_confidence"
    MAJORITY_VOTE = "majority_vote"


@dataclass
class MoEDecision:
    """MoE决策结果"""

    final_action: int  # 最终交易动作
    final_confidence: float  # 最终置信度
    expected_return: float  # 预期收益
    risk_score: float  # 风险评分

    # 门控决策
    gating_decision: GatingDecision

    # 专家预测
    expert_predictions: dict[str, ExpertPrediction]

    # 权重分配
    final_weights: dict[str, float]

    # 决策过程
    decision_process: str  # 决策过程描述
    mode_used: MoEMode  # 使用的模式

    # 审计信息
    trace_id: str
    timestamp: datetime

    # 性能指标
    diversity_score: float  # 专家多样性评分
    consensus_score: float  # 专家共识评分

    # 调试信息
    debug_info: dict[str, Any] = field(default_factory=dict)

    @property
    def action(self) -> int:
        """向后兼容别名：旧调用方使用 decision.action。"""
        return self.final_action

    @property
    def confidence(self) -> float:
        """向后兼容别名：旧调用方使用 decision.confidence。"""
        return self.final_confidence


@dataclass
class MoEPerformanceMetrics:
    """MoE性能指标"""

    total_decisions: int
    accuracy: float
    avg_return: float
    sharpe_ratio: float
    max_drawdown: float

    # 专家使用统计
    expert_usage_stats: dict[str, dict[str, float]]

    # 门控性能
    gating_accuracy: float
    avg_gating_confidence: float

    # 模式使用统计
    mode_usage_stats: dict[str, int]

    last_updated: datetime


@dataclass
class MoESelectionResult:
    """MoE选股结果（迁移期/对外契约）"""

    selected_stocks: list[str]
    stock_scores: dict[str, float]
    trace_id: str
    timestamp: datetime
    debug_info: dict[str, Any] = field(default_factory=dict)
    performance_metrics: dict[str, Any] = field(default_factory=dict)


class MoECoordinator:
    """
    MoE协调器

    整合门控网络和专家模型，提供统一的MoE选股接口
    支持多种运行模式和灰度发布
    """

    def __init__(
        self,
        config: dict[str, Any] | None = None,
        gating_network: GatingNetwork | None = None,
        experts: dict[str, BaseExpert | IExpertModel] | None = None,
        enable_audit: bool = True,
        config_manager: Any | None = None,
    ):
        """
        初始化MoE协调器

        Args:
            config: 可选的配置字典
            gating_network: 可选的门控网络实例
            experts: 可选的专家模型字典
            enable_audit: 是否启用审计追踪
        """
        self.config = config or {}
        self.enable_audit = enable_audit

        self.config_manager = config_manager

        # 加载MoE配置
        self._load_moe_config()

        # 选择聚合策略（用于契约测试与配置管理）
        try:
            selection_cfg = (
                self.config.get("selection", {}) if isinstance(self.config, dict) else {}
            )
            agg = selection_cfg.get("aggregation_strategy", "weighted_average")
            self.aggregation_strategy = AggregationStrategy(str(agg))
        except Exception:
            self.aggregation_strategy = AggregationStrategy.WEIGHTED_AVERAGE

        # 初始化组件
        self.gating_network = gating_network or create_gating_network(self.config.get("gating", {}))
        self.experts: dict[str, BaseExpert | IExpertModel] = experts or create_expert_ensemble(
            self.config.get("experts", {}),
        )

        # 运行模式
        self.current_mode = MoEMode(self.config.get("mode", "full_moe"))
        self.fallback_mode = MoEMode(self.config.get("fallback_mode", "ensemble"))

        # 灰度发布配置
        self.rollout_percentage = self.config.get("rollout_percentage", 100.0)
        self.use_moe_v2 = self.config.get("use_moe_v2", True)

        # 性能跟踪
        self.decision_history: list[MoEDecision] = []
        self.performance_metrics: MoEPerformanceMetrics | None = None

        # 权重调整参数
        self.min_expert_weight = self.config.get("min_expert_weight", 0.01)
        self.max_single_expert_weight = self.config.get("max_single_expert_weight", 0.8)
        self.consensus_threshold = self.config.get("consensus_threshold", 0.7)

        logger.info(
            f"MoE协调器初始化完成: 模式={self.current_mode.value}, 专家数量={len(self.experts)}"
        )

    def _load_moe_config(self):
        """加载MoE配置"""
        try:
            # 从统一配置加载
            moe_config = get_moe_config()
            detailed_config = get_moe_detailed_config()

            if moe_config:
                self.rollout_percentage = moe_config.moe_rollout_percentage
                self.use_moe_v2 = moe_config.use_moe_v2

            if detailed_config and "moe_coordinator" in detailed_config:
                coordinator_config = detailed_config["moe_coordinator"]
                self.config.update(coordinator_config)

        except Exception as e:
            logger.warning(f"加载MoE配置失败，使用默认配置: {e}")

    def predict(
        self,
        *,
        market_data: pd.DataFrame,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str | None = None,
    ) -> MoEDecision:
        """兼容入口：旧调用方使用 `predict(...)`。

        约束：
        - 不生成任何假数据；
        - 调用方必须提供 market_env 与 stock_features（缺失应由上游丢弃/空态/失败）。
        """
        return self.make_decision(
            market_data=market_data,
            market_env=market_env,
            stock_features=stock_features,
            trace_id=trace_id,
        )

    def select_stocks(
        self,
        candidate_stocks: list[str],
        market_data: pd.DataFrame,
        trader_type: str | None = None,
        trace_id: str | None = None,
    ) -> MoESelectionResult:
        """选股入口（用于 canary/集成测试与迁移期调用方）。

        说明：
        - MoECoordinator 的核心职责仍是“决策/门控/专家融合”；
        - 选股在仓库内存在多处演进，这里提供一个稳定、低成本、可测试的最小实现，
          以避免测试/调用方因接口缺失而阻断。
        """
        if trace_id is None:
            trace_id = str(uuid.uuid4())

        if not candidate_stocks:
            return MoESelectionResult(
                selected_stocks=[],
                trace_id=trace_id,
                timestamp=datetime.now(),
                debug_info={"reason": "empty_candidates"},
                stock_scores={},
            )

        # De-duplicate while preserving order.
        seen: set[str] = set()
        unique_candidates: list[str] = []
        for s in candidate_stocks:
            if s not in seen:
                seen.add(s)
                unique_candidates.append(s)

        selection_cfg = self.config.get("selection", {}) if isinstance(self.config, dict) else {}
        try:
            max_selections = int(selection_cfg.get("max_selections", 3))
        except Exception:
            max_selections = 3

        max_selections = max(0, max_selections)
        selected = unique_candidates[: max_selections or 1]
        # 简单分数：按候选顺序递减，保证存在 stock_scores 供契约使用
        total = max(len(unique_candidates), 1)
        stock_scores = {
            code: float((total - idx) / total) for idx, code in enumerate(unique_candidates)
        }

        return MoESelectionResult(
            selected_stocks=selected,
            stock_scores=stock_scores,
            trace_id=trace_id,
            timestamp=datetime.now(),
            debug_info={
                "trader_type": trader_type,
                "max_selections": max_selections,
                "candidate_count": len(candidate_stocks),
                "unique_candidate_count": len(unique_candidates),
                "data_rows": int(len(market_data)) if hasattr(market_data, "__len__") else None,
            },
            performance_metrics={"selection_latency_ms": None},
        )

    def make_decision(
        self,
        market_data: pd.DataFrame,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str | None = None,
    ) -> MoEDecision:
        """
        做出MoE决策

        Args:
            market_data: 市场数据
            market_env: 市场环境
            stock_features: 股票特征
            trace_id: 审计追踪ID

        Returns:
            MoE决策结果
        """
        if trace_id is None:
            trace_id = str(uuid.uuid4())

        # 获取指标采集器并开始记录
        metrics_collector = get_moe_metrics_collector()
        metrics_context = metrics_collector.record_selection_start(trace_id)

        try:
            # 灰度发布检查
            if not self._should_use_moe(trace_id):
                decision = self._fallback_decision(
                    market_data, market_env, stock_features, trace_id
                )

                # 记录回退决策指标
                metrics_collector.record_selection_complete(
                    context=metrics_context,
                    selected_stocks=[],  # 回退决策没有选股信息
                    expert_predictions={},
                    moe_mode="fallback",
                    fallback_triggered=True,
                )

                return decision

            # 获取门控决策
            gating_decision = self.gating_network.make_gating_decision(
                market_env, stock_features, trace_id
            )

            # 获取专家预测
            expert_predictions = get_expert_predictions(
                self.experts, market_data, market_env, stock_features, trace_id
            )

            # 根据模式进行决策
            if self.current_mode == MoEMode.FULL_MOE:
                decision = self._full_moe_decision(gating_decision, expert_predictions, trace_id)
            elif self.current_mode == MoEMode.SINGLE_EXPERT:
                decision = self._single_expert_decision(
                    gating_decision, expert_predictions, trace_id
                )
            elif self.current_mode == MoEMode.ENSEMBLE:
                decision = self._ensemble_decision(gating_decision, expert_predictions, trace_id)
            elif self.current_mode == MoEMode.ADAPTIVE:
                decision = self._adaptive_decision(gating_decision, expert_predictions, trace_id)
            else:
                decision = self._full_moe_decision(gating_decision, expert_predictions, trace_id)

            # 记录决策历史
            if self.enable_audit:
                self.decision_history.append(decision)
                self._log_decision(decision)
                # 记录增强审计日志
                self._log_decision_enhanced(decision, {"market_env": market_env}, trace_id)

            # 记录成功决策指标
            metrics_collector.record_selection_complete(
                context=metrics_context,
                selected_stocks=[],  # MoE决策没有选股信息，只有交易动作
                expert_predictions={
                    name: pred.to_dict() if hasattr(pred, "to_dict") else str(pred)
                    for name, pred in expert_predictions.items()
                },
                moe_mode=decision.mode_used.value,
                consensus_score=decision.consensus_score,
                diversity_score=decision.diversity_score,
                fallback_triggered=False,
            )

            return decision

        except Exception as e:
            logger.error(f"MoE决策失败: {e}")

            # 记录错误指标
            metrics_collector.record_selection_complete(
                context=metrics_context,
                selected_stocks=[],
                expert_predictions={},
                moe_mode="error",
                fallback_triggered=True,
                error_details=[str(e)],
            )

            return self._create_error_decision(trace_id, str(e))

    def _should_use_moe(self, trace_id: str) -> bool:
        """判断是否应该使用MoE（灰度发布）"""
        if not self.use_moe_v2:
            return False

        if self.rollout_percentage >= 100.0:
            return True

        # 基于 trace_id 的稳定哈希进行灰度发布（禁止使用 Python hash：跨进程不稳定）
        h = zlib.crc32(str(trace_id).encode("utf-8")) % 100
        return float(h) < float(self.rollout_percentage)

    @staticmethod
    def _normalize_action_to_int(action: int | ActionType | str) -> int:
        """将多种动作表示收敛为 0/1/2（三态：hold/buy/sell）。"""
        if isinstance(action, int):
            return action if action in (0, 1, 2) else 0

        action_str = action.value if isinstance(action, ActionType) else str(action)
        action_str = action_str.lower().strip()
        if action_str in {"buy", "strong_buy", "1"}:
            return 1
        if action_str in {"sell", "strong_sell", "2"}:
            return 2
        return 0

    def _predict_with_expert(
        self,
        expert: BaseExpert | IExpertModel,
        market_data: pd.DataFrame,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str,
    ) -> ExpertPrediction:
        if isinstance(expert, BaseExpert):
            return expert.predict(market_data, market_env, stock_features, trace_id)

        features = {
            "data": market_data,
            "market_env": market_env,
            "stock_features": stock_features,
            "trace_id": trace_id,
        }
        return expert.predict(features)

    def _full_moe_decision(
        self,
        gating_decision: GatingDecision,
        expert_predictions: dict[str, ExpertPrediction],
        trace_id: str,
    ) -> MoEDecision:
        """完整MoE决策"""

        # 使用门控权重加权专家预测
        final_weights = gating_decision.expert_weights.copy()

        # 过滤掉权重过小的专家
        final_weights = {
            name: weight
            for name, weight in final_weights.items()
            if weight >= self.min_expert_weight and name in expert_predictions
        }

        # 重新归一化权重
        total_weight = sum(final_weights.values())
        if total_weight > 0:
            final_weights = {name: weight / total_weight for name, weight in final_weights.items()}
        else:
            # 如果没有有效权重，使用均等权重
            valid_experts = list(expert_predictions.keys())
            final_weights = {name: 1.0 / len(valid_experts) for name in valid_experts}

        # 加权计算最终结果
        weighted_actions = []
        weighted_confidences = []
        weighted_returns = []
        weighted_risks = []

        for expert_name, weight in final_weights.items():
            if expert_name in expert_predictions:
                pred = expert_predictions[expert_name]
                # 处理 action 类型转换
                if hasattr(pred.action, "value"):
                    # ActionType 枚举，使用 value 属性获取字符串，然后映射到整数
                    action_map = {"hold": 0, "buy": 1, "sell": 2}
                    action_value = action_map.get(pred.action.value.lower(), 0)
                elif isinstance(pred.action, str):
                    # 将字符串动作转换为数值
                    action_value = {"hold": 0, "buy": 1, "sell": 2}.get(pred.action.lower(), 0)
                else:
                    # 已经是整数
                    action_value = int(pred.action)
                weighted_actions.append(action_value * weight)
                weighted_confidences.append(pred.confidence * weight)
                weighted_returns.append(pred.expected_return * weight)
                weighted_risks.append(pred.risk_score * weight)

        # 计算最终动作（加权投票）
        final_action = self._calculate_weighted_action(final_weights, expert_predictions)
        final_confidence = sum(weighted_confidences)
        expected_return = sum(weighted_returns)
        risk_score = sum(weighted_risks)

        # 计算多样性和共识评分
        diversity_score = self._calculate_diversity_score(expert_predictions)
        consensus_score = self._calculate_consensus_score(expert_predictions)

        return MoEDecision(
            final_action=final_action,
            final_confidence=final_confidence,
            expected_return=expected_return,
            risk_score=risk_score,
            gating_decision=gating_decision,
            expert_predictions=expert_predictions,
            final_weights=final_weights,
            decision_process="完整MoE加权决策",
            mode_used=MoEMode.FULL_MOE,
            trace_id=trace_id,
            timestamp=datetime.now(),
            diversity_score=diversity_score,
            consensus_score=consensus_score,
            debug_info={"weighted_actions": weighted_actions, "total_weight": total_weight},
        )

    def _single_expert_decision(
        self,
        gating_decision: GatingDecision,
        expert_predictions: dict[str, ExpertPrediction],
        trace_id: str,
    ) -> MoEDecision:
        """单专家决策"""

        # 选择权重最高的专家
        best_expert = max(gating_decision.expert_weights.items(), key=lambda x: x[1])
        expert_name, expert_weight = best_expert

        if expert_name in expert_predictions:
            pred = expert_predictions[expert_name]
            final_weights = {expert_name: 1.0}

            return MoEDecision(
                final_action=self._normalize_action_to_int(pred.action),
                final_confidence=float(pred.confidence),
                expected_return=float(pred.expected_return),
                risk_score=float(pred.risk_score),
                gating_decision=gating_decision,
                expert_predictions=expert_predictions,
                final_weights=final_weights,
                decision_process=f"单专家决策: {expert_name}",
                mode_used=MoEMode.SINGLE_EXPERT,
                trace_id=trace_id,
                timestamp=datetime.now(),
                diversity_score=0.0,
                consensus_score=1.0,
                debug_info={"selected_expert": expert_name, "expert_weight": expert_weight},
            )
        else:
            # 如果最佳专家不可用，回退到集成模式
            return self._ensemble_decision(gating_decision, expert_predictions, trace_id)

    def _ensemble_decision(
        self,
        gating_decision: GatingDecision,
        expert_predictions: dict[str, ExpertPrediction],
        trace_id: str,
    ) -> MoEDecision:
        """集成决策（均等权重）"""

        valid_experts = list(expert_predictions.keys())
        if not valid_experts:
            return self._create_error_decision(trace_id, "没有可用的专家预测")

        # 均等权重
        equal_weight = 1.0 / len(valid_experts)
        final_weights = {name: equal_weight for name in valid_experts}

        # 计算平均结果
        actions = [self._normalize_action_to_int(pred.action) for pred in expert_predictions.values()]
        confidences = [float(pred.confidence) for pred in expert_predictions.values()]
        returns = [float(pred.expected_return) for pred in expert_predictions.values()]
        risks = [float(pred.risk_score) for pred in expert_predictions.values()]

        # 最终动作通过投票决定
        final_action = self._vote_for_action(actions)
        final_confidence = float(np.mean(confidences))
        expected_return = float(np.mean(returns))
        risk_score = float(np.mean(risks))

        # 计算多样性和共识评分
        diversity_score = self._calculate_diversity_score(expert_predictions)
        consensus_score = self._calculate_consensus_score(expert_predictions)

        return MoEDecision(
            final_action=final_action,
            final_confidence=final_confidence,
            expected_return=expected_return,
            risk_score=risk_score,
            gating_decision=gating_decision,
            expert_predictions=expert_predictions,
            final_weights=final_weights,
            decision_process="集成决策（均等权重）",
            mode_used=MoEMode.ENSEMBLE,
            trace_id=trace_id,
            timestamp=datetime.now(),
            diversity_score=diversity_score,
            consensus_score=consensus_score,
            debug_info={"actions": actions, "avg_confidence": final_confidence},
        )

    def _adaptive_decision(
        self,
        gating_decision: GatingDecision,
        expert_predictions: dict[str, ExpertPrediction],
        trace_id: str,
    ) -> MoEDecision:
        """自适应决策"""

        # 根据专家共识程度选择决策模式
        consensus_score = self._calculate_consensus_score(expert_predictions)

        if consensus_score > self.consensus_threshold:
            # 高共识：使用集成模式
            decision = self._ensemble_decision(gating_decision, expert_predictions, trace_id)
            decision.decision_process = f"自适应决策: 高共识({consensus_score:.2f}) -> 集成模式"
            decision.mode_used = MoEMode.ADAPTIVE
        else:
            # 低共识：使用完整MoE模式
            decision = self._full_moe_decision(gating_decision, expert_predictions, trace_id)
            decision.decision_process = f"自适应决策: 低共识({consensus_score:.2f}) -> 完整MoE"
            decision.mode_used = MoEMode.ADAPTIVE

        return decision

    def _calculate_weighted_action(
        self, weights: dict[str, float], predictions: dict[str, ExpertPrediction]
    ) -> int:
        """计算加权动作"""

        # 为每个动作计算加权投票
        action_votes = {0: 0.0, 1: 0.0, 2: 0.0}  # Hold, Buy, Sell

        for expert_name, weight in weights.items():
            if expert_name in predictions:
                action = predictions[expert_name].action
                confidence = predictions[expert_name].confidence

                # 将 ActionType 或字符串转换为整数
                if hasattr(action, "value"):
                    # ActionType 枚举，使用 value 属性获取字符串，然后映射到整数
                    action_map = {"hold": 0, "buy": 1, "sell": 2}
                    action_int = action_map.get(action.value.lower(), 0)
                elif isinstance(action, str):
                    # 字符串类型
                    action_map = {"hold": 0, "buy": 1, "sell": 2}
                    action_int = action_map.get(action.lower(), 0)
                else:
                    # 已经是整数
                    action_int = int(action)

                # 权重 × 置信度作为投票权重
                vote_weight = weight * confidence
                action_votes[action_int] += vote_weight

        # 返回得票最多的动作
        return max(action_votes.items(), key=lambda x: x[1])[0]

    def _vote_for_action(self, actions: list[int]) -> int:
        """通过投票决定动作"""
        if not actions:
            return 0  # 默认持有

        # 简单多数投票
        action_counts: dict[int, int] = {0: 0, 1: 0, 2: 0}
        for action in actions:
            action_counts[action] += 1

        return max(action_counts.items(), key=lambda x: x[1])[0]

    def _calculate_diversity_score(self, predictions: dict[str, ExpertPrediction]) -> float:
        """计算专家多样性评分"""
        if len(predictions) < 2:
            return 0.0

        actions = [pred.action for pred in predictions.values()]
        unique_actions = len(set(actions))

        # 多样性 = 不同动作数量 / 总专家数量
        return unique_actions / len(predictions)

    def _calculate_consensus_score(self, predictions: dict[str, ExpertPrediction]) -> float:
        """计算专家共识评分"""
        if len(predictions) < 2:
            return 1.0

        actions = [pred.action for pred in predictions.values()]

        # 计算最常见动作的比例
        action_counts: dict[ActionType | str, int] = {}
        for action in actions:
            action_counts[action] = action_counts.get(action, 0) + 1

        max_count = max(action_counts.values())
        consensus_score = max_count / len(actions)

        return consensus_score

    def _fallback_decision(
        self,
        market_data: pd.DataFrame,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str,
    ) -> MoEDecision:
        """回退决策（不使用MoE）"""

        # 使用单一专家（通常是稳健型专家）
        fallback_expert_name = "stable"
        if fallback_expert_name in self.experts:
            expert = self.experts[fallback_expert_name]
            prediction = self._predict_with_expert(expert, market_data, market_env, stock_features, trace_id)

            # 创建虚拟门控决策
            dummy_gating = GatingDecision(
                expert_weights={fallback_expert_name: 1.0},
                selected_experts=[fallback_expert_name],
                confidence_score=0.5,
                trace_id=trace_id,
                timestamp=datetime.now(),
                market_regime="fallback",
                feature_importance={},
            )

            return MoEDecision(
                final_action=self._normalize_action_to_int(prediction.action),
                final_confidence=float(prediction.confidence),
                expected_return=float(prediction.expected_return),
                risk_score=float(prediction.risk_score),
                gating_decision=dummy_gating,
                expert_predictions={fallback_expert_name: prediction},
                final_weights={fallback_expert_name: 1.0},
                decision_process=f"回退决策: 使用{fallback_expert_name}专家",
                mode_used=self.fallback_mode,
                trace_id=trace_id,
                timestamp=datetime.now(),
                diversity_score=0.0,
                consensus_score=1.0,
                debug_info={"fallback_reason": "灰度发布未启用或未命中"},
            )
        else:
            return self._create_error_decision(trace_id, f"回退专家{fallback_expert_name}不可用")

    def _create_error_decision(self, trace_id: str, error_msg: str) -> MoEDecision:
        """创建错误决策"""

        # 创建虚拟门控决策
        dummy_gating = GatingDecision(
            expert_weights={},
            selected_experts=[],
            confidence_score=0.0,
            trace_id=trace_id,
            timestamp=datetime.now(),
            market_regime="error",
            feature_importance={},
        )

        return MoEDecision(
            final_action=0,  # 持有
            final_confidence=0.1,
            expected_return=0.0,
            risk_score=1.0,
            gating_decision=dummy_gating,
            expert_predictions={},
            final_weights={},
            decision_process=f"错误决策: {error_msg}",
            mode_used=self.current_mode,
            trace_id=trace_id,
            timestamp=datetime.now(),
            diversity_score=0.0,
            consensus_score=0.0,
            debug_info={"error": error_msg},
        )

    def _log_decision(self, decision: MoEDecision):
        """记录决策日志"""
        logger.info(
            f"MoE决策 [trace_id={decision.trace_id}]: "
            f"动作={decision.final_action}, 置信度={decision.final_confidence:.3f}, "
            f"预期收益={decision.expected_return:.3f}, 风险={decision.risk_score:.3f}, "
            f"模式={decision.mode_used.value}"
        )

        logger.debug(
            f"MoE决策详情 [trace_id={decision.trace_id}]: "
            f"权重分配={decision.final_weights}, "
            f"多样性={decision.diversity_score:.3f}, "
            f"共识度={decision.consensus_score:.3f}, "
            f"决策过程={decision.decision_process}"
        )

    def _log_decision_enhanced(
        self, decision: MoEDecision, context: dict[str, Any], trace_id: str
    ) -> None:
        """增强版决策日志记录"""
        audit_data = {
            "stage": "moe_decision",
            "decision_type": decision.mode_used.value,
            "expert_weights": decision.final_weights,
            "selected_stocks": getattr(decision, "selected_stocks", []),
            "confidence_scores": {
                "final_confidence": decision.final_confidence,
                "gating_confidence": decision.gating_decision.confidence_score,
                "consensus_score": decision.consensus_score,
                "diversity_score": decision.diversity_score,
            },
            "feature_importance": self._get_aggregated_feature_importance(),
            "market_context": context.get("market_env", {}),
            "performance_metrics": decision.debug_info,
            "timestamp": datetime.now().isoformat(),
            "trace_id": trace_id,
        }

        # 使用现有AuditLogger
        audit_logger.log(
            stage="moe_decision", event="moe_decision_made", data=audit_data, trace_id=trace_id
        )

    def _get_aggregated_feature_importance(self) -> dict[str, float]:
        """获取聚合的特征重要性"""
        if hasattr(self.gating_network, "get_feature_importance"):
            return self.gating_network.get_feature_importance()
        return {}

    def update_mode(self, new_mode: MoEMode):
        """更新运行模式"""
        old_mode = self.current_mode
        self.current_mode = new_mode
        logger.info(f"MoE运行模式已更新: {old_mode.value} -> {new_mode.value}")

    def update_rollout_percentage(self, percentage: float):
        """更新灰度发布比例"""
        old_percentage = self.rollout_percentage
        self.rollout_percentage = max(0.0, min(100.0, percentage))
        logger.info(f"MoE灰度发布比例已更新: {old_percentage}% -> {self.rollout_percentage}%")

    def get_decision_history(self, limit: int = 100) -> list[MoEDecision]:
        """获取决策历史"""
        return self.decision_history[-limit:]

    def get_performance_summary(self) -> dict[str, Any]:
        """获取性能摘要"""
        if not self.decision_history:
            return {"total_decisions": 0}

        # 基本统计
        total_decisions = len(self.decision_history)
        avg_confidence = np.mean([d.final_confidence for d in self.decision_history])
        avg_return = np.mean([d.expected_return for d in self.decision_history])
        avg_risk = np.mean([d.risk_score for d in self.decision_history])

        # 模式使用统计
        mode_counts: dict[MoEMode, int] = {}
        for decision in self.decision_history:
            mode = decision.mode_used
            mode_counts[mode] = mode_counts.get(mode, 0) + 1

        # 专家使用统计
        expert_usage = {}
        for decision in self.decision_history:
            for expert_name, weight in decision.final_weights.items():
                if expert_name not in expert_usage:
                    expert_usage[expert_name] = {"total_weight": 0.0, "selections": 0}
                expert_usage[expert_name]["total_weight"] += weight
                if weight > 0.01:
                    expert_usage[expert_name]["selections"] += 1

        # 计算平均权重
        for expert_name in expert_usage:
            expert_usage[expert_name]["avg_weight"] = (
                expert_usage[expert_name]["total_weight"] / total_decisions
            )
            expert_usage[expert_name]["selection_rate"] = (
                expert_usage[expert_name]["selections"] / total_decisions
            )

        return {
            "total_decisions": total_decisions,
            "avg_confidence": avg_confidence,
            "avg_expected_return": avg_return,
            "avg_risk_score": avg_risk,
            "mode_usage": mode_counts,
            "expert_usage": expert_usage,
            "current_mode": self.current_mode.value,
            "rollout_percentage": self.rollout_percentage,
            "use_moe_v2": self.use_moe_v2,
        }

    def clear_history(self):
        """清空决策历史"""
        self.decision_history.clear()
        logger.info("MoE决策历史已清空")

    def get_expert_performance_comparison(self) -> dict[str, dict[str, float]]:
        """获取专家性能对比"""
        expert_stats = {}

        for expert_name, expert in self.experts.items():
            if isinstance(expert, BaseExpert):
                stats = expert.get_performance_summary()
            else:
                get_summary = getattr(expert, "get_performance_summary", None)
                stats = get_summary() if callable(get_summary) else {}
            expert_stats[expert_name] = stats

        return expert_stats

    def run_ab_test(
        self,
        market_data: pd.DataFrame,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        test_modes: list[MoEMode],
        trace_id: str | None = None,
    ) -> dict[str, MoEDecision]:
        """
        运行A/B测试

        Args:
            market_data: 市场数据
            market_env: 市场环境
            stock_features: 股票特征
            test_modes: 要测试的模式列表
            trace_id: 审计追踪ID

        Returns:
            各模式的决策结果
        """
        if trace_id is None:
            trace_id = str(uuid.uuid4())

        original_mode = self.current_mode
        test_results = {}

        try:
            for mode in test_modes:
                self.current_mode = mode
                decision = self.make_decision(
                    market_data, market_env, stock_features, f"{trace_id}_{mode.value}"
                )
                test_results[mode.value] = decision

                logger.info(
                    f"A/B测试 {mode.value}: 动作={decision.final_action}, "
                    f"置信度={decision.final_confidence:.3f}"
                )

        finally:
            # 恢复原始模式
            self.current_mode = original_mode

        return test_results


def create_moe_coordinator(
    config: dict[str, Any] | None = None,
    *,
    gating_network: GatingNetwork | None = None,
    experts: dict[str, BaseExpert | IExpertModel] | None = None,
    config_manager: Any | None = None,
) -> MoECoordinator:
    """
    创建MoE协调器的工厂函数

    Args:
        config: 可选的配置字典
        gating_network: 可选的门控网络实例（用于持久化恢复/测试注入）
        experts: 可选的专家字典（用于持久化恢复/测试注入）
        config_manager: 可选的配置管理器（用于测试 patch / 统一配置读取）

    Returns:
        MoE协调器实例
    """
    if config is None:
        # Prefer unified config manager if available (testable via patch).
        try:
            if config_manager is None:
                config_manager = get_unified_config()
            get_cfg = getattr(config_manager, "get_config", None)
            if callable(get_cfg):
                try:
                    config = get_cfg("moe_coordinator", {})
                except TypeError:
                    config = get_cfg()
        except Exception:
            config = None

    return MoECoordinator(
        config,
        gating_network=gating_network,
        experts=experts,
        config_manager=config_manager,
    )


# 便捷函数
def make_moe_decision(
    market_data: pd.DataFrame,
    market_env: dict[str, Any],
    stock_features: dict[str, Any],
    coordinator: MoECoordinator | None = None,
    trace_id: str | None = None,
) -> MoEDecision:
    """
    便捷的MoE决策函数

    Args:
        market_data: 市场数据
        market_env: 市场环境
        stock_features: 股票特征
        coordinator: 可选的MoE协调器实例
        trace_id: 审计追踪ID

    Returns:
        MoE决策结果
    """
    if coordinator is None:
        coordinator = create_moe_coordinator()

    return coordinator.make_decision(market_data, market_env, stock_features, trace_id)


def run_moe_ab_test(
    market_data: pd.DataFrame,
    market_env: dict[str, Any],
    stock_features: dict[str, Any],
    test_modes: list[MoEMode] | None = None,
    coordinator: MoECoordinator | None = None,
    trace_id: str | None = None,
) -> dict[str, MoEDecision]:
    """
    便捷的MoE A/B测试函数

    Args:
        market_data: 市场数据
        market_env: 市场环境
        stock_features: 股票特征
        test_modes: 要测试的模式列表
        coordinator: 可选的MoE协调器实例
        trace_id: 审计追踪ID

    Returns:
        各模式的决策结果
    """
    if coordinator is None:
        coordinator = create_moe_coordinator()

    if test_modes is None:
        test_modes = [MoEMode.FULL_MOE, MoEMode.ENSEMBLE, MoEMode.ADAPTIVE]

    return coordinator.run_ab_test(market_data, market_env, stock_features, test_modes, trace_id)
