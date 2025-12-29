"""
文件路径：strategies/ai_traders/role_training/__init__.py
文件名：__init__.py
主要职责：角色训练引擎的内部实现包（类型/配置/工具/各角色引擎/工厂）。
"""

from .config import RoleSpecificConfig
from .factory import create_role_training_engine
from .types import RoleType

__all__ = [
    "RoleSpecificConfig",
    "RoleType",
    "create_role_training_engine",
]
