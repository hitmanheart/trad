#!/usr/bin/env python3
"""
数据缺口分析模块

从UnifiedDataDownloader中提取的数据状态检查和缺口分析逻辑。
"""

from typing import Any

from core.audit import audit_logger
from core.services.gap_analysis_service import GapAnalysisService
from core.system_status import SystemStatus
from ui.utils.data_status_checker import DataStatusChecker

from .symbol_resolver import SymbolResolver


class DataGapAnalyzer:
    """数据缺口分析器
    
    负责数据状态检查、缺口分析和下载估算。
    """
    
    def __init__(self, config_manager):
        """初始化分析器
        
        Args:
            config_manager: 配置管理器
        """
        self.config_manager = config_manager
        
        # 初始化组件
        self.system_status = SystemStatus()
        self.data_status_checker = DataStatusChecker(config_manager)
        self.gap_analysis_service = GapAnalysisService(config_manager)
        self.symbol_resolver = SymbolResolver(config_manager)
    
    def get_data_status(self, data_type: str = "stock") -> dict[str, Any]:
        """获取数据状态
        
        Args:
            data_type: 数据类型
            
        Returns:
            数据状态字典
        """
        try:
            status = self.data_status_checker.get_comprehensive_status(data_type)
            
            audit_logger.info(
                "获取数据状态",
                extra={
                    "stage": "data_analysis",
                    "data_type": data_type,
                    "status_keys": list(status.keys()) if status else [],
                }
            )
            
            return status
            
        except Exception as e:
            audit_logger.error(
                "获取数据状态失败",
                extra={
                    "stage": "data_analysis",
                    "data_type": data_type,
                    "error": str(e),
                }
            )
            return {"error": str(e)}
    
    def analyze_data_gaps(
        self,
        data_type: str = "stock",
        symbols: list[str] | None = None,
        use_full_market: bool = False,
        trace_id: str | None = None
    ) -> dict[str, Any]:
        """分析数据缺口
        
        Args:
            data_type: 数据类型 ("stock", "fund", "index")
            symbols: 指定的符号列表
            use_full_market: 是否使用全市场数据
            trace_id: 追踪ID
            
        Returns:
            缺口分析结果
        """
        try:
            # 解析符号
            target_symbols = self.symbol_resolver.resolve_symbols(
                symbols=symbols,
                data_type=data_type,
                use_full_market=use_full_market
            )
            
            if not target_symbols:
                return {
                    "gaps": [],
                    "summary": {
                        "total_gaps": 0,
                        "estimated_download_time": "0分钟",
                        "estimated_data_size": "0MB"
                    },
                    "diagnosis": self.symbol_resolver.diagnose_empty_stock_pool() if data_type == "stock" else {}
                }
            
            # 执行缺口分析
            gaps_result = self.gap_analysis_service.analyze_gaps(
                symbols=target_symbols,
                data_type=data_type,
                trace_id=trace_id
            )
            
            # 估算下载时间和数据量
            summary = self._estimate_download_metrics(gaps_result.get("gaps", []), data_type)
            
            result = {
                "gaps": gaps_result.get("gaps", []),
                "summary": summary,
                "metadata": {
                    "total_symbols": len(target_symbols),
                    "data_type": data_type,
                    "use_full_market": use_full_market,
                    "analysis_time": gaps_result.get("analysis_time"),
                }
            }
            
            audit_logger.info(
                "数据缺口分析完成",
                extra={
                    "stage": "data_analysis",
                    "data_type": data_type,
                    "total_symbols": len(target_symbols),
                    "total_gaps": summary["total_gaps"],
                    "trace_id": trace_id,
                }
            )
            
            return result
            
        except Exception as e:
            audit_logger.error(
                "数据缺口分析失败",
                extra={
                    "stage": "data_analysis",
                    "data_type": data_type,
                    "error": str(e),
                    "trace_id": trace_id,
                }
            )
            return {"error": str(e)}
    
    def perform_dry_run_analysis(
        self,
        data_type: str = "stock",
        symbols: list[str] | None = None,
        use_full_market: bool = False
    ) -> dict[str, Any]:
        """执行干运行分析
        
        Args:
            data_type: 数据类型
            symbols: 指定的符号列表
            use_full_market: 是否使用全市场数据
            
        Returns:
            干运行分析结果
        """
        try:
            # 生成trace_id
            from core.audit import generate_trace_id
            trace_id = generate_trace_id()
            
            # 执行缺口分析
            analysis_result = self.analyze_data_gaps(
                data_type=data_type,
                symbols=symbols,
                use_full_market=use_full_market,
                trace_id=trace_id
            )
            
            # 添加干运行标识
            analysis_result["dry_run"] = True
            analysis_result["trace_id"] = trace_id
            
            audit_logger.info(
                "干运行分析完成",
                extra={
                    "stage": "data_analysis",
                    "data_type": data_type,
                    "dry_run": True,
                    "trace_id": trace_id,
                }
            )
            
            return analysis_result
            
        except Exception as e:
            audit_logger.error(
                "干运行分析失败",
                extra={
                    "stage": "data_analysis",
                    "data_type": data_type,
                    "error": str(e),
                }
            )
            return {"error": str(e)}
    
    def _estimate_download_metrics(self, gaps: list[dict[str, Any]], data_type: str) -> dict[str, Any]:
        """估算下载指标
        
        Args:
            gaps: 缺口列表
            data_type: 数据类型
            
        Returns:
            估算指标字典
        """
        if not gaps:
            return {
                "total_gaps": 0,
                "estimated_download_time": "0分钟",
                "estimated_data_size": "0MB"
            }
        
        total_gaps = len(gaps)
        
        # 根据数据类型估算下载时间（每个缺口的平均时间）
        time_per_gap = {
            "stock": 2,    # 2秒/缺口
            "fund": 3,     # 3秒/缺口
            "index": 1     # 1秒/缺口
        }.get(data_type, 2)
        
        estimated_seconds = total_gaps * time_per_gap
        estimated_minutes = max(1, estimated_seconds // 60)
        
        # 估算数据大小（每个缺口的平均大小）
        size_per_gap_mb = {
            "stock": 0.1,   # 0.1MB/缺口
            "fund": 0.05,   # 0.05MB/缺口
            "index": 0.02   # 0.02MB/缺口
        }.get(data_type, 0.1)
        
        estimated_size_mb = total_gaps * size_per_gap_mb
        
        return {
            "total_gaps": total_gaps,
            "estimated_download_time": f"{estimated_minutes}分钟",
            "estimated_data_size": f"{estimated_size_mb:.1f}MB"
        }