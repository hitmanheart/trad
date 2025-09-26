"""
UI模型包

包含UI相关的数据模型和契约定义
"""

from .catalog_ui_data_model import CatalogUIDataModel

try:
    from .evolution_monitoring_contracts import (
        EvolutionMetrics,
        EvolutionMonitoringRequest,
        EvolutionMonitoringResponse,
        GenerationData,
        TribePerformance,
    )
except ImportError:
    # 进化监控契约模块可选，定义占位符类
    class EvolutionMetrics:
        """进化指标数据模型"""
        pass
    
    class GenerationData:
        """生成数据模型"""
        pass
    
    class TribePerformance:
        """部落性能模型"""
        pass
    
    class EvolutionMonitoringRequest:
        """进化监控请求"""
        pass
    
    class EvolutionMonitoringResponse:
        """进化监控响应"""
        pass

__all__ = [
    # 目录UI数据模型
    "CatalogUIDataModel",
    
    # 进化监控契约（可选）
    "EvolutionMetrics",
    "GenerationData", 
    "TribePerformance",
    "EvolutionMonitoringRequest",
    "EvolutionMonitoringResponse",
]