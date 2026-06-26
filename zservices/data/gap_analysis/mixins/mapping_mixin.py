"""
文件路径：zservices/data/gap_analysis/mixins/mapping_mixin.py
文件名：mapping_mixin.py
主要职责：GapAnalysisService 的 GapAnalysisMappingMixin（从原超大文件拆分）。
"""

from __future__ import annotations
from zinfra.logging import get_logger

# 为保持迁移最小风险，这里复用与原文件一致的导入集合（后续可再收敛）。
import logging
import functools
import hashlib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Any, TypedDict, cast

from zservices.trading.universe_resolver import AssetType, UniverseResolver
from zservices.trading.calendar_service import CalendarSource, get_calendar_service

from share.types import DataType as GapDataType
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
    DataBaselineService,
    get_data_baseline_service,
)
from zservices.data.gap_analysis.audit import audit_logger
from zservices.data.gap_analysis.defaults import (
    _clone_default_estimation_params,
    _clone_default_gate_thresholds,
)
from zservices.data.gap_analysis.types import GateDecision, GapAnalysisResult, GapInfo

_module_logger = get_logger(__name__)


class GapAnalysisMappingMixin:
    logger: logging.Logger = _module_logger
    universe_resolver: UniverseResolver | None
    data_baseline_service: DataBaselineService | None

    def _resolve_target_symbols(
        self,
        symbols: list[str] | None,
        data_type: GapDataType,
        use_full_market: bool,
        trace_id: str | None = None,
    ) -> list[str]:
        """解析目标标的"""
        trace_id = trace_id or generate_trace_id()

        if symbols:
            return symbols

        if use_full_market:
            try:
                # 根据数据类型获取对应的资产类型
                asset_type = self._map_data_type_to_asset_type(data_type)
                resolver = self.universe_resolver

                if resolver is None:
                    raise BusinessLogicError("Target symbol resolution error: resolver unavailable")

                if hasattr(resolver, "get_symbols_by_type"):
                    return resolver.get_symbols_by_type(asset_type)
                get_universe = getattr(resolver, "get_universe", None)
                if callable(get_universe):
                    return get_universe(asset_type)
                raise BusinessLogicError("Target symbol resolution error: resolver method unavailable")
            except (BusinessLogicError, RuntimeError, TypeError, ValueError, AttributeError) as e:
                self.logger.error(
                    f"获取全市场标的失败: {e}",
                    extra={"trace_id": trace_id},
                )
                raise BusinessLogicError("Target symbol resolution error") from e

        return []

    def _map_data_type_to_asset_type(self, data_type: GapDataType) -> AssetType:
        """映射数据类型到资产类型"""
        mapping = {
            GapDataType.STOCK: AssetType.STOCK,
            GapDataType.INDEX_DAILY: AssetType.INDEX,
            GapDataType.FUND_DATA: AssetType.FUND,
            # 新增资金数据类型映射
            GapDataType.DRAGON_TIGER_LIST: AssetType.STOCK,
            GapDataType.INSTITUTIONAL_FLOW: AssetType.STOCK,
        }
        return mapping.get(data_type, AssetType.STOCK)

    def _calculate_date_range(
        self,
        data_type: GapDataType,
        start_date: str | None,
        end_date: str | None,
        trace_id: str,
    ) -> tuple[str, str]:
        """计算日期范围"""
        if start_date and end_date:
            return start_date, end_date
        try:
            # 使用数据基线服务获取默认范围
            baseline = self._get_data_baseline(data_type)
            if baseline:
                return baseline.start_date, baseline.end_date
        except (BusinessLogicError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning(f"获取数据基线失败: {e}", extra={"trace_id": trace_id})
        # 默认范围:过去一年到今天
        start_date = (datetime.now() - timedelta(days=365)).strftime("%Y-%m-%d")
        end_date = datetime.now().strftime("%Y-%m-%d")
        return start_date, end_date

    def _get_data_baseline(self, data_type: GapDataType) -> DataBaseline | None:
        """获取数据基线"""
        try:
            if self.data_baseline_service is None:
                return None
            baseline_type = self._map_gap_to_baseline_type(data_type)
            return self.data_baseline_service.get_baseline(baseline_type)
        except (BusinessLogicError, RuntimeError, TypeError, ValueError, AttributeError):
            return None

    def _map_gap_to_baseline_type(self, data_type: GapDataType) -> BaselineDataType:
        """映射缺口数据类型到基线数据类型"""
        mapping = {
            GapDataType.STOCK: BaselineDataType.STOCK,
            GapDataType.INDEX_DAILY: BaselineDataType.INDEX_DAILY,
            GapDataType.FUND_DATA: BaselineDataType.FUND_DATA,
            # 新增资金数据类型映射到基线类型
            GapDataType.DRAGON_TIGER_LIST: BaselineDataType.STOCK,
            GapDataType.INSTITUTIONAL_FLOW: BaselineDataType.STOCK,
        }
        return mapping.get(data_type, BaselineDataType.STOCK)
