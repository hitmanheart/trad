"""指数日线数据元信息管理器

文件路径：trad_data/metadata/index_daily_data_meta_manager.py
文件名：index_daily_data_meta_manager.py
主要职责：为指数日线数据提供元信息扫描/日期范围提取/缓存导出能力（对齐统一落盘目录）。
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any, cast

import pandas as pd

from config.path_manager import get_path_manager

from .data_meta_manager import DataMetaManager
from .metadata_config import DATA_TYPE_CONFIGS


class IndexDailyDataMetaManager(DataMetaManager):
    """指数日线数据元信息管理器"""

    def _initialize(self) -> None:
        self._initialize_common(data_type="index_daily")

        config = cast(dict[str, Any], DATA_TYPE_CONFIGS.get("index_daily", {}))

        data_directory = config.get("data_directory")
        if not isinstance(data_directory, str) or not data_directory:
            self.data_root = Path("/app/trad_data/unified/raw/index/daily")
        else:
            if data_directory.startswith("unified/"):
                sub_path = data_directory.removeprefix("unified/")
                self.data_root = get_path_manager().get_data_path(sub_path)
            else:
                p = Path(data_directory)
                self.data_root = p if p.is_absolute() else get_path_manager().get_data_path(data_directory)

        file_patterns = config.get("file_patterns")
        if (
            isinstance(file_patterns, list)
            and all(isinstance(item, str) for item in file_patterns)
            and file_patterns
        ):
            self.file_patterns: list[str] = file_patterns
        else:
            self.file_patterns = ["*index*.csv", "*.csv"]

        date_columns = config.get(
            "date_columns",
            ["date", "Date", "DATE", "trade_date", "trading_date", "日期", "交易日期"],
        )
        if isinstance(date_columns, list) and all(isinstance(item, str) for item in date_columns):
            self.date_columns: list[str] = date_columns
        else:
            self.date_columns = ["date", "Date", "DATE", "trade_date", "trading_date", "日期", "交易日期"]

        self.logger.info("指数日线数据元信息管理器初始化完成")

    def get_data_directory(self) -> Path:
        return self.data_root

    def scan_data_files(self) -> list[Path]:
        data_files: list[Path] = []
        if not self.data_root.exists():
            self.logger.warning(f"指数日线数据目录不存在: {self.data_root}")
            return data_files

        for pattern in self.file_patterns:
            data_files.extend(list(self.data_root.rglob(pattern)))

        data_files = list(set(data_files))
        data_files.sort()
        self.logger.info(f"扫描到{len(data_files)}个指数日线数据文件")
        return data_files

    def extract_date_from_file(self, file_path: Path) -> tuple[datetime, datetime] | None:
        try:
            date_range = self._extract_date_from_filename(file_path)
            if date_range is not None:
                return date_range
            return self._extract_date_from_content(file_path)
        except Exception as e:
            self.logger.warning(f"从文件{file_path}提取日期失败: {e}")
            return None

    def _extract_date_from_filename(self, file_path: Path) -> tuple[datetime, datetime] | None:
        filename = file_path.stem
        patterns = [
            r"(\d{8})",  # 20251128_index_daily.csv
            r"(\d{4}-\d{2}-\d{2})",
        ]
        for pattern in patterns:
            match = re.search(pattern, filename)
            if not match:
                continue
            s = match.group(1)
            try:
                if len(s) == 8 and s.isdigit():
                    dt = datetime.strptime(s, "%Y%m%d")
                    return dt, dt
                dt = datetime.strptime(s, "%Y-%m-%d")
                return dt, dt
            except ValueError:
                continue
        return None

    def _extract_date_from_content(self, file_path: Path) -> tuple[datetime, datetime] | None:
        df = pd.read_csv(file_path)
        date_column = None
        for col in self.date_columns:
            if col in df.columns:
                date_column = col
                break
        if not date_column:
            return None
        dates = pd.to_datetime(df[date_column], errors="coerce").dropna()
        if dates.empty:
            return None
        start_dt = dates.min().to_pydatetime()
        end_dt = dates.max().to_pydatetime()
        return start_dt, end_dt

