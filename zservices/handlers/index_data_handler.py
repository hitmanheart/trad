#!/usr/bin/env python3
"""指数数据处理器
负责指数数据的下载、验证、缺口分析和覆盖状态检查
提供指数数据的统一管理功能
"""

import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from share.interfaces.i_validation_framework import IValidationFramework
from share.types import DataType as GapDataType
from zservices.data.data_download_service_impl import UnifiedDataDownloadService
from zservices.data.gap_analysis_service import GapAnalysisService
from zservices.trading.universe_resolver import UniverseResolver

# 临时兼容接口，使用duck typing
# from interfaces.data_type_handler import IDataTypeHandler


class IndexDataHandler:
    """指数数据处理器
    负责指数数据的下载、验证、缺口分析和覆盖状态检查
    """

    def __init__(
        self,
        download_service: UnifiedDataDownloadService | None = None,
        gap_analysis_service: GapAnalysisService | None = None,
        validation_framework: IValidationFramework | None = None,
    ):
        """初始化指数数据处理器"""
        self.logger = logging.getLogger(__name__)

        # 设置数据类型
        self.data_type = GapDataType.INDEX_DAILY

        # 初始化依赖组件
        self.gap_analysis_service = gap_analysis_service or GapAnalysisService()
        # 验证框架将通过依赖注入获取
        self.validation_framework: IValidationFramework | None = validation_framework
        self.universe_resolver = UniverseResolver()

        # 数据加载器（保留以兼容旧方法；新代码使用适配器）
        self.data_loader: Any | None = None
        self.download_service = download_service or UnifiedDataDownloadService()

        # 数据目录配置
        self.index_data_dir = Path("/app/trad_data/unified/raw/index")
        self.index_data_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir = str(self.index_data_dir.parent)  # 添加data_dir属性供测试使用

        # 指数数据必需字段
        self.required_fields = {"date", "open", "high", "low", "close", "volume"}

        self.logger.info("指数数据处理器初始化完成")

    async def download_data(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, Any]:
        """下载指数数据

        Args:
            symbols: 指数代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            Dict[str, Any]: 下载结果
        """
        try:
            self.logger.info(
                f"开始下载指数数据: {len(symbols)} 个指数 "
                f"{start_date.strftime('%Y-%m-%d')} 至 {end_date.strftime('%Y-%m-%d')}"
            )

            # 使用适配器的指数数据下载接口
            adapted = await self.download_service.download_index_data(
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                **kwargs,
            )

            # 兼容性处理：适配器返回 success/message 时转换为 status 字段
            if "success" not in adapted:
                adapted["success"] = adapted.get("status") == "completed"
            if "status" not in adapted:
                adapted["status"] = "completed" if adapted.get("success") else "failed"

            self.logger.info(
                f"指数数据下载完成: {adapted.get('status', 'unknown')}, "
                f"符号数: {adapted.get('symbols_count')}"
            )
            return adapted

        except Exception as e:
            self.logger.error(f"指数数据下载失败: {e}")
            return {
                "status": "failed",
                "success": False,
                "total_symbols": len(symbols),
                "success_count": 0,
                "failed_count": len(symbols),
                "failed_symbols": symbols,
                "data_type": "index",
                "start_date": start_date.strftime("%Y-%m-%d"),
                "end_date": end_date.strftime("%Y-%m-%d"),
                "data": {},
                "error": str(e),
            }

    def _save_index_data(self, symbol: str, data: Any) -> None:
        """保存指数数据到本地文件
        Args:
            symbol: 指数代码
            data: 指数数据DataFrame
        """
        try:
            # 创建指数专属目录
            symbol_dir = self.index_data_dir / symbol.replace(".", "_")
            symbol_dir.mkdir(parents=True, exist_ok=True)

            # 保存为CSV文件
            file_path = symbol_dir / f"{symbol.replace('.', '_')}_daily.csv"
            data.to_csv(file_path, index=False, encoding="utf-8")

            self.logger.debug(f"指数数据已保存: {file_path}")

        except Exception as e:
            self.logger.error(f"保存指数数据失败 {symbol}: {e}")
            raise

    def validate_data(self, data_path: str = "") -> dict[str, Any]:
        """验证指数数据

        Args:
            data_path: 数据路径 (可选，默认使用配置的路径)

        Returns:
            Dict[str, Any]: 验证结果
        """
        try:
            # 使用配置的数据目录或指定路径
            target_dir = Path(data_path) if data_path else self.index_data_dir
            self.logger.info(f"开始验证指数数据: {target_dir}")

            # 使用统一验证服务
            from zservices.validation.validation_service_factory import validation_service_factory

            validation_service = validation_service_factory.create_default_service()
            result = validation_service.validate_directory(str(target_dir), "index")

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

            self.logger.info(f"指数数据验证完成: 成功率{result.success_rate:.2%}")
            return result_dict

        except Exception as e:
            self.logger.error(f"指数数据验证失败: {e}")
            return {"status": "failed", "error": str(e), "data_path": data_path}

    def get_data_gaps(
        self, symbols: list[str], start_date: datetime, end_date: datetime
    ) -> dict[str, list[tuple]]:
        """获取指数数据缺口

        Args:
            symbols: 指数代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            Dict[str, List[tuple]]: 各指数的数据缺口
        """
        try:
            # 使用缺口分析服务获取指数数据缺口
            gap_result = self.gap_analysis_service.analyze_gaps(
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                data_type=GapDataType.INDEX_DAILY,
            )

            # 转换为标准的格式
            gaps_dict: dict[str, list[tuple[Any, Any, int]]] = {}
            for gap_info in gap_result.gaps:
                symbol = gap_info.symbol
                if symbol not in gaps_dict:
                    gaps_dict[symbol] = []
                # 将缺口信息转为元组格式
                gap_tuple = (gap_info.start_date, gap_info.end_date, gap_info.gap_days)
                gaps_dict[symbol].append(gap_tuple)

            self.logger.info(f"获取指数数据缺口完成: {len(gaps_dict)}个指数")
            return gaps_dict

        except Exception as e:
            self.logger.error(f"获取指数数据缺口失败: {e}")
            return {}

    def get_coverage_status(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, dict[str, Any]]:
        """获取指数数据覆盖状态
        Args:
            symbols: 指数代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            Dict[str, Dict[str, Any]]: 各指数的覆盖状态
        """
        try:
            coverage_status = {}
            for symbol in symbols:
                # 调用辅助方法获取单个指数覆盖状态
                coverage_status[symbol] = self._get_symbol_coverage_status(
                    symbol, start_date, end_date
                )

            self.logger.info(f"获取指数覆盖状态完成: {len(coverage_status)}个指数")
            return coverage_status

        except Exception as e:
            self.logger.error(f"获取指数覆盖状态失败: {e}")
            return {}

    def get_data_summary(self) -> dict[str, Any]:
        """获取指数数据概要

        Returns:
            Dict[str, Any]: 数据概要信息
        """
        try:
            # 获取大盘指数列表
            major_indices = self.universe_resolver.get_major_indices()

            # 统计本地数据文件
            local_files = list(self.index_data_dir.rglob("*.csv"))

            summary = {
                "data_type": "index",
                "total_indices": len(major_indices),
                "local_files_count": len(local_files),
                "data_directory": str(self.index_data_dir),
                "supported_indices": [asset.symbol for asset in major_indices],
                "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }

            # 添加每个指数的统计信息
            index_summaries = {}
            for asset in major_indices:
                index_summaries[asset.symbol] = self._get_symbol_data_summary(asset.symbol)

            summary["index_summaries"] = index_summaries

            self.logger.info(f"获取指数数据概要完成: {summary}")
            return summary

        except Exception as e:
            self.logger.error(f"获取指数数据概要失败: {e}")
            return {"data_type": "index", "status": "error", "error": str(e)}

    def get_supported_symbols(self) -> list[str]:
        """获取支持的指数列表
        Returns:
            List[str]: 支持的指数列表
        """
        try:
            major_indices = self.universe_resolver.get_major_indices()
            return [asset.symbol for asset in major_indices]

        except Exception as e:
            self.logger.error(f"获取支持的指数列表失败: {e}")
            return ["000001.SH", "399001.SZ", "000300.SH", "399006.SZ", "000905.SH"]

    def validate_data_format(self, data: pd.DataFrame) -> dict[str, Any]:
        """验证指数数据格式

        Args:
            data: 指数数据DataFrame

        Returns:
            Dict[str, Any]: 验证结果
        """
        try:
            errors: list[str] = []
            warnings: list[str] = []
            validation_result: dict[str, Any] = {
                "is_valid": True,
                "errors": errors,
                "warnings": warnings,
            }

            # 必需字段
            missing_fields = self.required_fields - set(data.columns)
            if missing_fields:
                validation_result["is_valid"] = False
                errors.append(f"缺少必需字段: {missing_fields}")

            # 检查数据类型
            numeric_fields = {"open", "high", "low", "close", "volume"}
            for field in numeric_fields.intersection(data.columns):
                if not pd.api.types.is_numeric_dtype(data[field]):
                    warnings.append(f"字段 {field} 不是数值类型")

            # 检查数据量
            if data.empty:
                validation_result["is_valid"] = False
                errors.append("数据为空")

            # 价格合理性检查
            if "high" in data.columns and "low" in data.columns:
                invalid_price = data["high"] < data["low"]
                if invalid_price.any():
                    warnings.append(
                        f"发现 {invalid_price.sum()} 行最高价小于最低价"
                    )

            return validation_result

        except Exception as e:
            self.logger.error(f"验证指数数据格式失败: {e}")
            return {"is_valid": False, "errors": [str(e)], "warnings": []}

    def _get_data_file_path(self, symbol: str) -> str:
        """获取指数数据文件路径

        Args:
            symbol: 指数代码

        Returns:
            str: 数据文件路径
        """
        # 使用data_dir作为路径前缀
        symbol_clean = symbol.replace(".", "_")
        file_path = f"{self.data_dir}/index/{symbol}/{symbol_clean}_daily.csv"
        return file_path

    def _get_symbol_coverage_status(
        self, symbol: str, start_date: datetime, end_date: datetime
    ) -> dict[str, Any]:
        """获取单个指数数据覆盖状态
        Args:
            symbol: 指数代码
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            Dict[str, Any]: 覆盖状态信息
        """
        try:
            file_path_str = self._get_data_file_path(symbol)
            if not os.path.exists(file_path_str):
                return {
                    "has_data": False,
                    "coverage_ratio": 0.0,
                    "total_days": 0,
                    "covered_days": 0,
                    "date_range": None,
                }

            # 读取数据
            data = pd.read_csv(file_path_str)
            if data.empty:
                return {
                    "has_data": False,
                    "coverage_ratio": 0.0,
                    "total_days": 0,
                    "covered_days": 0,
                    "date_range": None,
                }

            # 转换日期格式
            data["date"] = pd.to_datetime(data["date"])

            # 计算覆盖范围
            data_start = data["date"].min()
            data_end = data["date"].max()

            # 计算请求时间范围内的覆盖天数
            request_start = pd.to_datetime(start_date)
            request_end = pd.to_datetime(end_date)

            # 计算交集
            overlap_start = max(data_start, request_start)
            overlap_end = min(data_end, request_end)

            if overlap_start <= overlap_end:
                # 计算总天数和覆盖天数
                total_days = (request_end - request_start).days + 1
                covered_data = data[(data["date"] >= overlap_start) & (data["date"] <= overlap_end)]
                covered_days = len(covered_data)
                coverage_ratio = covered_days / total_days if total_days > 0 else 0.0
            else:
                total_days = (request_end - request_start).days + 1
                covered_days = 0
                coverage_ratio = 0.0

            return {
                "has_data": True,
                "coverage_ratio": coverage_ratio,
                "total_days": total_days,
                "covered_days": covered_days,
                "date_range": {
                    "start": data_start.strftime("%Y-%m-%d"),
                    "end": data_end.strftime("%Y-%m-%d"),
                },
            }

        except Exception as e:
            self.logger.error(f"获取指数数据覆盖状态失败{symbol}: {e}")
            return {
                "has_data": False,
                "coverage_ratio": 0.0,
                "total_days": 0,
                "covered_days": 0,
                "date_range": None,
                "error": str(e),
            }

    def save_data(self, symbol: str, data: pd.DataFrame) -> dict[str, Any]:
        """保存指数数据到文件
        Args:
            symbol: 指数代码
            data: 指数数据DataFrame

        Returns:
            Dict[str, Any]: 保存结果
        """
        try:
            file_path_str = self._get_data_file_path(symbol)
            file_path = Path(file_path_str)

            # 确保目录存在
            file_path.parent.mkdir(parents=True, exist_ok=True)

            # 保存数据
            data.to_csv(file_path, index=False, encoding="utf-8")

            self.logger.info(f"指数数据保存成功: {symbol} -> {file_path}")
            return {"success": True, "file_path": str(file_path), "records_count": len(data)}

        except Exception as e:
            self.logger.error(f"保存指数数据失败 {symbol}: {e}")
            return {"success": False, "error": str(e)}

    def _get_symbol_data_summary(self, symbol: str) -> dict[str, Any]:
        """获取指数数据概要

        Args:
            symbol: 指数代码

        Returns:
            Dict[str, Any]: 数据概要信息
        """
        try:
            file_path_str = self._get_data_file_path(symbol)
            if not os.path.exists(file_path_str):
                return {"has_data": False, "total_records": 0, "date_range": None}

            # 读取数据文件
            data = pd.read_csv(file_path_str)
            if data.empty:
                return {"has_data": False, "total_records": 0, "date_range": None}

            # 转换日期格式
            data["date"] = pd.to_datetime(data["date"])

            # 计算概要信息
            summary = {
                "has_data": True,
                "total_records": len(data),
                "date_range": {
                    "start": data["date"].min().strftime("%Y-%m-%d"),
                    "end": data["date"].max().strftime("%Y-%m-%d"),
                },
            }

            # 添加数值字段的统计信息
            if "close" in data.columns:
                summary["avg_close"] = float(data["close"].mean())
                summary["min_close"] = float(data["close"].min())
                summary["max_close"] = float(data["close"].max())

            if "volume" in data.columns:
                summary["avg_volume"] = float(data["volume"].mean())
                summary["total_volume"] = float(data["volume"].sum())

            return summary

        except Exception as e:
            self.logger.error(f"获取指数数据概要失败 {symbol}: {e}")
            return {"has_data": False, "total_records": 0, "date_range": None, "error": str(e)}
