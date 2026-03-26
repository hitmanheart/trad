"""
文件路径：share/contracts/model_version_contracts.py
文件名：model_version_contracts.py
文件职责：
- 作为项目内“训练模型版本号”的共享 SSOT；
- 统一声明当前正式/候选版本锚点，避免 README、脚本、manifest、测试各写各的；
- 为新窗口/新 AI 提供一眼可读的版本总表入口与同步清单。
"""

from __future__ import annotations

from typing import Any


STOCK_SELECTION_LGBM_DESIGN_VERSION = "stock_selection_lgbm_fix_ml_1_v1"
STOCK_SELECTION_LGBM_FEATURE_SET_VERSION = "stock_selection_features_v5"
STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION = "label_v6"

STOCK_SELECTION_SUPERVISED_DESIGN_VERSION = "stock_selection_supervised_baseline_v1"
STOCK_SELECTION_SUPERVISED_FEATURE_SET_VERSION = "stock_selection_supervised_features_v1"
STOCK_SELECTION_SUPERVISED_LABEL_VERSION = "label_v2_open_open_h5"

RL_OBSERVATION_SCHEMA_VERSION_LEGACY = "d1_observation_v3"
RL_OBSERVATION_SCHEMA_VERSION_FORMAL = "d1_observation_v4"
RL_OBSERVATION_SCHEMA_VERSION_STOCK_BEHAVIOR = "d1_observation_v5"

MARKET_ENV_MODEL_FAMILY_VERSION = "market_env_kmeans_transformer_v1"
MARKET_ENV_FEATURE_PROFILE_VERSION = "market_env_feature_profile_v1"
MARKET_ENV_MANIFEST_SCHEMA_VERSION = "market_env_training_manifest_v1"

SECTOR_ENV_CALIBRATION_VERSION = "sector_env_calibration_v1"
SECTOR_ENV_SUMMARY_FEATURE_SET_VERSION = "sector_summary_features_v1"
SECTOR_ENV_MANIFEST_SCHEMA_VERSION = "sector_env_training_manifest_v1"


def get_stock_selection_lgbm_version_contract() -> dict[str, Any]:
    return {
        "status": "shadow_candidate",
        "design_version": STOCK_SELECTION_LGBM_DESIGN_VERSION,
        "feature_set_version": STOCK_SELECTION_LGBM_FEATURE_SET_VERSION,
        "label_family_version": STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION,
        "notes": [
            "fix-ml-1 下午新版 LGBM 证据必须同时带出这组版本锚点。",
            "若 compare / manifest / adopt 未显式写出该 design_version，则不能当作 fix-ml-1 最新设计正式证据。",
        ],
    }


def get_stock_selection_supervised_version_contract() -> dict[str, Any]:
    return {
        "status": "formal_baseline",
        "design_version": STOCK_SELECTION_SUPERVISED_DESIGN_VERSION,
        "feature_set_version": STOCK_SELECTION_SUPERVISED_FEATURE_SET_VERSION,
        "label_version": STOCK_SELECTION_SUPERVISED_LABEL_VERSION,
        "notes": [
            "这是保底基线，不是长期主链。",
            "后续只允许做小幅稳健演进，不能偷偷替代 LGBM / RL 主链。",
        ],
    }


def get_rl_observation_version_contract() -> dict[str, Any]:
    return {
        "status": "formal_plus_candidate",
        "legacy_schema_version": RL_OBSERVATION_SCHEMA_VERSION_LEGACY,
        "formal_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "stock_behavior_candidate_schema_version": RL_OBSERVATION_SCHEMA_VERSION_STOCK_BEHAVIOR,
        "notes": [
            "从 2026-03-25 起，旧正式 v3 作为历史兼容保留；当前正式主线重命名为 v4。",
            "当前最全 observation 版本是 v5（v4 + stock_behavior 5 维）；未完成正式验证前，它仍保留为 candidate。",
        ],
    }


def get_market_env_version_contract() -> dict[str, Any]:
    return {
        "status": "formal",
        "model_family_version": MARKET_ENV_MODEL_FAMILY_VERSION,
        "feature_profile_version": MARKET_ENV_FEATURE_PROFILE_VERSION,
        "manifest_schema_version": MARKET_ENV_MANIFEST_SCHEMA_VERSION,
        "notes": [
            "market_env 当前是单一 active 模型主线。",
            "运行时唯一动态 version_id 负责区分具体训练产物，family/version 负责说明语义族。",
        ],
    }


def get_sector_env_version_contract() -> dict[str, Any]:
    return {
        "status": "formal",
        "calibration_version": SECTOR_ENV_CALIBRATION_VERSION,
        "summary_feature_set_version": SECTOR_ENV_SUMMARY_FEATURE_SET_VERSION,
        "manifest_schema_version": SECTOR_ENV_MANIFEST_SCHEMA_VERSION,
        "notes": [
            "sector_env 当前产物是轻量校准，不是独立复杂模型。",
            "运行时唯一 model_version_id 负责区分具体校准批次，语义版本负责说明校准口径。",
        ],
    }


def get_model_version_registry() -> dict[str, Any]:
    return {
        "stock_selection_lgbm_ranker": {
            **get_stock_selection_lgbm_version_contract(),
            "sync_files": [
                "README.md",
                "fix-ml-1.md",
                "docs/architecture/MODEL_VERSION_REGISTRY.md",
                "docs/architecture/MODEL_FEATURE_INTEGRATION_GUIDE.md",
                "share/contracts/stock_selection_feature_supply_registry.py",
                "zservices/training/moe_training_runtime.py",
                "tools/train_stock_selection_lgbm_ranker_ssot_p0.py",
                "tools/report_model_versions.py",
                "zservices/trading/stock_selection_moe_weekly_compare_service.py",
                "zservices/trading/stock_selector_config_registry.py",
            ],
        },
        "stock_selection_supervised": {
            **get_stock_selection_supervised_version_contract(),
            "sync_files": [
                "README.md",
                "docs/architecture/MODEL_VERSION_REGISTRY.md",
                "zservices/training/moe_training_runtime.py",
                "tools/report_model_versions.py",
                "models/stock_selection_supervised/",
                "runtime_data/stock_selection_supervised/",
            ],
        },
        "rl_trader_training": {
            **get_rl_observation_version_contract(),
            "sync_files": [
                "README.md",
                "docs/architecture/PROJECT_CONTRACTS.md",
                "docs/architecture/MODEL_VERSION_REGISTRY.md",
                "config/training_schedule.json",
                "zservices/training/rl_training_runtime_observation.py",
                "strategies/ai_traders/trader_stable_observation.py",
                "tools/run_rl_training_from_schedule.py",
                "tools/report_model_versions.py",
                "tests/unit/zservices/training/test_rl_training_env_enable_fundamental.py",
            ],
        },
        "market_env_training": {
            **get_market_env_version_contract(),
            "sync_files": [
                "README.md",
                "docs/architecture/PROJECT_CONTRACTS.md",
                "docs/architecture/MODEL_VERSION_REGISTRY.md",
                "zservices/market_env/training_runtime.py",
                "tools/report_model_versions.py",
                "zservices/market_env/daily_facts_runtime.py",
            ],
        },
        "sector_env_training": {
            **get_sector_env_version_contract(),
            "sync_files": [
                "README.md",
                "docs/architecture/PROJECT_CONTRACTS.md",
                "docs/architecture/MODEL_VERSION_REGISTRY.md",
                "zservices/market_env/sector_env_training_runtime.py",
                "tools/report_model_versions.py",
            ],
        },
    }


__all__ = [
    "STOCK_SELECTION_LGBM_DESIGN_VERSION",
    "STOCK_SELECTION_LGBM_FEATURE_SET_VERSION",
    "STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION",
    "STOCK_SELECTION_SUPERVISED_DESIGN_VERSION",
    "STOCK_SELECTION_SUPERVISED_FEATURE_SET_VERSION",
    "STOCK_SELECTION_SUPERVISED_LABEL_VERSION",
    "RL_OBSERVATION_SCHEMA_VERSION_LEGACY",
    "RL_OBSERVATION_SCHEMA_VERSION_FORMAL",
    "RL_OBSERVATION_SCHEMA_VERSION_STOCK_BEHAVIOR",
    "MARKET_ENV_MODEL_FAMILY_VERSION",
    "MARKET_ENV_FEATURE_PROFILE_VERSION",
    "MARKET_ENV_MANIFEST_SCHEMA_VERSION",
    "SECTOR_ENV_CALIBRATION_VERSION",
    "SECTOR_ENV_SUMMARY_FEATURE_SET_VERSION",
    "SECTOR_ENV_MANIFEST_SCHEMA_VERSION",
    "get_stock_selection_lgbm_version_contract",
    "get_stock_selection_supervised_version_contract",
    "get_rl_observation_version_contract",
    "get_market_env_version_contract",
    "get_sector_env_version_contract",
    "get_model_version_registry",
]
