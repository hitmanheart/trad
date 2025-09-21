"""
新闻推荐和分析模块

提供新闻处理、情绪影响评估、权重调整等核心功能
"""

from .news_audit_trail import NewsAuditTrail

__all__ = ["NewsAuditTrail"]

# 创建全局审计跟踪实例
