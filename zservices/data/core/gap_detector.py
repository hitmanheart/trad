"""缺口检测器

支持4种缺口检测策略（当前实现策略A：连续时间序列）

设计文档: docs/GAP_DETECTION_DESIGN.md
"""

from zinfra.logging import get_logger
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from share.types.business.data_types import DataType
from zservices.data.core.metadata_manager import MetadataIndex, MetadataManager

logger = get_logger(__name__)
JsonDict = dict[str, object]


# ========== 数据结构定义 ==========


class GapType(Enum):
    """缺口类型"""

    MISSING_DATA = "missing_data"  # 数据缺失
    NO_DATA_AVAILABLE = "no_data"  # 当日无数据（正常）
    SUSPENDED = "suspended"  # 停牌
    DELISTED = "delisted"  # 已退市


class GapPriority(Enum):
    """缺口优先级"""

    HIGH = "high"  # 高优先级（核心数据缺失）
    MEDIUM = "medium"  # 中优先级（增强数据缺失）
    LOW = "low"  # 低优先级（事件数据）
    INFO = "info"  # 信息级别（无数据是正常情况）


class GateDecision(Enum):
    """Gate决策"""

    PASS = "pass"  # 通过（缺口少，可直接下载）
    WARN = "warn"  # 警告（缺口较多，建议确认）
    BLOCK = "block"  # 阻塞（缺口过多，建议检查）


@dataclass
class DataGap:
    """数据缺口"""

    data_type: str  # 数据类型
    symbol: str  # 标的代码（或日期）
    start_date: str  # 缺口起始日期
    end_date: str  # 缺口结束日期
    gap_days: int  # 缺口天数
    gap_type: GapType  # 缺口类型
    priority: GapPriority  # 优先级
    estimated_volume_mb: float  # 预估数据量（MB）
    estimated_time_minutes: float  # 预估下载时间（分钟）
    reason: str  # 缺口原因
    suggestion: str  # 建议操作

    def to_dict(self) -> JsonDict:
        return {
            "data_type": self.data_type,
            "symbol": self.symbol,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "gap_days": self.gap_days,
            "gap_type": self.gap_type.value,
            "priority": self.priority.value,
            "estimated_volume_mb": self.estimated_volume_mb,
            "estimated_time_minutes": self.estimated_time_minutes,
            "reason": self.reason,
            "suggestion": self.suggestion,
        }


@dataclass
class GapAnalysisResult:
    """缺口分析结果"""

    data_type: str  # 数据类型
    total_symbols: int  # 总标的数
    total_gaps: int  # 总缺口数
    gaps: list[DataGap]  # 缺口列表
    estimated_volume_mb: float  # 预估总数据量
    estimated_time_minutes: float  # 预估总下载时间
    gate_decision: GateDecision  # Gate决策
    gate_message: str  # Gate消息


# ========== 缺口检测器 ==========


class GapDetector:
    """缺口检测器（当前实现策略A：连续时间序列）"""

    def __init__(self, metadata_manager: MetadataManager):
        """初始化缺口检测器

        Args:
            metadata_manager: 元数据管理器
        """
        self.metadata_manager = metadata_manager
        logger.info("✅ GapDetector initialized")

    def detect_gaps(
        self,
        data_type: DataType,
        symbols: list[str],
        start_date: str,
        end_date: str,
    ) -> GapAnalysisResult:
        """检测缺口（当前仅实现策略A：连续时间序列）

        Args:
            data_type: 数据类型
            symbols: 标的列表
            start_date: 检测起始日期（格式YYYYMMDD）
            end_date: 检测结束日期（格式YYYYMMDD）

        Returns:
            缺口分析结果
        """
        storage_mode = self.metadata_manager._get_storage_mode(data_type)

        if storage_mode == "symbol_based":
            return self._detect_symbol_based_gaps(data_type, symbols, start_date, end_date)
        else:
            # 其他策略暂未实现，返回空结果
            logger.warning(f"Gap detection for {storage_mode} not implemented yet")
            return GapAnalysisResult(
                data_type=data_type.value,
                total_symbols=len(symbols),
                total_gaps=0,
                gaps=[],
                estimated_volume_mb=0,
                estimated_time_minutes=0,
                gate_decision=GateDecision.PASS,
                gate_message="缺口检测暂未实现",
            )

    def _detect_symbol_based_gaps(
        self, data_type: DataType, symbols: list[str], start_date: str, end_date: str
    ) -> GapAnalysisResult:
        """检测Symbol-based数据缺口（策略A）"""
        all_gaps: list[DataGap] = []
        metadata_index: MetadataIndex = {}
        try:
            metadata_index = self.metadata_manager.get_index_mapping(data_type)
        except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError):
            metadata_index = {}

        for symbol in symbols:
            gaps = self._detect_gaps_for_symbol(
                data_type,
                symbol,
                start_date,
                end_date,
                metadata_index=metadata_index,
            )
            all_gaps.extend(gaps)

        # 计算统计信息
        total_gaps = len(all_gaps)
        total_volume_mb = sum(gap.estimated_volume_mb for gap in all_gaps)
        total_time_minutes = sum(gap.estimated_time_minutes for gap in all_gaps)

        # 做出Gate决策
        result = GapAnalysisResult(
            data_type=data_type.value,
            total_symbols=len(symbols),
            total_gaps=total_gaps,
            gaps=all_gaps,
            estimated_volume_mb=total_volume_mb,
            estimated_time_minutes=total_time_minutes,
            gate_decision=GateDecision.PASS,
            gate_message="",
        )

        gate_decision, gate_message = self._make_gate_decision(result)
        result.gate_decision = gate_decision
        result.gate_message = gate_message

        return result

    def _detect_gaps_for_symbol(
        self,
        data_type: DataType,
        symbol: str,
        start_date: str,
        end_date: str,
        *,
        metadata_index: MetadataIndex | None = None,
    ) -> list[DataGap]:
        """检测单个标的的缺口"""
        gaps: list[DataGap] = []

        # 1. 获取元数据
        metadata = (
            metadata_index.get(symbol)
            if isinstance(metadata_index, dict)
            else self.metadata_manager.get_metadata(data_type, symbol)
        )

        if not metadata:
            # 无元数据：首次下载
            gap_days = self._count_trading_days(start_date, end_date)
            gaps.append(
                DataGap(
                    data_type=data_type.value,
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    gap_days=gap_days,
                    gap_type=GapType.MISSING_DATA,
                    priority=self._determine_priority(data_type),
                    estimated_volume_mb=self._estimate_volume(data_type, gap_days),
                    estimated_time_minutes=self._estimate_time(data_type, gap_days),
                    reason="首次下载",
                    suggestion="建议下载全部数据",
                )
            )
            return gaps

        # 2. 检查是否有缺口
        meta_start_date = str(metadata.get("start_date") or "")
        meta_end_date = str(metadata.get("end_date") or "")

        if not meta_start_date or not meta_end_date:
            # 元数据不完整
            gap_days = self._count_trading_days(start_date, end_date)
            gaps.append(
                DataGap(
                    data_type=data_type.value,
                    symbol=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    gap_days=gap_days,
                    gap_type=GapType.MISSING_DATA,
                    priority=self._determine_priority(data_type),
                    estimated_volume_mb=self._estimate_volume(data_type, gap_days),
                    estimated_time_minutes=self._estimate_time(data_type, gap_days),
                    reason="元数据不完整",
                    suggestion="建议重新下载",
                )
            )
            return gaps

        # 3. 检测前缺口（start_date < meta_start_date）
        if start_date < meta_start_date:
            gap_days = self._count_trading_days(start_date, meta_start_date)
            gaps.append(
                DataGap(
                    data_type=data_type.value,
                    symbol=symbol,
                    start_date=start_date,
                    end_date=meta_start_date,
                    gap_days=gap_days,
                    gap_type=GapType.MISSING_DATA,
                    priority=self._determine_priority(data_type),
                    estimated_volume_mb=self._estimate_volume(data_type, gap_days),
                    estimated_time_minutes=self._estimate_time(data_type, gap_days),
                    reason=f"缺失早期数据（{start_date} 至 {meta_start_date}）",
                    suggestion="建议下载补全",
                )
            )

        # 4. 检测后缺口（meta_end_date < end_date）
        if meta_end_date < end_date:
            gap_days = self._count_trading_days(meta_end_date, end_date)
            gaps.append(
                DataGap(
                    data_type=data_type.value,
                    symbol=symbol,
                    start_date=meta_end_date,
                    end_date=end_date,
                    gap_days=gap_days,
                    gap_type=GapType.MISSING_DATA,
                    priority=self._determine_priority(data_type),
                    estimated_volume_mb=self._estimate_volume(data_type, gap_days),
                    estimated_time_minutes=self._estimate_time(data_type, gap_days),
                    reason=f"缺失最新数据（{meta_end_date} 至 {end_date}）",
                    suggestion="建议增量更新",
                )
            )

        return gaps

    def _count_trading_days(self, start_date: str, end_date: str) -> int:
        """计算交易日天数（简化版本，假设1年约250个交易日）

        Args:
            start_date: 开始日期（格式YYYYMMDD）
            end_date: 结束日期（格式YYYYMMDD）

        Returns:
            交易日天数
        """
        try:
            start = datetime.strptime(start_date, "%Y%m%d")
            end = datetime.strptime(end_date, "%Y%m%d")
            calendar_days = (end - start).days
            # 简化计算：约70%的日期是交易日
            trading_days = int(calendar_days * 0.7)
            return max(trading_days, 1)
        except (TypeError, ValueError) as e:
            logger.warning(f"Failed to count trading days: {e}")
            return 60  # 默认约3个月

    def _determine_priority(self, data_type: DataType) -> GapPriority:
        """确定优先级"""
        high_priority = [DataType.STOCK, DataType.INDEX_DAILY, DataType.STOCK_BASIC]
        medium_priority = [
            DataType.FUND_DATA,
            DataType.STOCK_TECHNICAL,
            DataType.STOCK_FUNDAMENTAL,
        ]

        if data_type in high_priority:
            return GapPriority.HIGH
        elif data_type in medium_priority:
            return GapPriority.MEDIUM
        else:
            return GapPriority.LOW

    def _estimate_volume(self, data_type: DataType, gap_days: int) -> float:
        """估算数据量（MB）"""
        # 基于真实数据的估算参数（简化版本）
        size_per_day_kb = {
            DataType.STOCK: 0.086,
            DataType.INDEX_DAILY: 0.119,
            DataType.STOCK_TECHNICAL: 0.271,
            DataType.STOCK_FUNDAMENTAL: 0.136,
        }

        kb = size_per_day_kb.get(data_type, 0.1) * gap_days
        return round(kb / 1024, 3)

    def _estimate_time(self, data_type: DataType, gap_days: int) -> float:
        """估算下载时间（分钟）"""
        # 考虑频率限制（480次/分钟 = 0.125秒/次）
        # 每个symbol下载1次API调用
        time_ms = 125  # 0.125秒 = 125毫秒
        return round(time_ms / 60000, 3)

    def _make_gate_decision(self, result: GapAnalysisResult) -> tuple[GateDecision, str]:
        """做出Gate决策"""
        # 简化版本的Gate决策
        if result.total_gaps == 0:
            return (GateDecision.PASS, "数据完整，无需下载")
        elif result.total_gaps < 100:
            return (
                GateDecision.PASS,
                f"缺口{result.total_gaps}个，预计{result.estimated_time_minutes:.1f}分钟，可直接下载",
            )
        elif result.total_gaps < 1000:
            return (
                GateDecision.WARN,
                f"缺口较多（{result.total_gaps}个），预计耗时{result.estimated_time_minutes:.1f}分钟",
            )
        else:
            return (
                GateDecision.BLOCK,
                f"缺口过多（{result.total_gaps}个），建议检查数据完整性后再下载",
            )
