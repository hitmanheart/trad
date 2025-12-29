"""
文件路径：zservices/data/gap_analysis/mixins/gate_mixin.py
文件名：gate_mixin.py
主要职责：GapAnalysisService 的 GapAnalysisGateMixin（从原超大文件拆分）。
"""

from __future__ import annotations

# 为保持迁移最小风险，这里复用与原文件一致的导入集合（后续可再收敛）。
import logging
import functools
import hashlib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any, TYPE_CHECKING, TypedDict, cast

from zservices.trading.universe_resolver import AssetType, UniverseResolver
from zservices.trading.calendar_service import CalendarSource, get_calendar_service

from share.types import DataType as GapDataType
from trad_data.metadata.manager_factory import MetaManagerFactory
from share.exceptions import (
    GapAnalysisException,
    ValidationError as KernelValidationError,  # noqa: F401
)
from zinfra.exceptions import BusinessLogicError
from zinfra.base.audit import generate_trace_id
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zinfra.persistence.data_consistency_manager import get_data_consistency_manager
from zinfra.persistence.cache_strategy_manager import get_cache_strategy_manager

from zservices.data.data_baseline_service import (
    DataBaseline,
    DataType as BaselineDataType,
    get_data_baseline_service,
)
from zservices.data.gap_analysis.audit import audit_logger
from zservices.data.gap_analysis.defaults import (
    _clone_default_estimation_params,
    _clone_default_gate_thresholds,
)
from zservices.data.gap_analysis.types import GateDecision, GapAnalysisResult, GapInfo

_module_logger = logging.getLogger(__name__)


class GapAnalysisGateMixin:
    if TYPE_CHECKING:
        estimation_params: dict[str, Any]
        gate_thresholds: dict[str, Any]
        logger: logging.Logger

    def _estimate_download_requirements(self, gaps: list[GapInfo], data_type: GapDataType) -> tuple[float, int]:
        """估算下载时间和数据量"""
        if not gaps:
            return 0.0, 0
        # 根据数据类型获取估算参数
        data_category = self._get_data_category(data_type)
        params = self.estimation_params.get(data_category, self.estimation_params["stock"])
        total_days = sum(gap.gap_days for gap in gaps)
        # 估算时间(分钟)
        estimated_seconds = total_days * params["seconds_per_trading_day"]
        estimated_minutes = estimated_seconds / 60.0
        # 估算数据量(MB)
        estimated_kb = total_days * params["kb_per_trading_day"]
        estimated_mb = int(estimated_kb / 1024)
        return estimated_minutes, estimated_mb

    def _get_data_category(self, data_type: GapDataType) -> str:
        """获取数据类别（扩展支持10种数据类型）

        ✅ Phase 3.1: 映射9种数据类型到差异化估算参数

        分类用于估算下载时间和数据量，根据数据类型的特征分为：
        - basic_info: 基本信息类（STOCK_BASIC, SHARE_CAPITAL）- 几乎不变
        - fundamental: 基本面类（STOCK_FUNDAMENTAL）- 按季度/年度更新
        - money_flow: 资金流类（DRAGON_TIGER_LIST, INSTITUTIONAL_FLOW）
        - stock_technical: 技术指标类（STOCK_TECHNICAL）- 数据量大
        - index: 指数数据（INDEX_DAILY）
        - fund_data: 基金数据（FUND_DATA）
        - stock: 股票类数据（STOCK）- 默认类别
        """
        # 基本信息类（几乎不变）
        if data_type in [
            GapDataType.STOCK_BASIC,      # 股票基本信息
            GapDataType.SHARE_CAPITAL,    # 股本结构
        ]:
            return "basic_info"

        # 基本面类（变化慢）
        elif data_type in [GapDataType.STOCK_FUNDAMENTAL]:
            return "fundamental"

        # 资金流类（中等大小，下载较快）
        elif data_type in [
            GapDataType.FUND_DATA,
            GapDataType.DRAGON_TIGER_LIST,      # 龙虎榜数据
            GapDataType.INSTITUTIONAL_FLOW,     # 机构资金流
        ]:
            return "money_flow"

        # 技术指标类（数据量大）
        elif data_type in [GapDataType.STOCK_TECHNICAL]:
            return "stock_technical"

        # 指数相关数据（下载最快）
        elif data_type in [GapDataType.INDEX_DAILY]:
            return "index"

        # 股票相关数据（默认类别）
        else:
            # 包括：STOCK 等
            return "stock"

    def _make_gate_decision(self, gaps: list[GapInfo], estimated_time: float, estimated_volume: int) -> tuple[GateDecision, str]:
        """做出Gate决策"""
        # ===== 临时调试日志 START =====
        self.logger.debug(
            f"🚪 [GATE-DECISION] 评估下载请求: gaps={len(gaps)}, "
            f"time={estimated_time:.1f}min, volume={estimated_volume}MB"
        )
        # ===== 临时调试日志 END =====

        # 检查各种阈值
        if len(gaps) >= self.gate_thresholds["max_gaps_block"]:
            decision_msg = f"缺口数量过多({len(gaps)}),超过阻塞阈值"
            # ===== 临时调试日志 START =====
            self.logger.warning(f"❌ [GATE-DECISION] BLOCK: {decision_msg}")
            # ===== 临时调试日志 END =====
            return GateDecision.BLOCK, decision_msg
        if estimated_time >= self.gate_thresholds["max_time_block_minutes"]:
            decision_msg = f"预估时间过长({estimated_time:.1f}分钟),超过阻塞阈值"
            # ===== 临时调试日志 START =====
            self.logger.warning(f"❌ [GATE-DECISION] BLOCK: {decision_msg}")
            # ===== 临时调试日志 END =====
            return GateDecision.BLOCK, decision_msg
        if estimated_volume >= self.gate_thresholds["max_volume_block_mb"]:
            decision_msg = f"预估数据量过大({estimated_volume}MB),超过阻塞阈值"
            # ===== 临时调试日志 START =====
            self.logger.warning(f"❌ [GATE-DECISION] BLOCK: {decision_msg}")
            # ===== 临时调试日志 END =====
            return GateDecision.BLOCK, decision_msg
        # 检查单个标的的最大缺口天数
        max_symbol_gap_days = max((gap.gap_days for gap in gaps), default=0)
        if max_symbol_gap_days >= self.gate_thresholds["max_symbol_gap_days_block"]:
            decision_msg = f"单个标的缺口天数过多({max_symbol_gap_days}),超过阻塞阈值"
            # ===== 临时调试日志 START =====
            self.logger.warning(f"❌ [GATE-DECISION] BLOCK: {decision_msg}")
            # ===== 临时调试日志 END =====
            return GateDecision.BLOCK, decision_msg
        # 检查警告阈值
        if (len(gaps) >= self.gate_thresholds["max_gaps_warn"] or
            estimated_time >= self.gate_thresholds["max_time_warn_minutes"] or
            estimated_volume >= self.gate_thresholds["max_volume_warn_mb"] or
            max_symbol_gap_days >= self.gate_thresholds["max_symbol_gap_days_warn"]):
            decision_msg = "存在较多缺口,建议分批处理"
            # ===== 临时调试日志 START =====
            self.logger.info(f"⚠️ [GATE-DECISION] WARN: {decision_msg}")
            # ===== 临时调试日志 END =====
            return GateDecision.WARN, decision_msg

        # ===== 临时调试日志 START =====
        self.logger.info(f"✅ [GATE-DECISION] PASS: 缺口分析通过,可以进行下载")
        # ===== 临时调试日志 END =====
        return GateDecision.PASS, "缺口分析通过,可以进行下载"

    def _generate_diagnosis(
        self,
        target_symbols: list[str],
        gaps: list[GapInfo],
        data_type: GapDataType,
        use_full_market: bool,
    ) -> dict[str, Any]:
        """生成诊断信息"""
        if not target_symbols:
            return self._diagnose_empty_stock_pool(data_type, use_full_market)
        if not gaps:
            return {
                "status": "success",
                "message": f"{data_type.value} data is complete with no gaps",
                "suggestions": [],
            }
        gap_by_priority: dict[str, int] = {}
        for gap in gaps:
            gap_by_priority[gap.priority] = gap_by_priority.get(gap.priority, 0) + 1
        suggestions: list[str] = []
        if gap_by_priority.get("critical", 0) > 0:
            suggestions.append("Critical gaps detected, handle immediately")
        if gap_by_priority.get("high", 0) > 10:
            suggestions.append("High-priority gaps are numerous, consider staged downloads")
        if len(gaps) > 100:
            suggestions.append("Many gaps detected, review data stability and downloader capacity")
        status = "warning" if suggestions else "info"
        return {
            "status": status,
            "message": f"Detected {len(gaps)} {data_type.value} gaps",
            "gap_distribution": gap_by_priority,
            "suggestions": suggestions,
        }

    def _diagnose_empty_stock_pool(self, data_type: GapDataType, use_full_market: bool) -> dict[str, Any]:
        """诊断空标的池"""
        suggestions: list[str] = []
        diagnosis: dict[str, Any] = {
            "status": "warning",
            "message": "Symbol universe is empty; gap analysis cannot proceed",
            "suggestions": suggestions,
        }
        if use_full_market:
            suggestions.append("Check universe resolver configuration")
            suggestions.append("Verify data source connectivity")
        else:
            suggestions.append("Provide explicit symbol list")
        return diagnosis

    def _get_default_config(self) -> dict[str, Any]:
        """获取默认配置"""
        return {
            "cache_ttl_seconds": 3600,  # 缓存1小时
            "gate_thresholds": {
                "max_gaps_warn": 1000,
                "max_gaps_block": 5000,
                "max_time_warn_minutes": 60,
                "max_time_block_minutes": 180,
                "max_volume_warn_mb": 1024,
                "max_volume_block_mb": 5120,
                "max_symbol_gap_days_warn": 365,
                "max_symbol_gap_days_block": 1095,
            },
            "estimation_params": {
                "base_time_per_symbol_seconds": 0.5,
                "base_volume_per_symbol_kb": 10,
                "complexity_multiplier": 1.2,
            },
            "diagnosis": {
                "enable_detailed_analysis": True,
                "max_sample_gaps": 100,
            }
        }

    # UnifiedBaseManager抽象方法实现
