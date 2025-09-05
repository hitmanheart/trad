import importlib
import logging

from typing import TYPE_CHECKING, Any, ClassVar, Dict, List, Optional

from config.config_manager import ConfigManager

if TYPE_CHECKING:
    from trad_data.loader.data_loader import DataLoader

logger = logging.getLogger(__name__)


class DataSourceManager:
    _instances: ClassVar[Dict[type, "DataSourceManager"]] = {}

    @classmethod
    def get_instance(cls, config_manager: Optional[ConfigManager] = None) -> "DataSourceManager":
        if cls not in cls._instances:
            cls._instances[cls] = cls(config_manager=config_manager)
        return cls._instances[cls]

    @classmethod
    def reset_instance(cls) -> None:
        if cls in cls._instances:
            del cls._instances[cls]

    def __init__(self, config_manager: Optional[ConfigManager] = None) -> None:
        if config_manager is not None:
            self.cm = config_manager
        else:
            self.cm = getattr(ConfigManager, "get_instance", ConfigManager)()

        try:
            self.config = self.cm.get_config()
        except Exception:
            logger.warning("ConfigManager.get_config() 调用失败，使用空配置继续运行。")
            self.config = {}

        self.source_priority: List[str] = ["tushare", "akshare", "baostock"]
        self._data_loader: Optional[DataLoader] = None
        self._system_status: Any = None
        self._loader_cache: Dict[str, Any] = {}

    def set_system_status(self, system_status: Any) -> None:
        self._system_status = system_status

    def set_data_loader(self, data_loader: "DataLoader") -> None:
        if data_loader is None:
            logger.error("set_data_loader 收到 None，忽略。")
            return
        self._data_loader = data_loader
        try:
            if hasattr(data_loader, "set_data_source_manager"):
                data_loader.set_data_source_manager(self)
        except Exception as e:
            logger.debug("反向注入 DataSourceManager 失败: %s", e)

    @property
    def data_loader(self) -> Optional["DataLoader"]:
        return self._data_loader

    @data_loader.setter
    def data_loader(self, loader: "DataLoader") -> None:
        self.set_data_loader(loader)

    def get_source_priority(self, data_type: str) -> List[str]:
        try:
            ds_cfg = self.config.get("data_sources", {})
            sp = ds_cfg.get("source_priority", {})
            val = sp.get(data_type)
            if isinstance(val, list) and all(isinstance(x, str) for x in val):
                return val
        except Exception as e:
            logger.debug("读取配置中的 source_priority 失败: %s", e)
        return list(self.source_priority)

    def get_loader(self, source_name: str) -> Optional[Any]:
        if not source_name:
            return None

        cached = self._loader_cache.get(source_name)
        if cached is not None:
            return cached

        mapping = {
            "tushare": ("trad_data.sources.tushare.tushare_loader", "TushareLoader"),
            "akshare": ("trad_data.sources.akshare.akshare_loader", "AkshareLoader"),
        }
        mod_cls = mapping.get(source_name)
        if not mod_cls:
            logger.debug("未支持的数据源: %s", source_name)
            return None

        module_name, class_name = mod_cls
        try:
            module = importlib.import_module(module_name)
            cls = getattr(module, class_name)

            # 根据不同数据源创建相应的配置对象
            if source_name == "tushare":
                from trad_data.sources.tushare.tushare_config import TushareConfig

                cfg = TushareConfig.from_unified_config(self.config)
                instance = cls(cfg)
            elif source_name == "akshare":
                # AkshareLoader可能不需要特殊配置
                try:
                    instance = cls(config_manager=self.cm)
                except TypeError:
                    instance = cls()
            else:
                # 其他数据源的默认处理
                try:
                    instance = cls(config_manager=self.cm)
                except TypeError:
                    instance = cls()

            self._loader_cache[source_name] = instance
            return instance
        except Exception as e:
            logger.warning("加载数据源失败 %s: %s", source_name, e)
            return None
