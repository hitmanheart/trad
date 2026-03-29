"""
文件路径：tests/unit/test_cognitive_layer_contracts.py
文件名：test_cognitive_layer_contracts.py
文件职责：保护认知层扩展与治理入口的最小正式契约，避免后续文档/Makefile 回归旧口径。
"""

from __future__ import annotations

from pathlib import Path


def _read_text(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def test_makefile_governance_entry_uses_weekly_governance_review() -> None:
    text = _read_text("Makefile")
    assert "tools/diagnostics/weekly_governance_review.py" in text
    assert "tools/architecture/governance_runner.py" not in text
    assert "docker compose exec -T app sh -lc" in text
    assert "--skip-policy-tuning --walk-forward-max-files 20" in text


def test_readme_and_contracts_keep_cognitive_layer_contracts() -> None:
    readme = _read_text("README.md")
    contracts = _read_text("docs/architecture/PROJECT_CONTRACTS.md")

    expected_markers = (
        "runtime_data/market_env_regime_similarity_last.json",
        "runtime_data/trading_plan_brief_last.json",
        "runtime_data/review/review_case_pack_last.json",
        "runtime_data/review/review_memory_last.json",
        "runtime_data/review/strategy_quality_last.json",
        "runtime_data/test/*",
        "stock_selection_by_trader",
        "backfill/replay",
    )
    for marker in expected_markers:
        assert marker in readme, f"README should retain marker: {marker}"
        assert marker in contracts, f"PROJECT_CONTRACTS should retain marker: {marker}"
