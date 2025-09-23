#!/usr/bin/env python3
"""
迁移后的股票数据处理器

使用DataServiceCoordinator重构的股票数据处理器, 保持向后兼容的接口.
这是从旧StockDataHandler到新架构的过渡版本.
"""

import logging
from datetime import datetime
from typing import Any

from core.data.data_integrity_service import IntegrityLevel
from core.data.data_service_adapter import StockDataServiceAdapter
from infra.persistence.data_validation_framework import ValidationLevel


class MigratedStockDataHandler:
    """迁移后的股票数据处理器

    使用DataServiceCoordinator架构重构, 但保持与原StockDataHandler相同的接口.
    这是一个过渡版本, 用于逐步迁移现有代码.
    """

    def __init__(
        self,
        validation_level: ValidationLevel = ValidationLevel.NORMAL,
        integrity_level: IntegrityLevel = IntegrityLevel.STANDARD,
    ):
        """初始化迁移后的股票数据处理器

        Args:
            validation_level: 数据验证级别
            integrity_level: 数据完整性级别
        """
        self.logger = logging.getLogger(__name__)

        # 使用适配器替代原有的组件
        self.adapter = StockDataServiceAdapter(
            validation_level=validation_level, integrity_level=integrity_level
        )

        # 保持与原版本相同的属性名, 便于兼容
        self.stock_data_dir = self.adapter.data_dir

        self.logger.info("迁移后的股票数据处理器初始化完成")

    async def download_data(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, Any]:
        """下载股票数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            Dict[str, Any]: 下载结果
        """
        try:
            self.logger.info(f"开始下载股票数据: {len(symbols)} 只股票, {start_date} 到 {end_date}")

            # 使用适配器的下载方法
            result = await self.adapter.download_data(symbols, start_date, end_date, **kwargs)

            self.logger.info(f"股票数据下载完成: {result.get('status', 'unknown')}")
            return result

        except Exception as e:
            self.logger.error(f"股票数据下载失败: {e}")
            raise

    def validate_data(self, data_path: str = "") -> dict[str, Any]:
        """验证股票数据

        Args:
            data_path: 数据路径（可选, 默认使用配置的路径）

        Returns:
            Dict[str, Any]: 验证结果
        """
        try:
            self.logger.info(f"开始验证股票数据: {data_path or self.stock_data_dir}")

            # 使用适配器的验证方法
            result = self.adapter.validate_data(data_path)

            self.logger.info(f"股票数据验证完成: 成功率 {result.get('success_rate', 0):.2%}")
            return result

        except Exception as e:
            self.logger.error(f"股票数据验证失败: {e}")
            # 返回与原版本兼容的错误格式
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
                    {
                        "level": "error",
                        "category": "validation",
                        "message": f"验证过程失败: {str(e)}",
                        "file_path": None,
                        "details": None,
                    }
                ],
                "summary": {"error": str(e)},
            }

    def get_data_gaps(
        self, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, list[tuple]]:
        """获取股票数据缺口

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            Dict[str, List[tuple]]: 每个股票的缺口列表 (start_date, end_date)
        """
        try:
            self.logger.info(f"开始分析股票数据缺口: {len(symbols)} 只股票")

            # 使用适配器获取缺口, 然后转换格式
            gap_plans = self.adapter.get_data_gaps(symbols, start_date, end_date)

            # 转换为原版本的格式
            gaps = {}
            for gap_plan in gap_plans:
                symbol = gap_plan["symbol"]
                symbol_gaps = []

                for gap in gap_plan.get("gaps", []):
                    symbol_gaps.append((gap["start_date"], gap["end_date"]))

                gaps[symbol] = symbol_gaps

            total_gaps = sum(len(symbol_gaps) for symbol_gaps in gaps.values())
            self.logger.info(f"股票数据缺口分析完成: 发现 {total_gaps} 个缺口")

            return gaps

        except Exception as e:
            self.logger.error(f"股票数据缺口分析失败: {e}")
            # 返回空缺口, 表示无法分析
            return {symbol: [] for symbol in symbols}

    def get_coverage_status(
        self, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, dict[str, Any]]:
        """获取股票数据覆盖状态

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            Dict[str, Dict[str, Any]]: 每个股票的覆盖状态
        """
        try:
            self.logger.info(f"开始检查股票数据覆盖状态: {len(symbols)} 只股票")

            # 使用适配器的覆盖状态检查方法
            coverage_status = self.adapter.get_coverage_status(symbols, start_date, end_date)

            self.logger.info("股票数据覆盖状态检查完成")
            return coverage_status

        except Exception as e:
            self.logger.error(f"股票数据覆盖状态检查失败: {e}")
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

    def get_data_summary(self) -> dict[str, Any]:
        """获取股票数据概要信息

        Returns:
            Dict[str, Any]: 数据概要
        """
        try:
            self.logger.info("开始获取股票数据概要")

            # 使用适配器的数据概要方法
            summary = self.adapter.get_data_summary()

            self.logger.info(
                f"股票数据概要获取完成: {summary.get('total_files', 0)} 个文件, "
                f"{summary.get('data_size_mb', 0)} MB"
            )
            return summary

        except Exception as e:
            self.logger.error(f"获取股票数据概要失败: {e}")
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

    # 为了完全兼容, 提供原版本的别名方法
    async def download_stock_data(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, Any]:
        """下载股票数据 - 别名方法, 保持向后兼容"""
        return await self.download_data(symbols, start_date, end_date, **kwargs)

    def validate_stock_data(self, data_path: str = "") -> dict[str, Any]:
        """验证股票数据 - 别名方法, 保持向后兼容"""
        return self.validate_data(data_path)

    def analyze_stock_gaps(
        self, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, list[tuple]]:
        """分析股票数据缺口 - 别名方法, 保持向后兼容"""
        return self.get_data_gaps(symbols, start_date, end_date)

    def get_stock_coverage_status(
        self, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, dict[str, Any]]:
        """获取股票覆盖状态 - 别名方法, 保持向后兼容"""
        return self.get_coverage_status(symbols, start_date, end_date)

    def get_stock_data_summary(self) -> dict[str, Any]:
        """获取股票数据概要 - 别名方法, 保持向后兼容"""
        return self.get_data_summary()

    # 提供访问底层组件的方法, 便于高级用户使用
    def get_adapter(self) -> StockDataServiceAdapter:
        """获取底层的数据服务适配器

        Returns:
            StockDataServiceAdapter: 数据服务适配器实例
        """
        return self.adapter

    def get_coordinator(self):
        """获取底层的数据服务协调器

        Returns:
            DataServiceCoordinator: 数据服务协调器实例
        """
        return self.adapter.coordinator


# 为了便于迁移, 提供工厂函数
def create_migrated_stock_handler(
    validation_level: ValidationLevel = ValidationLevel.NORMAL,
    integrity_level: IntegrityLevel = IntegrityLevel.STANDARD,
) -> MigratedStockDataHandler:
    """创建迁移后的股票数据处理器

    Args:
        validation_level: 数据验证级别
        integrity_level: 数据完整性级别

    Returns:
        MigratedStockDataHandler: 迁移后的股票数据处理器实例
    """
    return MigratedStockDataHandler(validation_level, integrity_level)


# 迁移指南注释
"""
迁移指南:

1. 替换现有的StockDataHandler:

   # 旧代码
   from core.services.handlers.stock_data_handler import StockDataHandler
   handler = StockDataHandler()

   # 迁移代码
   from core.services.handlers.migrated_stock_data_handler import MigratedStockDataHandler
   handler = MigratedStockDataHandler()

   # 或者使用工厂函数
   from core.services.handlers.migrated_stock_data_handler import create_migrated_stock_handler
   handler = create_migrated_stock_handler()

2. 接口完全兼容:
   - 所有原有方法保持不变
   - 参数和返回值格式完全一致
   - 错误处理方式保持一致

3. 性能提升:
   - 统一的缓存机制
   - 更好的资管理
   - 减少重复的组件初始化

4. 扩展功能:
   - 通过get_adapter()访问更多功能
   - 通过get_coordinator()访问底层协调器
   - 支持更灵活的配置选项

5. 逐步迁移策略:
   - 第一阶段: 使用MigratedStockDataHandler替换StockDataHandler
   - 第二阶段: 逐步使用适配器的新功能
   - 第三阶段: 直接使用DataServiceCoordinator
   - 第四阶段: 移除旧的Handler类
"""
