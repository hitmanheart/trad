"""
数据下载监控模块 - 轻量级注入式监控
不修改现有下载逻辑，仅增加日志检查点
"""

import json
import logging
import time

from datetime import datetime
from functools import wraps
from typing import Any, Dict, List

logger = logging.getLogger(__name__)


class DownloadMonitor:
    """注入式下载监控器，不影响现有业务逻辑"""

    def __init__(self):
        self.checkpoints = []
        self.start_time = None
        self.total_stocks = 0

    def start_monitoring(self, stocks: List[str]):
        """开始监控一次下载任务"""
        self.start_time = time.time()
        self.total_stocks = len(stocks)
        self.checkpoints = []

        self._log_checkpoint(
            "download_start",
            {
                "stocks_count": len(stocks),
                "timestamp": datetime.now().isoformat(),
            },
        )

    def _log_checkpoint(self, name: str, data: Dict[str, Any]):
        """记录检查点"""
        checkpoint = {
            "name": name,
            "timestamp": datetime.now().isoformat(),
            "elapsed": round(time.time() - self.start_time, 2) if self.start_time else 0,
            "data": data,
        }
        self.checkpoints.append(checkpoint)

        # 关键节点用不同日志级别
        if name in ["download_start", "download_complete", "error_recovery"]:
            logger.info(f"📊 {name}: {json.dumps(data, ensure_ascii=False)}")
        else:
            logger.debug(f"📊 {name}: {json.dumps(data, ensure_ascii=False)}")

    def log_stock_progress(self, stock_code: str, success: bool, message: str = ""):
        """记录单个股票的下载进度"""
        self._log_checkpoint("stock_progress", {"stock": stock_code, "success": success, "message": message})

    def complete_monitoring(self, final_status: str):
        """结束监控"""
        self._log_checkpoint(
            "download_complete",
            {
                "final_status": final_status,
                "total_duration": round(time.time() - self.start_time, 2) if self.start_time else 0,
            },
        )

    def get_summary(self) -> Dict[str, Any]:
        """获取下载总结"""
        if not self.start_time:
            return {}

        success_count = sum(1 for cp in self.checkpoints if cp["name"] == "stock_progress" and cp["data"]["success"])
        failure_count = self.total_stocks - success_count

        return {
            "total_stocks": self.total_stocks,
            "success_count": success_count,
            "failure_count": failure_count,
            "total_duration": round(time.time() - self.start_time, 2),
            "start_time": datetime.fromtimestamp(self.start_time).isoformat(),
        }


# 全局监控实例
monitor = DownloadMonitor()


def monitored_download(func):
    """下载函数装饰器，自动注入监控逻辑"""

    @wraps(func)
    def wrapper(stocks: List[str], *args, **kwargs):
        monitor.start_monitoring(stocks)
        try:
            result = func(stocks, *args, **kwargs)
            monitor.complete_monitoring("success")
            return result
        except Exception as e:
            logger.error(f"下载任务失败: {e}", exc_info=True)
            monitor.complete_monitoring(f"failed: {e}")
            raise

    return wrapper


# 示例：如何使用
@monitored_download
def example_download_function(stocks: List[str]):
    """一个示例下载函数"""
    print(f"开始下载 {len(stocks)} 只股票的数据...")
    for i, stock in enumerate(stocks):
        try:
            # 模拟下载过程
            time.sleep(0.1)
            if i % 10 == 0:
                # 模拟下载失败
                raise ValueError(f"下载 {stock} 失败")
            monitor.log_stock_progress(stock, success=True)
            print(f"  - {stock} 下载成功")
        except Exception as e:
            monitor.log_stock_progress(stock, success=False, message=str(e))
            print(f"  - {stock} 下载失败: {e}")
    print("所有股票下载尝试完毕。")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

    # 模拟要下载的股票列表
    stock_list = [f"SH600{i:03d}" for i in range(25)]

    try:
        example_download_function(stock_list)
    except Exception:
        print("\n下载任务最终失败。")

    # 打印总结报告
    summary = monitor.get_summary()
    print("\n--- 下载总结报告 ---")
    print(json.dumps(summary, indent=2, ensure_ascii=False))
