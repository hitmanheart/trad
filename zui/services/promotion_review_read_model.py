"""
文件路径：zui/services/promotion_review_read_model.py
文件名：promotion_review_read_model.py
文件职责：为 Web UI 页面提供 promotion 证据的只读展示 helper，避免页面直接依赖 promotion evidence 生产服务。
"""

from __future__ import annotations

from zservices.trading.promotion_evidence_service import (
    OUT_LAST,
    describe_execution_sanity_scope_caption,
    humanize_rejection_reason_category,
)

__all__ = [
    "OUT_LAST",
    "describe_execution_sanity_scope_caption",
    "humanize_rejection_reason_category",
]
