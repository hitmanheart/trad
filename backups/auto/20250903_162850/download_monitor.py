"""
数据下载监控模块 - 轻量级注入式监控
不修改现有下载逻辑，仅增加日志检查点
"""

import json
import logging
import time

from datetime import datetime
from functools import wraps
from pathlib import Path
from typing import Any, Dict



class DownloadMonitor:
"""注入式下载监控器，不影响现有业务逻辑"""

    def __init__(self):
        self.checkpoints = []
        self.start_time = None
        self.total_stocks = 0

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
"timestamp": datetime.now().isoformat(),
"elapsed": round(time.time() - self.start_time, 2) if self.start_time else 0,
"data": data,

self.checkpoints.append(checkpoint)

                    # 关键节点用不同日志级别
                    if name in ["download_start", "download_complete", "error_recovery"]:
                    else:
                        logger.debug(f"📊 {name}: {json.dumps(data, ensure_ascii=False)}")

                        def log_stock_progress(self, symbol: str, progress: int, speed: float = 0):
"""记录单只股票进度"""
self._log_checkpoint(
"stock_progress",
{
"symbol": symbol,
"progress": progress,
"speed_stocks_per_min": round(speed, 2),
"estimated_remaining_min": round((self.total_stocks - progress) / max(speed, 0.1), 2)
                                    if speed > 0
else None,
},
)

                            def log_batch_complete(self, batch_size: int, success_count: int, failed_count: int):
"""记录批次完成"""
self._log_checkpoint(
"batch_complete",
{
"batch_size": batch_size,
"success": success_count,
"success_rate": round(success_count / max(batch_size, 1), 3),
},
)

                                def log_error_recovery(self, symbol: str, error: str, retry_count: int):
"""记录错误恢复"""
self._log_checkpoint("error_recovery", {"symbol": symbol, "error": error, "retry": retry_count})

                                    def complete_monitoring(self, success_count: int, failed_count: int):
"""完成监控"""

self._log_checkpoint(
"download_complete",
{
"total_stocks": self.total_stocks,
"success": success_count,
"failed": failed_count,
"average_speed": round(success_count / max(total_time / 60, 0.1), 2),
},
)

                                        # 生成监控报告
self._save_monitor_report()

                                        def _save_monitor_report(self):
"""保存监控报告"""


json.dump(
{
"summary": {
"total_checkpoints": len(self.checkpoints),
"total_time": self.checkpoints[-1]["elapsed"] if self.checkpoints else 0,
"monitor_start": self.start_time,
},
"checkpoints": self.checkpoints,
},
f,
)

logger.info(f"📊 监控报告已保存: {report_file}")


                                                # 全局监控器实例


                                                def monitor_download(func):
"""下载监控装饰器"""

                                                    @wraps(func)
                                                    def wrapper(self, *args, **kwargs):
                                                        # 提取参数用于监控


                                                        try:
                                                                with open(metadata_path) as f:

return result

                                                                    except Exception as e:
logger.error(f"下载失败: {e}")
monitor._log_checkpoint("download_error", {"error": str(e)})
raise

return wrapper


                                                                        # 使用示例（不修改现有代码）：
                                                                        # 在DataUpdateService的load_historical_data方法上添加@monitor_download装饰器
