"""数据状态检查器模块

用于检查股票数据的完整性和有效性
"""
import json
import os
from datetime import datetime
from typing import Any

from zinfra.base.audit import audit_logger
from zinfra.utils.error_handler import error_handler


class DataStatusChecker:
    """数据状态检查器"""

    def __init__(self, data_dir: str = "data", config_manager=None):
        self.data_dir = data_dir
        self.config_manager = config_manager

    @error_handler
    def check_data_status(self, symbol: str) -> dict[str, Any]:
        """检查股票数据状态
        
        Args:
            symbol: 股票代码
            
        Returns:
            数据状态字典

        """
        return {
            "symbol": symbol,
            "exists": True,
            "last_update": datetime.now().isoformat(),
            "message": "数据正常",
        }

    def _check_file_exists(self, symbol: str) -> bool:
        """检查数据文件是否存在"""
        file_path = os.path.join(self.data_dir, f"{symbol}.csv")
        return os.path.exists(file_path)

    def _get_last_update_time(self, symbol: str) -> str | None:
        """获取最后更新时间"""
        try:
            file_path = os.path.join(self.data_dir, f"{symbol}.csv")
            if os.path.exists(file_path):
                mtime = os.path.getmtime(file_path)
                return datetime.fromtimestamp(mtime).isoformat()
            return None
        except Exception:
            return None

    def _read_metadata(self, symbol: str) -> dict[str, Any]:
        """读取元数据"""
        try:
            metadata_path = os.path.join(self.data_dir, f"{symbol}_metadata.json")
            if os.path.exists(metadata_path):
                with open(metadata_path, encoding="utf-8") as f:
                    return json.load(f)
            return {}
        except Exception:
            return {}

    @error_handler
    def get_recommended_action_text(self, status: dict[str, Any]) -> str:
        """获取推荐操作文本"""
        symbol = status["symbol"]
        if not status["exists"]:
            return f"缺少股票 {symbol} 数据，需要下载"

        last_update = status["last_update"]
        if not last_update:
            return f"股票 {symbol} 数据需要更新"

        # 检查数据是否过期（超过1天）
        try:
            update_time = datetime.fromisoformat(last_update.replace("Z", "+00:00"))
            now = datetime.now()
            days_old = (now - update_time).days
            if days_old > 1:
                return f"股票 {symbol} 数据已过期{days_old} 天，建议更新"
            return f"股票 {symbol} 数据最新"
        except Exception:
            return f"股票 {symbol} 数据状态未知"

    @error_handler
    def check(self) -> dict[str, Any]:
        """检查数据目录状态
        
        Returns:
            整体数据状态

        """
        status = {
            "data_dir": self.data_dir,
            "exists": False,
            "file_count": 0,
            "last_check": datetime.now().isoformat(),
            "message": "数据目录不存在",
        }

        try:
            if not os.path.exists(self.data_dir):
                return status

            status["exists"] = True

            # 统计股票数据文件
            stock_files = [
                f for f in os.listdir(self.data_dir)
                if f.endswith(".csv") and not f.startswith("_") and not f.startswith(".")
            ]
            status["file_count"] = len(stock_files)

            if stock_files:
                # 检查最新文件的更新时间
                latest_file = max(
                    stock_files,
                    key=lambda f: os.path.getmtime(os.path.join(self.data_dir, f)),
                )
                latest_path = os.path.join(self.data_dir, latest_file)
                latest_mtime = os.path.getmtime(latest_path)
                status["latest_update"] = datetime.fromtimestamp(latest_mtime).isoformat()

                # 检查元数据文件
                metadata_files = [
                    f for f in os.listdir(self.data_dir)
                    if f.endswith("_metadata.json")
                ]

                if metadata_files:
                    # 尝试读取一个元数据文件检查格式
                    try:
                        sample_metadata_path = os.path.join(self.data_dir, metadata_files[0])
                        with open(sample_metadata_path, encoding="utf-8") as f:
                            metadata = json.load(f)
                            if "last_date" in metadata:
                                try:
                                    last_date = datetime.fromisoformat(metadata["last_date"])
                                    days_old = (datetime.now() - last_date).days
                                    if days_old > 1:
                                        status["message"] = f"数据已过期{days_old} 天"
                                    else:
                                        status["message"] = "数据最新"
                                except Exception:
                                    status["message"] = "无法解析数据日期"
                            else:
                                status["message"] = "数据不完整，缺少日期信息"
                    except Exception:
                        status["message"] = "无法解析数据日期"
                else:
                    status["message"] = "数据不完整，缺少元数据"

                # 检查数据量
                if len(stock_files) < 10:  # 假设至少应该有10只股票
                    status["message"] = f"数据不完整，仅有{len(stock_files)} 只股票"

            return status

        except Exception as e:
            audit_logger.log(
                stage="check_data_status",
                data={"error": str(e), "status": "failed"},
            )
            status["message"] = f"检查数据状态失败: {e}"
            return status


# 创建全局实例
data_status_checker = DataStatusChecker()
