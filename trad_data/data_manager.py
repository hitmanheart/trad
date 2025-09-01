"""
统一数据管理器
提供统一的数据存储、检索和管理接口
"""

import json
import shutil

from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd


class UnifiedDataManager:
    """统一数据管理器 - 管理所有数据存储和检索"""

    def __init__(self, base_path: str = "/app/trad_data/unified"):
        self.base_path = Path(base_path)
        self._ensure_directories()

    def _ensure_directories(self):
        """确保所有必要的目录存在"""
        directories = [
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

        for dir_path in directories:
            (self.base_path / dir_path).mkdir(parents=True, exist_ok=True)

    def get_data_path(self, data_type: str, category: str, subcategory: Optional[str] = None) -> Path:
        """获取数据存储路径

        Args:
            data_type: 数据类型 ('raw', 'processed', 'cache', 'archive')
            category: 主要分类 ('stock', 'news', 'policy')
            subcategory: 子分类

        Returns:
            Path: 完整的数据路径
        """
        if subcategory:
            return self.base_path / data_type / category / subcategory
        return self.base_path / data_type / category

    def save_stock_data(
        self, symbol: str, data: pd.DataFrame, data_type: str = "daily", filename: Optional[str] = None
    ):
        """保存股票数据

        Args:
            symbol: 股票代码
            data: 股票数据DataFrame
            data_type: 数据类型 (daily, minute, fundamental, technical)
            filename: 自定义文件名，如果不提供则自动生成
        """
        if filename is None:
            min_date = data.index.min()
            max_date = data.index.max()

            # 处理不同类型的日期格式
            if hasattr(min_date, "strftime"):
                start_date = min_date.strftime("%Y-%m-%d")
                end_date = max_date.strftime("%Y-%m-%d")
            else:
                # 处理整数或字符串格式
                start_date = str(min_date)
                end_date = str(max_date)
                if len(start_date) == 8:  # YYYYMMDD格式
                    start_date = f"{start_date[:4]}-{start_date[4:6]}-{start_date[6:8]}"
                    end_date = f"{end_date[:4]}-{end_date[4:6]}-{end_date[6:8]}"
            filename = f"{symbol}_{start_date}_{end_date}_{data_type}.csv"

        save_path = self.get_data_path("raw", "stock", data_type) / filename
        data.to_csv(save_path)
        return save_path

    def load_stock_data(
        self, symbol: str, data_type: str = "daily", start_date: Optional[str] = None, end_date: Optional[str] = None
    ) -> pd.DataFrame:
        """加载股票数据

        Args:
            symbol: 股票代码
            data_type: 数据类型
            start_date: 开始日期
            end_date: 结束日期

        Returns:
            pd.DataFrame: 股票数据
        """
        data_path = self.get_data_path("raw", "stock", data_type)

        # 查找匹配的文件
        pattern = f"{symbol}_*.csv"
        files = list(data_path.glob(pattern))

        if not files:
            raise FileNotFoundError(f"No data found for {symbol} in {data_type}")

        # 加载最新的文件
        latest_file = max(files, key=lambda x: x.stat().st_mtime)
        return pd.read_csv(latest_file, index_col=0, parse_dates=True)

    def save_news_data(self, news_data: List[Dict], source: str, category: str = "company"):
        """保存新闻数据

        Args:
            news_data: 新闻数据列表
            source: 数据来源
            category: 新闻分类
        """
        save_path = self.get_data_path("raw", "news", category)

        filename = f"{source}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        file_path = save_path / filename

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
        save_path = self.get_data_path("raw", "policy", policy_type)

        filename = f"{source}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        file_path = save_path / filename

        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(policy_data, f, ensure_ascii=False, indent=2)

        return file_path

    def get_data_summary(self) -> Dict:
        """获取数据摘要信息"""
        summary = {}

        # 统计各目录数据量
        for data_type in ["raw", "processed", "cache"]:
            type_path = self.base_path / data_type
            if type_path.exists():
                summary[data_type] = {}

                for category in type_path.iterdir():
                    if category.is_dir():
                        summary[data_type][category.name] = {}

                        # 统计文件数量
                        file_count = 0
                        total_size = 0

                        for file_path in category.rglob("*"):
                            if file_path.is_file():
                                file_count += 1
                                total_size += file_path.stat().st_size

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
                source_path = self.base_path / data_type / category
                if not source_path.exists():
                    continue

                for file_path in source_path.rglob("*"):
                    if file_path.is_file():
                        file_mtime = datetime.fromtimestamp(file_path.stat().st_mtime)
                        if file_mtime < cutoff_date:
                            # 创建归档目录
                            archive_dir = self.base_path / "archive" / "monthly" / file_mtime.strftime("%Y-%m")
                            archive_dir.mkdir(parents=True, exist_ok=True)

                            # 移动文件
                            shutil.move(str(file_path), str(archive_dir / file_path.name))

    def cleanup_cache(self):
        """清理缓存"""
        cache_path = self.base_path / "cache"
        if cache_path.exists():
            shutil.rmtree(cache_path)
            cache_path.mkdir(parents=True, exist_ok=True)


# 全局数据管理器实例
_data_manager = None


def get_data_manager() -> UnifiedDataManager:
    """获取全局数据管理器实例"""
    global _data_manager
    if _data_manager is None:
        _data_manager = UnifiedDataManager()
    return _data_manager


if __name__ == "__main__":
    # 测试数据管理器
    manager = get_data_manager()
    summary = manager.get_data_summary()
    print("数据摘要:", json.dumps(summary, indent=2, ensure_ascii=False))
