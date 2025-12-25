"""
数据状态检查器
"""

import json
import os
from datetime import datetime
from typing import Any

# 修复导入路径
from zinfra.base.audit import AuditAction, AuditLevel, get_audit_logger

# 获取审计日志记录器
audit_logger = get_audit_logger()


class DataStatusChecker:
    """数据状态检查器"""

    def __init__(self, data_dir: str = "data", config_manager=None):
        """初始化状态检查器"""
        self.data_dir = data_dir
        self.metadata_path = os.path.join(data_dir, "metadata.json")
        self.config_manager = config_manager

    def check_data_status(self, symbol: str) -> dict[str, Any]:
        """检查股票数据状态"""
        status = {
            "symbol": symbol,
            "exists": False,
            "last_update": None,
            "data_range": None,
            "file_size": 0,
        }
        try:
            # 检查数据文件
            stock_file = os.path.join(self.data_dir, "stocks", f"{symbol}.csv")
            if os.path.exists(stock_file):
                status["exists"] = True
                status["file_size"] = os.path.getsize(stock_file)
                # 读取元数据
                if os.path.exists(self.metadata_path):
                    with open(self.metadata_path, encoding="utf-8") as f:
                        metadata = json.load(f)
                        if symbol in metadata:
                            status["last_update"] = metadata[symbol].get("last_update")
                            status["data_range"] = metadata[symbol].get("date_range")
            return status
        except Exception as e:
            audit_logger.log(
                action=AuditAction.EXECUTE,
                resource="data_status_checker",
                level=AuditLevel.ERROR,
                details={"symbol": symbol, "error": str(e), "status": "failed"},
            )
            return status

    def get_recommended_action_text(self, status: dict[str, Any]) -> str:
        """
        获取推荐操作文本

        Args:
            status: 数据状态信息
        Returns:
            推荐操作文本
        """
        symbol = status.get("symbol", "Unknown")
        if not status["exists"]:
            return f" 警告:{symbol} 数据不存在，需要下载"

        last_update = status["last_update"]
        if not last_update:
            return f" 错误:{symbol} 数据需要更新"

        # 检查数据是否过期超过1天
        try:
            last_update_date = datetime.fromisoformat(last_update.replace("Z", "+00:00"))
            days_diff = (datetime.now() - last_update_date).days
            if days_diff > 1:
                return f" 错误:{symbol} 数据已过期{days_diff}天，需要更新"
            else:
                return f" 正常:{symbol} 数据最新的"
        except Exception:
            return f" 错误:{symbol} 数据未知"

    def check(self) -> dict[str, Any]:
        """检查整体数据状态
        Returns:
            Dict[str, Any]: 包含数据状态信息的字典
                - has_data: 是否有数据
                - latest_date: 数据日期
                - message: 状态消息
        """
        status = {"has_data": False, "latest_date": None, "message": "寻找数据"}
        try:
            # 检查数据目录，支持统一数据目录结构
            stocks_dirs = [
                os.path.join(self.data_dir, "stocks"),  # 股票
                os.path.join(self.data_dir, "unified", "raw", "stock", "daily"),  # 格式
            ]
            stock_files = []
            stocks_dir = None
            # 寻找存在的股票数据目录
            for dir_path in stocks_dirs:
                if os.path.exists(dir_path):
                    stocks_dir = dir_path
                    if dir_path.endswith("daily"):  # 格式化，子目录中CSV文件
                        for subdir in os.listdir(dir_path):
                            subdir_path = os.path.join(dir_path, subdir)
                            if os.path.isdir(subdir_path):
                                csv_files = [
                                    f for f in os.listdir(subdir_path) if f.endswith(".csv")
                                ]
                                stock_files.extend(csv_files)
                    else:  # 股票版，直接CSV文件
                        stock_files = [f for f in os.listdir(dir_path) if f.endswith(".csv")]
                    break
            if not stocks_dir or not stock_files:
                return status
            status["has_data"] = True
            # 检查元数据
            if os.path.exists(self.metadata_path):
                with open(self.metadata_path, encoding="utf-8") as f:
                    metadata = json.load(f)
                # 提取日期
                latest_date = None
                for _symbol, info in metadata.items():
                    if "date_range" in info and "end" in info["date_range"]:
                        end_date = info["date_range"]["end"]
                        if latest_date is None or end_date > latest_date:
                            latest_date = end_date
                if latest_date:
                    status["latest_date"] = latest_date
                    # 检查数据是否过期
                    try:
                        latest_date_obj = datetime.strptime(latest_date, "%Y-%m-%d")
                        days_diff = (datetime.now() - latest_date_obj).days
                        if days_diff > 7:
                            status["message"] = f" 数据滞后{days_diff}天，需要更新"
                        elif days_diff > 1:
                            status["message"] = f" 数据有滞后{days_diff}天，建议更新"
                        else:
                            status["message"] = " 数据最新的"
                    except Exception:
                        status["message"] = " 无法解析日期"
                else:
                    status["message"] = " 数据不完整，缺少日期信息"
            else:
                status["message"] = " 数据不完整，缺少元数据"
            # 检查数据量达标
            if len(stock_files) < 10:  # 假设至少应有10只股票
                status["message"] = f" 数据不完整，仅有{len(stock_files)}只"
            return status
        except Exception as e:
            audit_logger.log(
                action=AuditAction.EXECUTE,
                resource="data_status_checker",
                level=AuditLevel.ERROR,
                details={"error": str(e), "status": "failed"},
            )
            status["message"] = f"检查数据状态失败: {e}"
            return status


# 全局实例
data_status_checker = DataStatusChecker()
