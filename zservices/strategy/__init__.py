#!/usr/bin/env python3
"""策略相关服务模块

提供策略生成、优化、评估等核心功能
"""

from .strategy_generation_service import StrategyGenerationService


def get_strategy_generation_service():
    """获取策略生成服务实例"""
    return StrategyGenerationService()


__all__ = [
    "StrategyGenerationService",
    "get_strategy_generation_service",
]
