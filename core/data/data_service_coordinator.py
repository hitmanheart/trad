#!/usr/bin/env python3
"""
数据服务协调器

统一的数据服务入口，整合数据验证、缺口分析、完整性检查等功能。
提供一致的数据服务接口，支持多种数据类型的处理。
"""

import logging

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from core.data.data_integrity_service import IntegrityLevel
from core.data.data_validation_framework import DataValidationFramework, ValidationLevel
from core.interfaces import (
    IDataIntegrityService,
    IDataServiceCoordinator,
    IDataValidationFramework,
    IGapAnalysisService,
    IUnifiedDataDownloader,
    OperationType,
)
from services.gap_analysis_service import get_gap_analysis_service
from trad_data.data_type_definitions import DataType, DataType as GapDataType


@dataclass
class DataServiceConfig:
    """数据服务配置"""

    data_type: DataType
    data_dir: Path
    validation_level: ValidationLevel = ValidationLevel.NORMAL
    integrity_level: IntegrityLevel = IntegrityLevel.STANDARD
    enable_cache: bool = True
    cache_ttl: int = 3600  # 缓存过期时间（秒）


@dataclass
class DataServiceResult:
    """数据服务操作结果"""

    success: bool
    data_type: DataType
    operation: str
    result: Dict[str, Any]
    error: Optional[str] = None
    warnings: List[str] = None
    execution_time: Optional[float] = None

    def __post_init__(self):
        if self.warnings is None:
            self.warnings = []


class IDataTypeHandler(ABC):
    """数据类型处理器接口"""

    @abstractmethod
    async def download_data(
        self, symbols: List[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> Dict[str, Any]:
        """下载数据"""
        pass

    @abstractmethod
    def validate_data(self, data_path: str = "") -> Dict[str, Any]:
        """验证数据"""
        pass

    @abstractmethod
    def get_data_gaps(self, symbols: List[str], start_date: datetime, end_date: datetime) -> Dict[str, List[tuple]]:
        """获取数据缺口"""
        pass

    @abstractmethod
    def get_coverage_status(
        self, symbols: List[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> Dict[str, Dict[str, Any]]:
        """获取覆盖状态"""
        pass

    @abstractmethod
    def get_data_summary(self) -> Dict[str, Any]:
        """获取数据概要"""
        pass


class BaseDataTypeHandler(IDataTypeHandler):
    """数据类型处理器基类

    提供通用的数据处理逻辑，减少重复代码。
    """

    def __init__(
        self,
        config: DataServiceConfig = None,
        downloader: "IUnifiedDataDownloader" = None,
        gap_analysis_service: "IGapAnalysisService" = None,
        validation_framework: "IDataValidationFramework" = None,
        integrity_service: "IDataIntegrityService" = None,
    ):
        # 如果没有提供config，使用默认配置
        if config is None:
            from pathlib import Path

            from trad_data.data_type_definitions import DataType

            config = DataServiceConfig(data_type=DataType.STOCK, data_dir=Path("./data"))

        self.config = config
        self.logger = logging.getLogger(f"{__name__}.{config.data_type.value}")

        # 使用依赖注入或回退到硬编码实例化
        if downloader is not None:
            self.downloader = downloader
        else:
            # 回退到硬编码实例化（向后兼容）
            from services.unified_data_downloader import UnifiedDataDownloader

            self.downloader = UnifiedDataDownloader()

        if gap_analysis_service is not None:
            self.gap_analysis_service = gap_analysis_service
        else:
            # 回退到硬编码实例化（向后兼容）
            self.gap_analysis_service = get_gap_analysis_service()

        if validation_framework is not None:
            self.validation_framework = validation_framework
        else:
            # 回退到硬编码实例化（向后兼容）
            self.validation_framework = DataValidationFramework(config.validation_level)

        if integrity_service is not None:
            self.integrity_service = integrity_service
        else:
            # 回退到硬编码实例化（向后兼容）
            from core.data.data_integrity_service import DataIntegrityService

            self.integrity_service = DataIntegrityService()

        self.logger.info(f"{config.data_type.value}数据处理器初始化完成")

    def _convert_validation_result(self, validation_report) -> Dict[str, Any]:
        """转换验证结果为标准格式"""
        return {
            "total_files": validation_report.total_files,
            "passed_files": validation_report.passed_files,
            "warning_files": validation_report.warning_files,
            "error_files": validation_report.error_files,
            "success_rate": validation_report.success_rate,
            "has_errors": validation_report.has_errors,
            "has_warnings": validation_report.has_warnings,
            "is_valid": validation_report.is_valid,
            "quality_score": validation_report.quality_score,
            "issues": [
                {
                    "level": issue.level.value,
                    "category": issue.category,
                    "message": issue.message,
                    "file_path": issue.file_path,
                    "details": issue.details,
                }
                for issue in validation_report.issues
            ],
            "summary": validation_report.summary,
        }

    def _create_error_result(self, error_msg: str) -> Dict[str, Any]:
        """创建错误结果"""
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
                {"level": "error", "category": "validation", "message": error_msg, "file_path": None, "details": None}
            ],
            "summary": {"error": error_msg},
        }

    def _create_empty_coverage_status(self, symbols: List[str], **kwargs) -> Dict[str, Dict[str, Any]]:
        """创建空的覆盖状态结果"""
        base_status = {
            "has_data": False,
            "coverage_days": 0,
            "total_trading_days": 0,
            "coverage_rate": 0.0,
            "first_date": None,
            "last_date": None,
            "gaps_count": 0,
        }

        # 添加额外的字段
        base_status.update(kwargs)

        return {symbol: base_status.copy() for symbol in symbols}


class StockDataTypeHandler(BaseDataTypeHandler):
    """股票数据类型处理器"""

    async def download_data(
        self, symbols: List[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> Dict[str, Any]:
        """下载股票数据"""
        try:
            self.logger.info(f"开始下载股票数据: {len(symbols)} 只股票, {start_date} 到 {end_date}")

            result = await self.downloader.download_stock_data(
                symbols=symbols, start_date=start_date, end_date=end_date, **kwargs
            )

            self.logger.info(f"股票数据下载完成: {result.get('status', 'unknown')}")
            return result

        except Exception as e:
            self.logger.error(f"股票数据下载失败: {e}")
            raise

    def validate_data(self, data_path: str = "") -> Dict[str, Any]:
        """验证股票数据"""
        try:
            target_dir = Path(data_path) if data_path else self.config.data_dir
            self.logger.info(f"开始验证股票数据: {target_dir}")

            validation_report = self.validation_framework.validate_stock_data_directory(target_dir)
            result = self._convert_validation_result(validation_report)

            self.logger.info(f"股票数据验证完成: 成功率 {validation_report.success_rate:.2%}")
            return result

        except Exception as e:
            self.logger.error(f"股票数据验证失败: {e}")
            return self._create_error_result(f"验证过程失败: {str(e)}")

    def get_data_gaps(self, symbols: List[str], start_date: datetime, end_date: datetime) -> Dict[str, List[tuple]]:
        """获取股票数据缺口"""
        try:
            self.logger.info(f"开始分析股票数据缺口: {len(symbols)} 只股票")

            # 使用GapAnalysisService分析缺口
            gap_analysis_result = self.gap_analysis_service.analyze_gaps(
                symbols=symbols, start_date=start_date, end_date=end_date, data_type=GapDataType.STOCK_DAILY
            )

            # 转换为标准格式
            gaps = {}
            if gap_analysis_result.success:
                for symbol in symbols:
                    symbol_gaps = gap_analysis_result.gaps.get(symbol, [])
                    # 转换为元组格式
                    gaps[symbol] = [(gap.start_date, gap.end_date) for gap in symbol_gaps]
            else:
                gaps = {symbol: [] for symbol in symbols}

            total_gaps = sum(len(symbol_gaps) for symbol_gaps in gaps.values())
            self.logger.info(f"股票数据缺口分析完成: 发现 {total_gaps} 个缺口")

            return gaps

        except Exception as e:
            self.logger.error(f"股票数据缺口分析失败: {e}")
            return {symbol: [] for symbol in symbols}

    def get_coverage_status(
        self, symbols: List[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> Dict[str, Dict[str, Any]]:
        """获取股票数据覆盖状态"""
        try:
            self.logger.info(f"开始检查股票数据覆盖状态: {len(symbols)} 只股票")

            coverage_status = {}

            for symbol in symbols:
                try:
                    # 使用GapAnalysisService检查覆盖状态
                    coverage_result = self.gap_analysis_service.analyze_gaps(
                        symbols=[symbol], start_date=start_date, end_date=end_date, data_type=GapDataType.STOCK_DAILY
                    )

                    symbol_coverage = {
                        "has_data": coverage_result.success and len(coverage_result.gaps.get(symbol, [])) == 0,
                        "coverage_days": 0,  # 需要根据实际情况计算
                    }

                    coverage_status[symbol] = {
                        "has_data": symbol_coverage.get("has_data", False),
                        "coverage_days": symbol_coverage.get("coverage_days", 0),
                        "total_trading_days": symbol_coverage.get("total_trading_days", 0),
                        "coverage_rate": symbol_coverage.get("coverage_rate", 0.0),
                        "first_date": symbol_coverage.get("first_date"),
                        "last_date": symbol_coverage.get("last_date"),
                        "gaps_count": len(symbol_coverage.get("gaps", [])),
                    }

                except Exception as e:
                    self.logger.warning(f"检查股票 {symbol} 覆盖状态失败: {e}")
                    coverage_status[symbol] = self._create_empty_coverage_status([symbol])[symbol]

            self.logger.info("股票数据覆盖状态检查完成")
            return coverage_status

        except Exception as e:
            self.logger.error(f"股票数据覆盖状态检查失败: {e}")
            return self._create_empty_coverage_status(symbols)

    def get_data_summary(self) -> Dict[str, Any]:
        """获取股票数据概要信息"""
        try:
            self.logger.info("开始获取股票数据概要")

            if not self.config.data_dir.exists():
                return {
                    "total_files": 0,
                    "total_symbols": 0,
                    "data_size": 0,
                    "latest_date": None,
                    "earliest_date": None,
                    "status": "no_data",
                }

            # 统计CSV文件
            csv_files = list(self.config.data_dir.glob("*.csv"))
            total_files = len(csv_files)
            total_size = sum(f.stat().st_size for f in csv_files if f.exists())
            symbols = [f.stem for f in csv_files]

            summary = {
                "total_files": total_files,
                "total_symbols": len(symbols),
                "data_size": total_size,
                "data_size_mb": round(total_size / (1024 * 1024), 2),
                "latest_date": None,
                "earliest_date": None,
                "status": "available" if total_files > 0 else "empty",
            }

            # 获取日期范围
            if csv_files:
                try:
                    import pandas as pd

                    sample_file = csv_files[0]
                    df = pd.read_csv(sample_file)

                    if "date" in df.columns and not df.empty:
                        df["date"] = pd.to_datetime(df["date"])
                        summary["latest_date"] = df["date"].max().strftime("%Y-%m-%d")
                        summary["earliest_date"] = df["date"].min().strftime("%Y-%m-%d")

                except Exception as e:
                    self.logger.warning(f"获取日期范围失败: {e}")

            self.logger.info(f"股票数据概要获取完成: {total_files} 个文件, {summary['data_size_mb']} MB")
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


class FundDataTypeHandler(BaseDataTypeHandler):
    """资金数据类型处理器"""

    def __init__(self, config: DataServiceConfig):
        super().__init__(config)

        # 支持的资金数据类型
        self.fund_data_types = {
            "moneyflow": "moneyflow",  # 资金流向
            "margin": "margin",  # 融资融券
            "block_trade": "block_trade",  # 大宗交易
            "hsgt_flow": "hsgt_flow",  # 沪深港通资金流向
        }

    async def download_data(
        self, symbols: List[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> Dict[str, Any]:
        """下载资金数据"""
        try:
            fund_types = kwargs.get("fund_types", list(self.fund_data_types.keys()))

            self.logger.info(
                f"开始下载资金数据: {len(symbols)} 只股票, {len(fund_types)} 种类型, {start_date} 到 {end_date}"
            )

            result = await self.downloader.download_fund_data(
                symbols=symbols, start_date=start_date, end_date=end_date, fund_types=fund_types, **kwargs
            )

            self.logger.info(f"资金数据下载完成: {result.get('status', 'unknown')}")
            return result

        except Exception as e:
            self.logger.error(f"资金数据下载失败: {e}")
            raise

    def validate_data(self, data_path: str = "") -> Dict[str, Any]:
        """验证资金数据"""
        try:
            target_dir = Path(data_path) if data_path else self.config.data_dir
            self.logger.info(f"开始验证资金数据: {target_dir}")

            validation_report = self.validation_framework.validate_fund_data_directory(target_dir)
            result = self._convert_validation_result(validation_report)

            self.logger.info(f"资金数据验证完成: 成功率 {validation_report.success_rate:.2%}")
            return result

        except Exception as e:
            self.logger.error(f"资金数据验证失败: {e}")
            return self._create_error_result(f"验证过程失败: {str(e)}")

    def get_data_gaps(self, symbols: List[str], start_date: datetime, end_date: datetime) -> Dict[str, List[tuple]]:
        """获取资金数据缺口"""
        try:
            self.logger.info(f"开始分析资金数据缺口: {len(symbols)} 只股票")

            gap_analysis = self.gap_planner.analyze_fund_gaps(symbols=symbols, start_date=start_date, end_date=end_date)

            # 转换为标准格式
            gaps = {}
            for symbol_plan in gap_analysis:
                symbol = symbol_plan["symbol"]
                symbol_gaps = [(gap["start_date"], gap["end_date"]) for gap in symbol_plan.get("gaps", [])]
                gaps[symbol] = symbol_gaps

            total_gaps = sum(len(symbol_gaps) for symbol_gaps in gaps.values())
            self.logger.info(f"资金数据缺口分析完成: 发现 {total_gaps} 个缺口")

            return gaps

        except Exception as e:
            self.logger.error(f"资金数据缺口分析失败: {e}")
            return {symbol: [] for symbol in symbols}

    def get_coverage_status(
        self, symbols: List[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> Dict[str, Dict[str, Any]]:
        """获取资金数据覆盖状态"""
        try:
            fund_type = kwargs.get("fund_type", "moneyflow")
            self.logger.info(f"开始检查资金数据覆盖状态: {len(symbols)} 只股票, 类型: {fund_type}")

            coverage_status = {}

            for symbol in symbols:
                try:
                    # 使用DataGapPlanner的内部方法检查覆盖状态
                    symbol_coverage = self.gap_planner._get_fund_data_coverage(symbol, start_date, end_date, fund_type)

                    coverage_status[symbol] = {
                        "has_data": symbol_coverage.get("has_data", False),
                        "coverage_days": symbol_coverage.get("coverage_days", 0),
                        "total_trading_days": symbol_coverage.get("total_trading_days", 0),
                        "coverage_rate": symbol_coverage.get("coverage_rate", 0.0),
                        "first_date": symbol_coverage.get("first_date"),
                        "last_date": symbol_coverage.get("last_date"),
                        "gaps_count": len(symbol_coverage.get("gaps", [])),
                        "fund_type": fund_type,
                    }

                except Exception as e:
                    self.logger.warning(f"检查股票 {symbol} 资金数据覆盖状态失败: {e}")
                    coverage_status[symbol] = self._create_empty_coverage_status([symbol], fund_type=fund_type)[symbol]

            self.logger.info("资金数据覆盖状态检查完成")
            return coverage_status

        except Exception as e:
            self.logger.error(f"资金数据覆盖状态检查失败: {e}")
            return self._create_empty_coverage_status(symbols, fund_type=kwargs.get("fund_type", "moneyflow"))

    def get_data_summary(self) -> Dict[str, Any]:
        """获取资金数据概要信息"""
        try:
            self.logger.info("开始获取资金数据概要")

            if not self.config.data_dir.exists():
                return {
                    "total_files": 0,
                    "total_symbols": 0,
                    "data_size": 0,
                    "fund_types": {},
                    "latest_date": None,
                    "earliest_date": None,
                    "status": "no_data",
                }

            summary = {
                "total_files": 0,
                "total_symbols": 0,
                "data_size": 0,
                "data_size_mb": 0,
                "fund_types": {},
                "latest_date": None,
                "earliest_date": None,
                "status": "available",
            }

            # 统计各种资金数据类型
            all_symbols = set()
            total_size = 0

            for fund_type, _ in self.fund_data_types.items():
                type_dir = self.config.data_dir / fund_type
                if type_dir.exists():
                    csv_files = list(type_dir.glob("*.csv"))
                    type_size = sum(f.stat().st_size for f in csv_files if f.exists())
                    type_symbols = [f.stem for f in csv_files]

                    summary["fund_types"][fund_type] = {
                        "files": len(csv_files),
                        "symbols": len(type_symbols),
                        "size": type_size,
                        "size_mb": round(type_size / (1024 * 1024), 2),
                    }

                    all_symbols.update(type_symbols)
                    total_size += type_size
                    summary["total_files"] += len(csv_files)
                else:
                    summary["fund_types"][fund_type] = {"files": 0, "symbols": 0, "size": 0, "size_mb": 0}

            summary["total_symbols"] = len(all_symbols)
            summary["data_size"] = total_size
            summary["data_size_mb"] = round(total_size / (1024 * 1024), 2)

            if summary["total_files"] == 0:
                summary["status"] = "empty"

            # 获取日期范围
            for fund_type in self.fund_data_types.keys():
                type_dir = self.config.data_dir / fund_type
                if type_dir.exists():
                    csv_files = list(type_dir.glob("*.csv"))
                    if csv_files:
                        try:
                            import pandas as pd

                            sample_file = csv_files[0]
                            df = pd.read_csv(sample_file)

                            if "date" in df.columns and not df.empty:
                                df["date"] = pd.to_datetime(df["date"])
                                summary["latest_date"] = df["date"].max().strftime("%Y-%m-%d")
                                summary["earliest_date"] = df["date"].min().strftime("%Y-%m-%d")
                                break

                        except Exception as e:
                            self.logger.warning(f"获取日期范围失败: {e}")

            self.logger.info(
                f"资金数据概要获取完成: {summary['total_files']} 个文件, "
                f"{summary['data_size_mb']} MB, {len(summary['fund_types'])} 种类型"
            )
            return summary

        except Exception as e:
            self.logger.error(f"获取资金数据概要失败: {e}")
            return {
                "total_files": 0,
                "total_symbols": 0,
                "data_size": 0,
                "data_size_mb": 0,
                "fund_types": {},
                "latest_date": None,
                "earliest_date": None,
                "status": "error",
                "error": str(e),
            }

    def get_supported_fund_types(self) -> Dict[str, str]:
        """获取支持的资金数据类型"""
        return self.fund_data_types.copy()


class DataServiceCoordinator(IDataServiceCoordinator):
    """数据服务协调器

    统一的数据服务入口，整合数据验证、缺口分析、完整性检查等功能。
    支持多种数据类型的处理，提供一致的接口。
    """

    def __init__(self):
        self.logger = logging.getLogger(__name__)
        self._handlers: Dict[DataType, IDataTypeHandler] = {}
        self._configs: Dict[DataType, DataServiceConfig] = {}

        # 默认配置 - 使用PathManager统一管理（方案A：最小入侵统一路径）
        from config.path_manager import get_path_manager

        path_manager = get_path_manager()

        self._default_configs = {
            DataType.STOCK: DataServiceConfig(
                data_type=DataType.STOCK, data_dir=path_manager.get_data_dir("raw/stock/daily")
            ),
            DataType.FUND_DATA: DataServiceConfig(
                data_type=DataType.FUND_DATA, data_dir=path_manager.get_data_dir("raw/fund")
            ),
        }

        self.logger.info("数据服务协调器初始化完成")

    def register_data_type(self, data_type: DataType, config: DataServiceConfig, handler_class: type = None) -> None:
        """注册数据类型处理器

        Args:
            data_type: 数据类型
            config: 数据服务配置
            handler_class: 处理器类（可选，默认使用内置处理器）
        """
        try:
            self._configs[data_type] = config

            # 使用指定的处理器类或默认处理器
            if handler_class:
                handler = handler_class(config)
            else:
                # 使用内置处理器
                if data_type == DataType.STOCK:
                    handler = StockDataTypeHandler(config)
                elif data_type == DataType.FUND_DATA:
                    handler = FundDataTypeHandler(config)
                else:
                    raise ValueError(f"不支持的数据类型: {data_type}")

            self._handlers[data_type] = handler
            self.logger.info(f"数据类型 {data_type.value} 注册成功")

        except Exception as e:
            self.logger.error(f"注册数据类型 {data_type.value} 失败: {e}")
            raise

    def _get_handler(self, data_type: DataType) -> IDataTypeHandler:
        """获取数据类型处理器"""
        if data_type not in self._handlers:
            # 尝试使用默认配置自动注册
            if data_type in self._default_configs:
                self.register_data_type(data_type, self._default_configs[data_type])
            else:
                raise ValueError(f"未注册的数据类型: {data_type}")

        return self._handlers[data_type]

    async def download_data(
        self, data_type: DataType, symbols: List[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> DataServiceResult:
        """下载数据

        Args:
            data_type: 数据类型
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            DataServiceResult: 操作结果
        """
        import time

        start_time = time.time()

        try:
            handler = self._get_handler(data_type)
            result = await handler.download_data(symbols, start_date, end_date, **kwargs)

            return DataServiceResult(
                success=True,
                data_type=data_type,
                operation="download_data",
                result=result,
                execution_time=time.time() - start_time,
            )

        except Exception as e:
            self.logger.error(f"下载 {data_type.value} 数据失败: {e}")
            return DataServiceResult(
                success=False,
                data_type=data_type,
                operation="download_data",
                result={},
                error=str(e),
                execution_time=time.time() - start_time,
            )

    def validate_data(self, data_type: DataType, data_path: str = "") -> DataServiceResult:
        """验证数据

        Args:
            data_type: 数据类型
            data_path: 数据路径（可选）

        Returns:
            DataServiceResult: 验证结果
        """
        import time

        start_time = time.time()

        try:
            handler = self._get_handler(data_type)
            result = handler.validate_data(data_path)

            return DataServiceResult(
                success=result.get("is_valid", False),
                data_type=data_type,
                operation="validate_data",
                result=result,
                warnings=[issue["message"] for issue in result.get("issues", []) if issue.get("level") == "warning"],
                execution_time=time.time() - start_time,
            )

        except Exception as e:
            self.logger.error(f"验证 {data_type.value} 数据失败: {e}")
            return DataServiceResult(
                success=False,
                data_type=data_type,
                operation="validate_data",
                result={},
                error=str(e),
                execution_time=time.time() - start_time,
            )

    def get_data_gaps(
        self, data_type: DataType, symbols: List[str], start_date: datetime, end_date: datetime
    ) -> DataServiceResult:
        """获取数据缺口

        Args:
            data_type: 数据类型
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            DataServiceResult: 缺口分析结果
        """
        import time

        start_time = time.time()

        try:
            handler = self._get_handler(data_type)
            gaps = handler.get_data_gaps(symbols, start_date, end_date)

            # 统计缺口信息
            total_gaps = sum(len(symbol_gaps) for symbol_gaps in gaps.values())
            symbols_with_gaps = [symbol for symbol, symbol_gaps in gaps.items() if symbol_gaps]

            result = {
                "gaps": gaps,
                "summary": {
                    "total_symbols": len(symbols),
                    "symbols_with_gaps": len(symbols_with_gaps),
                    "total_gaps": total_gaps,
                    "coverage_rate": (len(symbols) - len(symbols_with_gaps)) / len(symbols) if symbols else 0,
                },
            }

            return DataServiceResult(
                success=True,
                data_type=data_type,
                operation="get_data_gaps",
                result=result,
                execution_time=time.time() - start_time,
            )

        except Exception as e:
            self.logger.error(f"获取 {data_type.value} 数据缺口失败: {e}")
            return DataServiceResult(
                success=False,
                data_type=data_type,
                operation="get_data_gaps",
                result={},
                error=str(e),
                execution_time=time.time() - start_time,
            )

    def get_coverage_status(
        self, data_type: DataType, symbols: List[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> DataServiceResult:
        """获取覆盖状态

        Args:
            data_type: 数据类型
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            DataServiceResult: 覆盖状态结果
        """
        import time

        start_time = time.time()

        try:
            handler = self._get_handler(data_type)
            coverage_status = handler.get_coverage_status(symbols, start_date, end_date, **kwargs)

            # 统计覆盖信息
            symbols_with_data = [symbol for symbol, status in coverage_status.items() if status.get("has_data", False)]
            avg_coverage_rate = (
                sum(status.get("coverage_rate", 0) for status in coverage_status.values()) / len(coverage_status)
                if coverage_status
                else 0
            )

            result = {
                "coverage_status": coverage_status,
                "summary": {
                    "total_symbols": len(symbols),
                    "symbols_with_data": len(symbols_with_data),
                    "data_availability_rate": len(symbols_with_data) / len(symbols) if symbols else 0,
                    "avg_coverage_rate": avg_coverage_rate,
                },
            }

            return DataServiceResult(
                success=True,
                data_type=data_type,
                operation="get_coverage_status",
                result=result,
                execution_time=time.time() - start_time,
            )

        except Exception as e:
            self.logger.error(f"获取 {data_type.value} 覆盖状态失败: {e}")
            return DataServiceResult(
                success=False,
                data_type=data_type,
                operation="get_coverage_status",
                result={},
                error=str(e),
                execution_time=time.time() - start_time,
            )

    def get_data_summary(self, data_type: DataType) -> DataServiceResult:
        """获取数据概要

        Args:
            data_type: 数据类型

        Returns:
            DataServiceResult: 数据概要结果
        """
        import time

        start_time = time.time()

        try:
            handler = self._get_handler(data_type)
            summary = handler.get_data_summary()

            return DataServiceResult(
                success=summary.get("status") != "error",
                data_type=data_type,
                operation="get_data_summary",
                result=summary,
                execution_time=time.time() - start_time,
            )

        except Exception as e:
            self.logger.error(f"获取 {data_type.value} 数据概要失败: {e}")
            return DataServiceResult(
                success=False,
                data_type=data_type,
                operation="get_data_summary",
                result={},
                error=str(e),
                execution_time=time.time() - start_time,
            )

    def get_supported_data_types(self) -> List[DataType]:
        """获取支持的数据类型"""
        return list(self._handlers.keys())

    def get_handler_info(self, data_type: DataType) -> Dict[str, Any]:
        """获取处理器信息"""
        if data_type not in self._handlers:
            return {"registered": False}

        handler = self._handlers[data_type]
        config = self._configs[data_type]

        info = {
            "registered": True,
            "handler_class": handler.__class__.__name__,
            "data_dir": str(config.data_dir),
            "validation_level": config.validation_level.value,
            "integrity_level": config.integrity_level.value,
            "enable_cache": config.enable_cache,
            "cache_ttl": config.cache_ttl,
        }

        # 添加特定处理器的信息
        if isinstance(handler, FundDataTypeHandler):
            info["supported_fund_types"] = handler.get_supported_fund_types()

        return info

    # ========== IDataServiceCoordinator 接口实现 ==========

    def coordinate_data_download_interface(
        self,
        data_types: List[DataType],
        operation_type: OperationType = OperationType.INCREMENTAL,
        dry_run: bool = False,
        trace_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """IDataServiceCoordinator接口实现：协调数据下载

        Args:
            data_types: 数据类型列表
            operation_type: 操作类型
            dry_run: 是否为dry-run模式
            trace_id: 跟踪ID

        Returns:
            协调结果字典
        """
        results = {}

        for data_type in data_types:
            try:
                if data_type in self._handlers:
                    # 使用已注册的处理器
                    # 这里可以根据需要调用具体的下载方法
                    results[data_type.value] = {"status": "ready", "handler_registered": True}
                else:
                    results[data_type.value] = {"status": "no_handler", "handler_registered": False}
            except Exception as e:
                results[data_type.value] = {"status": "error", "error": str(e)}

        return {
            "success": True,
            "operation_type": operation_type.value,
            "dry_run": dry_run,
            "trace_id": trace_id,
            "results": results,
        }

    def validate_data_interface(self, data_types: List[DataType], data_path: Optional[str] = None) -> Dict[str, Any]:
        """IDataServiceCoordinator接口实现：验证数据

        Args:
            data_types: 数据类型列表
            data_path: 数据路径

        Returns:
            验证结果字典
        """
        results = {}

        for data_type in data_types:
            try:
                result = self.validate_data(data_type, data_path or "")
                results[data_type.value] = result
            except Exception as e:
                results[data_type.value] = {"success": False, "error": str(e)}

        return {"success": True, "results": results}

    def get_data_gaps_interface(
        self, data_types: List[DataType], symbols: List[str], start_date: datetime, end_date: datetime
    ) -> Dict[str, Any]:
        """IDataServiceCoordinator接口实现：获取数据缺口

        Args:
            data_types: 数据类型列表
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            数据缺口信息字典
        """
        results = {}

        for data_type in data_types:
            try:
                gaps = self.get_data_gaps(data_type, symbols, start_date, end_date)
                results[data_type.value] = gaps
            except Exception as e:
                results[data_type.value] = {"error": str(e)}

        return {"success": True, "results": results}

    def get_coverage_status_interface(
        self, data_types: List[DataType], symbols: List[str], start_date: datetime, end_date: datetime
    ) -> Dict[str, Any]:
        """IDataServiceCoordinator接口实现：获取覆盖状态

        Args:
            data_types: 数据类型列表
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            覆盖状态信息字典
        """
        results = {}

        for data_type in data_types:
            try:
                status = self.get_coverage_status(data_type, symbols, start_date, end_date)
                results[data_type.value] = status
            except Exception as e:
                results[data_type.value] = {"error": str(e)}

        return {"success": True, "results": results}

    def get_supported_data_types_interface(self) -> List[DataType]:
        """IDataServiceCoordinator接口实现：获取支持的数据类型

        Returns:
            支持的数据类型列表
        """
        return self.get_supported_data_types()

    def register_data_service_interface(self, data_type: DataType, service_config: Dict[str, Any]) -> bool:
        """IDataServiceCoordinator接口实现：注册数据服务

        Args:
            data_type: 数据类型
            service_config: 服务配置

        Returns:
            是否注册成功
        """
        try:
            # 将字典配置转换为DataServiceConfig对象
            from pathlib import Path

            config = DataServiceConfig(
                data_type=data_type,
                data_dir=Path(service_config.get("data_dir", "/app/data/tmp")),
                validation_level=ValidationLevel(service_config.get("validation_level", "normal")),
                integrity_level=IntegrityLevel(service_config.get("integrity_level", "standard")),
                enable_cache=service_config.get("enable_cache", True),
                cache_ttl=service_config.get("cache_ttl", 3600),
            )

            self.register_data_type(data_type, config)
            return True
        except Exception as e:
            self.logger.error(f"注册数据服务失败: {e}")
            return False


# 创建全局实例
data_service_coordinator = DataServiceCoordinator()
