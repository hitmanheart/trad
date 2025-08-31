import contextlib
import logging

from datetime import datetime, timedelta
from typing import Any, ClassVar, Dict, List, Optional, Tuple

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
        if config_manager:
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

    def get_loader(self, source_name: str) -> Optional[Any]:
        """
        获取指定数据源的加载器实例。
        """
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

                return TushareLoader(cfg=source_config)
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
        """
        从配置的源中获取股票池，遵循Tushare优先原则。
        """
        # 优先尝试Tushare
        try:
            tushare_loader = self.get_loader("tushare")
            if tushare_loader:
                # 假设TushareLoader有 `get_stock_list` 方法
                stock_list = tushare_loader.pro.stock_basic(exchange=exchange, list_status="L", fields="ts_code")
                if not stock_list.empty:
                    logger.info(f"Successfully fetched {len(stock_list)} stocks from Tushare.")
                    return stock_list["ts_code"].tolist()
        except Exception as e:
            logger.warning(f"Failed to fetch stock pool from Tushare: {e}. Falling back to Akshare.")

        # Tushare失败后，尝试Akshare
        try:
            import akshare as ak  # 添加缺失的导入

            akshare_loader = self.get_loader("akshare")
            if akshare_loader:
                # 假设AkshareLoader有 `get_stock_list` 方法
                stock_list = ak.stock_zh_a_spot_em()
                if not stock_list.empty:
                    logger.info(f"Successfully fetched {len(stock_list)} stocks from Akshare.")
                    return stock_list["代码"].tolist()
        except Exception as e:
            logger.error(f"Failed to fetch stock pool from Akshare: {e}")

        return []
