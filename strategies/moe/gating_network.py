#!/usr/bin/env python3
"""MoE门控网络实现

基于MOE-1.md文档规范，实现门控网络核心功能：
1. 多种门控策略（softmax、top-k、稀疏、自适应）
2. 特征注意力机制
3. 配置管理和审计追踪
4. 决策历史记录和性能统计
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, TypedDict, cast

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

from config.unified_config_v2 import config_manager as unified_config_manager
from zcore.market_env.feature_engineering import FeatureConfig, UnifiedMarketFeatureEngineer
from zinfra.base.audit import AuditLevel, AuditLogger, generate_trace_id
from share.utils.market_env_gating_adapter import coerce_state_probabilities_4

# 初始化日志和审计
logger = logging.getLogger(__name__)
audit_logger = AuditLogger()


class GatingStrategy(Enum):
    """门控策略枚举"""

    SOFTMAX = "softmax"  # 标准softmax门控
    TOP_K = "top_k"  # Top-K稀疏门控
    SPARSE = "sparse"  # 稀疏门控（阈值过滤）
    ADAPTIVE = "adaptive"  # 自适应门控


@dataclass
class GatingDecision:
    """门控决策结果"""

    expert_weights: dict[str, float]  # 专家权重分配
    selected_experts: list[str]  # 选中的专家列表
    confidence_score: float  # 决策置信度
    trace_id: str  # 审计追踪ID
    timestamp: datetime  # 决策时间戳
    market_regime: str  # 市场状态
    feature_importance: dict[str, float]  # 特征重要性


class PerformanceStats(TypedDict):
    total_decisions: int
    strategy_usage: dict[str, int]
    expert_selection_count: list[float]
    average_confidence: float
    feature_importance: dict[str, float]


class ExpertPerformanceStats(TypedDict):
    avg_weight: float
    max_weight: float
    selection_rate: float
    total_selections: int


class GatingNetwork(nn.Module):
    """MoE门控网络

    基于MOE-1.md规范实现，支持：
    1. 多种门控策略
    2. 特征注意力机制
    3. 配置管理和审计追踪
    4. 决策历史记录
    """

    def __init__(
        self,
        input_dim: int = 32,
        num_experts: int = 3,
        hidden_dims: list[int] | None = None,
        gating_strategy: GatingStrategy = GatingStrategy.SOFTMAX,
        top_k: int = 2,
        sparse_threshold: float = 0.1,
        dropout_rate: float = 0.1,
        temperature: float = 1.0,
        enable_attention: bool = True,
        enable_audit: bool = True,
        config_manager: Any | None = None,
        trace_id: str | None = None,
    ):
        """初始化门控网络

        Args:
            input_dim: 输入特征维度
            num_experts: 专家数量
            hidden_dims: 隐藏层维度列表
            gating_strategy: 门控策略
            top_k: Top-K门控的K值
            sparse_threshold: 稀疏门控阈值
            dropout_rate: Dropout比率
            temperature: 温度参数
            enable_attention: 是否启用特征注意力
            enable_audit: 是否启用审计追踪
            config_manager: 配置管理器
            trace_id: 审计追踪ID

        """
        super().__init__()

        # 基础配置
        self.input_dim = input_dim
        self.num_experts = num_experts
        self.hidden_dims = hidden_dims or [64, 32]
        self.gating_strategy = gating_strategy
        self.top_k = min(top_k, num_experts)
        self.sparse_threshold = sparse_threshold
        self.dropout_rate = dropout_rate
        self.temperature = temperature
        self.enable_attention = enable_attention
        self.enable_audit = enable_audit

        # 配置管理：优先使用 canonical facade（支持 get_config(key, default)）
        self.config_manager = config_manager or unified_config_manager
        self.trace_id = trace_id or generate_trace_id()

        # 专家名称映射
        self.expert_names = ["stable", "trend", "opportunistic"][:num_experts]

        # 特征工程器
        self.feature_engineer = UnifiedMarketFeatureEngineer(
            config=FeatureConfig(),
            cache_config=None,
        )

        # 构建网络层
        self._build_network()

        # 审计历史
        self.decision_history: list[GatingDecision] = []

        # 性能统计
        self.performance_stats: PerformanceStats = {
            "total_decisions": 0,
            "strategy_usage": {s.value: 0 for s in GatingStrategy},
            "expert_selection_count": [0.0] * num_experts,
            "average_confidence": 0.0,
            "feature_importance": {},
        }

        # 特征重要性缓存
        self._feature_importance: dict[str, float] = {}

        # 加载配置
        self._load_config()

        # 审计初始化
        self._audit_initialization()

        logger.info(f"门控网络初始化完成: {num_experts}个专家, 策略={gating_strategy.value}")

    def _build_network(self):
        """构建门控网络结构"""
        layers = []
        prev_dim = self.input_dim

        # 隐藏层
        for hidden_dim in self.hidden_dims:
            layers.extend(
                [
                    nn.Linear(prev_dim, hidden_dim),
                    nn.ReLU(),
                    nn.Dropout(self.dropout_rate),
                ]
            )
            prev_dim = hidden_dim

        # 输出层
        layers.append(nn.Linear(prev_dim, self.num_experts))

        self.gating_network = nn.Sequential(*layers)

        # 特征注意力机制
        self.attention = nn.MultiheadAttention(
            embed_dim=self.input_dim,
            num_heads=min(8, self.input_dim // 4) if self.input_dim >= 4 else 1,
            dropout=0.1,
            batch_first=True,
        )
        self.attention_norm = nn.LayerNorm(self.input_dim)

        # 特征重要性计算层
        self.feature_attention = nn.Linear(self.input_dim, self.input_dim)

    def _load_config(self):
        """加载MoE配置"""
        try:
            # 从配置管理器获取MoE配置
            moe_config: dict[str, Any] = {}
            cm = self.config_manager
            if isinstance(cm, dict):
                moe_config = cm.get("moe", {}) if isinstance(cm.get("moe", {}), dict) else {}
            else:
                get_cfg = getattr(cm, "get_config", None)
                if callable(get_cfg):
                    try:
                        val = get_cfg("moe", {})
                    except TypeError:
                        val = get_cfg()
                    moe_config = val if isinstance(val, dict) else {}
                else:
                    get_value = getattr(cm, "get_value", None)
                    if callable(get_value):
                        val = get_value("moe", {})
                        moe_config = val if isinstance(val, dict) else {}

            # Long-term SSOT: `config/config.json` -> key `moe.gating_network_params`.
            gating_params = moe_config.get("gating_network_params")
            if isinstance(gating_params, dict):
                if hasattr(self, "hidden_dims"):
                    hidden = gating_params.get("hidden_dims", gating_params.get("hidden_layers"))
                    if isinstance(hidden, list) and all(isinstance(x, int) for x in hidden):
                        self.hidden_dims = hidden or self.hidden_dims

                dr = gating_params.get("dropout_rate")
                if isinstance(dr, (int, float)):
                    self.dropout_rate = float(dr)

                # Optional: allow configuring strategy via the canonical dict (default stays softmax).
                strategy_name = gating_params.get("gating_strategy")
                if isinstance(strategy_name, str):
                    try:
                        self.gating_strategy = GatingStrategy(strategy_name)
                    except ValueError:
                        logger.warning(f"未知门控策略: {strategy_name}, 使用默认softmax")

            # Legacy (migration): some tests / old configs still provide `moe.gating_network`.
            elif "gating_network" in moe_config:
                gating_config = moe_config["gating_network"]

                # 更新网络参数
                if "architecture" in gating_config:
                    arch_config = gating_config["architecture"]
                    if hasattr(self, "hidden_dims"):
                        self.hidden_dims = arch_config.get("hidden_dims", self.hidden_dims)
                    self.dropout_rate = arch_config.get("dropout_rate", self.dropout_rate)

                # 更新门控策略
                if "training" in gating_config:
                    train_config = gating_config["training"]
                    strategy_name = train_config.get("gating_strategy", "softmax")
                    try:
                        self.gating_strategy = GatingStrategy(strategy_name)
                    except ValueError:
                        logger.warning(f"未知门控策略: {strategy_name}, 使用默认softmax")

        except Exception as e:
            logger.warning(f"加载MoE配置失败，使用默认配置: {e}")

    def _audit_initialization(self):
        """审计网络初始化"""
        try:
            audit_data = {
                "input_dim": self.input_dim,
                "num_experts": self.num_experts,
                "hidden_dims": self.hidden_dims,
                "strategy": self.gating_strategy.value,
                "enable_attention": self.enable_attention,
                "network_parameters": sum(p.numel() for p in self.parameters()),
                "initialization_time": datetime.now().isoformat(),
            }

            audit_logger.log(
                stage="gating_network_init",
                event="network_initialized",
                data=audit_data,
                trace_id=self.trace_id,
                level=AuditLevel.INFO,
            )

        except Exception as e:
            audit_logger.log_exception(
                stage="gating_network_init",
                exception=e,
                operation="network_initialization",
                trace_id=self.trace_id,
            )
            logger.error(f"门控网络初始化审计失败: {e}")

    def forward(
        self,
        features: torch.Tensor,
        market_env: dict[str, Any] | None = None,
        trace_id: str | None = None,
        return_info: bool = False,
    ) -> torch.Tensor | tuple[torch.Tensor, dict[str, Any]]:
        """前向传播

        Args:
            features: 输入特征张量 [batch_size, input_dim]
            market_env: 市场环境信息
            trace_id: 审计追踪ID
            return_info: 是否返回决策信息

        Returns:
            weights: 专家权重 [batch_size, num_experts]；如 return_info=True 同时返回决策信息字典

        """
        if trace_id is None:
            trace_id = generate_trace_id()

        try:
            # 特征注意力处理
            if self.enable_attention:
                features_attended, attention_weights = self._apply_attention(features)
                features = features_attended
            else:
                attention_weights = None

            # 门控网络前向传播
            logits = self.gating_network(features)

            # 应用门控策略
            weights = self.compute_gating_weights(logits)

            # 构建决策信息
            decision_info = {
                "strategy": self.gating_strategy.value,
                "logits": logits.detach().cpu().numpy(),
                "weights": weights.detach().cpu().numpy(),
                "attention_weights": (
                    attention_weights.detach().cpu().numpy()
                    if attention_weights is not None
                    else None
                ),
                "market_env": market_env,
                "timestamp": datetime.now().isoformat(),
                "trace_id": trace_id,
            }

            # 记录决策历史
            self._record_decision_stats(decision_info)

            # 审计决策过程
            if self.enable_audit:
                self._audit_decision(decision_info, trace_id)

            if return_info:
                return weights, decision_info
            return weights

        except Exception as e:
            if self.enable_audit:
                audit_logger.log_exception(
                    stage="gating_forward",
                    exception=e,
                    operation="forward_pass",
                    trace_id=trace_id,
                )
            logger.error(f"门控网络前向传播失败: {e}")
            raise

    def _apply_attention(self, features: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """应用特征注意力机制"""
        # 确保输入是3D张量 [batch_size, seq_len, embed_dim]
        if features.dim() == 2:
            features = features.unsqueeze(1)  # [batch_size, 1, embed_dim]

        # 自注意力
        attended_features, attention_weights = self.attention(
            features,
            features,
            features,
        )

        # 残差连接和层归一化
        attended_features = self.attention_norm(attended_features + features)

        # 如果原始输入是2D，则压缩回2D
        if attended_features.size(1) == 1:
            attended_features = attended_features.squeeze(1)
            attention_weights = attention_weights.squeeze(1)

        return attended_features, attention_weights

    def compute_gating_weights(
        self,
        logits: torch.Tensor,
        temperature: float = 1.0,
    ) -> torch.Tensor:
        """根据门控策略计算专家权重

        Args:
            logits: 门控网络输出logits
            temperature: 温度参数，控制分布尖锐度

        Returns:
            专家权重分布

        """
        if self.gating_strategy == GatingStrategy.SOFTMAX:
            return F.softmax(logits / temperature, dim=-1)

        if self.gating_strategy == GatingStrategy.TOP_K:
            # Top-K门控：只保留前K个专家
            top_k_values, top_k_indices = torch.topk(logits, self.top_k, dim=-1)
            weights = torch.zeros_like(logits)
            weights.scatter_(-1, top_k_indices, F.softmax(top_k_values / temperature, dim=-1))
            return weights

        if self.gating_strategy == GatingStrategy.SPARSE:
            # 稀疏门控：过滤低于阈值的权重
            probs = F.softmax(logits / temperature, dim=-1)
            mask = probs > self.sparse_threshold
            sparse_probs = probs * mask.float()
            # 重新归一化
            return sparse_probs / (sparse_probs.sum(dim=-1, keepdim=True) + 1e-8)

        if self.gating_strategy == GatingStrategy.ADAPTIVE:
            # 自适应门控：根据置信度动态调整
            probs = F.softmax(logits / temperature, dim=-1)
            confidence = torch.max(probs, dim=-1)[0]
            # 高置信度时使用稀疏门控，低置信度时使用均匀分布
            uniform_weights = torch.ones_like(probs) / self.num_experts
            adaptive_weights = (
                confidence.unsqueeze(-1) * probs + (1 - confidence.unsqueeze(-1)) * uniform_weights
            )
            return adaptive_weights

        # 默认使用softmax
        return F.softmax(logits / temperature, dim=-1)

    def make_gating_decision(
        self,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
        trace_id: str | None = None,
    ) -> GatingDecision:
        """做出门控决策

        Args:
            market_env: 市场环境数据
            stock_features: 股票特征数据
            trace_id: 审计追踪ID

        Returns:
            门控决策结果

        """
        if trace_id is None:
            trace_id = str(uuid.uuid4())

        # 准备输入特征
        input_tensor = self.prepare_gating_input(market_env, stock_features)

        # 前向传播
        with torch.no_grad():
            weights, decision_info = self.forward(
                input_tensor.unsqueeze(0),
                market_env=market_env,
                trace_id=trace_id,
                return_info=True,
            )

            # 计算特征重要性
            feature_importance = self._compute_feature_importance(input_tensor)

            # 更新特征重要性缓存
            self._update_feature_importance_cache(input_tensor, weights)

        # 提取权重和选中的专家
        expert_weights = {name: float(weights[0, i]) for i, name in enumerate(self.expert_names)}

        # 选择权重大于阈值的专家
        selected_experts = [
            name
            for name, weight in expert_weights.items()
            if weight > 0.01  # 最小权重阈值
        ]

        # 计算置信度
        confidence_score = float(torch.max(weights).item())

        # 识别市场状态
        market_regime = self._identify_market_regime(market_env)

        # 创建决策对象
        decision = GatingDecision(
            expert_weights=expert_weights,
            selected_experts=selected_experts,
            confidence_score=confidence_score,
            trace_id=trace_id,
            timestamp=datetime.now(),
            market_regime=market_regime,
            feature_importance=feature_importance,
        )

        # 审计记录
        if self.enable_audit:
            self.decision_history.append(decision)
            self._log_decision(decision, market_env, stock_features)

        return decision

    def _record_decision_stats(self, decision_info: dict[str, Any]):
        """记录决策统计信息"""
        # 更新性能统计
        self.performance_stats["total_decisions"] += 1
        strategy = str(decision_info.get("strategy", "unknown"))
        self.performance_stats["strategy_usage"][strategy] = (
            self.performance_stats["strategy_usage"].get(strategy, 0) + 1
        )

        # 更新专家选择统计
        weights = cast(Any, decision_info["weights"])
        if weights.ndim == 2:
            weights = weights.mean(axis=0)  # 批次平均

        for i, weight in enumerate(weights):
            if i < len(self.performance_stats["expert_selection_count"]):
                self.performance_stats["expert_selection_count"][i] += float(weight)

        # 更新平均置信度
        confidence = float(np.max(weights))
        total = self.performance_stats["total_decisions"]
        current_avg = self.performance_stats["average_confidence"]
        self.performance_stats["average_confidence"] = (
            current_avg * (total - 1) + confidence
        ) / total

    def _audit_decision(self, decision_info: dict[str, Any], trace_id: str):
        """审计决策过程"""
        try:
            audit_data = {
                "strategy": decision_info["strategy"],
                "expert_weights": (
                    decision_info["weights"].tolist()
                    if isinstance(decision_info["weights"], np.ndarray)
                    else decision_info["weights"]
                ),
                "max_weight": float(np.max(decision_info["weights"])),
                "entropy": float(
                    -np.sum(
                        decision_info["weights"] * np.log(decision_info["weights"] + 1e-8),
                    )
                ),
                "market_env_available": decision_info["market_env"] is not None,
                "attention_enabled": decision_info["attention_weights"] is not None,
            }

            audit_logger.log(
                stage="gating_decision",
                event="decision_made",
                data=audit_data,
                trace_id=trace_id,
                level=AuditLevel.INFO,
            )

        except Exception as e:
            logger.warning(f"门控决策审计失败: {e}")

    def prepare_gating_input(
        self,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
    ) -> torch.Tensor:
        """准备门控网络的输入张量

        Args:
            market_env: 市场环境数据
            stock_features: 股票特征数据

        Returns:
            输入特征张量

        """
        features = []

        # 市场环境特征
        # Thin adapter: accept either legacy `state_probabilities` (4-d list/dict)
        # or new `probability_distribution` (MarketEnvironment -> prob).
        market_probs = coerce_state_probabilities_4(market_env)
        features.extend(market_probs)

        # 市场指标
        features.extend(
            [
                market_env.get("volatility", 0.0),
                market_env.get("trend_strength", 0.0),
                market_env.get("volume_ratio", 1.0),
                market_env.get("market_sentiment", 0.0),
            ]
        )

        # 股票技术特征
        technical_features = [
            "rsi14",
            "macd",
            "bb_position",
            "volume_ma_ratio",
            "price_momentum",
            "volatility_rank",
            "trend_score",
        ]

        for feature in technical_features:
            features.append(stock_features.get(feature, 0.0))

        # 股票基本面特征（如果可用）
        fundamental_features = [
            "pe_ratio",
            "pb_ratio",
            "roe",
            "debt_ratio",
            "revenue_growth",
            "profit_margin",
        ]

        for feature in fundamental_features:
            features.append(stock_features.get(feature, 0.0))

        # 确保特征数量匹配输入维度
        while len(features) < self.input_dim:
            features.append(0.0)

        features = features[: self.input_dim]  # 截断到指定维度

        return torch.tensor(features, dtype=torch.float32)

    def _compute_feature_importance(self, input_tensor: torch.Tensor) -> dict[str, float]:
        """计算特征重要性"""
        with torch.no_grad():
            attention_weights = torch.sigmoid(self.feature_attention(input_tensor))

            # 特征名称（简化版）
            feature_names = (
                [f"market_prob_{i}" for i in range(4)]
                + [
                    "volatility",
                    "trend_strength",
                    "volume_ratio",
                    "market_sentiment",
                ]
                + [
                    "rsi14",
                    "macd",
                    "bb_position",
                    "volume_ma_ratio",
                    "price_momentum",
                    "volatility_rank",
                    "trend_score",
                ]
                + [
                    "pe_ratio",
                    "pb_ratio",
                    "roe",
                    "debt_ratio",
                    "revenue_growth",
                    "profit_margin",
                ]
            )

            # 确保名称数量匹配
            while len(feature_names) < len(attention_weights):
                feature_names.append(f"feature_{len(feature_names)}")

            feature_names = feature_names[: len(attention_weights)]

            return {
                name: float(weight)
                for name, weight in zip(feature_names, attention_weights, strict=False)
            }

    def _update_feature_importance_cache(
        self,
        features: torch.Tensor,
        weights: torch.Tensor,
    ) -> None:
        """更新特征重要性缓存"""
        importance_scores = self._compute_feature_importance(features)

        # 直接更新缓存
        self._feature_importance = importance_scores

        # 同时更新性能统计中的特征重要性
        self.performance_stats["feature_importance"] = importance_scores

    def get_feature_importance(self) -> dict[str, float]:
        """获取特征重要性（实现接口方法）"""
        if not hasattr(self, "_feature_importance") or not self._feature_importance:
            # 如果没有缓存的特征重要性，返回空字典
            return {}

        # 标准化重要性分数到0-1范围
        total_importance = sum(self._feature_importance.values())
        if total_importance == 0:
            return {}

        return {
            feature: importance / total_importance
            for feature, importance in self._feature_importance.items()
        }

    def _identify_market_regime(self, market_env: dict[str, Any]) -> str:
        """识别市场状态"""
        volatility = market_env.get("volatility", 0.0)
        trend_strength = market_env.get("trend_strength", 0.0)

        if volatility > 0.3:
            return "high_volatility"
        if trend_strength > 0.6:
            return "strong_trend"
        if trend_strength < -0.6:
            return "strong_reversal"
        return "sideways"

    def _log_decision(
        self,
        decision: GatingDecision,
        market_env: dict[str, Any],
        stock_features: dict[str, Any],
    ):
        """记录门控决策日志"""
        logger.info(
            f"门控决策 [trace_id={decision.trace_id}]: "
            f"专家权重={decision.expert_weights}, "
            f"置信度={decision.confidence_score:.3f}, "
            f"市场状态={decision.market_regime}",
        )

        # 详细调试日志
        logger.debug(
            f"门控决策详情 [trace_id={decision.trace_id}]: "
            f"选中专家={decision.selected_experts}, "
            f"特征重要性={decision.feature_importance}, "
            f"市场环境={market_env}, "
            f"股票特征={stock_features}",
        )

    def get_decision_history(self, limit: int = 100) -> list[GatingDecision]:
        """获取决策历史"""
        return self.decision_history[-limit:]

    def clear_decision_history(self, keep_last_n: int = 100):
        """清空决策历史"""
        if len(self.decision_history) > keep_last_n:
            self.decision_history = self.decision_history[-keep_last_n:]
        else:
            self.decision_history.clear()

        if self.enable_audit:
            audit_logger.log(
                stage="gating_maintenance",
                event="history_cleared",
                data={"kept_decisions": len(self.decision_history)},
                trace_id=self.trace_id,
            )

        logger.info(f"门控决策历史已清理，保留最近 {len(self.decision_history)} 条记录")

    def update_strategy(self, new_strategy: GatingStrategy, **kwargs):
        """更新门控策略"""
        old_strategy = self.gating_strategy
        self.gating_strategy = new_strategy

        # 更新相关参数
        if "temperature" in kwargs:
            self.temperature = kwargs["temperature"]
        if "top_k" in kwargs:
            self.top_k = min(kwargs["top_k"], self.num_experts)
        if "sparse_threshold" in kwargs:
            self.sparse_threshold = kwargs["sparse_threshold"]

        # 审计策略更新
        if self.enable_audit:
            audit_data = {
                "old_strategy": old_strategy.value,
                "new_strategy": new_strategy.value,
                "updated_params": kwargs,
                "update_time": datetime.now().isoformat(),
            }

            audit_logger.log(
                stage="gating_strategy_update",
                event="strategy_changed",
                data=audit_data,
                trace_id=self.trace_id,
                level=AuditLevel.INFO,
            )

        logger.info(f"门控策略已更新: {old_strategy.value} -> {new_strategy.value}")

    def get_expert_performance_stats(self) -> dict[str, ExpertPerformanceStats]:
        """获取专家性能统计"""
        if not self.decision_history:
            return {}

        stats: dict[str, ExpertPerformanceStats] = {}
        for expert_name in self.expert_names:
            weights = [d.expert_weights.get(expert_name, 0.0) for d in self.decision_history]
            selections = sum(1 for d in self.decision_history if expert_name in d.selected_experts)

            stats[expert_name] = {
                "avg_weight": float(np.mean(weights)),
                "max_weight": float(np.max(weights)),
                "selection_rate": float(selections / len(self.decision_history)),
                "total_selections": int(selections),
            }

        return stats

    def save_state(self, filepath: str):
        """保存网络状态"""
        state = {
            "model_state_dict": self.state_dict(),
            "config": {
                "input_dim": self.input_dim,
                "num_experts": self.num_experts,
                "hidden_dims": self.hidden_dims,
                "gating_strategy": self.gating_strategy.value,
                "dropout_rate": self.dropout_rate,
                "temperature": self.temperature,
                "top_k": self.top_k,
                "sparse_threshold": self.sparse_threshold,
                "enable_attention": self.enable_attention,
            },
            "performance_stats": self.performance_stats,
            "save_time": datetime.now().isoformat(),
            "trace_id": self.trace_id,
        }

        torch.save(state, filepath)

        if self.enable_audit:
            audit_logger.log(
                stage="gating_persistence",
                event="state_saved",
                data={"filepath": filepath, "save_time": state["save_time"]},
                trace_id=self.trace_id,
            )

    @classmethod
    def load_state(cls, filepath: str, **override_kwargs) -> "GatingNetwork":
        """加载网络状态"""
        state = torch.load(filepath, map_location="cpu")
        config = state["config"]

        # 允许覆盖配置
        config.update(override_kwargs)

        # 创建网络实例
        network = cls(**config)
        network.load_state_dict(state["model_state_dict"])
        network.performance_stats = state.get("performance_stats", network.performance_stats)

        if network.enable_audit:
            audit_logger.log(
                stage="gating_persistence",
                event="state_loaded",
                data={"filepath": filepath, "load_time": datetime.now().isoformat()},
                trace_id=network.trace_id,
            )

        return network


def create_gating_network(config: dict[str, Any] | None = None) -> GatingNetwork:
    """创建门控网络实例的工厂函数

    Args:
        config: 可选的配置字典

    Returns:
        门控网络实例

    """
    if config is None:
        config = {}

    # 从配置管理器获取参数
    try:
        config_manager = unified_config_manager
        moe_config: dict[str, Any] = {}
        get_cfg = getattr(config_manager, "get_config", None)
        if callable(get_cfg):
            try:
                val = get_cfg("moe", {})
            except TypeError:
                val = get_cfg()
            moe_config = val if isinstance(val, dict) else {}
        elif isinstance(config_manager, dict):
            moe = config_manager.get_config("moe", {})
            moe_config = moe if isinstance(moe, dict) else {}

        # Preferred schema (SSOT): moe.gating_network_params (flat dict).
        gating_params = moe_config.get("gating_network_params")
        if isinstance(gating_params, dict):
            hidden = gating_params.get("hidden_dims", gating_params.get("hidden_layers", [64, 32]))
            if not (isinstance(hidden, list) and all(isinstance(x, int) for x in hidden)):
                hidden = [64, 32]

            strategy_name = gating_params.get("gating_strategy", "softmax")
            if not isinstance(strategy_name, str):
                strategy_name = "softmax"

            merged_config = {
                "input_dim": int(gating_params.get("input_dim", 32)),
                "num_experts": int(gating_params.get("num_experts", 3)),
                "hidden_dims": hidden,
                "dropout_rate": float(gating_params.get("dropout_rate", 0.1)),
                "gating_strategy": GatingStrategy(strategy_name),
                "top_k": int(gating_params.get("top_k", 2)),
                "sparse_threshold": float(gating_params.get("sparse_threshold", 0.1)),
                "temperature": float(gating_params.get("temperature", 1.0)),
                "enable_attention": bool(gating_params.get("enable_attention", True)),
                "config_manager": config_manager,
                **config,  # 用户配置优先
            }
            config = merged_config

        # Legacy schema: moe.gating_network (nested architecture/training dict).
        elif "gating_network" in moe_config:
            gating_config = moe_config["gating_network"]

            # 合并配置
            arch_config = gating_config.get("architecture", {})
            train_config = gating_config.get("training", {})

            merged_config = {
                "input_dim": arch_config.get("input_dim", 32),
                "num_experts": arch_config.get("num_experts", 3),
                "hidden_dims": arch_config.get("hidden_dims", [64, 32]),
                "dropout_rate": arch_config.get("dropout_rate", 0.1),
                "gating_strategy": GatingStrategy(train_config.get("gating_strategy", "softmax")),
                "top_k": train_config.get("top_k", 2),
                "sparse_threshold": train_config.get("sparse_threshold", 0.1),
                "temperature": train_config.get("temperature", 1.0),
                "enable_attention": arch_config.get("enable_attention", True),
                "config_manager": config_manager,
                **config,  # 用户配置优先
            }
            config = merged_config

    except Exception as e:
        logger.warning(f"加载门控网络配置失败，使用默认配置: {e}")

    return GatingNetwork(**config)


# 便捷函数
def make_gating_decision(
    market_env: dict[str, Any],
    stock_features: dict[str, Any],
    gating_network: GatingNetwork | None = None,
    trace_id: str | None = None,
) -> GatingDecision:
    """便捷的门控决策函数

    Args:
        market_env: 市场环境数据
        stock_features: 股票特征数据
        gating_network: 可选的门控网络实例
        trace_id: 审计追踪ID

    Returns:
        门控决策结果

    """
    if gating_network is None:
        gating_network = create_gating_network()

    return gating_network.make_gating_decision(market_env, stock_features, trace_id)
