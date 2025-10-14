#!/usr/bin/env python3
"""
Data Type Specific Handler Service
Provides specialized business logic processing for different data types (stocks, funds, indices, etc.)

Main functions:
1. Data type specific validation logic
2. Gap analysis strategies for different data types
3. Special data status checking and diagnostics
4. Differentiated business logic processing
5. Data type related configurations and data structures

Includes enhanced gap analysis related data structures:
- EnhancedDataStatus: Enhanced data status enumeration
- EnhancedGapInfo: Enhanced gap information data structure
"""

import logging
import sys
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from enum import Enum
from typing import Any

# Ensure project directory is in sys.path
sys.path.insert(0, "/app")

from share.types.data_types import DataType
from zinfra.base.audit import audit_logger
from zinfra.base.unified_base_manager import UnifiedManager as UnifiedBaseManager
from zservices.interfaces.i_gap_analysis_service import GateDecision

# ===== Enhanced gap analysis related data structures =====

class EnhancedDataStatus(Enum):
    """Enhanced data status enumeration"""
    NO_DATA = "no_data"  # No data
    PARTIAL_DATA = "partial_data"  # Partial data
    ERROR_DATA = "error_data"  # Error data
    STALE_DATA = "stale_data"  # Stale data
    COMPLETE_DATA = "complete_data"  # Complete data

@dataclass
class EnhancedGapInfo:
    """Enhanced gap information"""
    # Basic information
    symbol: str  # Stock symbol
    start_time: datetime  # Start time
    end_time: datetime  # End time
    data_status: EnhancedDataStatus  # Data status
    # Priority related
    priority_score: float = 0.0  # Priority score
    estimated_processing_time: float = 0.0  # Estimated processing time
    estimated_data_volume: int = 0  # Estimated data volume (MB)

    # Business related
    data_type: str | None = None  # Data type
    market_impact: float = 0.0  # Market impact factor
    liquidity_factor: float = 1.0  # Liquidity factor
    volatility_factor: float = 1.0  # Volatility factor

    # Other
    retry_count: int = 0  # Retry count
    last_error: str | None = None  # Last error info
    metadata: dict[str, Any] = field(default_factory=dict)  # Metadata
    @property
    def duration_seconds(self) -> float:
        """Get time span in seconds"""
        return (self.end_time - self.start_time).total_seconds()

    @property
    def gap_days(self) -> int:
        """Get gap days"""
        return (self.end_time.date() - self.start_time.date()).days + 1

    @property
    def is_critical(self) -> bool:
        """Check if this is a critical gap"""
        return (
            self.data_status in [EnhancedDataStatus.NO_DATA, EnhancedDataStatus.ERROR_DATA]
            and self.priority_score > 0.8
        )

    @property
    def processing_complexity(self) -> str:
        """Get processing complexity"""
        if self.estimated_processing_time < 10:
            return "low"
        elif self.estimated_processing_time < 60:
            return "medium"
        else:
            return "high"

    def update_priority_score(self, score: float) -> None:
        """Update priority score"""
        self.priority_score = max(0.0, min(1.0, score))

    def add_metadata(self, key: str, value: Any) -> None:
        """Add metadata"""
        self.metadata[key] = value

    def get_metadata(self, key: str, default: Any = None) -> Any:
        """Get metadata"""
        return self.metadata.get(key, default)

# ===== Data Type Specific Processing Logic =====

class DataTypeCategory(Enum):
    """Data type categories"""
    STOCK = "stock"  # Stock data
    FUND_DATA = "fund_data"  # Fund data (margin trading, etc.)
    INDEX = "index"  # Index data
    NEWS = "news"  # News data
    TECHNICAL = "technical"  # Technical indicators
@dataclass
class DataTypeConfig:
    """Data type configuration"""
    category: DataTypeCategory
    expected_trading_days_per_year: int = 250
    min_symbols_threshold: int = 100
    quality_check_enabled: bool = True
    supports_realtime_update: bool = False

    # Gap analysis related configurations
    gap_tolerance_days: int = 5  # Allowed gap days
    max_gap_days_warning: int = 20  # Warning threshold
    max_gap_days_block: int = 60  # Block threshold
    # Download estimation parameters
    minutes_per_day: float = 0.1  # Download time per day (minutes)
    mb_per_day: float = 2.0  # Data size per day (MB)
    status_multiplier: float = 1.0  # Status adjustment factor
    # Lifecycle related
    supports_lifecycle_check: bool = False  # Whether lifecycle check is supported
    lifecycle_adjustment_enabled: bool = False  # Whether lifecycle adjustment is enabled

    # Special business rules
    special_validation_rules: list[str] = field(default_factory=list)  # Special validation rules
    priority_adjustment_rules: dict[str, Any] = field(default_factory=dict)  # Priority adjustment rules
@dataclass
class LifecycleInfo:
    """Lifecycle information"""
    symbol: str
    list_date: date | None = None  # Listing date
    delist_date: date | None = None  # Delisting date
    suspend_periods: list[tuple[date, date]] = field(default_factory=list)  # Suspension periods
    status: str = "active"  # Status: active, suspended, delisted

    def is_active_on_date(self, check_date: date) -> bool:
        """Check if active on specified date"""
        # Check if before listing date
        if self.list_date and check_date < self.list_date:
            return False
        if self.delist_date and check_date > self.delist_date:
            return False
        # Check if during suspension period
        for suspend_start, suspend_end in self.suspend_periods:
            if suspend_start <= check_date <= suspend_end:
                return False
        return True

    def get_active_days_in_range(self, start_date: date, end_date: date) -> int:
        """Get active days in specified range"""
        active_days = 0
        current_date = start_date
        while current_date <= end_date:
            if self.is_active_on_date(current_date):
                active_days += 1
            current_date += timedelta(days=1)
        return active_days

class BaseDataTypeHandler(ABC):
    """Base data type handler abstract class
    Provides common interface and default implementations for data type processing
    """

    def __init__(self, config: DataTypeConfig):
        """Initialize handler"""
        self.config = config
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")

    @abstractmethod
    def validate_data_specific(self, data: dict[str, Any], symbol: str) -> list[str]:
        """Data type specific validation"""
        pass

    @abstractmethod
    def adjust_gap_for_lifecycle(
        self,
        gap: EnhancedGapInfo,
        lifecycle_info: LifecycleInfo
    ) -> EnhancedGapInfo:
        """Adjust gap based on lifecycle"""
        pass

    @abstractmethod
    def calculate_priority_score(self, gap: EnhancedGapInfo) -> float:
        """Calculate priority score"""
        pass

    def apply_gate_strategy(
        self, gaps: list[EnhancedGapInfo], estimated_time: float, estimated_volume: int
    ) -> tuple[GateDecision, str]:
        """Apply gate strategy"""
        # Apply gate strategy
        if estimated_time > self.config.max_gap_days_block * self.config.minutes_per_day:
            return GateDecision.BLOCK, f"Estimated processing time too long ({estimated_time:.1f} minutes)"
        if estimated_time > self.config.max_gap_days_warning * self.config.minutes_per_day:
            return GateDecision.WARN, f"Estimated processing time long ({estimated_time:.1f} minutes), suggest batch processing"
        return GateDecision.PASS, "Passed gate check"

    def estimate_processing_time(self, gaps: list[EnhancedGapInfo]) -> float:
        """Estimate processing time"""
        total_minutes = 0.0
        for gap in gaps:
            base_time = gap.gap_days * self.config.minutes_per_day
            # Adjust time based on data status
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
        """Estimate data volume"""
        total_mb = 0
        for gap in gaps:
            base_volume = gap.gap_days * self.config.mb_per_day
            # Adjust volume based on data status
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
    """Stock data type handler"""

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
        """Stock data specific validation"""
        errors = []
        # Price continuity check
        if "check_price_continuity" in self.config.special_validation_rules:
            if not self._check_price_continuity(data):
                errors.append(f"Stock {symbol} price data not continuous")
        # Volume consistency validation
        if "validate_volume_consistency" in self.config.special_validation_rules:
            if not self._validate_volume_consistency(data):
                errors.append(f"Stock {symbol} volume data inconsistent")
        # Split adjustment check
        if "check_split_adjustment" in self.config.special_validation_rules:
            if not self._check_split_adjustment(data):
                errors.append(f"Stock {symbol} split adjustment abnormal")
        # Trading status validation
        if "validate_trading_status" in self.config.special_validation_rules:
            if not self._validate_trading_status(data, symbol):
                errors.append(f"Stock {symbol} trading status abnormal")
        return errors

    def adjust_gap_for_lifecycle(
        self,
        gap: EnhancedGapInfo,
        lifecycle_info: LifecycleInfo
    ) -> EnhancedGapInfo:
        """Adjust gap based on stock lifecycle"""
        if not self.config.lifecycle_adjustment_enabled:
            return gap
        try:
            # Parse gap date range
            start_date = gap.start_time.date()
            end_date = gap.end_time.date()
            # Calculate actual days to fill (excluding suspension, pre-listing time)
            active_days = lifecycle_info.get_active_days_in_range(start_date, end_date)
            # Adjust gap days
            gap_days = (end_date - start_date).days + 1
            if active_days < gap_days:
                gap.add_metadata("lifecycle_adjusted", True)
                gap.add_metadata("original_gap_days", gap_days)
                gap.add_metadata("active_days", active_days)
                gap.add_metadata("lifecycle_info", asdict(lifecycle_info))
                # If adjusted gap is small, reduce priority
                if active_days <= self.config.gap_tolerance_days:
                    gap.update_priority_score(0.2)
                    gap.add_metadata("priority_reason", "Gap is small after lifecycle adjustment")
            return gap
        except Exception as e:
            self.logger.warning(f"Stock lifecycle adjustment failed {gap.symbol}: {e}")
            return gap

    def calculate_priority_score(self, gap: EnhancedGapInfo) -> float:
        """Calculate stock gap priority score"""
        base_score = 1.0
        # Score for gap days
        if gap.gap_days > 30:
            base_score += 0.5
        elif gap.gap_days > 10:
            base_score += 0.3
        # Adjustment for data status
        status_scores = {
            EnhancedDataStatus.NO_DATA: 1.0,
            EnhancedDataStatus.ERROR_DATA: 0.9,
            EnhancedDataStatus.PARTIAL_DATA: 0.7,
            EnhancedDataStatus.STALE_DATA: 0.5,
            EnhancedDataStatus.COMPLETE_DATA: 0.1,
        }
        base_score *= status_scores.get(gap.data_status, 1.0)
        # Apply special rule adjustments
        symbol = gap.symbol
        # High volume stocks
        if self._is_high_volume_stock(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "high_volume_stocks", {}).get("multiplier", 1.0)
            base_score *= multiplier
        # Index components
        if self._is_index_component(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "index_components", {}).get("multiplier", 1.0)
            base_score *= multiplier
        # Recently listed stocks
        if self._is_recently_listed(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "recently_listed", {}).get("multiplier", 1.0)
            base_score *= multiplier
        # ST stocks
        if self._is_st_stock(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "st_stocks", {}).get("multiplier", 1.0)
            base_score *= multiplier
        return min(base_score, 3.0)  # Maximum score
    def _check_price_continuity(self, data: dict[str, Any]) -> bool:
        """Check price continuity"""
        # Actual implementation requires more complex logic
        return True

    def _validate_volume_consistency(self, data: dict[str, Any]) -> bool:
        """Validate volume consistency"""
        # Actual implementation requires more complex logic
        return True

    def _check_split_adjustment(self, data: dict[str, Any]) -> bool:
        """Check split adjustment"""
        # Actual implementation requires more complex logic
        return True

    def _validate_trading_status(self, data: dict[str, Any], symbol: str) -> bool:
        """Validate trading status"""
        # Actual implementation requires more complex logic
        return True

    def _is_high_volume_stock(self, symbol: str) -> bool:
        """Check if high volume stock"""
        # Actual implementation requires volume data query
        return False

    def _is_index_component(self, symbol: str) -> bool:
        """Check if index component"""
        # Actual implementation requires index component data query
        return False

    def _is_recently_listed(self, symbol: str) -> bool:
        """Check if recently listed stock"""
        # Actual implementation requires listing date query
        return False

    def _is_st_stock(self, symbol: str) -> bool:
        """Check if ST stock"""
        return "ST" in symbol or "*ST" in symbol

class FundDataTypeHandler(BaseDataTypeHandler):
    """Fund data type handler"""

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
        """Fund data specific validation"""
        errors = []
        # Fund flow consistency validation
        if "validate_fund_flow_consistency" in self.config.special_validation_rules:
            if not self._validate_fund_flow_consistency(data):
                errors.append(f"Stock {symbol} fund flow data inconsistent")
        # Margin data integrity check
        if "check_margin_data_integrity" in self.config.special_validation_rules:
            if not self._check_margin_data_integrity(data):
                errors.append(f"Stock {symbol} margin data incomplete")
        # Block trade logic validation
        if "validate_block_trade_logic" in self.config.special_validation_rules:
            if not self._validate_block_trade_logic(data):
                errors.append(f"Stock {symbol} block trade data logic abnormal")
        # HSGT flow continuity check
        if "check_hsgt_flow_continuity" in self.config.special_validation_rules:
            if not self._check_hsgt_flow_continuity(data):
                errors.append(f"Stock {symbol} HSGT fund flow not continuous")
        return errors

    def adjust_gap_for_lifecycle(
        self,
        gap: EnhancedGapInfo,
        lifecycle_info: LifecycleInfo
    ) -> EnhancedGapInfo:
        """Adjust gap based on fund data lifecycle"""
        if not self.config.lifecycle_adjustment_enabled:
            return gap
        try:
            # Fund data lifecycle adjustment is relatively simple
            # Mainly consider stock trading status
            gap.add_metadata("fund_lifecycle_adjusted", True)
            gap.add_metadata("lifecycle_info", asdict(lifecycle_info))
            # If stock is suspended, reduce fund data priority
            if lifecycle_info.status == "suspended":
                gap.add_metadata("priority_reason", "Fund data priority reduced during stock suspension")
            return gap
        except Exception as e:
            self.logger.warning(f"Fund data lifecycle adjustment failed {gap.symbol}: {e}")
            return gap

    def calculate_priority_score(self, gap: EnhancedGapInfo) -> float:
        """Calculate fund gap priority score"""
        base_score = 0.8  # Fund data priority relatively lower than stock data
        # Score for gap days
        if gap.gap_days > 20:
            base_score += 0.4
        elif gap.gap_days > 7:
            base_score += 0.2
        # Adjustment for data status
        status_scores = {
            EnhancedDataStatus.NO_DATA: 1.0,
            EnhancedDataStatus.ERROR_DATA: 0.9,
            EnhancedDataStatus.PARTIAL_DATA: 0.7,
            EnhancedDataStatus.STALE_DATA: 0.4,
            EnhancedDataStatus.COMPLETE_DATA: 0.1,
        }
        base_score *= status_scores.get(gap.data_status, 1.0)
        # Apply special rule adjustments
        symbol = gap.symbol
        # Main board stocks
        if self._is_main_board_stock(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "main_board_stocks", {}).get("multiplier", 1.0)
            base_score *= multiplier
        # High turnover stocks
        if self._is_high_turnover_stock(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "high_turnover_stocks", {}).get("multiplier", 1.0)
            base_score *= multiplier
        # Institutional favorites
        if self._is_institutional_favorite(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "institutional_favorites", {}).get("multiplier", 1.0)
            base_score *= multiplier
        return min(base_score, 2.5)  # Maximum score
    def _validate_fund_flow_consistency(self, data: dict[str, Any]) -> bool:
        """Validate fund flow consistency"""
        # Actual implementation requires more complex logic
        return True

    def _check_margin_data_integrity(self, data: dict[str, Any]) -> bool:
        """Check margin data integrity"""
        # Actual implementation requires more complex logic
        return True

    def _validate_block_trade_logic(self, data: dict[str, Any]) -> bool:
        """Validate block trade logic"""
        # Actual implementation requires more complex logic
        return True

    def _check_hsgt_flow_continuity(self, data: dict[str, Any]) -> bool:
        """Check HSGT fund flow continuity"""
        # Actual implementation requires more complex logic
        return True

    def _is_main_board_stock(self, symbol: str) -> bool:
        """Check if main board stock"""
        # Actual implementation requires querying main board (600/601/603/605), Shenzhen main board (000/001)
        return symbol.startswith("60") or symbol.startswith("000") or symbol.startswith("001")

    def _is_high_turnover_stock(self, symbol: str) -> bool:
        """Check if high turnover stock"""
        # Actual implementation requires turnover data query
        return False

    def _is_institutional_favorite(self, symbol: str) -> bool:
        """Check if institutional favorite"""
        # Actual implementation requires institutional holding data query
        return False

class IndexDataTypeHandler(BaseDataTypeHandler):
    """Index data type handler"""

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
        """Index data specific validation"""
        errors = []
        # Index calculation validation
        if "validate_index_calculation" in self.config.special_validation_rules:
            if not self._validate_index_calculation(data):
                errors.append(f"Index {symbol} calculation exception")
        # Component consistency check
        if "check_component_consistency" in self.config.special_validation_rules:
            if not self._check_component_consistency(data):
                errors.append(f"Index {symbol} component data inconsistent")
        # Index continuity check
        if "validate_index_continuity" in self.config.special_validation_rules:
            if not self._validate_index_continuity(data):
                errors.append(f"Index {symbol} data not continuous")
        return errors

    def adjust_gap_for_lifecycle(
        self,
        gap: EnhancedGapInfo,
        lifecycle_info: LifecycleInfo
    ) -> EnhancedGapInfo:
        """Index data doesn't need lifecycle adjustment"""
        gap.add_metadata("index_no_lifecycle_adjustment", True)
        return gap

    def calculate_priority_score(self, gap: EnhancedGapInfo) -> float:
        """Calculate index gap priority score"""
        base_score = 0.6  # Index data priority relatively higher than stock data
        # Score for gap days
        if gap.gap_days > 10:
            base_score += 0.3
        elif gap.gap_days > 5:
            base_score += 0.2
        # Adjustment for data status
        status_scores = {
            EnhancedDataStatus.NO_DATA: 1.0,
            EnhancedDataStatus.ERROR_DATA: 0.8,
            EnhancedDataStatus.PARTIAL_DATA: 0.6,
            EnhancedDataStatus.STALE_DATA: 0.3,
            EnhancedDataStatus.COMPLETE_DATA: 0.1,
        }
        base_score *= status_scores.get(gap.data_status, 1.0)
        # Apply special rule adjustments
        symbol = gap.symbol
        # Major indices
        if self._is_major_index(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "major_indices", {}).get("multiplier", 1.0)
            base_score *= multiplier
        # Sector indices
        elif self._is_sector_index(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "sector_indices", {}).get("multiplier", 1.0)
            base_score *= multiplier
        # Custom indices
        elif self._is_custom_index(symbol):
            multiplier = self.config.priority_adjustment_rules.get(
                "custom_indices", {}).get("multiplier", 1.0)
            base_score *= multiplier
        return min(base_score, 2.0)  # Maximum score
    def _validate_index_calculation(self, data: dict[str, Any]) -> bool:
        """Validate index calculation"""
        # Actual implementation requires more complex logic
        return True

    def _check_component_consistency(self, data: dict[str, Any]) -> bool:
        """Check component consistency"""
        # Actual implementation requires more complex logic
        return True

    def _validate_index_continuity(self, data: dict[str, Any]) -> bool:
        """Validate index continuity"""
        # Actual implementation requires more complex logic
        return True

    def _is_major_index(self, symbol: str) -> bool:
        """Check if major index"""
        major_indices = {
            "000001": "Shanghai Composite Index",
            "399001": "Shenzhen Component Index",
            "399006": "ChiNext Index",
            "000300": "CSI 300 Index",
            "000905": "CSI 500 Index",
            "000852": "CSI 1000 Index",
        }
        # Match all possible formats
        base_symbol = symbol.split('.')[0] if '.' in symbol else symbol
        return base_symbol in major_indices

    def _is_sector_index(self, symbol: str) -> bool:
        """Check if sector index"""
        return symbol.startswith("399") and len(symbol) == 6

    def _is_custom_index(self, symbol: str) -> bool:
        """Check if custom index"""
        # Actual implementation requires more complex logic
        return not (self._is_major_index(symbol) or self._is_sector_index(symbol))

class DataTypeSpecificHandler(UnifiedBaseManager):
    """Data type specific handler"""

    def _initialize(self, **kwargs) -> None:
        """Initialize data type specific handler"""
        # Initialize data type handlers
        self.handlers = {
            DataTypeCategory.STOCK: StockDataTypeHandler(),
            DataTypeCategory.FUND_DATA: FundDataTypeHandler(),
            DataTypeCategory.INDEX: IndexDataTypeHandler(),
        }
        # Data type to handler mapping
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
        self.logger.info("Data type specific handler initialized successfully")

    def get_handler(self, data_type: DataType) -> BaseDataTypeHandler | None:
        """Get handler for data type"""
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
        """Validate data with specific rules"""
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
        """Adjust gaps with lifecycle"""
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
        """Calculate priority scores"""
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
        """Apply gate strategies"""
        handler = self.get_handler(data_type)
        if not handler:
            return GateDecision.PASS, "No specific handler, default pass"
        estimated_time = handler.estimate_processing_time(gaps)
        estimated_volume = handler.estimate_data_volume(gaps)
        return handler.apply_gate_strategy(gaps, estimated_time, estimated_volume)

    def get_processing_estimates(
        self,
        data_type: DataType,
        gaps: list[EnhancedGapInfo]
    ) -> dict[str, float | int]:
        """Get processing estimates"""
        handler = self.get_handler(data_type)
        if not handler:
            return {"estimated_time": 0.0, "estimated_volume": 0}
        return {
            "estimated_time": handler.estimate_processing_time(gaps),
            "estimated_volume": handler.estimate_data_volume(gaps),
        }

    def get_config_for_data_type(self, data_type: DataType) -> DataTypeConfig | None:
        """Get configuration for data type"""
        handler = self.get_handler(data_type)
        return handler.config if handler else None

    def get_supported_data_types(self) -> list[DataType]:
        """Get supported data types"""
        return list(self.data_type_mapping.keys())

    def generate_processing_report(
        self, data_type: DataType, gaps: list[EnhancedGapInfo], trace_id: str
    ) -> dict[str, Any]:
        """Generate processing report"""
        handler = self.get_handler(data_type)
        if not handler:
            return {"error": "Unsupported data type"}
        # Calculate statistics
        total_gaps = len(gaps)
        total_days = sum(gap.gap_days for gap in gaps)
        estimated_time = handler.estimate_processing_time(gaps)
        estimated_volume = handler.estimate_data_volume(gaps)
        # Status statistics
        status_stats = {}
        for gap in gaps:
            status = gap.data_status.value
            if status not in status_stats:
                status_stats[status] = {"count": 0, "days": 0}
            status_stats[status]["count"] += 1
            status_stats[status]["days"] += gap.gap_days
        # Apply gate strategy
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
        # Record audit log
        audit_logger.log(
            stage="data_type_specific_processing",
            event="Data type specific processing report generated",
            data={
                "data_type": data_type.value,
                "total_gaps": total_gaps,
                "gate_decision": gate_decision.value,
                "estimated_time": estimated_time,
            },
            trace_id=trace_id,
        )
        return report

# Global instance
_data_type_specific_handler = None

def get_data_type_specific_handler() -> DataTypeSpecificHandler:
    """Get data type specific handler"""
    global _data_type_specific_handler
    if _data_type_specific_handler is None:
        _data_type_specific_handler = DataTypeSpecificHandler()
    return _data_type_specific_handler
