"""股票基本面数据元信息管理器

专门处理股票基本面数据的元信息管理，包括：
- 扫描股票基本面数据目录
- 从CSV文件中提取财务数据范围
- 支持增量更新检测
- 支持财务指标数据质量检查
"""

import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .data_meta_manager import DataMetaManager
from .metadata_config import DATA_TYPE_CONFIGS


class StockFundamentalDataMetaManager(DataMetaManager):
    """股票基本面数据元信息管理器

    专门处理股票基本面数据的元信息管理功能。
    """

    def _initialize(self) -> None:
        """初始化股票基本面数据元信息管理器"""
        self._initialize_common(data_type="stock_fundamental")

        # 获取股票基本面数据配置
        config = DATA_TYPE_CONFIGS.get("stock_fundamental", {})

        # 股票基本面数据特定配置
        self.data_root = Path(
            config.get("data_directory", "/app/trad_data/unified/raw/stock/fundamental"),
        )

        # 支持的文件模式
        self.file_patterns = config.get(
            "file_patterns",
            [
                "*fundamental*.csv",
                "*_fundamental.csv",
                "*financial*.csv",
                "*balance*.csv",
                "*income*.csv",
                "*cashflow*.csv",
                "*.csv",
            ],
        )

        # 日期列名候选（基本面数据通常是季度或年度数据）
        self.date_columns = config.get(
            "date_columns",
            [
                "report_date",
                "end_date",
                "period",
                "quarter",
                "year",
                "date",
                "Date",
                "DATE",
                "报告期",
                "期间",
            ],
        )

        # 关键数据列（基本面数据特有）
        self.key_columns = config.get(
            "key_columns",
            [
                "total_revenue",
                "net_income",
                "total_assets",
                "total_equity",
                "eps",
                "roe",
                "roa",
                "debt_ratio",
            ],
        )

        self.logger.info("股票基本面数据元信息管理器初始化完成")

    def get_data_directory(self) -> Path:
        """获取股票基本面数据目录路径

        Returns:
            股票基本面数据目录路径

        """
        return self.data_root

    def scan_data_files(self) -> list[Path]:
        """扫描股票基本面数据文件

        Returns:
            股票基本面数据文件路径列表

        """
        data_files: list[Path] = []

        if not self.data_root.exists():
            self.logger.warning(f"股票基本面数据目录不存在: {self.data_root}")
            return data_files

        # 扫描所有支持的文件模式
        for pattern in self.file_patterns:
            files = list(self.data_root.rglob(pattern))
            data_files.extend(files)

        # 去重并排序
        data_files = list(set(data_files))
        data_files.sort()

        self.logger.info(f"扫描到{len(data_files)}个股票基本面数据文件")
        return data_files

    def _extract_date_from_content_legacy(
        self,
        file_path: Path,
    ) -> tuple[datetime | None, datetime | None]:
        """从文件内容中提取报告期范围

        Args:
            file_path: 文件路径

        Returns:
            (开始报告期, 结束报告期) 元组，如果无法提取则返回 (None, None)

        """
        try:
            # 读取CSV文件的前几行和后几行来确定报告期范围
            df_head = pd.read_csv(file_path, nrows=10)
            df_tail = pd.read_csv(file_path).tail(10)

            # 尝试找到日期列
            date_column = None
            for col in self.date_columns:
                if col in df_head.columns:
                    date_column = col
                    break

            if not date_column:
                self.logger.warning(f"文件 {file_path} 中未找到日期列")
                return None, None

            # 提取日期范围
            dates_head = pd.to_datetime(df_head[date_column], errors="coerce")
            dates_tail = pd.to_datetime(df_tail[date_column], errors="coerce")

            all_dates = pd.concat([dates_head, dates_tail]).dropna()

            if len(all_dates) == 0:
                return None, None

            start_date = all_dates.min().to_pydatetime()
            end_date = all_dates.max().to_pydatetime()

            return start_date, end_date

        except Exception as e:
            self.logger.error(f"从文件 {file_path} 提取日期时出错: {e!s}")
            return None, None

    def _validate_stock_data_quality(self, file_path: Path) -> dict[str, Any]:
        """验证股票基本面数据质量

        Args:
            file_path: 文件路径

        Returns:
            质量检查结果字典

        """
        quality_result: dict[str, Any] = {
            "quality_score": 0.0,
            "issues": [],
            "warnings": [],
            "info": [],
        }

        try:
            # 读取数据文件
            df = pd.read_csv(file_path)

            if df.empty:
                quality_result["issues"].append("数据文件为空")
                return quality_result

            # 检查必要的列是否存在
            missing_columns: list[str] = []
            for col in self.key_columns:
                if col not in df.columns:
                    missing_columns.append(col)

            if missing_columns:
                quality_result["warnings"].append(f"缺少关键列: {', '.join(missing_columns)}")

            # 检查财务数据的合理性
            financial_columns = ["total_revenue", "net_income", "total_assets", "total_equity"]
            existing_financial_cols = [col for col in financial_columns if col in df.columns]

            if existing_financial_cols:
                for col in existing_financial_cols:
                    # 财务数据可以为负数（如净利润亏损），但不应该有极端异常值
                    if df[col].isnull().sum() > 0:
                        quality_result["warnings"].append(f"{col}列存在空值")

                    # 检查是否有异常大的数值（可能是数据错误）
                    if col in ["total_assets", "total_equity"] and (df[col] < 0).any():
                        quality_result["warnings"].append(f"{col}列存在负数，可能不合理")

            # 检查财务比率数据
            ratio_columns = ["eps", "roe", "roa", "debt_ratio"]
            existing_ratio_cols = [col for col in ratio_columns if col in df.columns]

            if existing_ratio_cols:
                for col in existing_ratio_cols:
                    if df[col].isnull().sum() > 0:
                        quality_result["warnings"].append(f"{col}列存在空值")

                    # 检查比率数据的合理性
                    if col == "debt_ratio" and ((df[col] < 0) | (df[col] > 1)).any():
                        quality_result["warnings"].append("债务比率超出合理范围[0,1]")
                    elif col in ["roe", "roa"] and (abs(df[col]) > 1).any():
                        quality_result["warnings"].append(f"{col}存在异常值（绝对值>1）")

            # 检查日期列
            date_column = None
            for col in self.date_columns:
                if col in df.columns:
                    date_column = col
                    break

            if date_column:
                try:
                    pd.to_datetime(df[date_column])
                    quality_result["info"].append("报告期格式正确")

                    # 检查报告期的合理性（基本面数据通常是季度数据）
                    dates = pd.to_datetime(df[date_column]).sort_values()
                    if len(dates) > 1:
                        date_diffs = dates.diff().dropna()
                        median_diff = date_diffs.median()

                        # 检查是否符合季度报告的特征
                        if median_diff.days > 100:  # 大于100天，可能是季度或年度数据
                            quality_result["info"].append("数据频率符合基本面数据特征")
                        else:
                            quality_result["warnings"].append("数据频率过高，可能不是基本面数据")

                except Exception:
                    quality_result["issues"].append("报告期格式不正确")
            else:
                quality_result["warnings"].append("未找到报告期列")

            # 检查股票代码列
            stock_code_columns = ["stock_code", "symbol", "code", "股票代码"]
            has_stock_code = any(col in df.columns for col in stock_code_columns)

            if has_stock_code:
                quality_result["info"].append("包含股票代码信息")
            else:
                quality_result["warnings"].append("未找到股票代码列")

            # 计算质量评分
            # total_checks = 8  # 总检查项数
            issues_count = len(quality_result["issues"])
            warnings_count = len(quality_result["warnings"])

            # 评分逻辑：严重问题扣分更多
            score = 1.0 - (issues_count * 0.3 + warnings_count * 0.1)
            quality_result["quality_score"] = max(0.0, min(1.0, score))

        except Exception as e:
            quality_result["issues"].append(f"质量检查时出错: {e!s}")
            quality_result["quality_score"] = 0.0

        return quality_result

    def extract_date_from_file(self, file_path: Path) -> tuple[datetime, datetime] | None:
        """从股票基本面数据文件中提取日期范围

        Args:
            file_path: 文件路径

        Returns:
            (开始日期, 结束日期) 或 None（如果无法提取）

        """
        try:
            # 首先尝试从文件名中提取日期
            date_range = self._extract_date_from_filename(file_path)
            if date_range:
                return date_range

            # 如果文件名中没有日期信息，尝试从文件内容中提取
            return self._extract_date_from_content(file_path)

        except Exception as e:
            self.logger.warning(f"从文件{file_path}提取日期失败: {e}")
            return None

    def _extract_date_from_filename(self, file_path: Path) -> tuple[datetime, datetime] | None:
        """从文件名中提取日期范围

        Args:
            file_path: 文件路径

        Returns:
            (开始日期, 结束日期) 或 None

        """
        filename = file_path.stem

        # 基本面数据文件名模式
        patterns = [
            # 格式: fundamental_YYYYMMDD.csv 或 YYYYMMDD_fundamental.csv
            r"(\d{8})",
            # 格式: fundamental_YYYY-MM-DD.csv
            r"(\d{4}-\d{2}-\d{2})",
            # 格式: fundamental_YYYY_MM_DD.csv
            r"(\d{4}_\d{2}_\d{2})",
            # 格式: fundamental_20240101_20241231.csv (日期范围)
            r"(\d{8})_(\d{8})",
            # 格式: YYYYQ1.csv (季度数据)
            r"(\d{4})Q([1-4])",
        ]

        for pattern in patterns:
            matches = re.findall(pattern, filename)
            if matches:
                try:
                    if "Q" in pattern:  # 季度格式
                        year, quarter = matches[0]
                        year = int(year)
                        quarter = int(quarter)
                        # 计算季度的开始和结束日期
                        if quarter == 1:
                            start_date = datetime(year, 1, 1)
                            end_date = datetime(year, 3, 31)
                        elif quarter == 2:
                            start_date = datetime(year, 4, 1)
                            end_date = datetime(year, 6, 30)
                        elif quarter == 3:
                            start_date = datetime(year, 7, 1)
                            end_date = datetime(year, 9, 30)
                        else:  # quarter == 4
                            start_date = datetime(year, 10, 1)
                            end_date = datetime(year, 12, 31)
                        return (start_date, end_date)
                    if len(matches[0]) == 2:  # 日期范围格式
                        start_str, end_str = matches[0]
                        start_date = datetime.strptime(start_str, "%Y%m%d")
                        end_date = datetime.strptime(end_str, "%Y%m%d")
                        return (start_date, end_date)
                    # 单个日期
                    date_str = matches[0] if isinstance(matches[0], str) else matches[0][0]
                    if "-" in date_str:
                        date = datetime.strptime(date_str, "%Y-%m-%d")
                    elif "_" in date_str:
                        date = datetime.strptime(date_str, "%Y_%m_%d")
                    else:
                        date = datetime.strptime(date_str, "%Y%m%d")
                    return (date, date)
                except ValueError as e:
                    self.logger.debug(f"日期解析失败: {e}")
                    continue

        return None

    def _extract_date_from_content(self, file_path: Path) -> tuple[datetime, datetime] | None:
        """从文件内容中提取日期范围

        Args:
            file_path: 文件路径

        Returns:
            (开始日期, 结束日期) 或 None

        """
        try:
            # 读取CSV文件的前几行来确定日期范围
            df_head = pd.read_csv(file_path, nrows=10)

            # 查找日期列（基本面数据可能有报告期、公告日期等）
            date_column = None
            for col in self.date_columns:
                if col in df_head.columns:
                    date_column = col
                    break

            if not date_column:
                # 尝试自动识别日期列
                for col in df_head.columns:
                    if df_head[col].dtype == "object":
                        try:
                            pd.to_datetime(df_head[col].iloc[0])
                            date_column = col
                            break
                        except (ValueError, TypeError):
                            continue

            if not date_column:
                self.logger.warning(f"文件{file_path}中未找到日期列")
                return None

            # 读取完整文件以获取日期范围
            df = pd.read_csv(file_path)
            dates = pd.to_datetime(df[date_column])

            start_date = dates.min().to_pydatetime()
            end_date = dates.max().to_pydatetime()

            return (start_date, end_date)

        except Exception as e:
            self.logger.warning(f"从文件内容提取日期失败: {e}")
            return None

    def get_data_coverage_summary(self) -> dict:
        """获取股票基本面数据覆盖范围摘要

        Returns:
            数据覆盖摘要字典

        """
        metadata = self.get_metadata()

        summary = {
            "data_type": "股票基本面数据",
            "file_count": metadata.get("file_count", 0),
            "total_size_mb": round(metadata.get("total_size_mb", 0.0), 2),
            "date_range": metadata.get("date_range", {}),
            "quality_score": metadata.get("summary", {}).get("quality_score", 0.0),
            "status": metadata.get("summary", {}).get("status", "unknown"),
            "last_update": metadata.get("updated_at"),
        }

        return summary

    def get_summary_statistics(self) -> dict:
        """获取股票基本面数据统一摘要统计信息

        Returns:
            统一格式的摘要统计字典，包含基本面数据特定信息

        """
        # 调用基类方法获取标准统计信息
        statistics = super().get_summary_statistics()

        # 添加股票基本面数据特定的统计信息
        metadata = self.get_metadata()
        summary = metadata.get("summary", {})

        # 覆盖数据类型为中文描述
        statistics["data_type"] = "股票基本面数据"

        # 添加基本面特定的质量评分
        statistics["quality_score"] = summary.get("quality_score", 0.0)

        # 添加基本面数据特有的统计信息
        if "files" in metadata:
            # 计算平均文件大小
            file_count = statistics["file_count"]
            if file_count > 0:
                statistics["avg_file_size_mb"] = round(statistics["total_size_mb"] / file_count, 2)
            else:
                statistics["avg_file_size_mb"] = 0.0

        return statistics

    def is_implemented(self) -> bool:
        """检查管理器是否已实现

        Returns:
            True表示已实现

        """
        return True

    # ========== UnifiedBaseManager 抽象方法实现 ==========
