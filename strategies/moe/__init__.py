#!/usr/bin/env python3
"""MoE选股器模块 (Mixture of Experts Stock Selector)

本模块实现了基于专家混合模型的智能选股系统，整合多种选股策略的优势。

主要组件：
- 门控网络 (Gating Network): 根据市场环境动态分配专家权重
- 稳定型专家 (Stable Expert): 专注于稳健价值投资
- 趋势型专家 (Trend Expert): 专注于趋势跟踪策略  
- 机会型专家 (Opportunistic Expert): 专注于短期机会捕捉
- MoE协调器 (MoE Coordinator): 协调各专家决策，输出最终选股结果
- 特征构建器 (Feature Builder): 提供统一的特征工程接口

设计原则：
- 模块化设计，各专家独立可测试
- 支持灰度发布和A/B测试
- 完整的审计追踪和性能监控
- 向后兼容现有选股系统
"""

from .expert_models import (
    BaseExpert,
    ExpertModelFactory,
    ExpertPerformance,
    ExpertPrediction,
    OpportunisticExpert,
    StableExpert,
    TrendExpert,
    create_expert_ensemble,
    get_expert_predictions,
)
from .feature_builder import (
    FeatureBuilder,
    FeatureMetadata,
    FeatureSet,
    FeatureType,
    build_stock_features,
    create_feature_builder,
    get_feature_importance_ranking,
)
from .gating_network import (
    GatingDecision,
    GatingNetwork,
    GatingStrategy,
    create_gating_network,
    make_gating_decision,
)
from .moe_coordinator import (
    MoECoordinator,
    MoEDecision,
    MoEMode,
    MoEPerformanceMetrics,
    create_moe_coordinator,
    make_moe_decision,
    run_moe_ab_test,
)

# 版本信息
__version__ = "1.0.0"
__author__ = "MoE Development Team"
__description__ = "基于专家混合模型的智能选股系统"

# 导出的主要接口
__all__ = [
    # 门控网络
    "GatingNetwork",
    "GatingStrategy",
    "GatingDecision",
    "create_gating_network",
    "make_gating_decision",

    # 专家模型
    "BaseExpert",
    "StableExpert",
    "TrendExpert",
    "OpportunisticExpert",
    "ExpertPrediction",
    "ExpertPerformance",
    "ExpertModelFactory",
    "create_expert_ensemble",
    "get_expert_predictions",

    # MoE协调器
    "MoECoordinator",
    "MoEMode",
    "MoEDecision",
    "MoEPerformanceMetrics",
    "create_moe_coordinator",
    "make_moe_decision",
    "run_moe_ab_test",

    # 特征构建器
    "FeatureBuilder",
    "FeatureType",
    "FeatureMetadata",
    "FeatureSet",
    "create_feature_builder",
    "build_stock_features",
    "get_feature_importance_ranking",
]
