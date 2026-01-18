#!/usr/bin/env python3
"""资金数据处理模块"""

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from share.interfaces.i_validation_framework import IValidationFramework
from share.types import DataType as GapDataType
from zservices.data.data_download_service_impl import UnifiedDataDownloadService
from zservices.data.gap_analysis_service import GapAnalysisService


class FundDataHandler:
    """资金数据处理类
    负责资金数据的下载、验证、缺口分析和覆盖状态检查
    """

    def __init__(self, download_service: UnifiedDataDownloadService | None = None, gap_analysis_service: GapAnalysisService | None = None):
        """初始化资金数据处理器"""
        self.logger = logging.getLogger(__name__)

        # 初始化依赖组件
        self.download_service = download_service or UnifiedDataDownloadService()
        self.gap_analysis_service = gap_analysis_service or GapAnalysisService()
        # 验证框架将通过依赖注入获取
        self.validation_framework: IValidationFramework | None = None

        # 数据目录配置
        self.fund_data_dir = Path("/app/trad_data/unified/raw/fund")

        # 资金数据类型映射
        self.fund_data_types = {
            "moneyflow": "moneyflow",  # 资金流向
            "margin": "margin",  # 融资融券
            "block_trade": "block_trade",  # 大宗交易
            "dragon_tiger_list": "dragon_tiger_list",  # 龙虎榜数据
            "enhanced_money_flow": "enhanced_money_flow",  # 增强资金流数据
            "institutional_flow": "institutional_flow",  # 机构资金流
        }

        self.logger.info("资金数据处理器初始化完成")

    async def download_data(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, Any]:
        """下载资金数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数，包含fund_types (资金数据类型列表)

        Returns:
            Dict[str, Any]: 下载结果
        """
        try:
            # 获取需要下载的资金数据类型
            fund_types = kwargs.pop("fund_types", list(self.fund_data_types.keys()))
            if "hsgt_flow" in fund_types:
                raise ValueError("fund_type 'hsgt_flow' has been discontinued and removed")

            self.logger.info(
                f"开始下载资金数据: {len(symbols)} 只股票, {len(fund_types)} 种类型 "
                f"{start_date} 至 {end_date}"
            )

            # 使用适配器的资金数据下载接口
            result = await self.download_service.download_fund_data(
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                fund_types=fund_types,
                **kwargs,
            )

            # 兼容性处理：适配器返回success/message 时转换为 status 字段
            if "success" not in result:
                result["success"] = result.get("status") == "completed"
            if "status" not in result:
                result["status"] = "completed" if result.get("success") else "failed"

            self.logger.info(f"资金数据下载完成: {result.get('status', 'unknown')}")
            return result

        except Exception as e:
            self.logger.error(f"资金数据下载失败: {e}")
            raise

    def validate_data(self, data_path: str = "") -> dict[str, Any]:
        """验证资金数据

        Args:
            data_path: 数据路径 (可选，默认使用配置的路径)

        Returns:
            Dict[str, Any]: 验证结果
        """
        try:
            # 使用配置的数据目录或指定路径
            target_dir = Path(data_path) if data_path else self.fund_data_dir
            self.logger.info(f"开始验证资金数据: {target_dir}")

            # 使用统一验证服务
            from zservices.validation.validation_service_factory import validation_service_factory
            validation_service = validation_service_factory.create_default_service()
            result = validation_service.validate_directory(str(target_dir), "fund")

            # 转换为字典格式
            result_dict = {
                "total_files": result.total_files,
                "passed_files": result.passed_files,
                "warning_files": result.warning_files,
                "error_files": result.error_files,
                "success_rate": result.success_rate,
                "has_errors": result.has_errors,
                "has_warnings": result.has_warnings,
                "is_valid": result.is_valid,
                "quality_score": result.quality_score,
                "issues": [
                    {
                        "level": issue.level.value,
                        "category": issue.category,
                        "message": issue.message,
                        "file_path": issue.file_path,
                        "details": issue.details,
                    }
                    for issue in result.issues
                ],
                "summary": result.summary,
            }

            self.logger.info(f"资金数据验证完成: 成功率 {result.success_rate:.2%}")
            return result_dict

        except Exception as e:
            self.logger.error(f"资金数据验证失败: {e}")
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
        """获取资金数据缺口

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            Dict[str, List[tuple]]: 每只股票的缺口列表(start_date, end_date)
        """
        try:
            self.logger.info(f"开始分析资金数据缺口: {len(symbols)} 只股票")

            # 使用GapAnalysisService分析资金数据缺口
            gap_result = self.gap_analysis_service.analyze_gaps(
                symbols=symbols, data_type=GapDataType.FUND_DATA
            )

            # 转换为标准格式
            gaps: dict[str, list[tuple[str, str]]] = {}
            for gap in gap_result.gaps:
                symbol = gap.symbol
                if symbol not in gaps:
                    gaps[symbol] = []
                # GapInfo对象直接使用属性
                if gap.start_date and gap.end_date:
                    gaps[symbol].append((gap.start_date, gap.end_date))

            total_gaps = sum(len(symbol_gaps) for symbol_gaps in gaps.values())
            self.logger.info(f"资金数据缺口分析完成: 发现 {total_gaps} 个缺口")
            return gaps

        except Exception as e:
            self.logger.error(f"资金数据缺口分析失败: {e}")
            # 返回空缺口表示无法分析
            return {symbol: [] for symbol in symbols}

    def get_coverage_status(
        self,
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        fund_type: str = "moneyflow",
    ) -> dict[str, dict[str, Any]]:
        """获取资金数据覆盖状态

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            fund_type: 资金数据类型

        Returns:
            Dict[str, Dict[str, Any]]: 每只股票的覆盖状态
        """
        try:
            self.logger.info(f"开始获取资金数据覆盖状态: {len(symbols)} 只股票, 类型 {fund_type}")

            coverage_status: dict[str, dict[str, Any]] = {}
            for symbol in symbols:
                try:
                    # 使用GapAnalysisService获取覆盖状态
                    gap_result = self.gap_analysis_service.analyze_gaps(
                        symbols=[symbol], data_type=GapDataType.FUND_DATA
                    )

                    # 从缺口分析结果计算覆盖状态
                    symbol_gaps = [gap for gap in gap_result.gaps if gap.symbol == symbol]
                    has_data = len(symbol_gaps) == 0  # 无缺口表示有实际的数据
                    symbol_coverage = {
                        "has_data": has_data,
                        "coverage_days": 0,  # 需要从实际数据计算
                        "total_trading_days": 0,  # 需要从交易日历计算
                        "coverage_rate": 1.0 if has_data else 0.0,
                        "first_date": None,  # 需要从实际数据获取
                        "last_date": None,  # 需要从实际数据获取
                        "gaps": symbol_gaps,
                    }

                    coverage_status[symbol] = {
                        "has_data": symbol_coverage.get("has_data", False),
                        "coverage_days": symbol_coverage.get("coverage_days", 0),
                        "total_trading_days": symbol_coverage.get("total_trading_days", 0),
                        "coverage_rate": symbol_coverage.get("coverage_rate", 0.0),
                        "first_date": symbol_coverage.get("first_date"),
                        "last_date": symbol_coverage.get("last_date"),
                        "gaps_count": len(symbol_gaps),
                        "fund_type": fund_type,
                    }

                except Exception as e:
                    self.logger.warning(f"获取股票 {symbol} 资金数据覆盖状态失败: {e}")
                    coverage_status[symbol] = {
                        "has_data": False,
                        "coverage_days": 0,
                        "total_trading_days": 0,
                        "coverage_rate": 0.0,
                        "first_date": None,
                        "last_date": None,
                        "gaps_count": 0,
                        "fund_type": fund_type,
                    }

            self.logger.info("资金数据覆盖状态获取完成")
            return coverage_status

        except Exception as e:
            self.logger.error(f"资金数据覆盖状态获取失败: {e}")
            return {
                symbol: {
                    "has_data": False,
                    "coverage_days": 0,
                    "total_trading_days": 0,
                    "coverage_rate": 0.0,
                    "first_date": None,
                    "last_date": None,
                    "gaps_count": 0,
                    "fund_type": fund_type,
                }
                for symbol in symbols
            }

    def get_data_summary(self) -> dict[str, Any]:
        """获取资金数据概要信息

        Returns:
            Dict[str, Any]: 数据概要
        """
        try:
            self.logger.info("开始获取资金数据概要")

            # 检查数据目录
            if not self.fund_data_dir.exists():
                return {
                    "total_files": 0,
                    "total_symbols": 0,
                    "data_size": 0,
                    "fund_types": {},
                    "latest_date": None,
                    "earliest_date": None,
                    "status": "no_data",
                }

            fund_types_summary: dict[str, dict[str, Any]] = {}
            summary: dict[str, Any] = {
                "total_files": 0,
                "total_symbols": 0,
                "data_size": 0,
                "data_size_mb": 0,
                "fund_types": fund_types_summary,
                "latest_date": None,
                "earliest_date": None,
                "status": "available",
            }

            # 统计各资金数据类型
            all_symbols: set[str] = set()
            total_size = 0
            total_files = 0

            for fund_type, _ in self.fund_data_types.items():
                type_dir = self.fund_data_dir / fund_type
                if type_dir.exists():
                    csv_files = list(type_dir.glob("*.csv"))
                    type_size = sum(f.stat().st_size for f in csv_files if f.exists())
                    type_symbols = [f.stem for f in csv_files]

                    fund_types_summary[fund_type] = {
                        "files": len(csv_files),
                        "symbols": len(type_symbols),
                        "size": type_size,
                        "size_mb": round(type_size / (1024 * 1024), 2),
                    }

                    all_symbols.update(type_symbols)
                    total_size += type_size
                    total_files += len(csv_files)
                else:
                    fund_types_summary[fund_type] = {
                        "files": 0,
                        "symbols": 0,
                        "size": 0,
                        "size_mb": 0,
                    }

            summary["total_files"] = total_files
            summary["total_symbols"] = len(all_symbols)
            summary["data_size"] = total_size
            summary["data_size_mb"] = round(total_size / (1024 * 1024), 2)

            # 如果没有数据文件
            if total_files == 0:
                summary["status"] = "empty"

            # 尝试获取日期范围（从第一个有数据的类型开始）
            for fund_type in self.fund_data_types.keys():
                type_dir = self.fund_data_dir / fund_type
                if type_dir.exists():
                    csv_files = list(type_dir.glob("*.csv"))
                    if csv_files:
                        try:
                            import pandas as pd
                            # 读取第一个文件获取日期范围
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

    def get_supported_fund_types(self) -> dict[str, str]:
        """获取支持的资金数据类型

        Returns:
            Dict[str, str]: 资金数据类型映射
        """
        return self.fund_data_types.copy()
