#!/usr/bin/env python3
"""
数据类型特殊处理逻辑服务
为不同类型的数据（股票、基金、指数等）提供特殊的业务逻辑处理

主要功能�?1. 数据类型特定的验证逻辑
2. 不同数据类型的缺口分析策�?3. 特殊的数据状态检查和诊断
4. 业务逻辑的差异化处理
5. 数据类型相关的配置和数据结构

包含增强的缺口分析相关数据结构：
- EnhancedDataStatus: 增强的数据状态枚�?- EnhancedGapInfo: 增强的缺口信息数据结�?"""

import logging
import sys
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from enum import Enum
from typing import Any

# 确保项目的目录在sys.path�?sys.path.insert(0, "/app")

from share.types.data_types import DataType
from zinfra.base.audit import audit_logger
from zinfra.base.unified_base_manager import UnifiedBaseManager
from zservices.interfaces.i_gap_analysis_service import GateDecision

# ===== 增强的缺口分析相关数据结�?=====

class EnhancedDataStatus(Enum):
    """增强的数据状态枚�?""
    NO_DATA = "no_data"  # 无数�?    PARTIAL_DATA = "partial_data"  # 部分数据
    ERROR_DATA = "error_data"  # 错误数据
    STALE_DATA = "stale_data"  # 过时数据
    COMPLETE_DATA = "complete_data"  # 完整数据

@dataclass
class EnhancedGapInfo:
    """增强的缺口信�?""
    # 基本信息
    symbol: str  # 股票代码
    start_time: datetime  # 开始时�?    end_time: datetime  # 结束时间
    data_status: EnhancedDataStatus  # 数据状�?
    # 优先级相�?    priority_score: float = 0.0  # 优先级评�?    estimated_processing_time: float = 0.0  # 预估的处理时�?�?
    estimated_data_volume: int = 0  # 预估数据�?MB)

    # 业务相关
    data_type: str | None = None  # 数据类型
    market_impact: float = 0.0  # 市场影响�?    liquidity_factor: float = 1.0  # 流动性因�?    volatility_factor: float = 1.0  # 波动因子

    # 其他
    retry_count: int = 0  # 重试次数
    last_error: str | None = None  # 最后错误信�?    metadata: dict[str, Any] = field(default_factory=dict)  # 元数�?
    @property
    def duration_seconds(self) -> float:
        """获得的时间跨�?�?"""
        return (self.end_time - self.start_time).total_seconds()

    @property
    def gap_days(self) -> int:
        """获得缺口天数"""
        return (self.end_time.date() - self.start_time.date()).days + 1

    @property
    def is_critical(self) -> bool:
        """判断是否为关键缺�?""
        return (
            self.data_status in [EnhancedDataStatus.NO_DATA, EnhancedDataStatus.ERROR_DATA]
            and self.priority_score > 0.8
        )

    @property
    def processing_complexity(self) -> str:
        """获得处理复杂�?""
        if self.estimated_processing_time < 10:
            return "low"
        elif self.estimated_processing_time < 60:
            return "medium"
        else:
            return "high"

    def update_priority_score(self, score: float) -> None:
        """更新优先级评�?""
        self.priority_score = max(0.0, min(1.0, score))

    def add_metadata(self, key: str, value: Any) -> None:
        """添加元数�?""
        self.metadata[key] = value

    def get_metadata(self, key: str, default: Any = None) -> Any:
        """获得元数�?""
        return self.metadata.get(key, default)

# ===== 数据类型特殊处理逻辑 =====

class DataTypeCategory(Enum):
    """数据类型类别"""
    STOCK = "stock"  # 股票数据
    FUND_DATA = "fund_data"  # 资金数据(融资融券等特殊标�?
    INDEX = "index"  # 指数数据
    NEWS = "news"  # 新闻数据
    TECHNICAL = "technical"  # 技术指�?
@dataclass
class DataTypeConfig:
    """数据类型配置"""
    category: DataTypeCategory
    expected_trading_days_per_year: int = 250
    min_symbols_threshold: int = 100
    quality_check_enabled: bool = True
    supports_realtime_update: bool = False

    # 缺口分析相关配置
    gap_tolerance_days: int = 5  # 允许的缺口超过几�?    max_gap_days_warning: int = 20  # 超过此天数发警告
    max_gap_days_block: int = 60  # 超过此天数阻�?
    # 下载估算参数
    minutes_per_day: float = 0.1  # 每天数据下载时间(分钟)
    mb_per_day: float = 2.0  # 每天数据大小(MB)
    status_multiplier: float = 1.0  # 状态调整系�?
    # 生命周期相关
    supports_lifecycle_check: bool = False  # 是否支持生命周期检�?    lifecycle_adjustment_enabled: bool = False  # 是否支持生命周期调整

    # 特殊业务规则
    special_validation_rules: list[str] = field(default_factory=list)  # 特殊验证规则
    priority_adjustment_rules: dict[str, Any] = field(default_factory=dict)  # 优先级调�?
@dataclass
class LifecycleInfo:
    """生命周期信息"""
    symbol: str
    list_date: date | None = None  # 上市日期
    delist_date: date | None = None  # 退市日�?    suspend_periods: list[tuple[date, date]] = field(default_factory=list)  # 停牌时间
    status: str = "active"  # 状�? active, suspended, delisted

    def is_active_on_date(self, check_date: date) -> bool:
        """检查指定日期是否活�?""
        # 检查是否在上市时间之前
        if self.list_date and check_date < self.list_date:
            return False
        if self.delist_date and check_date > self.delist_date:
            return False
        # 检查是否在停牌时间
        for suspend_start, suspend_end in self.suspend_periods:
            if suspend_start <= check_date <= suspend_end:
                return False
        return True

    def get_active_days_in_range(self, start_date: date, end_date: date) -> int:
        """获得在指定范围内的活跃天�?""
        active_days = 0
        current_date = start_date
        while current_date <= end_date:
            if self.is_active_on_date(current_date):
                active_days += 1
            current_date += timedelta(days=1)
        return active_days

class BaseDataTypeHandler(ABC):
    """数据类型处理基类"""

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
        """计算优先级评�?""
        pass

    def apply_gate_strategy(
        self, gaps: list[EnhancedGapInfo], estimated_time: float, estimated_volume: int
    ) -> tuple[GateDecision, str]:
        """应用Gate策略"""
        # 应用Gate策略
        if estimated_time > self.config.max_gap_days_block * self.config.minutes_per_day:
            return GateDecision.BLOCK, f"预估的处理时间过�?{estimated_time:.1f} 分钟)"
        if estimated_time > self.config.max_gap_days_warning * self.config.minutes_per_day:
            return GateDecision.WARN, f"预估的处理时间较�?{estimated_time:.1f} 分钟), 建议分批处理"
        return GateDecision.PASS, "通过Gate检�?

    def estimate_processing_time(self, gaps: list[EnhancedGapInfo]) -> float:
        """估算处理时间"""
        total_minutes = 0.0
        for gap in gaps:
            base_time = gap.gap_days * self.config.minutes_per_day
            # 根据数据状态调整时�?            status_multiplier = {
                EnhancedDataStatus.NO_DATA: 1.0,
                EnhancedDataStatus.PARTIAL_DATA: 0.7,
                EnhancedDataStatus.ERROR_DATA: 1.2,
                EnhancedDataStatus.STALE_DATA: 0.5,
                EnhancedDataStatus.COMPLETE_DATA: 0.1,
            }.get(gap.data_status, 1.0)
            total_minutes += base_time * status_multiplier * self.config.status_multiplier
        return total_minutes

    def estimate_data_volume(self, gaps: list[EnhancedGapInfo]) -> int:
        """估算数据�?""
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
    """股票数据类型处理"""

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
                "check_price_continuity", "validate_volume_consistency",
                "check_split_adjustment", "validate_trading_status",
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
        # 价格连续性检�?        if "check_price_continuity" in self.config.special_validation_rules:
            if not self._check_price_continuity(data):
                errors.append(f"股票{symbol}价格数据不连�?)
        # 交易量一致性验�?        if "validate_volume_consistency" in self.config.special_validation_rules:
            if not self._validate_volume_consistency(data):
                errors.append(f"股票{symbol}交易量数据异�?)
        # 除权除息调整检�?        if "check_split_adjustment" in self.config.special_validation_rules:
            if not self._check_split_adjustment(data):
                errors.append(f"股票{symbol}除权除息调整异常")
        # 交易状态验�?        if "validate_trading_status" in self.config.special_validation_rules:
            if not self._validate_trading_status(data, symbol):
                errors.append(f"股票{symbol}交易状态异�?)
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
            # 计算实际需要补的天�?剔除停牌、未上市时间)
            active_days = lifecycle_info.get_active_days_in_range(start_date, end_date)
            # 调整缺口天数
            gap_days = (end_date - start_date).days + 1
            if active_days < gap_days:
                gap.add_metadata("lifecycle_adjusted", True)
                gap.add_metadata("original_gap_days", gap_days)
                gap.add_metadata("active_days", active_days)
                gap.add_metadata("lifecycle_info", asdict(lifecycle_info))
                # 如果调整后缺口很小则降低优先�?                if active_days <= self.config.gap_tolerance_days:
                    gap.update_priority_score(0.2)
                    gap.add_metadata("priority_reason", "生命周期调整后缺口较�?)
            return gap
        except Exception as e:
            self.logger.warning(f"股票生命周期调整失败 {gap.symbol}: {e}")
            return gap

    def calculate_priority_score(self, gap: EnhancedGapInfo) -> float:
        """计算股票缺口优先级评�?""
        base_score = 1.0
        # 对于缺口天数的评�?        if gap.gap_days > 30:
            base_score += 0.5
        elif gap.gap_days > 10:
            base_score += 0.3
        # 对于数据状态的调整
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
                "high_volume_stocks", {}).get("multiplier", 1.0)
            base_score *= multiplier
        # 指数成分�?        if self._is_index_component(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "index_components", {}).get("multiplier", 1.0)
            base_score *= multiplier
        # 新上市股�?        if self._is_recently_listed(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "recently_listed", {}).get("multiplier", 1.0)
            base_score *= multiplier
        # ST股票
        if self._is_st_stock(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "st_stocks", {}).get("multiplier", 1.0)
            base_score *= multiplier
        return min(base_score, 3.0)  # 最大评�?
    def _check_price_continuity(self, data: dict[str, Any]) -> bool:
        """检查价格连续�?""
        # 实际实现需要更复杂的逻辑
        return True

    def _validate_volume_consistency(self, data: dict[str, Any]) -> bool:
        """验证交易量一致�?""
        # 实际实现需要更复杂的逻辑
        return True

    def _check_split_adjustment(self, data: dict[str, Any]) -> bool:
        """检查除权除息调�?""
        # 实际实现需要更复杂的逻辑
        return True

    def _validate_trading_status(self, data: dict[str, Any], symbol: str) -> bool:
        """验证交易状�?""
        # 实际实现需要更复杂的逻辑
        return True

    def _is_high_volume_stock(self, symbol: str) -> bool:
        """判断是否为高成交量股�?""
        # 实际实现需要查询交易量数据
        return False

    def _is_index_component(self, symbol: str) -> bool:
        """判断是否为指数的成分�?""
        # 实际实现需要查询指数成分股数据
        return False

    def _is_recently_listed(self, symbol: str) -> bool:
        """判断是否为新上市股票"""
        # 实际实现需要查询上市日�?        return False

    def _is_st_stock(self, symbol: str) -> bool:
        """判断是否为ST股票"""
        return "ST" in symbol or "*ST" in symbol

class FundDataTypeHandler(BaseDataTypeHandler):
    """资金数据类型处理"""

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
                "validate_fund_flow_consistency", "check_margin_data_integrity",
                "validate_block_trade_logic", "check_hsgt_flow_continuity",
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
        # 资金流向一致性验�?        if "validate_fund_flow_consistency" in self.config.special_validation_rules:
            if not self._validate_fund_flow_consistency(data):
                errors.append(f"股票{symbol}资金流向数据不一�?)
        # 融资融券的数据完整性检�?        if "check_margin_data_integrity" in self.config.special_validation_rules:
            if not self._check_margin_data_integrity(data):
                errors.append(f"股票{symbol}融资融券数据不完�?)
        # 大宗交易逻辑验证
        if "validate_block_trade_logic" in self.config.special_validation_rules:
            if not self._validate_block_trade_logic(data):
                errors.append(f"股票{symbol}大宗交易数据逻辑异常")
        # 沪深港通资金流连续性检�?        if "check_hsgt_flow_continuity" in self.config.special_validation_rules:
            if not self._check_hsgt_flow_continuity(data):
                errors.append(f"股票{symbol}沪深港通资金流不连�?)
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
            # 资金数据的生命周期调整相对简�?            # 主要考虑股票的交易状�?            gap.add_metadata("fund_lifecycle_adjusted", True)
            gap.add_metadata("lifecycle_info", asdict(lifecycle_info))
            # 如果股票暂停交易则降低资金数据优先级
            if lifecycle_info.status == "suspended":
                gap.add_metadata("priority_reason", "股票停牌期间资金数据优先级降�?)
            return gap
        except Exception as e:
            self.logger.warning(f"资金数据生命周期调整失败 {gap.symbol}: {e}")
            return gap

    def calculate_priority_score(self, gap: EnhancedGapInfo) -> float:
        """计算资金缺口优先级评�?""
        base_score = 0.8  # 资金数据优先级相对低于股票数�?        # 对于缺口天数的评�?        if gap.gap_days > 20:
            base_score += 0.4
        elif gap.gap_days > 7:
            base_score += 0.2
        # 对于数据状态的调整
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
                "main_board_stocks", {}).get("multiplier", 1.0)
            base_score *= multiplier
        # 高换手率股票
        if self._is_high_turnover_stock(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "high_turnover_stocks", {}).get("multiplier", 1.0)
            base_score *= multiplier
        # 机构Favorites
        if self._is_institutional_favorite(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "institutional_favorites", {}).get("multiplier", 1.0)
            base_score *= multiplier
        return min(base_score, 2.5)  # 最大评�?
    def _validate_fund_flow_consistency(self, data: dict[str, Any]) -> bool:
        """验证资金流向一致�?""
        # 实际实现需要更复杂的逻辑
        return True

    def _check_margin_data_integrity(self, data: dict[str, Any]) -> bool:
        """检查融资融券数据完整�?""
        # 实际实现需要更复杂的逻辑
        return True

    def _validate_block_trade_logic(self, data: dict[str, Any]) -> bool:
        """验证大宗交易逻辑"""
        # 实际实现需要更复杂的逻辑
        return True

    def _check_hsgt_flow_continuity(self, data: dict[str, Any]) -> bool:
        """检查沪深港通资金流连续�?""
        # 实际实现需要更复杂的逻辑
        return True

    def _is_main_board_stock(self, symbol: str) -> bool:
        """判断是否为主板股�?""
        # 实际实现需要查询主�?600/601/603/605), 深主�?000/001)
        return symbol.startswith("60") or symbol.startswith("000") or symbol.startswith("001")

    def _is_high_turnover_stock(self, symbol: str) -> bool:
        """判断是否为高换手率股�?""
        # 实际实现需要查询换手率数据
        return False

    def _is_institutional_favorite(self, symbol: str) -> bool:
        """判断是否为机构的Favorites"""
        # 实际实现需要查询机构持仓数�?        return False

class IndexDataTypeHandler(BaseDataTypeHandler):
    """指数数据类型处理"""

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
                "validate_index_calculation", "check_component_consistency",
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
        # 成分股一致性检�?        if "check_component_consistency" in self.config.special_validation_rules:
            if not self._check_component_consistency(data):
                errors.append(f"指数{symbol}成分股不一�?)
        # 指数连续性验�?        if "validate_index_continuity" in self.config.special_validation_rules:
            if not self._validate_index_continuity(data):
                errors.append(f"指数{symbol}数据不连�?)
        return errors

    def adjust_gap_for_lifecycle(
        self,
        gap: EnhancedGapInfo,
        lifecycle_info: LifecycleInfo
    ) -> EnhancedGapInfo:
        """指数数据不需要生命周期调�?""
        gap.add_metadata("index_no_lifecycle_adjustment", True)
        return gap

    def calculate_priority_score(self, gap: EnhancedGapInfo) -> float:
        """计算指数缺口优先级评�?""
        base_score = 0.6  # 指数数据优先级相对较�?        # 对于缺口天数的评�?        if gap.gap_days > 10:
            base_score += 0.3
        elif gap.gap_days > 5:
            base_score += 0.2
        # 对于数据状态的调整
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
                "major_indices", {}).get("multiplier", 1.0)
            base_score *= multiplier
        # 行业指数
        elif self._is_sector_index(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "sector_indices", {}).get("multiplier", 1.0)
            base_score *= multiplier
        # 定制指数
        elif self._is_custom_index(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "custom_indices", {}).get("multiplier", 1.0)
            base_score *= multiplier
        return min(base_score, 2.0)  # 最大评�?
    def _validate_index_calculation(self, data: dict[str, Any]) -> bool:
        """验证指数计算"""
        # 实际实现需要更复杂的逻辑
        return True

    def _check_component_consistency(self, data: dict[str, Any]) -> bool:
        """检查的成分股一致�?""
        # 实际实现需要更复杂的逻辑
        return True

    def _validate_index_continuity(self, data: dict[str, Any]) -> bool:
        """验证指数连续�?""
        # 实际实现需要更复杂的逻辑
        return True

    def _is_major_index(self, symbol: str) -> bool:
        """判断是否为主要指�?""
        major_indices = {
            "000001": "上证指数",
            "399001": "深证指数",
            "399006": "创业板指",
            "000300": "沪深300",
            "000905": "中证500",
            "000852": "中证1000",
        }
        # 匹配所有可能的格式
        base_symbol = symbol.split('.')[0] if '.' in symbol else symbol
        return base_symbol in major_indices

    def _is_sector_index(self, symbol: str) -> bool:
        """判断是否为行业指�?""
        return symbol.startswith("399") and len(symbol) == 6

    def _is_custom_index(self, symbol: str) -> bool:
        """判断是否为定制义指数"""
        # 实际实现需要更复杂的逻辑
        return not (self._is_major_index(symbol) or self._is_sector_index(symbol))

class DataTypeSpecificHandler(UnifiedBaseManager):
    """数据类型特殊处理逻辑统一管理"""

    def _initialize(self, **kwargs) -> None:
        """初始化特殊处理器"""
        # 初始化各类类型处理器
        self.handlers = {
            DataTypeCategory.STOCK: StockDataTypeHandler(),
            DataTypeCategory.FUND_DATA: FundDataTypeHandler(),
            DataTypeCategory.INDEX: IndexDataTypeHandler(),
        }
        # 数据类型到处理器类别的映�?        self.data_type_mapping = {
            DataType.STOCK: DataTypeCategory.STOCK,
            DataType.STOCK_DAILY: DataTypeCategory.STOCK,
            DataType.STOCK_BASIC: DataTypeCategory.STOCK,
            DataType.STOCK_MINUTE: DataTypeCategory.STOCK,
            DataType.STOCK_FUNDAMENTAL: DataTypeCategory.STOCK,
            DataType.STOCK_TECHNICAL: DataTypeCategory.STOCK,
            DataType.FUND_DATA: DataTypeCategory.FUND_DATA,
            DataType.INDEX_DAILY: DataTypeCategory.INDEX,
        }
        self.logger.info("数据类型特殊处理逻辑初始化完�?)

    def get_handler(self, data_type: DataType) -> BaseDataTypeHandler | None:
        """获得数据类型对应的处理器"""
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
        """计算缺口优先级评�?""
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
        """获得处理估算信息"""
        handler = self.get_handler(data_type)
        if not handler:
            return {"estimated_time": 0.0, "estimated_volume": 0}
        return {
            "estimated_time": handler.estimate_processing_time(gaps),
            "estimated_volume": handler.estimate_data_volume(gaps),
        }

    def get_config_for_data_type(self, data_type: DataType) -> DataTypeConfig | None:
        """获得数据类型配置"""
        handler = self.get_handler(data_type)
        return handler.config if handler else None

    def get_supported_data_types(self) -> list[DataType]:
        """获得支持的数据类�?""
        return list(self.data_type_mapping.keys())

    def generate_processing_report(
        self, data_type: DataType, gaps: list[EnhancedGapInfo], trace_id: str
    ) -> dict[str, Any]:
        """生成处理报告"""
        handler = self.get_handler(data_type)
        if not handler:
            return {"error": "不支持的数据类型"}
        # 计算统计信息
        total_gaps = len(gaps)
        total_days = sum(gap.gap_days for gap in gaps)
        estimated_time = handler.estimate_processing_time(gaps)
        estimated_volume = handler.estimate_data_volume(gaps)
        # 状态统�?        status_stats = {}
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

# 全局实例
_data_type_specific_handler = None

def get_data_type_specific_handler() -> DataTypeSpecificHandler:
    """获得数据类型特殊处理�?""
    global _data_type_specific_handler
    if _data_type_specific_handler is None:
        _data_type_specific_handler = DataTypeSpecificHandler()
    return _data_type_specific_handler
