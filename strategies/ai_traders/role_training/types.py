"""
文件路径：strategies/ai_traders/role_training/types.py
文件名：types.py
主要职责：角色训练相关的枚举/基础类型定义（保持与旧接口一致）。
"""

from enum import Enum


class RoleType(Enum):
    """交易角色类型"""

    TREND = "trend"
    OPPORTUNISTIC = "opportunistic"
    STABLE = "stable"


__all__ = ["RoleType"]
