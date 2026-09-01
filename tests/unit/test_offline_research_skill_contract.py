"""
文件路径：tests/unit/test_offline_research_skill_contract.py
文件名：test_offline_research_skill_contract.py
文件职责：验证按需离线研究 skill 的模式与隔离边界。
"""

from __future__ import annotations

from pathlib import Path


def test_offline_research_has_two_modes_without_daily_chain_access() -> None:
    root = Path(__file__).resolve().parents[2]
    text = (root / "ai_trading/skills/offline-research/SKILL.md").read_text(
        encoding="utf-8"
    )

    assert "name: offline-research" in text
    assert "industry-chain" in text
    assert "trading-method" in text
    assert "原始材料" in text
    assert "本地点时验证" in text
    assert "不得读取 `trading_system`" in text
    assert "不得直接加入每日 eligible universe" in text
    assert "不修改每日 A 轨目标" in text
