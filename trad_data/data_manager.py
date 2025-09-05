"""
统一数据管理器
提供统一的数据存储、检索和管理接口
"""

import json
import logging
import shutil

from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

from trad_data.index_manager import global_index_manager

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class UnifiedDataManager:
    """统一数据管理器 - 管理所有数据存储和检索"""

    BASE_DATA_PATH = "/app/trad_data/unified"

    @staticmethod
    def get_symbol_from_path(file_path: Path) -> str:
        """从文件路径中提取股票代码

        Args:
            file_path: 文件路径

        Returns:
            str: 股票代码
        """
        try:
            # 尝试从文件名中提取股票代码
            filename = file_path.name
            # 假设文件名格式为 SYMBOL_DATE1_DATE2.csv 或 SYMBOL_其他信息.csv
            symbol = filename.split("_")[0]
            return symbol
        except Exception as e:
            logger.error(f"无法从文件路径 {file_path} 提取股票代码: {e}")
            return ""

    def __init__(self, base_path: Optional[str] = None):
        if base_path is None:
            base_path = UnifiedDataManager.BASE_DATA_PATH
        self.base_path = Path(base_path)
        self._ensure_directories()

    def _ensure_directories(self):
        """确保所有必要的目录存在"""
        dir_paths = [
            "raw/stock/daily",
            "raw/stock/minute",
            "raw/stock/fundamental",
            "raw/stock/technical",
            "raw/news/company",
            "raw/news/industry",
            "raw/news/policy",
            "raw/news/macro",
            "raw/policy/gov",
            "raw/policy/regulatory",
            "raw/policy/industry",
            "processed/features/technical",
            "processed/features/fundamental",
            "processed/features/news_sentiment",
            "processed/signals",
            "processed/labels",
            "cache/l0_memory",
            "cache/l1_redis",
            "cache/l2_mongodb",
            "archive/yearly",
            "archive/monthly",
        ]
        for dir_path in dir_paths:
            (self.base_path / dir_path).mkdir(parents=True, exist_ok=True)

    @staticmethod
    def get_data_path(data_type: str, category: str, subcategory: Optional[str] = None) -> Path:
        """获取数据存储路径

        Args:
            data_type: 数据类型 ('raw', 'processed', 'cache', 'archive')
            category: 主要分类 ('stock', 'news', 'policy')
            subcategory: 子分类

        Returns:
            Path: 完整的数据路径
        """
        base_path = Path(UnifiedDataManager.BASE_DATA_PATH)
        if subcategory:
            return base_path / data_type / category / subcategory
        return base_path / data_type / category

    def save_stock_data(
        self, symbol: str, data: pd.DataFrame, data_type: str = "daily", filename: Optional[str] = None
    ) -> Path:
        """保存股票数据

        Args:
            symbol: 股票代码
            data: 股票数据DataFrame
            data_type: 数据类型 (daily, minute, fundamental, technical)
            filename: 自定义文件名，如果不提供则自动生成
        """
        save_dir = self.get_data_path("raw", "stock", data_type) / symbol
        save_dir.mkdir(parents=True, exist_ok=True)

        if filename is None:
            filename = self._generate_merged_filename(symbol, data, data_type)

        save_path = save_dir / filename
        data.to_csv(save_path, index=False)
        logger.info(f"数据已保存到: {save_path}")

        # 数据保存后自动更新索引
        global_index_manager.incremental_update_index(symbol, data_type, str(save_path))

        return save_path

    def _extract_date_range_from_filename(self, filename: str) -> Tuple[Optional[str], Optional[str]]:
        """从文件名中提取日期范围

        Args:
            filename: 文件名

        Returns:
            Tuple[Optional[str], Optional[str]]: (start_date, end_date)
        """
        try:
            parts = Path(filename).stem.split("_")
            if len(parts) >= 3:
                # Assuming format like SYMBOL_STARTDATE_ENDDATE_TYPE
                start_date = parts[1]
                end_date = parts[2]
                datetime.strptime(start_date, "%Y%m%d")
                datetime.strptime(end_date, "%Y%m%d")
                return start_date, end_date
            return None, None
        except (IndexError, ValueError) as e:
            logger.debug(f"无法从文件名 {filename} 提取日期范围: {e}")
            return None, None

    def verify_file_consistency(self, file_path: Path) -> bool:
        """验证文件名与数据内容的一致性

        Args:
            file_path: 文件路径

        Returns:
            bool: 文件是否一致
        """
        try:
            filename = file_path.name
            # 从文件名提取日期范围
            start_date_str, end_date_str = self._extract_date_range_from_filename(filename)

            if not start_date_str or not end_date_str:
                logger.warning(f"无法从文件名{filename}提取日期范围")
                return False

            # 加载数据
            data = pd.read_csv(file_path)
            if data.empty:
                logger.warning(f"文件{filename}数据为空")
                return False

            # 获取实际的日期范围
            if "date" not in data.columns:
                logger.warning(f"文件{filename}缺少 'date' 列")
                return False

            data["date"] = pd.to_datetime(data["date"]).dt.strftime("%Y%m%d")
            actual_start_date = data["date"].min()
            actual_end_date = data["date"].max()

            if start_date_str != actual_start_date or end_date_str != actual_end_date:
                logger.warning(
                    f"文件{filename}的日期范围不一致: "
                    f"文件名({start_date_str}~{end_date_str}) vs 实际数据({actual_start_date}~{actual_end_date})"
                )
                return False

            # 检查数据是否包含该股票的所有记录
            # 这里可以添加更多的数据质量检查

            return True
        except Exception as e:
            logger.error(f"验证文件{file_path}一致性失败: {e}")
            return False

    def batch_verify_consistency(self, data_type: str = "daily") -> List[Path]:
        """批量验证指定类型数据文件的一致性

        Args:
            data_type: 数据类型，默认为'daily'

        Returns:
            List[Path]: 不一致的文件列表
        """
        inconsistent_files = []
        try:
            data_dir = self.get_data_path("raw", "stock", data_type)
            if not data_dir.exists():
                logger.warning(f"目录{data_dir}不存在")
                return inconsistent_files

            # 遍历所有股票代码目录
            for stock_dir in data_dir.iterdir():
                if stock_dir.is_dir():
                    # 获取所有CSV文件
                    csv_files = list(stock_dir.glob("*.csv"))
                    # 逐个验证
                    for file_path in csv_files:
                        if not self.verify_file_consistency(file_path):
                            inconsistent_files.append(file_path)

            logger.info(f"验证完成，发现{len(inconsistent_files)}个不一致的文件")
            return inconsistent_files
        except Exception as e:
            logger.error(f"批量验证文件一致性失败: {e}")
            return inconsistent_files

    def load_stock_data(
        self,
        symbol: str,
        data_type: str = "daily",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        verify_consistency: bool = True,
    ) -> Optional[pd.DataFrame]:
        """加载股票数据

        Args:
            symbol: 股票代码
            data_type: 数据类型
            start_date: 开始日期
            end_date: 结束日期
            verify_consistency: 是否验证文件一致性，默认为True

        Returns:
            pd.DataFrame: 股票数据
        """
        # 首先尝试使用索引来定位文件
        index_entry = global_index_manager.get_index_entry(symbol, data_type)
        if index_entry:
            try:
                full_path = index_entry.get("full_path")
                size = index_entry.get("size")
                last_modified = index_entry.get("last_modified")

                if full_path and (size is not None) and last_modified:
                    file_path = Path(full_path)
                    if file_path.exists():
                        file_stat = file_path.stat()
                        # 验证文件信息是否一致
                        if (
                            file_stat.st_size == size
                            and datetime.fromtimestamp(file_stat.st_mtime).isoformat() == last_modified
                        ):
                            # 文件信息一致，直接加载
                            logger.debug(f"通过索引快速加载{symbol}的{data_type}类型数据")
                            data = pd.read_csv(file_path)
                            # 日期过滤
                            if start_date or end_date:
                                data["date"] = pd.to_datetime(data["date"])
                                if start_date:
                                    data = data[data["date"] >= pd.to_datetime(start_date)]
                                if end_date:
                                    data = data[data["date"] <= pd.to_datetime(end_date)]
                            return data
                        else:
                            logger.info(f"文件{file_path}已更新，重新加载并更新索引")
                    else:
                        logger.debug(f"索引指向的文件不存在: {file_path}，回退到目录扫描加载")
                else:
                    # 索引信息不完整，不强依赖，回退到目录扫描
                    logger.debug("索引信息缺失(full_path/size/last_modified)，回退到目录扫描加载")
            except Exception as e:
                logger.warning(f"从索引加载失败: {e}, 回退到目录扫描")

        # 如果索引中没有找到或文件已更新/无效，则回退到原始方式
        data_dir = self.get_data_path("raw", "stock", data_type) / symbol
        if not data_dir.exists():
            return None

        files = sorted(list(data_dir.glob("*.csv")))
        if not files:
            return None

        # 如果存在多个文件，合并它们并只保留一个完整文件
        if len(files) > 1:
            logger.info(f"发现{symbol}有{len(files)}个数据文件，正在合并...")
            all_data = []
            # 加载所有文件
            for file in files:
                all_data.append(pd.read_csv(file))

            # 合并数据
            merged_data = pd.concat(all_data).drop_duplicates().sort_values(by="date").reset_index(drop=True)
            new_filename = self._generate_merged_filename(symbol, merged_data, data_type)
            new_file_path = data_dir / new_filename
            merged_data.to_csv(new_file_path, index=False)
            logger.info(f"已合并{symbol}的数据并保存为{new_filename}")

            # 更新索引
            global_index_manager.incremental_update_index(symbol, data_type, str(new_file_path))

            # 删除旧文件
            for file in files:
                if file != new_file_path:
                    file.unlink()
                    logger.info(f"已删除旧文件: {file.name}")

            # 如果指定了日期范围，过滤数据
            if start_date or end_date:
                merged_data["date"] = pd.to_datetime(merged_data["date"])
                if start_date:
                    merged_data = merged_data[merged_data["date"] >= pd.to_datetime(start_date)]
                if end_date:
                    merged_data = merged_data[merged_data["date"] <= pd.to_datetime(end_date)]
            return merged_data
        else:
            # 只有一个文件，直接加载
            file_path = files[0]
            if verify_consistency and not self.verify_file_consistency(file_path):
                logger.warning(f"文件{file_path}一致性验证失败，但仍尝试加载数据")

            data = pd.read_csv(file_path)
            # 如果指定了日期范围，过滤数据
            if start_date or end_date:
                data["date"] = pd.to_datetime(data["date"])
                if start_date:
                    data = data[data["date"] >= pd.to_datetime(start_date)]
                if end_date:
                    data = data[data["date"] <= pd.to_datetime(end_date)]
            return data
        return None

    def _generate_merged_filename(self, symbol: str, data: pd.DataFrame, data_type: str) -> str:
        """生成合并后的文件名"""
        if data.empty or "date" not in data.columns:
            return f"{symbol}_{data_type}_nodata.csv"

        # 优先从date列获取日期范围
        min_date = data["date"].min()
        max_date = data["date"].max()

        # 处理不同类型的日期格式
        if hasattr(min_date, "strftime"):
            start_date = min_date.strftime("%Y%m%d")
            end_date = max_date.strftime("%Y%m%d")
        else:
            # 处理整数或字符串格式
            start_date = str(min_date)
            end_date = str(max_date)

        return f"{symbol}_{start_date}_{end_date}_{data_type}.csv"

    def save_news_data(self, news_data: List[Dict], source: str, category: str = "company"):
        """保存新闻数据

        Args:
            news_data: 新闻数据列表
            source: 数据来源
            category: 新闻分类
        """
        save_dir = self.get_data_path("raw", "news", category) / source
        save_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        file_path = save_dir / filename
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(news_data, f, ensure_ascii=False, indent=2)
        return file_path

    def save_policy_data(self, policy_data: List[Dict], source: str, policy_type: str = "gov"):
        """保存政策数据

        Args:
            policy_data: 政策数据列表
            source: 数据来源
            policy_type: 政策类型
        """
        save_dir = self.get_data_path("raw", "policy", policy_type) / source
        save_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        file_path = save_dir / filename
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(policy_data, f, ensure_ascii=False, indent=2)
        return file_path

    def get_data_summary(self) -> Dict:
        """获取数据摘要信息"""
        summary = {}
        for data_type_path in self.base_path.iterdir():
            if data_type_path.is_dir():
                data_type = data_type_path.name
                summary[data_type] = {}
                for category in data_type_path.iterdir():
                    if category.is_dir():
                        summary[data_type][category.name] = {}
                        file_count = 0
                        total_size = 0
                        # 统计文件数量
                        for file_path in category.rglob("*"):
                            if file_path.is_file():
                                file_count += 1
                                total_size += file_path.stat().st_size

                        if file_count > 0:
                            summary[data_type][category.name] = {
                                "files": file_count,
                                "size_mb": round(total_size / (1024 * 1024), 2),
                            }
        return summary

    def archive_old_data(self, days_old: int = 30):
        """归档旧数据

        Args:
            days_old: 多少天前的数据进行归档
        """
        cutoff_date = datetime.now() - timedelta(days=days_old)
        for data_type in ["raw", "processed"]:
            for category in ["stock", "news", "policy"]:
                source_path = self.get_data_path(data_type, category)
                if not source_path.exists():
                    continue

                for file_path in source_path.rglob("*"):
                    if file_path.is_file():
                        file_mod_time = datetime.fromtimestamp(file_path.stat().st_mtime)
                        if file_mod_time < cutoff_date:
                            archive_dir = (
                                self.base_path / "archive" / file_mod_time.strftime("%Y") / file_mod_time.strftime("%m")
                            )
                            archive_dir.mkdir(parents=True, exist_ok=True)
                            # 移动文件
                            shutil.move(str(file_path), str(archive_dir / file_path.name))
                            logger.info(f"Archived {file_path} to {archive_dir}")

    def cleanup_cache(self):
        """清理缓存"""
        for cache_level in ["l0_memory", "l1_redis", "l2_mongodb"]:
            cache_path = self.base_path / "cache" / cache_level
            if cache_path.exists():
                shutil.rmtree(cache_path)
                cache_path.mkdir(parents=True, exist_ok=True)
                logger.info(f"Cleaned up cache at {cache_path}")


# 全局数据管理器实例
_data_manager: Optional[UnifiedDataManager] = None


def get_data_manager() -> UnifiedDataManager:
    """获取全局数据管理器实例"""
    global _data_manager
    if _data_manager is None:
        _data_manager = UnifiedDataManager()
    return _data_manager
