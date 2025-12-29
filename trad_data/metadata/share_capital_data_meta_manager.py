"""股本数据元信息管理器

专门处理股本数据的元信息管理，包括：
- 扫描股本数据目录
- 从CSV文件中提取日期范围
- 支持增量更新检测
- 支持股本数据质量检查
"""

import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .data_meta_manager import DataMetaManager
from .metadata_config import DATA_TYPE_CONFIGS


class ShareCapitalDataMetaManager(DataMetaManager):
    """股本数据元信息管理器

    专门处理股本数据的元信息管理功能。
    """

    def _initialize(self) -> None:
        """初始化股本数据元信息管理器"""
        self._initialize_common(data_type="share_capital")

        # 获取股本数据配置并合并到self.config中
        share_capital_config = DATA_TYPE_CONFIGS.get("share_capital", {})
        self.config.update(share_capital_config)

        # 股本数据特定配置
        self.data_root = Path(
            share_capital_config.get(
                "data_directory",
                "/app/trad_data/unified/raw/stock/fundamental",
            ),
        )
        # 为了兼容性，同时设置data_directory属性
        self.data_directory = self.data_root

        # 支持的文件模式
        self.file_patterns = share_capital_config.get(
            "file_patterns",
            ["*share_capital*.csv", "*daily_basic*.csv", "*fundamental*.csv", "*basic_info*.csv"],
        )

        # 日期列名候选
        self.date_columns = share_capital_config.get(
            "date_columns",
            ["date", "Date", "DATE", "trade_date", "trading_date", "日期", "交易日期"],
        )

        # 股本数据关键字段
        self.key_columns = share_capital_config.get(
            "key_columns",
            [
                "total_shares",
                "float_shares",
                "free_shares",  # 股本字段
                "total_market_value",
                "float_market_value",  # 市值字段
                "pe_ratio",
                "pb_ratio",
                "ps_ratio",
                "pcf_ratio",  # 估值字段
            ],
        )

        self.logger.info("股本数据元信息管理器初始化完成")

        # 本地短 TTL 缓存（用于减少高频 UI/接口调用时的重复扫描）
        self._cached_metadata: dict[str, Any] | None = None
        self._cache_timestamp: float = 0.0

    def _scan_data_files(self) -> list[Path]:
        """内部方法：扫描股本数据文件（为了兼容测试）

        Returns:
            股本数据文件路径列表

        """
        return self.scan_data_files()

    def _extract_date_range_from_file(
        self,
        file_path: str,
    ) -> tuple[str | None, str | None]:
        """从文件中提取日期范围（为了兼容测试）

        Args:
            file_path: 文件路径

        Returns:
            (开始日期, 结束日期) 字符串格式；如果无法提取则返回 (None, None)

        """
        date_range = self.extract_date_from_file(Path(file_path))
        if date_range:
            start_date, end_date = date_range
            return start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d")
        return None, None

    def _validate_share_capital_data(self, df: pd.DataFrame) -> list[dict[str, Any]]:
        """验证股本数据

        Args:
            df: 股本数据DataFrame

        Returns:
            问题列表

        """
        issues = []

        # 检查负值
        numeric_columns = [
            "total_shares",
            "float_shares",
            "free_shares",
            "total_market_value",
            "float_market_value",
        ]

        for col in numeric_columns:
            if col in df.columns:
                negative_mask = df[col] < 0
                if negative_mask.any():
                    issues.append(
                        {
                            "type": "data_quality",
                            "severity": "error",
                            "description": f"{col}存在负值",
                            "count": negative_mask.sum(),
                        },
                    )

        # 检查市值逻辑
        if "total_market_value" in df.columns and "float_market_value" in df.columns:
            invalid_mv_mask = df["float_market_value"] > df["total_market_value"]
            if invalid_mv_mask.any():
                issues.append(
                    {
                        "type": "logic_error",
                        "severity": "error",
                        "description": "流通市值大于总市值",
                        "count": invalid_mv_mask.sum(),
                    },
                )

        # 检查股本逻辑
        if "total_shares" in df.columns and "float_shares" in df.columns:
            invalid_shares_mask = df["float_shares"] > df["total_shares"]
            if invalid_shares_mask.any():
                issues.append(
                    {
                        "type": "logic_error",
                        "severity": "error",
                        "description": "流通股本大于总股本",
                        "count": invalid_shares_mask.sum(),
                    },
                )

        # 检查估值比率
        ratio_columns = ["pe_ratio", "pb_ratio", "ps_ratio"]
        for col in ratio_columns:
            if col in df.columns:
                # 检查负值或异常值
                if col == "pe_ratio":
                    invalid_mask = (df[col] < 0) | (df[col] > 1000)
                elif col == "pb_ratio" or col == "ps_ratio":
                    invalid_mask = (df[col] < 0) | (df[col] > 100)

                if invalid_mask.any():
                    issues.append(
                        {
                            "type": "data_quality",
                            "severity": "warning",
                            "description": f"估值比率{col}存在异常值",
                            "count": invalid_mask.sum(),
                        },
                    )

        return issues

    def refresh_cache(self) -> None:
        """刷新缓存"""
        # 清除本地缓存
        self._cached_metadata = None
        self._cache_timestamp = 0.0

        # 调用基类的缓存清理方法
        super().clear_cache()

        # 强制重新计算元数据
        self.get_metadata(force_refresh=True)

    def get_metadata(self, force_refresh: bool = False) -> dict[str, Any]:
        """获取元数据信息（在基类口径上增加 5 分钟短缓存）"""
        if (
            not force_refresh
            and self._cached_metadata is not None
            and time.time() - self._cache_timestamp < 300
        ):
            return self._cached_metadata

        metadata = super().get_metadata(force_refresh=force_refresh)

        self._cached_metadata = metadata
        self._cache_timestamp = time.time()
        return metadata

    def _calculate_quality_score(self, files: list[Path]) -> float:
        """计算数据质量评分"""
        if not files:
            return 0.0

        # 简单的质量评分算法
        score = 85.0  # 基础分

        # 根据文件数量调整
        if len(files) >= 10:
            score += 10
        elif len(files) >= 5:
            score += 5

        return min(score, 100.0)

    def get_data_directory(self) -> Path:
        """获取股本数据目录路径

        Returns:
            股本数据目录路径

        """
        return self.data_root

    def scan_data_files(self) -> list[Path]:
        """扫描股本数据文件

        Returns:
            股本数据文件路径列表

        """
        data_files: list[Path] = []

        # 支持动态目录（用于测试）
        scan_dir = getattr(self, "data_directory", self.data_root)
        if isinstance(scan_dir, str):
            scan_dir = Path(scan_dir)

        if not scan_dir.exists():
            self.logger.warning(f"股本数据目录不存在: {scan_dir}")
            return data_files

        # 扫描所有支持的文件模式
        for pattern in self.file_patterns:
            files = list(scan_dir.rglob(pattern))
            data_files.extend(files)

        # 去重并排序
        data_files = list(set(data_files))
        data_files.sort()

        self.logger.info(f"扫描到{len(data_files)}个股本数据文件")
        return data_files

    def extract_date_from_file(self, file_path: Path) -> tuple[datetime, datetime] | None:
        """从股本数据文件中提取日期范围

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
            self.logger.error(f"从文件{file_path}提取日期失败: {e}")
            return None

    def _extract_date_from_filename(self, file_path: Path) -> tuple[datetime, datetime] | None:
        """从文件名中提取日期范围

        Args:
            file_path: 文件路径

        Returns:
            (开始日期, 结束日期) 或 None

        """
        import re

        filename = file_path.name

        # 匹配YYYYMMDD格式的日期
        date_pattern = r"(\d{8})"
        matches = re.findall(date_pattern, filename)

        if matches:
            try:
                # 如果只有一个日期，假设是单日数据
                if len(matches) == 1:
                    date_str = matches[0]
                    date = datetime.strptime(date_str, "%Y%m%d")
                    return (date, date)
                # 如果有多个日期，取第一个和最后一个作为范围
                if len(matches) >= 2:
                    start_date = datetime.strptime(matches[0], "%Y%m%d")
                    end_date = datetime.strptime(matches[-1], "%Y%m%d")
                    return (start_date, end_date)
            except ValueError:
                pass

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
            df_head = pd.read_csv(file_path, nrows=10)

            # 查找日期列
            date_column = None
            for col_name in self.date_columns:
                if col_name in df_head.columns:
                    date_column = col_name
                    break

            if not date_column:
                return None

            # 读取完整文件来获取日期范围
            df = pd.read_csv(file_path)

            if date_column not in df.columns or df.empty:
                return None

            # 转换日期列
            df[date_column] = pd.to_datetime(df[date_column], errors="coerce")
            df = df.dropna(subset=[date_column])

            if df.empty:
                return None

            start_date = df[date_column].min()
            end_date = df[date_column].max()

            return (start_date.to_pydatetime(), end_date.to_pydatetime())

        except Exception as e:
            self.logger.error(f"从文件内容提取日期失败: {e}")
            return None

    def _validate_stock_data_quality(self, df: pd.DataFrame, file_path: Path) -> float:
        """验证股本数据质量

        Args:
            df: 数据DataFrame
            file_path: 文件路径

        Returns:
            float: 质量评分 (0-1)

        """
        if df.empty:
            return 0.0

        # 使用新的DataQualityStandards进行验证
        from trad_data.data_interface import DataQualityStandards

        try:
            validation_result = DataQualityStandards.validate_share_capital_data(df)
            return validation_result["quality_score"]
        except Exception as e:
            self.logger.warning(f"股本数据质量验证失败 {file_path}: {e!s}")
            return 0.0

    def get_data_quality_details(self, file_path: Path) -> dict:
        """获取数据质量详细信息

        Args:
            file_path: 文件路径

        Returns:
            dict: 质量详细信息

        """
        try:
            df = pd.read_csv(file_path, nrows=1000)  # 读取前1000行进行质量检查
            from trad_data.data_interface import DataQualityStandards

            return DataQualityStandards.validate_share_capital_data(df)
        except Exception as e:
            self.logger.error(f"获取数据质量详情失败 {file_path}: {e!s}")
            return {
                "is_valid": False,
                "quality_score": 0.0,
                "issues": [f"文件读取失败: {e!s}"],
                "warnings": [],
                "statistics": {},
            }

    def _extract_symbol_from_filename(self, filename: str) -> str | None:
        """从文件名中提取股票代码

        Args:
            filename: 文件名

        Returns:
            Optional[str]: 股票代码，如果无法提取则返回None

        """
        # 尝试匹配股票代码模式
        patterns = [
            r"(\d{6})",  # 6位数字
            r"(\d{6}\.[A-Z]{2})",  # 6位数字.交易所代码
            r"([A-Z]{2}\d{6})",  # 交易所代码+6位数字
        ]

        for pattern in patterns:
            match = re.search(pattern, filename)
            if match:
                return match.group(1)

        return None

    def get_data_summary_by_symbol(self, symbol: str) -> dict:
        """获取指定股票的股本数据摘要

        Args:
            symbol: 股票代码

        Returns:
            dict: 数据摘要

        """
        summary: dict[str, Any] = {
            "symbol": symbol,
            "file_count": 0,
            "date_range": {"start_date": None, "end_date": None},
            "data_points": 0,
            "quality_score": 0.0,
            "last_update": None,
        }

        if not self.data_root.exists():
            return summary

        # 查找包含该股票代码的文件
        matching_files: list[Path] = []
        for pattern in self.file_patterns:
            for file_path in self.data_root.rglob(pattern):
                if (
                    symbol in file_path.name
                    or self._extract_symbol_from_filename(file_path.name) == symbol
                ):
                    matching_files.append(file_path)

        if not matching_files:
            return summary

        summary["file_count"] = len(matching_files)
        all_dates: list[datetime] = []
        total_quality = 0.0
        total_data_points = 0
        latest_mtime = None

        for file_path in matching_files:
            try:
                df = pd.read_csv(file_path)
                if df.empty:
                    continue

                # 提取日期范围
                date_col = self._find_date_column(df)
                if date_col:
                    dates = pd.to_datetime(df[date_col], errors="coerce").dropna()
                    if not dates.empty:
                        for date_value in dates.tolist():
                            if isinstance(date_value, datetime):
                                all_dates.append(date_value)
                            elif hasattr(date_value, "to_pydatetime"):
                                all_dates.append(date_value.to_pydatetime())

                # 计算质量评分
                quality = self._validate_stock_data_quality(df, file_path)
                total_quality += quality
                total_data_points += len(df)

                # 获取文件修改时间
                mtime = datetime.fromtimestamp(file_path.stat().st_mtime)
                if latest_mtime is None or mtime > latest_mtime:
                    latest_mtime = mtime

            except Exception as e:
                self.logger.warning(f"处理文件 {file_path} 时出错: {e}")
                continue

        # 设置日期范围
        if all_dates:
            summary["date_range"]["start_date"] = min(all_dates).strftime("%Y-%m-%d")
            summary["date_range"]["end_date"] = max(all_dates).strftime("%Y-%m-%d")

        # 设置其他摘要信息
        summary["data_points"] = total_data_points
        summary["quality_score"] = total_quality / len(matching_files) if matching_files else 0.0
        summary["last_update"] = (
            latest_mtime.strftime("%Y-%m-%d %H:%M:%S") if latest_mtime else None
        )

        return summary

    def get_data_coverage_summary(self) -> dict:
        """获取股本数据覆盖范围摘要

        Returns:
            数据覆盖摘要字典

        """
        metadata = self.get_metadata()

        summary = {
            "data_type": "股本数据",
            "file_count": metadata.get("file_count", 0),
            "total_size_mb": round(metadata.get("total_size_mb", 0.0), 2),
            "date_range": metadata.get("date_range", {}),
            "quality_score": metadata.get("summary", {}).get("quality_score", 0.0),
            "status": metadata.get("summary", {}).get("status", "unknown"),
            "last_update": metadata.get("updated_at"),
        }

        return summary

    def get_summary_statistics(self) -> dict:
        """获取股本数据统一摘要统计信息

        Returns:
            统一格式的摘要统计字典，包含股本数据特定信息

        """
        # 调用基类方法获取标准统计信息
        statistics = super().get_summary_statistics()

        # 添加股本数据特定的统计信息
        metadata = self.get_metadata()
        summary = metadata.get("summary", {})

        # 覆盖数据类型为中文描述
        statistics["data_type"] = "股本数据"

        # 添加股本特定的质量评分
        statistics["quality_score"] = summary.get("quality_score", 0.0)

        # 添加股本数据特有的统计信息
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
            bool: 总是返回True，表示已实现

        """
        return True

    # ========== UnifiedBaseManager 抽象方法实现 ==========
