"""
文件路径：zservices/trading/contracts/__init__.py
文件名：__init__.py
主要功能/职责：trading 产物契约（Contract-First）的导出入口（仅类型/映射；不承载业务规则）。
"""

from __future__ import annotations

from .trading_plan_contracts import TradingPlanArtifact

__all__ = ["TradingPlanArtifact"]
