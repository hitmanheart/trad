"""
文件路径：zservices/data/gap_analysis/mixins/detection_mixin.py
文件名：detection_mixin.py
主要职责：GapAnalysisService 的 GapAnalysisDetectionMixin（从原超大文件拆分）。
"""

from __future__ import annotations

import logging
import functools
import re
from collections.abc import Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

from zservices.trading.calendar_service import CalendarSource, get_calendar_service

from share.types import DataType as GapDataType
from share.exceptions import GapAnalysisException
from zservices.data.gap_analysis.types import GapInfo, JsonDict


class _MetadataManagerLike(Protocol):
    _cache: Mapping[str, object]

    def load(self, data_type: GapDataType) -> object: ...

    def get_index_mapping(self, data_type: GapDataType) -> object: ...

    def _get_storage_mode(self, data_type: GapDataType) -> str: ...


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _to_iso_date(value: object) -> str | None:
    s = str(value or "").strip()
    if not s:
        return None
    if "-" in s and len(s) >= 10:
        return s[:10]
    s = s.replace("-", "")
    if len(s) >= 8 and s[:8].isdigit():
        s = s[:8]
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    return None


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
            except (GapAnalysisException, RuntimeError, TypeError, ValueError, AttributeError) as e:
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
            existing_dates = self.get_existing_dates(symbol, data_type, start_date, end_date)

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
            expected_dates = self.get_expected_dates(data_type, start_date, end_date)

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
        except (GapAnalysisException, RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning(f"检测标的{symbol}缺口时出错: {e}", extra={"trace_id": trace_id})
        return gaps

    def _get_symbol_based_existing_dates(
        self,
        *,
        mm: _MetadataManagerLike,
        symbol: str,
        data_type: GapDataType,
        start_date: str,
        end_date: str,
    ) -> list[str] | None:
        index_cache = getattr(self, "_ssot_symbol_metadata_cache", None)
        if not isinstance(index_cache, dict):
            index_cache = {}
            setattr(self, "_ssot_symbol_metadata_cache", index_cache)
        entry = index_cache.get(data_type.value)
        if not isinstance(entry, dict):
            entry = mm.get_index_mapping(data_type)
            index_cache[data_type.value] = entry
        entry_dict = _dict_or_empty(entry)
        symbol_entry = _dict_or_empty(entry_dict.get(symbol))
        if not symbol_entry or symbol_entry.get("downloaded") is False:
            return []

        s0 = _to_iso_date(symbol_entry.get("start_date"))
        s1 = _to_iso_date(symbol_entry.get("end_date"))
        if not s0 or not s1:
            return []

        eff_start = max(start_date, s0)
        eff_end = min(end_date, s1)
        if eff_start > eff_end:
            return []
        return self.get_expected_dates(data_type, eff_start, eff_end)

    def _get_date_existing_dates(
        self,
        *,
        mm: _MetadataManagerLike,
        data_type: GapDataType,
        start_date: str,
        end_date: str,
        cache: dict[tuple[str, str, str, str], list[str]],
        cache_key: tuple[str, str, str, str],
    ) -> list[str]:
        mm.load(data_type)
        md = _dict_or_empty(_dict_or_empty(mm._cache).get(data_type.value))
        idx = _dict_or_empty(md.get("date_index"))
        keys = [
            k
            for k, v in idx.items()
            if isinstance(k, str) and not (isinstance(v, dict) and v.get("downloaded") is False)
        ]
        out = sorted({iso for k in keys if (iso := _to_iso_date(k)) and start_date <= iso <= end_date})
        cache[cache_key] = out
        return list(out)

    def _get_global_versioned_existing_dates(
        self,
        *,
        mm: _MetadataManagerLike,
        data_type: GapDataType,
        start_date: str,
        end_date: str,
        cache: dict[tuple[str, str, str, str], list[str]],
        cache_key: tuple[str, str, str, str],
    ) -> list[str]:
        mm.load(data_type)
        md = _dict_or_empty(_dict_or_empty(mm._cache).get(data_type.value))
        idx = _dict_or_empty(md.get("version_index"))

        if data_type == GapDataType.MACRO:
            keys = [
                k
                for k, v in idx.items()
                if isinstance(k, str) and not (isinstance(v, dict) and v.get("downloaded") is False)
            ]
            out = sorted({iso for k in keys if (iso := _to_iso_date(k)) and start_date <= iso <= end_date})
            cache[cache_key] = out
            return list(out)

        has_any = False
        if isinstance(idx, dict):
            for v in idx.values():
                if isinstance(v, dict) and v.get("downloaded") is False:
                    continue
                has_any = True
                break
        out = self.get_expected_dates(data_type, start_date, end_date) if has_any else []
        cache[cache_key] = out
        return list(out)

    def get_existing_dates(
        self, symbol: str, data_type: GapDataType, start_date: str, end_date: str
    ) -> list[str] | None:
        """获取已有数据的日期列表（SSOT-only）

        约束：
        - 仅读取 unified metadata SSOT（`trad_data/unified/metadata/*.meta.json`），避免扫盘/重复日期转换；
        - B2 后不再支持 legacy `MetaManagerFactory`（禁止动态导入旧扫描器）。

        ✅ Phase 1.2: 元数据不可用时返回 None，而非空列表
        """
        mm = getattr(self, "metadata_manager", None)
        if mm is None:
            return None
        metadata_manager = cast(_MetadataManagerLike, mm)

        try:
            # MetadataManager 的“存储模式”分类是内部接口；此处只用于读侧诊断与缺口判断分支。
            mode = metadata_manager._get_storage_mode(data_type)

            if mode in {"symbol_based", "event_based"}:
                return self._get_symbol_based_existing_dates(
                    mm=metadata_manager,
                    symbol=symbol,
                    data_type=data_type,
                    start_date=start_date,
                    end_date=end_date,
                )

            # date_based/period_based/global_versioned：existing_dates 对所有 symbol 相同；用实例缓存避免重复构建。
            cache_key = (data_type.value, start_date, end_date, mode)
            cache = getattr(self, "_ssot_date_existing_dates_cache", None)
            if not isinstance(cache, dict):
                cache = {}
                setattr(self, "_ssot_date_existing_dates_cache", cache)
            if cache_key in cache:
                return list(cache[cache_key])

            if mode in {"date_based", "period_based"}:
                return self._get_date_existing_dates(
                    mm=metadata_manager,
                    data_type=data_type,
                    start_date=start_date,
                    end_date=end_date,
                    cache=cache,
                    cache_key=cache_key,
                )

            if mode == "global_versioned":
                # 语义约束：
                # - MACRO：按日期版本（YYYYMMDD）视作“日快照”，可做交易日缺口判断；
                # - STOCK_BASIC：变化慢，缺口分析只关心“是否存在任一版本”，不按交易日判缺口，避免产生虚假缺口。
                return self._get_global_versioned_existing_dates(
                    mm=metadata_manager,
                    data_type=data_type,
                    start_date=start_date,
                    end_date=end_date,
                    cache=cache,
                    cache_key=cache_key,
                )

            return None
        except (RuntimeError, KeyError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning(f"SSOT 获取已有日期失败: {e}")
            return None

    def _get_symbol_files_legacy(
        self,
        metadata: JsonDict,
        symbol: str,
        data_type: GapDataType
    ) -> list[JsonDict]:
        """传统方法：遍历所有文件查找指定标的的文件（降级方法）

        当symbol_index不可用时使用此方法。

        Args:
            metadata: 元数据字典
            symbol: 标的代码
            data_type: 数据类型

        Returns:
            该标的的文件信息列表
        """
        symbol_files: list[JsonDict] = []
        files = metadata.get("files", [])
        if not isinstance(files, (list, tuple)):
            return symbol_files

        for file_info in files:
            if not isinstance(file_info, dict):
                continue
            # 从文件路径中提取标的代码
            file_path = file_info.get("path", "")
            if not isinstance(file_path, str):
                continue
            file_symbol = self._extract_symbol_from_path(file_path, data_type)

            # 如果是目标标的，加入列表
            if file_symbol == symbol:
                symbol_files.append({str(key): value for key, value in file_info.items()})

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

        except (TypeError, ValueError):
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

        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.debug(f"从路径提取标的失败 {file_path}: {e}")
            return None

    def get_expected_dates(self, data_type: GapDataType, start_date: str, end_date: str) -> list[str]:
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

        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError, GapAnalysisException) as e:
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
