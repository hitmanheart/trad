"""
新闻模块初始化文件

提供新闻处理、政策影响评估、权重调整等核心功能
"""

from pathlib import Path

from .news_audit_trail import NewsPolicyAuditTrail

# 创建全局审计追踪实例
news_audit_trail = NewsPolicyAuditTrail()

__all__ = ["news_audit_trail"]
