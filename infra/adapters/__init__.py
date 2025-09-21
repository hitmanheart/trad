#!/usr/bin/env python3
"""
基础设施层 - 适配器

⚠️ 待清理目录 - 为迁移临时存放,最终将清空

包含从 core/data 迁移的适配器文件,这些文件将在后续阶段被删除.
"""

# 适配器模块 - 临时存放区
# 注意:适配器正在逐步移除,建议直接使用实现类

# 目录服务适配器(保留兼容性)
# 兼容性适配器目录
from . import compatibility  # noqa: F401
from .catalog_service_adapter import *  # noqa: F403
from .compatibility.meta_manager_adapter import *  # noqa: F403

__all__ = [
    # 说明:以下适配器正在逐步移除
    # 建议直接使用 infra.persistence 中的实现类
]
