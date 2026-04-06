"""
文件路径：tests/unit/share/contracts/test_sector_moneyflow_feature_contracts.py
文件名：test_sector_moneyflow_feature_contracts.py
文件职责：验证板块资金流正式/历史兼容字段分组共享契约，避免未来再次散落硬编码。
"""

from __future__ import annotations

from share.contracts.sector_moneyflow_feature_contracts import (
    SECTOR_MONEYFLOW_HISTORY_ONLY_FEATURE_NAMES,
    SECTOR_MONEYFLOW_RESEARCH_ONLY_FEATURE_NAMES,
    SECTOR_MONEYFLOW_TOP3_FORMAL_FEATURE_NAMES,
    SECTOR_WEAK_MONEYFLOW_LEGACY_FEATURE_NAMES,
)


def test_sector_moneyflow_feature_contract_groups_are_stable() -> None:
    assert SECTOR_MONEYFLOW_TOP3_FORMAL_FEATURE_NAMES == (
        "industry_flow_balance_ratio",
        "concept_flow_balance_ratio",
        "industry_net_amount_per_company",
    )
    assert SECTOR_WEAK_MONEYFLOW_LEGACY_FEATURE_NAMES == (
        "industry_net_amount_rate",
        "concept_net_amount_rate",
        "industry_moneyflow_strength",
        "concept_moneyflow_strength",
    )
    assert SECTOR_MONEYFLOW_RESEARCH_ONLY_FEATURE_NAMES == ("concept_net_amount_per_company",)
    assert SECTOR_MONEYFLOW_HISTORY_ONLY_FEATURE_NAMES == (
        "industry_net_amount_rate",
        "concept_net_amount_rate",
        "industry_moneyflow_strength",
        "concept_moneyflow_strength",
        "concept_net_amount_per_company",
    )
