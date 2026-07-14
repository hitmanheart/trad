#!/usr/bin/env python3
"""
统一数据状态服务, 整合DataGapPlanner和DataStatusChecker的功能, 提供统一的数据状态检查和缺口分析接口.
设计原则: 1. 单一职责: 专注于数据状态和缺口分析
2. 统一接口: 提供简洁的API供业务逻辑使用
3. 性能优化: 实现缓存以提高查询效率
4. 向后兼容: 与现有架构保持兼容"""

from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zinfra.logging import get_logger
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from collections.abc import Iterable
from collections.abc import Callable
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from dataclasses import dataclass
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from datetime import date, datetime
from threading import RLock
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from typing import Protocol, cast

from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from config.data_validation_config import get_validation_config
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zservices.data.core.metadata_manager import MetadataManager
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zinfra.base.audit import generate_trace_id
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from zservices.data.gap_analysis_service import get_gap_analysis_service

# 向后兼容导入
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from share.types import DataStatusLevel
from share.utils.json_mapping import as_json_dict_from_dict as _json_dict
from share.types import DataType


JsonDict = dict[str, object]
JsonRows = list[JsonDict]


class DataStatusCacheLike(Protocol):
    def get(self, key: str, default: object = None) -> object:
        ...

    def set(self, key: str, value: object, ttl: int | None = None) -> bool:
        ...

    def delete(self, key: str) -> bool:
        ...

    def clear(self, pattern: str | None = None) -> int:
        ...

    def get_keys(self) -> list[str]:
        ...

    def get_stats(self) -> dict[str, object]:
        ...


class _GapAnalysisResultLike(Protocol):
    gaps: list[object]


class _GapAnalysisServiceLike(Protocol):
    def analyze_gaps(
        self,
        *,
        symbols: list[str],
        data_type: DataType,
        use_full_market: bool,
        trace_id: str | None = None,
    ) -> _GapAnalysisResultLike:
        ...




def _str_value(value: object, default: str = "") -> str:
    if value is None:
        return default
    return str(value)


def _int_value(value: object, default: int = 0) -> int:
    try:
        if isinstance(value, (str, bytes, bytearray, int, float)):
            return int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return default


def _float_value(value: object, default: float = 0.0) -> float:
    try:
        if isinstance(value, (str, bytes, bytearray, int, float)):
            return float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return default


def resolve_data_status_cache_manager(
    cache_manager: DataStatusCacheLike | None = None,
) -> DataStatusCacheLike | None:
    """Resolve the read-side data-status cache without binding callers to globals."""
    if cache_manager is not None:
        return cache_manager

    try:
        from zinfra.persistence.cache_strategy_manager import resolve_cache_strategy_manager

        strategy_manager = resolve_cache_strategy_manager()
        strategy_manager.get_strategy("data_status")
        resolved_cache = strategy_manager.get_cache_manager("data_status")
        if resolved_cache is None:
            return None
        return cast(DataStatusCacheLike, resolved_cache)
    except (ImportError, RuntimeError, TypeError, ValueError, AttributeError):
        return None


@dataclass
class DataGapInfo:
    """数据缺口信息"""
    symbol: str
    start_date: str
    end_date: str
    missing_days: int
    priority: str = "medium"

    def to_dict(self) -> JsonDict:
        """转换为字典格式"""
        return {
            "symbol": self.symbol,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "missing_days": self.missing_days,
            "priority": self.priority,
        }


@dataclass
class DataStatusInfo:
    """数据状态信息"""
    status_level: DataStatusLevel
    message: str
    gaps: list[DataGapInfo] | JsonRows | None = None
    total_symbols: int = 0
    symbols_with_gaps: int = 0
    total_missing_days: int = 0
    last_check_time: datetime | None = None
    recommended_action: str | None = None  # 建议操作

    def __post_init__(self):
        """初始化后处理"""
        if self.gaps is None:
            self.gaps = []

    def to_dict(self) -> JsonDict:
        """转换为字典格式"""
        gap_rows: JsonRows = []
        for gap in self.gaps or []:
            if isinstance(gap, DataGapInfo):
                gap_rows.append(gap.to_dict())
            else:
                gap_rows.append(_json_dict(gap))
        return {
            "status_level": self.status_level.value,
            "message": self.message,
            "gaps": gap_rows,
            "total_symbols": self.total_symbols,
            "symbols_with_gaps": self.symbols_with_gaps,
            "total_missing_days": self.total_missing_days,
            "last_check_time": self.last_check_time.isoformat() if self.last_check_time else None,
            "recommended_action": self.recommended_action,
        }


@dataclass
class GapBucketStats:
    """缺口统计信息"""
    bucket_1_day: int = 0  # 1天缺失数量
    bucket_2_5_days: int = 0  # 2-5天缺失数量
    bucket_6_20_days: int = 0  # 6-20天缺失数量
    bucket_over_20_days: int = 0  # >20天缺失数量
    @property
    def total_gaps(self) -> int:
        """总缺失数量"""
        return (
            self.bucket_1_day
            + self.bucket_2_5_days
            + self.bucket_6_20_days
            + self.bucket_over_20_days
        )

    def to_dict(self) -> JsonDict:
        """转换为字典格式"""
        return {
            "1_day": self.bucket_1_day,
            "2_5_days": self.bucket_2_5_days,
            "6_20_days": self.bucket_6_20_days,
            ">20_days": self.bucket_over_20_days,
            "total": self.total_gaps,
        }


@dataclass
class GapAnalysisResult:
    """缺口分析结果"""
    gaps: JsonRows  # 缺口列表
    status_info: DataStatusInfo  # 状态信息
    analysis_time: datetime
    trace_id: str
    bucket_stats: GapBucketStats | None = None  # 统计信息

    def to_dict(self) -> JsonDict:
        """转换为字典格式"""
        result: JsonDict = {
            "gaps": self.gaps,
            "status_info": self.status_info.to_dict(),
            "analysis_time": self.analysis_time.isoformat(),
            "trace_id": self.trace_id,
        }
        if self.bucket_stats:
            result["bucket_stats"] = self.bucket_stats.to_dict()
        return result


# 获取logger实例
logger = get_logger(__name__)

_UNIFIED_DATA_STATUS_SERVICE_LOCK = RLock()
_configured_unified_data_status_service_provider: "Callable[[], UnifiedDataStatusService] | None" = None


class UnifiedDataStatusService:
    """统一数据状态服务"""

    """
    整合DataGapPlanner和DataStatusChecker的功能, 提供统一的数据状态检查接口.
    设计原则:
    1. 统一接口: 提供简洁的数据状态查询接口
    2. 缓存优化: 使用缓存以提高查询效率
    3. 灵活配置: 支持不同数据类型的窗口配置
    4. 审计跟踪: 记录状态查询操作
    5. UI兼容: 确保返回的gaps数据为字典格式, 供UI层调用
    """

    @staticmethod
    def convert_gaps_to_ui_format(gaps: object) -> JsonRows:
        """
        将GapInfo对象列表转换为UI层可识别的字典列表
        Args:
            gaps: GapInfo对象列表或DataGapInfo对象列表
        Returns:
            List[Dict]: UI层可识别的字典列表
        """
        if not gaps:
            return []
        if not isinstance(gaps, Iterable) or isinstance(gaps, (str, bytes)):
            return []

        converted_gaps: JsonRows = []
        for gap in gaps:
            if isinstance(gap, dict):
                # 已经是字典，需要标准化字段
                gap_dict = _json_dict(gap)
                # 将gap_days转换为missing_days以兼容UI
                if "gap_days" in gap_dict and "missing_days" not in gap_dict:
                    gap_dict["missing_days"] = gap_dict.pop("gap_days")
                converted_gaps.append(gap_dict)
            elif hasattr(gap, "to_dict"):
                # DataGapInfo对象，使用to_dict方法
                converted_gaps.append(gap.to_dict())
            elif hasattr(gap, "symbol") and hasattr(gap, "start_date"):
                # GapInfo对象，动态转换
                converted_gaps.append(
                    {
                        "symbol": _str_value(getattr(gap, "symbol", "N/A"), "N/A"),
                        "start_date": _str_value(getattr(gap, "start_date", "N/A"), "N/A"),
                        "end_date": _str_value(getattr(gap, "end_date", "N/A"), "N/A"),
                        "missing_days": _int_value(
                            getattr(gap, "gap_days", getattr(gap, "missing_days", 0))
                        ),
                        "priority": _str_value(getattr(gap, "priority", "medium"), "medium"),
                        "data_type": _str_value(getattr(gap, "data_type", "unknown"), "unknown"),
                    }
                )
            else:
                # 未知类型，尝试基本属性
                fallback_gap_dict: JsonDict = {}
                for attr in [
                    "symbol", "start_date", "end_date", "missing_days", "priority", "data_type"
                ]:
                    if hasattr(gap, attr):
                        value = getattr(gap, attr)
                        if attr in ["start_date", "end_date"]:
                            fallback_gap_dict[attr] = _str_value(value)
                        elif attr == "missing_days":
                            fallback_gap_dict[attr] = _int_value(value)
                        else:
                            fallback_gap_dict[attr] = value
                    else:
                        fallback_gap_dict[attr] = (
                            "N/A" if attr in ["symbol", "start_date", "end_date", "priority", "data_type"]
                            else 0
                        )
                converted_gaps.append(fallback_gap_dict)

        return converted_gaps

    def __init__(
        self,
        gap_analysis_service: object | None = None,
        cache_manager: DataStatusCacheLike | None = None,
    ):
        self.logger = get_logger(__name__)
        # Gap 分析是应用级依赖，必须由组合根或调用方显式注入。
        # metadata-only 查询允许该依赖为 None。
        self.gap_analysis_service = gap_analysis_service
        # Read-side SSOT: unified metadata only（B2：不再支持 legacy 扫描器）。
        self.metadata_manager = MetadataManager(metadata_root="trad_data/unified/metadata")
        self.cache_manager = resolve_data_status_cache_manager(cache_manager)
        self.logger.info("统一数据状态服务初始化完成")

    def _require_gap_analysis_service(self) -> _GapAnalysisServiceLike:
        service = self.gap_analysis_service
        if service is None or not hasattr(service, "analyze_gaps"):
            raise RuntimeError(
                "UnifiedDataStatusService 缺少 GapAnalysisService；"
                "请由组合根注册或在构造时显式注入"
            )
        return cast(_GapAnalysisServiceLike, service)

    def _get_file_count_and_latest_date(
        self,
        *,
        data_type_str: str,
        trace_id: str,
    ) -> tuple[int, object | None]:
        """SSOT-only：返回 file_count 与 latest_date（用于状态页/诊断，不参与业务语义）。"""
        try:
            dt = DataType.from_string(str(data_type_str))
            meta_path = self.metadata_manager.metadata_root / f"{dt.value.lower()}.meta.json"
            if meta_path.exists():
                return self.metadata_manager.get_file_count(dt), self.metadata_manager.get_latest_data_date(dt)
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning(
                f"[{trace_id}] SSOT 读取 file_count/latest_date 失败: data_type={data_type_str}, error={e}"
            )
        return 0, None

    @staticmethod
    def _format_status_datetime(value: object) -> str | None:
        if value is None:
            return None
        if hasattr(value, "strftime"):
            return value.strftime("%Y-%m-%d")
        text = str(value).strip()
        return text or None

    @staticmethod
    def _build_unknown_data_type_status_row(raw_data_type: DataType | str) -> JsonDict:
        return {
            "data_type": str(raw_data_type),
            "available": False,
            "missing_reason": "unknown_data_type",
        }

    @staticmethod
    def _build_missing_metadata_status_row(
        *,
        data_type: DataType,
        storage_mode: str,
    ) -> JsonDict:
        return {
            "data_type": data_type.value,
            "storage_mode": storage_mode,
            "available": False,
            "missing_reason": "metadata_missing",
            "file_count": 0,
            "latest_date": None,
        }

    def _build_metadata_status_summary_row(
        self,
        *,
        data_type: DataType,
        storage_mode: str,
        file_count: int,
        latest_date: object,
    ) -> JsonDict:
        summary: JsonDict = {
            "data_type": data_type.value,
            "storage_mode": storage_mode,
            "available": file_count > 0,
            "missing_reason": None if file_count > 0 else "metadata_empty",
            "file_count": file_count,
            "latest_date": self._format_status_datetime(latest_date),
        }

        if data_type == DataType.INDEX_MINUTE_30M:
            summary.update(self._summarize_index_minute_30m_metadata(data_type))

        return summary

    def get_metadata_status_summary(
        self,
        data_types: list[DataType | str] | None = None,
    ) -> JsonRows:
        """读取 unified metadata 状态摘要；只用于状态页/诊断，不触发下载。"""
        requested = data_types or []
        rows: JsonRows = []
        trace_id = generate_trace_id()

        for raw_data_type in requested:
            try:
                dt = (
                    raw_data_type
                    if isinstance(raw_data_type, DataType)
                    else DataType.from_string(str(raw_data_type))
                )
            except (TypeError, ValueError):
                rows.append(self._build_unknown_data_type_status_row(raw_data_type))
                continue

            storage_mode = self.metadata_manager._get_storage_mode(dt)
            meta_path = self.metadata_manager.metadata_root / f"{dt.value.lower()}.meta.json"
            if not meta_path.exists():
                rows.append(
                    self._build_missing_metadata_status_row(
                        data_type=dt,
                        storage_mode=storage_mode,
                    )
                )
                continue

            file_count, latest_date = self._get_file_count_and_latest_date(
                data_type_str=dt.value,
                trace_id=trace_id,
            )
            rows.append(
                self._build_metadata_status_summary_row(
                    data_type=dt,
                    storage_mode=storage_mode,
                    file_count=file_count,
                    latest_date=latest_date,
                )
            )

        return rows

    def _summarize_index_minute_30m_metadata(self, data_type: DataType) -> JsonDict:
        """汇总 INDEX_MINUTE_30M 的分钟级 metadata 字段，保持 facts-only。"""
        try:
            index_mapping = self.metadata_manager.get_index_mapping(data_type)
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
            index_mapping = {}

        latest_trade_time: str | None = None
        bars_per_day_min_values: list[int] = []
        bars_per_day_median_values: list[float] = []
        time_grid_versions: set[str] = set()

        for meta in index_mapping.values():
            if not isinstance(meta, dict):
                continue

            trade_time = str(meta.get("latest_trade_time") or "").strip()
            if trade_time and (latest_trade_time is None or trade_time > latest_trade_time):
                latest_trade_time = trade_time

            bars_per_day_min = meta.get("bars_per_day_min")
            if bars_per_day_min is not None:
                bars_per_day_min_values.append(_int_value(bars_per_day_min))
            bars_per_day_median = meta.get("bars_per_day_median")
            if bars_per_day_median is not None:
                bars_per_day_median_values.append(_float_value(bars_per_day_median))

            time_grid_version = str(meta.get("time_grid_version") or "").strip()
            if time_grid_version:
                time_grid_versions.add(time_grid_version)

        return {
            "latest_trade_time": latest_trade_time,
            "bars_per_day_min": min(bars_per_day_min_values) if bars_per_day_min_values else None,
            "bars_per_day_median": (
                min(bars_per_day_median_values) if bars_per_day_median_values else None
            ),
            "time_grid_version": (
                sorted(time_grid_versions)[0] if len(time_grid_versions) == 1 else None
            ),
            "time_grid_versions": sorted(time_grid_versions),
        }

    def analyze_data_status_and_gaps(
        self,
        symbols: list[str],
        data_type: str = "stock",
        window_start: str | None = None,
        window_end: str | None = None,
        enable_integrity_check: bool = True,
        trace_id: str | None = None,
        use_cache: bool = True,
    ) -> GapAnalysisResult:
        """统一的数据状态检查和缺口分析"""
        """
        Args:
            symbols: 股票代码列表
            data_type: 数据类型('stock_daily', 'fund')
            window_start: 分析窗口开始日期
            window_end: 分析窗口结束日期
            enable_integrity_check: 是否启用完整性检查
            trace_id: 跟踪ID
            use_cache: 是否使用缓存

        Returns:
            GapAnalysisResult: 包含缺口和状态信息的详细分析结果
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        # 参数验证
        if not symbols or len(symbols) == 0:
            error_msg = "无效或获取的股票代码列表不能为空"
            self.logger.error(f"数据状态检查失败: {error_msg}")
            return GapAnalysisResult(
                gaps=[],
                status_info=DataStatusInfo(
                    status_level=DataStatusLevel.ERROR,
                    message=f"数据状态检查失败: {error_msg}",
                    gaps=[],
                    total_symbols=0,
                    symbols_with_gaps=0,
                    total_missing_days=0,
                    last_check_time=datetime.now(),
                ),
                analysis_time=datetime.now(),
                trace_id=trace_id,
            )

        # 验证日期范围
        if window_start and window_end:
            try:
                start_date = datetime.strptime(window_start, "%Y-%m-%d")
                end_date = datetime.strptime(window_end, "%Y-%m-%d")
                if start_date >= end_date:
                    error_msg = "开始日期必须早于结束日期"
                    self.logger.error(f"数据状态检查失败: {error_msg}")
                    return GapAnalysisResult(
                        gaps=[],
                        status_info=DataStatusInfo(
                            status_level=DataStatusLevel.ERROR,
                            message=f"数据状态检查失败: {error_msg}",
                            gaps=[],
                            total_symbols=len(symbols),
                            symbols_with_gaps=0,
                            total_missing_days=0,
                            last_check_time=datetime.now(),
                        ),
                        analysis_time=datetime.now(),
                        trace_id=trace_id,
                    )
            except ValueError as e:
                error_msg = f"日期格式无效: {str(e)}"
                self.logger.error(f"数据状态检查失败: {error_msg}")
                return GapAnalysisResult(
                    gaps=[],
                    status_info=DataStatusInfo(
                        status_level=DataStatusLevel.ERROR,
                        message=f"数据状态检查失败: {error_msg}",
                        gaps=[],
                        total_symbols=len(symbols),
                        symbols_with_gaps=0,
                        total_missing_days=0,
                        last_check_time=datetime.now(),
                    ),
                    analysis_time=datetime.now(),
                    trace_id=trace_id,
                )

        # 检查StockPoolManager状态(仅限股票数据类型)
        if data_type == "stock":
            stock_pool_status = self._check_stock_pool_status()
            if stock_pool_status["should_stop"] is True:
                error_msg = f"股票池状态异常，停止数据分析: {stock_pool_status['message']}"
                self.logger.error(error_msg)
                return GapAnalysisResult(
                    gaps=[],
                    status_info=DataStatusInfo(
                        status_level=DataStatusLevel.ERROR,
                        message=error_msg,
                        gaps=[],
                        total_symbols=len(symbols),
                        symbols_with_gaps=0,
                        total_missing_days=0,
                        last_check_time=datetime.now(),
                    ),
                    analysis_time=datetime.now(),
                    trace_id=trace_id,
                )

        # 生成缓存键
        cache_key = (
            f"{data_type}_{hash(tuple(sorted(symbols)))}_{window_start}_"
            f"{window_end}_{enable_integrity_check}"
        )

        # 检查缓存
        if use_cache and self.cache_manager:
            cached_result = self.cache_manager.get(cache_key)
            if isinstance(cached_result, DataStatusInfo):
                self.logger.debug(f"使用缓存的状态结果: {data_type}")
                return GapAnalysisResult(
                    gaps=self.convert_gaps_to_ui_format(cached_result.gaps),
                    status_info=cached_result,
                    analysis_time=cached_result.last_check_time or datetime.now(),
                    trace_id=trace_id,
                )

        analysis_time = datetime.now()
        try:
            # 1. 缺口分析 - 使用现有的GapAnalysisService
            from share.types import DataType as GapDataType

            # 转换数据类型
            gap_data_type = GapDataType.FUND_DATA if data_type == "fund_data" else GapDataType.STOCK

            gap_result = self._require_gap_analysis_service().analyze_gaps(
                symbols=symbols,
                data_type=gap_data_type,
                use_full_market=False,  # 使用指定的symbols列表
                trace_id=trace_id,
            )

            # 获取缺口数据 - GapAnalysisResult.gaps 是List[GapInfo]
            gaps = gap_result.gaps if gap_result else []

            # 转换缺口数据为字典列表
            gaps_dict_list: JsonRows = []
            for gap in gaps:
                # 手动转换，因为不确定GapInfo对象是否有to_dict方法
                gaps_dict_list.append({
                    "symbol": _str_value(getattr(gap, "symbol", "")),
                    "start_date": _str_value(getattr(gap, "start_date", "")),
                    "end_date": _str_value(getattr(gap, "end_date", "")),
                    "missing_days": _int_value(
                        getattr(gap, "gap_days", getattr(gap, "missing_days", 0))
                    ),
                    "priority": _str_value(getattr(gap, "priority", "medium"), "medium"),
                })

            # 2. 生成统计信息
            bucket_stats = self._generate_bucket_stats(gaps_dict_list)

            # 3. 基于缺口分析结果生成状态信息
            config = get_validation_config()
            status_info = self._generate_status_from_gaps(
                gaps=gaps_dict_list,
                symbols=symbols,
                data_type=data_type,
                analysis_time=analysis_time,
                enable_strict_validation=config.enable_strict_validation,
            )

            # 4. 记录审计日志 - 使用统一的stage=rebalance_signals
            # 计算before/after摘要信息
            before_summary = {
                "total_symbols": len(symbols),
                "data_type": data_type,
                "window_start": window_start,
                "window_end": window_end,
                "enable_integrity_check": enable_integrity_check,
            }

            total_missing_days = (
                sum(_int_value(gap.get("missing_days", 0)) for gap in gaps_dict_list)
                if gaps_dict_list
                else 0
            )
            after_summary: JsonDict = {
                "gaps_found": len(gaps_dict_list),
                "status_level": status_info.status_level.value,
                "symbols_with_gaps": len(set(gap.get("symbol", "") for gap in gaps_dict_list)) if gaps_dict_list else 0,
                "total_missing_days": total_missing_days,
                "recommended_action": getattr(status_info, "recommended_action", None),
            }

            # 记录审计日志
            try:
                # 使用标准的logging方式记录审计信息
                self.logger.info(
                    f"data_status_analysis_completed: {data_type}",
                    extra={
                        "stage": "rebalance_signals",
                        "data": {
                            "before": before_summary,
                            "after": after_summary,
                            "parameters": {
                                "data_type": data_type,
                                "use_cache": use_cache,
                                "enable_integrity_check": enable_integrity_check,
                            },
                            "analysis_duration_ms": int(
                                (datetime.now() - analysis_time).total_seconds() * 1000
                            ),
                        },
                        "trace_id": trace_id,
                    }
                )
            except (RuntimeError, TypeError, ValueError, AttributeError) as e:
                self.logger.warning(f"审计日志记录失败: {e}")

            # 转换gaps为UI兼容的字典格式
            gaps_dict = self.convert_gaps_to_ui_format(gaps_dict_list)

            # 同时转换status_info中的gaps
            if status_info.gaps:
                status_info.gaps = self.convert_gaps_to_ui_format(status_info.gaps)

            # 5. 缓存结果
            if use_cache and self.cache_manager:
                self.cache_manager.set(cache_key, status_info)

            return GapAnalysisResult(
                gaps=gaps_dict,
                status_info=status_info,
                analysis_time=analysis_time,
                trace_id=trace_id,
                bucket_stats=bucket_stats,
            )
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error(f"数据状态检查失败: {e}")
            # 返回错误状态
            error_status = DataStatusInfo(
                status_level=DataStatusLevel.ERROR,
                message=f"数据状态检查失败: {str(e)}",
                total_symbols=len(symbols),
                last_check_time=analysis_time,
            )
            return GapAnalysisResult(
                gaps=[], status_info=error_status, analysis_time=analysis_time, trace_id=trace_id
            )

    def get_quick_status(
        self, symbols: list[str], data_type: str = "stock", use_cache: bool = True
    ) -> DataStatusInfo:
        """快速获取数据状态(仅状态信息，不进行缺口详细分析)"""
        """
        Args:
            symbols: 股票代码列表
            data_type: 数据类型
            use_cache: 是否使用缓存

        Returns:
            DataStatusInfo: 数据状态信息
        """
        cache_key = f"{data_type}_{hash(tuple(sorted(symbols)))}"

        # 检查缓存
        if use_cache and self.cache_manager:
            cached_status = self.cache_manager.get(cache_key)
            if isinstance(cached_status, DataStatusInfo):
                self.logger.debug(f"使用缓存的状态信息: {data_type}")
                return cached_status

        try:
            # 使用缺口分析进行快速检查(较短的窗口)
            # end_date = datetime.now()
            # start_date = end_date - timedelta(days=365 * 3)  # 3年窗口
            # 使用现有的GapAnalysisService执行快速缺口分析
            from share.types import DataType as GapDataType

            # 转换数据类型
            gap_data_type = GapDataType.FUND_DATA if data_type == "fund_data" else GapDataType.STOCK

            gap_result = self._require_gap_analysis_service().analyze_gaps(
                symbols=symbols, data_type=gap_data_type, use_full_market=False
            )

            # 获取缺口数据 - GapAnalysisResult.gaps 是List[GapInfo]
            gaps = gap_result.gaps if gap_result else []

            # 转换缺口数据为字典列表
            gaps_dict_list: JsonRows = []
            for gap in gaps:
                # 手动转换，因为不确定GapInfo对象是否有to_dict方法
                gaps_dict_list.append({
                    "symbol": _str_value(getattr(gap, "symbol", "")),
                    "start_date": _str_value(getattr(gap, "start_date", "")),
                    "end_date": _str_value(getattr(gap, "end_date", "")),
                    "missing_days": _int_value(
                        getattr(gap, "gap_days", getattr(gap, "missing_days", 0))
                    ),
                    "priority": _str_value(getattr(gap, "priority", "medium"), "medium"),
                })

            # 基于缺口生成状态信息
            status_info = self._generate_status_from_gaps(
                gaps=gaps_dict_list,
                symbols=symbols,
                data_type=data_type,
                analysis_time=datetime.now(),
                enable_strict_validation=False,  # 快速检查不启用严格验证
            )

            # 转换gaps为UI兼容的字典格式
            if status_info.gaps:
                status_info.gaps = self.convert_gaps_to_ui_format(status_info.gaps)

            # 更新缓存
            if use_cache and self.cache_manager:
                self.cache_manager.set(cache_key, status_info)

            return status_info
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError, KeyError) as e:
            self.logger.error(f"快速状态检查失败: {e}")
            return DataStatusInfo(
                status_level=DataStatusLevel.ERROR,
                message=f"快速状态检查失败: {str(e)}",
                total_symbols=len(symbols),
                last_check_time=datetime.now(),
            )

    def _generate_status_from_gaps(
        self,
        gaps: JsonRows,
        symbols: list[str],
        data_type: str,
        analysis_time: datetime,
        enable_strict_validation: bool = True,
    ) -> DataStatusInfo:
        """基于缺口分析结果生成状态信息"""
        """
        Args:
            gaps: 缺口列表
            symbols: 股票代码列表
            data_type: 数据类型
            analysis_time: 分析时间
            enable_strict_validation: 是否启用严格验证，默认True

        Returns:
            DataStatusInfo: 数据状态信息
        """
        gaps_count = len(gaps)
        try:
            total_symbols = len(symbols)
        except TypeError:
            # 处理Mock对象或其他无法计算长度的对象
            total_symbols = 0

        # 计算有缺口的股票数量 - gaps现在是List[GapInfo]对象
        symbols_with_gaps = len(set(gap.get("symbol", "") for gap in gaps))

        # 获取最新日期
        latest_date = self._get_latest_date_from_data(data_type)

        # 根据缺口的数量确定状态级别和消息
        if gaps_count == 0:
            # 严格验证模式：即使没缺口也需要检查数据覆盖率
            if enable_strict_validation:
                coverage_check = self._validate_data_coverage(symbols, data_type)
                if coverage_check["is_valid"] is not True:
                    level = DataStatusLevel.PARTIAL
                    message = f"数据覆盖率不足: {coverage_check['message']}"
                    recommended_action = "补充数据覆盖率"
                else:
                    level = DataStatusLevel.COMPLETE
                    message = "数据完整且最新"
                    recommended_action = None
            else:
                # 兼容模式：保持原有逻辑
                level = DataStatusLevel.COMPLETE
                message = "数据完整且最新"
                recommended_action = None
        else:
            # 检查是否有严重缺口（优先级为critical或缺失天数超过20天）
            has_critical_gaps = any(
                gap.get("priority", "") == "critical"
                or _int_value(gap.get("missing_days", 0)) > 20
                for gap in gaps
            )
            if has_critical_gaps or gaps_count > 10:
                level = DataStatusLevel.ERROR
                message = f"发现{gaps_count}个数据缺口，涉及{symbols_with_gaps}只股票，存在严重缺口"
                recommended_action = "立即补充数据下载"
            elif gaps_count <= 5:
                level = DataStatusLevel.PARTIAL
                message = f"发现{gaps_count}个数据缺口，涉及{symbols_with_gaps}只股票"
                recommended_action = "建议补充更新"
            else:
                level = DataStatusLevel.ERROR
                message = f"发现{gaps_count}个数据缺口，涉及{symbols_with_gaps}只股票，需要处理"
                recommended_action = "立即补充数据下载"

        # 检查数据新鲜度
        if latest_date:
            try:
                latest_date_obj = datetime.strptime(latest_date, "%Y-%m-%d")
                days_diff = (datetime.now() - latest_date_obj).days
                if days_diff > 7:
                    level = DataStatusLevel.ERROR
                    message += f", 数据落后{days_diff}天"
                elif days_diff > 3:
                    if level == DataStatusLevel.COMPLETE:
                        level = DataStatusLevel.PARTIAL
                    message += f", 数据落后{days_diff}天"
            except (TypeError, ValueError):
                pass

        # 转换缺口数据为DataGapInfo对象 - 从GapInfo转换
        gap_infos: list[DataGapInfo] = []
        for gap in gaps:
            gap_info = DataGapInfo(
                symbol=_str_value(gap.get("symbol", "")),
                start_date=_str_value(gap.get("start_date", "")),
                end_date=_str_value(gap.get("end_date", "")),
                missing_days=_int_value(gap.get("missing_days", 0)),
                priority="high" if _int_value(gap.get("missing_days", 0)) > 30 else "medium",
            )
            gap_infos.append(gap_info)

        return DataStatusInfo(
            status_level=level,
            message=message,
            gaps=gap_infos,
            total_symbols=total_symbols,
            symbols_with_gaps=symbols_with_gaps,
            total_missing_days=sum(_int_value(gap.get("missing_days", 0)) for gap in gaps),
            last_check_time=analysis_time,
            recommended_action=recommended_action,
        )

    def _generate_bucket_stats(self, gaps: JsonRows) -> GapBucketStats:
        """生成缺口的统计信息"""
        """
        Args:
            gaps: 缺口列表（可以是GapInfo对象列表或字典列表）

        Returns:
            GapBucketStats: 统计结果
        """
        bucket_stats = GapBucketStats()
        for gap in gaps:
            # 获取缺失天数 - 兼容GapInfo对象和字典两种格式
            missing_days = _int_value(gap.get("missing_days", gap.get("gap_days", 0)))

            # 按天数分类
            if missing_days == 1:
                bucket_stats.bucket_1_day += 1
            elif 2 <= missing_days <= 5:
                bucket_stats.bucket_2_5_days += 1
            elif 6 <= missing_days <= 20:
                bucket_stats.bucket_6_20_days += 1
            elif missing_days > 20:
                bucket_stats.bucket_over_20_days += 1

        return bucket_stats

    def _validate_data_coverage(self, symbols: list[str], data_type: str) -> JsonDict:
        """验证数据覆盖率和状态有效性"""
        """
        Args:
            symbols: 股票代码列表
            data_type: 数据类型

        Returns:
            Dict 包含is_valid和message字段
        """
        try:
            # 检查文件状态数据覆盖率（优先 unified metadata SSOT）
            trace_id = generate_trace_id()
            file_count, latest_date = self._get_file_count_and_latest_date(
                data_type_str=data_type,
                trace_id=trace_id,
            )
            if file_count <= 0:
                return {"is_valid": False, "message": f"{data_type} 没有数据文件"}
            expected_count = len(symbols)
            coverage_ratio = file_count / expected_count if expected_count > 0 else 0

            # 覆盖率阈值检查
            config = get_validation_config()
            if coverage_ratio < config.coverage_threshold:
                return {
                    "is_valid": False,
                    "message": (
                        f"文件覆盖率{coverage_ratio:.1%}低于{config.coverage_threshold:.0%}阈值"
                        f"({file_count}/{expected_count})"
                    ),
                }

            # 检查数据新鲜度
            if latest_date:
                days_old: int | None
                if isinstance(latest_date, datetime):
                    days_old = (datetime.now().date() - latest_date.date()).days
                elif isinstance(latest_date, date):
                    days_old = (datetime.now().date() - latest_date).days
                else:
                    days_old = None
                # 检查数据新鲜度阈值
                if days_old is not None and days_old > config.data_freshness_threshold_days:
                    return {
                        "is_valid": False,
                        "message": f"数据落后{days_old}天（最新日期: {latest_date}）",
                    }

            return {"is_valid": True, "message": f"覆盖率{coverage_ratio:.1%}, 数据状态良好"}
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError, KeyError) as e:
            logger.error(f"数据覆盖率验证失败: {e}")
            return {"is_valid": False, "message": f"验证过程出错: {str(e)}"}

    def _quick_status_check(self, symbols: list[str], data_type: str) -> DataStatusInfo:
        """快速状态检查（不进行完整缺口分析）"""
        try:
            trace_id = generate_trace_id()
            file_count, latest_date = self._get_file_count_and_latest_date(
                data_type_str=data_type,
                trace_id=trace_id,
            )
            if file_count <= 0:
                return DataStatusInfo(
                    status_level=DataStatusLevel.ERROR,
                    message=f"{data_type} 没有找到数据文件",
                    total_symbols=len(symbols),
                    last_check_time=datetime.now(),
                )
            expected_count = len(symbols)

            # 检查文件状态数量
            if file_count < expected_count * 0.8:  # 少于80%认为有问题
                return DataStatusInfo(
                    status_level=DataStatusLevel.ERROR,
                    message=f"数据文件不完整，期望{expected_count}个，实际{file_count}个",
                    total_symbols=len(symbols),
                    symbols_with_gaps=expected_count - file_count,
                    last_check_time=datetime.now(),
                )

            # 检查数据新鲜度
            if latest_date:
                days_diff: int | None
                if isinstance(latest_date, datetime):
                    days_diff = (datetime.now() - latest_date).days
                elif isinstance(latest_date, date):
                    days_diff = (datetime.now().date() - latest_date).days
                else:
                    days_diff = None

                if days_diff is not None and days_diff > 7:
                    return DataStatusInfo(
                        status_level=DataStatusLevel.ERROR,
                        message=f"数据文件基本完整({file_count}个)，但落后{days_diff}天",
                        total_symbols=len(symbols),
                        last_check_time=datetime.now(),
                    )
                elif days_diff is not None and days_diff > 3:
                    return DataStatusInfo(
                        status_level=DataStatusLevel.PARTIAL,
                        message=f"数据文件基本完整({file_count}个)，但落后{days_diff}天",
                        total_symbols=len(symbols),
                        last_check_time=datetime.now(),
                    )

            return DataStatusInfo(
                status_level=DataStatusLevel.COMPLETE,
                message=f"数据文件基本完整，共{file_count}个文件",
                total_symbols=len(symbols),
                last_check_time=datetime.now(),
            )
        except (RuntimeError, OSError, TypeError, ValueError, AttributeError, KeyError) as e:
            return DataStatusInfo(
                status_level=DataStatusLevel.ERROR,
                message=f"检查数据文件失败: {str(e)}",
                total_symbols=len(symbols),
                last_check_time=datetime.now(),
            )

    def _get_data_file_count(self, data_type: str) -> int:
        """获取数据文件数量"""
        """
        Args:
            data_type: 数据类型

        Returns:
            文件数量
        """
        try:
            trace_id = generate_trace_id()
            file_count, _ = self._get_file_count_and_latest_date(
                data_type_str=data_type,
                trace_id=trace_id,
            )
            return int(file_count)
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning(f"获取{data_type}文件数量失败: {e}")
        return 0

    def _get_latest_date_from_data(self, data_type: str) -> str | None:
        """从管理器中获取最新日期"""
        """
        Args:
            data_type: 数据类型

        Returns:
            最新日期字符串或None
        """
        try:
            trace_id = generate_trace_id()
            _, latest_date = self._get_file_count_and_latest_date(
                data_type_str=data_type,
                trace_id=trace_id,
            )
            if latest_date:
                return latest_date.strftime("%Y-%m-%d") if hasattr(latest_date, "strftime") else str(latest_date)
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.warning(f"获取{data_type}最新日期失败: {e}")
        return None

    def _check_stock_pool_status(self) -> JsonDict:
        """检查股票池状态"""
        """
        Returns:
            包含should_stop和message字段的字典
        """
        try:
            from trad_data.stock_pool_factory import resolve_stock_pool_manager_factory

            factory = resolve_stock_pool_manager_factory()
            get_existing_stock_pool_manager = getattr(factory, "get_existing_stock_pool_manager", None)
            if not callable(get_existing_stock_pool_manager):
                return {"should_stop": False, "message": "无法获取股票池管理器，跳过检查"}
            stock_pool_manager = get_existing_stock_pool_manager()
            if stock_pool_manager is None:
                return {"should_stop": False, "message": "无法获取股票池管理器，跳过检查"}

            # 检查股票池是否为空
            try:
                get_stock_count = getattr(stock_pool_manager, 'get_stock_count', None)
                if callable(get_stock_count):
                    stock_count = get_stock_count()
                else:
                    stock_pool = getattr(stock_pool_manager, "stock_pool", None)
                    stock_count = len(stock_pool) if stock_pool is not None else 0
            except (AttributeError, TypeError, ValueError):
                stock_count = 0

            if stock_count == 0:
                return {"should_stop": True, "message": "股票池为空"}

            # 检查股票池是否过期
            try:
                get_last_update_time = getattr(stock_pool_manager, 'get_last_update_time', None)
                if callable(get_last_update_time):
                    last_update_time = get_last_update_time()
                else:
                    last_update_time = None

                if last_update_time:
                    days_since_update = (datetime.now() - last_update_time).days
                    if days_since_update > 30:  # 超过30天未更新
                        return {
                            "should_stop": True,
                            "message": f"股票池已过期{days_since_update}天"
                        }
            except TypeError:
                # 如果检查失败，跳过检查
                pass

            return {"should_stop": False, "message": "股票池状态正常"}
        except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error(f"检查股票池状态失败: {e}")
            return {"should_stop": True, "message": f"检查股票池状态失败: {str(e)}"}

    def clear_cache(self, data_type: str | None = None) -> bool:
        """清除缓存"""
        """
        Args:
            data_type: 数据类型，如果为None则清除所有缓存

        Returns:
            是否成功清除缓存
        """
        if not self.cache_manager:
            return False

        try:
            if data_type:
                # 清除指定数据类型的缓存
                keys_to_remove = []
                for key in self.cache_manager.get_keys():
                    if key.startswith(f"{data_type}_"):
                        keys_to_remove.append(key)

                for key in keys_to_remove:
                    self.cache_manager.delete(key)

                self.logger.info(f"已清除{data_type}相关缓存，共{len(keys_to_remove)}个键")
            else:
                # 清除所有缓存
                self.cache_manager.clear()
                self.logger.info("已清除所有数据状态缓存")

            return True
        except (RuntimeError, TypeError, ValueError, AttributeError) as e:
            self.logger.error(f"清除缓存失败: {e}")
            return False

    def get_cache_stats(self) -> JsonDict:
        """获取缓存统计信息"""
        """
        Returns:
            缓存统计信息字典
        """
        if not self.cache_manager:
            return {"error": "缓存管理器未初始化"}

        try:
            all_keys = self.cache_manager.get_keys()
            keys_by_type: dict[str, int] = {}
            cache_stats = _json_dict(self.cache_manager.get_stats())
            cache_stats.update({
                "total_keys": len(all_keys),
                "keys_by_type": keys_by_type,
            })

            # 按数据类型统计
            for key in all_keys:
                if "_" in key:
                    data_type = key.split("_")[0]
                    keys_by_type[data_type] = keys_by_type.get(data_type, 0) + 1

            return cache_stats
        except (AttributeError, TypeError, ValueError) as e:
            self.logger.error(f"获取缓存统计信息失败: {e}")
            return {"error": str(e)}


def configure_unified_data_status_service(
    provider: Callable[[], UnifiedDataStatusService],
) -> None:
    """由组合根注入唯一的 UnifiedDataStatusService provider。"""
    global _configured_unified_data_status_service_provider

    with _UNIFIED_DATA_STATUS_SERVICE_LOCK:
        _configured_unified_data_status_service_provider = provider


def clear_configured_unified_data_status_service_for_tests() -> None:
    """仅供测试隔离组合根注入的 status facade。"""
    global _configured_unified_data_status_service_provider

    with _UNIFIED_DATA_STATUS_SERVICE_LOCK:
        _configured_unified_data_status_service_provider = None


def get_unified_data_status_service() -> UnifiedDataStatusService:
    """返回组合根配置的状态 singleton，不在模块内构造。"""
    with _UNIFIED_DATA_STATUS_SERVICE_LOCK:
        provider = _configured_unified_data_status_service_provider
    if provider is not None:
        return provider()
    raise RuntimeError(
        "UnifiedDataStatusService 尚未由组合根配置；请先调用 "
        "bootstrap_app_services.register_di_lifecycle_services()"
    )
