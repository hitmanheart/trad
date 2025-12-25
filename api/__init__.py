"""
文件路径: api/__init__.py
文件名: __init__.py
主要功能: 提供迁移期 `api.*` 兼容包入口，供测试与旧导入路径使用。
"""

__all__ = ["endpoints"]

# 确保 `api.endpoints` 子模块在包导入时可用，便于 patch/兼容路径解析
from . import endpoints  # noqa: F401,E402
