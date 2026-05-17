"""
文件路径：tests/tools/test_market_state_layered_shadow_retirement_contract.py
文件名：test_market_state_layered_shadow_retirement_contract.py
文件职责：锁定 MarketStateLayeredShadow v0 退役后的防回流契约，避免旧分层状态重新进入正式消费者。
"""

from __future__ import annotations

from pathlib import Path


def test_market_state_layered_shadow_retirement_contract_is_documented() -> None:
    combined = "\n".join(
        [
            Path("README.md").read_text(encoding="utf-8"),
            Path("docs/architecture/PROJECT_CONTRACTS.md").read_text(encoding="utf-8"),
            Path("docs/archive/fix-menv-2-archive.md").read_text(encoding="utf-8"),
        ]
    )

    assert "MarketStateLayeredShadow" in combined
    assert "退役" in combined or "停止" in combined
    assert "不得继续把 `MarketStateLayeredShadow`" in combined
    assert "RL observation" in combined or "RL 输入" in combined
    assert "订单" in combined
    assert "仓位" in combined
    assert "Team Gate" in combined
    assert "selector registry" in combined
    assert "facts-only" in combined or "facts_only" in combined
    assert "formal_consumers=[]" in combined or "formal_consumers" in combined
    assert "must_not_read_as" in combined


def test_market_state_layered_shadow_runtime_entry_is_removed() -> None:
    assert not Path("tools/diagnostics/build_market_state_layered_shadow.py").exists()
