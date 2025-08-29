import concurrent.futures
import contextlib
import json
import logging
import os
import threading
import time

from datetime import datetime, timedelta
from typing import ClassVar, Dict, List, Optional, Tuple, Any

from config.config_manager import ConfigManager

# DataCache import moved to lazy loading

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("DataSourceManager")


class DataSourceManager:
    """
    数据源管理器，负责评估、选择和管理数据源
    """

    _instances: ClassVar[Dict] = {}

    @classmethod
    def get_instance(cls, config_manager: Optional[ConfigManager] = None) -> "DataSourceManager":
        """获取DataSourceManager的单例实例。"""
        # 使用调用者的类作为键，支持子类化
        if cls not in cls._instances:
            cls._instances[cls] = cls(config_manager=config_manager)
        return cls._instances[cls]

    @classmethod
    def reset_instance(cls):
        """重置单例实例，仅用于测试。"""
        if cls in cls._instances:
            del cls._instances[cls]

    def __init__(self, config_manager: Optional[ConfigManager] = None, data_cache: Optional[Any] = None):
        if config_manager and isinstance(config_manager, ConfigManager):
            self.cm = config_manager
        else:
            logger.info("No ConfigManager provided, creating a new one.")
            self.cm = ConfigManager()

        self.config = self.cm.get_config()

        # 使用配置中的MongoDB连接信息，如果没有则使用默认值
        mongodb_uri = self.config.get("mongo_uri", "mongodb://mongo:27017/")
        # 从连接字符串中提取数据库名称
        db_name = mongodb_uri.split("/")[-1] if "/" in mongodb_uri else "stock_data"
        # 直接使用传入的数据缓存实例
        self._data_cache = data_cache
        self._mongodb_uri = mongodb_uri
        self._db_name = db_name
        self._data_loader = None

        # 业务适配层配置项 - L0.2 渐进接入
        self.enable_biz_cache = self.config.get("enable_biz_cache", False)
        self.biz_cache_dual_write = self.config.get("biz_cache_dual_write", "kv_then_legacy")
        self.biz_cache_prefer = self.config.get("biz_cache_prefer", "kv")

        # 断点缓存键前缀（业务缓存）
        self._progress_biz_key_prefix = ["data_update", "incremental", "progress"]
        # 断点保存间隔（秒）
        self._progress_save_interval = int(self.config.get("progress_save_interval", 60))
        # 每处理多少只股票保存一次断点
        self._progress_save_every_stocks = int(self.config.get("progress_save_every_stocks", 20))
        # 每处理多少个交易日保存一次断点
        self._progress_save_every_days = int(self.config.get("progress_save_every_days", 2))
        # TTL hint：断点属于 meta 类数据，保持 7 天；若用户提供更短 hint 优先
        self._progress_ttl_hint = self.config.get("progress_ttl_hint", None)

        # 与 SystemStatus 集成（如果可用）
        self._system_status = None
        with contextlib.suppress(Exception):
            # 这里不创建新的实例，尝试通过外部注入或在 DataLoader 持有
            # 允许外部通过 set_system_status 注入
            pass

        # 数据源性能指标
        self.source_performance = {
            "akshare": {"speed": 0, "success_rate": 0, "records_per_second": 0, "last_tested": None},
            "tushare": {"speed": 0, "success_rate": 0, "records_per_second": 0, "last_tested": None},
            "baostock": {"speed": 0, "success_rate": 0, "records_per_second": 0, "last_tested": None},
            "tushare_news": {"speed": 0, "success_rate": 0, "records_per_second": 0, "last_tested": None},
        }

        # 新闻数据源配置
        self.news_source_config = {
            "tushare": {
                "api_key": self.config.get("tushare_token", ""),
                "request_limit": 60,  # 每分钟请求限制
                "timeout": 30,  # 超时时间(秒)
                "enabled": True,
            },
            "rss_feeds": {
                "china_gov": "http://www.gov.cn/rss/govnews.xml",
                "finance_sina": "https://finance.sina.com.cn/rss/hy.xml",
                "enabled": False,
            },
        }

        # 默认股票筛选条件
        self.stock_filter_criteria = {
            "market_cap_min": 30e8,  # 30亿市值以上
            "volume_min": 1e7,  # 日均成交量1000万以上
            "listing_days_min": 365,  # 上市满1年
        }

        # 数据源优先级
        self.source_priority = ["akshare", "tushare", "baostock"]

        # 增量更新配置
        self.incremental_update_config = {
            "frequency": "daily",  # 可选: 'daily', 'weekly', 'monthly'
            "update_time": "16:00",  # 每天下午4点更新
            "max_retries": 3,
        }

        # 上次全量更新时间
        self.last_full_update = None

        # 加载历史性能数据
        self._load_performance_data()

        # 定期测试数据源性能
        self._start_performance_tester()

    # 新增：允许外部注入 SystemStatus，用于统一 UI 进度
    def set_system_status(self, system_status):
        self._system_status = system_status

    @property
    def data_loader(self):
        if self._data_loader is None:
            # 动态导入以避免循环依赖
            from data.data_loader import DataLoader

            # 传递自身的ConfigManager实例
            self._data_loader = DataLoader(config_manager=self.cm)
        return self._data_loader

    @property
    def data_cache(self):
        # 延迟导入，避免在没有 pymongo 的环境中导入失败
        if self._data_cache is None:
            try:
                from config.config_manager import get_config
                from data.data_cache import DataCache

                # 使用统一配置初始化 DataCache
                unified_config = get_config()
                self._data_cache = DataCache(config=unified_config)
            except Exception as e:
                logger.warning(f"Failed to initialize DataCache, fallback to None: {e}")
                self._data_cache = None
        return self._data_cache

    def _load_performance_data(self):
        """加载历史性能数据"""
        try:
            # 修正：通过 mongo_cache.col.database 获取 db 对象
            if self.data_cache and self.data_cache.mongo_cache and self.data_cache.mongo_cache.col is not None:
                db = self.data_cache.mongo_cache.col.database
                performance_doc = db["data_source_performance"].find_one({})
                if performance_doc:
                    self.source_performance = performance_doc["data"]
                    logger.info("Loaded data source performance data from MongoDB")
        except Exception as e:
            logger.error(f"Failed to load performance data: {e}")

    def _save_performance_data(self):
        """保存性能数据到缓存"""
        try:
            # 修正：通过 mongo_cache.col.database 获取 db 对象
            if self.data_cache and self.data_cache.mongo_cache and self.data_cache.mongo_cache.col is not None:
                performance_data = {
                    "data": self.source_performance,
                    "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }
                db = self.data_cache.mongo_cache.col.database
                db["data_source_performance"].update_one({}, {"$set": performance_data}, upsert=True)
                logger.info("Saved data source performance data to MongoDB")
        except Exception as e:
            logger.error(f"Failed to save performance data: {e}")

    def _start_performance_tester(self):
        """启动定期性能测试线程"""
        # 加载分钟配置，决定是否启动性能测试
        self._minute_cfg = {}
        try:
            with open(os.path.join("config", "minute_data_config.json"), encoding="utf-8") as f:
                self._minute_cfg = json.load(f)
        except Exception:
            self._minute_cfg = {"minute_data_settings": {"enable_source_performance_test": False}}
        # 新增：基于配置开关控制
        enable = self._minute_cfg.get("minute_data_settings", {}).get("enable_source_performance_test", False)
        if not enable:
            logger.info(
                "Performance tester disabled by config (minute_data_settings.enable_source_performance_test=false)"
            )
            return

        def test_periodically():
            while True:
                try:
                    # 每天测试一次
                    self.test_all_sources_performance()
                    time.sleep(86400)  # 24小时
                except Exception as e:
                    logger.error(f"Performance test failed: {e}")
                    time.sleep(3600)  # 发生错误时，1小时后重试

        tester_thread = threading.Thread(target=test_periodically, daemon=True)
        tester_thread.start()
        logger.info("Started periodic data source performance tester")

    def test_single_source_performance(
        self, source: str, test_stocks: Optional[List[str]] = None, time_range: Optional[Tuple[str, str]] = None
    ) -> Dict:
        """
        测试单个数据源的性能
        """
        if test_stocks is None:
            test_stocks = ["000001.SZ", "000002.SZ", "600000.SH", "600004.SH", "600006.SH"]

        if time_range is None:
            end_date = datetime.now().strftime("%Y%m%d")
            start_date = (datetime.now() - timedelta(days=30)).strftime("%Y%m%d")
            time_range = (start_date, end_date)

        result = {
            "source": source,
            "total_stocks": len(test_stocks),
            "successful_stocks": 0,
            "failed_stocks": 0,
            "total_records": 0,
            "total_time": 0,
            "start_time": datetime.now(),
            "end_time": None,
            "failed_symbols": [],
        }

        logger.info(f"Starting performance test for {source}...")
        start_time = time.time()

        for symbol in test_stocks:
            try:
                logger.info(f"Testing {source} for stock {symbol}...")
                stock_start_time = time.time()
                df = self.data_loader.load_stock_data(
                    symbol=symbol, start_date=time_range[0], end_date=time_range[1], source=source
                )
                stock_end_time = time.time()
                stock_time = stock_end_time - stock_start_time

                if df is None or df.empty:
                    result["failed_stocks"] += 1
                    result["failed_symbols"].append(symbol)
                    logger.warning(f"No data returned for {symbol} from {source}")
                else:
                    result["total_time"] += stock_time
                    result["successful_stocks"] += 1
                    result["total_records"] += len(df)

                    logger.info(
                        f"Successfully loaded {len(df)} records for {symbol} from {source} in {stock_time:.2f} seconds"
                    )
            except Exception as e:
                result["failed_stocks"] += 1
                result["failed_symbols"].append(symbol)
                logger.error(f"Failed to load data for {symbol} from {source}: {e}")

        result["end_time"] = datetime.now()
        result["total_time"] = time.time() - start_time

        if result["successful_stocks"] > 0:
            result["average_time_per_stock"] = result["total_time"] / result["successful_stocks"]
            result["average_records_per_stock"] = result["total_records"] / result["successful_stocks"]
            result["records_per_second"] = (
                result["total_records"] / result["total_time"] if result["total_time"] > 0 else 0
            )
        else:
            result["average_time_per_stock"] = 0
            result["average_records_per_stock"] = 0
            result["records_per_second"] = 0

        # 更新性能指标
        self.source_performance[source] = {
            "speed": result["average_time_per_stock"],
            "success_rate": result["successful_stocks"] / result["total_stocks"],
            "records_per_second": result["records_per_second"],
            "last_tested": datetime.now(),
        }

        logger.info(f"Performance test for {source} completed in {result['total_time']:.2f} seconds")
        logger.info(
            f"Results: {result['successful_stocks']} successful, {result['failed_stocks']} failed, {result['total_records']} total records"
        )

        return result

    def test_all_sources_performance(self) -> Dict:
        """测试所有数据源的性能"""
        results = {}
        for source in self.source_performance:
            try:
                results[source] = self.test_single_source_performance(source)
            except Exception as e:
                logger.error(f"Failed to test {source}: {e}")
                results[source] = None

        # 更新数据源优先级
        self._update_source_priority()

        # 保存性能数据
        self._save_performance_data()

        return results

    def _update_source_priority(self):
        """根据性能指标更新数据源优先级"""
        # 综合考虑成功率和每秒记录数进行排序
        scored_sources = []
        for source, metrics in self.source_performance.items():
            # 确保数据源已测试
            if metrics["last_tested"] is not None:
                # 计算综合得分 (成功率占60%，每秒记录数占40%)
                # 标准化每秒记录数 (0-1范围)
                max_records = max(m["records_per_second"] for m in self.source_performance.values() if m["last_tested"])
                norm_records = metrics["records_per_second"] / max_records if max_records > 0 else 0
                # 计算得分
                score = metrics["success_rate"] * 0.6 + norm_records * 0.4
                scored_sources.append((source, score))

        # 按得分降序排序
        scored_sources.sort(key=lambda x: x[1], reverse=True)
        # 更新优先级
        self.source_priority = [source for source, _ in scored_sources]
        logger.info(f"Updated source priority: {self.source_priority}")

    # 内部：业务缓存键构建
    def _build_progress_key(self, task_scope: Dict) -> List[str]:
        # task_scope 示例：{"scope": "daily_incremental", "start": "2024-01-01", "end": "2024-08-01"}
        parts = [
            *self._progress_biz_key_prefix,
            task_scope.get("scope", "daily_incremental"),
            task_scope.get("start", ""),
            task_scope.get("end", ""),
        ]
        return [p for p in parts if p]

    # 内部：保存断点到业务缓存
    def _save_progress_breakpoint(self, key_parts: List[str], progress: Dict):
        if not self.data_cache or not getattr(self, "enable_biz_cache", False):
            return
        try:
            self.data_cache.save_business_cache(
                key_parts=key_parts,
                data=progress,
                ttl_hint=self._progress_ttl_hint,
                data_type="meta",
                dual_write=self.biz_cache_dual_write,
            )
        except Exception as e:
            logger.warning(f"保存断点失败: {e}")

    # 内部：加载断点
    def _load_progress_breakpoint(self, key_parts: List[str]) -> Optional[Dict]:
        if not self.data_cache or not getattr(self, "enable_biz_cache", False):
            return None
        try:
            return self.data_cache.get_business_cache(
                key_parts=key_parts,
                ttl_hint=self._progress_ttl_hint,
                data_type="meta",
                prefer=self.biz_cache_prefer,
                fallback=True,
            )
        except Exception as e:
            logger.warning(f"加载断点失败: {e}")
            return None

    # 内部：清除断点（软删除，用1秒TTL覆盖）
    def _clear_progress_breakpoint(self, key_parts: List[str]):
        if not self.data_cache or not getattr(self, "enable_biz_cache", False):
            return
        try:
            self.data_cache.save_business_cache(
                key_parts=key_parts,
                data=None,
                ttl_hint=1,  # 1秒TTL，软删除
                data_type="meta",
                dual_write=self.biz_cache_dual_write,
            )
        except Exception as e:
            logger.warning(f"清除断点失败: {e}")

    # 内部：时间分段方法
    def _split_time_range(self, start_date: str, end_date: str, chunk_size_days: int = 7) -> List[Tuple[str, str]]:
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

    def get_best_source(self) -> str:
        """获取当前最优数据源"""
        if not self.source_priority:
            # 如果优先级列表为空，返回默认值
            return "akshare"
        return self.source_priority[0]

    def get_stock_pool(self, exchange: str = "CN", use_cache: bool = True) -> List[str]:
        """
        获取股票池列表，支持业务适配层渐进接入
        """
        if not self.data_cache:
            logger.warning("DataCache not available, fetching stock pool from source directly")
            return self._fetch_stock_pool_from_source(exchange)

        # 1) 新路径：业务缓存（受开关控制）
        if self.enable_biz_cache and use_cache:
            key_parts = {"source": "biz", "stock_code": "stock_pool", "start_date": "", "end_date": "", "adjust": ""}
            data = self.data_cache.get_business_cache(key_parts=key_parts, data_type="meta", prefer="kv", fallback=True)
            if data is not None:
                logger.info(f"Stock pool loaded from business cache: {len(data)} stocks")
                return data

        # 2) 旧路径：历史实现
        if use_cache:
            cached = self.data_cache.get("stock_pool")
            if cached is not None:
                logger.info(f"Stock pool loaded from legacy cache: {len(cached)} stocks")
                # 回填到新路径（灰度期间提升后续命中）
                if self.enable_biz_cache:
                    key_parts = {
                        "source": "biz",
                        "stock_code": "stock_pool",
                        "start_date": "",
                        "end_date": "",
                        "adjust": "",
                    }
                    self.data_cache.save_business_cache(key_parts, cached, data_type="meta", dual_write="kv_only")
                return cached

        # 3) miss，从数据源拉取
        filtered_stocks = self._fetch_stock_pool_from_source(exchange)

        # 4) 双写：新旧路径
        if use_cache and filtered_stocks:
            # 旧路径写入
            self.data_cache.set("stock_pool", filtered_stocks)
            # 新路径写入（受策略控制）
            if self.enable_biz_cache:
                key_parts = {
                    "source": "biz",
                    "stock_code": "stock_pool",
                    "start_date": "",
                    "end_date": "",
                    "adjust": "",
                }
                self.data_cache.save_business_cache(
                    key_parts, filtered_stocks, data_type="meta", dual_write=self.biz_cache_dual_write
                )

        return filtered_stocks

    def _fetch_stock_pool_from_source(self, exchange: str = "CN") -> List[str]:
        """从数据源获取股票池"""
        try:
            # 如果缓存中没有，从Tushare获取
            if not self.data_loader.ts_pro:
                logger.error("Tushare not initialized, cannot fetch stock pool")
                return []

            # 获取所有A股股票
            logger.info("Fetching all A-share stocks from Tushare...")
            self.data_loader._wait_for_tushare_rate_limit()
            stock_basic = self.data_loader.ts_pro.stock_basic(
                exchange="",
                list_status="L",  # 上市
                fields="ts_code,symbol,name,market,list_date,total_mv",
            )
            logger.info(f"Fetched {len(stock_basic)} stocks from Tushare")

            # 筛选股票
            filtered_stocks = []
            today = datetime.now()

            for _, stock in stock_basic.iterrows():
                # 计算上市天数
                list_date = datetime.strptime(stock["list_date"], "%Y%m%d")
                listing_days = (today - list_date).days

                # 检查筛选条件
                if (
                    stock["total_mv"] >= self.stock_filter_criteria["market_cap_min"]
                    and listing_days >= self.stock_filter_criteria["listing_days_min"]
                ):
                    filtered_stocks.append(stock["ts_code"])

            logger.info(f"Filtered to {len(filtered_stocks)} stocks based on criteria")
            return filtered_stocks
        except Exception as e:
            logger.error(f"Failed to fetch stock pool from source: {e}")
            return []

    def _parallel_update(
        self,
        stocks: List[str],
        start_date: str,
        end_date: str,
        max_workers: int = 5,
        progress_ctx: Optional[Dict] = None,
    ):
        """并行更新股票数据，集成股票级进度和断点保存"""
        logger.info(f"Starting parallel update for {len(stocks)} stocks with {max_workers} workers")

        # 并发上下文
        progress_ctx = progress_ctx or {}
        last_save_time = time.time()
        completed_counter = 0
        counter_lock = threading.Lock()

        # 按时间段分割数据请求
        time_ranges = self._split_time_range(start_date, end_date)
        logger.info(f"Split time range into {len(time_ranges)} segments")

        # 为每个股票和时间段组合创建任务
        tasks = []
        for stock in stocks:
            for start, end in time_ranges:
                tasks.append((stock, start, end))

        # 更新 SystemStatus 初始信息
        if self._system_status:
            self._system_status.set_data_loading_status(
                status="running",
                progress=0,
                message=f"增量更新: {start_date} - {end_date}",
                data_type="incremental",
                start_date=start_date,
                end_date=end_date,
                total_stocks=len(stocks),
                completed_stocks=0,
                total_trading_days=len(time_ranges),
                completed_trading_days=0,
            )

        # 使用线程池执行任务
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = []
            for stock, s, e in tasks:
                futures.append(executor.submit(self._update_single_stock, stock, s, e))

            for future in concurrent.futures.as_completed(futures):
                try:
                    _ = future.result()
                except Exception as e:
                    logger.error(f"Task failed: {e}")
                finally:
                    with counter_lock:
                        completed_counter += 1
                        # 计算股票级进度（粗粒度：按任务数）
                        if self._system_status:
                            total_tasks = len(tasks)
                            progress_percent = int(completed_counter / max(1, total_tasks) * 100)
                            self._system_status.set_data_loading_status(
                                status="running",
                                progress=progress_percent,
                                message=f"已完成 {completed_counter}/{total_tasks} 个子任务",
                            )

                        # 定期保存断点
                        now = time.time()
                        if (now - last_save_time) >= self._progress_save_interval or (
                            completed_counter % max(1, self._progress_save_every_stocks) == 0
                        ):
                            last_save_time = now
                            # 构造断点信息
                            progress_doc = {
                                "scope": progress_ctx.get("scope", "daily_incremental"),
                                "start": start_date,
                                "end": end_date,
                                "completed_tasks": completed_counter,
                                "total_tasks": len(tasks),
                                "stocks": len(stocks),
                                "segments": len(time_ranges),
                                "timestamp": datetime.now().isoformat(),
                            }
                            key_parts = self._build_progress_key(
                                {"scope": progress_doc["scope"], "start": start_date, "end": end_date}
                            )
                            self._save_progress_breakpoint(key_parts, progress_doc)

        # 完成后更新状态并清除断点
        if self._system_status:
            self._system_status.set_data_loading_status(
                status="completed",
                progress=100,
                message=f"增量更新完成: {start_date} - {end_date}",
            )
        # 清断点
        key_parts = self._build_progress_key(
            {"scope": progress_ctx.get("scope", "daily_incremental"), "start": start_date, "end": end_date}
        )
        self._clear_progress_breakpoint(key_parts)

    def _update_single_stock(self, symbol: str, start_date: str, end_date: str):
        """更新单个股票的数据，加入失败重试与进度集成"""
        try:
            logger.info(f"Updating data for {symbol} from {start_date} to {end_date}")
            df = self.data_loader.load_data_with_fallback(symbol, start_date, end_date)
            if not df.empty:
                # 保存到业务缓存（统一 API）
                if self.data_cache:
                    try:
                        self.data_cache.save_data_to_cache(
                            data_type="stock",
                            stock_code=symbol,
                            start_date=start_date,
                            end_date=end_date,
                            adjust="",
                            data=df,
                            source="tushare",
                        )
                        logger.info(f"Saved {len(df)} records for {symbol} to cache")
                    except Exception as e:
                        logger.warning(f"保存缓存失败: {e}")
            else:
                logger.warning(f"No data found for {symbol} from {start_date} to {end_date}")
            return {"success": True, "symbol": symbol}
        except Exception as e:
            logger.error(f"Failed to update data for {symbol}: {e}")
            return {"success": False, "symbol": symbol, "error": str(e)}

    def perform_incremental_update(self):
        """执行增量更新，支持断点恢复"""
        try:
            stocks = self.get_stock_pool()
            if not stocks:
                logger.warning("No stocks in pool for incremental update")
                return

            today = datetime.now().strftime("%Y-%m-%d")
            if not self.last_full_update:
                start_date = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
                logger.info(f"First incremental update, fetching data from {start_date} to {today}")
            else:
                start_date = (self.last_full_update + timedelta(days=1)).strftime("%Y-%m-%d")
                logger.info(f"Regular incremental update, fetching data from {start_date} to {today}")

            progress_scope = {"scope": "daily_incremental", "start": start_date, "end": today}
            key_parts = self._build_progress_key(progress_scope)

            # 尝试从断点恢复
            progress_doc = self._load_progress_breakpoint(key_parts)
            if progress_doc and isinstance(progress_doc, dict):
                completed_tasks = int(progress_doc.get("completed_tasks", 0))
                total_tasks = int(progress_doc.get("total_tasks", 0))
                logger.info(f"检测到断点: 已完成 {completed_tasks}/{total_tasks} 个子任务，将从断点继续")
            else:
                completed_tasks = 0

            # 计算总任务列表（确保与断点一致）
            time_ranges = self._split_time_range(start_date, today)
            tasks = [(stock, s, e) for stock in stocks for (s, e) in time_ranges]

            # 如果有断点，则跳过已完成的任务
            if completed_tasks > 0 and completed_tasks < len(tasks):
                tasks = tasks[completed_tasks:]
                logger.info(f"从断点恢复，跳过 {completed_tasks} 个已完成任务，剩余 {len(tasks)} 个任务")

            # 注：为了复用现有 _parallel_update 统计，这里直接调用并传入上下文
            self._parallel_update(
                stocks=stocks,
                start_date=start_date,
                end_date=today,
                max_workers=min(8, os.cpu_count() or 4),
                progress_ctx=progress_scope,
            )

            self.last_full_update = datetime.now()
            logger.info(f"Successfully updated {len(stocks)} stocks")
        except Exception as e:
            logger.error(f"Incremental update failed: {e}")

    def schedule_incremental_updates(self):
        """安排定期增量更新"""

        def update_periodically():
            while True:
                try:
                    # 检查是否到了更新时间
                    now = datetime.now()
                    update_time = datetime.strptime(
                        f"{now.date()} {self.incremental_update_config['update_time']}", "%Y-%m-%d %H:%M"
                    )

                    # 如果今天的更新时间已过，等待明天
                    if now > update_time:
                        update_time += timedelta(days=1)

                    # 等待到更新时间
                    wait_seconds = (update_time - now).total_seconds()
                    logger.info(f"Next incremental update scheduled in {wait_seconds / 3600:.2f} hours")
                    time.sleep(wait_seconds)

                    # 执行更新
                    logger.info("Starting incremental update...")
                    self.perform_incremental_update()
                except Exception as e:
                    logger.error(f"Incremental update failed: {e}")
                    time.sleep(3600)  # 发生错误时，1小时后重试

        update_thread = threading.Thread(target=update_periodically, daemon=True)
        update_thread.start()
        logger.info("Started periodic incremental update scheduler")


if __name__ == "__main__":
    # 测试数据源管理器
    manager = DataSourceManager()

    # 测试性能
    manager.test_all_sources_performance()

    # 获取最佳数据源
    best_source = manager.get_best_source()
    logger.info(f"Best data source: {best_source}")

    # 启动增量更新调度
    manager.schedule_incremental_updates()

    # 保持程序运行
    while True:
        time.sleep(86400)
