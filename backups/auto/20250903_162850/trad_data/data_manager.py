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


class UnifiedDataManager:
"""统一数据管理器 - 管理所有数据存储和检索"""

    def __init__(self, base_path: str = "/app/trad_data/unified"):
        self.base_path = Path(base_path)
self._ensure_directories()

        def _ensure_directories(self):
"""确保所有必要的目录存在"""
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
                                                # 优先从date列获取日期范围
                                                if "date" in data.columns:
                                                    # 回退到从索引获取
                                                        # 处理整数或字符串格式

                                                        # 数据保存后自动更新索引
global_index_manager.incremental_update_index(symbol, data_type, save_path)

return save_path

                                                        def _extract_date_range_from_filename(self, filename: str) -> Tuple[Optional[str], Optional[str]]:
"""从文件名中提取日期范围

Args:
filename: 文件名

Returns:
Tuple[Optional[str], Optional[str]]: (start_date, end_date)
"""
                                                                    try:
return None, None
                                                                            except Exception as e:
return None, None

                                                                                def verify_file_consistency(self, file_path: Path) -> bool:
"""验证文件名与数据内容的一致性

Args:
file_path: 文件路径

Returns:
bool: 文件是否一致
"""
                                                                                            try:
                                                                                                # 从文件名提取日期范围
                                                                                                start_date_str, end_date_str = self._extract_date_range_from_filename(filename)

                                                                                                if not start_date_str or not end_date_str:
logger.warning(f"无法从文件名{filename}提取日期范围")
return False

                                                                                                    # 加载数据
logger.warning(f"文件{filename}数据为空")
return False

                                                                                                        # 获取实际的日期范围
logger.warning(
f"文件{filename}的日期范围不一致: 文件名({start_date_str}~{end_date_str}) vs 实际数据({actual_start_date}~{actual_end_date})"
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
                                                                                                                            try:
                                                                                                                                # 遍历所有股票代码目录
logger.warning(f"目录{stock_dir}不存在")
return inconsistent_files

                                                                                                                                    # 获取所有CSV文件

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
) -> pd.DataFrame:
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

                                                                                                                                                                    # 索引记录可能来自旧版本或外部环境，字段可能不完整；做防御性校验
                                                                                                                                                                    try:
                                                                                                                                                                            full_path, size, last_modified = None, None, None

                                                                                                                                                                            if full_path and (size is not None) and last_modified:
                                                                                                                                                                                    # 验证文件信息是否一致
                                                                                                                                                                                    if (
                                                                                                                                                                                        and datetime.fromtimestamp(file_stat.st_mtime).isoformat() == last_modified
):
                                                                                                                                                                                            # 文件信息一致，直接加载
logger.debug(f"通过索引快速加载{symbol}的{data_type}类型数据")
return data
                                                                                                                                                                                                else:
logger.info(f"文件{file_path}已更新，重新加载并更新索引")
                                                                                                                                                                                                else:
logger.debug(f"索引指向的文件不存在: {file_path}，回退到目录扫描加载")
                                                                                                                                                                                                else:
                                                                                                                                                                                                    # 索引信息不完整，不强依赖，回退到目录扫描
logger.debug("索引信息缺失(full_path/size/last_modified)，回退到目录扫描加载")

                                                                                                                                                                                                    # 如果索引中没有找到或文件已更新/无效，则回退到原始方式
raise FileNotFoundError(f"No data found for {symbol} in {data_type}")

                                                                                                                                                                                                        # 如果存在多个文件，合并它们并只保留一个完整文件
                                                                                                                                                                                                        if len(files) > 1:
logger.info(f"发现{symbol}有{len(files)}个数据文件，正在合并...")

                                                                                                                                                                                                            # 加载所有文件
                                                                                                                                                                                                            for file in files:

                                                                                                                                                                                                                # 合并数据
logger.info(f"已合并{symbol}的数据并保存为{new_filename}")

                                                                                                                                                                                                                # 更新索引
global_index_manager.incremental_update_index(symbol, data_type, new_file_path)

                                                                                                                                                                                                                # 删除旧文件
                                                                                                                                                                                                                for file in files:
                                                                                                                                                                                                                    if file != new_file_path:
file.unlink()
logger.info(f"已删除旧文件: {file.name}")

                                                                                                                                                                                                                        # 如果指定了日期范围，过滤数据
                                                                                                                                                                                                                        if start_date or end_date and start_date:
return merged_data
                                                                                                                                                                                                                            else:
                                                                                                                                                                                                                                # 只有一个文件，直接加载
logger.warning(f"文件{file_path}一致性验证失败，但仍尝试加载数据")


                                                                                                                                                                                                                                    # 如果指定了日期范围，过滤数据
                                                                                                                                                                                                                                    if start_date or end_date and start_date:
return data

                                                                                                                                                                                                                                            def _generate_merged_filename(self, symbol: str, data: pd.DataFrame, data_type: str) -> str:
"""生成合并后的文件名"""
                                                                                                                                                                                                                                                # 优先从date列获取日期范围
                                                                                                                                                                                                                                                if "date" in data.columns:
                                                                                                                                                                                                                                                    # 回退到从索引获取

                                                                                                                                                                                                                                                    # 处理不同类型的日期格式
                                                                                                                                                                                                                                                    if hasattr(min_date, "strftime"):
                                                                                                                                                                                                                                                        # 处理整数或字符串格式

return f"{symbol}_{start_date}_{end_date}_{data_type}.csv"

                                                                                                                                                                                                                                                        def save_news_data(self, news_data: List[Dict], source: str, category: str = "company"):
"""保存新闻数据

Args:
news_data: 新闻数据列表
source: 数据来源
category: 新闻分类
"""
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
                                                                                                                                                                                                                                                                            with open(file_path, "w", encoding="utf-8") as f:
                                                                                                                                                                                                                                                                                json.dump(policy_data, f, ensure_ascii=False, indent=2)

return file_path

                                                                                                                                                                                                                                                                                def get_data_summary(self) -> Dict:
"""获取数据摘要信息"""

                                                                                                                                                                                                                                                                                            for category in type_path.iterdir():
                                                                                                                                                                                                                                                                                                if category.is_dir():
                                                                                                                                                                                                                                                                                                    summary[data_type][category.name] = {}

                                                                                                                                                                                                                                                                                                    # 统计文件数量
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

                                                                                                                                                                                                                                                                                                                    for data_type in ["raw", "processed"]:
                                                                                                                                                                                                                                                                                                                        for category in ["stock", "news", "policy"]:
continue

                                                                                                                                                                                                                                                                                                                                for file_path in source_path.rglob("*"):
                                                                                                                                                                                                                                                                                                                                    if file_path.is_file():
                                                                                                                                                                                                                                                                                                                                            # 创建归档目录

                                                                                                                                                                                                                                                                                                                                            # 移动文件
shutil.move(str(file_path), str(archive_dir / file_path.name))

                                                                                                                                                                                                                                                                                                                                            def cleanup_cache(self):
"""清理缓存"""
shutil.rmtree(cache_path)
                                                                                                                                                                                                                                                                                                                                                    cache_path.mkdir(parents=True, exist_ok=True)


                                                                                                                                                                                                                                                                                                                                                    # 全局数据管理器实例

                                                                                                                                                                                                                                                                                                                                                    def get_data_manager() -> UnifiedDataManager:
"""获取全局数据管理器实例"""
global _data_manager
                                                                                                                                                                                                                                                                                                                                                        if _data_manager is None:


                                                                                                                                                                                                                                                                                                                                                            if __name__ == "__main__":
                                                                                                                                                                                                                                                                                                                                                                # 测试数据管理器
                                                                                                                                                                                                                                                                                                                                                                print("数据摘要:", json.dumps(summary, indent=2, ensure_ascii=False))
