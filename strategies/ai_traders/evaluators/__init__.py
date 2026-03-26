"""评估器模块包
===========

本包包含专业化的评估器实现，用于增强UnifiedTrainingEvaluator的功能。

模块结构：
- rl_enhanced.py: 强化学习增强评估方法，提供RL模型的详细评估功能
- supervised_enhanced.py: 监督学习增强评估方法，提供监督学习模型的详细评估功能

设计原则：
- 保持统一 PerformanceMetrics 契约稳定演进（当前已扩展到更贴近真钱判断的字段）
- 通过函数式接口提供增强评估功能
- 确保向后兼容性和API稳定性
- 支持渐进式迁移策略
"""

from .rl_enhanced import evaluate_rl_enhanced
from .supervised_enhanced import evaluate_supervised_enhanced

__all__ = [
    "evaluate_rl_enhanced",
    "evaluate_supervised_enhanced",
]
