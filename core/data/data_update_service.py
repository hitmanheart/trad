import concurrent.futures
import logging
import os
import threading
import time

from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple

from config.config_manager import ConfigManager
from core.system_status import SystemStatus
from data.data_cache import DataCache
from data.loader.data_source_manager import DataSourceManager

logger = logging.getLogger(__name__)


class DataUpdateService:
    def __init__(
        self,
        config_manager: ConfigManager,
        data_source_manager: DataSourceManager,
        data_cache: DataCache,
        system_status: SystemStatus,
    ):
        self.cm = config_manager
        self.config = self.cm.get_config()
        self.dsm = data_source_manager
        self.data_cache = data_cache
        self.system_status = system_status
        self.last_full_update: Optional[datetime] = None
        self._update_thread: Optional[threading.Thread] = None

        # 从配置加载更新调度时间
        self.update_time_str = self.config.get("incremental_update", {}).get("update_time", "18:00")

        # 断点续传相关配置
        self._progress_biz_key_prefix = ["data_update", "incremental", "progress"]
        self._progress_save_interval = int(self.config.get("progress_save_interval", 60))
        self._progress_save_every_stocks = int(self.config.get("progress_save_every_stocks", 20))
        self._progress_ttl_hint = self.config.get("progress_ttl_hint", None)

    def schedule_incremental_updates(self):
        """启动后台线程，按计划定期执行增量更新。"""
        if self._update_thread and self._update_thread.is_alive():
            logger.warning("增量更新调度已在运行中。")
            return

        self._update_thread = threading.Thread(target=self._update_periodically, daemon=True)
        self._update_thread.start()
        logger.info(f"增量更新服务已启动，将在每天 {self.update_time_str} 自动执行。")

    def _update_periodically(self):
        """定期更新的内部循环。"""
        while True:
            try:
                now = datetime.now()
                update_time = datetime.strptime(f"{now.date()} {self.update_time_str}", "%Y-%m-%d %H:%M")

                if now > update_time:
                    update_time += timedelta(days=1)

                wait_seconds = (update_time - now).total_seconds()
                logger.info(f"下一次增量更新将在 {wait_seconds / 3600:.2f} 小时后执行。")
                time.sleep(wait_seconds)

                logger.info("开始执行每日增量更新...")
                self.perform_incremental_update()

            except Exception as e:
                logger.error(f"增量更新调度线程发生错误: {e}", exc_info=True)
                # 发生错误时，等待1小时后重试，避免CPU空转
                time.sleep(3600)

    def load_historical_data(self, stocks: List[str], start_date: str, end_date: str):
        """为指定的股票列表加载历史数据，支持断点续传。"""
        try:
            if not stocks:
                logger.warning("股票列表为空，无法加载历史数据。")
                return

            progress_scope = {
                "scope": "historical_load",
                "start": start_date,
                "end": end_date,
                "stocks": ",".join(stocks),
            }
            self._run_update_task(stocks, start_date, end_date, progress_scope, "historical")

            logger.info(f"成功为 {len(stocks)} 只股票加载了从 {start_date} 到 {end_date} 的历史数据。")
        except Exception as e:
            logger.error(f"历史数据加载失败: {e}", exc_info=True)

    def _run_update_task(self, stocks: List[str], start_date: str, end_date: str, progress_scope: Dict, data_type: str):
        """通用更新任务执行器，支持断点恢复。"""
        key_parts = self._build_progress_key(progress_scope)

        # 尝试从断点恢复
        progress_doc = self._load_progress_breakpoint(key_parts)
        completed_tasks_count = 0
        if progress_doc and isinstance(progress_doc, dict):
            completed_tasks_count = int(progress_doc.get("completed_tasks", 0))
            logger.info(f"检测到断点: 已完成 {completed_tasks_count} 个子任务，将从断点继续。")

        # 计算总任务列表
        time_ranges = self._split_time_range(start_date, end_date)
        all_tasks = [(stock, s, e) for stock in stocks for (s, e) in time_ranges]
        tasks_to_run = all_tasks[completed_tasks_count:]

        if completed_tasks_count > 0:
            logger.info(f"从断点恢复，跳过 {completed_tasks_count} 个已完成任务，剩余 {len(tasks_to_run)} 个任务。")

        self._parallel_update(
            stocks=stocks,
            start_date=start_date,
            end_date=end_date,
            max_workers=min(8, os.cpu_count() or 4),
            progress_ctx=progress_scope,
            tasks_to_run=tasks_to_run,
            total_tasks=len(all_tasks),
            completed_tasks_at_start=completed_tasks_count,
            data_type=data_type,
        )

        # 清理断点
        self._clear_progress_breakpoint(key_parts)

    def perform_incremental_update(self):
        """执行增量更新，支持断点恢复"""
        try:
            stocks = self.dsm.get_stock_pool()
            if not stocks:
                logger.warning("股票池为空，无法执行增量更新")
                return

            today = datetime.now().strftime("%Y-%m-%d")
            if not self.last_full_update:
                start_date = (datetime.now() - timedelta(days=365)).strftime("%Y-%m-%d")  # 首次更新获取近一年的数据
                logger.info(f"首次增量更新，从 {start_date} 获取数据至 {today}")
            else:
                start_date = (self.last_full_update + timedelta(days=1)).strftime("%Y-%m-%d")
                logger.info(f"常规增量更新，从 {start_date} 获取数据至 {today}")

            progress_scope = {"scope": "daily_incremental", "start": start_date, "end": today}
            self._run_update_task(stocks, start_date, today, progress_scope, "incremental")

            self.last_full_update = datetime.strptime(today, "%Y-%m-%d")
            logger.info(f"成功更新 {len(stocks)} 只股票的数据至 {today}")
        except Exception as e:
            logger.error(f"增量更新执行失败: {e}", exc_info=True)

    def _parallel_update(
        self,
        stocks: List[str],
        start_date: str,
        end_date: str,
        max_workers: int,
        progress_ctx: Dict,
        tasks_to_run: List[Tuple],
        total_tasks: int,
        completed_tasks_at_start: int,
        data_type: str = "historical",
    ):
        """并行更新股票数据，集成进度和断点保存"""
        logger.info(
            f"开始并行更新 {len(stocks)} 只股票，共 {len(tasks_to_run)} 个待处理任务，使用 {max_workers} 个工作线程"
        )

        last_save_time = time.time()
        completed_counter = completed_tasks_at_start
        counter_lock = threading.Lock()

        if self.system_status:
            self.system_status.set_data_loading_status(
                status="running",
                progress=0,
                message=f"{data_type.capitalize()} update: {start_date} - {end_date}",
                data_type=data_type,
                start_date=start_date,
                end_date=end_date,
                total_stocks=len(stocks),
                completed_stocks=0,
            )

        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(self._update_single_stock, stock, s, e) for stock, s, e in tasks_to_run]

            for future in concurrent.futures.as_completed(futures):
                try:
                    future.result()
                except Exception as e:
                    logger.error(f"任务执行失败: {e}", exc_info=True)
                finally:
                    with counter_lock:
                        completed_counter += 1
                        if self.system_status:
                            progress_percent = int(completed_counter / max(1, total_tasks) * 100)
                            self.system_status.set_data_loading_status(
                                status="running",
                                progress=progress_percent,
                                message=f"已完成 {completed_counter}/{total_tasks} 个子任务",
                            )

                        now = time.time()
                        if (now - last_save_time) >= self._progress_save_interval:
                            last_save_time = now
                            progress_doc = {
                                "completed_tasks": completed_counter,
                                "total_tasks": total_tasks,
                                "timestamp": datetime.now().isoformat(),
                            }
                            key_parts = self._build_progress_key(progress_ctx)
                            self._save_progress_breakpoint(key_parts, progress_doc)

        if self.system_status:
            self.system_status.set_data_loading_status(
                status="completed",
                progress=100,
                message=f"{data_type.capitalize()} update completed: {start_date} - {end_date}",
            )

        key_parts = self._build_progress_key(progress_ctx)
        self._clear_progress_breakpoint(key_parts)

    def _update_single_stock(self, symbol: str, start_date: str, end_date: str):
        """更新单个股票的数据"""
        try:
            df = self.dsm.data_loader.load_data_with_fallback(symbol, start_date, end_date)
            if df is not None and not df.empty:
                if self.data_cache:
                    self.data_cache.save_data_to_cache(
                        data_type="stock",
                        stock_code=symbol,
                        start_date=start_date,
                        end_date=end_date,
                        adjust="",
                        data=df,
                        source=self.dsm.get_best_source(),
                    )
            return {"success": True, "symbol": symbol}
        except Exception as e:
            logger.error(f"更新 {symbol} 数据失败: {e}", exc_info=True)
            return {"success": False, "symbol": symbol, "error": str(e)}

    def _split_time_range(self, start_date: str, end_date: str, chunk_size_days: int = 30) -> List[Tuple[str, str]]:
        """将时间范围分割成多个时间段"""
        start = datetime.strptime(start_date, "%Y-%m-%d")
        end = datetime.strptime(end_date, "%Y-%m-%d")
        time_ranges = []
        current = start
        while current <= end:
            chunk_end = current + timedelta(days=chunk_size_days - 1)
            if chunk_end > end:
                chunk_end = end
            time_ranges.append((current.strftime("%Y-%m-%d"), chunk_end.strftime("%Y-%m-%d")))
            current = chunk_end + timedelta(days=1)
        return time_ranges

    def _build_progress_key(self, task_scope: Dict) -> List[str]:
        """构建业务缓存的键"""
        parts = [
            *self._progress_biz_key_prefix,
            task_scope.get("scope", "daily_incremental"),
            task_scope.get("start", ""),
            task_scope.get("end", ""),
        ]
        return [p for p in parts if p]

    def _save_progress_breakpoint(self, key_parts: List[str], progress: Dict):
        """保存断点到业务缓存"""
        if not self.data_cache or not self.config.get("enable_biz_cache", False):
            return
        try:
            self.data_cache.save_business_cache(
                key_parts=key_parts,
                data=progress,
                ttl_hint=self._progress_ttl_hint,
                data_type="meta",
                dual_write=self.config.get("biz_cache_dual_write", "kv_then_legacy"),
            )
        except Exception as e:
            logger.warning(f"保存断点失败: {e}")

    def _load_progress_breakpoint(self, key_parts: List[str]) -> Optional[Dict]:
        """从业务缓存加载断点"""
        if not self.data_cache or not self.config.get("enable_biz_cache", False):
            return None
        try:
            return self.data_cache.get_business_cache(
                key_parts=key_parts,
                ttl_hint=self._progress_ttl_hint,
                data_type="meta",
                prefer=self.config.get("biz_cache_prefer", "kv"),
                fallback=True,
            )
        except Exception as e:
            logger.warning(f"加载断点失败: {e}")
            return None

    def _clear_progress_breakpoint(self, key_parts: List[str]):
        """通过设置1秒的TTL来软删除断点"""
        if not self.data_cache or not self.config.get("enable_biz_cache", False):
            return
        try:
            self.data_cache.save_business_cache(
                key_parts=key_parts,
                data=None,
                ttl_hint=1,
                data_type="meta",
                dual_write=self.config.get("biz_cache_dual_write", "kv_then_legacy"),
            )
        except Exception as e:
            logger.warning(f"清除断点失败: {e}")
