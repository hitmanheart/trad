"""
文件路径：tests/unit/test_ai_role_registry_fundamental_boundary.py
文件名：test_ai_role_registry_fundamental_boundary.py
文件职责：保护 AI role registry 不再注册 FundamentalAnalyzer，避免被误读成正式现役角色。
"""

from __future__ import annotations

from strategies.ai_role_registry import get_ai_role


def test_fundamental_analyzer_role_is_not_registered_anymore() -> None:
    role = get_ai_role("FundamentalAnalyzer")

    assert role is None
