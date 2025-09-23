#!/usr/bin/env python3
"""
统一数据状态服务

整合DataGapPlanner和DataStatusChecker的功能, 提供统一的数据状态检测和缺口分析接口.
消除功能重叠, 简化架构设计.

设计原则:
1. 单一职责: 专注于数据状态检测和缺口分析
2. 统一接口: 提供一致的API供UI和业务逻辑使用
3. 性能优化: 避免重复检测, 实现缓存机制
4. 清晰分离: 与断点续传功能明确分离
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any

from config.data_validation_config import get_validation_config
from core.audit import audit_logger, generate_trace_id
from core.services.gap_analysis_service import get_gap_analysis_service
from infra.persistence.cache_strategy_manager import cache_strategy_manager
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
class DataStatusInfo:
    """数据状态信息"""

    status_level: DataStatusLevel
    message: str
    gaps: list[DataGapInfo] = None
    total_symbols: int = 0
    symbols_with_gaps: int = 0
    total_missing_days: int = 0
    last_check_time: datetime | None = None
    recommended_action: str | None = None  # 推荐操作

    def __post_init__(self):
        """初始化后处理"""
        if self.gaps is None:
            self.gaps = []

    def to_dict(self) -> dict[str, Any]:
        """转换为字典格式"""
        return {
            "status_level": self.status_level.value,
            "message": self.message,
            "gaps": [gap.to_dict() for gap in self.gaps],
            "total_symbols": self.total_symbols,
            "symbols_with_gaps": self.symbols_with_gaps,
            "total_missing_days": self.total_missing_days,
            "last_check_time": self.last_check_time.isoformat() if self.last_check_time else None,
            "recommended_action": self.recommended_action,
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
class GapAnalysisResult:
    """缺口分析结果"""

    gaps: list[dict[str, Any]]  # 缺口列表
    status_info: DataStatusInfo  # 状态信息
    analysis_time: datetime
    trace_id: str
    bucket_stats: GapBucketStats | None = None  # 分桶统计信息

    # 向后兼容属性, 支持旧UI代码访问
    @property
    def status_level(self) -> DataStatusLevel:
        """兼容属性: 返回状态级别"""
        return self.status_info.status_level

    @property
    def total_gaps(self) -> int:
        """兼容属性: 返回总缺口数"""
        return len(self.gaps)

    @property
    def gap_details(self) -> list[DataGapInfo]:
        """兼容属性: 返回缺口详情对象列表, 支持属性访问"""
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
        }
        if self.bucket_stats:
            result["bucket_stats"] = self.bucket_stats.to_dict()
        return result


# 获取logger实例
logger = logging.getLogger(__name__)


class UnifiedDataStatusService:
    """统一数据状态服务

    整合DataGapPlanner和DataStatusChecker的功能, 提供统一的数据状态检测接口.

    设计原则:
    1. 统一接口: 提供一致的数据状态查询接口
    2. 缓存优化: 支持缓存以提高查询性能
    3. 灵活配置: 支持不同的数据类型和时间窗口
    4. 审计追踪: 记录所有状态查询操作
    5. UI兼容性: 确保返回的gaps数据为字典格式, 兼容UI层调用
    """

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
                # 已经是字典, 需要标准化字段名
                gap_dict = gap.copy()
                # 将gap_days转换为missing_days以保持UI层一致性
                if "gap_days" in gap_dict and "missing_days" not in gap_dict:
                    gap_dict["missing_days"] = gap_dict.pop("gap_days")
                converted_gaps.append(gap_dict)
            elif hasattr(gap, "to_dict"):
                # DataGapInfo对象, 使用to_dict方法
                converted_gaps.append(gap.to_dict())
            elif hasattr(gap, "symbol") and hasattr(gap, "start_date"):
                # GapInfo对象, 手动转换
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
                # 未知类型, 尝试提取基本属性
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

    def __init__(self, gap_analysis_service=None):
        self.logger = logging.getLogger(__name__)

        # 使用传入的GapAnalysisService或获取全局实例
        self.gap_analysis_service = gap_analysis_service or get_gap_analysis_service()

        # 使用统一缓存策略管理器
        self.cache_manager = cache_strategy_manager.get_cache_manager("data_status")

        self.logger.info("统一数据状态服务初始化完成")

    def analyze_data_status_and_gaps(
        self,
        symbols: list[str],
        data_type: str = "stock_daily",
        window_start: str = None,
        window_end: str = None,
        enable_integrity_check: bool = True,
        trace_id: str = None,
        use_cache: bool = True,
    ) -> GapAnalysisResult:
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
            GapAnalysisResult: 包含缺口和状态信息的完整分析结果
        """
        if trace_id is None:
            trace_id = generate_trace_id()

        # 参数验证
        if not symbols or len(symbols) == 0:
            error_msg = "无效的符号列表: 符号列表不能为空"
            self.logger.error(f"数据状态分析失败: {error_msg}")
            return GapAnalysisResult(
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
                    return GapAnalysisResult(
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
                return GapAnalysisResult(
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
                error_msg = f"股票池状态异常, 停止数据分析: {stock_pool_status['message']}"
                self.logger.error(error_msg)
                return GapAnalysisResult(
                    gaps=[],
                    status_info=DataStatusInfo(
                        status_level=DataStatusLevel.CRITICAL,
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
        if use_cache:
            cached_result = self.cache_manager.get(cache_key)
            if cached_result is not None:
                self.logger.debug(f"使用缓存的分析结果: {data_type}")
                # 返回缓存的状态信息, 但创建新的GapAnalysisResult
                # 将DataGapInfo对象转换为字典格式
                gaps_dict = []
                for gap_info in cached_result.gaps:
                    gaps_dict.append(
                        {
                            "symbol": gap_info.symbol,
                            "start_date": gap_info.start_date,
                            "end_date": gap_info.end_date,
                            "missing_days": gap_info.missing_days,
                            "priority": gap_info.priority,
                        }
                    )

                return GapAnalysisResult(
                    gaps=gaps_dict,
                    status_info=cached_result,
                    analysis_time=cached_result.last_check_time,
                    trace_id=trace_id,
                )

        analysis_time = datetime.now()

        try:
            # 1. 执行缺口分析 - 使用新的GapAnalysisService
            from trad_data.data_type_definitions import DataType as GapDataType

            # 转换数据类型
            gap_data_type = GapDataType.FUND_DATA if data_type == "fund_data" else GapDataType.STOCK

            gap_result = self.gap_analysis_service.analyze_gaps(
                symbols=symbols,
                data_type=gap_data_type,
                use_full_market=False,  # 使用指定的symbols列表
                trace_id=trace_id,
            )

            # 提取缺口数据 - GapAnalysisResult.gaps是List[GapInfo]
            gaps = gap_result.gaps if gap_result else []

            # 2. 生成分桶统计信息
            bucket_stats = self._generate_bucket_stats(gaps)

            # 3. 基于缺口分析结果生成状态信息
            config = get_validation_config()
            status_info = self._generate_status_from_gaps(
                gaps=gaps,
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
            if use_cache:
                self.cache_manager.set(cache_key, status_info)

            return GapAnalysisResult(
                gaps=gaps_dict,
                status_info=status_info,
                analysis_time=analysis_time,
                trace_id=trace_id,
                bucket_stats=bucket_stats,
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

            return GapAnalysisResult(
                gaps=[], status_info=error_status, analysis_time=analysis_time, trace_id=trace_id
            )

    def get_quick_status(
        self, symbols: list[str], data_type: str = "stock_daily", use_cache: bool = True
    ) -> DataStatusInfo:
        """快速获取数据状态（仅状态信息, 不进行缺口分析）

        Args:
            symbols: 股票代码列表
            data_type: 数据类型
            use_cache: 是否使用缓存

        Returns:
            DataStatusInfo: 数据状态信息
        """
        cache_key = f"{data_type}_{hash(tuple(sorted(symbols)))}"

        # 检查缓存
        if use_cache:
            cached_status = self.cache_manager.get(cache_key)
            if cached_status is not None:
                self.logger.debug(f"使用缓存的状态信息: {data_type}")
                return cached_status

        try:
            # 使用缺口分析器进行快速检查（较短时间窗口）
            # end_date = datetime.now()
            # start_date = end_date - timedelta(days=365 * 3)  # 3年窗口

            # 使用新的GapAnalysisService进行快速缺口分析
            from trad_data.data_type_definitions import DataType as GapDataType

            # 转换数据类型
            gap_data_type = GapDataType.FUND_DATA if data_type == "fund_data" else GapDataType.STOCK

            gap_result = self.gap_analysis_service.analyze_gaps(
                symbols=symbols, data_type=gap_data_type, use_full_market=False
            )

            # 提取缺口数据 - GapAnalysisResult.gaps是List[GapInfo]
            gaps = gap_result.gaps if gap_result else []

            # 基于缺口生成状态信息
            status_info = self._generate_status_from_gaps(
                gaps=gaps,
                symbols=symbols,
                data_type=data_type,
                analysis_time=datetime.now(),
                enable_strict_validation=False,  # 快速检查模式, 保持兼容性
            )

            # 转换gaps为UI兼容的字典格式
            if status_info.gaps:
                status_info.gaps = self.convert_gaps_to_ui_format(status_info.gaps)

            # 更新缓存
            if use_cache:
                self.cache_manager.set(cache_key, status_info)

            return status_info

        except Exception as e:
            self.logger.error(f"快速状态检查失败: {e}")
            return DataStatusInfo(
                status_level=DataStatusLevel.ERROR,
                message=f"状态检查失败: {str(e)}",
                total_symbols=len(symbols),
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
            gaps: 缺口列表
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

        # 计算有缺口的股票数量 - gaps现在是List[GapInfo]对象
        symbols_with_gaps = len(set(gap.symbol for gap in gaps))

        # 尝试获取最新日期
        latest_date = self._get_latest_date_from_data(data_type)

        # 根据缺口情况确定状态级别和消息
        if gaps_count == 0:
            # 严格验证模式: 即使无缺口也要检查数据覆盖率和时效性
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
                # 兼容模式: 保持原有逻辑
                level = DataStatusLevel.GOOD
                message = "数据完整且最新"
                recommended_action = None
        else:
            # 检查是否有严重缺口（优先级为critical或缺失天数超过20天）
            has_critical_gaps = any(gap.priority == "critical" or gap.gap_days > 20 for gap in gaps)

            if has_critical_gaps or gaps_count > 10:
                level = DataStatusLevel.ERROR
                message = f"发现{gaps_count}个数据缺口, 涉及{symbols_with_gaps}只股票, 存在严重缺口"
                recommended_action = "建议执行完整数据下载"
            elif gaps_count <= 5:
                level = DataStatusLevel.WARNING
                message = f"发现{gaps_count}个数据缺口, 涉及{symbols_with_gaps}只股票"
                recommended_action = "建议执行增量更新"
            else:
                level = DataStatusLevel.ERROR
                message = f"发现{gaps_count}个数据缺口, 涉及{symbols_with_gaps}只股票, 需要重新下载"
                recommended_action = "建议执行完整数据下载"

        # 检查数据时效性
        if latest_date:
            try:
                latest_date_obj = datetime.strptime(latest_date, "%Y-%m-%d")
                days_diff = (datetime.now() - latest_date_obj).days

                if days_diff > 7:
                    level = DataStatusLevel.ERROR
                    message += f", 数据滞后{days_diff}天"
                elif days_diff > 3:
                    if level == DataStatusLevel.GOOD:
                        level = DataStatusLevel.WARNING
                    message += f", 数据滞后{days_diff}天"
            except Exception:
                pass

        # 转换缺口数据为DataGapInfo对象 - 从GapInfo转换
        gap_infos = []
        for gap in gaps:
            gap_info = DataGapInfo(
                symbol=gap.symbol,
                start_date=gap.start_date,
                end_date=gap.end_date,
                missing_days=gap.gap_days,
                priority="high" if gap.gap_days > 30 else "medium",
            )
            gap_infos.append(gap_info)

        return DataStatusInfo(
            status_level=level,
            message=message,
            gaps=gap_infos,
            total_symbols=total_symbols,
            symbols_with_gaps=symbols_with_gaps,
            total_missing_days=sum(gap.gap_days for gap in gaps),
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
                # 未知格式, 跳过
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

            return {"is_valid": True, "message": f"覆盖率{coverage_ratio:.1%}, 数据时效性良好"}

        except Exception as e:
            logger.error(f"数据覆盖率验证失败: {e}")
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
                    message=f"数据文件不足, 期望{expected_count}个, 实际{file_count}个",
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
                        message=f"数据文件基本完整（{file_count}个）, 但数据滞后{days_diff}天",
                        total_symbols=len(symbols),
                        last_check_time=datetime.now(),
                    )
                elif days_diff > 3:
                    return DataStatusInfo(
                        status_level=DataStatusLevel.WARNING,
                        message=f"数据文件基本完整（{file_count}个）, 但数据滞后{days_diff}天",
                        total_symbols=len(symbols),
                        last_check_time=datetime.now(),
                    )

            return DataStatusInfo(
                status_level=DataStatusLevel.GOOD,
                message=f"数据文件基本完整, 共{file_count}个文件",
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
                    # 如果返回的是datetime对象, 转换为字符串
                    if isinstance(latest_date, datetime):
                        return latest_date.strftime("%Y-%m-%d")
                    return str(latest_date)

        except Exception as e:
            self.logger.warning(f"获取{data_type}最新日期失败: {e}")

        return None

    def clear_cache(self):
        """清理状态缓存"""
        self.cache_manager.clear()
        self.logger.info("状态缓存已清理")

    def get_cache_stats(self) -> dict[str, Any]:
        """获取缓存统计信息"""
        return self.cache_manager.get_stats()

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
                    f"股票池连续{error_status['consecutive_error_days']}天获取失败, 已停止数据分析"
                )
            elif error_status["consecutive_error_days"] > 0:
                message = (
                    f"股票池连续{error_status['consecutive_error_days']}天获取失败, 使用备用数据"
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
