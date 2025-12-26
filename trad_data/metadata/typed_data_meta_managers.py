#!/usr/bin/env python3
"""具体数据类型元数据管理器实现

基于UnifiedDataMetaManager架构，为不同数据类型提供特定的实现：
1. StockDataMetaManager - 股票数据元数据管理器
2. FundDataMetaManager - 基金数据元数据管理器
3. IndexDataMetaManager - 指数数据元数据管理器

每个管理器都实现了数据类型特定的：
- 数据目录结构
- 文件扫描逻辑
- 日期范围提取
- 缺口分析算法
- 质量检查规则
"""

import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

# 确保项目根目录在 sys.path 中
sys.path.insert(0, "/app")

from config.data_config import get_data_config
from share.types import DataType
from trad_data.metadata.unified_data_meta_manager import (
    UnifiedDataGap,
    UnifiedDataMetaManager,
)


class StockDataMetaManager(UnifiedDataMetaManager):
    """股票数据元数据管理器

    专门处理股票相关数据类型：
    - STOCK: 股票数据（通用类型）
        - STOCK: 股票日线数据
    - STOCK_BASIC: 股票基本信息
    # - STOCK_MINUTE: 股票分钟数据 【已删除 - 无消费者】
    - STOCK_FUNDAMENTAL: 股票基本面数据
    - STOCK_TECHNICAL: 股票技术指标数据
    """

    def __init__(self, data_type: DataType, data_dir: str | None = None, **kwargs):
        """初始化股票数据元数据管理器"""
        if not DataType.is_stock_related(data_type):
            raise ValueError(f"数据类型 {data_type} 不是股票相关类型")

        super().__init__(data_type=data_type, data_dir=data_dir, **kwargs)

        # 股票数据特定配置
        self.config.update(
            {
                "file_pattern": self._get_stock_file_pattern(),
                "date_extraction_pattern": self._get_stock_date_pattern(),
                "expected_columns": self._get_expected_columns(),
                "trading_calendar_aware": True,
            },
        )

    def _get_stock_file_pattern(self) -> str:
        """获取股票文件匹配模式"""
        patterns = {
            DataType.STOCK: r".*\.csv$",
            DataType.STOCK_BASIC: r"stock_basic_.*\.csv$",
            # DataType.STOCK_MINUTE: r".*_minute_.*\.csv$",  # 已删除
            DataType.STOCK_FUNDAMENTAL: r".*_fundamental_.*\.csv$",
            DataType.STOCK_TECHNICAL: r".*_technical_.*\.csv$",
        }
        return patterns.get(self.data_type, r".*\.csv$")

    def _get_stock_date_pattern(self) -> str:
        """获取股票数据日期提取模式"""
        return r"(\d{4}-\d{2}-\d{2})|(\d{8})"

    def _get_expected_columns(self) -> list[str]:
        """获取预期的数据列"""
        columns = {
            DataType.STOCK: ["ts_code", "trade_date", "open", "high", "low", "close", "vol"],
            DataType.STOCK_BASIC: [
                "ts_code",
                "symbol",
                "name",
                "area",
                "industry",
                "list_date",
            ],
            # DataType.STOCK_MINUTE: 已删除（分钟级数据无消费者，且数据量巨大）
            DataType.STOCK_FUNDAMENTAL: ["ts_code", "end_date", "total_revenue", "net_profit"],
            DataType.STOCK_TECHNICAL: ["ts_code", "trade_date", "macd", "rsi", "kdj"],
        }
        return columns.get(self.data_type, [])

    def get_data_directories(self) -> list[str]:
        """获取股票数据目录列表"""
        base_dir = self.get_data_directory()
        return [str(base_dir)] if base_dir.exists() else []

    def _extract_symbol_from_filename(self, filename: str) -> str | None:
        """从文件名提取股票代码"""
        # 常见的股票代码模式：6位数字 + .SH/.SZ 或 纯6位数字
        patterns = [
            r"(\d{6}\.[A-Z]{2})",  # 000001.SZ
            r"(\d{6})",  # 000001
            r"([A-Z]{2}\d{6})",  # SZ000001
        ]

        for pattern in patterns:
            match = re.search(pattern, filename)
            if match:
                return match.group(1)

        return None

    def _extract_date_range_from_content(self, file_path: str) -> tuple[date | None, date | None]:
        """从文件内容提取日期范围"""
        try:
            # 根据数据类型选择日期列
            date_columns = {
                DataType.STOCK: "trade_date",
                # DataType.STOCK_MINUTE: "trade_time",  # 已删除
                DataType.STOCK_FUNDAMENTAL: "end_date",
                DataType.STOCK_TECHNICAL: "trade_date",
            }

            date_col = date_columns.get(self.data_type, "trade_date")

            # 读取文件的前几行和后几行来确定日期范围
            df_head = pd.read_csv(file_path, nrows=10)
            df_tail = pd.read_csv(file_path).tail(10)

            if date_col not in df_head.columns:
                return None, None

            # 合并头尾数据
            df_sample = pd.concat([df_head, df_tail]).drop_duplicates()

            # 解析日期
            dates = []
            for date_str in df_sample[date_col].dropna():
                try:
                    if isinstance(date_str, str):
                        if len(date_str) == 8:  # YYYYMMDD
                            parsed_date = datetime.strptime(date_str, "%Y%m%d").date()
                        else:  # YYYY-MM-DD or other formats
                            parsed_date = pd.to_datetime(date_str).date()
                    else:
                        parsed_date = pd.to_datetime(date_str).date()
                    dates.append(parsed_date)
                except (ValueError, TypeError):
                    continue

            if dates:
                return min(dates), max(dates)

        except Exception as e:
            self.logger.warning(f"从文件内容提取日期范围失败 {file_path}: {e}")

        return None, None

    def _analyze_stock_gaps(
        self,
        metadata: dict[str, Any],
        symbols: list[str] | None,
        date_range: tuple[date, date] | None,
    ) -> list[UnifiedDataGap]:
        """分析股票数据缺口（重写父类方法）"""
        gaps = []

        try:
            # 获取交易日历
            trading_days = self._get_trading_days(date_range)

            # 获取股票列表
            if symbols is None:
                symbols = self._get_all_stock_symbols(metadata)

            # 逐个股票分析缺口
            for symbol in symbols:
                symbol_gaps = self._analyze_symbol_gaps(symbol, trading_days, metadata)
                gaps.extend(symbol_gaps)

            # 按严重程度排序
            gaps.sort(
                key=lambda x: {"critical": 4, "high": 3, "medium": 2, "low": 1}.get(x.severity, 0),
                reverse=True,
            )

        except Exception as e:
            self.logger.error(f"分析股票数据缺口失败: {e}")

        return gaps

    def _get_trading_days(self, date_range: tuple[date, date] | None) -> list[date]:
        """获取交易日列表"""
        if date_range is None:
            end_date = date.today()
            start_date = end_date - timedelta(days=365)  # 默认一年
        else:
            start_date, end_date = date_range

        # 简单的交易日计算（排除周末）
        # 实际项目中应该使用更精确的交易日历
        trading_days = []
        current_date = start_date

        while current_date <= end_date:
            # 排除周末（周六=5, 周日=6）
            if current_date.weekday() < 5:
                trading_days.append(current_date)
            current_date += timedelta(days=1)

        return trading_days

    def _get_all_stock_symbols(self, metadata: dict[str, Any]) -> list[str]:
        """获取所有股票代码"""
        # 从元数据中提取股票代码列表
        symbols = set()

        for file_info in metadata.get("files", []):
            symbol = file_info.get("symbol")
            if symbol:
                symbols.add(symbol)

        return list(symbols)

    def _analyze_symbol_gaps(
        self,
        symbol: str,
        trading_days: list[date],
        metadata: dict[str, Any],
    ) -> list[UnifiedDataGap]:
        """分析单个股票的数据缺口"""
        gaps = []

        try:
            # 获取该股票的实际数据日期
            actual_dates = self._get_symbol_actual_dates(symbol, metadata)

            # 找出缺失的交易日
            missing_dates = [d for d in trading_days if d not in actual_dates]

            if missing_dates:
                # 将连续的缺失日期分组
                gap_groups = self._group_consecutive_dates(missing_dates)

                for gap_dates in gap_groups:
                    gap = UnifiedDataGap(
                        data_type=self.data_type,
                        symbol=symbol,
                        missing_dates=gap_dates,
                        gap_type="consecutive" if len(gap_dates) > 1 else "single",
                    )
                    gaps.append(gap)

        except Exception as e:
            self.logger.warning(f"分析股票 {symbol} 缺口失败: {e}")

        return gaps

    def _get_symbol_actual_dates(self, symbol: str, metadata: dict[str, Any]) -> set[date]:
        """获取股票的实际数据日期"""
        actual_dates = set()

        # 从元数据中找到该股票的文件
        for file_info in metadata.get("files", []):
            if file_info.get("symbol") == symbol:
                date_range = file_info.get("date_range")
                if date_range and date_range[0] and date_range[1]:
                    start_date, end_date = date_range
                    # 假设文件包含该日期范围内的所有数据
                    current_date = start_date
                    while current_date <= end_date:
                        actual_dates.add(current_date)
                        current_date += timedelta(days=1)

        return actual_dates

    def _group_consecutive_dates(self, dates: list[date]) -> list[list[date]]:
        """将连续日期分组"""
        if not dates:
            return []

        dates.sort()
        groups = []
        current_group = [dates[0]]

        for i in range(1, len(dates)):
            if (dates[i] - dates[i - 1]).days == 1:
                current_group.append(dates[i])
            else:
                groups.append(current_group)
                current_group = [dates[i]]

        groups.append(current_group)
        return groups

    def get_data_directory(self) -> Path:
        """获取数据目录路径（实现抽象方法）

        Returns:
            数据目录路径

        """
        directories = self.get_data_directories()
        if directories:
            return Path(directories[0])
        # 返回默认目录
        data_config = get_data_config()
        return Path(data_config.get("stock_data_root", "/app/trad_data/unified/raw/stock"))

    def scan_data_files(self) -> list[Path]:
        """扫描数据文件（实现抽象方法）

        Returns:
            数据文件路径列表

        """
        files = []
        directories = self.get_data_directories()

        for directory in directories:
            # 使用现有的scan_data_files方法（带参数版本）
            dir_path = Path(directory)
            if not dir_path.exists():
                continue

            # 使用股票特定的文件模式
            pattern = re.compile(self.config["file_pattern"])

            for file_path in dir_path.rglob("*"):
                if file_path.is_file() and pattern.match(file_path.name):
                    files.append(file_path)

        return files

    def extract_date_from_file(self, file_path: Path) -> tuple[datetime, datetime] | None:
        """从文件中提取日期范围（实现抽象方法）

        Args:
            file_path: 文件路径

        Returns:
            日期范围元组 (开始日期, 结束日期)，如果无法提取则返回None

        """
        try:
            start_date, end_date = self.extract_date_range_from_file(str(file_path))

            if start_date and end_date:
                # 转换为datetime对象
                start_datetime = datetime.combine(start_date, datetime.min.time())
                end_datetime = datetime.combine(end_date, datetime.max.time())
                return start_datetime, end_datetime

            return None

        except Exception as e:
            self.logger.warning(f"从文件提取日期失败 {file_path}: {e}")
            return None


class FundDataMetaManager(UnifiedDataMetaManager):
    """基金数据元数据管理器

    专门处理基金相关数据类型：
    - FUND_DATA: 基金数据（统一类型）
    """

    def __init__(
        self,
        data_type: DataType = DataType.FUND_DATA,
        data_dir: str | None = None,
        **kwargs,
    ):
        """初始化基金数据元数据管理器"""
        if not DataType.is_fund_related(data_type):
            raise ValueError(f"数据类型 {data_type} 不是基金相关类型")

        super().__init__(data_type=data_type, data_dir=data_dir, **kwargs)

        # 基金数据特定配置
        self.config.update(
            {
                "file_pattern": r"fund_.*\.csv$",
                "date_extraction_pattern": r"(\d{4}-\d{2}-\d{2})",
                "expected_columns": ["fund_code", "nav_date", "unit_nav", "accum_nav"],
                "trading_calendar_aware": True,
            },
        )

    def get_data_directory(self) -> Path:
        """获取基金数据目录路径（实现抽象方法）"""
        if self.data_dir:
            return Path(self.data_dir)
        data_config = get_data_config()
        return Path(data_config.get("fund_data_root", "/app/trad_data/unified/raw/fund"))

    def get_data_directories(self) -> list[str]:
        """获取基金数据目录列表"""
        base_dir = self.get_data_directory()
        return [str(base_dir)] if base_dir.exists() else []

    def scan_data_files(self) -> list[Path]:
        """扫描数据文件（实现抽象方法）"""
        data_dir = self.get_data_directory()
        if not data_dir.exists():
            return []

        pattern = re.compile(self.config["file_pattern"])
        files = []

        for file_path in data_dir.rglob("*"):
            if file_path.is_file() and pattern.match(file_path.name):
                files.append(file_path)

        return files

    def extract_date_from_file(self, file_path: Path) -> tuple[datetime, datetime] | None:
        """从文件中提取日期范围（实现抽象方法）"""
        try:
            # 基金数据通常在nav_date列
            df = pd.read_csv(file_path)

            if "nav_date" in df.columns:
                dates = pd.to_datetime(df["nav_date"], errors="coerce").dropna()
                if not dates.empty:
                    return dates.min().to_pydatetime(), dates.max().to_pydatetime()

        except Exception as e:
            self.logger.warning(f"提取基金数据日期范围失败 {file_path}: {e}")

        return None

    def _extract_fund_code_from_filename(self, filename: str) -> str | None:
        """从文件名提取基金代码"""
        # 基金代码通常是6位数字
        match = re.search(r"(\d{6})", filename)
        return match.group(1) if match else None

    def _analyze_fund_gaps(
        self,
        metadata: dict[str, Any],
        symbols: list[str] | None,
        date_range: tuple[date, date] | None,
    ) -> list[UnifiedDataGap]:
        """分析基金数据缺口（重写父类方法）"""
        gaps = []

        try:
            # 基金数据的缺口分析相对简单，主要检查净值更新的连续性
            fund_codes = symbols or self._get_all_fund_codes(metadata)

            for fund_code in fund_codes:
                fund_gaps = self._analyze_fund_code_gaps(fund_code, metadata)
                gaps.extend(fund_gaps)

        except Exception as e:
            self.logger.error(f"分析基金数据缺口失败: {e}")

        return gaps

    def _get_all_fund_codes(self, metadata: dict[str, Any]) -> list[str]:
        """获取所有基金代码"""
        fund_codes = set()

        for file_info in metadata.get("files", []):
            fund_code = file_info.get("fund_code")
            if fund_code:
                fund_codes.add(fund_code)

        return list(fund_codes)

    def _analyze_fund_code_gaps(
        self,
        fund_code: str,
        metadata: dict[str, Any],
    ) -> list[UnifiedDataGap]:
        """分析单个基金的数据缺口"""
        gaps = []

        # 基金数据缺口分析的具体实现
        # 这里可以根据基金的特点实现更精确的缺口检测

        return gaps


class IndexDataMetaManager(UnifiedDataMetaManager):
    """指数数据元数据管理器

    专门处理指数相关数据类型：
    - INDEX_DAILY: 指数日线数据
    """

    def __init__(
        self,
        data_type: DataType = DataType.INDEX_DAILY,
        data_dir: str | None = None,
        **kwargs,
    ):
        """初始化指数数据元数据管理器"""
        if not DataType.is_index_related(data_type):
            raise ValueError(f"数据类型 {data_type} 不是指数相关类型")

        super().__init__(data_type=data_type, data_dir=data_dir, **kwargs)

        # 指数数据特定配置
        self.config.update(
            {
                "file_pattern": r"index_.*\.csv$",
                "date_extraction_pattern": r"(\d{4}-\d{2}-\d{2})",
                "expected_columns": ["ts_code", "trade_date", "open", "high", "low", "close"],
                "trading_calendar_aware": True,
            },
        )

    def get_data_directory(self) -> Path:
        """获取指数数据目录路径（实现抽象方法）"""
        if self.data_dir:
            return Path(self.data_dir)
        data_config = get_data_config()
        return Path(data_config.get("index_data_root", "/app/trad_data/unified/raw/index"))

    def get_data_directories(self) -> list[str]:
        """获取指数数据目录列表"""
        base_dir = self.get_data_directory()
        return [str(base_dir)] if base_dir.exists() else []

    def scan_data_files(self) -> list[Path]:
        """扫描数据文件（实现抽象方法）"""
        data_dir = self.get_data_directory()
        if not data_dir.exists():
            return []

        pattern = re.compile(self.config["file_pattern"])
        files = []

        for file_path in data_dir.rglob("*"):
            if file_path.is_file() and pattern.match(file_path.name):
                files.append(file_path)

        return files

    def extract_date_from_file(self, file_path: Path) -> tuple[datetime, datetime] | None:
        """从文件中提取日期范围（实现抽象方法）"""
        try:
            df = pd.read_csv(file_path)

            if "trade_date" in df.columns:
                dates = pd.to_datetime(df["trade_date"], errors="coerce").dropna()
                if not dates.empty:
                    return dates.min().to_pydatetime(), dates.max().to_pydatetime()

        except Exception as e:
            self.logger.warning(f"提取指数数据日期范围失败 {file_path}: {e}")

        return None

    def _extract_index_code_from_filename(self, filename: str) -> str | None:
        """从文件名提取指数代码"""
        # 指数代码模式：数字 + .SH/.SZ 或 纯数字
        patterns = [
            r"(\d+\.[A-Z]{2})",  # 000001.SH
            r"(\d{6})",  # 000001
        ]

        for pattern in patterns:
            match = re.search(pattern, filename)
            if match:
                return match.group(1)

        return None

    def _analyze_index_gaps(
        self,
        metadata: dict[str, Any],
        symbols: list[str] | None,
        date_range: tuple[date, date] | None,
    ) -> list[UnifiedDataGap]:
        """分析指数数据缺口（重写父类方法）"""
        gaps = []

        try:
            # 指数数据通常比较稳定，主要检查主要指数的连续性
            index_codes = symbols or self._get_all_index_codes(metadata)

            for index_code in index_codes:
                index_gaps = self._analyze_index_code_gaps(index_code, metadata)
                gaps.extend(index_gaps)

        except Exception as e:
            self.logger.error(f"分析指数数据缺口失败: {e}")

        return gaps

    def _get_all_index_codes(self, metadata: dict[str, Any]) -> list[str]:
        """获取所有指数代码"""
        index_codes = set()

        for file_info in metadata.get("files", []):
            index_code = file_info.get("index_code")
            if index_code:
                index_codes.add(index_code)

        return list(index_codes)

    def _analyze_index_code_gaps(
        self,
        index_code: str,
        metadata: dict[str, Any],
    ) -> list[UnifiedDataGap]:
        """分析单个指数的数据缺口"""
        gaps = []

        # 指数数据缺口分析的具体实现
        # 指数数据相对稳定，重点检查连续性

        return gaps
