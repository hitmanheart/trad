"""
文件路径：tests/unit/test_manual_review_ack_copy.py
文件名：test_manual_review_ack_copy.py
文件职责：保护人工审核相关页面的 ack 展示口径，避免 UI 把"已阅/已知悉"误讲成"已放行/已生效"。
"""

from __future__ import annotations

from zui.services.manual_review_data_service import format_ack_status_caption


def test_format_ack_status_caption_unacked_is_still_pending_human_review() -> None:
    assert format_ack_status_caption(acked=False, ack_at=None) == "未确认（仍需人工查看/知悉）"


def test_format_ack_status_caption_acked_is_only_acknowledged_not_effective() -> None:
    out = format_ack_status_caption(acked=True, ack_at="2026-03-09T00:00:00Z")
    assert "仅表示已阅/已知悉" in out
    assert "ack_at=2026-03-09T00:00:00Z" in out
