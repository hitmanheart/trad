#!/usr/bin/env python3
"""
新闻数据处理器

整合现有的新闻数据下载、验证、缺口分析功能.
"""

import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from infra.persistence.data_validation_framework import DataValidationFramework, ValidationLevel
from services.news_data_downloader import NewsDataDownloader


class NewsDataHandler:
    """新闻数据处理器

    整合现有的新闻数据下载、验证功能.
    """

    def __init__(self):
        self.logger = logging.getLogger(__name__)

        # 初始化核心组件
        self.downloader = NewsDataDownloader()
        self.validation_framework = DataValidationFramework(ValidationLevel.NORMAL)

        # 数据目录配置
        self.news_data_dir = Path("/app/trad_data/unified/raw/news")

        # 支持的新闻数据类型
        self.news_data_types = {
            "company_news": "公司新闻",
            "market_news": "市场新闻",
            "industry_news": "行业新闻",
            "announcement": "公告信息",
        }

        self.logger.info("新闻数据处理器初始化完成")

    async def download_data(
        self, symbols: list[str], start_date: datetime, end_date: datetime, **kwargs
    ) -> dict[str, Any]:
        """下载新闻数据

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            **kwargs: 其他参数, 包括 news_types (新闻数据类型列表)

        Returns:
            Dict[str, Any]: 下载结果
        """
        try:
            # 获取要下载的新闻数据类型
            news_types = kwargs.get("news_types", list(self.news_data_types.keys()))

            self.logger.info(
                f"开始下载新闻数据: {len(symbols)} 只股票, {len(news_types)} 种类型, "
                f"{start_date} 到 {end_date}"
            )

            # 使用现有的NewsDataDownloader
            result = await self.downloader.download_news_data(
                symbols=symbols,
                start_date=start_date,
                end_date=end_date,
                news_types=news_types,
                **kwargs,
            )

            self.logger.info(f"新闻数据下载完成: {result.get('status', 'unknown')}")
            return result

        except Exception as e:
            self.logger.error(f"新闻数据下载失败: {e}")
            raise

    def validate_data(self, data_path: str = "") -> dict[str, Any]:
        """验证新闻数据

        Args:
            data_path: 数据路径（可选, 默认使用配置的路径）

        Returns:
            Dict[str, Any]: 验证结果
        """
        try:
            # 使用配置的数据目录或指定路径
            target_dir = Path(data_path) if data_path else self.news_data_dir

            self.logger.info(f"开始验证新闻数据: {target_dir}")

            # 新闻数据验证逻辑（简化版本）
            if not target_dir.exists():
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
                            "category": "directory",
                            "message": f"新闻数据目录不存在: {target_dir}",
                            "file_path": str(target_dir),
                            "details": None,
                        }
                    ],
                    "summary": {"error": "数据目录不存在"},
                }

            # 统计文件
            csv_files = list(target_dir.glob("**/*.csv"))
            json_files = list(target_dir.glob("**/*.json"))
            all_files = csv_files + json_files

            total_files = len(all_files)
            passed_files = 0
            warning_files = 0
            error_files = 0
            issues = []

            # 简单验证每个文件
            for file_path in all_files:
                try:
                    if file_path.stat().st_size == 0:
                        error_files += 1
                        issues.append(
                            {
                                "level": "error",
                                "category": "file_size",
                                "message": "文件为空",
                                "file_path": str(file_path),
                                "details": None,
                            }
                        )
                    elif file_path.stat().st_size < 100:  # 小于100字节可能有问题
                        warning_files += 1
                        issues.append(
                            {
                                "level": "warning",
                                "category": "file_size",
                                "message": "文件过小, 可能数据不完整",
                                "file_path": str(file_path),
                                "details": {"size": file_path.stat().st_size},
                            }
                        )
                    else:
                        passed_files += 1

                except Exception as e:
                    error_files += 1
                    issues.append(
                        {
                            "level": "error",
                            "category": "file_access",
                            "message": f"无法访问文件: {str(e)}",
                            "file_path": str(file_path),
                            "details": None,
                        }
                    )

            # 计算结果
            success_rate = passed_files / total_files if total_files > 0 else 0.0
            has_errors = error_files > 0
            has_warnings = warning_files > 0
            is_valid = not has_errors and total_files > 0
            quality_score = success_rate * 100

            result = {
                "total_files": total_files,
                "passed_files": passed_files,
                "warning_files": warning_files,
                "error_files": error_files,
                "success_rate": success_rate,
                "has_errors": has_errors,
                "has_warnings": has_warnings,
                "is_valid": is_valid,
                "quality_score": quality_score,
                "issues": issues,
                "summary": {
                    "total_files": total_files,
                    "csv_files": len(csv_files),
                    "json_files": len(json_files),
                    "validation_status": "passed"
                    if is_valid
                    else ("warning" if not has_errors else "error"),
                },
            }

            self.logger.info(f"新闻数据验证完成: 成功率 {success_rate:.2%}")
            return result

        except Exception as e:
            self.logger.error(f"新闻数据验证失败: {e}")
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
        """获取新闻数据缺口

        新闻数据通常不需要严格的连续性检查, 这里提供基础的缺口分析.

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            Dict[str, List[tuple]]: 每个股票的缺口列表 (start_date, end_date)
        """
        try:
            self.logger.info(f"开始分析新闻数据缺口: {len(symbols)} 只股票")

            gaps = {}

            for symbol in symbols:
                symbol_gaps = []

                # 检查每个新闻类型的数据文件
                for news_type in self.news_data_types.keys():
                    news_file = self.news_data_dir / news_type / f"{symbol}.csv"

                    if not news_file.exists():
                        # 如果文件不存在, 整个时间段都是缺口
                        symbol_gaps.append((start_date, end_date))
                    else:
                        try:
                            import pandas as pd

                            # 读取文件检查日期覆盖
                            df = pd.read_csv(news_file)

                            if df.empty or "date" not in df.columns:
                                symbol_gaps.append((start_date, end_date))
                            else:
                                df["date"] = pd.to_datetime(df["date"])
                                file_start = df["date"].min()
                                file_end = df["date"].max()

                                # 检查是否覆盖了请求的时间范围
                                if file_start > start_date:
                                    symbol_gaps.append((start_date, min(file_start, end_date)))

                                if file_end < end_date:
                                    symbol_gaps.append((max(file_end, start_date), end_date))

                        except Exception as e:
                            self.logger.warning(
                                f"分析股票 {symbol} 新闻类型 {news_type} 缺口失败: {e}"
                            )
                            symbol_gaps.append((start_date, end_date))

                # 去重和合并重叠的缺口
                if symbol_gaps:
                    symbol_gaps = self._merge_gaps(symbol_gaps)

                gaps[symbol] = symbol_gaps

            total_gaps = sum(len(symbol_gaps) for symbol_gaps in gaps.values())
            self.logger.info(f"新闻数据缺口分析完成: 发现 {total_gaps} 个缺口")

            return gaps

        except Exception as e:
            self.logger.error(f"新闻数据缺口分析失败: {e}")
            # 返回空缺口, 表示无法分析
            return {symbol: [] for symbol in symbols}

    def _merge_gaps(self, gaps: list[tuple]) -> list[tuple]:
        """合并重叠的缺口

        Args:
            gaps: 缺口列表

        Returns:
            List[tuple]: 合并后的缺口列表
        """
        if not gaps:
            return []

        # 按开始时间排序
        sorted_gaps = sorted(gaps, key=lambda x: x[0])
        merged = [sorted_gaps[0]]

        for current_start, current_end in sorted_gaps[1:]:
            last_start, last_end = merged[-1]

            # 如果当前缺口与上一个缺口重叠或相邻
            if current_start <= last_end:
                # 合并缺口
                merged[-1] = (last_start, max(last_end, current_end))
            else:
                # 添加新缺口
                merged.append((current_start, current_end))

        return merged

    def get_coverage_status(
        self,
        symbols: list[str],
        start_date: datetime,
        end_date: datetime,
        news_type: str = "company_news",
    ) -> dict[str, dict[str, Any]]:
        """获取新闻数据覆盖状态

        Args:
            symbols: 股票代码列表
            start_date: 开始日期
            end_date: 结束日期
            news_type: 新闻数据类型

        Returns:
            Dict[str, Dict[str, Any]]: 每个股票的覆盖状态
        """
        try:
            self.logger.info(f"开始检查新闻数据覆盖状态: {len(symbols)} 只股票, 类型: {news_type}")

            coverage_status = {}

            for symbol in symbols:
                try:
                    news_file = self.news_data_dir / news_type / f"{symbol}.csv"

                    if not news_file.exists():
                        coverage_status[symbol] = {
                            "has_data": False,
                            "coverage_days": 0,
                            "total_days": (end_date - start_date).days + 1,
                            "coverage_rate": 0.0,
                            "first_date": None,
                            "last_date": None,
                            "news_count": 0,
                            "news_type": news_type,
                        }
                        continue

                    import pandas as pd

                    # 读取新闻数据
                    df = pd.read_csv(news_file)

                    if df.empty or "date" not in df.columns:
                        coverage_status[symbol] = {
                            "has_data": False,
                            "coverage_days": 0,
                            "total_days": (end_date - start_date).days + 1,
                            "coverage_rate": 0.0,
                            "first_date": None,
                            "last_date": None,
                            "news_count": 0,
                            "news_type": news_type,
                        }
                        continue

                    # 处理日期
                    df["date"] = pd.to_datetime(df["date"])

                    # 筛选时间范围内的数据
                    mask = (df["date"] >= start_date) & (df["date"] <= end_date)
                    filtered_df = df[mask]

                    # 计算覆盖状态
                    total_days = (end_date - start_date).days + 1
                    coverage_days = (
                        len(filtered_df["date"].dt.date.unique()) if not filtered_df.empty else 0
                    )
                    coverage_rate = coverage_days / total_days if total_days > 0 else 0.0

                    coverage_status[symbol] = {
                        "has_data": not filtered_df.empty,
                        "coverage_days": coverage_days,
                        "total_days": total_days,
                        "coverage_rate": coverage_rate,
                        "first_date": filtered_df["date"].min().strftime("%Y-%m-%d")
                        if not filtered_df.empty
                        else None,
                        "last_date": filtered_df["date"].max().strftime("%Y-%m-%d")
                        if not filtered_df.empty
                        else None,
                        "news_count": len(filtered_df),
                        "news_type": news_type,
                    }

                except Exception as e:
                    self.logger.warning(f"检查股票 {symbol} 新闻数据覆盖状态失败: {e}")
                    coverage_status[symbol] = {
                        "has_data": False,
                        "coverage_days": 0,
                        "total_days": (end_date - start_date).days + 1,
                        "coverage_rate": 0.0,
                        "first_date": None,
                        "last_date": None,
                        "news_count": 0,
                        "news_type": news_type,
                    }

            self.logger.info("新闻数据覆盖状态检查完成")
            return coverage_status

        except Exception as e:
            self.logger.error(f"新闻数据覆盖状态检查失败: {e}")
            return {
                symbol: {
                    "has_data": False,
                    "coverage_days": 0,
                    "total_days": (end_date - start_date).days + 1,
                    "coverage_rate": 0.0,
                    "first_date": None,
                    "last_date": None,
                    "news_count": 0,
                    "news_type": news_type,
                }
                for symbol in symbols
            }

    def get_data_summary(self) -> dict[str, Any]:
        """获取新闻数据概要信息

        Returns:
            Dict[str, Any]: 数据概要
        """
        try:
            self.logger.info("开始获取新闻数据概要")

            # 检查数据目录
            if not self.news_data_dir.exists():
                return {
                    "total_files": 0,
                    "total_symbols": 0,
                    "data_size": 0,
                    "news_types": {},
                    "latest_date": None,
                    "earliest_date": None,
                    "status": "no_data",
                }

            summary = {
                "total_files": 0,
                "total_symbols": 0,
                "data_size": 0,
                "data_size_mb": 0,
                "news_types": {},
                "latest_date": None,
                "earliest_date": None,
                "status": "available",
            }

            # 统计各种新闻数据类型
            all_symbols = set()
            total_size = 0

            for news_type, type_name in self.news_data_types.items():
                type_dir = self.news_data_dir / news_type
                if type_dir.exists():
                    csv_files = list(type_dir.glob("*.csv"))
                    json_files = list(type_dir.glob("*.json"))
                    all_files = csv_files + json_files

                    type_size = sum(f.stat().st_size for f in all_files if f.exists())
                    type_symbols = [f.stem for f in all_files]

                    summary["news_types"][news_type] = {
                        "name": type_name,
                        "files": len(all_files),
                        "csv_files": len(csv_files),
                        "json_files": len(json_files),
                        "symbols": len(type_symbols),
                        "size": type_size,
                        "size_mb": round(type_size / (1024 * 1024), 2),
                    }

                    all_symbols.update(type_symbols)
                    total_size += type_size
                    summary["total_files"] += len(all_files)
                else:
                    summary["news_types"][news_type] = {
                        "name": type_name,
                        "files": 0,
                        "csv_files": 0,
                        "json_files": 0,
                        "symbols": 0,
                        "size": 0,
                        "size_mb": 0,
                    }

            summary["total_symbols"] = len(all_symbols)
            summary["data_size"] = total_size
            summary["data_size_mb"] = round(total_size / (1024 * 1024), 2)

            # 如果没有数据文件
            if summary["total_files"] == 0:
                summary["status"] = "empty"

            # 尝试获取日期范围（从第一个有数据的类型）
            for news_type in self.news_data_types.keys():
                type_dir = self.news_data_dir / news_type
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
                f"新闻数据概要获取完成: {summary['total_files']} 个文件, "
                f"{summary['data_size_mb']} MB, {len(summary['news_types'])} 种类型"
            )
            return summary

        except Exception as e:
            self.logger.error(f"获取新闻数据概要失败: {e}")
            return {
                "total_files": 0,
                "total_symbols": 0,
                "data_size": 0,
                "data_size_mb": 0,
                "news_types": {},
                "latest_date": None,
                "earliest_date": None,
                "status": "error",
                "error": str(e),
            }

    def get_supported_news_types(self) -> dict[str, str]:
        """获取支持的新闻数据类型

        Returns:
            Dict[str, str]: 新闻数据类型映射
        """
        return self.news_data_types.copy()
