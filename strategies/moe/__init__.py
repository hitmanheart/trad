#!/usr/bin/env python3
"""MoE选股器模块 (Mixture of Experts Stock Selector)

重要说明（为“交易计划生成/治理链路”减依赖）：
- 本包包含训练/深度学习相关模块，可能依赖 torch / stable-baselines3 等重依赖；
- 但交易计划生成（team pipeline）在多数情况下只需要 `strategies.moe.interfaces` 的类型定义；
- 因此本 __init__ 必须保持“轻量可导入”，避免在无 torch 环境下把非训练链路直接打断。

做法：
- 不在 import-time 直接导入 feature_builder / gating_network / expert_models / moe_coordinator；
- 通过 __getattr__ 延迟加载（真正使用 MoE 功能时才触发依赖导入）。
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

# 版本信息
__version__ = "1.0.0"
__author__ = "MoE Development Team"
__description__ = "基于专家混合模型的智能选股系统"


_EXPORTS: dict[str, tuple[str, str]] = {
    # expert_models
    "BaseExpert": (".expert_models", "BaseExpert"),
    "ExpertModelFactory": (".expert_models", "ExpertModelFactory"),
    "ExpertPerformance": (".expert_models", "ExpertPerformance"),
    "ExpertPrediction": (".expert_models", "ExpertPrediction"),
    "OpportunisticExpert": (".expert_models", "OpportunisticExpert"),
    "StableExpert": (".expert_models", "StableExpert"),
    "TrendExpert": (".expert_models", "TrendExpert"),
    "create_expert_ensemble": (".expert_models", "create_expert_ensemble"),
    "get_expert_predictions": (".expert_models", "get_expert_predictions"),
    # feature_builder
    "FeatureBuilder": (".feature_builder", "FeatureBuilder"),
    "FeatureMetadata": (".feature_builder", "FeatureMetadata"),
    "FeatureSet": (".feature_builder", "FeatureSet"),
    "FeatureType": (".feature_builder", "FeatureType"),
    "build_stock_features": (".feature_builder", "build_stock_features"),
    "create_feature_builder": (".feature_builder", "create_feature_builder"),
    "get_feature_importance_ranking": (".feature_builder", "get_feature_importance_ranking"),
    # gating_network
    "GatingDecision": (".gating_network", "GatingDecision"),
    "GatingNetwork": (".gating_network", "GatingNetwork"),
    "GatingStrategy": (".gating_network", "GatingStrategy"),
    "create_gating_network": (".gating_network", "create_gating_network"),
    "make_gating_decision": (".gating_network", "make_gating_decision"),
    # moe_coordinator
    "MoECoordinator": (".moe_coordinator", "MoECoordinator"),
    "MoEDecision": (".moe_coordinator", "MoEDecision"),
    "MoEMode": (".moe_coordinator", "MoEMode"),
    "MoEPerformanceMetrics": (".moe_coordinator", "MoEPerformanceMetrics"),
    "create_moe_coordinator": (".moe_coordinator", "create_moe_coordinator"),
    "make_moe_decision": (".moe_coordinator", "make_moe_decision"),
    "run_moe_ab_test": (".moe_coordinator", "run_moe_ab_test"),
}


def __getattr__(name: str) -> Any:  # pragma: no cover - import side effect only
    spec = _EXPORTS.get(name)
    if spec is None:
        raise AttributeError(name)
    mod_name, attr = spec
    m = import_module(mod_name, package=__name__)
    v = getattr(m, attr)
    globals()[name] = v
    return v


def __dir__() -> list[str]:  # pragma: no cover
    return sorted(list(globals().keys()) + list(_EXPORTS.keys()))


__all__ = sorted(list(_EXPORTS.keys()))
