"""
Data Type Specific Handler Module

Provides specialized handlers for different data types with specific validation rules,
gap analysis, and lifecycle management capabilities.
"""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from enum import Enum
from typing import Any

from share.types.data_types import DataType

logger = logging.getLogger(__name__)


class DataTypeCategory(Enum):
    """Data type categories for classification"""

    STOCK = "stock"
    FUND_DATA = "fund_data"
    INDEX = "index"
    MARKET_DATA = "market_data"


@dataclass
class DataTypeConfig:
    """Configuration for data type specific handling"""

    category: DataTypeCategory
    expected_trading_days_per_year: int = 250
    min_symbols_threshold: int = 100
    gap_tolerance_days: int = 5
    max_gap_days_warning: int = 20
    max_gap_days_block: int = 60
    minutes_per_day: float = 0.1
    quality_check_enabled: bool = True


@dataclass
class LifecycleInfo:
    """Lifecycle information for symbols"""

    symbol: str
    list_date: date
    delist_date: date | None = None
    status: str = "active"
    suspend_periods: list[tuple[date, date]] | None = None

    def is_active_on_date(self, check_date: date) -> bool:
        """Check if symbol is active on given date"""
        if check_date < self.list_date:
            return False

        if self.delist_date and check_date > self.delist_date:
            return False

        if self.suspend_periods:
            for start, end in self.suspend_periods:
                if start <= check_date <= end:
                    return False

        return True

    def get_active_days_in_range(self, start_date: date, end_date: date) -> int:
        """Get number of active days in date range"""
        active_days = 0
        current_date = start_date

        while current_date <= end_date:
            if self.is_active_on_date(current_date):
                active_days += 1
            current_date = date(current_date.year, current_date.month, current_date.day + 1)

        return active_days


@dataclass
class EnhancedGapInfo:
    """Enhanced gap information with additional metadata"""

    symbol: str
    start_date: date
    end_date: date
    gap_days: int
    gap_type: str = "data_missing"
    severity: str = "medium"
    lifecycle_info: LifecycleInfo | None = None


class EnhancedDataStatus(Enum):
    """Enhanced data status enumeration"""

    COMPLETE = "complete"
    PARTIAL = "partial"
    MISSING = "missing"
    INVALID = "invalid"


class BaseDataTypeHandler(ABC):
    """Base class for data type specific handlers"""

    def __init__(self, config: DataTypeConfig | None = None):
        self.config = config or DataTypeConfig(category=DataTypeCategory.STOCK)
        self.logger = logging.getLogger(self.__class__.__name__)

    @abstractmethod
    def validate_data(self, data: dict[str, Any], symbol: str) -> list[str]:
        """Validate data for specific data type"""
        pass

    @abstractmethod
    def analyze_gaps(self, symbol: str, start_date: date, end_date: date) -> list[EnhancedGapInfo]:
        """Analyze data gaps for specific symbol and date range"""
        pass

    def get_lifecycle_info(self, symbol: str) -> LifecycleInfo | None:
        """Get lifecycle information for symbol"""
        # Default implementation - should be overridden by subclasses
        return LifecycleInfo(symbol=symbol, list_date=date(2020, 1, 1))


class StockDataTypeHandler(BaseDataTypeHandler):
    """Handler for stock data types"""

    def __init__(self):
        super().__init__(DataTypeConfig(category=DataTypeCategory.STOCK))

    def validate_data(self, data: dict[str, Any], symbol: str) -> list[str]:
        """Validate stock data"""
        errors = []

        # Basic validation
        if not data:
            errors.append("Data is empty")
            return errors

        # Check required fields
        required_fields = ["price", "volume"]
        for field in required_fields:
            if field not in data:
                errors.append(f"Missing required field: {field}")

        # Validate price
        if "price" in data:
            price = data["price"]
            if not isinstance(price, (int, float)) or price <= 0:
                errors.append("Price must be a positive number")

        # Validate volume
        if "volume" in data:
            volume = data["volume"]
            if not isinstance(volume, (int, float)) or volume < 0:
                errors.append("Volume must be non-negative")

        return errors

    def analyze_gaps(self, symbol: str, start_date: date, end_date: date) -> list[EnhancedGapInfo]:
        """Analyze gaps in stock data"""
        # Mock implementation - should be replaced with actual gap analysis
        gaps = []

        # Example gap detection logic
        current_date = start_date
        while current_date < end_date:
            # Mock gap detection - replace with actual logic
            if current_date.weekday() == 0:  # Monday gaps as example
                gap_info = EnhancedGapInfo(
                    symbol=symbol,
                    start_date=current_date,
                    end_date=current_date,
                    gap_days=1,
                    gap_type="weekend_gap",
                    severity="low",
                )
                gaps.append(gap_info)

            # Move to next day
            next_day = current_date.day + 1
            try:
                current_date = date(current_date.year, current_date.month, next_day)
            except ValueError:
                # Handle month overflow
                if current_date.month == 12:
                    current_date = date(current_date.year + 1, 1, 1)
                else:
                    current_date = date(current_date.year, current_date.month + 1, 1)

        return gaps


class FundDataTypeHandler(BaseDataTypeHandler):
    """Handler for fund data types"""

    def __init__(self):
        super().__init__(DataTypeConfig(category=DataTypeCategory.FUND_DATA))

    def validate_data(self, data: dict[str, Any], symbol: str) -> list[str]:
        """Validate fund data"""
        errors = []

        if not data:
            errors.append("Data is empty")
            return errors

        # Fund-specific validation
        required_fields = ["nav", "accumulated_nav"]
        for field in required_fields:
            if field not in data:
                errors.append(f"Missing required field: {field}")

        return errors

    def analyze_gaps(self, symbol: str, start_date: date, end_date: date) -> list[EnhancedGapInfo]:
        """Analyze gaps in fund data"""
        # Mock implementation
        return []


class IndexDataTypeHandler(BaseDataTypeHandler):
    """Handler for index data types"""

    def __init__(self):
        super().__init__(DataTypeConfig(category=DataTypeCategory.INDEX))

    def validate_data(self, data: dict[str, Any], symbol: str) -> list[str]:
        """Validate index data"""
        errors = []

        if not data:
            errors.append("Data is empty")
            return errors

        # Index-specific validation
        required_fields = ["close", "volume"]
        for field in required_fields:
            if field not in data:
                errors.append(f"Missing required field: {field}")

        return errors

    def analyze_gaps(self, symbol: str, start_date: date, end_date: date) -> list[EnhancedGapInfo]:
        """Analyze gaps in index data"""
        # Mock implementation
        return []


class DataTypeSpecificHandler:
    """Main handler that delegates to specific data type handlers"""

    def __init__(self):
        self.handlers = {
            DataType.STOCK_DAILY: StockDataTypeHandler(),
            DataType.STOCK: StockDataTypeHandler(),
            DataType.STOCK_BASIC: StockDataTypeHandler(),
            DataType.STOCK_MINUTE: StockDataTypeHandler(),
            DataType.STOCK_FUNDAMENTAL: StockDataTypeHandler(),
            DataType.STOCK_TECHNICAL: StockDataTypeHandler(),
            DataType.FUND_DATA: FundDataTypeHandler(),
            DataType.INDEX_DAILY: IndexDataTypeHandler(),
        }
        self.logger = logging.getLogger(__name__)

    def get_handler(self, data_type: DataType) -> BaseDataTypeHandler | None:
        """Get handler for specific data type"""
        return self.handlers.get(data_type)

    def validate_data_with_specific_rules(
        self, data_type: DataType, data: dict[str, Any], symbol: str
    ) -> list[str]:
        """Validate data using specific rules for data type"""
        handler = self.get_handler(data_type)
        if handler:
            return handler.validate_data(data, symbol)

        return [f"No handler found for data type: {data_type}"]

    def get_supported_data_types(self) -> list[DataType]:
        """Get list of supported data types"""
        return list(self.handlers.keys())

    def analyze_data_gaps(
        self, data_type: DataType, symbol: str, start_date: date, end_date: date
    ) -> list[EnhancedGapInfo]:
        """Analyze data gaps for specific data type"""
        handler = self.get_handler(data_type)
        if handler:
            return handler.analyze_gaps(symbol, start_date, end_date)

        return []


# Global instance
_data_type_handler = DataTypeSpecificHandler()


def get_data_type_specific_handler() -> DataTypeSpecificHandler:
    """Get global data type specific handler instance"""
    return _data_type_handler
