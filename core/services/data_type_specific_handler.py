#!/usr/bin/env python3
"""
数据类型特殊处理逻辑服务

为不同数据类型（股票、资金、指数）提供特殊的业务处理逻辑:
1. 数据类型特有的验证规则
2. 不同数据类型的缺口分析策略
3. 特殊的数据状态处理
4. 业务规则差异化处理
5. 数据类型相关的配置和参数

包含增强缺口分析相关的数据结构：
- EnhancedDataStatus: 增强数据状态枚举
- EnhancedGapInfo: 增强缺口信息数据类
"""

import logging
import sys
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from enum import Enum
from typing import Any

# 确保项目根目录在 sys.path 中
sys.path.insert(0, "/app")

from core.audit import audit_logger
from core.base.unified_base_manager import UnifiedBaseManager
from core.services.gap_analysis_service import GateDecision
from trad_data.data_type_definitions import DataType

# ===== 增强缺口分析相关数据结构 =====


class EnhancedDataStatus(Enum):
    """增强数据状态枚举"""

    NO_DATA = "no_data"  # 无数据
    PARTIAL_DATA = "partial_data"  # 部分数据
    ERROR_DATA = "error_data"  # 错误数据
    STALE_DATA = "stale_data"  # 过期数据
    COMPLETE_DATA = "complete_data"  # 完整数据


@dataclass
class EnhancedGapInfo:
    """增强缺口信息"""

    # 基础信息
    symbol: str  # 资产代码
    start_time: datetime  # 开始时间
    end_time: datetime  # 结束时间
    data_status: EnhancedDataStatus  # 数据状态

    # 优先级相关
    priority_score: float = 0.0  # 优先级评分
    estimated_processing_time: float = 0.0  # 预估处理时间(秒)
    estimated_data_volume: int = 0  # 预估数据量

    # 业务相关
    data_type: str | None = None  # 数据类型
    market_impact: float = 0.0  # 市场影响度
    liquidity_factor: float = 1.0  # 流动性因子
    volatility_factor: float = 1.0  # 波动性因子

    # 技术相关
    retry_count: int = 0  # 重试次数
    last_error: str | None = None  # 最后错误信息
    metadata: dict[str, Any] = field(default_factory=dict)  # 元数据

    @property
    def duration_seconds(self) -> float:
        """获取时间跨度（秒）"""
        return (self.end_time - self.start_time).total_seconds()

    @property
    def gap_days(self) -> int:
        """获取缺口天数"""
        return (self.end_time.date() - self.start_time.date()).days + 1

    @property
    def is_critical(self) -> bool:
        """判断是否为关键缺口"""
        return (
            self.data_status in [EnhancedDataStatus.NO_DATA, EnhancedDataStatus.ERROR_DATA]
            and self.priority_score > 0.8
        )

    @property
    def processing_complexity(self) -> str:
        """获取处理复杂度级别"""
        if self.estimated_processing_time < 10:
            return "low"
        elif self.estimated_processing_time < 60:
            return "medium"
        else:
            return "high"

    def update_priority_score(self, score: float) -> None:
        """更新优先级评分"""
        self.priority_score = max(0.0, min(1.0, score))

    def add_metadata(self, key: str, value: Any) -> None:
        """添加元数据"""
        self.metadata[key] = value

    def get_metadata(self, key: str, default: Any = None) -> Any:
        """获取元数据"""
        return self.metadata.get(key, default)


# ===== 数据类型特殊处理逻辑 =====


class DataTypeCategory(Enum):
    """数据类型分类"""

    STOCK = "stock"  # 股票数据
    FUND_DATA = "fund_data"  # 资金数据（标准键名）
    INDEX = "index"  # 指数数据
    NEWS = "news"  # 新闻数据
    TECHNICAL = "technical"  # 技术指标数据


@dataclass
class DataTypeConfig:
    """数据类型配置"""

    category: DataTypeCategory
    expected_trading_days_per_year: int = 250
    min_symbols_threshold: int = 100
    quality_check_enabled: bool = True
    supports_realtime_update: bool = False

    # 缺口分析相关配置
    gap_tolerance_days: int = 5  # 允许的缺口容忍天数
    max_gap_days_warning: int = 20  # 超过此天数发出警告
    max_gap_days_block: int = 60  # 超过此天数阻断处理

    # 下载估算参数
    minutes_per_day: float = 0.1  # 每天数据下载时间（分钟）
    mb_per_day: float = 2.0  # 每天数据大小（MB）
    status_multiplier: float = 1.0  # 状态调整系数

    # 生命周期相关
    supports_lifecycle_check: bool = False  # 是否支持生命周期检查
    lifecycle_adjustment_enabled: bool = False  # 是否启用生命周期调整

    # 特殊业务规则
    special_validation_rules: list[str] = field(default_factory=list)  # 特殊验证规则
    priority_adjustment_rules: dict[str, Any] = field(default_factory=dict)  # 优先级调整规则


@dataclass
class LifecycleInfo:
    """生命周期信息"""

    symbol: str
    list_date: date | None = None  # 上市日期
    delist_date: date | None = None  # 退市日期
    suspend_periods: list[tuple[date, date]] = field(default_factory=list)  # 停牌期间
    status: str = "active"  # 状态: active, suspended, delisted

    def is_active_on_date(self, check_date: date) -> bool:
        """检查指定日期是否活跃"""
        # 检查是否在上市期间
        if self.list_date and check_date < self.list_date:
            return False
        if self.delist_date and check_date > self.delist_date:
            return False

        # 检查是否在停牌期间
        for suspend_start, suspend_end in self.suspend_periods:
            if suspend_start <= check_date <= suspend_end:
                return False

        return True

    def get_active_days_in_range(self, start_date: date, end_date: date) -> int:
        """获取指定范围内的活跃天数"""
        active_days = 0
        current_date = start_date

        while current_date <= end_date:
            if self.is_active_on_date(current_date):
                active_days += 1
            current_date += timedelta(days=1)

        return active_days


class BaseDataTypeHandler(ABC):
    """数据类型处理器基类"""

    def __init__(self, config: DataTypeConfig):
        self.config = config
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")

    @abstractmethod
    def validate_data_specific(self, data: dict[str, Any], symbol: str) -> list[str]:
        """数据类型特定验证"""
        pass

    @abstractmethod
    def adjust_gap_for_lifecycle(
        self, 
        gap: EnhancedGapInfo, 
        lifecycle_info: LifecycleInfo
    ) -> EnhancedGapInfo:
        """根据生命周期调整缺口"""
        pass

    @abstractmethod
    def calculate_priority_score(self, gap: EnhancedGapInfo) -> float:
        """计算优先级评分"""
        pass

    def apply_gate_strategy(
        self, gaps: list[EnhancedGapInfo], estimated_time: float, estimated_volume: int
    ) -> tuple[GateDecision, str]:
        """应用Gate策略"""
        # 基础Gate策略
        if estimated_time > self.config.max_gap_days_block * self.config.minutes_per_day:
            return GateDecision.BLOCK, f"预估处理时间过长({estimated_time:.1f}分钟)"

        if estimated_time > self.config.max_gap_days_warning * self.config.minutes_per_day:
            return GateDecision.WARN, f"预估处理时间较长({estimated_time:.1f}分钟), 建议分批处理"

        return GateDecision.PASS, "通过Gate检查"

    def estimate_processing_time(self, gaps: list[EnhancedGapInfo]) -> float:
        """估算处理时间"""
        total_minutes = 0.0

        for gap in gaps:
            base_time = gap.gap_days * self.config.minutes_per_day

            # 根据数据状态调整时间
            status_multiplier = {
                EnhancedDataStatus.NO_DATA: 1.0,
                EnhancedDataStatus.PARTIAL_DATA: 0.7,
                EnhancedDataStatus.ERROR_DATA: 1.2,
                EnhancedDataStatus.STALE_DATA: 0.5,
                EnhancedDataStatus.COMPLETE_DATA: 0.1,
            }.get(gap.data_status, 1.0)

            total_minutes += base_time * status_multiplier * self.config.status_multiplier

        return total_minutes

    def estimate_data_volume(self, gaps: list[EnhancedGapInfo]) -> int:
        """估算数据量"""
        total_mb = 0

        for gap in gaps:
            base_volume = gap.gap_days * self.config.mb_per_day

            # 根据数据状态调整数据量
            status_multiplier = {
                EnhancedDataStatus.NO_DATA: 1.0,
                EnhancedDataStatus.PARTIAL_DATA: 0.6,
                EnhancedDataStatus.ERROR_DATA: 1.0,
                EnhancedDataStatus.STALE_DATA: 0.3,
                EnhancedDataStatus.COMPLETE_DATA: 0.1,
            }.get(gap.data_status, 1.0)

            total_mb += base_volume * status_multiplier

        return int(total_mb)


class StockDataTypeHandler(BaseDataTypeHandler):
    """股票数据类型处理器"""

    def __init__(self):
        config = DataTypeConfig(
            category=DataTypeCategory.STOCK,
            expected_trading_days_per_year=250,
            min_symbols_threshold=3000,
            quality_check_enabled=True,
            supports_realtime_update=True,
            gap_tolerance_days=3,
            max_gap_days_warning=15,
            max_gap_days_block=45,
            minutes_per_day=0.1,
            mb_per_day=2.0,
            status_multiplier=1.0,
            supports_lifecycle_check=True,
            lifecycle_adjustment_enabled=True,
            special_validation_rules=[
                "check_price_continuity",
                "validate_volume_consistency",
                "check_split_adjustment",
                "validate_trading_status",
            ],
            priority_adjustment_rules={
                "high_volume_stocks": {"multiplier": 1.2},
                "index_components": {"multiplier": 1.3},
                "recently_listed": {"multiplier": 1.1},
                "st_stocks": {"multiplier": 0.8},
            },
        )
        super().__init__(config)

    def validate_data_specific(self, data: dict[str, Any], symbol: str) -> list[str]:
        """股票数据特定验证"""
        errors = []

        # 价格连续性检查
        if "check_price_continuity" in self.config.special_validation_rules:
            if not self._check_price_continuity(data):
                errors.append(f"股票{symbol}价格数据不连续")

        # 成交量一致性验证
        if "validate_volume_consistency" in self.config.special_validation_rules:
            if not self._validate_volume_consistency(data):
                errors.append(f"股票{symbol}成交量数据异常")

        # 除权除息调整检查
        if "check_split_adjustment" in self.config.special_validation_rules:
            if not self._check_split_adjustment(data):
                errors.append(f"股票{symbol}除权除息调整异常")

        # 交易状态验证
        if "validate_trading_status" in self.config.special_validation_rules:
            if not self._validate_trading_status(data, symbol):
                errors.append(f"股票{symbol}交易状态异常")

        return errors

    def adjust_gap_for_lifecycle(
        self, 
        gap: EnhancedGapInfo, 
        lifecycle_info: LifecycleInfo
    ) -> EnhancedGapInfo:
        """根据股票生命周期调整缺口"""
        if not self.config.lifecycle_adjustment_enabled:
            return gap

        try:
            # 解析缺口日期范围
            start_date = gap.start_time.date()
            end_date = gap.end_time.date()

            # 计算实际需要数据的天数（排除停牌、未上市期间）
            active_days = lifecycle_info.get_active_days_in_range(start_date, end_date)

            # 调整缺口天数
            gap_days = (end_date - start_date).days + 1
            if active_days < gap_days:
                gap.add_metadata("lifecycle_adjusted", True)
                gap.add_metadata("original_gap_days", gap_days)
                gap.add_metadata("active_days", active_days)
                gap.add_metadata("lifecycle_info", asdict(lifecycle_info))

                # 如果调整后缺口很小, 降低优先级评分
                if active_days <= self.config.gap_tolerance_days:
                    gap.update_priority_score(0.2)
                    gap.add_metadata("priority_reason", "生命周期调整后缺口较小")

            return gap

        except Exception as e:
            self.logger.warning(f"股票生命周期调整失败 {gap.symbol}: {e}")
            return gap

    def calculate_priority_score(self, gap: EnhancedGapInfo) -> float:
        """计算股票缺口优先级评分"""
        base_score = 1.0

        # 基于缺口天数的评分
        if gap.gap_days > 30:
            base_score += 0.5
        elif gap.gap_days > 10:
            base_score += 0.3

        # 基于数据状态的评分
        status_scores = {
            EnhancedDataStatus.NO_DATA: 1.0,
            EnhancedDataStatus.ERROR_DATA: 0.9,
            EnhancedDataStatus.PARTIAL_DATA: 0.7,
            EnhancedDataStatus.STALE_DATA: 0.5,
            EnhancedDataStatus.COMPLETE_DATA: 0.1,
        }
        base_score *= status_scores.get(gap.data_status, 1.0)

        # 应用特殊规则调整
        symbol = gap.symbol

        # 高成交量股票
        if self._is_high_volume_stock(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "high_volume_stocks", {}
            ).get("multiplier", 1.0)
            base_score *= multiplier

        # 指数成分股
        if self._is_index_component(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "index_components", {}
            ).get("multiplier", 1.0)
            base_score *= multiplier

        # 新上市股票
        if self._is_recently_listed(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "recently_listed", {}
            ).get("multiplier", 1.0)
            base_score *= multiplier

        # ST股票
        if self._is_st_stock(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "st_stocks", {}
            ).get("multiplier", 1.0)
            base_score *= multiplier

        return min(base_score, 3.0)  # 限制最大评分

    def _check_price_continuity(self, data: dict[str, Any]) -> bool:
        """检查价格连续性"""
        # 简化实现, 实际需要更复杂的逻辑
        return True

    def _validate_volume_consistency(self, data: dict[str, Any]) -> bool:
        """验证成交量一致性"""
        # 简化实现
        return True

    def _check_split_adjustment(self, data: dict[str, Any]) -> bool:
        """检查除权除息调整"""
        # 简化实现
        return True

    def _validate_trading_status(self, data: dict[str, Any], symbol: str) -> bool:
        """验证交易状态"""
        # 简化实现
        return True

    def _is_high_volume_stock(self, symbol: str) -> bool:
        """判断是否为高成交量股票"""
        # 简化实现, 实际需要查询成交量数据
        return False

    def _is_index_component(self, symbol: str) -> bool:
        """判断是否为指数成分股"""
        # 简化实现, 实际需要查询指数成分股数据
        return False

    def _is_recently_listed(self, symbol: str) -> bool:
        """判断是否为新上市股票"""
        # 简化实现, 实际需要查询上市日期
        return False

    def _is_st_stock(self, symbol: str) -> bool:
        """判断是否为ST股票"""
        # 简化实现, 实际需要查询股票状态
        return symbol.startswith("ST") or "*ST" in symbol


class FundDataTypeHandler(BaseDataTypeHandler):
    """资金数据类型处理器"""

    def __init__(self):
        config = DataTypeConfig(
            category=DataTypeCategory.FUND_DATA,
            expected_trading_days_per_year=250,
            min_symbols_threshold=1000,
            quality_check_enabled=True,
            supports_realtime_update=False,
            gap_tolerance_days=5,
            max_gap_days_warning=20,
            max_gap_days_block=60,
            minutes_per_day=0.05,
            mb_per_day=1.0,
            status_multiplier=0.8,
            supports_lifecycle_check=True,
            lifecycle_adjustment_enabled=True,
            special_validation_rules=[
                "validate_fund_flow_consistency",
                "check_margin_data_integrity",
                "validate_block_trade_logic",
                "check_hsgt_flow_continuity",
            ],
            priority_adjustment_rules={
                "main_board_stocks": {"multiplier": 1.2},
                "high_turnover_stocks": {"multiplier": 1.1},
                "institutional_favorites": {"multiplier": 1.3},
            },
        )
        super().__init__(config)

    def validate_data_specific(self, data: dict[str, Any], symbol: str) -> list[str]:
        """资金数据特定验证"""
        errors = []

        # 资金流向一致性验证
        if "validate_fund_flow_consistency" in self.config.special_validation_rules:
            if not self._validate_fund_flow_consistency(data):
                errors.append(f"股票{symbol}资金流向数据不一致")

        # 融资融券数据完整性检查
        if "check_margin_data_integrity" in self.config.special_validation_rules:
            if not self._check_margin_data_integrity(data):
                errors.append(f"股票{symbol}融资融券数据不完整")

        # 大宗交易逻辑验证
        if "validate_block_trade_logic" in self.config.special_validation_rules:
            if not self._validate_block_trade_logic(data):
                errors.append(f"股票{symbol}大宗交易数据逻辑异常")

        # 沪深港通资金流向连续性检查
        if "check_hsgt_flow_continuity" in self.config.special_validation_rules:
            if not self._check_hsgt_flow_continuity(data):
                errors.append(f"股票{symbol}沪深港通资金流向不连续")

        return errors

    def adjust_gap_for_lifecycle(
        self, 
        gap: EnhancedGapInfo, 
        lifecycle_info: LifecycleInfo
    ) -> EnhancedGapInfo:
        """根据资金数据生命周期调整缺口"""
        if not self.config.lifecycle_adjustment_enabled:
            return gap

        try:
            # 资金数据的生命周期调整相对简单
            # 主要考虑股票的交易状态
            gap.add_metadata("fund_lifecycle_adjusted", True)
            gap.add_metadata("lifecycle_info", asdict(lifecycle_info))

            # 如果股票长期停牌, 降低资金数据优先级
            if lifecycle_info.status == "suspended":
                gap.add_metadata("priority_reason", "股票停牌期间资金数据优先级降低")

            return gap

        except Exception as e:
            self.logger.warning(f"资金数据生命周期调整失败 {gap.symbol}: {e}")
            return gap

    def calculate_priority_score(self, gap: EnhancedGapInfo) -> float:
        """计算资金缺口优先级评分"""
        base_score = 0.8  # 资金数据基础评分略低于股票数据

        # 基于缺口天数的评分
        if gap.gap_days > 20:
            base_score += 0.4
        elif gap.gap_days > 7:
            base_score += 0.2

        # 基于数据状态的评分
        status_scores = {
            EnhancedDataStatus.NO_DATA: 1.0,
            EnhancedDataStatus.ERROR_DATA: 0.9,
            EnhancedDataStatus.PARTIAL_DATA: 0.7,
            EnhancedDataStatus.STALE_DATA: 0.4,
            EnhancedDataStatus.COMPLETE_DATA: 0.1,
        }
        base_score *= status_scores.get(gap.data_status, 1.0)

        # 应用特殊规则调整
        symbol = gap.symbol

        # 主板股票
        if self._is_main_board_stock(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "main_board_stocks", {}
            ).get("multiplier", 1.0)
            base_score *= multiplier

        # 高换手率股票
        if self._is_high_turnover_stock(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "high_turnover_stocks", {}
            ).get("multiplier", 1.0)
            base_score *= multiplier

        # 机构重仓股
        if self._is_institutional_favorite(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "institutional_favorites", {}
            ).get("multiplier", 1.0)
            base_score *= multiplier

        return min(base_score, 2.5)  # 限制最大评分

    def _validate_fund_flow_consistency(self, data: dict[str, Any]) -> bool:
        """验证资金流向一致性"""
        # 简化实现
        return True

    def _check_margin_data_integrity(self, data: dict[str, Any]) -> bool:
        """检查融资融券数据完整性"""
        # 简化实现
        return True

    def _validate_block_trade_logic(self, data: dict[str, Any]) -> bool:
        """验证大宗交易逻辑"""
        # 简化实现
        return True

    def _check_hsgt_flow_continuity(self, data: dict[str, Any]) -> bool:
        """检查沪深港通资金流向连续性"""
        # 简化实现
        return True

    def _is_main_board_stock(self, symbol: str) -> bool:
        """判断是否为主板股票"""
        # 简化实现: 沪市主板(600/601/603/605), 深市主板(000/001)
        return symbol.startswith("60") or symbol.startswith("000") or symbol.startswith("001")

    def _is_high_turnover_stock(self, symbol: str) -> bool:
        """判断是否为高换手率股票"""
        # 简化实现, 实际需要查询换手率数据
        return False

    def _is_institutional_favorite(self, symbol: str) -> bool:
        """判断是否为机构重仓股"""
        # 简化实现, 实际需要查询机构持仓数据
        return False


class IndexDataTypeHandler(BaseDataTypeHandler):
    """指数数据类型处理器"""

    def __init__(self):
        config = DataTypeConfig(
            category=DataTypeCategory.INDEX,
            expected_trading_days_per_year=250,
            min_symbols_threshold=10,
            quality_check_enabled=True,
            supports_realtime_update=True,
            gap_tolerance_days=2,
            max_gap_days_warning=10,
            max_gap_days_block=30,
            minutes_per_day=0.03,
            mb_per_day=0.5,
            status_multiplier=0.6,
            supports_lifecycle_check=False,
            lifecycle_adjustment_enabled=False,
            special_validation_rules=[
                "validate_index_calculation",
                "check_component_consistency",
                "validate_index_continuity",
            ],
            priority_adjustment_rules={
                "major_indices": {"multiplier": 1.5},
                "sector_indices": {"multiplier": 1.2},
                "custom_indices": {"multiplier": 0.8},
            },
        )
        super().__init__(config)

    def validate_data_specific(self, data: dict[str, Any], symbol: str) -> list[str]:
        """指数数据特定验证"""
        errors = []

        # 指数计算验证
        if "validate_index_calculation" in self.config.special_validation_rules:
            if not self._validate_index_calculation(data):
                errors.append(f"指数{symbol}计算异常")

        # 成分股一致性检查
        if "check_component_consistency" in self.config.special_validation_rules:
            if not self._check_component_consistency(data):
                errors.append(f"指数{symbol}成分股数据不一致")

        # 指数连续性验证
        if "validate_index_continuity" in self.config.special_validation_rules:
            if not self._validate_index_continuity(data):
                errors.append(f"指数{symbol}数据不连续")

        return errors

    def adjust_gap_for_lifecycle(
        self, 
        gap: EnhancedGapInfo, 
        lifecycle_info: LifecycleInfo
    ) -> EnhancedGapInfo:
        """指数数据不需要生命周期调整"""
        # 指数数据通常不需要生命周期调整
        gap.add_metadata("index_no_lifecycle_adjustment", True)
        return gap

    def calculate_priority_score(self, gap: EnhancedGapInfo) -> float:
        """计算指数缺口优先级评分"""
        base_score = 0.6  # 指数数据基础评分较低

        # 基于缺口天数的评分
        if gap.gap_days > 10:
            base_score += 0.3
        elif gap.gap_days > 5:
            base_score += 0.2

        # 基于数据状态的评分
        status_scores = {
            EnhancedDataStatus.NO_DATA: 1.0,
            EnhancedDataStatus.ERROR_DATA: 0.8,
            EnhancedDataStatus.PARTIAL_DATA: 0.6,
            EnhancedDataStatus.STALE_DATA: 0.3,
            EnhancedDataStatus.COMPLETE_DATA: 0.1,
        }
        base_score *= status_scores.get(gap.data_status, 1.0)

        # 应用特殊规则调整
        symbol = gap.symbol

        # 主要指数
        if self._is_major_index(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "major_indices", {}
            ).get("multiplier", 1.0)
            base_score *= multiplier

        # 行业指数
        elif self._is_sector_index(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "sector_indices", {}
            ).get("multiplier", 1.0)
            base_score *= multiplier

        # 自定义指数
        elif self._is_custom_index(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "custom_indices", {}
            ).get("multiplier", 1.0)
            base_score *= multiplier

        return min(base_score, 2.0)  # 限制最大评分

    def _validate_index_calculation(self, data: dict[str, Any]) -> bool:
        """验证指数计算"""
        # 简化实现
        return True

    def _check_component_consistency(self, data: dict[str, Any]) -> bool:
        """检查成分股一致性"""
        # 简化实现
        return True

    def _validate_index_continuity(self, data: dict[str, Any]) -> bool:
        """验证指数连续性"""
        # 简化实现
        return True

    def _is_major_index(self, symbol: str) -> bool:
        """判断是否为主要指数"""
        major_indices = {
            "000001": "上证指数",
            "399001": "深证成指",
            "399006": "创业板指",
            "000300": "沪深300",
            "000905": "中证500",
            "000852": "中证1000",
        }
        return symbol in major_indices

    def _is_sector_index(self, symbol: str) -> bool:
        """判断是否为行业指数"""
        # 简化实现, 实际需要更完整的行业指数列表
        return symbol.startswith("399") and len(symbol) == 6

    def _is_custom_index(self, symbol: str) -> bool:
        """判断是否为自定义指数"""
        # 简化实现
        return not (self._is_major_index(symbol) or self._is_sector_index(symbol))


class DataTypeSpecificHandler(UnifiedBaseManager):
    """数据类型特殊处理逻辑统一管理器"""

    def _initialize(self, **kwargs) -> None:
        """初始化数据类型特殊处理器"""
        # 初始化各类型处理器
        self.handlers = {
            DataTypeCategory.STOCK: StockDataTypeHandler(),
            DataTypeCategory.FUND_DATA: FundDataTypeHandler(),
            DataTypeCategory.INDEX: IndexDataTypeHandler(),
        }

        # 数据类型到处理器类别的映射
        self.data_type_mapping = {
            DataType.STOCK: DataTypeCategory.STOCK,
            DataType.STOCK_DAILY: DataTypeCategory.STOCK,
            DataType.STOCK_BASIC: DataTypeCategory.STOCK,
            DataType.STOCK_MINUTE: DataTypeCategory.STOCK,
            DataType.STOCK_FUNDAMENTAL: DataTypeCategory.STOCK,
            DataType.STOCK_TECHNICAL: DataTypeCategory.STOCK,
            DataType.FUND_DATA: DataTypeCategory.FUND_DATA,
            DataType.INDEX_DAILY: DataTypeCategory.INDEX,
        }

        self.logger.info("数据类型特殊处理逻辑管理器初始化完成")

    def get_handler(self, data_type: DataType) -> BaseDataTypeHandler | None:
        """获取数据类型对应的处理器"""
        category = self.data_type_mapping.get(data_type)
        if category:
            return self.handlers.get(category)
        return None

    def validate_data_with_specific_rules(
        self, 
        data_type: DataType, 
        data: dict[str, Any], 
        symbol: str
    ) -> list[str]:
        """使用特定规则验证数据"""
        handler = self.get_handler(data_type)
        if handler:
            return handler.validate_data_specific(data, symbol)
        return []

    def adjust_gaps_with_lifecycle(
        self,
        data_type: DataType,
        gaps: list[EnhancedGapInfo],
        lifecycle_infos: dict[str, LifecycleInfo],
    ) -> list[EnhancedGapInfo]:
        """使用生命周期信息调整缺口"""
        handler = self.get_handler(data_type)
        if not handler or not handler.config.lifecycle_adjustment_enabled:
            return gaps

        adjusted_gaps = []
        for gap in gaps:
            lifecycle_info = lifecycle_infos.get(gap.symbol)
            if lifecycle_info:
                adjusted_gap = handler.adjust_gap_for_lifecycle(gap, lifecycle_info)
                adjusted_gaps.append(adjusted_gap)
            else:
                adjusted_gaps.append(gap)

        return adjusted_gaps

    def calculate_priority_scores(
        self, 
        data_type: DataType, 
        gaps: list[EnhancedGapInfo]
    ) -> dict[str, float]:
        """计算缺口优先级评分"""
        handler = self.get_handler(data_type)
        if not handler:
            return {gap.symbol: 1.0 for gap in gaps}

        scores = {}
        for gap in gaps:
            scores[gap.symbol] = handler.calculate_priority_score(gap)

        return scores

    def apply_gate_strategies(
        self, 
        data_type: DataType, 
        gaps: list[EnhancedGapInfo]
    ) -> tuple[GateDecision, str]:
        """应用Gate策略"""
        handler = self.get_handler(data_type)
        if not handler:
            return GateDecision.PASS, "无特定处理器, 默认通过"

        estimated_time = handler.estimate_processing_time(gaps)
        estimated_volume = handler.estimate_data_volume(gaps)

        return handler.apply_gate_strategy(gaps, estimated_time, estimated_volume)

    def get_processing_estimates(
        self, 
        data_type: DataType, 
        gaps: list[EnhancedGapInfo]
    ) -> dict[str, float | int]:
        """获取处理估算信息"""
        handler = self.get_handler(data_type)
        if not handler:
            return {"estimated_time": 0.0, "estimated_volume": 0}

        return {
            "estimated_time": handler.estimate_processing_time(gaps),
            "estimated_volume": handler.estimate_data_volume(gaps),
        }

    def get_config_for_data_type(self, data_type: DataType) -> DataTypeConfig | None:
        """获取数据类型配置"""
        handler = self.get_handler(data_type)
        return handler.config if handler else None

    def get_supported_data_types(self) -> list[DataType]:
        """获取支持的数据类型列表"""
        return list(self.data_type_mapping.keys())

    def generate_processing_report(
        self, data_type: DataType, gaps: list[EnhancedGapInfo], trace_id: str
    ) -> dict[str, Any]:
        """生成处理报告"""
        handler = self.get_handler(data_type)
        if not handler:
            return {"error": "不支持的数据类型"}

        # 计算各种统计信息
        total_gaps = len(gaps)
        total_days = sum(gap.gap_days for gap in gaps)
        estimated_time = handler.estimate_processing_time(gaps)
        estimated_volume = handler.estimate_data_volume(gaps)

        # 按状态分组统计
        status_stats = {}
        for gap in gaps:
            status = gap.data_status.value
            if status not in status_stats:
                status_stats[status] = {"count": 0, "days": 0}
            status_stats[status]["count"] += 1
            status_stats[status]["days"] += gap.gap_days

        # 应用Gate策略
        gate_decision, gate_reason = handler.apply_gate_strategy(
            gaps, estimated_time, estimated_volume
        )

        report = {
            "trace_id": trace_id,
            "data_type": data_type.value,
            "handler_category": handler.config.category.value,
            "total_gaps": total_gaps,
            "total_gap_days": total_days,
            "estimated_processing_time_minutes": estimated_time,
            "estimated_data_volume_mb": estimated_volume,
            "status_statistics": status_stats,
            "gate_decision": gate_decision.value,
            "gate_reason": gate_reason,
            "handler_config": {
                "gap_tolerance_days": handler.config.gap_tolerance_days,
                "supports_lifecycle_check": handler.config.supports_lifecycle_check,
                "special_validation_rules": handler.config.special_validation_rules,
            },
            "timestamp": datetime.now().isoformat(),
        }

        # 记录审计日志
        audit_logger.log(
            stage="data_type_specific_processing",
            event="数据类型特殊处理报告生成",
            data={
                "data_type": data_type.value,
                "total_gaps": total_gaps,
                "gate_decision": gate_decision.value,
                "estimated_time": estimated_time,
            },
            trace_id=trace_id,
        )

        return report


# 单例实例
_data_type_specific_handler = None


def get_data_type_specific_handler() -> DataTypeSpecificHandler:
    """获取数据类型特殊处理器单例"""
    global _data_type_specific_handler
    if _data_type_specific_handler is None:
        _data_type_specific_handler = DataTypeSpecificHandler()
    return _data_type_specific_handler
