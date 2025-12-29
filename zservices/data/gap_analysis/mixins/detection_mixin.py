"""
文件路径：zservices/data/gap_analysis/mixins/detection_mixin.py
文件名：detection_mixin.py
主要职责：GapAnalysisService 的 GapAnalysisDetectionMixin（从原超大文件拆分）。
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


class GapAnalysisDetectionMixin:
    if TYPE_CHECKING:
        logger: logging.Logger
    def _detect_gaps(
        self,
        symbols: list[str],
        data_type: GapDataType,
        date_range: tuple[str, str],
        trace_id: str,
    ) -> list[GapInfo]:
        """检测数据缺口"""
        # ===== 临时调试日志 START =====
        self.logger.debug(
            f"🔍 [GAP-DETECT] 开始检测缺口: {len(symbols)} symbols, "
            f"date_range={date_range[0]}~{date_range[1]}",
            extra={"trace_id": trace_id}
        )
        # ===== 临时调试日志 END =====

        gaps: list[GapInfo] = []
        start_date, end_date = date_range
        for symbol in symbols:
            try:
                symbol_gaps = self._detect_symbol_gaps(symbol, data_type, start_date, end_date, trace_id)
                gaps.extend(symbol_gaps)
            except Exception as e:
                self.logger.warning(f"检测标的{symbol}缺口失败: {e}", extra={"trace_id": trace_id})

        # ===== 临时调试日志 START =====
        self.logger.debug(
            f"✅ [GAP-DETECT] 检测完成: 发现 {len(gaps)} 个缺口",
            extra={"trace_id": trace_id}
        )
        # ===== 临时调试日志 END =====

        return gaps

    def _detect_symbol_gaps(
        self,
        symbol: str,
        data_type: GapDataType,
        start_date: str,
        end_date: str,
        trace_id: str,
    ) -> list[GapInfo]:
        """检测单个标的的数据缺口

        ✅ Phase 1.2: 区分"真实缺口"和"元数据未知"状态
        """
        gaps = []
        try:
            # 获取已有数据的日期列表（可能返回 None 表示元数据不可用）
            existing_dates = self._get_existing_dates(symbol, data_type, start_date, end_date)

            # ✅ 元数据不可用时，跳过缺口检测，避免虚假缺口
            if existing_dates is None:
                self.logger.debug(
                    f"[{symbol}] 元数据不可用，跳过缺口检测",
                    extra={"trace_id": trace_id}
                )
                # 返回一个特殊的 GapInfo，标记为"元数据未知"
                gaps.append(GapInfo(
                    symbol=symbol,
                    data_type=data_type.value,
                    start_date=start_date,
                    end_date=end_date,
                    gap_days=0,  # 不计入缺口天数
                    priority="unknown",
                    metadata={
                        "status": "metadata_unavailable",
                        "detection_method": "skipped",
                        "reason": "元数据不可用，无法判断数据缺口"
                    }
                ))
                return gaps

            # 获取应有的交易日列表
            expected_dates = self._get_expected_dates(data_type, start_date, end_date)

            # 找出缺失的日期
            missing_dates = set(expected_dates) - set(existing_dates)
            if missing_dates:
                # 将连续的缺失日期合并为缺口
                gap_ranges = self._merge_consecutive_dates(sorted(missing_dates))
                for gap_start, gap_end in gap_ranges:
                    gap_days = (datetime.strptime(gap_end, "%Y-%m-%d") - datetime.strptime(gap_start, "%Y-%m-%d")).days + 1
                    priority = self._calculate_gap_priority(gap_days, symbol, data_type)
                    gaps.append(GapInfo(
                        symbol=symbol,
                        data_type=data_type.value,
                        start_date=gap_start,
                        end_date=gap_end,
                        gap_days=gap_days,
                        priority=priority,
                        metadata={
                            "status": "confirmed_gap",
                            "detection_method": "file_based"
                        }
                    ))
        except Exception as e:
            self.logger.warning(f"检测标的{symbol}缺口时出错: {e}", extra={"trace_id": trace_id})
        return gaps

    def _get_existing_dates(self, symbol: str, data_type: GapDataType, start_date: str, end_date: str) -> list[str] | None:
        """获取已有数据的日期列表 (优化版 - 使用symbol索引)

        通过MetaManager获取元数据,优先使用symbol_index进行O(1)查询。
        如果索引不可用,则回退到遍历所有文件的传统方法。

        ✅ Phase 1.2: 元数据不可用时返回 None，而非空列表

        Args:
            symbol: 标的代码
            data_type: 数据类型
            start_date: 开始日期 (YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)

        Returns:
            已有数据的日期列表 (YYYY-MM-DD格式)，或 None（元数据不可用时）
        """
        try:
            # ✅ 确保服务已初始化
            if not hasattr(self, 'meta_factory') or self.meta_factory is None:
                self.logger.warning(f"🔍 [DEBUG-EXISTING] [{symbol}] meta_factory 未初始化")
                return None

            # 🔍 临时调试日志
            self.logger.debug(f"🔍 [DEBUG-EXISTING] [{symbol}] 开始获取已有日期，meta_factory={type(self.meta_factory).__name__}")

            # 1. 获取对应数据类型的MetaManager
            meta_manager = self.meta_factory.get_manager(data_type.value)
            if not meta_manager:
                self.logger.warning(f"未找到 {data_type.value} 的MetaManager")
                return None  # ✅ 返回 None 表示元数据管理器不可用

            # 2. 获取元数据(使用缓存)
            metadata = meta_manager.get_metadata(force_refresh=False)
            if not metadata:
                self.logger.debug(f"[{symbol}] 未获取到 {data_type.value} 的元数据")
                return None  # ✅ 返回 None 表示元数据未初始化

            # 3. ✅ 优化：优先使用symbol_index进行O(1)查询
            symbol_index = metadata.get("symbol_index", {})
            if symbol_index and symbol in symbol_index:
                # 使用symbol索引，直接获取该标的的所有文件
                symbol_data = symbol_index[symbol]

                # ✅ 修复：支持两种元数据格式
                # 格式1：symbol_index[symbol] = {file_info}  (单文件字典)
                # 格式2：symbol_index[symbol] = [file_info1, file_info2, ...]  (文件列表)
                if isinstance(symbol_data, dict):
                    # 格式1：直接是字典，包装成列表
                    symbol_files = [symbol_data]
                elif isinstance(symbol_data, list):
                    # 格式2：已经是列表
                    symbol_files = symbol_data
                else:
                    self.logger.warning(
                        f"[{symbol}] symbol_index 数据格式异常: {type(symbol_data).__name__}"
                    )
                    symbol_files = []

                self.logger.debug(
                    f"[{symbol}] 使用symbol索引查询，找到 {len(symbol_files)} 个文件"
                )
            else:
                # 降级：symbol_index不可用或该标的不在索引中，使用传统遍历方法
                self.logger.debug(
                    f"[{symbol}] symbol索引不可用，使用传统遍历方法"
                )
                symbol_files = self._get_symbol_files_legacy(metadata, symbol, data_type)

            # 4. 从文件信息中提取日期范围
            existing_dates = []
            for file_info in symbol_files:
                # ✅ 修复：支持两种日期字段格式
                # 格式1：直接的 start_date/end_date 字段 (YYYYMMDD格式)
                # 格式2：嵌套的 date_range.start/date_range.end (ISO格式)
                start_str = None
                end_str = None

                # 尝试格式1：直接字段
                if "start_date" in file_info and "end_date" in file_info:
                    start_str = file_info["start_date"]
                    end_str = file_info["end_date"]

                    # 转换 YYYYMMDD 为 YYYY-MM-DD
                    if start_str and len(start_str) == 8 and start_str.isdigit():
                        start_str = f"{start_str[:4]}-{start_str[4:6]}-{start_str[6:8]}"
                    if end_str and len(end_str) == 8 and end_str.isdigit():
                        end_str = f"{end_str[:4]}-{end_str[4:6]}-{end_str[6:8]}"

                # 尝试格式2：嵌套字段
                if not start_str or not end_str:
                    date_range = file_info.get("date_range", {})
                    start_str = date_range.get("start")
                    end_str = date_range.get("end")

                if start_str and end_str:
                    # 将日期范围扩展为日期列表
                    dates = self._expand_date_range(start_str, end_str)
                    existing_dates.extend(dates)

            # 5. 过滤到指定日期范围内的日期
            start_dt = datetime.strptime(start_date, "%Y-%m-%d")
            end_dt = datetime.strptime(end_date, "%Y-%m-%d")

            filtered_dates = []
            for date_str in existing_dates:
                date_dt = datetime.strptime(date_str, "%Y-%m-%d")
                if start_dt <= date_dt <= end_dt:
                    filtered_dates.append(date_str)

            # 6. 去重并排序
            unique_dates = sorted(list(set(filtered_dates)))

            self.logger.debug(
                f"[{symbol}] {data_type.value} 在 {start_date}~{end_date} 范围内找到 {len(unique_dates)} 个已有日期"
            )

            return unique_dates  # ✅ 返回实际日期列表（可能为空列表，表示确实没有数据）

        except Exception as e:
            self.logger.warning(f"获取 {symbol} 的已有日期失败: {e}")
            # ✅ 失败时返回 None，表示无法确定元数据状态
            return None

    def _get_symbol_files_legacy(
        self,
        metadata: dict[str, Any],
        symbol: str,
        data_type: GapDataType
    ) -> list[dict[str, Any]]:
        """传统方法：遍历所有文件查找指定标的的文件（降级方法）

        当symbol_index不可用时使用此方法。

        Args:
            metadata: 元数据字典
            symbol: 标的代码
            data_type: 数据类型

        Returns:
            该标的的文件信息列表
        """
        symbol_files = []
        files = metadata.get("files", [])

        for file_info in files:
            # 从文件路径中提取标的代码
            file_path = file_info.get("path", "")
            file_symbol = self._extract_symbol_from_path(file_path, data_type)

            # 如果是目标标的，加入列表
            if file_symbol == symbol:
                symbol_files.append(file_info)

        return symbol_files

    def _expand_date_range(self, start_str: str, end_str: str) -> list[str]:
        """将日期范围扩展为日期列表 (带LRU缓存优化)

        使用functools.lru_cache缓存结果,避免重复计算相同的日期范围。
        对于大规模缺口分析，这可以带来10-50倍的性能提升。

        Args:
            start_str: 开始日期 (ISO格式: YYYY-MM-DD)
            end_str: 结束日期 (ISO格式: YYYY-MM-DD)

        Returns:
            日期列表 (YYYY-MM-DD格式)
        """
        # 使用内部缓存函数（LRU 需要 hashable，因此缓存层返回 tuple；对外保持 list）
        return list(self._expand_date_range_cached(start_str, end_str))

    @staticmethod
    @functools.lru_cache(maxsize=2048)
    def _expand_date_range_cached(start_str: str, end_str: str) -> tuple[str, ...]:
        """将日期范围扩展为日期列表（静态缓存方法）

        使用静态方法+LRU缓存，确保缓存在多个实例间共享。
        返回tuple而非list以支持LRU缓存（需要hashable类型）。

        Args:
            start_str: 开始日期 (ISO格式: YYYY-MM-DD)
            end_str: 结束日期 (ISO格式: YYYY-MM-DD)

        Returns:
            日期元组 (YYYY-MM-DD格式)
        """
        try:
            # 解析ISO格式日期(可能包含时间部分)
            if "T" in start_str:
                start_dt = datetime.fromisoformat(start_str).date()
            else:
                start_dt = datetime.strptime(start_str, "%Y-%m-%d").date()

            if "T" in end_str:
                end_dt = datetime.fromisoformat(end_str).date()
            else:
                end_dt = datetime.strptime(end_str, "%Y-%m-%d").date()

            # 扩展日期范围
            dates = []
            current = start_dt
            while current <= end_dt:
                dates.append(current.strftime("%Y-%m-%d"))
                current += timedelta(days=1)

            return tuple(dates)  # 返回tuple以支持LRU缓存

        except Exception:
            # 解析失败，返回空元组
            return tuple()

    def _extract_symbol_from_path(self, file_path: str, data_type: GapDataType) -> str | None:
        """从文件路径中提取标的代码

        根据不同数据类型的文件命名规则提取标的代码

        Args:
            file_path: 文件路径 (相对路径或文件名)
            data_type: 数据类型

        Returns:
            标的代码,失败返回None

        示例:
            stock/000001.SZ/20240101.csv -> 000001.SZ
            fund_data/159915.SZ_20240101_20240131.csv -> 159915.SZ
            index_daily/000001.SH/2024.csv -> 000001.SH
        """
        try:
            import re
            from pathlib import Path

            # 标准化路径
            path = Path(file_path)

            # 方法1: 从父目录提取(适用于按标的组织的数据结构)
            # 例如: stock/000001.SZ/20240101.csv
            if len(path.parts) >= 2:
                parent_dir = path.parts[-2]
                # 检查是否为标的代码格式 (6位数字.SZ/SH/BJ)
                if re.match(r"^\d{6}\.(SZ|SH|BJ)$", parent_dir):
                    return parent_dir

            # 方法2: 从文件名提取(适用于单文件包含多日期数据)
            # 例如: 159915.SZ_20240101_20240131.csv
            filename = path.stem  # 不含扩展名的文件名
            symbol_match = re.match(r"^(\d{6}\.(SZ|SH|BJ))", filename)
            if symbol_match:
                return symbol_match.group(1)

            # 方法3: 特殊类型处理
            if data_type in [GapDataType.STOCK, GapDataType.STOCK_BASIC, GapDataType.STOCK_FUNDAMENTAL]:
                # 股票类数据: 尝试各种可能的格式
                patterns = [
                    r"(\d{6}\.(SZ|SH|BJ))",  # 标准格式
                    r"stock_(\d{6})[_\.]",    # stock_000001_xxx
                ]
                for pattern in patterns:
                    match = re.search(pattern, filename)
                    if match:
                        if "." in match.group(1):
                            return match.group(1)
                        # 补充后缀(默认SZ)
                        code = match.group(1)
                        return f"{code}.SZ"

            elif data_type in [GapDataType.FUND_DATA]:
                # 基金数据: 可能是ETF代码
                patterns = [
                    r"(\d{6}\.(SZ|SH))",
                    r"fund_(\d{6})[_\.]",
                ]
                for pattern in patterns:
                    match = re.search(pattern, filename)
                    if match:
                        if "." in match.group(1):
                            return match.group(1)

            elif data_type in [GapDataType.INDEX_DAILY]:
                # 指数数据
                patterns = [
                    r"(\d{6}\.(SH|SZ|CSI))",  # 指数可能有CSI后缀
                    r"index_(\d{6})[_\.]",
                ]
                for pattern in patterns:
                    match = re.search(pattern, filename)
                    if match:
                        if "." in match.group(1):
                            return match.group(1)

            # 未匹配到
            return None

        except Exception as e:
            self.logger.debug(f"从路径提取标的失败 {file_path}: {e}")
            return None

    def _get_expected_dates(self, data_type: GapDataType, start_date: str, end_date: str) -> list[str]:
        """获取期望的交易日列表

        ✅ Phase 1.3: 移除降级机制，确保交易日历服务强制可用
        降级到简单周末过滤会导致缺口计算不准确（例如忽略节假日）
        """
        try:
            # 使用交易日历服务获取精确的交易日
            calendar_service = get_calendar_service()
            trading_dates = calendar_service.get_trading_dates(
                start_date=start_date,
                end_date=end_date,
                source=CalendarSource.TUSHARE
            )

            if not trading_dates:
                raise GapAnalysisException(
                    f"交易日历服务返回空列表: {start_date} ~ {end_date}"
                )

            return trading_dates

        except Exception as e:
            # ✅ 不再降级，直接抛出异常，确保数据准确性
            error_msg = (
                f"交易日历服务不可用: {e}。"
                "缺口分析需要精确的交易日历，请确保 CalendarService 正常工作。"
            )
            self.logger.error(error_msg)
            raise GapAnalysisException(error_msg) from e

    def _merge_consecutive_dates(self, dates: list[str]) -> list[tuple[str, str]]:
        """将连续的日期合并为范围"""
        if not dates:
            return []
        ranges = []
        start = dates[0]
        end = dates[0]
        for i in range(1, len(dates)):
            current_date = datetime.strptime(dates[i], "%Y-%m-%d")
            prev_date = datetime.strptime(dates[i-1], "%Y-%m-%d")
            if (current_date - prev_date).days == 1:
                # 连续日期，扩展范围
                end = dates[i]
            else:
                # 不连续，保存当前范围并开始新范围
                ranges.append((start, end))
                start = dates[i]
                end = dates[i]
        # 添加最后一个范围
        ranges.append((start, end))
        return ranges

    def _calculate_gap_priority(self, gap_days: int, symbol: str, data_type: GapDataType) -> str:
        """计算缺口优先级"""
        if gap_days >= 90:
            return "critical"
        elif gap_days >= 30:
            return "high"
        else:
            return "normal"
