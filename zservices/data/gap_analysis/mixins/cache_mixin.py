"""
文件路径：zservices/data/gap_analysis/mixins/cache_mixin.py
文件名：cache_mixin.py
主要职责：GapAnalysisService 的 GapAnalysisCacheMixin（从原超大文件拆分）。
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
from typing import TYPE_CHECKING, Any, TypedDict, cast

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
    get_data_baseline_service,
)
from zservices.data.gap_analysis.audit import audit_logger
from zservices.data.gap_analysis.defaults import (
    _clone_default_estimation_params,
    _clone_default_gate_thresholds,
)
from zservices.data.gap_analysis.types import GateDecision, GapAnalysisResult, GapInfo
_module_logger = get_logger(__name__)


class GapAnalysisCacheMixin:
    logger: logging.Logger = _module_logger

    if TYPE_CHECKING:
        from zinfra.persistence.cache_strategy_manager import ICacheManager

        cache_manager: ICacheManager | None
    else:
        cache_manager: Any | None

    # B2（元数据统一 SSOT）后：不再支持 legacy MetaManagerFactory。
    meta_factory: Any | None

    def _get_cached_result(
        self,
        symbols: list[str] | None,
        data_type: GapDataType,
        use_full_market: bool,
        start_date: str | None,
        end_date: str | None,
        trace_id: str,
      ) -> GapAnalysisResult | None:
          """获取缓存结果"""
          try:
              cache_manager = self.cache_manager
              if cache_manager is None:
                  return None
              cache_key = self._generate_cache_key(symbols, data_type, use_full_market, start_date, end_date)
              cached_data = cache_manager.get(cache_key)
              if isinstance(cached_data, dict) and cached_data:
                  result_data = dict(cached_data)
                  raw_gaps = result_data.get("gaps")
                  gaps = [
                      GapInfo(**gap_data)
                      for gap_data in (raw_gaps if isinstance(raw_gaps, list) else [])
                      if isinstance(gap_data, dict)
                  ]
                  result_data["gaps"] = gaps
                  result_data["gate_decision"] = GateDecision(result_data["gate_decision"])
                  return GapAnalysisResult(**result_data)
          except (RuntimeError, KeyError, TypeError, ValueError, AttributeError) as e:
              self.logger.warning(f"缓存读取失败: {e}", extra={"trace_id": trace_id})
          return None

    def _cache_result(
        self,
        result: GapAnalysisResult,
        symbols: list[str] | None,
        data_type: GapDataType,
        use_full_market: bool,
        start_date: str | None,
        end_date: str | None,
        trace_id: str,
      ) -> None:
          """缓存结果"""
          try:
              cache_manager = self.cache_manager
              if cache_manager is None:
                  return
              cache_key = self._generate_cache_key(symbols, data_type, use_full_market, start_date, end_date)
              # 序列化结果
              cache_data = result.to_dict()
              # 缓存1小时
              cache_manager.set(cache_key, cache_data, ttl=3600)
          except (RuntimeError, TypeError, ValueError, AttributeError) as e:
              self.logger.warning(f"缓存写入失败: {e}", extra={"trace_id": trace_id})

    def _generate_metadata_integrity_cache_key(
        self,
        symbols: list[str],
        data_type: GapDataType,
    ) -> str:
        symbols_hash = hashlib.md5("|".join(sorted(symbols)).encode()).hexdigest()[:10]
        return f"gap_analysis:metadata_integrity:data_type:{data_type.value}|symbols_hash:{symbols_hash}"

    def check_metadata_integrity(
        self,
        symbols: list[str],
        data_type: GapDataType,
        trace_id: str | None = None,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """检查元数据是否可用/可覆盖，并对结果做缓存。

        说明：
        - 本方法是给缺口分析前的“快速健康度检查”使用，避免因为元数据不可用导致误报缺口。
        - 缓存键不包含 trace_id/force_refresh，确保“先刷新、后命中缓存”的语义成立。
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        if not symbols:
            return {"status": "unknown", "cache_used": False, "reason": "empty_symbols"}

        cache_key = self._generate_metadata_integrity_cache_key(symbols, data_type)

        cache_manager = self.cache_manager
        if not force_refresh and cache_manager is not None:
            try:
                cached = cache_manager.get(cache_key)
                if isinstance(cached, dict):
                    cached = {**cached, "cache_used": True}
                    return cached
            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                self.logger.warning(f"元数据完整性缓存读取失败: {e}", extra={"trace_id": trace_id})

        # 计算/刷新元数据
        try:
            # SSOT-only（unified metadata）
            mm = getattr(self, "metadata_manager", None)
            if mm is None:
                return {
                    "status": "unknown",
                    "cache_used": False,
                    "reason": "metadata_manager_missing",
                }

            # MetadataManager 的“存储模式”分类是内部接口；此处只用于读侧诊断与健康度判断。
            mode = getattr(mm, "_get_storage_mode")(data_type)
            file_count = int(mm.get_file_count(data_type) or 0)

            # symbol_based/event_based 才做“missing_symbols”判定；date_based/global_versioned 无 symbol 维度
            missing_symbols: list[str] = []
            if mode in {"symbol_based", "event_based"}:
                index_keys = set(mm.get_index_mapping(data_type).keys())
                for s in symbols:
                    if s not in index_keys:
                        missing_symbols.append(s)

            if file_count == 0:
                status = "unknown"
            elif missing_symbols:
                status = "warning"
            else:
                status = "healthy"

            result = {
                "status": status,
                "cache_used": False,
                "data_type": data_type.value,
                "file_count": file_count,
                "missing_symbols": missing_symbols,
                "missing_symbols_count": len(missing_symbols),
                "metadata_mode": mode,
            }
        except (RuntimeError, KeyError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning(f"元数据完整性检查失败: {e}", extra={"trace_id": trace_id})
            result = {"status": "unknown", "cache_used": False, "reason": "exception"}

        cache_manager = self.cache_manager
        if cache_manager is not None:
            try:
                # 允许短 TTL，避免长期绑定过时元数据状态
                cache_manager.set(cache_key, result, ttl=600)
            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                self.logger.warning(f"元数据完整性缓存写入失败: {e}", extra={"trace_id": trace_id})

        return result

    def _generate_cache_key(
        self,
        symbols: list[str] | None,
        data_type: GapDataType,
        use_full_market: bool,
        start_date: str | None,
        end_date: str | None,
    ) -> str:
        """生成缓存键"""
        key_parts = [
            f"data_type:{data_type.value}",
            f"use_full_market:{use_full_market}",
            f"start_date:{start_date or 'auto'}",
            f"end_date:{end_date or 'auto'}",
        ]
        if symbols:
            symbols_hash = hashlib.md5("|".join(sorted(symbols)).encode()).hexdigest()[:8]
            key_parts.append(f"symbols_hash:{symbols_hash}")
        else:
            key_parts.append("symbols:auto")
        return "gap_analysis:" + "|".join(key_parts)
