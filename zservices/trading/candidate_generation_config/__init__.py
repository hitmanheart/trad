"""
文件路径：zservices/trading/candidate_generation_config/__init__.py
文件名：__init__.py
文件职责：
- 暴露 CandidateGeneration 配置 registry 子域的 canonical 入口；
- 保持对外 import surface 稳定，不承载新的业务逻辑。
"""

from zservices.trading.candidate_generation_config.index_service import (
    DEFAULT_CANDIDATE_GENERATION_VERSION_ID,
    CandidateGenerationConfigRegistry,
    CandidateGenerationConfigVersion,
    get_candidate_generation_config_registry,
    load_effective_candidate_generation_config,
    load_effective_candidate_generation_config_readonly,
    resolve_candidate_generation_config_for_trader,
)

__all__ = [
    "DEFAULT_CANDIDATE_GENERATION_VERSION_ID",
    "CandidateGenerationConfigRegistry",
    "CandidateGenerationConfigVersion",
    "get_candidate_generation_config_registry",
    "load_effective_candidate_generation_config",
    "load_effective_candidate_generation_config_readonly",
    "resolve_candidate_generation_config_for_trader",
]
