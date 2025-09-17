#!/usr/bin/env python3
"""
数据服务适配器

为现有的StockDataHandler和FundDataHandler提供向后兼容的适配器，
使其能够逐步迁移到新的DataServiceCoordinator架构。

适配器模式实现：
1. 保持现有接口不变
2. 内部使用DataServiceCoordinator
3. 提供平滑的迁移路径
"""

import logging

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from core.data.data_integrity_service import IntegrityLevel
from core.data.data_service_coordinator import (
    DataServiceConfig,
    DataServiceCoordinator,
    DataType,
    data_service_coordinator,
)
from core.data.data_validation_framework import ValidationLevel


class DataServiceAdapter:
    """数据服务适配器基类

    提供通用的适配器功能，将旧接口适配到新的DataServiceCoordinator。
    """

    def __init__(
        self,
        data_type: DataType,
        data_dir: Path,
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        integrity_level: IntegrityLevel = IntegrityLevel.STANDARD,
    ):
        self.data_type = data_type
        self.data_dir = data_dir
        self.logger = logging.getLogger(f"{__name__}.{data_type.value}")

        # 创建配置并注册到协调器
        config = DataServiceConfig(
            data_type=data_type, data_dir=data_dir, validation_level=validation_level, integrity_level=integrity_level
        )

        # 使用全局协调器实例
        self.coordinator = data_service_coordinator

        # 确保数据类型已注册
        if data_type not in self.coordinator.get_supported_data_types():
            self.coordinator.register_data_type(data_type, config)

        self.logger.info(f"{data_type.value}数据服务适配器初始化完成")

    async def download_data(
        self, symbols: List[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> Dict[str, Any]:
        """下载数据 - 适配器方法"""
        try:
            result = await self.coordinator.download_data(self.data_type, symbols, start_date, end_date, **kwargs)

            if result.success:
                return result.result
            else:
                # 保持向后兼容的错误处理
                raise Exception(result.error or "下载失败")

        except Exception as e:
            self.logger.error(f"下载{self.data_type.value}数据失败: {e}")
            raise

    def validate_data(self, data_path: str = "") -> Dict[str, Any]:
        """验证数据 - 适配器方法"""
        try:
            result = self.coordinator.validate_data(self.data_type, data_path)
            return result.result

        except Exception as e:
            self.logger.error(f"验证{self.data_type.value}数据失败: {e}")
            # 返回兼容的错误格式
            return {
                "total_files": 0,
                "passed_files": 0,
                "warning_files": 0,
                "error_files": 0,
                "success_rate": 0.0,
                "has_errors": True,
                "has_warnings": False,
                "is_valid": False,
                "quality_score": 0.0,
                "issues": [
                    {"level": "error", "category": "validation", "message": str(e), "file_path": None, "details": None}
                ],
                "summary": {"error": str(e)},
            }

    def get_data_gaps(self, symbols: List[str], start_date: datetime, end_date: datetime) -> List[Dict[str, Any]]:
        """获取数据缺口 - 适配器方法（转换为旧格式）"""
        try:
            result = self.coordinator.get_data_gaps(self.data_type, symbols, start_date, end_date)

            if result.success:
                # 转换为旧的格式：List[Dict] 而不是 Dict[str, List[tuple]]
                gaps_dict = result.result["gaps"]
                gap_plans = []

                for symbol, gaps in gaps_dict.items():
                    gap_plan = {"symbol": symbol, "gaps": [{"start_date": gap[0], "end_date": gap[1]} for gap in gaps]}
                    gap_plans.append(gap_plan)

                return gap_plans
            else:
                # 返回空的缺口计划
                return [{"symbol": symbol, "gaps": []} for symbol in symbols]

        except Exception as e:
            self.logger.error(f"获取{self.data_type.value}数据缺口失败: {e}")
            return [{"symbol": symbol, "gaps": []} for symbol in symbols]

    def get_coverage_status(
        self, symbols: List[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> Dict[str, Dict[str, Any]]:
        """获取覆盖状态 - 适配器方法"""
        try:
            result = self.coordinator.get_coverage_status(self.data_type, symbols, start_date, end_date, **kwargs)

            if result.success:
                return result.result["coverage_status"]
            else:
                # 返回空的覆盖状态
                return {
                    symbol: {
                        "has_data": False,
                        "coverage_days": 0,
                        "total_trading_days": 0,
                        "coverage_rate": 0.0,
                        "first_date": None,
                        "last_date": None,
                        "gaps_count": 0,
                    }
                    for symbol in symbols
                }

        except Exception as e:
            self.logger.error(f"获取{self.data_type.value}覆盖状态失败: {e}")
            return {
                symbol: {
                    "has_data": False,
                    "coverage_days": 0,
                    "total_trading_days": 0,
                    "coverage_rate": 0.0,
                    "first_date": None,
                    "last_date": None,
                    "gaps_count": 0,
                }
                for symbol in symbols
            }

    def get_data_summary(self) -> Dict[str, Any]:
        """获取数据概要 - 适配器方法"""
        try:
            result = self.coordinator.get_data_summary(self.data_type)
            return result.result

        except Exception as e:
            self.logger.error(f"获取{self.data_type.value}数据概要失败: {e}")
            return {
                "total_files": 0,
                "total_symbols": 0,
                "data_size": 0,
                "data_size_mb": 0,
                "latest_date": None,
                "earliest_date": None,
                "status": "error",
                "error": str(e),
            }


class StockDataServiceAdapter(DataServiceAdapter):
    """股票数据服务适配器

    为StockDataHandler提供向后兼容的接口适配。
    """

    def __init__(
        self,
        data_dir: Path = None,
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        integrity_level: IntegrityLevel = IntegrityLevel.STANDARD,
    ):
        # 使用PathManager统一管理路径或传入路径（方案A：最小入侵统一路径）
        if data_dir is None:
            from config.path_manager import get_path_manager

            path_manager = get_path_manager()
            data_dir = path_manager.get_data_dir("raw/stock/daily")

        super().__init__(
            data_type=DataType.STOCK,
            data_dir=data_dir,
            validation_level=validation_level,
            integrity_level=integrity_level,
        )

    async def download_stock_data(
        self, symbols: List[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> Dict[str, Any]:
        """下载股票数据 - 保持原有方法名"""
        return await self.download_data(symbols, start_date, end_date, **kwargs)

    def validate_stock_data(self, data_path: str = "") -> Dict[str, Any]:
        """验证股票数据 - 保持原有方法名"""
        return self.validate_data(data_path)

    def analyze_stock_gaps(self, symbols: List[str], start_date: datetime, end_date: datetime) -> List[Dict[str, Any]]:
        """分析股票数据缺口 - 保持原有方法名"""
        return self.get_data_gaps(symbols, start_date, end_date)

    def get_stock_coverage_status(
        self, symbols: List[str], start_date: datetime, end_date: datetime
    ) -> Dict[str, Dict[str, Any]]:
        """获取股票覆盖状态 - 保持原有方法名"""
        return self.get_coverage_status(symbols, start_date, end_date)

    def get_stock_data_summary(self) -> Dict[str, Any]:
        """获取股票数据概要 - 保持原有方法名"""
        return self.get_data_summary()


class FundDataServiceAdapter(DataServiceAdapter):
    """资金数据服务适配器

    为FundDataHandler提供向后兼容的接口适配。
    """

    def __init__(
        self,
        data_dir: Path = None,
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        integrity_level: IntegrityLevel = IntegrityLevel.STANDARD,
    ):
        # 使用PathManager统一管理路径或传入路径（方案A：最小入侵统一路径）
        if data_dir is None:
            from config.path_manager import get_path_manager

            path_manager = get_path_manager()
            data_dir = path_manager.get_data_dir("raw/fund")

        super().__init__(
            data_type=DataType.FUND_DATA,
            data_dir=data_dir,
            validation_level=validation_level,
            integrity_level=integrity_level,
        )

    async def download_fund_data(
        self, symbols: List[str], start_date: datetime, end_date: datetime, fund_types: List[str] = None, **kwargs
    ) -> Dict[str, Any]:
        """下载资金数据 - 保持原有方法名"""
        if fund_types:
            kwargs["fund_types"] = fund_types
        return await self.download_data(symbols, start_date, end_date, **kwargs)

    def validate_fund_data(self, data_path: str = "") -> Dict[str, Any]:
        """验证资金数据 - 保持原有方法名"""
        return self.validate_data(data_path)

    def analyze_fund_gaps(self, symbols: List[str], start_date: datetime, end_date: datetime) -> List[Dict[str, Any]]:
        """分析资金数据缺口 - 保持原有方法名"""
        return self.get_data_gaps(symbols, start_date, end_date)

    def get_fund_coverage_status(
        self, symbols: List[str], start_date: datetime, end_date: datetime, fund_type: str = "moneyflow"
    ) -> Dict[str, Dict[str, Any]]:
        """获取资金覆盖状态 - 保持原有方法名"""
        return self.get_coverage_status(symbols, start_date, end_date, fund_type=fund_type)

    def get_fund_data_summary(self) -> Dict[str, Any]:
        """获取资金数据概要 - 保持原有方法名"""
        return self.get_data_summary()

    def get_supported_fund_types(self) -> Dict[str, str]:
        """获取支持的资金数据类型"""
        try:
            # 获取处理器信息
            handler_info = self.coordinator.get_handler_info(DataType.FUND_DATA)

            if handler_info.get("registered") and "supported_fund_types" in handler_info:
                return handler_info["supported_fund_types"]
            else:
                # 返回默认支持的类型
                return {
                    "moneyflow": "moneyflow",
                    "margin": "margin",
                    "block_trade": "block_trade",
                    "hsgt_flow": "hsgt_flow",
                }

        except Exception as e:
            self.logger.error(f"获取支持的资金数据类型失败: {e}")
            return {
                "moneyflow": "moneyflow",
                "margin": "margin",
                "block_trade": "block_trade",
                "hsgt_flow": "hsgt_flow",
            }


class LegacyDataHandlerFactory:
    """遗留数据处理器工厂

    提供创建适配器实例的工厂方法，便于现有代码迁移。
    """

    @staticmethod
    def create_stock_handler(
        data_dir: Path = None, validation_level: ValidationLevel = ValidationLevel.NORMAL
    ) -> StockDataServiceAdapter:
        """创建股票数据处理器适配器"""
        return StockDataServiceAdapter(data_dir, validation_level)

    @staticmethod
    def create_fund_handler(
        data_dir: Path = None, validation_level: ValidationLevel = ValidationLevel.NORMAL
    ) -> FundDataServiceAdapter:
        """创建资金数据处理器适配器"""
        return FundDataServiceAdapter(data_dir, validation_level)

    @staticmethod
    def get_coordinator() -> DataServiceCoordinator:
        """获取全局数据服务协调器实例"""
        return data_service_coordinator


# 为了向后兼容，提供全局实例
stock_data_adapter = None
fund_data_adapter = None


def get_stock_data_adapter(data_dir: Path = None) -> StockDataServiceAdapter:
    """获取股票数据适配器实例（单例模式）"""
    global stock_data_adapter
    if stock_data_adapter is None or (data_dir and stock_data_adapter.data_dir != data_dir):
        stock_data_adapter = StockDataServiceAdapter(data_dir)
    return stock_data_adapter


def get_fund_data_adapter(data_dir: Path = None) -> FundDataServiceAdapter:
    """获取资金数据适配器实例（单例模式）"""
    global fund_data_adapter
    if fund_data_adapter is None or (data_dir and fund_data_adapter.data_dir != data_dir):
        fund_data_adapter = FundDataServiceAdapter(data_dir)
    return fund_data_adapter


# 迁移指南注释
"""
迁移指南：

1. 现有代码迁移步骤：

   # 旧代码
   from services.handlers.stock_data_handler import StockDataHandler
   handler = StockDataHandler(config_manager, calendar_provider)

   # 新代码（使用适配器）
   from core.data.data_service_adapter import get_stock_data_adapter
   handler = get_stock_data_adapter(data_dir)

   # 或者直接使用协调器
   from core.data.data_service_coordinator import data_service_coordinator
   result = await data_service_coordinator.download_data(DataType.STOCK, symbols, start_date, end_date)

2. 接口兼容性：
   - 所有原有方法名保持不变
   - 参数和返回值格式保持兼容
   - 错误处理方式保持一致

3. 性能优化：
   - 统一的缓存机制
   - 减少重复的组件初始化
   - 更好的资源管理

4. 逐步迁移：
   - 第一阶段：使用适配器替换现有Handler
   - 第二阶段：直接使用DataServiceCoordinator
   - 第三阶段：移除适配器和旧Handler
"""
