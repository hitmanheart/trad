import concurrent.futures
import json
import logging
import os
import threading
import time

from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from config.config_manager import ConfigManager
from core.system_status import SystemStatus
from trad_data.data_cache import DataCache
from trad_data.loader.data_source_manager import DataSourceManager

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
        """并行更新股票数据，集成进度和断点保存 - 修复并发竞争和状态回退问题"""
        logger.info(
            f"开始并行更新 {len(stocks)} 只股票，共 {len(tasks_to_run)} 个待处理任务，使用 {max_workers} 个工作线程"
        )

        last_save_time = time.time()
        completed_counter = completed_tasks_at_start  # 从断点继续，绝不重置
        counter_lock = threading.Lock()
        start_time = time.time()

        # 🔒 关键修复：确保状态初始化只执行一次，避免重复计算
        if completed_tasks_at_start == 0:
            # 只有全新任务才重置metadata
            self._update_metadata(len(stocks), 0)

        if self.system_status:
            # 🔒 关键修复：从正确进度开始，避免回退
            initial_progress = int((completed_tasks_at_start / max(1, total_tasks)) * 100)
            self.system_status.set_data_loading_status(
                status="running",
                progress=initial_progress,
                message=f"{data_type.capitalize()} update: {start_date} - {end_date}",
                data_type=data_type,
                start_date=start_date,
                end_date=end_date,
                total_stocks=len(stocks),
                completed_stocks=completed_tasks_at_start,  # 从断点继续
                total_tasks=total_tasks,
                completed_tasks=completed_tasks_at_start,
                start_time=datetime.now().isoformat(),
                symbols=stocks,
            )

        # 🔍 调试信息
        logger.info(f"状态初始化: completed_tasks_at_start={completed_tasks_at_start}, total_tasks={total_tasks}")

        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(self._update_single_stock, stock, s, e) for stock, s, e in tasks_to_run]

            for future in concurrent.futures.as_completed(futures):
                try:
                    result = future.result()
                    if result and result.get("success"):
                        logger.info(f"成功更新 {result.get('symbol')} 数据")
                except Exception as e:
                    logger.error(f"任务执行失败: {e}", exc_info=True)
                finally:
                    with counter_lock:
                        completed_counter += 1
                        elapsed = time.time() - start_time

                        # 🔒 关键修复：确保进度只增不减
                        progress_percent = max(
                            int((completed_counter / max(1, total_tasks)) * 100),
                            self.system_status.data_loading_status.get("progress", 0) if self.system_status else 0,
                        )

                        remaining_tasks = total_tasks - completed_counter

                        # 预估剩余时间
                        estimated_remaining = 0
                        if completed_counter > completed_tasks_at_start:
                            avg_time_per_task = elapsed / (completed_counter - completed_tasks_at_start)
                            estimated_remaining = int(avg_time_per_task * remaining_tasks)

                        # 计算下载速度（基于新增任务）
                        download_speed = 0
                        if elapsed > 0:
                            new_tasks = completed_counter - completed_tasks_at_start
                            download_speed = new_tasks / (elapsed / 60)  # 股票/分钟

                        if self.system_status:
                            self.system_status.update_data_loading_progress(
                                completed_stocks=completed_counter,
                                current_stock=tasks_to_run[min(completed_counter - 1, len(tasks_to_run) - 1)][0]
                                if tasks_to_run and completed_counter > 0
                                else "",
                                progress=progress_percent,
                                download_speed=download_speed,
                                estimated_time_remaining=estimated_remaining,
                            )

                        # 🔒 关键修复：同步更新metadata.json
                        self._update_metadata(len(stocks), completed_counter)

                        now = time.time()
                        if (now - last_save_time) >= self._progress_save_interval:
                            last_save_time = now
                            progress_doc = {
                                "completed_tasks": completed_counter,
                                "total_tasks": total_tasks,
                                "timestamp": datetime.now().isoformat(),
                                "elapsed_seconds": elapsed,
                                "download_speed": download_speed,
                                "original_completed": completed_tasks_at_start,
                            }
                            key_parts = self._build_progress_key(progress_ctx)
                            self._save_progress_breakpoint(key_parts, progress_doc)

        if self.system_status:
            total_elapsed = time.time() - start_time
            self.system_status.set_data_loading_status(
                status="completed",
                progress=100,
                message=f"{data_type.capitalize()} update completed: {start_date} - {end_date}",
                total_elapsed_seconds=total_elapsed,
            )

        key_parts = self._build_progress_key(progress_ctx)
        self._clear_progress_breakpoint(key_parts)

    def _update_metadata(self, total_stocks: int, downloaded_stocks: int):
        """更新metadata.json文件以跟踪下载进度"""
        try:
            metadata_path = Path("/app/trad_data/unified/raw/stock/daily/metadata.json")
            metadata_path.parent.mkdir(parents=True, exist_ok=True)

            # 读取现有metadata（如果存在）
            metadata = {}
            if metadata_path.exists():
                try:
                    with open(metadata_path, encoding="utf-8") as f:
                        metadata = json.load(f)
                except Exception:
                    metadata = {}

            # 更新进度信息
            metadata.update(
                {
                    "total_stocks": total_stocks,
                    "downloaded_stocks": downloaded_stocks,
                    "last_update": datetime.now().isoformat(),
                    "progress_percent": (downloaded_stocks / total_stocks) * 100 if total_stocks > 0 else 0,
                    "status": "downloading" if downloaded_stocks < total_stocks else "completed",
                }
            )

            with open(metadata_path, "w", encoding="utf-8") as f:
                json.dump(metadata, f, ensure_ascii=False, indent=2)

        except Exception as e:
            logger.error(f"更新metadata.json失败: {e}")

    def _update_single_stock(self, symbol: str, start_date: str, end_date: str):
        """更新单个股票的数据"""
        try:
            df = self.dsm.data_loader.load_data_with_fallback(symbol, start_date, end_date)
            if df is not None and not df.empty and self.data_cache:
                self.data_cache.save_data_to_cache(
                    data_type="stock",
                    stock_code=symbol,
                    start_date=start_date,
                    end_date=end_date,
                    adjust="",
                    data=df,
                    source=self.dsm.get_best_source(),
                )

            # 更新metadata.json中的进度
            if self.system_status and self.system_status.data_loading_status:
                current_status = self.system_status.data_loading_status
                downloaded = current_status.get("completed_stocks", 0) + 1
                total = current_status.get("total_stocks", 0)
                self._update_metadata(total, downloaded)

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
        """从业务缓存加载断点 - 修复断点续传逻辑"""
        if not self.data_cache or not self.config.get("enable_biz_cache", False):
            return None
        try:
            progress_data = self.data_cache.get_business_cache(
                key_parts=key_parts,
                ttl_hint=self._progress_ttl_hint,
                data_type="meta",
                prefer=self.config.get("biz_cache_prefer", "kv"),
                fallback=True,
            )

            if progress_data and isinstance(progress_data, dict):
                completed_tasks = int(progress_data.get("completed_tasks", 0))
                original_completed = int(progress_data.get("original_completed", 0))

                # 🔒 关键修复：确保断点数据有效
                if completed_tasks >= original_completed:
                    actual_progress = completed_tasks - original_completed
                    logger.info(
                        f"📊 从断点恢复: 原始进度={original_completed}, 新增完成={actual_progress}, 总计={completed_tasks}"
                    )
                    return progress_data
                else:
                    logger.warning(
                        f"⚠️ 断点数据异常: completed_tasks={completed_tasks}, original_completed={original_completed}"
                    )
                    return {"completed_tasks": original_completed, "original_completed": original_completed}

            # 🔍 同时检查metadata.json作为备用恢复源
            metadata_path = Path("/app/trad_data/unified/raw/stock/daily/metadata.json")
            if metadata_path.exists():
                try:
                    with open(metadata_path, encoding="utf-8") as f:
                        metadata = json.load(f)
                        downloaded = metadata.get("downloaded_stocks", 0)
                        if downloaded > 0:
                            logger.info(f"📁 从metadata.json恢复进度: {downloaded} 只股票已下载")
                            return {"completed_tasks": downloaded, "original_completed": 0}
                except Exception as e:
                    logger.warning(f"从metadata.json恢复失败: {e}")

            return None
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
