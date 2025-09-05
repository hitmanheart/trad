"""
数据状态检查器
"""

import json
import os

from datetime import datetime
from typing import Any, Dict

from core.audit import audit_logger
from utils.error_handler import error_handler


class DataStatusChecker:
    """数据状态检查器"""

    def __init__(self, data_dir: str = "data"):
        """初始化数据状态检查器"""
        self.data_dir = data_dir
        self.metadata_path = os.path.join(data_dir, "metadata.json")

    @error_handler
    def check_data_status(self, symbol: str) -> Dict[str, Any]:
        """检查股票数据状态"""
        status = {"symbol": symbol, "exists": False, "last_update": None, "data_range": None, "file_size": 0}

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
            audit_logger.log("check_data_status", {"symbol": symbol, "error": str(e), "status": "failed"})
            return status

    @error_handler
    def get_recommended_action_text(self, status: Dict[str, Any]) -> str:
        """获取推荐操作文本"""
        symbol = status["symbol"]

        if not status["exists"]:
            return f"📥 股票 {symbol} 数据不存在，需要下载"

        last_update = status["last_update"]
        if not last_update:
            return f"🔄 股票 {symbol} 数据需要更新"

        # 检查数据是否过期（超过1天）
        try:
            last_update_date = datetime.fromisoformat(last_update.replace("Z", "+00:00"))
            days_diff = (datetime.now() - last_update_date).days

            if days_diff > 1:
                return f"🔄 股票 {symbol} 数据已过期({days_diff}天)，需要更新"
            else:
                return f"✅ 股票 {symbol} 数据是最新的"

        except Exception:
            return f"❓ 股票 {symbol} 数据状态未知"


# 创建全局实例
data_status_checker = DataStatusChecker()
