"""
数据状态检查器
用于检查股票数据的当前状态，并根据状态推荐相应的操作
"""

import json
import logging
import os

from datetime import datetime, timedelta
from typing import Any, Dict, Optional

import pandas as pd

from ui.base_page import error_handler


class DataStatusChecker:
    """数据状态检查器"""

    def __init__(self, data_dir: Optional[str] = None):
        """
        初始化数据状态检查器

        Args:
            data_dir: 数据存储目录，默认为项目的trad_data/unified目录
        """
        if data_dir is None:
            # 默认使用项目根目录下的trad_data/unified目录
            project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
            self.data_dir = os.path.join(project_root, "trad_data", "unified")
        else:
            self.data_dir = data_dir

    @error_handler
    def check_data_status(self) -> Dict[str, Any]:
        """
        检查当前数据状态

        Returns:
            包含数据状态信息的字典
        """
        status = {
            "has_data": False,
            "is_complete": False,
            "is_recent": False,
            "recommend_action": "full_load",  # full_load, incremental, none
            "oldest_date": None,
            "latest_date": None,
            "total_days": 0,
            "total_stocks": 0,
            "message": "",
            "data_coverage": 0.0,  # 数据覆盖率百分比
            "downloading_progress": 0.0,  # 下载进度百分比
        }

        # 检查数据目录是否存在
        if not os.path.exists(self.data_dir):
            status["message"] = "数据目录不存在，需要全量加载"
            return status

        # 获取所有股票数据文件
        stock_data_dir = os.path.join(self.data_dir, "raw", "stock", "daily")
        if not os.path.exists(stock_data_dir):
            status["message"] = "股票数据目录不存在，需要全量加载"
            return status

        # 首先检查SystemStatus，确认是否真正在运行
        try:
            from core.system_status import SystemStatus

            system_status = SystemStatus()
            loading_status = system_status.get_data_loading_status()
            is_running = loading_status.get("status") == "running"
        except Exception as e:
            # 捕获所有非系统退出的异常
            logging.warning(f"获取数据加载状态失败: {e}")
            is_running = False

        # 只有在真正运行时，才使用下载进度信息
        if is_running:
            metadata_path = os.path.join(stock_data_dir, "metadata.json")
            downloading_info = self._get_downloading_progress(metadata_path)
            status.update({"downloading_progress": downloading_info.get("progress", 0), "message": "正在下载数据中..."})
        else:
            # 非运行状态下，重置下载进度为0
            status["downloading_progress"] = 0.0

        # 扫描所有CSV文件（只在daily目录下）
        csv_files = []
        for file in os.listdir(stock_data_dir):
            if file.endswith(".csv") and not file.startswith("."):
                csv_files.append(os.path.join(stock_data_dir, file))

        if not csv_files:
            status["message"] = "未找到股票数据文件，需要全量加载"
            return status

        # 分析数据文件
        try:
            dates = set()
            stocks = set()

            for csv_file in csv_files:
                try:
                    # 从文件名提取股票代码（格式：SYMBOL_YYYY-MM-DD_YYYY-MM-DD_daily.csv）
                    filename = os.path.basename(csv_file)
                    if filename.endswith("_daily.csv") and "_" in filename and not filename.startswith("."):
                        symbol = filename.split("_")[0]
                        stocks.add(symbol)

                    # 处理CSV文件，正确处理索引列作为日期
                    df = pd.read_csv(csv_file)

                    # 如果第一列是无名索引列，使用它作为日期
                    if df.columns[0] == "Unnamed: 0":
                        df = df.rename(columns={"Unnamed: 0": "date"})
                    elif "date" not in df.columns:
                        # 如果第一列有名字但不是'date'，重命名为'date'
                        df = df.rename(columns={df.columns[0]: "date"})

                    df["date"] = pd.to_datetime(df["date"])

                    if not df.empty:
                        file_dates = df["date"].dt.date.tolist()
                        dates.update(file_dates)
                except Exception as e:
                    # 跳过有问题的文件
                    print(f"跳过有问题的文件 {csv_file}: {e}")
                    continue

            if not dates:
                status["message"] = "数据文件无效，需要全量加载"
                return status

            # 按日期排序
            sorted_dates = sorted(dates)
            oldest_date = sorted_dates[0]
            latest_date = sorted_dates[-1]

            status.update(
                {
                    "has_data": True,
                    "oldest_date": oldest_date.strftime("%Y-%m-%d"),
                    "latest_date": latest_date.strftime("%Y-%m-%d"),
                    "total_days": len(sorted_dates),
                    "total_stocks": len(stocks),
                }
            )

            # 计算数据覆盖率
            expected_total_stocks = downloading_info.get("total_stocks", 5427)
            if len(stocks) < 10:  # 少量股票时视为测试数据，不显示下载中
                status["data_coverage"] = 0.0  # 测试数据不计算覆盖率
                status["message"] = "测试数据，需要全量加载"
            else:
                status["data_coverage"] = (
                    round((len(stocks) / expected_total_stocks) * 100, 1) if expected_total_stocks > 0 else 0.0
                )

            # 检查数据完整性（假设需要至少3年的数据）
            three_years_ago = datetime.now().date() - timedelta(days=3 * 365)
            if oldest_date <= three_years_ago:
                status["is_complete"] = True
            else:
                status["message"] = "数据不完整，需要全量加载"
                return status

            # 检查数据时效性
            yesterday = datetime.now().date() - timedelta(days=1)
            if latest_date >= yesterday:
                status["is_recent"] = True
                status["recommend_action"] = "none"
                status["message"] = "数据已是最新"
            else:
                # 数据不是最新的，需要增量更新
                status["recommend_action"] = "incremental"
                days_behind = (yesterday - latest_date).days
                status["message"] = f"数据落后{days_behind}天，需要增量更新"

        except Exception as e:
            status["message"] = f"检查数据状态失败: {e!s}，需要全量加载"

        return status

    @error_handler
    def _get_downloading_progress(self, metadata_path: str) -> Dict[str, Any]:
        """获取实时下载进度信息 - 优先使用SystemStatus内存数据"""
        try:
            # 优先从SystemStatus获取实时进度
            from core.system_status import SystemStatus

            system_status = SystemStatus()
            loading_status = system_status.get_data_loading_status()

            if loading_status.get("status") == "running":
                return {
                    "total_stocks": loading_status.get("total_stocks", 5427),
                    "completed_stocks": loading_status.get("completed_stocks", 0),
                    "progress": loading_status.get("progress", 0.0),
                    "current_stock": loading_status.get("current_stock", ""),
                }
        except ImportError:
            pass
        except Exception as e:
            print(f"获取SystemStatus进度失败: {e}")

        # 回退到metadata.json
        progress_info = {
            "total_stocks": 5427,
            "completed_stocks": 0,
            "progress": 0.0,
            "current_stock": "",
        }

        try:
            if os.path.exists(metadata_path):
                with open(metadata_path, encoding="utf-8") as f:
                    metadata = json.load(f)

                # 从metadata.json直接读取进度信息
                total_stocks = metadata.get("total_stocks", 5427)
                completed_stocks = metadata.get("downloaded_stocks", 0)

                # 检查metadata状态是否与实际下载状态一致
                is_really_running = False
                try:
                    from core.system_status import SystemStatus

                    system_status = SystemStatus()
                    loading_status = system_status.get_data_loading_status()
                    is_really_running = loading_status.get("status") == "running"
                except Exception as e:
                    # 添加异常日志记录
                    logging.warning(f"验证数据加载状态失败: {e}")
                    is_really_running = False

                # 如果metadata显示正在下载但实际未运行，或者只有少量测试数据，重置状态
                if (metadata.get("status") == "downloading" and not is_really_running) or completed_stocks < 10:
                    metadata["status"] = "idle"  # 改为idle而非interrupted
                    metadata["progress_percent"] = 0.0
                    metadata["downloaded_stocks"] = 0  # 重置已下载股票数
                    with open(metadata_path, "w", encoding="utf-8") as f:
                        json.dump(metadata, f, indent=2, ensure_ascii=False)
                    completed_stocks = 0
                    progress = 0.0
                else:
                    progress = round((completed_stocks / total_stocks) * 100, 1) if total_stocks > 0 else 0.0

                progress_info.update(
                    {
                        "total_stocks": total_stocks,
                        "completed_stocks": completed_stocks,
                        "progress": progress,
                    }
                )

        except Exception as e:
            print(f"读取metadata.json失败: {e}")

        return progress_info

    @error_handler
    def get_recommended_action_text(self, status: Dict[str, Any]) -> tuple[str, str]:
        """
        根据状态获取推荐的按钮文本和提示信息

        Args:
            status: 数据状态字典

        Returns:
            (按钮文本, 提示文本) 元组
        """
        action = status["recommend_action"]

        # 如果正在下载中，显示下载进度
        if status.get("downloading_progress", 0) > 0 and status.get("downloading_progress", 0) < 100:
            progress = status["downloading_progress"]
            return f"⏳ 下载中...{progress}%", f"正在下载数据，已完成{progress}%"

        if action == "full_load":
            return "🔄 全量加载数据", "首次加载或数据不完整，需要获取3年完整数据"
        elif action == "incremental":
            latest_date = status.get("latest_date", "未知")
            return "📈 增量更新数据", f"从 {latest_date} 开始增量更新"
        elif action == "none":
            latest_date = status.get("latest_date", "未知")
            return "✅ 数据已是最新", f"最新数据日期: {latest_date}"
        else:
            return "❓ 未知状态", "无法确定数据状态"
