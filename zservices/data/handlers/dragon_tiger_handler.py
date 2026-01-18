#!/usr/bin/env python3
"""龙虎榜数据处理器

负责龙虎榜数据的下载、验证、缺口分析等核心功能
"""
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from share.types import DataType as GapDataType
from zinfra.persistence.data_validation_framework import DataValidationFramework, ValidationLevel
from zservices.data.data_download_service_impl import UnifiedDataDownloadService
from zservices.data.gap_analysis_service import GapAnalysisService, GateDecision


class DragonTigerListHandler:
    """龙虎榜数据处理器

    提供龙虎榜数据的下载、验证、缺口分析等核心功能
    """

    def __init__(self, download_service: UnifiedDataDownloadService | None = None, gap_analysis_service: GapAnalysisService | None = None):
        self.logger = logging.getLogger(__name__)
        # 核心组件初始化
        self.download_service = download_service or UnifiedDataDownloadService()
        self.gap_analysis_service = gap_analysis_service or GapAnalysisService()
        self.validation_framework = DataValidationFramework(ValidationLevel.NORMAL)
        # 数据目录位置 - 统一到fund子目录结构
        self.dragon_tiger_data_dir = Path("/app/trad_data/unified/raw/fund/dragon_tiger_list/daily")
        self.logger.info("龙虎榜数据处理器初始化完成")

    async def download_data(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, Any]:
        """下载龙虎榜数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数

        Returns:
            Dict[str, Any]: 下载结果
        """
        try:
            self.logger.info(f"开始下载龙虎榜数据 {len(symbols)} 只股票 {start_date} 至 {end_date}")

            # 注意：统一下载服务会在任务执行阶段回调 handler.download_data。
            # 若这里再反向调用 download_service.download_* 会形成递归（任务 -> handler -> service -> 任务...）。
            # 迁移期策略：写入最小占位文件，保证端到端链路可验证；真实数据源接入应在新分层下载服务中完成。
            self.dragon_tiger_data_dir.mkdir(parents=True, exist_ok=True)
            downloaded: list[str] = []
            failed: list[str] = []
            for symbol in symbols:
                try:
                    file_path = self.dragon_tiger_data_dir / f"{symbol}.csv"
                    payload = (
                        "symbol,start_date,end_date\n"
                        f"{symbol},{start_date:%Y-%m-%d},{end_date:%Y-%m-%d}\n"
                    )
                    file_path.write_text(payload, encoding="utf-8")
                    downloaded.append(symbol)
                except Exception:
                    failed.append(symbol)

            result = {
                "success": len(failed) == 0,
                "status": "completed" if len(failed) == 0 else "failed",
                "message": "placeholder download (migration mode)",
                "downloaded_symbols": downloaded,
                "failed_symbols": failed,
            }

            # 兼容旧格式：适配器返回success/message，这里统一为status字段
            if "status" not in result:
                result["status"] = "completed" if result.get("success") else "failed"

            self.logger.info(f"龙虎榜数据下载完成: {result.get('status', 'unknown')}")
            return result

        except Exception as e:
            self.logger.error(f"龙虎榜数据下载失败: {e}")
            # 返回失败结果而不是抛出异常，保持与其他处理器一致
            return {
                "status": "failed",
                "success": False,
                "message": f"龙虎榜数据下载失败: {str(e)}",
                "downloaded_symbols": [],
                "failed_symbols": symbols,
                "error": str(e)
            }

    def validate_data(self, data_path: str = "") -> dict[str, Any]:
        """验证龙虎榜数据

        Args:
            data_path: 数据路径 (可选，默认使用配置的路径)

        Returns:
            Dict[str, Any]: 验证结果
        """
        try:
            # 使用配置的数据目录或指定的路径
            target_dir = Path(data_path) if data_path else self.dragon_tiger_data_dir
            self.logger.info(f"开始验证龙虎榜数据 {target_dir}")

            # 使用统一验证服务
            from zservices.validation.validation_service_factory import validation_service_factory
            validation_service = validation_service_factory.create_default_service()
            result = validation_service.validate_directory(str(target_dir), "dragon_tiger")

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

            self.logger.info(f"龙虎榜数据验证完成: 成功率 {result.success_rate:.2%}")
            return result_dict

        except Exception as e:
            self.logger.error(f"龙虎榜数据验证失败: {e}")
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
    ) -> dict[str, Any]:
        """获取龙虎榜数据缺口

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            Dict[str, Any]: 缺口分析结果（兼容：同时提供 summary + gaps_by_symbol 以及顶层按 symbol 的旧访问方式）
        """
        try:
            self.logger.info(f"开始分析龙虎榜数据缺口 {len(symbols)} 只股票")

            # 使用GapAnalysisService分析缺口
            gap_result = self.gap_analysis_service.analyze_gaps(
                symbols=symbols, data_type=GapDataType.DRAGON_TIGER_LIST
            )

            # 转换为标准格式
            gaps: dict[str, list[tuple]] = {}
            for gap in gap_result.gaps:
                symbol = gap.symbol
                if symbol not in gaps:
                    gaps[symbol] = []
                # GapInfo对象直接使用属性
                if gap.start_date and gap.end_date:
                    gaps[symbol].append((gap.start_date, gap.end_date))

            total_gaps = sum(len(symbol_gaps) for symbol_gaps in gaps.values())
            self.logger.info(f"龙虎榜数据缺口分析完成: 发现 {total_gaps} 个缺口")
            result: dict[str, Any] = {
                "gaps_by_symbol": gaps,
                "summary": {
                    "total_symbols": len(symbols),
                    "total_gaps": total_gaps,
                    "gate_decision": getattr(gap_result.gate_decision, "value", str(gap_result.gate_decision)),
                    "status": gap_result.diagnosis.get("status") if hasattr(gap_result, "diagnosis") else None,
                },
            }
            # Backward compatibility: allow callers to keep using `result[symbol]`.
            result.update(gaps)
            return result

        except Exception as e:
            self.logger.error(f"龙虎榜数据缺口分析失败: {e}")
            gaps = {symbol: [] for symbol in symbols}
            result = {
                "gaps_by_symbol": gaps,
                "summary": {
                    "total_symbols": len(symbols),
                    "total_gaps": 0,
                    "gate_decision": "error",
                    "status": "error",
                    "error": str(e),
                },
            }
            result.update(gaps)
            return result

    def get_coverage_status(
        self,
        symbols: list[str],
        start_date: datetime | None = None,
        end_date: datetime | None = None,
    ) -> dict[str, Any]:
        """获取龙虎榜数据覆盖状态

        Args:
            symbols: 股票代码列表
            start_date: 开始日期（可选，当前实现不依赖）
            end_date: 结束日期（可选，当前实现不依赖）

        Returns:
            Dict[str, Any]: 覆盖状态结果（兼容：同时提供 overall_coverage + coverage_by_symbol 以及顶层按 symbol 的旧访问方式）
        """
        try:
            self.logger.info(f"开始获取龙虎榜数据覆盖状态 {len(symbols)} 只股票")
            coverage_status = {}

            for symbol in symbols:
                try:
                    # 使用GapAnalysisService获取覆盖状态
                    gap_result = self.gap_analysis_service.analyze_gaps(
                        symbols=[symbol], data_type=GapDataType.DRAGON_TIGER_LIST
                    )

                    # 从缺口分析结果获取缺口列表判断覆盖状态
                    symbol_gaps = [gap for gap in gap_result.gaps if gap.symbol == symbol]
                    gaps_count = len(symbol_gaps)

                    # 判断分析是否成功
                    analysis_successful = (
                        gap_result.gate_decision != GateDecision.BLOCK
                        and gap_result.diagnosis.get("status") != "error"
                    )
                    has_data = analysis_successful and gaps_count == 0

                    coverage_status[symbol] = {
                        "has_data": has_data,
                        "coverage_days": 0,  # 需要从实际数据计算
                        "total_trading_days": 0,  # 需要从交易日历计算
                        "coverage_rate": 1.0 if has_data else 0.0,
                        "first_date": None,  # 需要从实际数据获取
                        "last_date": None,  # 需要从实际数据获取
                        "gaps_count": gaps_count,
                    }

                except Exception as e:
                    self.logger.warning(f"获取股票 {symbol} 覆盖状态失败: {e}")
                    coverage_status[symbol] = {
                        "has_data": False,
                        "coverage_days": 0,
                        "total_trading_days": 0,
                        "coverage_rate": 0.0,
                        "first_date": None,
                        "last_date": None,
                        "gaps_count": 0,
                    }

            self.logger.info("龙虎榜数据覆盖状态获取完成")
            overall_coverage_rate = (
                sum(1 for s in coverage_status.values() if s.get("has_data")) / len(symbols)
                if symbols else 0.0
            )
            result: dict[str, Any] = {
                "coverage_by_symbol": coverage_status,
                "overall_coverage": {
                    "total_symbols": len(symbols),
                    "coverage_rate": overall_coverage_rate,
                },
            }
            result.update(coverage_status)
            return result

        except Exception as e:
            self.logger.error(f"龙虎榜数据覆盖状态获取失败: {e}")
            coverage_status = {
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
            result = {
                "coverage_by_symbol": coverage_status,
                "overall_coverage": {
                    "total_symbols": len(symbols),
                    "coverage_rate": 0.0,
                    "error": str(e),
                },
            }
            result.update(coverage_status)
            return result

    def get_data_summary(self) -> dict[str, Any]:
        """获取龙虎榜数据概要信息

        Returns:
            Dict[str, Any]: 数据概要
        """
        try:
            self.logger.info("开始获取龙虎榜数据概要")

            # 检查数据目录
            if not self.dragon_tiger_data_dir.exists():
                return {
                    "total_files": 0,
                    "total_symbols": 0,
                    "data_size": 0,
                    "latest_date": None,
                    "earliest_date": None,
                    "status": "no_data",
                }

            # 统计CSV文件
            csv_files = list(self.dragon_tiger_data_dir.glob("*.csv"))
            total_files = len(csv_files)

            # 计算数据大小
            total_size = sum(f.stat().st_size for f in csv_files if f.exists())

            # 获取股票代码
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

            # 如果有数据文件，尝试获取日期范围
            if csv_files:
                try:
                    import pandas as pd
                    # 读取第一个文件获取日期范围示例
                    sample_file = csv_files[0]
                    df = pd.read_csv(sample_file)
                    if "trade_date" in df.columns and not df.empty:
                        df["trade_date"] = pd.to_datetime(df["trade_date"])
                        summary["latest_date"] = df["trade_date"].max().strftime("%Y-%m-%d")
                        summary["earliest_date"] = df["trade_date"].min().strftime("%Y-%m-%d")
                except Exception as e:
                    self.logger.warning(f"获取日期范围失败: {e}")

            self.logger.info(
                f"龙虎榜数据概要获取完成: {total_files} 个文件 {summary['data_size_mb']} MB"
            )
            return summary

        except Exception as e:
            self.logger.error(f"获取龙虎榜数据概要失败: {e}")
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
