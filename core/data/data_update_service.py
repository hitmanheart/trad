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
        self._scheduler_lock = threading.Lock()

        # 初始化断点续传缓存相关属性
        self._progress_biz_key_prefix = ["data_update_service"]  # 业务键前缀
        self._progress_ttl_hint = 7 * 24 * 3600  # 7天TTL（秒）

        # 从配置读取进度保存间隔，缺失时使用默认值
        self._progress_save_interval = self.config.get("data_download", {}).get(
            "progress_save_interval", self.config.get("progress_save_interval", 30)
        )

        # 读取每日增量更新时间配置（默认18:00），从 UI 写入的 /app/config/update_config.json 中加载
        # - 设计：最小入侵，仅在本服务内部消费该配置，不改动 ConfigManager 契约
        # - 容错：配置缺失或格式错误时回退为默认值
        self.update_time_str = "18:00"
        try:
            cfg_path = Path("/app/config/update_config.json")
            if cfg_path.exists():
                with open(cfg_path, encoding="utf-8") as f:
                    update_cfg = json.load(f)
                time_str = update_cfg.get("stock_update_time")
                if isinstance(time_str, str):
                    # 基础格式校验 HH:MM，不做复杂校验以保持健壮
                    try:
                        datetime.strptime(time_str, "%H:%M")
                        self.update_time_str = time_str
                        logger.info(f"已从 update_config.json 读取股票增量更新时间: {self.update_time_str}")
                    except ValueError:
                        logger.warning("update_config.json 中 stock_update_time 非法，回退默认 18:00")
                else:
                    logger.info("update_config.json 未设置 stock_update_time，使用默认 18:00")
            else:
                logger.info("未找到 /app/config/update_config.json，使用默认增量更新时间 18:00")
        except Exception as e:
            logger.warning(f"读取更新配置失败（使用默认 18:00）: {e}")
        # 确保 DataSourceManager 的 data_loader 属性正确设置
        if not hasattr(self.dsm, "data_loader") or self.dsm.data_loader is None:
            from trad_data.loader.data_loader import DataLoader

            # 先构造，再显式完成双向注入，避免对 DataLoader.__init__ 的签名假设
            _dl = DataLoader(config_manager)
            if hasattr(_dl, "set_data_source_manager"):
                try:
                    _dl.set_data_source_manager(self.dsm)
                except Exception as e:
                    logger.warning(f"DataLoader 反向注入 DataSourceManager 失败: {e}")
            if hasattr(self.dsm, "set_data_loader"):
                try:
                    self.dsm.set_data_loader(_dl)
                except Exception as e:
                    logger.warning(f"DataSourceManager.set_data_loader 调用失败，降级为直接赋值: {e}")
                    self.dsm.data_loader = _dl
            else:
                self.dsm.data_loader = _dl
            logger.info("DataSourceManager 的 data_loader 属性已初始化。")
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
        """为指定的股票列表加载历史数据，支持断点续传和自动重启。"""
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

            # 自动重启机制
            self._auto_restart_load(stocks, start_date, end_date, progress_scope)

            logger.info(f"成功为 {len(stocks)} 只股票加载了从 {start_date} 到 {end_date} 的历史数据。")
        except Exception as e:
            logger.error(f"历史数据加载失败: {e}", exc_info=True)

    def _auto_restart_load(self, stocks: List[str], start_date: str, end_date: str, progress_scope: Dict):
        """自动重启下载机制 - 确保数据100%下载完成"""
        max_restart_attempts = 5  # 最多重启5次
        restart_count = 0

        while restart_count < max_restart_attempts:
            try:
                # 检查当前进度
                key_parts = self._build_progress_key(progress_scope)
                _ = self._load_progress_breakpoint(key_parts)  # 加载断点但不使用，用于检查是否存在

                # 获取实际下载的文件数量
                actual_downloaded = self._count_downloaded_files()
                expected_total = len(stocks)

                logger.info(f"自动重启检查: 期望下载{expected_total}只股票，实际已下载{actual_downloaded}只")

                # 如果下载完成，直接返回
                if actual_downloaded >= expected_total:
                    logger.info("所有股票数据已下载完成")
                    return

                # 如果未完成，继续下载剩余股票
                remaining_stocks = self._get_remaining_stocks(stocks)
                if remaining_stocks:
                    logger.info(f"检测到{len(remaining_stocks)}只股票未完成下载，继续下载...")
                    self._run_update_task(remaining_stocks, start_date, end_date, progress_scope, "historical")

                    # 再次检查是否完成
                    new_count = self._count_downloaded_files()
                    if new_count >= expected_total:
                        logger.info("剩余股票数据下载完成")
                        return

                restart_count += 1
                if restart_count < max_restart_attempts:
                    logger.warning(f"第{restart_count}次重启尝试，等待60秒后重试...")
                    time.sleep(60)

            except Exception as e:
                logger.error(f"自动重启过程中发生错误: {e}", exc_info=True)
                restart_count += 1
                if restart_count < max_restart_attempts:
                    time.sleep(60)

        logger.error(f"达到最大重启次数{max_restart_attempts}次，仍有股票未完成下载")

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

        # 计算本次任务的并发度（方案B）：
        # 1) 优先使用 config.data_sources.tushare.max_workers；
        # 2) 其次使用 data_download.lightweight_cache.max_workers；
        # 3) 最终回退为 min(4, cpu_count)；
        # 4) 为避免极端配置，最终再与 cpu_count 做一次最小值限幅。
        _cpu = os.cpu_count() or 4
        _fallback = min(4, _cpu)
        try:
            _configured = int(
                self.config.get("data_sources", {})
                .get("tushare", {})
                .get(
                    "max_workers",
                    self.config.get("data_download", {}).get("lightweight_cache", {}).get("max_workers", _fallback),
                )
            )
        except (ValueError, TypeError):
            _configured = _fallback
        effective_workers = max(1, min(_configured, _cpu))

        self._parallel_update(
            stocks=stocks,
            start_date=start_date,
            end_date=end_date,
            # 使用上述计算得到的有效并发度，配合 Tushare 全局限频，避免 429
            max_workers=effective_workers,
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
                        if completed_counter > completed_tasks_at_start:
                            avg_time_per_task = elapsed / (completed_counter - completed_tasks_at_start)
                            estimated_remaining = int(avg_time_per_task * remaining_tasks)

                        # 计算下载速度（基于新增任务）
                        download_speed = 0
                        if elapsed > 0:
                            new_tasks = completed_counter - completed_tasks_at_start
                            download_speed = new_tasks / (elapsed / 60)  # 股票/分钟

                        # 🔧 实时统计实际文件数量，确保显示准确
                        actual_downloaded = 0
                        try:
                            import os

                            data_dir = "/app/trad_data/unified/raw/stock/daily"
                            if os.path.exists(data_dir):
                                for file in os.listdir(data_dir):
                                    if file.endswith("_daily.csv") and "_" in file and not file.startswith("."):
                                        file_path = os.path.join(data_dir, file)
                                        if os.path.getsize(file_path) > 100:  # 文件大于100字节
                                            actual_downloaded += 1
                        except Exception:
                            actual_downloaded = completed_counter

                        if self.system_status:
                            self.system_status.update_data_loading_progress(
                                completed_stocks=actual_downloaded,  # 使用实际文件统计
                                current_stock=tasks_to_run[min(completed_counter - 1, len(tasks_to_run) - 1)][0]
                                if tasks_to_run and completed_counter > 0
                                else "",
                                progress=progress_percent,
                                download_speed=download_speed,
                                estimated_time_remaining=estimated_remaining,
                            )

                        # 🔒 关键修复：同步更新metadata.json - 使用实际文件统计
                        self._update_metadata(len(stocks), actual_downloaded)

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

    def _update_metadata(self, total_stocks: int, downloaded_stocks: Optional[int] = None):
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

            # 基于实际文件统计已下载股票数 - 修复计数逻辑
            actual_downloaded = 0
            if os.path.exists("/app/trad_data/unified/raw/stock/daily"):
                for file in os.listdir("/app/trad_data/unified/raw/stock/daily"):
                    if (
                        file.endswith("_daily.csv")
                        and "_" in file
                        and not file.startswith("TEST")
                        and not file.startswith(".")
                    ):
                        actual_downloaded += 1

            # 修复计数器异常：使用实际文件数量，忽略异常计数值
            if downloaded_stocks is None or downloaded_stocks > total_stocks * 2:
                downloaded_stocks = actual_downloaded
            else:
                downloaded_stocks = max(min(downloaded_stocks, actual_downloaded), actual_downloaded)

            # 确保进度百分比合理
            progress_percent = (downloaded_stocks / total_stocks) * 100 if total_stocks > 0 else 0
            progress_percent = min(progress_percent, 100.0)  # 限制最大100%

            # 分离进度信息和股票数据记录
            progress_info = {
                "total_stocks": total_stocks,
                "downloaded_stocks": downloaded_stocks,
                "last_update": datetime.now().isoformat(),
                "progress_percent": progress_percent,
                "status": "downloading" if downloaded_stocks < total_stocks else "completed",
            }

            # 保留原有的股票数据记录（非progress相关的键）
            stock_records = {
                k: v
                for k, v in metadata.items()
                if k not in ["total_stocks", "downloaded_stocks", "last_update", "progress_percent", "status"]
            }

            # 合并进度信息和股票数据记录
            stock_records.update(progress_info)
            metadata = stock_records

            with open(metadata_path, "w", encoding="utf-8") as f:
                json.dump(metadata, f, ensure_ascii=False, indent=2)

        except Exception as e:
            logger.error(f"更新metadata.json失败: {e}")

    def _update_single_stock(self, symbol: str, start_date: str, end_date: str):
        """更新单个股票的数据"""
        try:
            loader = self.dsm.get_loader("tushare")  # 获取正确的数据加载器
            df = loader.load_stock_daily(symbol, start_date, end_date)
            if df is not None and not df.empty:
                # 保存到缓存层
                if self.data_cache:
                    self.data_cache.save_data_to_cache(
                        data_type="stock",
                        symbol=symbol,
                        start_date=start_date,
                        end_date=end_date,
                        adjust="",
                        data=df,
                    )

                # 保存到文件系统CSV
                try:
                    from trad_data.data_manager import UnifiedDataManager

                    dm = UnifiedDataManager()
                    dm.save_stock_data(symbol, df, data_type="daily")
                    logger.debug(f"股票 {symbol} 数据已保存到CSV文件")
                except Exception as e:
                    logger.warning(f"保存 {symbol} 数据到CSV文件失败: {e}")

            # 更新SystemStatus和metadata.json中的进度
            if self.system_status:
                current_status = self.system_status.data_loading_status
                completed_stocks = current_status.get("completed_stocks", 0) + 1
                total_stocks = current_status.get("total_stocks", 0)

                # 计算进度百分比
                total_stocks = current_status.get("total_stocks", 1)
                progress_percent = int((completed_stocks / max(1, total_stocks)) * 100)

                # 实时更新SystemStatus中的进度
                self.system_status.update_data_loading_progress(
                    completed_stocks=completed_stocks, current_stock=symbol, progress=progress_percent
                )

                # 同步更新metadata.json
                self._update_metadata(total_stocks, completed_stocks)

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

    def _count_downloaded_files(self) -> int:
        """统计实际下载的CSV文件数量"""
        try:
            daily_dir = Path("/app/trad_data/unified/raw/stock/daily")
            if not daily_dir.exists():
                return 0

            csv_files = list(daily_dir.glob("*_daily.csv"))
            return len(csv_files)
        except Exception as e:
            logger.warning(f"统计下载文件数量失败: {e}")
            return 0

    def _get_remaining_stocks(self, all_stocks: List[str]) -> List[str]:
        """获取尚未完成下载的股票列表"""
        try:
            daily_dir = Path("/app/trad_data/unified/raw/stock/daily")
            if not daily_dir.exists():
                return all_stocks

            # 获取已下载的股票代码
            downloaded_codes = set()
            for csv_file in daily_dir.glob("*_daily.csv"):
                # 从文件名提取股票代码（格式：000001_0_241_daily.csv）
                filename = csv_file.stem
                parts = filename.split("_")
                if len(parts) >= 1:
                    stock_code = parts[0]
                    downloaded_codes.add(stock_code)

            # 返回未下载的股票
            remaining = [stock for stock in all_stocks if stock not in downloaded_codes]
            logger.info(f"剩余未下载股票: {len(remaining)}只")
            return remaining

        except Exception as e:
            logger.error(f"获取剩余股票列表失败: {e}")
            return all_stocks  # 出错时返回全部股票，避免遗漏

    def schedule_incremental_updates(self, update_time_str: Optional[str] = None, restart: bool = False) -> bool:
        """对外调度入口（兼容旧契约）
        - 可更新每日增量执行时间（格式：HH:MM）
        - 若线程未启动则启动；restart=True 时确保线程存活并应用新的时间
        返回：是否成功
        """
        try:
            # 统一加锁，避免竞态
            if not hasattr(self, "_scheduler_lock"):
                self._scheduler_lock = threading.Lock()
            with self._scheduler_lock:
                if update_time_str:
                    try:
                        datetime.strptime(update_time_str, "%H:%M")
                        self.update_time_str = update_time_str
                        logger.info(f"已更新每日增量更新时间为 {self.update_time_str}")
                    except ValueError:
                        logger.warning(
                            f"传入的更新时间格式非法（应为 HH:MM）：{update_time_str}，忽略并沿用 {self.update_time_str}"
                        )
                # 启动或确保线程运行
                if self._update_thread is None or not self._update_thread.is_alive():
                    self._update_thread = threading.Thread(target=self._update_periodically, daemon=True)
                    self._update_thread.start()
                    logger.info(f"已启动增量更新调度线程（每日 {self.update_time_str}）")
                else:
                    if restart:
                        # 当前实现中线程内部基于 self.update_time_str 计算下次运行时间，不做强杀，仅更新时间生效于下一轮
                        logger.info(f"调度线程已在运行，已应用新的时间配置：{self.update_time_str}")
            return True
        except Exception as e:
            logger.error(f"schedule_incremental_updates 执行失败: {e}", exc_info=True)
            return False
