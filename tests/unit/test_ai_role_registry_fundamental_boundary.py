"""
文件路径：tests/unit/test_ai_role_registry_fundamental_boundary.py
文件名：test_ai_role_registry_fundamental_boundary.py
文件职责：保护 AI role registry 中的 FundamentalAnalyzer 只保留为已退役元数据，避免被误读成正式现役角色。
"""

from __future__ import annotations

from strategies.ai_role_registry import AIRoleStatus, get_ai_role


def test_fundamental_analyzer_role_is_marked_deprecated() -> None:
    role = get_ai_role("FundamentalAnalyzer")

    assert role is not None
    assert role.status == AIRoleStatus.DEPRECATED
    assert "已退役" in role.description
    assert "legacy_only" in role.tags
