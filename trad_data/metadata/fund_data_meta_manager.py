"""资金数据元信息管理器

专门处理资金数据的元信息管理，包括：
- 扫描资金数据目录
- 从CSV文件中提取日期范围
- 支持增量更新检测
"""

import re
from datetime import datetime
from pathlib import Path

import pandas as pd

from .data_meta_manager import DataMetaManager
from .metadata_config import DATA_TYPE_CONFIGS


class FundDataMetaManager(DataMetaManager):
    """资金数据元信息管理器

    专门处理资金数据的元信息管理功能。
    """

    def _initialize(self, **kwargs) -> None:
        """初始化资金数据元信息管理器"""
        super()._initialize(data_type="fund", **kwargs)

        # 获取资金数据配置
        config = DATA_TYPE_CONFIGS.get("fund", {})

        # 资金数据特定配置
        fund_data_path = self.get_config_value("fund_data_path", "/app/trad_data/unified/raw/fund")
        self.data_root = Path(fund_data_path)

        # 支持的文件模式
        self.file_patterns = config.get(
            "file_patterns",
            ["*.csv", "*fund*.csv", "*capital*.csv", "*money*.csv"],
        )

        # 日期列名候选
        self.date_columns = config.get(
            "date_columns",
            ["date", "Date", "DATE", "trade_date", "trading_date", "日期", "交易日期"],
        )

        # 资金数据类型 - 扩展支持新的资金数据类型
        self.fund_data_types = config.get(
            "fund_data_types",
            [
                "moneyflow",
                "capital_flow",
                "main_money",
                "retail_money",
                "dragon_tiger_list",
                "institutional_flow",
            ],
        )

        self.logger.info("资金数据元信息管理器初始化完成")

    def get_data_directory(self) -> Path:
        """获取资金数据目录路径

        Returns:
            资金数据目录路径

        """
        return self.data_root

    def scan_data_files(self) -> list[Path]:
        """扫描资金数据文件

        Returns:
            资金数据文件路径列表

        """
        data_files = []

        if not self.data_root.exists():
            self.logger.warning(f"资金数据目录不存在: {self.data_root}")
            return data_files

        # 扫描所有支持的文件模式
        for pattern in self.file_patterns:
            files = list(self.data_root.rglob(pattern))
            data_files.extend(files)

        # 去重并排序
        data_files = list(set(data_files))
        data_files.sort()

        self.logger.info(f"扫描到{len(data_files)}个资金数据文件")
        return data_files

    def extract_date_from_file(self, file_path: Path) -> tuple[datetime, datetime] | None:
        """从资金数据文件中提取日期范围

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

        # 常见的日期格式模式
        date_patterns = [
            # YYYYMMDD格式
            r"(\d{8})",
            # YYYY-MM-DD格式
            r"(\d{4}-\d{2}-\d{2})",
            # YYYY_MM_DD格式
            r"(\d{4}_\d{2}_\d{2})",
            # 日期范围格式：YYYYMMDD_YYYYMMDD
            r"(\d{8})_(\d{8})",
            # 日期范围格式：YYYY-MM-DD_YYYY-MM-DD
            r"(\d{4}-\d{2}-\d{2})_(\d{4}-\d{2}-\d{2})",
        ]

        for pattern in date_patterns:
            matches = re.findall(pattern, filename)
            if matches:
                try:
                    if len(matches[0]) == 2:  # 日期范围
                        start_str, end_str = matches[0]
                        start_date = self._parse_date_string(start_str)
                        end_date = self._parse_date_string(end_str)
                        if start_date and end_date:
                            return (start_date, end_date)
                    else:  # 单个日期
                        date_str = matches[0] if isinstance(matches[0], str) else matches[0][0]
                        date_obj = self._parse_date_string(date_str)
                        if date_obj:
                            return (date_obj, date_obj)
                except Exception:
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
            # 读取CSV文件的前几行和后几行来确定日期范围
            df = pd.read_csv(file_path, nrows=10)  # 先读取前10行

            # 查找可能的日期列
            date_columns = self._find_date_columns(df)
            if not date_columns:
                return None

            # 使用第一个日期列
            date_col = date_columns[0]

            # 读取完整文件以获取日期范围
            full_df = pd.read_csv(file_path)
            if date_col not in full_df.columns or full_df.empty:
                return None

            # 转换日期列
            full_df[date_col] = pd.to_datetime(full_df[date_col], errors="coerce")

            # 过滤掉无效日期
            valid_dates = full_df[date_col].dropna()
            if valid_dates.empty:
                return None

            # 获取最小和最大日期
            min_date = valid_dates.min().to_pydatetime()
            max_date = valid_dates.max().to_pydatetime()

            return (min_date, max_date)

        except Exception as e:
            self.logger.debug(f"从文件内容提取日期失败: {e}")
            return None

    def _find_date_columns(self, df: pd.DataFrame) -> list[str]:
        """查找可能的日期列

        Args:
            df: DataFrame

        Returns:
            可能的日期列名列表

        """
        date_columns = []

        # 常见的日期列名
        common_date_names = [
            "date",
            "Date",
            "DATE",
            "time",
            "Time",
            "TIME",
            "datetime",
            "DateTime",
            "DATETIME",
            "trade_date",
            "trading_date",
            "日期",
            "时间",
            "交易日期",
        ]

        for col in df.columns:
            # 检查列名是否包含日期相关关键词
            if (
                any(name in str(col).lower() for name in ["date", "time", "日期", "时间"])
                or col in common_date_names
            ):
                date_columns.append(col)
            # 检查列的内容是否像日期
            else:
                try:
                    sample_values = df[col].dropna().head(3)
                    if not sample_values.empty:
                        # 尝试解析前几个值
                        parsed_count = 0
                        for value in sample_values:
                            try:
                                pd.to_datetime(str(value))
                                parsed_count += 1
                            except Exception:
                                pass

                        # 如果大部分值都能解析为日期，认为是日期列
                        if parsed_count >= len(sample_values) * 0.8:
                            date_columns.append(col)
                except Exception:
                    pass

        return date_columns

    def _parse_date_string(self, date_str: str) -> datetime | None:
        """解析日期字符串

        Args:
            date_str: 日期字符串

        Returns:
            解析后的日期对象或None

        """
        # 常见的日期格式
        date_formats = [
            "%Y%m%d",
            "%Y-%m-%d",
            "%Y_%m_%d",
            "%Y/%m/%d",
            "%Y.%m.%d",
        ]

        for fmt in date_formats:
            try:
                return datetime.strptime(date_str, fmt)
            except ValueError:
                continue

        # 尝试使用pandas的通用日期解析
        try:
            return pd.to_datetime(date_str).to_pydatetime()
        except Exception:
            return None

    def get_latest_data_date(self) -> datetime | None:
        """获取最新数据日期

        Returns:
            最新数据日期或None

        """
        date_range = self.get_date_range()
        if date_range:
            return date_range[1]  # 返回结束日期
        return None

    def is_data_up_to_date(self, days_threshold: int = 1) -> bool:
        """检查数据是否为最新

        Args:
            days_threshold: 天数阈值，默认1天

        Returns:
            数据是否为最新

        """
        latest_date = self.get_latest_data_date()
        if not latest_date:
            return False

        # 计算与当前日期的差距
        days_diff = (datetime.now() - latest_date).days
        return days_diff <= days_threshold

    def get_data_coverage_summary(self) -> dict:
        """获取数据覆盖情况摘要

        Returns:
            数据覆盖情况摘要

        """
        metadata = self.get_metadata()
        summary = metadata.get("summary", {})

        # 添加资金数据特定的摘要信息
        date_range = self.get_date_range()
        latest_date = self.get_latest_data_date()

        coverage_summary = {
            "data_type": "资金数据",
            "file_count": summary.get("file_count", 0),
            "total_size_mb": summary.get("total_size_mb", 0),
            "date_range_days": summary.get("date_range_days", 0),
            "is_up_to_date": self.is_data_up_to_date(),
            "latest_data_date": latest_date.strftime("%Y-%m-%d") if latest_date else None,
            "data_status": "✅ 数据完整" if summary.get("status") == "healthy" else "⚠️ 存在问题",
            "quality_issues_count": summary.get("quality_issues_count", 0),
        }

        if date_range:
            coverage_summary["start_date"] = date_range[0].strftime("%Y-%m-%d")
            coverage_summary["end_date"] = date_range[1].strftime("%Y-%m-%d")

        return coverage_summary

    def get_summary_statistics(self) -> dict:
        """获取资金数据统一摘要统计信息

        Returns:
            统一格式的摘要统计字典，包含资金数据特定信息

        """
        # 调用基类方法获取标准统计信息
        statistics = super().get_summary_statistics()

        # 覆盖数据类型为中文描述
        statistics["data_type"] = "资金数据"

        # 添加资金数据特定的统计信息
        statistics["is_up_to_date_custom"] = self.is_data_up_to_date()

        # 添加数据状态描述
        if statistics["status"] == "healthy":
            statistics["data_status"] = "✅ 数据完整"
        else:
            statistics["data_status"] = "⚠️ 存在问题"

        return statistics

    def extract_symbol_from_filename(self, file_path: Path) -> str | None:
        """从文件名中提取股票代码

        Args:
            file_path: 文件路径

        Returns:
            股票代码或None

        """
        filename = file_path.stem

        # 资金数据文件名格式: {symbol}_{data_type}_{date}.csv
        parts = filename.split("_")
        if len(parts) >= 2:
            return parts[0]  # 第一部分是股票代码

        return None

    def extract_data_type_from_filename(self, file_path: Path) -> str | None:
        """从文件名中提取数据类型

        Args:
            file_path: 文件路径

        Returns:
            数据类型或None

        """
        filename = file_path.stem

        # 资金数据文件名格式: {symbol}_{data_type}_{date}.csv
        parts = filename.split("_")
        if len(parts) >= 2:
            data_type = parts[1]  # 第二部分是数据类型
            if data_type in self.fund_data_types:
                return data_type

        return None

    def _validate_fund_data_quality(self, file_path: Path) -> list[str]:
        """验证资金数据质量

        Args:
            file_path: 文件路径

        Returns:
            质量问题列表

        """
        issues = []

        try:
            df = pd.read_csv(file_path, nrows=100)  # 只检查前100行以提高性能

            # 检查必要的资金数据列
            required_columns = ["net_amount", "buy_amount", "sell_amount"]
            missing_columns = []

            for col in required_columns:
                # 尝试不同的列名变体
                variants = [
                    col,
                    col.upper(),
                    col.capitalize(),
                    col.replace("_", ""),
                    col.replace("_", " "),
                    f"{col}_value",
                    f"{col}_money",
                ]
                if not any(variant in df.columns for variant in variants):
                    missing_columns.append(col)

            if missing_columns:
                issues.append(f"缺少必要列: {', '.join(missing_columns)}")

            # 检查资金数据的合理性
            amount_columns = [
                col
                for col in df.columns
                if any(
                    amount_col in col.lower() for amount_col in ["amount", "money", "value", "flow"]
                )
            ]
            for col in amount_columns:
                if col in df.columns:
                    if df[col].isnull().sum() > len(df) * 0.1:  # 超过10%的空值
                        issues.append(f"列{col}空值过多: {df[col].isnull().sum()}/{len(df)}")

                    # 检查是否有异常的负值或零值
                    if df[col].dtype in ["int64", "float64"]:
                        zero_count = (df[col] == 0).sum()
                        if zero_count > len(df) * 0.5:  # 超过50%的零值
                            issues.append(f"列{col}零值过多: {zero_count}/{len(df)}")

        except Exception as e:
            issues.append(f"读取文件失败: {e!s}")

        return issues

    # ========== UnifiedBaseManager 抽象方法实现 ==========

    def _post_stop(self) -> None:
        """停止后处理"""
        pass
