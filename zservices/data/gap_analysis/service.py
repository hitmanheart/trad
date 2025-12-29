"""
文件路径：zservices/data/gap_analysis/service.py
文件名：service.py
主要职责：GapAnalysisService 组合类（把多个 mixin 组合为最终对外服务）。
"""

from __future__ import annotations

from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager

from .mixins.api_mixin import GapAnalysisApiMixin
from .mixins.cache_mixin import GapAnalysisCacheMixin
from .mixins.detection_mixin import GapAnalysisDetectionMixin
from .mixins.gate_mixin import GapAnalysisGateMixin
from .mixins.init_config_mixin import GapAnalysisInitConfigMixin
from .mixins.mapping_mixin import GapAnalysisMappingMixin


class GapAnalysisService(
    GapAnalysisInitConfigMixin,
    GapAnalysisApiMixin,
    GapAnalysisCacheMixin,
    GapAnalysisMappingMixin,
    GapAnalysisDetectionMixin,
    GapAnalysisGateMixin,
    UnifiedBaseManager,
):
    """数据缺口分析服务（组合类）

    说明：
    - 具体实现拆分在 mixins/ 下；此类仅负责组合与对外稳定入口。
    - BaseManager 能力来自 UnifiedBaseManager（位于 MRO 末尾，供 mixin super() 链调用）。
    """

    pass
