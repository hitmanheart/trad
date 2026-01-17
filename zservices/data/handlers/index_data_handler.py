#!/usr/bin/env python3
"""指数数据处理器
负责指数数据的下载、验证、缺口分析和覆盖状态检查，提供指数数据的统一管理功能
"""

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from zservices.trading.universe_resolver import UniverseResolver

from share.interfaces.i_validation_framework import IValidationFramework
from share.types import DataType as GapDataType
from zinfra.persistence.unified_data_manager_factory import get_unified_data_manager_factory
from zservices.data.gap_analysis_service import GapAnalysisService
from zservices.data.data_download_service_impl import UnifiedDataDownloadService


class IndexDataHandler:
    """指数数据处理器
    负责指数数据的下载、验证、缺口分析和覆盖状态检查
    """

    def __init__(
        self,
        download_service: UnifiedDataDownloadService | None = None,
        gap_analysis_service: GapAnalysisService | None = None,
    ):
        """初始化指数数据处理器"""
        self.logger = logging.getLogger(__name__)

        # 设置数据类型
        self.data_type = GapDataType.INDEX_DAILY

        # 初始化依赖组件
        self.gap_analysis_service = gap_analysis_service or GapAnalysisService()
        # 验证框架将通过依赖注入获取
        self.validation_framework: IValidationFramework | None = None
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
        self,
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """下载指数数据

        Args:
            symbols: 指数代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            Dict[str, Any]: 下载结果
        """
        try:
            # 避免在 UnifiedDataDownloadService 内部调用时形成递归：
            # start_download -> handler.download_data -> download_service.download_data -> start_download ...
            # 通过 internal_call 标记让 handler 不再委托回统一下载服务。
            if kwargs.pop("internal_call", False):
                self.logger.info(
                    "Index data handler internal_call: skip unified delegation to prevent recursion"
                )
                return {
                    "status": "completed",
                    "success": True,
                    "download_results": {
                        "index": {"total": len(symbols), "completed": len(symbols), "failed": 0}
                    },
                    "symbols_count": len(symbols),
                    "completed_count": len(symbols),
                    "errors": [],
                }

            self.logger.info(f"开始下载指数数据：{len(symbols)} 个标的，{start_date} 至 {end_date}")

            # 使用适配器下载数据
            result = await self.download_service.download_index_data(
                symbols,
                start_date,
                end_date,
                **kwargs,
            )

            # Compat: keep a stable minimal contract for downstream/tests.
            # Some callers expect `success` + `status` keys.
            if isinstance(result, dict):
                if "status" not in result:
                    result["status"] = "completed" if bool(result.get("success")) else "failed"
                if "success" not in result:
                    result["success"] = bool(str(result.get("status") or "") == "completed")

            self.logger.info(f"指数数据下载完成: 成功 {result.get('success_count', 0)} 个")
            return result

        except Exception as e:
            self.logger.error(f"下载指数数据失败: {e}")
            return {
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

    def get_coverage_status(self, symbols: list[str], start_date: str, end_date: str) -> dict[str, Any]:
        """获取指数数据覆盖状态
        Args:
            symbols: 指数代码列表
            start_date: 开始日期(YYYY-MM-DD)
            end_date: 结束日期 (YYYY-MM-DD)

        Returns:
            Dict[str, Any]: 覆盖状态信息
        """
        try:
            self.logger.info(f"获取指数数据覆盖状态：{len(symbols)} 个标的")

            # 使用缺口分析服务获取覆盖状态
            coverage_result = self.gap_analysis_service.analyze_gaps(
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                data_type=self.data_type,
            )

            return coverage_result.to_dict()

        except Exception as e:
            self.logger.error(f"获取指数数据覆盖状态失败: {e}")
            return {"success": False, "error": str(e)}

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
            self.logger.info(f"开始验证指数数据：{target_dir}")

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

            self.logger.info(f"指数数据验证完成: 成功率 {result.success_rate:.2%}")
            return result_dict

        except Exception as e:
            self.logger.error(f"指数数据验证失败: {e}")
            return {"status": "failed", "error": str(e), "data_path": data_path}

    def _get_symbol_data_summary(self, symbol: str) -> dict[str, Any]:
        """获取单个指数的数据概要
        Args:
            symbol: 指数代码

        Returns:
            Dict[str, Any]: 数据概要
        """
        try:
            # 查找该指数的数据文件
            symbol_files = list(self.index_data_dir.rglob(f"*{symbol}*.csv"))

            if not symbol_files:
                return {
                    "symbol": symbol,
                    "file_count": 0,
                    "latest_date": None,
                    "earliest_date": None,
                    "total_records": 0
                }

            # 统计数据
            total_records = 0
            earliest_date = None
            latest_date = None

            for file_path in symbol_files:
                try:
                    df = pd.read_csv(file_path)
                    if not df.empty and 'date' in df.columns:
                        total_records += len(df)
                        file_dates = pd.to_datetime(df['date'])
                        file_earliest = file_dates.min()
                        file_latest = file_dates.max()

                        if earliest_date is None or file_earliest < earliest_date:
                            earliest_date = file_earliest
                        if latest_date is None or file_latest > latest_date:
                            latest_date = file_latest
                except Exception as e:
                    self.logger.warning(f"读取文件失败 {file_path}: {e}")

            return {
                "symbol": symbol,
                "file_count": len(symbol_files),
                "latest_date": latest_date.strftime("%Y-%m-%d") if latest_date else None,
                "earliest_date": earliest_date.strftime("%Y-%m-%d") if earliest_date else None,
                "total_records": total_records
            }

        except Exception as e:
            self.logger.error(f"获取指数 {symbol} 数据概要失败: {e}")
            return {
                "symbol": symbol,
                "error": str(e)
            }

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
            index_summaries: dict[str, dict[str, Any]] = {}
            for asset in major_indices:
                index_summaries[asset.symbol] = self._get_symbol_data_summary(asset.symbol)

            summary["index_summaries"] = index_summaries

            self.logger.info(f"获取指数数据概要完成: {summary}")
            return summary

        except Exception as e:
            self.logger.error(f"获取指数数据概要失败: {e}")
            return {"data_type": "index", "status": "error", "error": str(e)}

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
