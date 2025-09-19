#!/usr/bin/env python3
"""
统一数据状态服务

整合DataGapPlanner和DataStatusChecker的功能，提供统一的数据状态检测和缺口分析接口。
消除功能重叠，简化架构设计。

设计原则：
1. 单一职责：专注于数据状态检测和缺口分析
2. 统一接口：提供一致的API供UI和业务逻辑使用
3. 性能优化：避免重复检测，实现缓存机制
4. 清晰分离：与断点续传功能明确分离
"""

import json
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any

from config.data_validation_config import get_validation_config
from core.audit import audit_logger, generate_trace_id
from core.data.cache_strategy_manager import cache_strategy_manager
from core.exceptions import UnknownGapDataTypeError
from core.interfaces.i_gap_analysis_service import GapDataType
from services.gap_analysis_service import get_gap_analysis_service
from trad_data.metadata.data_meta_manager import DataMetaManager
from trad_data.metadata.manager_factory import MetaManagerFactory


class DataStatusLevel(Enum):
    """数据状态级别"""

    GOOD = "good"  # 数据完整且最新
    WARNING = "warning"  # 数据略有滞后或部分缺失
    ERROR = "error"  # 数据严重缺失或过期
    UNKNOWN = "unknown"  # 无法确定状态


@dataclass
class DataGapInfo:
    """数据缺口信息"""

    symbol: str
    start_date: str
    end_date: str
    missing_days: int
    priority: str = "medium"

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "symbol": self.symbol,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "missing_days": self.missing_days,
            "priority": self.priority,
        }


@dataclass
class SkipItem:
    """跳过项信息"""

    data_type: str
    reason: str
    timestamp: datetime
    trace_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "data_type": self.data_type,
            "reason": self.reason,
            "timestamp": self.timestamp.isoformat(),
            "trace_id": self.trace_id,
        }


@dataclass
class DataStatusInfo:
    """数据状态信息"""

    status_level: DataStatusLevel
    message: str
    gaps: list[DataGapInfo] | None = None
    total_symbols: int = 0
    symbols_with_gaps: int = 0
    total_missing_days: int = 0
    last_check_time: datetime | None = None
    recommended_action: str | None = None  # 推荐操作
    skipped_items: list[SkipItem] | None = None  # 跳过的项目

    def __post_init__(self):
        """初始化后处理"""
        if self.gaps is None:
            self.gaps = []
        if self.skipped_items is None:
            self.skipped_items = []

    @property
    def skipped_count(self) -> int:
        """跳过项数量"""
        return len(self.skipped_items) if self.skipped_items is not None else 0

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "status_level": self.status_level.value,
            "message": self.message,
            "gaps": [gap.to_dict() for gap in self.gaps] if self.gaps is not None else [],
            "total_symbols": self.total_symbols,
            "symbols_with_gaps": self.symbols_with_gaps,
            "total_missing_days": self.total_missing_days,
            "last_check_time": self.last_check_time.isoformat() if self.last_check_time else None,
            "recommended_action": self.recommended_action,
            "skipped_items": [item.to_dict() for item in self.skipped_items]
            if self.skipped_items is not None
            else [],
            "skipped_count": self.skipped_count,
        }


@dataclass
class GapBucketStats:
    """缺口分桶统计信息"""

    bucket_1_day: int = 0  # 1天缺口数量
    bucket_2_5_days: int = 0  # 2-5天缺口数量
    bucket_6_20_days: int = 0  # 6-20天缺口数量
    bucket_over_20_days: int = 0  # >20天缺口数量

    @property
    def total_gaps(self) -> int:
        """总缺口数量"""
        return (
            self.bucket_1_day
            + self.bucket_2_5_days
            + self.bucket_6_20_days
            + self.bucket_over_20_days
        )

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "1天": self.bucket_1_day,
            "2-5天": self.bucket_2_5_days,
            "6-20天": self.bucket_6_20_days,
            ">20天": self.bucket_over_20_days,
            "总计": self.total_gaps,
        }


@dataclass
class UnifiedGapAnalysisResult:
    """统一的缺口分析结果 - 避免与gap_analysis_service重复定义"""

    gaps: list[dict[str, Any]]  # UI兼容的字典格式缺口列表
    status_info: DataStatusInfo  # 状态信息
    analysis_time: datetime
    trace_id: str
    bucket_stats: GapBucketStats | None = None  # 分桶统计信息

    # 来源服务信息
    source_service: str = "gap_analysis_service"
    raw_result: Any = None  # 原始结果备份，用于调试和降级

    # 向后兼容属性，支持旧UI代码访问
    @property
    def status_level(self) -> DataStatusLevel:
        """兼容属性：返回状态级别"""
        return self.status_info.status_level

    @property
    def total_gaps(self) -> int:
        """兼容属性：返回总缺口数"""
        return len(self.gaps)

    @property
    def gap_details(self) -> list[DataGapInfo]:
        """兼容属性：返回缺口详情对象列表，支持属性访问"""
        gap_objects = []
        for gap_dict in self.gaps:
            gap_obj = DataGapInfo(
                symbol=gap_dict.get("symbol", ""),
                start_date=gap_dict.get("start_date", ""),
                end_date=gap_dict.get("end_date", ""),
                missing_days=gap_dict.get("missing_days", 0),
                priority=gap_dict.get("priority", "medium"),
            )
            gap_objects.append(gap_obj)
        return gap_objects

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        result = {
            "gaps": self.gaps,
            "status_info": self.status_info.to_dict(),
            "analysis_time": self.analysis_time.isoformat(),
            "trace_id": self.trace_id,
            "source_service": self.source_service,
        }
        if self.bucket_stats:
            result["bucket_stats"] = self.bucket_stats.to_dict()
        return result


# 获取logger实例
logger = logging.getLogger(__name__)


class UnifiedDataStatusService:
    """统一数据状态服务 - 基于GapAnalysisService的适配器

    设计原则：
    1. 适配器模式：将gap_analysis_service的结果适配为UI层需要的格式
    2. 统一接口：提供一致的数据状态查询接口，保持向后兼容
    3. 缓存优化：支持缓存以提高查询性能
    4. 灵活配置：支持不同的数据类型和时间窗口
    5. 审计追踪：记录所有状态查询操作
    6. UI兼容性：确保返回的gaps数据为字典格式，兼容UI层调用

    重构说明：
    - 移除重复的缺口计算逻辑，统一使用gap_analysis_service
    - 保持UI层接口不变，确保向后兼容
    - 增强错误处理和降级机制
    """

    # 数据类型映射表
    DATA_TYPE_MAPPING = {
        "stock_daily": "STOCK_DAILY",
        "stock": "STOCK_DAILY",
        "stock_minute": "STOCK_MINUTE",
        "fund_data": "FUND_DATA",
        "fund": "FUND_DATA",
        "index_daily": "INDEX_DAILY",
        "index": "INDEX_DAILY",
    }

    @staticmethod
    def convert_gaps_to_ui_format(gaps):
        """
        将GapInfo对象列表转换为UI层兼容的字典列表

        Args:
            gaps: GapInfo对象列表或DataGapInfo对象列表

        Returns:
            List[Dict]: UI层兼容的字典列表
        """
        if not gaps:
            return []

        converted_gaps = []
        for gap in gaps:
            if isinstance(gap, dict):
                # 已经是字典，需要标准化字段名
                gap_dict = gap.copy()
                # 将gap_days转换为missing_days以保持UI层一致性
                if "gap_days" in gap_dict and "missing_days" not in gap_dict:
                    gap_dict["missing_days"] = gap_dict.pop("gap_days")
                converted_gaps.append(gap_dict)
            elif hasattr(gap, "to_dict"):
                # DataGapInfo对象，使用to_dict方法
                converted_gaps.append(gap.to_dict())
            elif hasattr(gap, "symbol") and hasattr(gap, "start_date"):
                # GapInfo对象，手动转换
                converted_gaps.append(
                    {
                        "symbol": getattr(gap, "symbol", "N/A"),
                        "start_date": str(getattr(gap, "start_date", "N/A")),
                        "end_date": str(getattr(gap, "end_date", "N/A")),
                        "missing_days": getattr(gap, "gap_days", getattr(gap, "missing_days", 0)),
                        "priority": getattr(gap, "priority", "medium"),
                        "data_type": getattr(gap, "data_type", "unknown"),
                    }
                )
            else:
                # 未知类型，尝试提取基本属性
                gap_dict = {}
                for attr in [
                    "symbol",
                    "start_date",
                    "end_date",
                    "missing_days",
                    "priority",
                    "data_type",
                ]:
                    if hasattr(gap, attr):
                        value = getattr(gap, attr)
                        if attr in ["start_date", "end_date"]:
                            gap_dict[attr] = str(value)
                        else:
                            gap_dict[attr] = value
                    else:
                        gap_dict[attr] = (
                            "N/A"
                            if attr in ["symbol", "start_date", "end_date", "priority", "data_type"]
                            else 0
                        )
                converted_gaps.append(gap_dict)

        return converted_gaps

    @staticmethod
    def convert_gaps_to_download_format(gaps) -> list[DataGapInfo]:
        """
        将缺口数据转换为增量下载服务兼容的DataGapInfo对象列表

        Args:
            gaps: 各种格式的缺口数据

        Returns:
            List[DataGapInfo]: 增量下载服务兼容的对象列表
        """
        if not gaps:
            return []

        converted_gaps = []
        for gap in gaps:
            if isinstance(gap, DataGapInfo):
                # 已经是DataGapInfo对象
                converted_gaps.append(gap)
            elif isinstance(gap, dict):
                # 字典格式，转换为DataGapInfo对象
                converted_gaps.append(
                    DataGapInfo(
                        symbol=gap.get("symbol", "N/A"),
                        start_date=str(gap.get("start_date", "N/A")),
                        end_date=str(gap.get("end_date", "N/A")),
                        missing_days=gap.get("missing_days", gap.get("gap_days", 0)),
                        priority=gap.get("priority", "medium"),
                    )
                )
            elif hasattr(gap, "symbol") and hasattr(gap, "start_date"):
                # GapInfo对象，转换为DataGapInfo
                converted_gaps.append(
                    DataGapInfo(
                        symbol=getattr(gap, "symbol", "N/A"),
                        start_date=str(getattr(gap, "start_date", "N/A")),
                        end_date=str(getattr(gap, "end_date", "N/A")),
                        missing_days=getattr(gap, "gap_days", getattr(gap, "missing_days", 0)),
                        priority=getattr(gap, "priority", "medium"),
                    )
                )
            else:
                # 未知类型，创建默认DataGapInfo
                converted_gaps.append(
                    DataGapInfo(
                        symbol="N/A",
                        start_date="N/A",
                        end_date="N/A",
                        missing_days=0,
                        priority="medium",
                    )
                )

        return converted_gaps

    @dataclass
    class MetaManagerDependency:
        """元数据管理器依赖注入配置"""

        manager_instance: DataMetaManager | None = None
        factory_override: Callable[[str], DataMetaManager] | None = None
        enable_caching: bool = True

    @dataclass
    class DataValidationContext:
        """数据验证上下文"""

        data_type: str
        symbols: list[str] | None = None
        date_range: tuple[datetime, datetime] | None = None
        validation_config: dict[str, Any] | None = None

    def __init__(
        self,
        gap_analysis_service=None,
        cache_manager=None,
        config_manager=None,
        meta_manager_dependency: MetaManagerDependency | None = None,
    ):
        """初始化统一数据状态服务

        Args:
            gap_analysis_service: 缺口分析服务实例，可选
            cache_manager: 缓存管理器，可选
            config_manager: 配置管理器，可选
            meta_manager_dependency: 元数据管理器依赖注入配置，可选
        """
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")

        # 初始化状态缓存
        self._status_cache = {}

        # 使用传入的GapAnalysisService或获取全局实例
        self.gap_analysis_service = gap_analysis_service or get_gap_analysis_service()

        # 使用统一缓存策略管理器
        self.cache_manager = cache_manager or cache_strategy_manager.get_cache_manager(
            "data_status"
        )

        # 依赖注入配置
        self._meta_manager_dependency = meta_manager_dependency
        self._use_injected_manager = meta_manager_dependency is not None

        # 灰度开关：通过环境变量控制是否启用新的依赖注入机制
        self._enable_di = os.getenv("ENABLE_DI_REFACTOR", "true").lower() == "true"

        # 保持向后兼容的工厂实例
        self.meta_manager_factory = MetaManagerFactory()

        # 加载feature flags
        self._load_feature_flags()

        # 加载配置化映射表（如果存在）
        self._load_configurable_mappings()

        self.logger.info(
            f"统一数据状态服务初始化完成 - DI启用: {self._enable_di}, "
            f"使用注入管理器: {self._use_injected_manager}"
        )

    def _load_feature_flags(self):
        """加载feature flags配置"""
        try:
            config_path = Path("config/feature_flags.json")
            if config_path.exists():
                with open(config_path, encoding="utf-8") as f:
                    flags = json.load(f)
                    self.allow_unknown_fallback = flags.get("data_processing", {}).get(
                        "ALLOW_UNKNOWN_DATA_TYPE_FALLBACK", False
                    )
                    self.strict_mapping = flags.get("gap_analysis", {}).get(
                        "STRICT_DATA_TYPE_MAPPING", True
                    )
                    self.enable_skip_strategy = flags.get("gap_analysis", {}).get(
                        "ENABLE_SKIP_STRATEGY", True
                    )
                    self.enable_audit_logging = flags.get("gap_analysis", {}).get(
                        "ENABLE_AUDIT_LOGGING", True
                    )
            else:
                # 默认值
                self.allow_unknown_fallback = False
                self.strict_mapping = True
                self.enable_skip_strategy = True
                self.enable_audit_logging = True

            self.logger.info(
                f"Feature flags loaded: strict_mapping={self.strict_mapping}, "
                f"allow_fallback={self.allow_unknown_fallback}"
            )
        except Exception as e:
            self.logger.warning(f"加载feature flags失败，使用默认值: {e}")
            self.allow_unknown_fallback = False
            self.strict_mapping = True
            self.enable_skip_strategy = True
            self.enable_audit_logging = True

    def _load_configurable_mappings(self):
        """加载配置化映射表"""
        try:
            config_path = Path("config/data_type_mappings.json")
            if config_path.exists():
                with open(config_path, encoding="utf-8") as f:
                    custom_mappings = json.load(f)
                    # 合并自定义映射到默认映射
                    self.DATA_TYPE_MAPPING.update(custom_mappings.get("gap_data_type_mapping", {}))
                    self.logger.info(
                        f"加载自定义映射表: "
                        f"{len(custom_mappings.get('gap_data_type_mapping', {}))} 项"
                    )
        except Exception as e:
            self.logger.warning(f"加载配置化映射表失败，使用默认映射: {e}")

    def _map_data_type_to_gap_type(
        self, data_type: str, caller: str = "", storage_key: str = "", trace_id: str | None = None
    ) -> str:
        """将数据类型映射为GapDataType枚举值

        Args:
            data_type: 输入的数据类型字符串
            caller: 调用方标识
            storage_key: 存储键
            trace_id: 追踪ID

        Returns:
            str: 映射后的GapDataType枚举值名称

        Raises:
            UnknownGapDataTypeError: 当数据类型未知且严格模式时
        """
        # 标准化输入
        normalized_type = data_type.lower().strip()

        # 查找映射
        if normalized_type in self.DATA_TYPE_MAPPING:
            mapped_type = self.DATA_TYPE_MAPPING[normalized_type]
            if self.enable_audit_logging:
                audit_logger.log(
                    stage="data_type_mapping",
                    event="数据类型映射成功",
                    data={
                        "before": data_type,
                        "after": mapped_type,
                        "caller": caller,
                        "storage_key": storage_key,
                    },
                    trace_id=trace_id,
                )
            return mapped_type

        # 未知类型处理
        available_types = list(self.DATA_TYPE_MAPPING.keys())

        if self.enable_audit_logging:
            audit_logger.log(
                stage="data_type_mapping",
                event="未知数据类型",
                data={
                    "unknown_type": data_type,
                    "available_types": available_types,
                    "caller": caller,
                    "storage_key": storage_key,
                    "strict_mode": self.strict_mapping,
                    "allow_fallback": self.allow_unknown_fallback,
                },
                trace_id=trace_id,
            )

        if self.strict_mapping and not self.allow_unknown_fallback:
            # 严格模式：抛出异常
            raise UnknownGapDataTypeError(data_type=data_type, available_types=available_types)
        elif self.allow_unknown_fallback:
            # 兼容模式：记录并跳过
            self.logger.warning(f"未知数据类型 '{data_type}' 将被跳过（兼容模式）")
            return "SKIP"  # 特殊标记，表示跳过
        else:
            # 不应该到达这里，但提供默认行为
            self.logger.error(
                f"数据类型映射配置错误: strict={self.strict_mapping}, "
                f"fallback={self.allow_unknown_fallback}"
            )
            return "SKIP"

    def _create_skip_item(
        self, data_type: str, reason: str, trace_id: str | None = None
    ) -> SkipItem:
        """创建跳过项"""
        return SkipItem(
            data_type=data_type,
            reason=reason,
            timestamp=datetime.now(),
            trace_id=trace_id,
        )

    def analyze_data_status_and_gaps(
        self,
        symbols: list[str],
        data_type: str = "stock_daily",
        window_start: str | None = None,
        window_end: str | None = None,
        enable_integrity_check: bool = True,
        trace_id: str | None = None,
        use_cache: bool = True,
        caller: str = "",
        storage_key: str = "",
    ) -> UnifiedGapAnalysisResult:
        """统一的数据状态分析和缺口检测

        Args:
            symbols: 股票代码列表
            data_type: 数据类型 ('stock_daily', 'fund')
            window_start: 分析窗口开始日期
            window_end: 分析窗口结束日期
            enable_integrity_check: 是否启用完整性检查
            trace_id: 追踪ID
            use_cache: 是否使用缓存

        Returns:
            UnifiedGapAnalysisResult: 包含缺口和状态信息的完整分析结果
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        # 参数验证
        if not symbols or len(symbols) == 0:
            error_msg = "无效的符号列表：符号列表不能为空"
            self.logger.error(f"数据状态分析失败: {error_msg}")
            return UnifiedGapAnalysisResult(
                gaps=[],
                status_info=DataStatusInfo(
                    status_level=DataStatusLevel.ERROR,
                    message=f"数据状态分析失败: {error_msg}",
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
                    self.logger.error(f"数据状态分析失败: {error_msg}")
                    return UnifiedGapAnalysisResult(
                        gaps=[],
                        status_info=DataStatusInfo(
                            status_level=DataStatusLevel.ERROR,
                            message=f"数据状态分析失败: {error_msg}",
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
                self.logger.error(f"数据状态分析失败: {error_msg}")
                return UnifiedGapAnalysisResult(
                    gaps=[],
                    status_info=DataStatusInfo(
                        status_level=DataStatusLevel.ERROR,
                        message=f"数据状态分析失败: {error_msg}",
                        gaps=[],
                        total_symbols=len(symbols),
                        symbols_with_gaps=0,
                        total_missing_days=0,
                        last_check_time=datetime.now(),
                    ),
                    analysis_time=datetime.now(),
                    trace_id=trace_id,
                )

        # 检查StockPoolManager状态（仅对股票数据类型）
        if data_type == "stock":
            stock_pool_status = self._check_stock_pool_status()
            if stock_pool_status["should_stop"]:
                error_msg = f"股票池状态异常，停止数据分析: {stock_pool_status['message']}"
                self.logger.error(error_msg)
                return UnifiedGapAnalysisResult(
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
            f"{data_type}_{hash(tuple(sorted(symbols)))}_"
            f"{window_start}_{window_end}_{enable_integrity_check}"
        )

        # 检查缓存
        if use_cache and self.cache_manager is not None:
            cached_result = self.cache_manager.get(cache_key)
            if cached_result is not None:
                self.logger.debug(f"使用缓存的分析结果: {data_type}")
                # 返回缓存的状态信息，但创建新的UnifiedGapAnalysisResult
                # 将DataGapInfo对象转换为字典格式
                gaps_dict = []
                for gap_info in cached_result.gaps:
                    if hasattr(gap_info, "symbol"):
                        # DataGapInfo对象
                        gaps_dict.append(
                            {
                                "symbol": gap_info.symbol,
                                "start_date": gap_info.start_date,
                                "end_date": gap_info.end_date,
                                "missing_days": gap_info.missing_days,
                                "priority": gap_info.priority,
                            }
                        )
                    else:
                        # 已经是字典格式
                        gaps_dict.append(gap_info)

                return UnifiedGapAnalysisResult(
                    gaps=gaps_dict,
                    status_info=cached_result,
                    analysis_time=cached_result.last_check_time,
                    trace_id=trace_id,
                )

        analysis_time = datetime.now()

        try:
            # 1. 执行缺口分析 - 使用新的GapAnalysisService
            from core.interfaces.i_gap_analysis_service import GapDataType

            # 转换数据类型
            gap_data_type = (
                GapDataType.FUND_DATA if data_type == "fund_data" else GapDataType.STOCK_DAILY
            )

            gap_result = self.gap_analysis_service.analyze_gaps(
                symbols=symbols,
                data_type=gap_data_type,
                use_full_market=False,  # 使用指定的symbols列表
                trace_id=trace_id,
            )

            # 提取缺口数据 - UnifiedGapAnalysisResult.gaps是List[GapInfo]
            gaps = gap_result.gaps if gap_result else []
            # 转换为字典列表以匹配函数签名
            gaps_dict_list = []
            for gap in gaps:
                if isinstance(gap, dict):
                    gaps_dict_list.append(gap)
                else:
                    # 手动转换
                    gaps_dict_list.append(
                        {
                            "symbol": getattr(gap, "symbol", ""),
                            "start_date": str(getattr(gap, "start_date", "")),
                            "end_date": str(getattr(gap, "end_date", "")),
                            "missing_days": getattr(
                                gap, "gap_days", getattr(gap, "missing_days", 0)
                            ),
                            "priority": getattr(gap, "priority", "medium"),
                        }
                    )

            # 2. 生成分桶统计信息
            bucket_stats = self._generate_bucket_stats(gaps)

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
            # 计算before/after汇总信息
            before_summary = {
                "total_symbols": len(symbols),
                "data_type": data_type,
                "window_start": window_start,
                "window_end": window_end,
                "enable_integrity_check": enable_integrity_check,
            }

            after_summary = {
                "gaps_found": len(gaps),
                "status_level": status_info.status_level.value,
                "symbols_with_gaps": len(set(gap.symbol for gap in gaps)) if gaps else 0,
                "total_missing_days": sum(gap.gap_days for gap in gaps) if gaps else 0,
                "recommended_action": getattr(status_info, "recommended_action", None),
            }

            audit_logger.log(
                stage="rebalance_signals",
                event="data_status_analysis_completed",
                data={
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
                trace_id=trace_id,
            )

            # 转换gaps为UI兼容的字典格式
            gaps_dict = self.convert_gaps_to_ui_format(gaps)

            # 同时转换status_info中的gaps
            if status_info.gaps:
                status_info.gaps = self.convert_gaps_to_ui_format(status_info.gaps)

            # 5. 缓存结果
            if use_cache and self.cache_manager is not None:
                self.cache_manager.set(cache_key, status_info)

            return UnifiedGapAnalysisResult(
                gaps=gaps_dict,
                status_info=status_info,
                analysis_time=analysis_time,
                trace_id=trace_id,
                bucket_stats=bucket_stats,
                raw_result=gap_result,
            )

        except Exception as e:
            self.logger.error(f"数据状态分析失败: {e}")

            # 返回错误状态
            error_status = DataStatusInfo(
                status_level=DataStatusLevel.ERROR,
                message=f"数据状态分析失败: {str(e)}",
                total_symbols=len(symbols),
                last_check_time=analysis_time,
            )

            return UnifiedGapAnalysisResult(
                gaps=[], status_info=error_status, analysis_time=analysis_time, trace_id=trace_id
            )

    def get_quick_status(
        self,
        symbols: list[str],
        data_type: str = "stock_daily",
        use_cache: bool = True,
        caller: str = "",
        storage_key: str = "",
        trace_id: str | None = None,
    ) -> DataStatusInfo:
        """快速获取数据状态（仅状态信息，不进行缺口分析）

        Args:
            symbols: 股票代码列表
            data_type: 数据类型
            use_cache: 是否使用缓存
            caller: 调用方标识
            storage_key: 存储键
            trace_id: 追踪ID

        Returns:
            DataStatusInfo: 数据状态信息，包含跳过项
        """
        cache_key = f"{data_type}_{hash(tuple(sorted(symbols)))}"

        # 检查缓存
        if use_cache and self.cache_manager is not None:
            cached_status = self.cache_manager.get(cache_key)
            if cached_status is not None:
                self.logger.debug(f"使用缓存的状态信息: {data_type}")
                return cached_status

        try:
            # 映射数据类型
            gap_data_type_str = self._map_data_type_to_gap_type(
                data_type, caller=caller, storage_key=storage_key, trace_id=trace_id
            )

            # 检查是否需要跳过
            if gap_data_type_str == "SKIP":
                skip_item = self._create_skip_item(
                    data_type=data_type,
                    reason="未知数据类型，已跳过快速状态检查",
                    trace_id=trace_id,
                )
                return DataStatusInfo(
                    status_level=DataStatusLevel.WARNING,
                    message=f"数据类型 '{data_type}' 未知，已跳过快速状态检查",
                    gaps=[],
                    skipped_items=[skip_item],
                    total_symbols=len(symbols),
                    last_check_time=datetime.now(),
                )

            # 使用新的GapAnalysisService进行快速缺口分析
            from core.interfaces.i_gap_analysis_service import GapDataType

            # 转换数据类型
            gap_data_type = (
                GapDataType[gap_data_type_str]
                if gap_data_type_str in ["STOCK_DAILY", "STOCK_MINUTE", "FUND_DATA", "INDEX_DAILY"]
                else GapDataType.STOCK_DAILY
            )

            gap_result = self.gap_analysis_service.analyze_gaps(
                symbols=symbols, data_type=gap_data_type, use_full_market=False
            )

            # 提取缺口数据 - UnifiedGapAnalysisResult.gaps是List[GapInfo]
            gaps = gap_result.gaps if gap_result else []
            # 转换为字典列表以匹配函数签名
            gaps_dict_list = []
            for gap in gaps:
                if isinstance(gap, dict):
                    gaps_dict_list.append(gap)
                else:
                    # 手动转换
                    gaps_dict_list.append(
                        {
                            "symbol": getattr(gap, "symbol", ""),
                            "start_date": str(getattr(gap, "start_date", "")),
                            "end_date": str(getattr(gap, "end_date", "")),
                            "missing_days": getattr(
                                gap, "gap_days", getattr(gap, "missing_days", 0)
                            ),
                            "priority": getattr(gap, "priority", "medium"),
                        }
                    )

            # 基于缺口生成状态信息
            status_info = self._generate_status_from_gaps(
                gaps=gaps_dict_list,
                symbols=symbols,
                data_type=data_type,
                analysis_time=datetime.now(),
                enable_strict_validation=False,  # 快速检查模式，保持兼容性
            )

            # 转换gaps为UI兼容的字典格式
            if status_info.gaps:
                status_info.gaps = self.convert_gaps_to_ui_format(status_info.gaps)

            # 确保skipped_items字段存在
            if not hasattr(status_info, "skipped_items") or status_info.skipped_items is None:
                status_info.skipped_items = []

            # 更新缓存
            if use_cache and self.cache_manager is not None:
                self.cache_manager.set(cache_key, status_info)

            return status_info

        except UnknownGapDataTypeError:
            # 重新抛出业务异常
            raise
        except Exception as e:
            self.logger.error(f"快速状态检查失败: {e}")

            # 审计记录错误
            if self.enable_audit_logging:
                self.logger.error(
                    f"快速状态检查失败: {e}",
                    extra={
                        "stage": "get_quick_status",
                        "data_type": data_type,
                        "caller": caller,
                        "storage_key": storage_key,
                        "trace_id": trace_id,
                    },
                )

            return DataStatusInfo(
                status_level=DataStatusLevel.ERROR,
                message=f"状态检查失败: {str(e)}",
                total_symbols=len(symbols),
                skipped_items=[],
                last_check_time=datetime.now(),
            )

    def _generate_status_from_gaps(
        self,
        gaps: list[dict[str, Any]],
        symbols: list[str],
        data_type: str,
        analysis_time: datetime,
        enable_strict_validation: bool = True,
    ) -> DataStatusInfo:
        """基于缺口分析结果生成状态信息

        Args:
            gaps: 缺口列表（可能是GapInfo对象或字典）
            symbols: 股票代码列表
            data_type: 数据类型
            analysis_time: 分析时间
            enable_strict_validation: 是否启用严格验证（默认True）
        """
        gaps_count = len(gaps)
        try:
            total_symbols = len(symbols)
        except TypeError:
            # 处理Mock对象或其他无法计算长度的情况
            total_symbols = 0

        # 计算有缺口的股票数量 - 兼容处理GapInfo对象和字典格式
        symbols_with_gaps = len(
            set(
                getattr(gap, "symbol", "unknown")
                if not isinstance(gap, dict)
                else gap.get("symbol", "unknown")
                for gap in gaps
            )
        )

        # 尝试获取最新日期
        latest_date = self._get_latest_date_from_data(data_type)

        # 根据缺口情况确定状态级别和消息
        if gaps_count == 0:
            # 严格验证模式：即使无缺口也要检查数据覆盖率和时效性
            if enable_strict_validation:
                coverage_check = self._validate_data_coverage(symbols, data_type)
                if not coverage_check["is_valid"]:
                    level = DataStatusLevel.WARNING
                    message = f"数据覆盖率不足: {coverage_check['message']}"
                    recommended_action = "建议执行数据完整性检查"
                else:
                    level = DataStatusLevel.GOOD
                    message = "数据完整且最新"
                    recommended_action = None
            else:
                # 兼容模式：保持原有逻辑
                level = DataStatusLevel.GOOD
                message = "数据完整且最新"
                recommended_action = None
        else:
            # 检查是否有严重缺口（优先级为critical或缺失天数超过20天）
            has_critical_gaps = any(
                (
                    getattr(gap, "priority", "medium")
                    if not isinstance(gap, dict)
                    else gap.get("priority", "medium")
                )
                == "critical"
                or (
                    getattr(gap, "gap_days", 0)
                    if not isinstance(gap, dict)
                    else gap.get("gap_days", gap.get("missing_days", 0))
                )
                > 20
                for gap in gaps
            )

            if has_critical_gaps or gaps_count > 10:
                level = DataStatusLevel.ERROR
                message = f"发现{gaps_count}个数据缺口，涉及{symbols_with_gaps}只股票，存在严重缺口"
                recommended_action = "建议执行完整数据下载"
            elif gaps_count <= 5:
                level = DataStatusLevel.WARNING
                message = f"发现{gaps_count}个数据缺口，涉及{symbols_with_gaps}只股票"
                recommended_action = "建议执行增量更新"
            else:
                level = DataStatusLevel.ERROR
                message = f"发现{gaps_count}个数据缺口，涉及{symbols_with_gaps}只股票，需要重新下载"
                recommended_action = "建议执行完整数据下载"

        # 检查数据时效性
        if latest_date:
            try:
                latest_date_obj = datetime.strptime(latest_date, "%Y-%m-%d")
                days_diff = (datetime.now() - latest_date_obj).days

                if days_diff > 7:
                    level = DataStatusLevel.ERROR
                    message += f"，数据滞后{days_diff}天"
                elif days_diff > 3:
                    if level == DataStatusLevel.GOOD:
                        level = DataStatusLevel.WARNING
                    message += f"，数据滞后{days_diff}天"
            except Exception:
                pass

        # 转换缺口数据为DataGapInfo对象 - 兼容处理GapInfo对象和字典格式
        gap_infos = []
        for gap in gaps:
            if hasattr(gap, "symbol"):
                # GapInfo对象
                gap_info = DataGapInfo(
                    symbol=gap.symbol,
                    start_date=str(gap.start_date),
                    end_date=str(gap.end_date),
                    missing_days=getattr(gap, "gap_days", getattr(gap, "missing_days", 0)),
                    priority="high"
                    if getattr(gap, "gap_days", getattr(gap, "missing_days", 0)) > 30
                    else "medium",
                )
            else:
                # 字典格式
                gap_info = DataGapInfo(
                    symbol=gap.get("symbol", "unknown"),
                    start_date=str(gap.get("start_date", "")),
                    end_date=str(gap.get("end_date", "")),
                    missing_days=gap.get("missing_days", gap.get("gap_days", 0)),
                    priority="high"
                    if gap.get("missing_days", gap.get("gap_days", 0)) > 30
                    else "medium",
                )
            gap_infos.append(gap_info)

        # 计算总缺失天数
        total_missing_days = sum(
            gap.gap_days
            if hasattr(gap, "gap_days")
            else gap.get("gap_days", gap.get("missing_days", 0))
            for gap in gaps
        )

        return DataStatusInfo(
            status_level=level,
            message=message,
            gaps=gap_infos,
            total_symbols=total_symbols,
            symbols_with_gaps=symbols_with_gaps,
            total_missing_days=total_missing_days,
            last_check_time=analysis_time,
            recommended_action=recommended_action,
        )

    def _generate_bucket_stats(self, gaps) -> GapBucketStats:
        """生成缺口分桶统计信息

        Args:
            gaps: 缺口列表（可能是GapInfo对象列表或字典列表）

        Returns:
            GapBucketStats: 分桶统计结果
        """
        bucket_stats = GapBucketStats()

        for gap in gaps:
            # 获取缺失天数 - 兼容GapInfo对象和字典两种格式
            if hasattr(gap, "gap_days"):
                # GapInfo对象
                missing_days = gap.gap_days
            elif hasattr(gap, "missing_days"):
                # GapInfo对象的另一种属性名
                missing_days = gap.missing_days
            elif isinstance(gap, dict):
                # 字典格式
                missing_days = gap.get("gap_days", gap.get("missing_days", 0))
            else:
                # 未知格式，跳过
                continue

            # 按天数分桶
            if missing_days == 1:
                bucket_stats.bucket_1_day += 1
            elif 2 <= missing_days <= 5:
                bucket_stats.bucket_2_5_days += 1
            elif 6 <= missing_days <= 20:
                bucket_stats.bucket_6_20_days += 1
            elif missing_days > 20:
                bucket_stats.bucket_over_20_days += 1

        return bucket_stats

    def _validate_data_coverage(self, symbols: list[str], data_type: str) -> dict[str, Any]:
        """验证数据覆盖率和时效性

        Args:
            symbols: 股票代码列表
            data_type: 数据类型

        Returns:
            Dict包含is_valid和message字段
        """
        try:
            # 使用MetaManagerFactory获取对应的管理器
            from trad_data.metadata.manager_factory import MetaManagerFactory

            manager = MetaManagerFactory.get_manager(data_type)
            if not manager:
                return {"is_valid": False, "message": f"无法获取{data_type}数据管理器"}

            # 检查文件数量覆盖率
            file_count = manager.get_file_count()
            expected_count = len(symbols)
            coverage_ratio = file_count / expected_count if expected_count > 0 else 0

            # 覆盖率阈值检查
            config = get_validation_config()
            if coverage_ratio < config.coverage_threshold:
                return {
                    "is_valid": False,
                    "message": (
                        f"文件覆盖率{coverage_ratio:.1%}低于{config.coverage_threshold:.0%}阈值 "
                        f"({file_count}/{expected_count})"
                    ),
                }

            # 检查数据时效性
            latest_date = manager.get_latest_data_date()
            if latest_date:
                from datetime import datetime

                days_old = (datetime.now().date() - latest_date).days
                # 检查数据时效性
                if days_old > config.data_freshness_threshold_days:
                    return {
                        "is_valid": False,
                        "message": f"数据过期{days_old}天 (最新: {latest_date})",
                    }

            return {"is_valid": True, "message": f"覆盖率{coverage_ratio:.1%}，数据时效性良好"}

        except Exception as e:
            logger.warning(f"数据覆盖率验证失败: {e}，跳过验证")
            return {"is_valid": False, "message": f"验证过程出错: {str(e)}"}

    def _quick_status_check(self, symbols: list[str], data_type: str) -> DataStatusInfo:
        """快速状态检查（不进行完整缺口分析）"""
        try:
            # 使用MetaManagerFactory获取对应的管理器
            manager = MetaManagerFactory.get_manager(data_type)
            if not manager:
                return DataStatusInfo(
                    status_level=DataStatusLevel.ERROR,
                    message=f"无法获取{data_type}数据管理器",
                    total_symbols=len(symbols),
                    last_check_time=datetime.now(),
                )

            # 获取文件数量
            file_count = manager.get_file_count()
            expected_count = len(symbols)

            # 获取最新日期
            latest_date = manager.get_latest_data_date()

            # 检查文件数量
            if file_count == 0:
                return DataStatusInfo(
                    status_level=DataStatusLevel.ERROR,
                    message="没有找到数据文件",
                    total_symbols=len(symbols),
                    last_check_time=datetime.now(),
                )
            elif file_count < expected_count * 0.8:  # 少于80%认为有问题
                return DataStatusInfo(
                    status_level=DataStatusLevel.ERROR,
                    message=f"数据文件不足，期望{expected_count}个，实际{file_count}个",
                    total_symbols=len(symbols),
                    symbols_with_gaps=expected_count - file_count,
                    last_check_time=datetime.now(),
                )

            # 检查数据时效性
            if latest_date:
                days_diff = (datetime.now() - latest_date).days
                if days_diff > 7:
                    return DataStatusInfo(
                        status_level=DataStatusLevel.ERROR,
                        message=f"数据文件基本完整（{file_count}个），但数据滞后{days_diff}天",
                        total_symbols=len(symbols),
                        last_check_time=datetime.now(),
                    )
                elif days_diff > 3:
                    return DataStatusInfo(
                        status_level=DataStatusLevel.WARNING,
                        message=f"数据文件基本完整（{file_count}个），但数据滞后{days_diff}天",
                        total_symbols=len(symbols),
                        last_check_time=datetime.now(),
                    )

            return DataStatusInfo(
                status_level=DataStatusLevel.GOOD,
                message=f"数据文件基本完整，共{file_count}个文件",
                total_symbols=len(symbols),
                last_check_time=datetime.now(),
            )

        except Exception as e:
            return DataStatusInfo(
                status_level=DataStatusLevel.ERROR,
                message=f"检查数据文件失败: {str(e)}",
                total_symbols=len(symbols),
                last_check_time=datetime.now(),
            )

    def _get_data_file_count(self, data_type: str) -> int:
        """获取数据文件数量

        Args:
            data_type: 数据类型

        Returns:
            文件数量
        """
        try:
            # 使用MetaManagerFactory获取对应的管理器
            manager = MetaManagerFactory.get_manager(data_type)
            if manager:
                return manager.get_file_count()

        except Exception as e:
            self.logger.warning(f"获取{data_type}文件数量失败: {e}")

        return 0

    def _get_latest_date_from_data(self, data_type: str) -> str | None:
        """从数据管理器中获取最新日期

        Args:
            data_type: 数据类型

        Returns:
            最新日期字符串或None
        """
        try:
            # 使用MetaManagerFactory获取对应的管理器
            manager = MetaManagerFactory.get_manager(data_type)
            if manager:
                latest_date = manager.get_latest_data_date()
                if latest_date:
                    # 如果返回的是datetime对象，转换为字符串
                    if isinstance(latest_date, datetime):
                        return latest_date.strftime("%Y-%m-%d")
                    return str(latest_date)

        except Exception as e:
            self.logger.warning(f"获取{data_type}最新日期失败: {e}")

        return None

    def clear_cache(self):
        """清理状态缓存"""
        if self.cache_manager is not None:
            self.cache_manager.clear()
        self.logger.info("状态缓存已清理")

    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息"""
        if self.cache_manager is not None:
            stats = self.cache_manager.get_stats()
            if hasattr(stats, "__dict__"):
                return stats.__dict__
            elif isinstance(stats, dict):
                return stats
            else:
                return {}
        return {}

    def analyze_gaps_for_download(
        self,
        symbols: list[str],
        data_type: str = "stock",
        use_full_market: bool = False,
        trace_id: str | None = None,
    ) -> UnifiedGapAnalysisResult:
        """缺口分析适配器方法 - 专为下载服务设计

        这是一个适配器方法，将调用转发到GapAnalysisService.analyze_gaps，
        并将结果转换为与测试代码兼容的格式。

        Args:
            symbols: 股票代码列表
            data_type: 数据类型，默认"stock"
            use_full_market: 是否使用全市场数据，默认False
            trace_id: 追踪ID，用于审计日志贯通

        Returns:
            UnifiedGapAnalysisResult: 包含缺口和状态信息的完整分析结果

        Note:
            此方法是为了保持与现有测试代码的兼容性而设计的适配器。
            实际的缺口分析逻辑由GapAnalysisService.analyze_gaps执行。
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        try:
            # 1. 参数转换：将字符串data_type转换为GapDataType枚举
            # 使用现有的映射逻辑
            mapped_type_str = self._map_data_type_to_gap_type(
                data_type, caller="analyze_gaps_for_download", trace_id=trace_id
            )

            if mapped_type_str == "SKIP":
                # 数据类型不支持，返回空结果
                return UnifiedGapAnalysisResult(
                    gaps=[],
                    status_info=DataStatusInfo(
                        status_level=DataStatusLevel.WARNING,
                        message=f"不支持的数据类型: {data_type}",
                        gaps=[],
                        total_symbols=len(symbols),
                        symbols_with_gaps=0,
                        total_missing_days=0,
                        last_check_time=datetime.now(),
                        recommended_action="请检查数据类型参数",
                    ),
                    analysis_time=datetime.now(),
                    trace_id=trace_id,
                    source_service="unified_data_status_service_adapter",
                )

            # 转换为枚举类型
            gap_data_type = GapDataType[mapped_type_str]

            # 2. 调用GapAnalysisService.analyze_gaps
            gap_result = self.gap_analysis_service.analyze_gaps(
                symbols=symbols,
                data_type=gap_data_type,
                use_full_market=use_full_market,
                trace_id=trace_id,
            )

            # 3. 转换返回值格式以兼容测试期望
            return self._convert_gap_result_to_unified_format(gap_result, trace_id)

        except Exception as e:
            self.logger.error(f"缺口分析适配器调用失败: {e}")

            # 记录错误审计日志
            if self.enable_audit_logging:
                audit_logger.log(
                    stage="rebalance_signals",
                    event="gap_analysis_adapter_error",
                    data={
                        "error": str(e),
                        "error_type": type(e).__name__,
                        "symbols_count": len(symbols) if symbols else 0,
                        "data_type": data_type,
                        "use_full_market": use_full_market,
                    },
                    trace_id=trace_id,
                )

            # 返回错误状态的结果
            return UnifiedGapAnalysisResult(
                gaps=[],
                status_info=DataStatusInfo(
                    status_level=DataStatusLevel.ERROR,
                    message=f"缺口分析失败: {str(e)}",
                    gaps=[],
                    total_symbols=len(symbols) if symbols else 0,
                    symbols_with_gaps=0,
                    total_missing_days=0,
                    last_check_time=datetime.now(),
                    recommended_action="请检查系统日志并联系技术支持",
                ),
                analysis_time=datetime.now(),
                trace_id=trace_id,
                source_service="unified_data_status_service_adapter",
            )

    def _convert_gap_result_to_unified_format(
        self, gap_result, trace_id: str | None = None
    ) -> UnifiedGapAnalysisResult:
        """将GapAnalysisService的结果转换为UnifiedGapAnalysisResult格式

        Args:
            gap_result: GapAnalysisService.analyze_gaps的返回结果
            trace_id: 追踪ID

        Returns:
            UnifiedGapAnalysisResult: 转换后的统一格式结果
        """
        try:
            # 转换缺口数据为UI兼容的字典格式
            gaps_ui_format = self.convert_gaps_to_ui_format(gap_result.gaps)

            # 映射状态级别：GateDecision → DataStatusLevel
            status_level_mapping = {
                "PASS": DataStatusLevel.GOOD,
                "WARNING": DataStatusLevel.WARNING,
                "BLOCK": DataStatusLevel.ERROR,
            }

            status_level = status_level_mapping.get(
                gap_result.gate_decision.value
                if hasattr(gap_result.gate_decision, "value")
                else str(gap_result.gate_decision),
                DataStatusLevel.UNKNOWN,
            )

            # 构建状态信息
            status_info = DataStatusInfo(
                status_level=status_level,
                message=gap_result.gate_message or "缺口分析完成",
                gaps=self.convert_gaps_to_download_format(gap_result.gaps),
                total_symbols=gap_result.total_symbols,
                symbols_with_gaps=len([gap for gap in gap_result.gaps if gap]),
                total_missing_days=sum(
                    getattr(gap, "gap_days", getattr(gap, "missing_days", 0))
                    for gap in gap_result.gaps
                ),
                last_check_time=datetime.now(),
                recommended_action=self._generate_recommended_action(gap_result),
            )

            # 添加数据一致性信息（测试期望的字段）
            status_info.data_consistency = {
                "analysis_timestamp": gap_result.analysis_timestamp,
                "cache_hit": gap_result.cache_hit,
                "diagnosis": gap_result.diagnosis,
                "estimated_time_minutes": gap_result.estimated_time_minutes,
                "estimated_volume_mb": gap_result.estimated_volume_mb,
            }

            # 记录成功的审计日志
            if self.enable_audit_logging:
                audit_logger.log(
                    stage="rebalance_signals",
                    event="gap_analysis_adapter_success",
                    data={
                        "total_symbols": gap_result.total_symbols,
                        "total_gaps": gap_result.total_gaps,
                        "status_level": status_level.value,
                        "gate_decision": str(gap_result.gate_decision),
                        "cache_hit": gap_result.cache_hit,
                    },
                    trace_id=trace_id,
                )

            return UnifiedGapAnalysisResult(
                gaps=gaps_ui_format,
                status_info=status_info,
                analysis_time=datetime.fromisoformat(
                    gap_result.analysis_timestamp.replace("Z", "+00:00")
                )
                if isinstance(gap_result.analysis_timestamp, str)
                else datetime.now(),
                trace_id=gap_result.trace_id,
                source_service="gap_analysis_service_via_adapter",
                raw_result=gap_result,  # 保留原始结果用于调试
            )

        except Exception as e:
            self.logger.error(f"缺口结果转换失败: {e}")

            # 降级处理：返回基本格式的结果
            return UnifiedGapAnalysisResult(
                gaps=[],
                status_info=DataStatusInfo(
                    status_level=DataStatusLevel.ERROR,
                    message=f"结果转换失败: {str(e)}",
                    gaps=[],
                    total_symbols=0,
                    symbols_with_gaps=0,
                    total_missing_days=0,
                    last_check_time=datetime.now(),
                ),
                analysis_time=datetime.now(),
                trace_id=trace_id or generate_trace_id(),
                source_service="unified_data_status_service_adapter_fallback",
            )

    def _generate_recommended_action(self, gap_result) -> str:
        """根据缺口分析结果生成推荐操作

        Args:
            gap_result: GapAnalysisService的分析结果

        Returns:
            str: 推荐操作描述
        """
        if not gap_result.gaps:
            return "数据完整，无需额外操作"

        if gap_result.total_gaps <= 5:
            return "发现少量缺口，建议进行增量下载"
        elif gap_result.total_gaps <= 20:
            return "发现中等数量缺口，建议分批下载"
        else:
            return "发现大量缺口，建议检查数据源并考虑全量重新下载"

    def _check_stock_pool_status(self) -> dict[str, Any]:
        """
        检查StockPoolManager的错误状态
        :return: 包含状态信息的字典
        """
        try:
            # 使用工厂类获取正确配置的StockPoolManager实例
            from trad_data.stock_pool_factory import StockPoolManagerFactory

            factory = StockPoolManagerFactory.get_instance()
            stock_pool_manager = factory.get_stock_pool_manager()

            # 获取错误状态
            error_status = stock_pool_manager.get_error_status()

            # 判断是否应该停止分析
            should_stop = stock_pool_manager.should_stop_analysis()

            # 生成状态消息
            if should_stop:
                message = (
                    f"股票池连续{error_status['consecutive_error_days']}天获取失败，已停止数据分析"
                )
            elif error_status["consecutive_error_days"] > 0:
                message = (
                    f"股票池连续{error_status['consecutive_error_days']}天获取失败，使用备用数据"
                )
            else:
                message = "股票池状态正常"

            return {
                "should_stop": should_stop,
                "message": message,
                "error_status": error_status,
                "status_level": error_status["status_level"],
            }

        except Exception as e:
            self.logger.error(f"检查股票池状态失败: {e}")
            return {
                "should_stop": False,
                "message": f"无法检查股票池状态: {e}",
                "error_status": None,
                "status_level": "ERROR",
            }


# 创建全局实例
unified_data_status_service = UnifiedDataStatusService()
