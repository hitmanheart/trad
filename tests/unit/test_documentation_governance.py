"""
文件路径：tests/unit/test_documentation_governance.py
文件名：test_documentation_governance.py
文件职责：保护文档体系治理后的入口分工、专题链接和关键契约口径，避免大文档重新回流或专题 SSOT 漂移。
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_project_contracts_lgbm_style_fit_section_stays_summary_with_topic_links() -> None:
    contracts = _read("docs/architecture/PROJECT_CONTRACTS.md")
    start = contracts.index("2.1 `LGBM` 周度自动晋级")
    end = contracts.index("2.0 认知层只读扩展产物")
    section = contracts[start:end]

    assert len(section.splitlines()) <= 380
    assert "docs/architecture/MODEL_VERSION_REGISTRY.md" in section
    assert "docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md" in section
    assert "style_fit_source_mode" in section
    assert "style_fit_formal_blend_weight=0.10" in section
    assert "supervised_shadow_pending_refresh_wait_daily_stock_selection" in section
    assert "style_fit_shadow_status=stale_previous_version_kept" in section


def test_model_version_registry_keeps_style_fit_missing_evidence_fail_fast() -> None:
    registry = _read("docs/architecture/MODEL_VERSION_REGISTRY.md")
    assert "必须 fail-fast 并写明缺口" in registry
    assert "禁止回退纯 LGBM 分位排序冒充混分结果" in registry
    assert "时，回退纯 LGBM 分位排序" not in registry
    assert "missing_supervised_shadow_model" in registry
    assert "missing_supervised_calibration" in registry


def test_project_contracts_reading_guide_topic_links_exist() -> None:
    guide = _read("docs/architecture/PROJECT_CONTRACTS_READING_GUIDE.md")
    required_paths = (
        "docs/architecture/PROJECT_CONTRACTS.md",
        "docs/architecture/MODEL_VERSION_REGISTRY.md",
        "docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md",
        "docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md",
        "docs/howto/evaluation_entrypoints.md",
        "docs/tech_debt_governance.md",
    )
    for path in required_paths:
        assert path in guide
        assert (ROOT / path).exists()

    assert "已完成一批 `style_fit shadow` 摘要化" in guide


def test_index_minute_30m_retirement_details_live_in_data_governance() -> None:
    contracts = _read("docs/architecture/PROJECT_CONTRACTS.md")
    data_governance = _read("docs/architecture/DATA_STORAGE_AND_METADATA_GOVERNANCE.md")
    start = contracts.index("0.0F1 `INDEX_MINUTE_30M`")
    end = contracts.index("0.0G `fix-learn-1`")
    section = contracts[start:end]

    assert len(section.splitlines()) <= 8
    assert "docs/architecture/DATA_STORAGE_AND_METADATA_GOVERNANCE.md" in section
    assert "status=retired" in section
    assert "idx_mins_permission_unavailable_retired" in section
    assert "禁止新增 `index_30m_facts_` 或 `index_minute_30m_shadow_` 新字段" in section
    assert "必须另起高风险任务" in section

    assert "DataType：`DataType.INDEX_MINUTE_30M = \"index_minute_30m\"`" in data_governance
    assert "SSOT 路径：`trad_data/unified/raw/index/minute_30m/{symbol}_minute_30m.csv`" in data_governance
    assert "消费者边界" in data_governance


def test_large_research_notes_are_downgraded_from_current_entrypoints() -> None:
    readme = _read("README.md")
    research_paths = (
        "docs/research/rl_model_gate_contract_plan_2026_05.md",
        "docs/research/rl_4trader_reward_regression_review_pack_2026_05.md",
        "docs/research/position_management_mainline_status_2026_05_16.md",
        "docs/research/opportunistic_holding_compare_plan_2026_05.md",
    )
    for path in research_paths:
        assert path not in readme

    model_gate = _read("docs/research/rl_model_gate_contract_plan_2026_05.md")
    reward_pack = _read("docs/research/rl_4trader_reward_regression_review_pack_2026_05.md")
    position_snapshot = _read("docs/research/position_management_mainline_status_2026_05_16.md")
    opportunistic_compare = _read("docs/research/opportunistic_holding_compare_plan_2026_05.md")

    assert "本文只作只读追溯和历史决策对照" in model_gate
    assert "不是新的变更前置审批或当前 SSOT" in model_gate
    assert "不是新的正式训练入口、参数变更入口或 gate 变更入口" in reward_pack
    assert "历史研究快照，只作只读追溯" in position_snapshot
    assert "只作只读追溯" in opportunistic_compare
