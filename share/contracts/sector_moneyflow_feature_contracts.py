"""
文件路径：share/contracts/sector_moneyflow_feature_contracts.py
文件名：sector_moneyflow_feature_contracts.py
文件职责：
- 集中声明板块资金流正式字段、历史弱字段与 research-only 字段分组；
- 供 LGBM / RL / 研究服务共用，减少旧字段名单散落与误回归；
- 只承载字段契约，不承载训练或推理逻辑。
"""

from __future__ import annotations

SECTOR_MONEYFLOW_TOP3_FORMAL_FEATURE_NAMES: tuple[str, ...] = (
    "industry_flow_balance_ratio",
    "concept_flow_balance_ratio",
    "industry_net_amount_per_company",
)

SECTOR_WEAK_MONEYFLOW_RATE_FEATURE_NAMES: tuple[str, ...] = (
    "industry_net_amount_rate",
    "concept_net_amount_rate",
)

SECTOR_WEAK_MONEYFLOW_STRENGTH_FEATURE_NAMES: tuple[str, ...] = (
    "industry_moneyflow_strength",
    "concept_moneyflow_strength",
)

SECTOR_WEAK_MONEYFLOW_LEGACY_FEATURE_NAMES: tuple[str, ...] = (
    *SECTOR_WEAK_MONEYFLOW_RATE_FEATURE_NAMES,
    *SECTOR_WEAK_MONEYFLOW_STRENGTH_FEATURE_NAMES,
)

SECTOR_MONEYFLOW_RESEARCH_ONLY_FEATURE_NAMES: tuple[str, ...] = (
    "concept_net_amount_per_company",
)

SECTOR_MONEYFLOW_HISTORY_ONLY_FEATURE_NAMES: tuple[str, ...] = (
    *SECTOR_WEAK_MONEYFLOW_LEGACY_FEATURE_NAMES,
    *SECTOR_MONEYFLOW_RESEARCH_ONLY_FEATURE_NAMES,
)

__all__ = [
    "SECTOR_MONEYFLOW_HISTORY_ONLY_FEATURE_NAMES",
    "SECTOR_MONEYFLOW_RESEARCH_ONLY_FEATURE_NAMES",
    "SECTOR_MONEYFLOW_TOP3_FORMAL_FEATURE_NAMES",
    "SECTOR_WEAK_MONEYFLOW_LEGACY_FEATURE_NAMES",
    "SECTOR_WEAK_MONEYFLOW_RATE_FEATURE_NAMES",
    "SECTOR_WEAK_MONEYFLOW_STRENGTH_FEATURE_NAMES",
]
