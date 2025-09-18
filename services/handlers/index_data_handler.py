#!/usr/bin/env python3
"""
指数数据处理器

整合指数数据下载、验证、缺口分析功能。
支持大盘指数数据的统一管理和处理。
"""

import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from core.data.data_validation_framework import DataValidationFramework, ValidationLevel
from core.data_manager_factory import get_loader
from services.gap_analysis_service import GapAnalysisService
from services.unified_data_download_service import DataCoverageStatus
from services.universe_resolver import UniverseResolver
from trad_data.data_type_definitions import DataType as GapDataType

# 暂时注释掉接口导入，使用duck typing
# from interfaces.data_type_handler import IDataTypeHandler


class IndexDataHandler:
    """指数数据处理器

    整合现有的指数数据下载、验证、缺口分析功能。
    """

    def __init__(self):
        self.logger = logging.getLogger(__name__)

        # 设置数据类型
        self.data_type = GapDataType.INDEX_DAILY

        # 初始化核心组件
        self.gap_analysis_service = GapAnalysisService()
        self.validation_framework = DataValidationFramework(ValidationLevel.NORMAL)
        self.universe_resolver = UniverseResolver()

        # 数据加载器
        self.data_loader = get_loader(singleton=True)

        # 数据目录配置
        self.index_data_dir = Path("/app/trad_data/unified/raw/index")
        self.index_data_dir.mkdir(parents=True, exist_ok=True)
        self.data_dir = str(self.index_data_dir.parent)  # 添加data_dir属性供测试使用

        # 指数数据必需字段
        self.required_fields = {"date", "open", "high", "low", "close", "volume"}

        self.logger.info("指数数据处理器初始化完成")

    def download_data(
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
                f"开始下载指数数据: {len(symbols)} 个指数, "
                f"{start_date.strftime('%Y-%m-%d')} 到 {end_date.strftime('%Y-%m-%d')}"
            )

            success_count = 0
            failed_symbols = []
            results = {}

            # 逐个下载指数数据
            for symbol in symbols:
                try:
                    # 使用数据加载器获取指数数据
                    index_data = self.data_loader.get_index_data(
                        symbol=symbol,
                        start_date=start_date.strftime("%Y-%m-%d"),
                        end_date=end_date.strftime("%Y-%m-%d"),
                    )

                    if index_data is not None and not index_data.empty:
                        # 保存数据到本地文件
                        self._save_index_data(symbol, index_data)
                        results[symbol] = index_data.to_dict("records")
                        success_count += 1
                        self.logger.info(f"成功下载指数数据: {symbol}, 共{len(index_data)}条记录")
                    else:
                        failed_symbols.append(symbol)
                        self.logger.warning(f"指数数据为空: {symbol}")

                except Exception as e:
                    failed_symbols.append(symbol)
                    self.logger.error(f"下载指数数据失败 {symbol}: {e}")

            result = {
                "status": "completed" if success_count > 0 else "failed",
                "success": success_count > 0,
                "total_symbols": len(symbols),
                "success_count": success_count,
                "failed_count": len(failed_symbols),
                "failed_symbols": failed_symbols,
                "data_type": "index",
                "start_date": start_date.strftime("%Y-%m-%d"),
                "end_date": end_date.strftime("%Y-%m-%d"),
                "data": results,
                "error": None if success_count > 0 else "Some downloads failed",
            }

            self.logger.info(
                f"指数数据下载完成: 成功{success_count}/{len(symbols)}, 失败{len(failed_symbols)}个"
            )

            return result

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
            # 创建指数专用目录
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
            data_path: 数据路径，为空时验证默认目录

        Returns:
            Dict[str, Any]: 验证结果
        """
        try:
            target_path = data_path if data_path else str(self.index_data_dir)

            # 使用数据验证框架进行验证
            validation_result = self.validation_framework.validate_directory(
                target_path, data_type="index"
            )

            self.logger.info(f"指数数据验证完成: {validation_result.get('status', 'unknown')}")
            return validation_result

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

            # 转换为期望的格式
            gaps_dict = {}
            for gap_info in gap_result.gaps:
                symbol = gap_info.symbol
                if symbol not in gaps_dict:
                    gaps_dict[symbol] = []

                # 将缺口信息转换为元组格式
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
                try:
                    # 获取指数数据缺口
                    gaps = self.get_data_gaps([symbol], start_date, end_date)
                    symbol_gaps = gaps.get(symbol, [])

                    # 计算覆盖率
                    total_days = (end_date - start_date).days + 1
                    gap_days = sum(gap[2] for gap in symbol_gaps)  # gap[2] 是缺口天数
                    coverage_rate = (
                        max(0, (total_days - gap_days) / total_days) if total_days > 0 else 0
                    )

                    coverage_status[symbol] = {
                        "coverage_rate": coverage_rate,
                        "total_days": total_days,
                        "gap_days": gap_days,
                        "gap_count": len(symbol_gaps),
                        "status": "good"
                        if coverage_rate >= 0.95
                        else "warning"
                        if coverage_rate >= 0.8
                        else "poor",
                    }

                except Exception as e:
                    self.logger.error(f"获取指数覆盖状态失败 {symbol}: {e}")
                    coverage_status[symbol] = {
                        "coverage_rate": 0,
                        "status": "error",
                        "error": str(e),
                    }

            self.logger.info(f"获取指数覆盖状态完成: {len(coverage_status)}个指数")
            return coverage_status

        except Exception as e:
            self.logger.error(f"获取指数覆盖状态失败: {e}")
            return {}

    def get_data_overview(self) -> dict[str, Any]:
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

            self.logger.info(f"获取指数数据概要完成: {summary}")
            return summary

        except Exception as e:
            self.logger.error(f"获取指数数据概要失败: {e}")
            return {"data_type": "index", "status": "error", "error": str(e)}

    def get_supported_symbols(self) -> list[str]:
        """获取支持的指数代码列表

        Returns:
            List[str]: 支持的指数代码列表
        """
        try:
            major_indices = self.universe_resolver.get_major_indices()
            return [asset.symbol for asset in major_indices]
        except Exception as e:
            self.logger.error(f"获取支持的指数列表失败: {e}")
            return ["000001.SH", "399001.SZ", "000300.SH", "399006.SZ", "000905.SH"]

    def _get_data_file_path(self, symbol: str) -> str:
        """获取指数数据文件路径

        Args:
            symbol: 指数代码

        Returns:
            str: 数据文件路径
        """
        # 使用data_dir作为基础路径
        symbol_clean = symbol.replace(".", "_")
        file_path = f"{self.data_dir}/index/{symbol}/{symbol_clean}_daily.csv"
        return file_path

    def get_single_coverage_status(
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

            # 计算请求时间范围内的覆盖情况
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
            self.logger.error(f"获取指数数据覆盖状态失败 {symbol}: {e}")
            return {
                "has_data": False,
                "coverage_ratio": 0.0,
                "total_days": 0,
                "covered_days": 0,
                "date_range": None,
                "error": str(e),
            }

    def validate_data_format(self, data: pd.DataFrame) -> dict[str, Any]:
        """验证指数数据格式

        Args:
            data: 指数数据DataFrame

        Returns:
            Dict[str, Any]: 验证结果
        """
        try:
            validation_result = {"is_valid": True, "errors": [], "warnings": []}

            # 检查必需字段
            missing_fields = self.required_fields - set(data.columns)
            if missing_fields:
                validation_result["is_valid"] = False
                validation_result["errors"].append(f"缺少必需字段: {missing_fields}")

            # 检查数据类型
            numeric_fields = {"open", "high", "low", "close", "volume"}
            for field in numeric_fields.intersection(data.columns):
                if not pd.api.types.is_numeric_dtype(data[field]):
                    validation_result["warnings"].append(f"字段 {field} 不是数值类型")

            # 检查数据完整性
            if data.empty:
                validation_result["is_valid"] = False
                validation_result["errors"].append("数据为空")

            # 检查价格逻辑
            if "high" in data.columns and "low" in data.columns:
                invalid_price = data["high"] < data["low"]
                if invalid_price.any():
                    validation_result["warnings"].append(
                        f"发现 {invalid_price.sum()} 条最高价小于最低价的记录"
                    )

            return validation_result

        except Exception as e:
            self.logger.error(f"验证指数数据格式失败: {e}")
            return {"is_valid": False, "errors": [str(e)], "warnings": []}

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

    def get_data_summary(self, symbol: str) -> dict[str, Any]:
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

            # 添加数值列的统计信息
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

    def get_data_coverage_status(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> DataCoverageStatus:
        """获取指数数据覆盖状态（标准化返回）"""

        existing_status = self.get_coverage_status(symbols, start_date, end_date, **kwargs)

        total_symbols = len(symbols)
        covered_symbols = total_symbols  # 假设指数总是部分覆盖，需调整
        coverage_percentage = (
            sum(s["coverage_rate"] for s in existing_status.values()) / total_symbols * 100
            if total_symbols > 0
            else 0.0
        )
        gaps = []  # 聚合
        for s in existing_status:
            gaps.extend(s.get("gaps", []))  # 假设gaps是tuple list

        status = (
            "complete"
            if coverage_percentage == 100
            else "partial"
            if coverage_percentage > 0
            else "missing"
        )
        last_updated = datetime.now()

        return DataCoverageStatus(
            coverage_percentage=coverage_percentage,
            gaps=gaps,
            status=status,
            total_symbols=total_symbols,
            covered_symbols=covered_symbols,
            last_updated=last_updated,
        )
