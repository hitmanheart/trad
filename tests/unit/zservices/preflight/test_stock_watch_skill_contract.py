"""
文件路径：tests/unit/zservices/preflight/test_stock_watch_skill_contract.py
文件名：test_stock_watch_skill_contract.py
文件职责：验证 stock-watch skill 保持 research-only 且不产生交易副作用。
"""

from __future__ import annotations

from pathlib import Path


def test_stock_watch_skill_preserves_research_boundary() -> None:
    root = Path(__file__).resolve().parents[4]
    skill = (root / "ai_trading" / "skills" / "stock-watch" / "SKILL.md").read_text(
        encoding="utf-8"
    )

    assert "research-only" in skill
    assert "automatic_buy=false" in skill
    assert "不生成 selector、目标仓位、订单、成交、账户事件或正式交易计划" in skill
    assert "持仓必须剔除" in skill
    assert "tools/show_ai_stock_watch.py" in skill
    assert "tools/run_ai_stock_watch_maintenance.py" in skill
    assert "ai_trading/runtime/watchlist/" in skill
    assert "G:/gp/trading_system" in skill
