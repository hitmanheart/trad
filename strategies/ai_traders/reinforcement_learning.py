"""
文件路径：strategies/ai_traders/reinforcement_learning.py
文件名：reinforcement_learning.py
文件职责：历史退役 tombstone；保留最小路径占位，避免仓内只读审计/随机污染报告把该旧路径误当成“意外丢失”。

说明：
- 该模块原先承载基于随机/synthetic 演化流程的历史训练壳；
- 当前正式 RL 训练、正式冠军登记、正式交易计划主链均不再依赖这里；
- `strategies.__init__` 也已停止导出 `EvolutionManager`；
- 该文件保留的唯一目的，是给仓内治理/审计留一个明确退役锚点，而不是继续提供业务能力。
"""

from __future__ import annotations

__all__: list[str] = []
