"""新闻模块初始化文件

提供新闻处理、政策影响评估、权重调整等核心功能
"""

from pathlib import Path

from .news_audit_trail import NewsAuditTrail

__all__ = ["NewsAuditTrail", "Path"]

# 创建全局审计追踪实例
