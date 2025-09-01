import contextlib
import logging
import threading

from datetime import datetime, timedelta

# DataCache import moved to lazy loading
# DataLoader 前向声明，避免循环导入
from typing import TYPE_CHECKING, Any, ClassVar, Dict, List, Optional, Tuple, TypedDict

from config.config_manager import ConfigManager


# 定义数据源健康状态的类型结构
class SourceHealth(TypedDict):
    last_success: datetime
    consecutive_failures: int
    is_healthy: bool


if TYPE_CHECKING:
    from trad_data.loader.data_loader import DataLoader

# 配置日志
logger = logging.getLogger(__name__)


class DataSourceManager:
    """
    数据源管理器，负责评估、选择和管理数据源
    """

    _instances: ClassVar[Dict[type, "DataSourceManager"]] = {}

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

    def __init__(
        self,
        config_manager: Optional[ConfigManager] = None,
        data_cache: Optional[Any] = None,
        data_loader: Optional["DataLoader"] = None,
    ):
        if config_manager:
            self.cm = config_manager
        else:
            logger.info("No ConfigManager provided, creating a new one.")
            self.cm = ConfigManager()

        self.config = self.cm.get_config()
        # 先初始化 _data_loader，避免后续被覆盖
        self._data_loader: Optional[DataLoader] = None  # 延迟初始化，通过 set_data_loader 设置

        # 方案B：新增简易加载器缓存（仅对高频数据源启用，如tushare），并发安全
        self._loader_cache: Dict[str, Any] = {}
        self._loader_cache_lock = threading.Lock()

        # 初始化时验证配置
        if data_loader:
            self.set_data_loader(data_loader)
        self._validate_configuration()

        # 使用配置中的MongoDB连接信息，如果没有则使用默认值
        mongodb_uri = self.config.get("mongo_uri", "mongodb://mongo:27017/")
        # 从连接字符串中提取数据库名称
        db_name = mongodb_uri.split("/")[-1] if "/" in mongodb_uri else "stock_data"
        # 直接使用传入的数据缓存实例
        self._data_cache = data_cache
        self._mongodb_uri = mongodb_uri
        self._db_name = db_name

        # 业务适配层配置项 - L0.2 渐进接入
        self.enable_biz_cache = self.config.get("enable_biz_cache", False)
        self.biz_cache_dual_write = self.config.get("biz_cache_dual_write", "kv_then_legacy")
        self.biz_cache_prefer = self.config.get("biz_cache_prefer", "kv")

        # 🔧 关键新增：90分钟超时降级配置
        self.timeout_config = {
            "tushare": {
                "primary_timeout": 90 * 60,  # 90分钟主超时
                "fallback_timeout": 30 * 60,  # 30分钟降级超时
                "retry_attempts": 3,
                "health_check": True,
            },
            "akshare": {
                "timeout": 60 * 60,  # 60分钟
                "retry_attempts": 2,
            },
            "baostock": {
                "timeout": 60 * 60,  # 60分钟
                "retry_attempts": 2,
            },
        }

        # 数据源状态追踪
        self.source_health: Dict[str, SourceHealth] = {
            "tushare": {"last_success": datetime.min, "consecutive_failures": 0, "is_healthy": True},
            "akshare": {"last_success": datetime.min, "consecutive_failures": 0, "is_healthy": True},
            "baostock": {"last_success": datetime.min, "consecutive_failures": 0, "is_healthy": True},
        }

        # 与 SystemStatus 集成（如果可用）
        self._system_status = None
        with contextlib.suppress(Exception):
            # 这里不创建新的实例，尝试通过外部注入或在 DataLoader 持有
            # 允许外部通过 set_system_status 注入
            pass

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

        # 数据源优先级 - 修正为Tushare最优先
        self.source_priority = ["tushare", "akshare", "baostock"]

        # 上次全量更新时间
        self.last_full_update = None

    def _validate_configuration(self) -> None:
        """验证数据源配置完整性"""
        data_sources = self.config.get("data_sources", {})

        # 验证数据源优先级配置
        source_priority = data_sources.get("source_priority", {})
        if not source_priority:
            logger.warning("⚠️ 未找到数据源优先级配置，使用默认配置")

        # 验证各数据源配置
        for source in ["tushare", "akshare", "baostock"]:
            source_config = data_sources.get(source, {})
            if not source_config and source != "akshare":  # akshare不需要特殊配置
                logger.info(f"📋 {source} 使用默认配置")

    def get_configured_sources(self) -> List[str]:
        """获取当前配置中启用的数据源"""
        data_sources = self.config.get("data_sources", {})
        enabled_sources = []

        for source in ["tushare", "akshare", "baostock"]:
            if source in data_sources:
                config = data_sources[source]
                # 检查是否被禁用
                if isinstance(config, dict) and config.get("enabled", True):
                    enabled_sources.append(source)
                elif not isinstance(config, dict) or len(config) == 0:
                    # 空配置或默认配置视为启用
                    enabled_sources.append(source)

        return enabled_sources

    def get_source_priority(self, data_type: str) -> List[str]:
        """
        从配置中获取指定数据类型的源优先级。
        如果配置缺失，则回退到默认优先级。
        """
        try:
            # 从配置中读取优先级
            priority = self.config.get("data_sources", {}).get("source_priority", {}).get(data_type)
            if priority and isinstance(priority, list):
                logger.info(f"Loaded source priority for '{data_type}': {priority}")
                return priority

            logger.warning(
                f"No source priority found in config for data_type='{data_type}'. Falling back to default attribute."
            )
            # 回退到旧的硬编码属性
            return self.source_priority
        except Exception as e:
            logger.error(f"Error getting source priority for {data_type}: {e}. Falling back to default attribute.")
            return self.source_priority

    # 新增：允许外部注入 SystemStatus，用于统一 UI 进度
    def set_system_status(self, system_status):
        self._system_status = system_status

    # 新增：设置与访问 data_loader，解决 AttributeError 并完成双向注入
    def set_data_loader(self, data_loader: "DataLoader") -> None:
        """设置 DataLoader，并注入 DataSourceManager，保持双向引用。
        :param data_loader: DataLoader 实例
        """
        if data_loader is None:
            logger.error("set_data_loader 接收到 None，忽略设置。")
            return
        self._data_loader = data_loader
        # 反向注入，避免循环依赖问题
        with contextlib.suppress(Exception):
            if hasattr(data_loader, "set_data_source_manager"):
                data_loader.set_data_source_manager(self)

    @property
    def data_loader(self) -> Optional["DataLoader"]:
        """对外暴露 data_loader 属性，兼容旧代码路径。"""
        return self._data_loader

    @data_loader.setter
    def data_loader(self, loader: "DataLoader") -> None:
        self.set_data_loader(loader)

    def get_loader(self, source_name: str) -> Optional[Any]:
        """
        获取指定数据源的加载器实例。
        """
        # 确保 _data_loader 已正确初始化
        if not self._data_loader:
            logger.error("_data_loader 未初始化，无法获取加载器实例。")
            return None

        # 方案B：对高频数据源启用简易缓存，避免多实例导致的限频绕过（线程安全）
        if source_name == "tushare":
            with self._loader_cache_lock:
                cached = self._loader_cache.get("tushare")
                if cached is not None:
                    return cached

        # 动态导入加载器以避免在启动时就依赖所有数据源库
        try:
            source_config = self.config.get("data_sources", {}).get(source_name, {})
            if source_name == "akshare":
                from trad_data.sources.akshare.akshare_loader import AkshareLoader

                return AkshareLoader(cfg=source_config)
            elif source_name == "baostock":
                from trad_data.sources.baostock.baostock_loader import BaostockLoader

                return BaostockLoader(cfg=source_config)
            elif source_name == "tushare":
                from trad_data.sources.tushare.tushare_loader import TushareLoader

                instance = TushareLoader(cfg=source_config)
                with self._loader_cache_lock:
                    # 二次检查以避免并发下重复创建
                    if "tushare" not in self._loader_cache:
                        self._loader_cache["tushare"] = instance
                        return instance
                    else:
                        return self._loader_cache["tushare"]
            elif source_name == "local":
                from trad_data.sources.local.csv_loader import CsvLoader

                return CsvLoader(cfg=source_config)
            else:
                logger.error(f"Unknown data source: {source_name}")
                return None
        except ImportError as e:
            logger.error(f"Failed to import loader for {source_name}: {e}")
            return None
        except Exception as e:
            logger.error(f"Failed to instantiate loader for {source_name}: {e}")
            return None

    @property
    def data_cache(self):
        # 延迟导入，避免在没有 pymongo 的环境中导入失败
        if self._data_cache is None:
            try:
                from config.config_manager import get_config
                from trad_data.data_cache import DataCache

                # 使用统一配置初始化 DataCache
                unified_config = get_config()
                self._data_cache = DataCache.get_instance(config=unified_config)
            except Exception as e:
                logger.warning(f"Failed to initialize DataCache, fallback to None: {e}")
                self._data_cache = None
        return self._data_cache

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
        """获取当前最优数据源 - 支持90分钟超时降级"""
        # 🔧 按健康状态和优先级选择数据源
        for source in self.source_priority:
            if self.source_health[source]["is_healthy"]:
                return source

        # 如果所有源都不健康，返回优先级最高的源
        logger.warning("⚠️ 所有数据源都不健康，强制使用Tushare")
        return "tushare"

    def _update_source_health(self, source: str, success: bool):
        """更新数据源健康状态"""
        now = datetime.now()
        health = self.source_health[source]

        if success:
            health["last_success"] = now
            health["consecutive_failures"] = 0
            health["is_healthy"] = True
        else:
            health["consecutive_failures"] += 1
            # 连续失败3次标记为不健康
            if health["consecutive_failures"] >= 3:
                health["is_healthy"] = False
                logger.warning(f"⚠️ 数据源 {source} 被标记为不健康")

    def _execute_with_timeout(self, source: str, operation: str, **kwargs) -> Optional[Any]:
        """带超时的数据源操作执行"""
        import concurrent.futures

        loader = self.get_loader(source)
        if not loader:
            return None

        timeout_config = self.timeout_config.get(source, {})
        timeout = timeout_config.get("primary_timeout", 90 * 60)  # 默认90分钟

        def _operation_wrapper():
            try:
                if operation == "stock_pool":
                    return self._fetch_stock_pool_single_source(source)
                elif operation == "daily_data":
                    return loader.load_stock_daily(**kwargs)
                else:
                    return None
            except Exception as e:
                logger.error(f"数据源 {source} 操作 {operation} 失败: {e}")
                return None

        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(_operation_wrapper)
                result = future.result(timeout=timeout)

                if result is not None:
                    self._update_source_health(source, True)
                    return result

        except concurrent.futures.TimeoutError:
            logger.error(f"⏰ 数据源 {source} 超时 ({timeout // 60}分钟)，触发降级")
            self._update_source_health(source, False)

        except Exception as e:
            logger.error(f"❌ 数据源 {source} 执行失败: {e}")
            self._update_source_health(source, False)

        return None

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

    def _fetch_stock_pool_single_source(self, source: str, exchange: str = "CN") -> List[str]:
        """从单个数据源获取股票池"""
        try:
            loader = self.get_loader(source)
            if not loader:
                return []

            if source == "tushare":
                stock_list = loader.pro.stock_basic(exchange=exchange, list_status="L", fields="ts_code")
                if not stock_list.empty:
                    return stock_list["ts_code"].tolist()

            elif source == "akshare":
                import akshare as ak

                stock_list = ak.stock_zh_a_spot_em()
                if not stock_list.empty:
                    return stock_list["代码"].tolist()

            elif source == "baostock":
                # 这里可以添加baostock的股票池获取逻辑
                logger.warning("Baostock股票池获取未实现")

        except Exception as e:
            logger.error(f"数据源 {source} 获取股票池失败: {e}")

        return []

    def _fetch_stock_pool_from_source(self, exchange: str = "CN") -> List[str]:
        """
        从配置的源中获取股票池，支持90分钟超时降级。
        优先使用Tushare，90分钟超时后自动降级到Akshare/Baostock。
        """
        # 🔧 按优先级顺序尝试，支持超时降级
        for source in self.source_priority:
            logger.info(f"🎯 尝试从 {source} 获取股票池...")

            # 使用带超时的执行
            result = self._execute_with_timeout(source, "stock_pool", exchange=exchange)

            if result and len(result) > 0:
                logger.info(f"✅ 成功从 {source} 获取 {len(result)} 只股票")
                return result
            else:
                logger.warning(f"❌ {source} 获取失败或为空，继续降级...")

        logger.error("❌ 所有数据源获取股票池失败")
        return []

    def _fetch_stock_pool_tushare(self, exchange: str = "CN") -> List[str]:
        """从Tushare获取股票池"""
        try:
            if exchange == "CN" and self._data_loader and hasattr(self._data_loader, "ts_pro"):
                # 使用类型安全的方式访问ts_pro属性
                ts_pro = self._data_loader.ts_pro
                # 获取A股股票列表
                stock_list = ts_pro.stock_basic(
                    exchange="", list_status="L", fields="ts_code,symbol,name,area,industry,list_date"
                )
                if stock_list is not None and not stock_list.empty:
                    return stock_list["ts_code"].tolist()

        except Exception as e:
            logger.error(f"Tushare获取股票池失败: {e}")

        return []
